from django.contrib import admin

from .models import (
    Company,
    CompanyMembership,
    MembershipPermissionOverride,
    PermissionAuditLog,
    PermissionProfile,
    SupportTicket,
)


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "status", "subscription_plan", "is_trial", "approved_at", "activated_at")
    list_filter = ("status", "is_trial", "subscription_plan")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(PermissionProfile)
class PermissionProfileAdmin(admin.ModelAdmin):
    list_display = ("name", "scope", "company", "is_system_profile", "updated_at")
    list_filter = ("scope", "is_system_profile")
    search_fields = ("name", "company__name")


class MembershipPermissionOverrideInline(admin.TabularInline):
    model = MembershipPermissionOverride
    extra = 0


@admin.register(CompanyMembership)
class CompanyMembershipAdmin(admin.ModelAdmin):
    list_display = ("full_name", "email", "company", "role", "status")
    list_filter = ("role", "status", "company")
    search_fields = ("full_name", "email", "company__name")
    inlines = [MembershipPermissionOverrideInline]


@admin.register(SupportTicket)
class SupportTicketAdmin(admin.ModelAdmin):
    list_display = ("subject", "company", "status", "priority", "assigned_to", "created_at")
    list_filter = ("status", "priority", "company")
    search_fields = ("subject", "company__name")


@admin.register(PermissionAuditLog)
class PermissionAuditLogAdmin(admin.ModelAdmin):
    list_display = ("company", "action", "permission_code", "actor_membership", "target_membership", "created_at")
    list_filter = ("action", "company")
    search_fields = ("company__name", "permission_code", "actor_membership__full_name", "target_membership__full_name")
