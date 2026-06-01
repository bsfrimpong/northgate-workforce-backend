from django.contrib import admin

from .models import AttendanceEvent, DeviceAdminEvent, DeviceUserSnapshot


@admin.register(AttendanceEvent)
class AttendanceEventAdmin(admin.ModelAdmin):
    list_display = ("event_time", "company", "location", "device", "device_user_id", "staff_member", "verify_mode")
    list_filter = ("company", "location", "device", "verify_mode", "event_kind")
    search_fields = ("device_user_id", "staff_member__full_name", "device__name", "company__name")


@admin.register(DeviceAdminEvent)
class DeviceAdminEventAdmin(admin.ModelAdmin):
    list_display = ("event_time", "company", "location", "device", "action")
    list_filter = ("company", "location", "device")
    search_fields = ("action", "device__name", "company__name")


@admin.register(DeviceUserSnapshot)
class DeviceUserSnapshotAdmin(admin.ModelAdmin):
    list_display = ("device", "device_user_id", "name", "privilege", "staff_member", "last_seen_at")
    list_filter = ("device__company", "device__location", "privilege")
    search_fields = ("device_user_id", "name", "staff_member__full_name", "device__name")
