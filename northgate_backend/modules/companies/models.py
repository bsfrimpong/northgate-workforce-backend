from django.conf import settings
from django.db import models
from django.utils import timezone

from northgate_backend.modules.core.models import TimeStampedModel


class Company(TimeStampedModel):
    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_ACTIVE = "active"
    STATUS_SUSPENDED = "suspended"
    STATUS_DEACTIVATED = "deactivated"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_ACTIVE, "Active"),
        (STATUS_SUSPENDED, "Suspended"),
        (STATUS_DEACTIVATED, "Deactivated"),
    ]

    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200, unique=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    timezone = models.CharField(max_length=100, default="Africa/Accra")
    currency_code = models.CharField(max_length=10, default="USD")
    pay_mode_default = models.CharField(max_length=20, default="hourly")
    grace_period_minutes = models.PositiveIntegerField(default=0)
    standard_day_hours = models.DecimalField(max_digits=5, decimal_places=2, default=8)
    overtime_multiplier = models.DecimalField(max_digits=4, decimal_places=2, default=1.50)
    approved_at = models.DateTimeField(null=True, blank=True)
    activated_at = models.DateTimeField(null=True, blank=True)
    suspended_at = models.DateTimeField(null=True, blank=True)
    is_trial = models.BooleanField(default=True)
    subscription_plan = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    @property
    def can_operate_devices(self) -> bool:
        return self.status == self.STATUS_ACTIVE


class PermissionProfile(TimeStampedModel):
    SCOPE_PLATFORM = "platform"
    SCOPE_COMPANY = "company"
    SCOPE_CHOICES = [
        (SCOPE_PLATFORM, "Platform"),
        (SCOPE_COMPANY, "Company"),
    ]

    company = models.ForeignKey(
        Company,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="permission_profiles",
    )
    name = models.CharField(max_length=150)
    scope = models.CharField(max_length=20, choices=SCOPE_CHOICES)
    permissions_json = models.JSONField(default=list, blank=True)
    is_system_profile = models.BooleanField(default=False)

    class Meta:
        ordering = ["scope", "name"]
        unique_together = ("company", "name", "scope")

    def __str__(self) -> str:
        prefix = "Platform" if self.scope == self.SCOPE_PLATFORM else (self.company.name if self.company else "Company")
        return f"{prefix}: {self.name}"


class CompanyMembership(TimeStampedModel):
    ROLE_PLATFORM_SUPER_ADMIN = "platform_super_admin"
    ROLE_PLATFORM_SUPPORT_AGENT = "platform_support_agent"
    ROLE_COMPANY_ADMIN = "company_admin"
    ROLE_HR_MANAGER = "hr_manager"
    ROLE_PAYROLL_OFFICER = "payroll_officer"
    ROLE_SUPERVISOR = "supervisor"
    ROLE_BRANCH_MANAGER = "branch_manager"
    ROLE_EXECUTIVE_VIEWER = "executive_viewer"
    ROLE_CHOICES = [
        (ROLE_PLATFORM_SUPER_ADMIN, "Platform Super Admin"),
        (ROLE_PLATFORM_SUPPORT_AGENT, "Platform Support Agent"),
        (ROLE_COMPANY_ADMIN, "Company Admin"),
        (ROLE_HR_MANAGER, "HR Manager"),
        (ROLE_PAYROLL_OFFICER, "Payroll Officer"),
        (ROLE_SUPERVISOR, "Supervisor"),
        (ROLE_BRANCH_MANAGER, "Branch Manager"),
        (ROLE_EXECUTIVE_VIEWER, "Executive Viewer"),
    ]

    STATUS_INVITED = "invited"
    STATUS_ACTIVE = "active"
    STATUS_SUSPENDED = "suspended"
    STATUS_DISABLED = "disabled"
    STATUS_CHOICES = [
        (STATUS_INVITED, "Invited"),
        (STATUS_ACTIVE, "Active"),
        (STATUS_SUSPENDED, "Suspended"),
        (STATUS_DISABLED, "Disabled"),
    ]

    company = models.ForeignKey(
        Company,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="memberships",
        help_text="Null only for platform-level memberships.",
    )
    auth_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="company_memberships",
    )
    full_name = models.CharField(max_length=200)
    email = models.EmailField()
    role = models.CharField(max_length=50, choices=ROLE_CHOICES)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_INVITED)
    permission_profile = models.ForeignKey(
        PermissionProfile,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="memberships",
    )

    class Meta:
        ordering = ["full_name", "id"]
        unique_together = ("company", "auth_user", "role")

    def __str__(self) -> str:
        company_name = self.company.name if self.company else "Platform"
        return f"{self.full_name} ({company_name})"

    @property
    def is_platform_user(self) -> bool:
        return self.role in {
            self.ROLE_PLATFORM_SUPER_ADMIN,
            self.ROLE_PLATFORM_SUPPORT_AGENT,
        }

    @property
    def is_active_membership(self) -> bool:
        return self.status == self.STATUS_ACTIVE


