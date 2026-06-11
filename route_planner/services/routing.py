import requests
from django.conf import settings


class RoutingError(Exception):
    pass


def get_route(
    start: tuple[float, float],
    end: tuple[float, float],
) -> dict:
    """
    Fetch a driving route between two (lat, lon) points using OpenRouteService.
    Returns GeoJSON feature properties plus geometry coordinates.
    """
    if not settings.ORS_API_KEY:
        raise RoutingError(
            "ORS_API_KEY is not configured. Sign up at https://openrouteservice.org/dev/"
        )

    start_lat, start_lon = start
    end_lat, end_lon = end

    response = requests.post(
        "https://api.openrouteservice.org/v2/directions/driving-car/geojson",
        json={
            "coordinates": [
                [start_lon, start_lat],
                [end_lon, end_lat],
            ]
        },
        headers={
            "Authorization": settings.ORS_API_KEY,
            "Content-Type": "application/json",
        },
        timeout=30,
    )
    if response.status_code != 200:
        raise RoutingError(
            f"Routing failed ({response.status_code}): {response.text[:500]}"
        )

    payload = response.json()
    features = payload.get("features", [])
    if not features:
        raise RoutingError("No route found between the provided locations.")

    feature = features[0]
    geometry = feature["geometry"]
    summary = feature["properties"]["summary"]
    distance_miles = summary["distance"] / 1609.344
    duration_seconds = summary["duration"]

    return {
        "geometry": geometry,
        "distance_miles": round(distance_miles, 2),
        "duration_seconds": round(duration_seconds),
        "start": {"latitude": start_lat, "longitude": start_lon},
        "end": {"latitude": end_lat, "longitude": end_lon},
    }
