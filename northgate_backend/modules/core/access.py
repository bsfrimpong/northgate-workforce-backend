from __future__ import annotations

from django.http import HttpRequest, JsonResponse

from northgate_backend.modules.companies.models import CompanyMembership
from northgate_backend.modules.companies.services import membership_effective_permissions
from northgate_backend.modules.core.supabase_auth import SupabaseAuthError, get_user_from_access_token


def get_request_access_token(request: HttpRequest) -> str:
    authorization = request.headers.get("Authorization", "")
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return request.COOKIES.get("ngw_access_token", "").strip()


def get_request_user_email(request: HttpRequest) -> str:
    cached_email = getattr(request, "_ngw_user_email", None)
    if cached_email is not None:
        return cached_email

    access_token = get_request_access_token(request)
    if not access_token:
        request._ngw_user_email = ""
        return ""

    try:
        user_payload = get_user_from_access_token(access_token)
    except SupabaseAuthError:
        request._ngw_user_email = ""
        return ""

    request._ngw_user_email = (user_payload.get("email") or "").strip().lower()
    return request._ngw_user_email


def get_request_membership(request: HttpRequest) -> CompanyMembership | None:
    raw_membership_id = (
        request.headers.get("X-Membership-Id")
        or request.GET.get("membership_id")
        or request.POST.get("membership_id")
        or request.COOKIES.get("ngw_membership_id")
    )
    user_email = get_request_user_email(request)
    if not user_email:
        return None

    queryset = (
        CompanyMembership.objects.select_related("company", "permission_profile", "auth_user")
        .prefetch_related("permission_overrides")
        .filter(email=user_email)
    )

    if raw_membership_id and str(raw_membership_id).isdigit():
        membership = queryset.filter(id=int(raw_membership_id)).first()
        if membership:
            return membership

    memberships = list(queryset)
    if not memberships:
        return None

    memberships.sort(key=lambda membership: (0 if membership.is_platform_user else 1, membership.id))
    return memberships[0]


def membership_payload(membership: CompanyMembership | None) -> dict:
    if not membership:
        return {
            "authenticated": False,
            "membership": None,
            "visible_scope": "public",
            "permissions": [],
        }

    permissions = sorted(membership_effective_permissions(membership))
    return {
        "authenticated": True,
        "membership": {
            "id": membership.id,
            "company_id": membership.company_id,
            "company_name": membership.company.name if membership.company else "",
            "role": membership.role,
            "full_name": membership.full_name,
            "email": membership.email,
            "status": membership.status,
            "is_platform_user": membership.is_platform_user,
        },
        "visible_scope": "platform" if membership.is_platform_user else "company",
        "permissions": permissions,
    }


def require_membership(
    request: HttpRequest,
    *,
    permission_code: str | None = None,
    active_only: bool = True,
) -> tuple[CompanyMembership | None, JsonResponse | None]:
    membership = get_request_membership(request)
    if not membership:
        return None, JsonResponse({"error": "membership context required"}, status=401)

    if active_only and not membership.is_active_membership:
        return None, JsonResponse({"error": "membership is not active"}, status=403)

    if permission_code:
        effective = membership_effective_permissions(membership)
        if permission_code not in effective:
            return None, JsonResponse({"error": "permission denied", "permission": permission_code}, status=403)

    return membership, None
