from rest_framework import serializers


class CoordinateSerializer(serializers.Serializer):
    latitude = serializers.FloatField(min_value=-90, max_value=90)
    longitude = serializers.FloatField(min_value=-180, max_value=180)


class RoutePlanRequestSerializer(serializers.Serializer):
    start = serializers.JSONField()
    end = serializers.JSONField()

    def validate_location(self, value, field_name: str):
        if isinstance(value, str):
            if not value.strip():
                raise serializers.ValidationError(f"{field_name} cannot be empty.")
            return value.strip()

        if isinstance(value, dict):
            coord_serializer = CoordinateSerializer(data=value)
            coord_serializer.is_valid(raise_exception=True)
            return coord_serializer.validated_data

        raise serializers.ValidationError(
            f"{field_name} must be a US location string or {{latitude, longitude}} object."
        )

    def validate_start(self, value):
        return self.validate_location(value, "start")

    def validate_end(self, value):
        return self.validate_location(value, "end")
