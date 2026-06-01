from django.db import models

from northgate_backend.modules.companies.models import Company
from northgate_backend.modules.core.models import TimeStampedModel
from northgate_backend.modules.devices.models import AttendanceDevice
from northgate_backend.modules.locations.models import Location
from northgate_backend.modules.staff.models import StaffMember


class AttendanceEvent(TimeStampedModel):
    EVENT_CLOCK = "clock"
    EVENT_BREAK_OUT = "break_out"
    EVENT_BREAK_RETURN = "break_return"
    EVENT_UNKNOWN = "unknown"
    EVENT_KIND_CHOICES = [
        (EVENT_CLOCK, "Clock"),
        (EVENT_BREAK_OUT, "Break Out"),
        (EVENT_BREAK_RETURN, "Break Return"),
        (EVENT_UNKNOWN, "Unknown"),
    ]

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="attendance_events")
    location = models.ForeignKey(Location, on_delete=models.CASCADE, related_name="attendance_events")
    device = models.ForeignKey(AttendanceDevice, on_delete=models.CASCADE, related_name="attendance_events")
    staff_member = models.ForeignKey(
        StaffMember,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="attendance_events",
    )
    device_user_id = models.CharField(max_length=100, blank=True)
    event_time = models.DateTimeField()
    verify_mode = models.CharField(max_length=100, blank=True)
    event_kind = models.CharField(max_length=20, choices=EVENT_KIND_CHOICES, default=EVENT_UNKNOWN)
    raw_xml = models.TextField()

    class Meta:
        ordering = ["-event_time", "-id"]


class DeviceAdminEvent(TimeStampedModel):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="device_admin_events")
    location = models.ForeignKey(Location, on_delete=models.CASCADE, related_name="device_admin_events")
    device = models.ForeignKey(AttendanceDevice, on_delete=models.CASCADE, related_name="admin_events")
    action = models.CharField(max_length=200, blank=True)
    event_time = models.DateTimeField()
    raw_xml = models.TextField()

    class Meta:
        ordering = ["-event_time", "-id"]


class DeviceUserSnapshot(TimeStampedModel):
    device = models.ForeignKey(AttendanceDevice, on_delete=models.CASCADE, related_name="user_snapshots")
    staff_member = models.ForeignKey(
        StaffMember,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="device_user_snapshots",
    )
    device_user_id = models.CharField(max_length=100)
    name = models.CharField(max_length=200, blank=True)
    privilege = models.CharField(max_length=100, blank=True)
    raw_xml = models.TextField()
    last_seen_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["device__name", "device_user_id"]
        unique_together = (("device", "device_user_id"),)
