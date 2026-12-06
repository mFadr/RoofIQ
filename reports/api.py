"""JSON API: run / recompute analyses, ask the assistant."""
import logging

from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle

from ai_assistant.service import MAX_QUESTION_LEN, ask
from buildings.services import (BuildingNotFound, InvalidArea, lookup_building, manual_footprint,
                                save_manual_building, save_ruian_building)
from geodata.clients.http import ExternalServiceError
from reports.models import Analysis
from reports.services import recompute, run_analysis, visible_to
from solar_analysis.service import panel_params, validate_params

log = logging.getLogger("roofiq.api")


class AnalysisThrottle(AnonRateThrottle):
    rate = "20/hour"


class UserAnalysisThrottle(UserRateThrottle):
    rate = "60/hour"


class AnalyzeSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=48.0, max_value=51.5, required=False)
    lon = serializers.FloatField(min_value=11.5, max_value=19.5, required=False)
    polygon = serializers.JSONField(required=False)
    params = serializers.DictField(required=False)

    def validate(self, data):
        if not data.get("polygon") and (data.get("lat") is None or data.get("lon") is None):
            raise serializers.ValidationError("Zadejte bod (lat, lon) nebo polygon oblasti.")
        return data


def _params_or_error(raw):
    try:
        p = panel_params(raw)
    except (TypeError, ValueError):
        return None, Response({"error": "Parametry panelů musí být čísla."}, status=400)
    errors = validate_params(p)
    if errors:
        return None, Response({"error": "Neplatné parametry panelů.", "fields": errors}, status=400)
    return p, None


@api_view(["POST"])
@throttle_classes([AnalysisThrottle, UserAnalysisThrottle])
def analyze(request):
    ser = AnalyzeSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    d = ser.validated_data
    params, err = _params_or_error(d.get("params"))
    if err:
        return err
    try:
        if d.get("polygon"):
            footprint = manual_footprint(d["polygon"])
            building = save_manual_building(footprint)
        else:
            record, address, parcel = lookup_building(d["lon"], d["lat"])
            building = save_ruian_building(record, address, parcel)
            footprint = record.footprint
        analysis = run_analysis(request, building, footprint, params)
    except (BuildingNotFound, InvalidArea) as exc:
        return Response({"error": str(exc), "allow_manual": True}, status=404)
    except ExternalServiceError as exc:
        return Response({"error": f"Externí služba je nedostupná – {exc}"}, status=503)
    except ValueError as exc:
        return Response({"error": str(exc)}, status=422)
    return Response({"id": str(analysis.public_id), "url": analysis.get_absolute_url(),
                     "score": analysis.roof_score}, status=201)


def _get_visible(request, public_id):
    a = get_object_or_404(Analysis, public_id=public_id)
    if not visible_to(request, a):
        return None
    return a


@api_view(["GET"])
def result(request, public_id):
    a = _get_visible(request, public_id)
    if a is None:
        return Response({"error": "Analýza nenalezena."}, status=404)
    return Response(a.result)


@api_view(["POST"])
@throttle_classes([AnalysisThrottle, UserAnalysisThrottle])
def recompute_view(request, public_id):
    a = _get_visible(request, public_id)
    if a is None:
        return Response({"error": "Analýza nenalezena."}, status=404)
    params, err = _params_or_error(request.data.get("params") or {})
    if err:
        return err
    recompute(a, params)
    return Response(a.result)


class AskSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=MAX_QUESTION_LEN, trim_whitespace=True)


@api_view(["POST"])
def ask_view(request, public_id):
    a = _get_visible(request, public_id)
    if a is None:
        return Response({"error": "Analýza nenalezena."}, status=404)
    ser = AskSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    q = ser.validated_data["question"]
    answer, mode = ask(a, q, history=a.chat)
    a.chat = (a.chat + [{"role": "user", "content": q}, {"role": "assistant", "content": answer, "mode": mode}])[-40:]
    a.save(update_fields=["chat", "updated_at"])
    return Response({"answer": answer, "mode": mode})
