from __future__ import annotations

import json

from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from northgate_backend.modules.core.access import get_request_membership, require_membership
from northgate_backend.modules.companies.models import Company
from northgate_backend.modules.locations.models import Location

from .models import AttendanceDevice
from .services import build_device_onboarding_guide


def _parse_json_body(request: HttpRequest) -> dict:
    if not request.body:
        return {}
    try:
        return json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError:
        return {}


def _location_dict(location: Location) -> dict:
    return {
        "id": location.id,
        "company_id": location.company_id,
        "company_name": location.company.name,
        "name": location.name,
        "code": location.code,
        "address": location.address,
        "city": location.city,
        "region": location.region,
        "country": location.country,
        "contact_name": location.contact_name,
        "contact_phone": location.contact_phone,
    }


def _device_dict(device: AttendanceDevice, websocket_base_url: str | None = None) -> dict:
    payload = {
        "id": device.id,
        "company_id": device.company_id,
        "company_name": device.company.name,
        "location_id": device.location_id,
        "location_name": device.location.name,
        "name": device.name,
        "serial_no": device.serial_no,
        "cloud_id": device.cloud_id,
        "terminal_type": device.terminal_type,
        "firmware_version": device.firmware_version,
        "communication_mode": device.communication_mode,
        "is_online": device.is_effectively_online,
        "last_seen_at": device.last_seen_at.isoformat() if device.last_seen_at else None,
        "notes": device.notes,
    }
    if websocket_base_url:
        payload["onboarding_guide"] = build_device_onboarding_guide(device, websocket_base_url)
    return payload


@require_GET
def location_list(request: HttpRequest) -> JsonResponse:
    membership = get_request_membership(request)
    queryset = Location.objects.select_related("company").all()
    company_id = request.GET.get("company_id", "").strip()
    if membership and not membership.is_platform_user and membership.company_id:
        queryset = queryset.filter(company_id=membership.company_id)
    if company_id.isdigit():
        if membership and not membership.is_platform_user and membership.company_id != int(company_id):
            return JsonResponse({"error": "company scope mismatch"}, status=403)
        queryset = queryset.filter(company_id=int(company_id))
    return JsonResponse({"locations": [_location_dict(location) for location in queryset]})


@csrf_exempt
@require_POST
def location_create(request: HttpRequest) -> JsonResponse:
    membership, error_response = require_membership(request, permission_code="company.locations.manage")
    if error_response:
        return error_response

    payload = _parse_json_body(request)
    company_id = payload.get("company_id")
    name = (payload.get("name") or "").strip()
    code = (payload.get("code") or "").strip()
    if not company_id or not name or not code:
        return JsonResponse({"error": "company_id, name, and code are required"}, status=400)

    company = Company.objects.filter(id=company_id).first()
    if not company:
        return JsonResponse({"error": "company not found"}, status=404)
    if not membership.is_platform_user and membership.company_id != company.id:
        return JsonResponse({"error": "company scope mismatch"}, status=403)

    location = Location.objects.create(
        company=company,
        name=name,
        code=code,
        address=(payload.get("address") or "").strip(),
        city=(payload.get("city") or "").strip(),
        region=(payload.get("region") or "").strip(),
        country=(payload.get("country") or "Ghana").strip(),
        contact_name=(payload.get("contact_name") or "").strip(),
        contact_phone=(payload.get("contact_phone") or "").strip(),
    )
    return JsonResponse({"location": _location_dict(location)}, status=201)


@require_GET
def device_list(request: HttpRequest) -> JsonResponse:
    membership = get_request_membership(request)
    queryset = AttendanceDevice.objects.select_related("company", "location").all()
    company_id = request.GET.get("company_id", "").strip()
    location_id = request.GET.get("location_id", "").strip()
    if membership and not membership.is_platform_user and membership.company_id:
        queryset = queryset.filter(company_id=membership.company_id)
    if company_id.isdigit():
        if membership and not membership.is_platform_user and membership.company_id != int(company_id):
            return JsonResponse({"error": "company scope mismatch"}, status=403)
        queryset = queryset.filter(company_id=int(company_id))
    if location_id.isdigit():
        queryset = queryset.filter(location_id=int(location_id))

    websocket_base_url = request.GET.get("websocket_base_url", "").strip() or None
    return JsonResponse({"devices": [_device_dict(device, websocket_base_url) for device in queryset]})


@csrf_exempt
@require_POST
def device_create(request: HttpRequest) -> JsonResponse:
    membership, error_response = require_membership(request, permission_code="company.devices.manage")
    if error_response:
        return error_response

    payload = _parse_json_body(request)
    company_id = payload.get("company_id")
    location_id = payload.get("location_id")
    name = (payload.get("name") or "").strip()
    serial_no = (payload.get("serial_no") or "").strip()
    if not company_id or not location_id or not name or not serial_no:
        return JsonResponse({"error": "company_id, location_id, name, and serial_no are required"}, status=400)

    company = Company.objects.filter(id=company_id).first()
    if not company:
        return JsonResponse({"error": "company not found"}, status=404)
    if not membership.is_platform_user and membership.company_id != company.id:
        return JsonResponse({"error": "company scope mismatch"}, status=403)

    location = Location.objects.filter(id=location_id, company=company).first()
    if not location:
        return JsonResponse({"error": "location not found for company"}, status=404)

    device = AttendanceDevice.objects.create(
        company=company,
        location=location,
        name=name,
        serial_no=serial_no,
        cloud_id=(payload.get("cloud_id") or "").strip(),
        terminal_type=(payload.get("terminal_type") or "").strip(),
        firmware_version=(payload.get("firmware_version") or "").strip(),
        communication_mode=(payload.get("communication_mode") or AttendanceDevice.MODE_WEBSOCKET).strip(),
        websocket_path_hint=(payload.get("websocket_path_hint") or "/devicews").strip(),
        notes=(payload.get("notes") or "").strip(),
    )

    websocket_base_url = (payload.get("websocket_base_url") or "").strip() or "wss://api.yourdomain.com/devicews"
    return JsonResponse(
        {
            "device": _device_dict(device, websocket_base_url),
        },
        status=201,
    )


@require_GET
def device_onboarding_guide(request: HttpRequest, device_id: int) -> JsonResponse:
    device = AttendanceDevice.objects.select_related("company", "location").filter(id=device_id).first()
    if not device:
        return JsonResponse({"error": "device not found"}, status=404)

    membership = get_request_membership(request)
    if membership and not membership.is_platform_user and membership.company_id != device.company_id:
        return JsonResponse({"error": "company scope mismatch"}, status=403)

    websocket_base_url = request.GET.get("websocket_base_url", "").strip() or "wss://api.yourdomain.com/devicews"
    return JsonResponse({"guide": build_device_onboarding_guide(device, websocket_base_url)})
