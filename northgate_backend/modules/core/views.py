import json

from django.contrib.auth import get_user_model
from django.http import HttpRequest, JsonResponse
from django.utils.text import slugify
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from northgate_backend.modules.companies.models import Company, CompanyMembership
from northgate_backend.modules.core.supabase_auth import (
    SupabaseAuthError,
    create_auth_user,
    sign_in_with_password,
)

from .access import get_request_membership, membership_payload


User = get_user_model()


def _parse_json_body(request: HttpRequest) -> dict:
    if not request.body:
        return {}
    try:
        return json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError:
        return {}


@require_GET
def session_context(request: HttpRequest) -> JsonResponse:
    membership = get_request_membership(request)
    payload = membership_payload(membership)
    if membership:
        payload["memberships"] = [
            _membership_context(item)
            for item in CompanyMembership.objects.select_related("company", "permission_profile")
            .prefetch_related("permission_overrides")
            .filter(email=membership.email)
            .order_by("id")
        ]
    else:
        payload["memberships"] = []
    return JsonResponse(payload)


def _membership_context(membership: CompanyMembership) -> dict:
    payload = membership_payload(membership)
    return payload["membership"]


@csrf_exempt
@require_GET
def logout_view(_request: HttpRequest) -> JsonResponse:
    return JsonResponse({"ok": True})


@csrf_exempt
def login_view(request: HttpRequest) -> JsonResponse:
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    payload = _parse_json_body(request)
    email = (payload.get("email") or "").strip().lower()
    password = (payload.get("password") or "").strip()
    selected_membership_id = payload.get("membership_id")

    if not email or not password:
        return JsonResponse({"error": "email and password are required"}, status=400)

    try:
        auth_payload = sign_in_with_password(email, password)
    except SupabaseAuthError as exc:
        return JsonResponse({"error": str(exc)}, status=401)

    memberships = list(
        CompanyMembership.objects.select_related("company", "permission_profile")
        .prefetch_related("permission_overrides")
        .filter(email=email)
    )
    if not memberships:
        return JsonResponse({"error": "no platform access configured for this user"}, status=403)

    if selected_membership_id:
        memberships = [membership for membership in memberships if membership.id == int(selected_membership_id)]
        if not memberships:
            return JsonResponse({"error": "requested membership not found"}, status=404)

    def membership_priority(membership: CompanyMembership) -> tuple[int, int]:
        if membership.is_platform_user:
            return (0, membership.id)
        return (1, membership.id)

    memberships.sort(key=membership_priority)
    selected_membership = memberships[0]

    if not selected_membership.is_active_membership:
        return JsonResponse({"error": "membership is not active"}, status=403)
    if (
        selected_membership.company
        and selected_membership.company.status not in {Company.STATUS_APPROVED, Company.STATUS_ACTIVE}
    ):
        return JsonResponse(
            {
                "error": "company awaiting approval",
                "company_status": selected_membership.company.status,
            },
            status=403,
        )

    return JsonResponse(
        {
            "access_token": auth_payload.get("access_token", ""),
            "refresh_token": auth_payload.get("refresh_token", ""),
            "expires_in": auth_payload.get("expires_in"),
            "membership_id": selected_membership.id,
            "selected_membership": _membership_context(selected_membership),
            "memberships": [_membership_context(membership) for membership in memberships],
        }
    )


@csrf_exempt
def company_register_view(request: HttpRequest) -> JsonResponse:
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    payload = _parse_json_body(request)
    company_name = (payload.get("company_name") or "").strip()
    company_slug = (payload.get("company_slug") or slugify(company_name)).strip()
    full_name = (payload.get("full_name") or "").strip()
    email = (payload.get("email") or "").strip().lower()
    password = (payload.get("password") or "").strip()

    if not company_name or not company_slug or not full_name or not email or not password:
        return JsonResponse(
            {"error": "company_name, full_name, email, and password are required"},
            status=400,
        )

    if Company.objects.filter(slug=company_slug).exists():
        return JsonResponse({"error": "company slug already exists"}, status=409)
    if User.objects.filter(username=email).exists() or CompanyMembership.objects.filter(email=email).exists():
        return JsonResponse({"error": "an account with this email already exists"}, status=409)
    try:
        create_auth_user(email, password, full_name=full_name)
    except SupabaseAuthError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    auth_user = User.objects.create_user(
        username=email,
        email=email,
        password=None,
        first_name=full_name.split(" ")[0],
        last_name=" ".join(full_name.split(" ")[1:]),
    )
    auth_user.set_unusable_password()
    auth_user.save(update_fields=["password"])
    company = Company.objects.create(
        name=company_name,
        slug=company_slug,
        status=Company.STATUS_PENDING,
        notes=(payload.get("notes") or "").strip(),
    )
    membership = CompanyMembership.objects.create(
        company=company,
        auth_user=auth_user,
        full_name=full_name,
        email=email,
        role=CompanyMembership.ROLE_COMPANY_ADMIN,
        status=CompanyMembership.STATUS_ACTIVE,
    )

    return JsonResponse(
        {
            "message": "Company registration submitted. Wait for platform approval before signing in.",
            "company": {
                "id": company.id,
                "name": company.name,
                "slug": company.slug,
                "status": company.status,
            },
            "membership_id": membership.id,
        },
        status=201,
    )
