from django.db import models


class Building(models.Model):
    """A building identified in RÚIAN (or a manually drawn area).

    Geometry is stored as GeoJSON (WGS84) so that the app runs on SQLite without GDAL.
    With PostGIS, a GeometryField can be added and filled from `footprint_geojson`.
    """

    SOURCE_RUIAN = "ruian"
    SOURCE_MANUAL = "manual"
    SOURCE_CHOICES = [(SOURCE_RUIAN, "RÚIAN"), (SOURCE_MANUAL, "Ručně zakreslená oblast")]

    ruian_code = models.BigIntegerField(null=True, blank=True, unique=True)
    source = models.CharField(max_length=16, choices=SOURCE_CHOICES, default=SOURCE_RUIAN)
    address = models.CharField(max_length=300, blank=True)
    footprint_geojson = models.JSONField()
    centroid_lat = models.FloatField(db_index=True)
    centroid_lon = models.FloatField(db_index=True)
    attributes = models.JSONField(default=dict, blank=True)
    parcel = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "budova"
        verbose_name_plural = "budovy"

    def __str__(self):
        return self.address or (f"RÚIAN {self.ruian_code}" if self.ruian_code else f"Oblast #{self.pk}")
