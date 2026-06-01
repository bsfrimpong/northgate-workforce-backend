from __future__ import annotations

import json

from django.contrib.auth import get_user_model
from django.http import HttpRequest, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from northgate_backend.modules.core.access import get_request_membership, require_membership

from .models import (
    Company,
    CompanyMembership,
    MembershipPermissionOverride,
    PermissionAuditLog,
    PermissionProfile,
    SupportTicket,
)
from .permissions import (
    COMPANY_PERMISSION_CODES,
    permission_catalog,
    validate_permission_codes,
)
from .services import membership_effective_permissions


User = get_user_model()


def _parse_json_body(request: HttpRequest) -> dict:
    if not request.body:
        return {}
    try:
        return json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError:
        return {}


def _company_dict(company: Company) -> dict:
    return {
        "id": company.id,
        "name": company.name,
        "slug": company.slug,
        "status": company.status,
        "timezone": company.timezone,
        "currency_code": company.currency_code,
        "subscription_plan": company.subscription_plan,
        "is_trial": company.is_trial,
        "can_operate_devices": company.can_operate_devices,
        "approved_at": company.approved_at.isoformat() if company.approved_at else None,
        "activated_at": company.activated_at.isoformat() if company.activated_at else None,
        "suspended_at": company.suspended_at.isoformat() if company.suspended_at else None,
        "notes": company.notes,
    }


def _permission_profile_dict(profile: PermissionProfile) -> dict:
    return {
        "id": profile.id,
        "company_id": profile.company_id,
        "name": profile.name,
        "scope": profile.scope,
        "permissions": profile.permissions_json or [],
        "is_system_profile": profile.is_system_profile,
    }


def _membership_dict(membership: CompanyMembership) -> dict:
    return {
        "id": membership.id,
        "company_id": membership.company_id,
        "full_name": membership.full_name,
        "email": membership.email,
        "role": membership.role,
        "status": membership.status,
        "is_platform_user": membership.is_platform_user,
        "permission_profile_id": membership.permission_profile_id,
        "permission_profile_name": membership.permission_profile.name if membership.permission_profile else "",
        "effective_permissions": sorted(membership_effective_permissions(membership)),
        "permission_overrides": [
            {
                "permission_code": override.permission_code,
                "is_allowed": override.is_allowed,
            }
            for override in membership.permission_overrides.all()
        ],
    }


def _support_ticket_dict(ticket: SupportTicket) -> dict:
    return {
        "id": ticket.id,
        "company_id": ticket.company_id,
        "subject": ticket.subject,
        "category": ticket.category,
        "status": ticket.status,
        "priority": ticket.priority,
        "assigned_to_id": ticket.assigned_to_id,
        "created_by_id": ticket.created_by_id,
        "resolved_at": ticket.resolved_at.isoformat() if ticket.resolved_at else None,
        "created_at": ticket.created_at.isoformat(),
    }


def _resolve_actor_membership(payload: dict, *, company: Company | None = None) -> CompanyMembership | None:
    actor_membership_id = payload.get("actor_membership_id")
    if not actor_membership_id:
        return None
    queryset = CompanyMembership.objects.select_related("company", "permission_profile").prefetch_related(
        "permission_overrides"
    )
    membership = queryset.filter(id=actor_membership_id).first()
    if membership and company and membership.company_id not in {None, company.id}:
        return None
    return membership


def _require_platform_super_admin(actor_membership: CompanyMembership | None) -> tuple[bool, JsonResponse | None]:
    if not actor_membership or actor_membership.role != CompanyMembership.ROLE_PLATFORM_SUPER_ADMIN:
        return False, JsonResponse({"error": "platform super admin required"}, status=403)
    if not actor_membership.is_active_membership:
        return False, JsonResponse({"error": "actor membership is not active"}, status=403)
    return True, None


def _require_company_admin(actor_membership: CompanyMembership | None, company: Company) -> tuple[bool, JsonResponse | None]:
    if not actor_membership:
        return False, JsonResponse({"error": "company membership required"}, status=403)
    if actor_membership.company_id != company.id:
        return False, JsonResponse({"error": "actor membership does not belong to company"}, status=403)
    if actor_membership.role != CompanyMembership.ROLE_COMPANY_ADMIN:
        return False, JsonResponse({"error": "company admin required"}, status=403)
    if not actor_membership.is_active_membership:
        return False, JsonResponse({"error": "actor membership is not active"}, status=403)
    return True, None