class MembershipPermissionOverride(TimeStampedModel):
    company_membership = models.ForeignKey(
        CompanyMembership,
        on_delete=models.CASCADE,
        related_name="permission_overrides",
    )
    permission_code = models.CharField(max_length=120)
    is_allowed = models.BooleanField(default=True)

    class Meta:
        ordering = ["permission_code"]
        unique_together = ("company_membership", "permission_code")

    def __str__(self) -> str:
        state = "allow" if self.is_allowed else "deny"
        return f"{self.company_membership.full_name}: {self.permission_code} ({state})"


class PermissionAuditLog(TimeStampedModel):
    ACTION_PROFILE_CREATED = "profile_created"
    ACTION_PROFILE_UPDATED = "profile_updated"
    ACTION_MEMBERSHIP_CREATED = "membership_created"
    ACTION_MEMBERSHIP_ROLE_CHANGED = "membership_role_changed"
    ACTION_PERMISSION_GRANTED = "permission_granted"
    ACTION_PERMISSION_REVOKED = "permission_revoked"
    ACTION_CHOICES = [
        (ACTION_PROFILE_CREATED, "Profile Created"),
        (ACTION_PROFILE_UPDATED, "Profile Updated"),
        (ACTION_MEMBERSHIP_CREATED, "Membership Created"),
        (ACTION_MEMBERSHIP_ROLE_CHANGED, "Membership Role Changed"),
        (ACTION_PERMISSION_GRANTED, "Permission Granted"),
        (ACTION_PERMISSION_REVOKED, "Permission Revoked"),
    ]

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="permission_audit_logs")
    actor_membership = models.ForeignKey(
        CompanyMembership,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="permission_actions_made",
    )
    target_membership = models.ForeignKey(
        CompanyMembership,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="permission_actions_received",
    )
    permission_profile = models.ForeignKey(
        PermissionProfile,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_logs",
    )
    action = models.CharField(max_length=50, choices=ACTION_CHOICES)
    permission_code = models.CharField(max_length=120, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.company.name}: {self.action}"


class SupportTicket(TimeStampedModel):
    STATUS_OPEN = "open"
    STATUS_IN_PROGRESS = "in_progress"
    STATUS_RESOLVED = "resolved"
    STATUS_CLOSED = "closed"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Open"),
        (STATUS_IN_PROGRESS, "In Progress"),
        (STATUS_RESOLVED, "Resolved"),
        (STATUS_CLOSED, "Closed"),
    ]

    PRIORITY_LOW = "low"
    PRIORITY_MEDIUM = "medium"
    PRIORITY_HIGH = "high"
    PRIORITY_URGENT = "urgent"
    PRIORITY_CHOICES = [
        (PRIORITY_LOW, "Low"),
        (PRIORITY_MEDIUM, "Medium"),
        (PRIORITY_HIGH, "High"),
        (PRIORITY_URGENT, "Urgent"),
    ]

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="support_tickets")
    subject = models.CharField(max_length=255)
    category = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN)
    priority = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default=PRIORITY_MEDIUM)
    assigned_to = models.ForeignKey(
        CompanyMembership,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_tickets",
    )
    created_by = models.ForeignKey(
        CompanyMembership,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_tickets",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.company.name}: {self.subject}"

    def mark_resolved(self) -> None:
        self.status = self.STATUS_RESOLVED
        self.resolved_at = timezone.now()
