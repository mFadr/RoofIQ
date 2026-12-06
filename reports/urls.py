from django.urls import path

from reports import api, views

app_name = "reports"

urlpatterns = [
    path("analyza/<uuid:public_id>/", views.detail, name="detail"),
    path("analyza/<uuid:public_id>/pdf/", views.pdf, name="pdf"),
    path("analyza/<uuid:public_id>/smazat/", views.delete, name="delete"),
    path("historie/", views.history, name="history"),
    path("api/analyze/", api.analyze, name="api_analyze"),
    path("api/analysis/<uuid:public_id>/", api.result, name="api_result"),
    path("api/analysis/<uuid:public_id>/recompute/", api.recompute_view, name="api_recompute"),
    path("api/analysis/<uuid:public_id>/ask/", api.ask_view, name="api_ask"),
]
