from django.contrib import admin

from .models import AttendanceDevice, DeviceCommand, RawDeviceMessage


class DeviceCommandInline(admin.TabularInline):
    model = DeviceCommand
    extra = 0
    readonly_fields = ("created_at", "updated_at", "sent_at", "completed_at")


@admin.register(AttendanceDevice)
class AttendanceDeviceAdmin(admin.ModelAdmin):
    list_display = ("name", "company", "location", "serial_no", "communication_mode", "is_online", "last_seen_at")
    list_filter = ("company", "location", "communication_mode", "is_online")
    search_fields = ("name", "serial_no", "cloud_id", "company__name", "location__name")
    inlines = [DeviceCommandInline]


@admin.register(DeviceCommand)
class DeviceCommandAdmin(admin.ModelAdmin):
    list_display = ("device", "command_type", "status", "created_at", "sent_at", "completed_at")
    list_filter = ("status", "command_type", "device__company")
    search_fields = ("device__name", "device__serial_no", "command_type")


@admin.register(RawDeviceMessage)
class RawDeviceMessageAdmin(admin.ModelAdmin):
    list_display = ("device", "direction", "message_type", "received_at")
    list_filter = ("direction", "message_type", "device__company")
    search_fields = ("device__name", "device__serial_no", "message_type")
