from rest_framework import serializers

from .places import find_location


class LocationField(serializers.CharField):
    def to_internal_value(self, data):
        location = find_location(super().to_internal_value(data))
        if location is None:
            raise serializers.ValidationError(
                f"Unknown US location: {data}. Use City, ST or lat,lng."
            )
        return location


class TripSerializer(serializers.Serializer):
    start = LocationField()
    finish = LocationField()
