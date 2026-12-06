from django.urls import path

from buildings import api

app_name = "buildings"

urlpatterns = [
    path("api/geocode/", api.geocode, name="api_geocode"),
    path("api/building/", api.building_at, name="api_building"),
]
