from django.db import models

from northgate_backend.modules.companies.models import Company
from northgate_backend.modules.core.models import TimeStampedModel


class Location(TimeStampedModel):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="locations")
    name = models.CharField(max_length=180)
    code = models.CharField(max_length=50)
    address = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=120, blank=True)
    region = models.CharField(max_length=120, blank=True)
    country = models.CharField(max_length=120, default="Ghana")
    contact_name = models.CharField(max_length=200, blank=True)
    contact_phone = models.CharField(max_length=50, blank=True)

    class Meta:
        ordering = ["company__name", "name"]
        unique_together = ("company", "code")

    def __str__(self) -> str:
        return f"{self.company.name} - {self.name}"
