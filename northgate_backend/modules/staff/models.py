from django.db import models

from northgate_backend.modules.companies.models import Company
from northgate_backend.modules.core.models import TimeStampedModel
from northgate_backend.modules.devices.models import AttendanceDevice
from northgate_backend.modules.locations.models import Location


class Department(TimeStampedModel):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="departments")
    location = models.ForeignKey(
        Location,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="departments",
    )
    name = models.CharField(max_length=180)
    code = models.CharField(max_length=50)

    class Meta:
        ordering = ["company__name", "name"]
        unique_together = ("company", "code")

    def __str__(self) -> str:
        return f"{self.company.name} - {self.name}"


class StaffMember(TimeStampedModel):
    STATUS_ACTIVE = "active"
    STATUS_INACTIVE = "inactive"
    STATUS_SUSPENDED = "suspended"
    STATUS_ARCHIVED = "archived"
    STATUS_CHOICES = [
        (STATUS_ACTIVE, "Active"),
        (STATUS_INACTIVE, "Inactive"),
        (STATUS_SUSPENDED, "Suspended"),
        (STATUS_ARCHIVED, "Archived"),
    ]

    SALARY_MODE_HOURLY = "hourly"
    SALARY_MODE_FIXED = "fixed"
    SALARY_MODE_CHOICES = [
        (SALARY_MODE_HOURLY, "Hourly"),
        (SALARY_MODE_FIXED, "Fixed"),
    ]

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="staff_members")
    location = models.ForeignKey(Location, on_delete=models.CASCADE, related_name="staff_members")
    department = models.ForeignKey(
        Department,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="staff_members",
    )
    staff_id = models.CharField(max_length=100)
    full_name = models.CharField(max_length=200)
    role_title = models.CharField(max_length=150, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=50, blank=True)
    employment_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    salary_mode = models.CharField(max_length=20, choices=SALARY_MODE_CHOICES, default=SALARY_MODE_HOURLY)
    monthly_salary = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    hourly_rate = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    supervisor = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="direct_reports",
    )

    class Meta:
        ordering = ["company__name", "full_name"]
        unique_together = (
            ("company", "staff_id"),
            ("company", "email"),
        )

    def __str__(self) -> str:
        return f"{self.full_name} ({self.company.name})"


class StaffDeviceProfile(TimeStampedModel):
    PRIVILEGE_USER = "User"
    PRIVILEGE_ADMIN = "Admin"
    PRIVILEGE_CHOICES = [
        (PRIVILEGE_USER, "User"),
        (PRIVILEGE_ADMIN, "Admin"),
    ]

    staff_member = models.ForeignKey(StaffMember, on_delete=models.CASCADE, related_name="device_profiles")
    device = models.ForeignKey(AttendanceDevice, on_delete=models.CASCADE, related_name="staff_profiles")
    device_user_id = models.CharField(max_length=100)
    privilege = models.CharField(max_length=50, choices=PRIVILEGE_CHOICES, default=PRIVILEGE_USER)
    last_synced_at = models.DateTimeField(null=True, blank=True)
    last_enrollment_command_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["staff_member__full_name", "device__name"]
        unique_together = (
            ("staff_member", "device"),
            ("device", "device_user_id"),
        )

    def __str__(self) -> str:
        return f"{self.staff_member.full_name} on {self.device.name}"
