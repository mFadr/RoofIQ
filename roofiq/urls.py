from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("core.urls")),
    path("ucet/", include("accounts.urls")),
    path("", include("buildings.urls")),
    path("", include("reports.urls")),
]
