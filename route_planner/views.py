from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from route_planner.serializers import RoutePlanRequestSerializer
from route_planner.services.trip_planner import TripPlannerError, plan_trip


class RoutePlanView(APIView):
    """
    Plan a US driving route with cost-optimized fuel stops.

    POST /api/route/
    {
      "start": "New York, NY",
      "end": "Los Angeles, CA"
    }

    Coordinates are also accepted:
    {
      "start": {"latitude": 40.7128, "longitude": -74.0060},
      "end": {"latitude": 34.0522, "longitude": -118.2437}
    }
    """

    def post(self, request):
        serializer = RoutePlanRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            result = plan_trip(
                serializer.validated_data["start"],
                serializer.validated_data["end"],
            )
        except TripPlannerError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(result, status=status.HTTP_200_OK)
