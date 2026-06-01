from django.contrib import admin

from .models import Department, StaffDeviceProfile, StaffMember


class StaffDeviceProfileInline(admin.TabularInline):
    model = StaffDeviceProfile
    extra = 0


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "company", "location")
    list_filter = ("company", "location")
    search_fields = ("name", "code", "company__name")


@admin.register(StaffMember)
class StaffMemberAdmin(admin.ModelAdmin):
    list_display = ("full_name", "staff_id", "company", "location", "department", "employment_status")
    list_filter = ("company", "location", "department", "employment_status", "salary_mode")
    search_fields = ("full_name", "staff_id", "email", "phone", "company__name")
    inlines = [StaffDeviceProfileInline]


@admin.register(StaffDeviceProfile)
class StaffDeviceProfileAdmin(admin.ModelAdmin):
    list_display = ("staff_member", "device", "device_user_id", "privilege", "last_synced_at")
    list_filter = ("device__company", "device__location", "privilege")
    search_fields = ("staff_member__full_name", "staff_member__staff_id", "device__name", "device_user_id")
