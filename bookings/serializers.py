from rest_framework import serializers


class BookingCreatedSerializer(serializers.Serializer):
    id = serializers.IntegerField()


class BookingItemSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    event_id = serializers.IntegerField()


class ErrorSerializer(serializers.Serializer):
    error = serializers.CharField()
