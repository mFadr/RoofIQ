from django.contrib import admin

from reports.models import Analysis


@admin.register(Analysis)
class AnalysisAdmin(admin.ModelAdmin):
    list_display = ("building", "user", "roof_score", "installed_kwp", "annual_kwh", "is_demo", "created_at")
    list_filter = ("is_demo",)
