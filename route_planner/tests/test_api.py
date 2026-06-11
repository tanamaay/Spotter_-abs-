from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient


class RoutePlanAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

    @patch("route_planner.views.plan_trip")
    def test_route_plan_success(self, mock_plan_trip):
        mock_plan_trip.return_value = {
            "start": {"latitude": 40.7, "longitude": -74.0},
            "end": {"latitude": 34.0, "longitude": -118.2},
            "route": {
                "distance_miles": 100.0,
                "duration_seconds": 3600,
                "geometry": {"type": "LineString", "coordinates": [[-74, 40.7], [-118.2, 34]]},
            },
            "fuel_stops": [],
            "total_fuel_cost_usd": 30.0,
            "total_gallons_consumed": 10.0,
            "vehicle": {"max_range_miles": 500, "mpg": 10},
            "map": {"geojson": {"type": "FeatureCollection", "features": []}, "preview_url": "http://example.com"},
            "meta": {"fuel_stations_considered": 5, "external_api_calls": {"geocoding": 0, "routing": 1}},
        }

        response = self.client.post(
            "/api/route/",
            {
                "start": {"latitude": 40.7128, "longitude": -74.0060},
                "end": {"latitude": 34.0522, "longitude": -118.2437},
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["route"]["distance_miles"], 100.0)

    def test_route_plan_validation_error(self):
        response = self.client.post(
            "/api/route/",
            {"start": "", "end": "Los Angeles, CA"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