@require_GET
def company_list(request: HttpRequest) -> JsonResponse:
    membership = get_request_membership(request)
    queryset = Company.objects.all()
    if membership and not membership.is_platform_user and membership.company_id:
        queryset = queryset.filter(id=membership.company_id)
    return JsonResponse({"companies": [_company_dict(company) for company in queryset]})


@csrf_exempt
@require_POST
def company_create(request: HttpRequest) -> JsonResponse:
    actor_membership, error_response = require_membership(
        request,
        permission_code="platform.companies.approve",
    )
    if error_response:
        return error_response

    payload = _parse_json_body(request)
    name = (payload.get("name") or "").strip()
    slug = (payload.get("slug") or "").strip()
    if not name or not slug:
        return JsonResponse({"error": "name and slug are required"}, status=400)

    company = Company.objects.create(
        name=name,
        slug=slug,
        timezone=(payload.get("timezone") or "Africa/Accra").strip(),
        currency_code=(payload.get("currency_code") or "USD").strip(),
        pay_mode_default=(payload.get("pay_mode_default") or "hourly").strip(),
        subscription_plan=(payload.get("subscription_plan") or "").strip(),
        is_trial=bool(payload.get("is_trial", True)),
        notes=(payload.get("notes") or "").strip(),
    )
    PermissionAuditLog.objects.create(
        company=company,
        actor_membership=actor_membership,
        action=PermissionAuditLog.ACTION_PROFILE_CREATED,
        notes=f"Created company shell {company.name}",
    )
    return JsonResponse({"company": _company_dict(company)}, status=201)


@require_GET
def permission_catalog_view(_request: HttpRequest) -> JsonResponse:
    return JsonResponse(permission_catalog())


@csrf_exempt
@require_POST
def company_status_update(request: HttpRequest, company_id: int) -> JsonResponse:
    company = Company.objects.filter(id=company_id).first()
    if not company:
        return JsonResponse({"error": "company not found"}, status=404)

    actor_membership, error_response = require_membership(request)
    if error_response:
        return error_response
    allowed, response = _require_platform_super_admin(actor_membership)
    if not allowed:
        return response

    payload = _parse_json_body(request)

    status = (payload.get("status") or "").strip()
    if status not in dict(Company.STATUS_CHOICES):
        return JsonResponse({"error": "invalid company status"}, status=400)

    required_permission_map = {
        Company.STATUS_APPROVED: "platform.companies.approve",
        Company.STATUS_ACTIVE: "platform.companies.activate",
        Company.STATUS_SUSPENDED: "platform.companies.suspend",
        Company.STATUS_DEACTIVATED: "platform.companies.deactivate",
    }
    required_permission = required_permission_map.get(status)
    if required_permission:
        effective_permissions = membership_effective_permissions(actor_membership)
        if required_permission not in effective_permissions:
            return JsonResponse(
                {
                    "error": "permission denied",
                    "permission": required_permission,
                },
                status=403,
            )

    company.status = status
    now = timezone.now()
    if status == Company.STATUS_APPROVED and not company.approved_at:
        company.approved_at = now
    if status == Company.STATUS_ACTIVE and not company.activated_at:
        company.activated_at = now
    if status == Company.STATUS_SUSPENDED:
        company.suspended_at = now
    if status in {Company.STATUS_APPROVED, Company.STATUS_ACTIVE}:
        company.suspended_at = None
    company.save(
        update_fields=[
            "status",
            "approved_at",
            "activated_at",
            "suspended_at",
            "updated_at",
        ]
    )
    return JsonResponse({"company": _company_dict(company)})


@require_GET
def permission_profile_list(request: HttpRequest, company_id: int) -> JsonResponse:
    company = Company.objects.filter(id=company_id).first()
    if not company:
        return JsonResponse({"error": "company not found"}, status=404)

    membership, error_response = require_membership(request, permission_code="company.users.view")
    if error_response:
        return error_response
    if not membership.is_platform_user and membership.company_id != company.id:
        return JsonResponse({"error": "company scope mismatch"}, status=403)

    queryset = PermissionProfile.objects.filter(company=company, scope=PermissionProfile.SCOPE_COMPANY)
    return JsonResponse({"permission_profiles": [_permission_profile_dict(profile) for profile in queryset]})


