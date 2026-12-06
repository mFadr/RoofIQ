from django.urls import path

from core import views

app_name = "core"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("zdroje-dat/", views.data_sources, name="data_sources"),
]
