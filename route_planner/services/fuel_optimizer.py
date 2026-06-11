from dataclasses import dataclass

from django.conf import settings

from route_planner.services.route_geometry import RoutePosition


@dataclass
class FuelStopPlan:
    station_id: int
    name: str
    city: str
    state: str
    address: str
    retail_price: float
    latitude: float
    longitude: float
    miles_from_start: float
    gallons_purchased: float
    cost_usd: float


class FuelPlanningError(Exception):
    pass


def plan_fuel_stops(
    stations_on_route: list[RoutePosition],
    total_distance_miles: float,
    *,
    max_range_miles: float | None = None,
    mpg: float | None = None,
) -> tuple[list[FuelStopPlan], float, float]:
    """
    Greedy minimum-cost fueling along a route.

    Assumes the vehicle starts with a full tank (max range miles).
    Returns (stops, total_fuel_cost_usd, total_gallons_consumed).
    """
    max_range = max_range_miles or settings.VEHICLE_MAX_RANGE_MILES
    vehicle_mpg = mpg or settings.VEHICLE_MPG
    tank_gallons = max_range / vehicle_mpg
    total_gallons = total_distance_miles / vehicle_mpg

    if total_distance_miles <= 0:
        return [], 0.0, 0.0

    candidates = sorted(stations_on_route, key=lambda s: s.position_miles)
    if not candidates:
        if total_distance_miles <= max_range:
            return [], 0.0, round(total_gallons, 3)
        raise FuelPlanningError(
            "No fuel stations found near the route within the search corridor."
        )

    if total_distance_miles <= max_range:
        cheapest = min(candidates, key=lambda s: s.retail_price)
        total_cost = total_gallons * cheapest.retail_price
        return [], round(total_cost, 2), round(total_gallons, 3)

    current_pos = 0.0
    fuel_range_miles = max_range
    total_cost = 0.0
    stops: list[FuelStopPlan] = []
    used_station_ids: set[int] = set()

    while current_pos + fuel_range_miles < total_distance_miles - 1e-3:
        reachable = [
            station
            for station in candidates
            if current_pos < station.position_miles <= current_pos + fuel_range_miles
            and station.station_id not in used_station_ids
        ]
        if not reachable:
            raise FuelPlanningError(
                "Cannot complete the route: no fuel stations within vehicle range."
            )

        best = min(reachable, key=lambda s: (s.retail_price, s.position_miles))
        miles_to_stop = best.position_miles - current_pos
        fuel_range_miles -= miles_to_stop

        gallons_remaining = fuel_range_miles / vehicle_mpg
        gallons_to_buy = max(0.0, tank_gallons - gallons_remaining)
        stop_cost = gallons_to_buy * best.retail_price
        total_cost += stop_cost

        stops.append(
            FuelStopPlan(
                station_id=best.station_id,
                name=best.name,
                city=best.city,
                state=best.state,
                address=best.address,
                retail_price=best.retail_price,
                latitude=best.latitude,
                longitude=best.longitude,
                miles_from_start=round(best.position_miles, 2),
                gallons_purchased=round(gallons_to_buy, 3),
                cost_usd=round(stop_cost, 2),
            )
        )

        used_station_ids.add(best.station_id)
        current_pos = best.position_miles
        fuel_range_miles = max_range

    return stops, round(total_cost, 2), round(total_gallons, 3)
