from django.db import models
from django.utils import timezone

from northgate_backend.modules.companies.models import Company
from northgate_backend.modules.core.models import TimeStampedModel
from northgate_backend.modules.locations.models import Location


class AttendanceDevice(TimeStampedModel):
    MODE_WEBSOCKET = "websocket"
    MODE_WIFI = "wifi"
    MODE_SIM = "sim"
    COMMUNICATION_MODE_CHOICES = [
        (MODE_WEBSOCKET, "Websocket"),
        (MODE_WIFI, "Wi-Fi / LAN"),
        (MODE_SIM, "SIM / Mobile Data"),
    ]

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="devices")
    location = models.ForeignKey(Location, on_delete=models.CASCADE, related_name="devices")
    name = models.CharField(max_length=180)
    serial_no = models.CharField(max_length=120)
    cloud_id = models.CharField(max_length=120, blank=True)
    terminal_type = models.CharField(max_length=120, blank=True)
    firmware_version = models.CharField(max_length=120, blank=True)
    communication_mode = models.CharField(max_length=20, choices=COMMUNICATION_MODE_CHOICES, default=MODE_WEBSOCKET)
    websocket_path_hint = models.CharField(max_length=120, default="/devicews")
    token = models.CharField(max_length=64, blank=True)
    is_online = models.BooleanField(default=False)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    last_register_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["company__name", "location__name", "name"]
        unique_together = (
            ("company", "serial_no"),
            ("company", "location", "name"),
        )

    def __str__(self) -> str:
        return f"{self.company.name} / {self.location.name} / {self.name}"

    @property
    def is_effectively_online(self) -> bool:
        if not self.last_seen_at:
            return False
        return (timezone.now() - self.last_seen_at).total_seconds() <= 90


class DeviceCommand(TimeStampedModel):
    STATUS_QUEUED = "queued"
    STATUS_SENT = "sent"
    STATUS_COMPLETED = "completed"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = [
        (STATUS_QUEUED, "Queued"),
        (STATUS_SENT, "Sent"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_FAILED, "Failed"),
    ]

    device = models.ForeignKey(AttendanceDevice, on_delete=models.CASCADE, related_name="commands")
    command_type = models.CharField(max_length=120)
    payload = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_QUEUED)
    response_payload = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class RawDeviceMessage(TimeStampedModel):
    DIRECTION_INBOUND = "inbound"
    DIRECTION_OUTBOUND = "outbound"
    DIRECTION_CHOICES = [
        (DIRECTION_INBOUND, "Inbound"),
        (DIRECTION_OUTBOUND, "Outbound"),
    ]

    device = models.ForeignKey(
        AttendanceDevice,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="raw_messages",
    )
    direction = models.CharField(max_length=20, choices=DIRECTION_CHOICES)
    message_type = models.CharField(max_length=120)
    payload = models.TextField()
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-received_at"]
