from django.conf import settings
from route_planner.models import FuelStation
from route_planner.services.fuel_optimizer import FuelPlanningError, plan_fuel_stops
from route_planner.services.geocoding import GeocodingError, geocode_location
from route_planner.services.route_geometry import (
    RoutePosition,
    _fast_distance_miles,
    bounding_box,
    build_route_mile_markers,
    project_point_onto_route,
    simplify_coordinates,
)
from route_planner.services.routing import RoutingError, get_route


class TripPlannerError(Exception):
    pass


def _resolve_coordinates(location: str | dict) -> tuple[float, float]:
    if isinstance(location, dict):
        if "latitude" in location and "longitude" in location:
            return float(location["latitude"]), float(location["longitude"])
        raise TripPlannerError("Coordinate objects require latitude and longitude.")

    return geocode_location(str(location))


def _stations_near_route(
    coordinates: list[list[float]],
    cumulative_miles: list[float],
    corridor_miles: float,
) -> list[RoutePosition]:
    simplified = simplify_coordinates(coordinates)
    simplified_miles, _ = build_route_mile_markers(simplified)
    route_lats = [coord[1] for coord in simplified]
    route_lons = [coord[0] for coord in simplified]

    min_lat, max_lat, min_lon, max_lon = bounding_box(simplified, padding_degrees=0.5)
    queryset = FuelStation.objects.filter(
        latitude__isnull=False,
        longitude__isnull=False,
        latitude__gte=min_lat,
        latitude__lte=max_lat,
        longitude__gte=min_lon,
        longitude__lte=max_lon,
    ).only(
        "id",
        "name",
        "city",
        "state",
        "address",
        "retail_price",
        "latitude",
        "longitude",
    )

    matches: list[RoutePosition] = []
    quick_threshold = corridor_miles + 15
    for station in queryset.iterator(chunk_size=1000):
        min_vertex_distance = min(
            _fast_distance_miles(station.latitude, station.longitude, lat, lon)
            for lat, lon in zip(route_lats, route_lons)
        )
        if min_vertex_distance > quick_threshold:
            continue

        position_miles, distance_to_route = project_point_onto_route(
            station.latitude,
            station.longitude,
            simplified,
            simplified_miles,
        )
        if distance_to_route > corridor_miles:
            continue

        matches.append(
            RoutePosition(
                station_id=station.id,
                name=station.name,
                city=station.city,
                state=station.state,
                address=station.address,
                retail_price=station.retail_price,
                latitude=station.latitude,
                longitude=station.longitude,
                position_miles=position_miles,
                distance_to_route_miles=distance_to_route,
            )
        )

    return matches


def _build_map_geojson(
    route_geometry: dict,
    start: dict,
    end: dict,
    fuel_stops: list,
) -> dict:
    features = [
        {
            "type": "Feature",
            "properties": {"role": "route"},
            "geometry": route_geometry,
        },
        {
            "type": "Feature",
            "properties": {"role": "start"},
            "geometry": {
                "type": "Point",
                "coordinates": [start["longitude"], start["latitude"]],
            },
        },
        {
            "type": "Feature",
            "properties": {"role": "end"},
            "geometry": {
                "type": "Point",
                "coordinates": [end["longitude"], end["latitude"]],
            },
        },
    ]

    for index, stop in enumerate(fuel_stops, start=1):
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "role": "fuel_stop",
                    "stop_number": index,
                    "name": stop.name,
                    "price": stop.retail_price,
                },
                "geometry": {
                    "type": "Point",
                    "coordinates": [stop.longitude, stop.latitude],
                },
            }
        )

    return {"type": "FeatureCollection", "features": features}


def _build_map_preview_url(start: dict, end: dict) -> str:
    return (
        "https://www.openstreetmap.org/directions?"
        f"engine=fossgis_osrm_car&route={start['latitude']},{start['longitude']};"
        f"{end['latitude']},{end['longitude']}"
    )


def plan_trip(start_location: str | dict, end_location: str | dict) -> dict:
    geocode_calls = 0
    try:
        if isinstance(start_location, str):
            geocode_calls += 1
        if isinstance(end_location, str):
            geocode_calls += 1
        start_coords = _resolve_coordinates(start_location)
        end_coords = _resolve_coordinates(end_location)
    except GeocodingError as exc:
        raise TripPlannerError(str(exc)) from exc

    try:
        route = get_route(start_coords, end_coords)
    except RoutingError as exc:
        raise TripPlannerError(str(exc)) from exc

    coordinates = route["geometry"]["coordinates"]
    cumulative_miles, _ = build_route_mile_markers(coordinates)
    corridor = settings.FUEL_STOP_CORRIDOR_MILES

    stations_on_route = _stations_near_route(coordinates, cumulative_miles, corridor)
    if not stations_on_route:
        raise TripPlannerError(
            "No geocoded fuel stations found near this route. "
            "Run: python manage.py load_fuel_stations"
        )

    try:
        fuel_stops, total_fuel_cost, total_gallons = plan_fuel_stops(
            stations_on_route,
            route["distance_miles"],
        )
    except FuelPlanningError as exc:
        raise TripPlannerError(str(exc)) from exc

    map_geojson = _build_map_geojson(
        route["geometry"],
        route["start"],
        route["end"],
        fuel_stops,
    )

    return {
        "start": route["start"],
        "end": route["end"],
        "route": {
            "distance_miles": route["distance_miles"],
            "duration_seconds": route["duration_seconds"],
            "geometry": route["geometry"],
        },
        "fuel_stops": [
            {
                "stop_number": index,
                "station_id": stop.station_id,
                "name": stop.name,
                "address": stop.address,
                "city": stop.city,
                "state": stop.state,
                "retail_price": stop.retail_price,
                "latitude": stop.latitude,
                "longitude": stop.longitude,
                "miles_from_start": stop.miles_from_start,
                "gallons_purchased": stop.gallons_purchased,
                "cost_usd": stop.cost_usd,
            }
            for index, stop in enumerate(fuel_stops, start=1)
        ],
        "total_fuel_cost_usd": total_fuel_cost,
        "total_gallons_consumed": total_gallons,
        "vehicle": {
            "max_range_miles": settings.VEHICLE_MAX_RANGE_MILES,
            "mpg": settings.VEHICLE_MPG,
        },
        "map": {
            "geojson": map_geojson,
            "preview_url": _build_map_preview_url(route["start"], route["end"]),
        },
        "meta": {
            "fuel_stations_considered": len(stations_on_route),
            "external_api_calls": {
                "geocoding": geocode_calls,
                "routing": 1,
            },
        },
    }
