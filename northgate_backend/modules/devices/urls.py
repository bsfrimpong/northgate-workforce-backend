from django.urls import path

from . import views


urlpatterns = [
    path("locations/", views.location_list, name="location-list"),
    path("locations/create/", views.location_create, name="location-create"),
    path("", views.device_list, name="device-list"),
    path("create/", views.device_create, name="device-create"),
    path("<int:device_id>/onboarding-guide/", views.device_onboarding_guide, name="device-onboarding-guide"),
]
