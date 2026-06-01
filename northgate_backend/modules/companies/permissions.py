from __future__ import annotations

from collections.abc import Iterable

from .models import CompanyMembership


PLATFORM_PERMISSION_GROUPS: dict[str, list[str]] = {
    "platform_companies": [
        "platform.companies.view",
        "platform.companies.approve",
        "platform.companies.activate",
        "platform.companies.suspend",
        "platform.companies.deactivate",
        "platform.companies.remove",
    ],
    "platform_support": [
        "platform.support.view",
        "platform.support.assign",
        "platform.support.respond",
        "platform.support.impersonate",
    ],
    "platform_operations": [
        "platform.billing.manage",
        "platform.health.view",
        "platform.audit.view",
    ],
}

COMPANY_PERMISSION_GROUPS: dict[str, list[str]] = {
    "dashboard": [
        "company.dashboard.view",
    ],
    "locations": [
        "company.locations.view",
        "company.locations.manage",
    ],
    "devices": [
        "company.devices.view",
        "company.devices.manage",
        "company.devices.onboard",
        "company.devices.commands.manage",
    ],
    "staff": [
        "company.staff.view",
        "company.staff.manage",
        "company.staff.enroll",
    ],
    "attendance": [
        "company.attendance.view",
        "company.attendance.export",
    ],
    "payroll": [
        "company.payroll.view",
        "company.payroll.manage",
        "company.payroll.run",
    ],
    "appraisals": [
        "company.appraisals.view",
        "company.appraisals.manage",
    ],
    "reports": [
        "company.reports.view",
        "company.reports.export",
    ],
    "company_users": [
        "company.users.view",
        "company.users.manage",
        "company.users.permissions.manage",
    ],
}


ROLE_DEFAULT_PERMISSIONS: dict[str, list[str]] = {
    CompanyMembership.ROLE_PLATFORM_SUPER_ADMIN: [
        *PLATFORM_PERMISSION_GROUPS["platform_companies"],
        *PLATFORM_PERMISSION_GROUPS["platform_support"],
        *PLATFORM_PERMISSION_GROUPS["platform_operations"],
    ],
    CompanyMembership.ROLE_PLATFORM_SUPPORT_AGENT: [
        "platform.companies.view",
        "platform.support.view",
        "platform.support.assign",
        "platform.support.respond",
        "platform.health.view",
    ],
    CompanyMembership.ROLE_COMPANY_ADMIN: [
        *COMPANY_PERMISSION_GROUPS["dashboard"],
        *COMPANY_PERMISSION_GROUPS["locations"],
        *COMPANY_PERMISSION_GROUPS["devices"],
        *COMPANY_PERMISSION_GROUPS["staff"],
        *COMPANY_PERMISSION_GROUPS["attendance"],
        *COMPANY_PERMISSION_GROUPS["payroll"],
        *COMPANY_PERMISSION_GROUPS["appraisals"],
        *COMPANY_PERMISSION_GROUPS["reports"],
        *COMPANY_PERMISSION_GROUPS["company_users"],
    ],
    CompanyMembership.ROLE_HR_MANAGER: [
        "company.dashboard.view",
        "company.staff.view",
        "company.staff.manage",
        "company.staff.enroll",
        "company.attendance.view",
        "company.reports.view",
        "company.users.view",
    ],
    CompanyMembership.ROLE_PAYROLL_OFFICER: [
        "company.dashboard.view",
        "company.attendance.view",
        "company.payroll.view",
        "company.payroll.manage",
        "company.payroll.run",
        "company.reports.view",
        "company.reports.export",
    ],
    CompanyMembership.ROLE_SUPERVISOR: [
        "company.dashboard.view",
        "company.staff.view",
        "company.attendance.view",
        "company.appraisals.view",
        "company.appraisals.manage",
        "company.reports.view",
    ],
    CompanyMembership.ROLE_BRANCH_MANAGER: [
        "company.dashboard.view",
        "company.locations.view",
        "company.devices.view",
        "company.staff.view",
        "company.attendance.view",
        "company.reports.view",
    ],
    CompanyMembership.ROLE_EXECUTIVE_VIEWER: [
        "company.dashboard.view",
        "company.attendance.view",
        "company.payroll.view",
        "company.appraisals.view",
        "company.reports.view",
    ],
}


def flatten_permission_groups(groups: dict[str, list[str]]) -> list[str]:
    values: list[str] = []
    for items in groups.values():
        values.extend(items)
    return values


PLATFORM_PERMISSION_CODES = flatten_permission_groups(PLATFORM_PERMISSION_GROUPS)
COMPANY_PERMISSION_CODES = flatten_permission_groups(COMPANY_PERMISSION_GROUPS)
ALL_PERMISSION_CODES = sorted(set(PLATFORM_PERMISSION_CODES + COMPANY_PERMISSION_CODES))


def permission_catalog() -> dict[str, object]:
    return {
        "platform_groups": PLATFORM_PERMISSION_GROUPS,
        "company_groups": COMPANY_PERMISSION_GROUPS,
        "platform_permission_codes": PLATFORM_PERMISSION_CODES,
        "company_permission_codes": COMPANY_PERMISSION_CODES,
        "default_role_permissions": ROLE_DEFAULT_PERMISSIONS,
    }


def permissions_for_role(role: str) -> set[str]:
    return set(ROLE_DEFAULT_PERMISSIONS.get(role, []))


def validate_permission_codes(permission_codes: Iterable[str], *, scope: str | None = None) -> tuple[list[str], list[str]]:
    valid_pool = set(ALL_PERMISSION_CODES)
    if scope == "platform":
        valid_pool = set(PLATFORM_PERMISSION_CODES)
    elif scope == "company":
        valid_pool = set(COMPANY_PERMISSION_CODES)

    normalized = [code.strip() for code in permission_codes if code and code.strip()]
    valid = [code for code in normalized if code in valid_pool]
    invalid = [code for code in normalized if code not in valid_pool]
    return valid, invalid
