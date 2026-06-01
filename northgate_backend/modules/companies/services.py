from __future__ import annotations

from northgate_backend.modules.companies.permissions import COMPANY_PERMISSION_CODES, permissions_for_role

from .models import CompanyMembership


def membership_effective_permissions(membership: CompanyMembership) -> set[str]:
    permissions = permissions_for_role(membership.role)

    if membership.permission_profile:
        permissions.update(membership.permission_profile.permissions_json or [])

    for override in membership.permission_overrides.all():
        if override.is_allowed:
            permissions.add(override.permission_code)
        else:
            permissions.discard(override.permission_code)

    if not membership.is_platform_user:
        permissions = {code for code in permissions if code in COMPANY_PERMISSION_CODES}

    return permissions


def membership_can_manage_company_users(membership: CompanyMembership) -> bool:
    return "company.users.manage" in membership_effective_permissions(membership)


def membership_can_manage_company_permissions(membership: CompanyMembership) -> bool:
    return "company.users.permissions.manage" in membership_effective_permissions(membership)
