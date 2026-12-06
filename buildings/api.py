"""JSON API: geocoding and building lookup."""
import logging

from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from buildings.services import BuildingNotFound, building_feature, lookup_building
from geodata.clients import geocoder
from geodata.clients.http import ExternalServiceError

log = logging.getLogger("roofiq.api")


class PointSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=48.0, max_value=51.5)
    lon = serializers.FloatField(min_value=11.5, max_value=19.5)


class QuerySerializer(serializers.Serializer):
    q = serializers.CharField(min_length=2, max_length=200, trim_whitespace=True)


def service_error(exc):
    return Response({"error": f"Externí služba je nedostupná – {exc}", "service": exc.service}, status=503)


@api_view(["GET"])
def geocode(request):
    ser = QuerySerializer(data=request.query_params)
    ser.is_valid(raise_exception=True)
    try:
        results = geocoder.search(ser.validated_data["q"])
    except ExternalServiceError as exc:
        return service_error(exc)
    return Response({"results": results})


@api_view(["GET"])
def building_at(request):
    ser = PointSerializer(data=request.query_params)
    ser.is_valid(raise_exception=True)
    lat, lon = ser.validated_data["lat"], ser.validated_data["lon"]
    try:
        record, address, parcel = lookup_building(lon, lat)
    except BuildingNotFound as exc:
        return Response({"error": str(exc), "allow_manual": True}, status=404)
    except ExternalServiceError as exc:
        return service_error(exc)
    return Response(building_feature(record, address, parcel))
