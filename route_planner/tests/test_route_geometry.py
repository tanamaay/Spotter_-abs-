from django.test import SimpleTestCase

from route_planner.services.route_geometry import (
    build_route_mile_markers,
    project_point_onto_route,
)


class RouteGeometryTests(SimpleTestCase):
    def test_build_route_mile_markers(self):
        coordinates = [
            [-74.0, 40.7],
            [-74.5, 40.9],
            [-75.0, 41.1],
        ]
        cumulative, total = build_route_mile_markers(coordinates)
        self.assertEqual(cumulative[0], 0.0)
        self.assertGreater(total, 0)
        self.assertEqual(len(cumulative), len(coordinates))

    def test_project_point_onto_route(self):
        coordinates = [
            [-95.0, 29.7],
            [-96.0, 30.2],
            [-97.0, 30.7],
        ]
        cumulative, _ = build_route_mile_markers(coordinates)
        position, distance = project_point_onto_route(
            30.2, -96.0, coordinates, cumulative
        )
        self.assertGreater(position, 0)
        self.assertLess(distance, 5)