@csrf_exempt
@require_POST
def permission_profile_create(request: HttpRequest, company_id: int) -> JsonResponse:
    payload = _parse_json_body(request)
    company = Company.objects.filter(id=company_id).first()
    if not company:
        return JsonResponse({"error": "company not found"}, status=404)

    actor_membership = _resolve_actor_membership(payload, company=company)
    allowed, response = _require_company_admin(actor_membership, company)
    if not allowed:
        return response

    name = (payload.get("name") or "").strip()
    requested_permissions = payload.get("permissions") or []
    if not name:
        return JsonResponse({"error": "name is required"}, status=400)

    valid_permissions, invalid_permissions = validate_permission_codes(requested_permissions, scope="company")
    if invalid_permissions:
        return JsonResponse({"error": "invalid permission codes", "invalid_permissions": invalid_permissions}, status=400)

    profile = PermissionProfile.objects.create(
        company=company,
        name=name,
        scope=PermissionProfile.SCOPE_COMPANY,
        permissions_json=valid_permissions,
    )
    PermissionAuditLog.objects.create(
        company=company,
        actor_membership=actor_membership,
        permission_profile=profile,
        action=PermissionAuditLog.ACTION_PROFILE_CREATED,
        notes=f"Created profile {profile.name}",
    )
    return JsonResponse({"permission_profile": _permission_profile_dict(profile)}, status=201)


@require_GET
def membership_list(request: HttpRequest, company_id: int) -> JsonResponse:
    company = Company.objects.filter(id=company_id).first()
    if not company:
        return JsonResponse({"error": "company not found"}, status=404)

    membership, error_response = require_membership(request, permission_code="company.users.view")
    if error_response:
        return error_response
    if not membership.is_platform_user and membership.company_id != company.id:
        return JsonResponse({"error": "company scope mismatch"}, status=403)

    queryset = (
        CompanyMembership.objects.filter(company=company)
        .select_related("company", "permission_profile")
        .prefetch_related("permission_overrides")
    )
    return JsonResponse({"memberships": [_membership_dict(membership) for membership in queryset]})


@csrf_exempt
@require_POST
def membership_create(request: HttpRequest, company_id: int) -> JsonResponse:
    payload = _parse_json_body(request)
    company = Company.objects.filter(id=company_id).first()
    if not company:
        return JsonResponse({"error": "company not found"}, status=404)

    actor_membership = _resolve_actor_membership(payload, company=company)
    allowed, response = _require_company_admin(actor_membership, company)
    if not allowed:
        return response

    full_name = (payload.get("full_name") or "").strip()
    email = (payload.get("email") or "").strip().lower()
    role = (payload.get("role") or "").strip()
    if not full_name or not email or role not in dict(CompanyMembership.ROLE_CHOICES):
        return JsonResponse({"error": "full_name, email, and valid role are required"}, status=400)
    if role in {
        CompanyMembership.ROLE_PLATFORM_SUPER_ADMIN,
        CompanyMembership.ROLE_PLATFORM_SUPPORT_AGENT,
    }:
        return JsonResponse({"error": "platform roles cannot be assigned inside a company"}, status=400)

    auth_user, _created = User.objects.get_or_create(
        username=email,
        defaults={
            "email": email,
            "first_name": full_name.split(" ")[0],
            "last_name": " ".join(full_name.split(" ")[1:]),
        },
    )
    if auth_user.email != email:
        auth_user.email = email
        auth_user.save(update_fields=["email"])

    permission_profile = None
    permission_profile_id = payload.get("permission_profile_id")
    if permission_profile_id:
        permission_profile = PermissionProfile.objects.filter(
            id=permission_profile_id,
            company=company,
            scope=PermissionProfile.SCOPE_COMPANY,
        ).first()
        if not permission_profile:
            return JsonResponse({"error": "permission profile not found for company"}, status=404)

    membership = CompanyMembership.objects.create(
        company=company,
        auth_user=auth_user,
        full_name=full_name,
        email=email,
        role=role,
        status=(payload.get("status") or CompanyMembership.STATUS_INVITED).strip(),
        permission_profile=permission_profile,
    )

    PermissionAuditLog.objects.create(
        company=company,
        actor_membership=actor_membership,
        target_membership=membership,
        permission_profile=permission_profile,
        action=PermissionAuditLog.ACTION_MEMBERSHIP_CREATED,
        notes=f"Created membership for {membership.email}",
    )
    membership = (
        CompanyMembership.objects.select_related("company", "permission_profile")
        .prefetch_related("permission_overrides")
        .get(id=membership.id)
    )
    return JsonResponse({"membership": _membership_dict(membership)}, status=201)


