from django.contrib import admin

from buildings.models import Building


@admin.register(Building)
class BuildingAdmin(admin.ModelAdmin):
    list_display = ("__str__", "ruian_code", "source", "created_at")
    search_fields = ("address", "ruian_code")
