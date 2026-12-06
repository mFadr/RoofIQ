import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse

from buildings.models import Building


class Analysis(models.Model):
    """One roof / solar analysis. The full structured result is stored as JSON."""

    STATUS_DONE = "done"
    STATUS_FAILED = "failed"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    building = models.ForeignKey(Building, on_delete=models.CASCADE, related_name="analyses")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE,
                             related_name="analyses")
    status = models.CharField(max_length=16, default=STATUS_DONE)
    is_demo = models.BooleanField(default=False)
    roof_score = models.PositiveSmallIntegerField(default=0)
    installed_kwp = models.FloatField(default=0)
    annual_kwh = models.FloatField(default=0)
    result = models.JSONField(default=dict)
    chat = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "analýza"
        verbose_name_plural = "analýzy"

    def __str__(self):
        return f"{self.building} – {self.roof_score}/100"

    def get_absolute_url(self):
        return reverse("reports:detail", args=[self.public_id])

    def update_from_result(self, result):
        self.result = result
        s = result.get("summary", {})
        self.roof_score = s.get("roof_score", 0)
        self.installed_kwp = s.get("installed_kwp", 0)
        self.annual_kwh = s.get("annual_kwh", 0)
        self.is_demo = bool(result.get("demo") or s.get("production_is_demo"))