@csrf_exempt
@require_POST
def membership_permissions_update(request: HttpRequest, membership_id: int) -> JsonResponse:
    payload = _parse_json_body(request)
    membership = (
        CompanyMembership.objects.select_related("company", "permission_profile")
        .prefetch_related("permission_overrides")
        .filter(id=membership_id)
        .first()
    )
    if not membership or not membership.company:
        return JsonResponse({"error": "company membership not found"}, status=404)

    actor_membership = _resolve_actor_membership(payload, company=membership.company)
    allowed, response = _require_company_admin(actor_membership, membership.company)
    if not allowed:
        return response

    requested_overrides = payload.get("permission_overrides") or []
    normalized_overrides: list[tuple[str, bool]] = []
    invalid_permissions: list[str] = []
    for item in requested_overrides:
        permission_code = (item.get("permission_code") or "").strip()
        if permission_code not in COMPANY_PERMISSION_CODES:
            invalid_permissions.append(permission_code)
            continue
        normalized_overrides.append((permission_code, bool(item.get("is_allowed", True))))

    if invalid_permissions:
        return JsonResponse({"error": "invalid permission codes", "invalid_permissions": invalid_permissions}, status=400)

    existing = {override.permission_code: override for override in membership.permission_overrides.all()}
    requested_codes = {permission_code for permission_code, _allowed in normalized_overrides}

    for permission_code, is_allowed in normalized_overrides:
        if permission_code in existing:
            override = existing[permission_code]
            if override.is_allowed != is_allowed:
                override.is_allowed = is_allowed
                override.save(update_fields=["is_allowed", "updated_at"])
        else:
            MembershipPermissionOverride.objects.create(
                company_membership=membership,
                permission_code=permission_code,
                is_allowed=is_allowed,
            )
        PermissionAuditLog.objects.create(
            company=membership.company,
            actor_membership=actor_membership,
            target_membership=membership,
            action=(
                PermissionAuditLog.ACTION_PERMISSION_GRANTED
                if is_allowed
                else PermissionAuditLog.ACTION_PERMISSION_REVOKED
            ),
            permission_code=permission_code,
        )

    for permission_code, override in existing.items():
        if permission_code not in requested_codes:
            override.delete()

    membership = (
        CompanyMembership.objects.select_related("company", "permission_profile")
        .prefetch_related("permission_overrides")
        .get(id=membership.id)
    )
    return JsonResponse({"membership": _membership_dict(membership)})


@require_GET
def support_ticket_list(request: HttpRequest, company_id: int) -> JsonResponse:
    company = Company.objects.filter(id=company_id).first()
    if not company:
        return JsonResponse({"error": "company not found"}, status=404)

    membership, error_response = require_membership(request)
    if error_response:
        return error_response
    if not membership.is_platform_user and membership.company_id != company.id:
        return JsonResponse({"error": "company scope mismatch"}, status=403)

    queryset = SupportTicket.objects.filter(company=company)
    return JsonResponse({"support_tickets": [_support_ticket_dict(ticket) for ticket in queryset]})


@csrf_exempt
@require_POST
def support_ticket_create(request: HttpRequest, company_id: int) -> JsonResponse:
    payload = _parse_json_body(request)
    company = Company.objects.filter(id=company_id).first()
    if not company:
        return JsonResponse({"error": "company not found"}, status=404)

    actor_membership = _resolve_actor_membership(payload, company=company)
    subject = (payload.get("subject") or "").strip()
    if not subject:
        return JsonResponse({"error": "subject is required"}, status=400)

    ticket = SupportTicket.objects.create(
        company=company,
        subject=subject,
        category=(payload.get("category") or "").strip(),
        priority=(payload.get("priority") or SupportTicket.PRIORITY_MEDIUM).strip(),
        created_by=actor_membership,
    )
    return JsonResponse({"support_ticket": _support_ticket_dict(ticket)}, status=201)
