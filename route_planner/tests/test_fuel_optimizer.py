from django.test import SimpleTestCase

from route_planner.services.fuel_optimizer import FuelPlanningError, plan_fuel_stops
from route_planner.services.route_geometry import RoutePosition


def _station(
    station_id: int,
    miles: float,
    price: float,
    name: str = "Test Stop",
) -> RoutePosition:
    return RoutePosition(
        station_id=station_id,
        name=name,
        city="Testville",
        state="TX",
        address="I-10",
        retail_price=price,
        latitude=30.0,
        longitude=-95.0,
        position_miles=miles,
        distance_to_route_miles=1.0,
    )


class FuelOptimizerTests(SimpleTestCase):
    def test_short_trip_uses_cheapest_corridor_price(self):
        stations = [
            _station(1, 50, 4.0, "Expensive"),
            _station(2, 100, 2.5, "Cheap"),
        ]
        stops, total_cost, gallons = plan_fuel_stops(stations, 300)
        self.assertEqual(stops, [])
        self.assertEqual(gallons, 30.0)
        self.assertEqual(total_cost, 75.0)

    def test_long_trip_picks_cheapest_reachable_stop(self):
        stations = [
            _station(1, 400, 3.8, "Near"),
            _station(2, 450, 2.9, "Cheaper"),
            _station(3, 900, 3.1, "Mid"),
            _station(4, 1300, 2.7, "Late"),
        ]
        stops, total_cost, gallons = plan_fuel_stops(stations, 1500)
        self.assertGreaterEqual(len(stops), 2)
        self.assertEqual(gallons, 150.0)
        self.assertGreater(total_cost, 0)
        self.assertEqual(stops[0].retail_price, 2.9)

    def test_unreachable_route_raises(self):
        stations = [_station(1, 800, 2.5)]
        with self.assertRaises(FuelPlanningError):
            plan_fuel_stops(stations, 1500)
