from django.contrib import admin

from .models import Location


@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ("name", "company", "code", "city", "country")
    list_filter = ("company", "country")
    search_fields = ("name", "code", "company__name")
