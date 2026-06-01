import json
import base64

from django.http import HttpRequest, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from northgate_backend.modules.attendance.models import DeviceUserSnapshot
from northgate_backend.modules.core.access import get_request_membership, require_membership
from northgate_backend.modules.companies.models import Company
from northgate_backend.modules.devices.models import AttendanceDevice, DeviceCommand
from northgate_backend.modules.locations.models import Location

from .models import Department, StaffDeviceProfile, StaffMember


def _parse_json_body(request: HttpRequest) -> dict:
    if not request.body:
        return {}
    try:
        return json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError:
        return {}


def _department_dict(department: Department) -> dict:
    return {
        "id": department.id,
        "company_id": department.company_id,
        "location_id": department.location_id,
        "name": department.name,
        "code": department.code,
    }


def _staff_profile_dict(profile: StaffDeviceProfile) -> dict:
    return {
        "id": profile.id,
        "device_id": profile.device_id,
        "device_name": profile.device.name,
        "device_user_id": profile.device_user_id,
        "privilege": profile.privilege,
        "last_synced_at": profile.last_synced_at.isoformat() if profile.last_synced_at else None,
        "last_enrollment_command_at": (
            profile.last_enrollment_command_at.isoformat() if profile.last_enrollment_command_at else None
        ),
    }


def _staff_dict(staff: StaffMember) -> dict:
    return {
        "id": staff.id,
        "company_id": staff.company_id,
        "company_name": staff.company.name,
        "location_id": staff.location_id,
        "location_name": staff.location.name,
        "department_id": staff.department_id,
        "department_name": staff.department.name if staff.department else "",
        "staff_id": staff.staff_id,
        "full_name": staff.full_name,
        "role_title": staff.role_title,
        "email": staff.email,
        "phone": staff.phone,
        "employment_status": staff.employment_status,
        "salary_mode": staff.salary_mode,
        "monthly_salary": float(staff.monthly_salary),
        "hourly_rate": float(staff.hourly_rate),
        "supervisor_id": staff.supervisor_id,
        "supervisor_name": staff.supervisor.full_name if staff.supervisor else "",
        "device_profiles": [_staff_profile_dict(profile) for profile in staff.device_profiles.select_related("device").all()],
    }


def _encode_base64_utf16_capsule(value: str, max_chars: int = 12) -> str:
    safe_value = (value or "")[:max_chars]
    binary = safe_value.encode("utf-16le")
    capsule = binary + (b"\x00" * (((24 + 1) * 2) - len(binary)))
    return base64.b64encode(capsule).decode("ascii")


def _normalized_device_user_ids(value: str) -> list[str]:
    raw = (value or "").strip()
    if not raw:
        return []
    normalized = raw.lstrip("0") or "0"
    variants = [raw]
    if normalized not in variants:
        variants.append(normalized)
    return variants


def _normalize_terminal_user_id(value: str) -> str:
    raw = (value or "").strip()
    if raw.isdigit():
        return raw.lstrip("0") or "0"
    return raw


def _is_current_staff_member(staff: StaffMember | None) -> bool:
    return bool(staff and staff.employment_status != StaffMember.STATUS_ARCHIVED)


def _build_set_user_payload(profile: StaffDeviceProfile, staff: StaffMember, password: str) -> str:
    encoded_name = _encode_base64_utf16_capsule(staff.full_name)
    return (
        "<Message>"
        "<Request>SetUserData</Request>"
        f"<UserID>{profile.device_user_id}</UserID>"
        "<Type>Set</Type>"
        f"<Name>{encoded_name}</Name>"
        "<Depart>0</Depart>"
        f"<Privilege>{profile.privilege}</Privilege>"
        "<Enabled>Yes</Enabled>"
        "<TimeSet1>0</TimeSet1>"
        "<UserPeriod_Used>No</UserPeriod_Used>"
        "<UserPeriod_Start>257</UserPeriod_Start>"
        "<UserPeriod_End>257</UserPeriod_End>"
        f"<PWD>{password}</PWD>"
        "</Message>"
    )


def _build_remote_enroll_payload(profile: StaffDeviceProfile, enroll_type: str) -> str:
    normalized = (enroll_type or "FP").strip().upper()
    if normalized == "FINGERPRINT":
        normalized = "FP"

    payload = (
        "<Message>"
        "<Request>RemoteEnroll</Request>"
        f"<UserID>{profile.device_user_id}</UserID>"
        f"<Backup>RemoteEnroll{normalized}</Backup>"
    )
    if normalized == "FP":
        payload += "<FingerNo>0</FingerNo>"
    payload += "</Message>"
    return payload


def _queue_full_device_user_sync(device: AttendanceDevice) -> bool:
    payload = "<Message><Request>GetNextUserDataExt</Request><UserID>0</UserID></Message>"
    active_statuses = [DeviceCommand.STATUS_QUEUED, DeviceCommand.STATUS_SENT]
    if DeviceCommand.objects.filter(
        device=device,
        command_type="GetNextUserDataExt",
        payload=payload,
        status__in=active_statuses,
    ).exists():
        return False

    DeviceCommand.objects.create(
        device=device,
        command_type="GetNextUserDataExt",
        payload=payload,
    )
    return True


def _reset_device_user_snapshot_cache(device: AttendanceDevice) -> int:
    deleted_count, _ = DeviceUserSnapshot.objects.filter(device=device).delete()
    return deleted_count


def _import_device_snapshots(device: AttendanceDevice) -> tuple[int, int, int]:
    imported_staff = 0
    linked_profiles = 0
    linked_snapshots = 0

    snapshots = DeviceUserSnapshot.objects.select_related("staff_member").filter(device=device).order_by("device_user_id")
    for snapshot in snapshots:
        profile = None
        for candidate_id in _normalized_device_user_ids(snapshot.device_user_id):
            profile = StaffDeviceProfile.objects.select_related("staff_member").filter(
                device=device,
                device_user_id=candidate_id,
            ).first()
            if profile:
                break

        staff = snapshot.staff_member or (profile.staff_member if profile else None)
        if not staff:
            for candidate_id in _normalized_device_user_ids(snapshot.device_user_id):
                staff = StaffMember.objects.filter(company=device.company, staff_id=candidate_id).first()
                if staff:
                    break

        if not staff:
            safe_user_id = snapshot.device_user_id.lower().replace(" ", "-")
            full_name = (snapshot.name or f"Imported User {snapshot.device_user_id}").strip()
            staff = StaffMember.objects.create(
                company=device.company,
                location=device.location,
                staff_id=snapshot.device_user_id,
                full_name=full_name,
                role_title=f"Imported from {device.name}",
                email=f"import-{device.id}-{safe_user_id}@device.local",
                phone="",
                employment_status=StaffMember.STATUS_ACTIVE,
                salary_mode=StaffMember.SALARY_MODE_HOURLY,
            )
            imported_staff += 1

        if not profile:
            StaffDeviceProfile.objects.create(
                staff_member=staff,
                device=device,
                device_user_id=snapshot.device_user_id,
                privilege=(snapshot.privilege or StaffDeviceProfile.PRIVILEGE_USER).strip() or StaffDeviceProfile.PRIVILEGE_USER,
                last_synced_at=timezone.now(),
            )
            linked_profiles += 1
        elif profile.staff_member_id != staff.id:
            profile.staff_member = staff
            profile.last_synced_at = timezone.now()
            profile.save(update_fields=["staff_member", "last_synced_at", "updated_at"])
            linked_profiles += 1
        elif not profile.last_synced_at:
            profile.last_synced_at = timezone.now()
            profile.save(update_fields=["last_synced_at", "updated_at"])

        if snapshot.staff_member_id != staff.id:
            snapshot.staff_member = staff
            snapshot.save(update_fields=["staff_member", "last_seen_at", "updated_at"])
            linked_snapshots += 1

    return imported_staff, linked_profiles, linked_snapshots


@require_GET
def department_list(request: HttpRequest) -> JsonResponse:
    membership = get_request_membership(request)
    queryset = Department.objects.select_related("company", "location").all()
    company_id = request.GET.get("company_id", "").strip()
    if membership and not membership.is_platform_user and membership.company_id:
        queryset = queryset.filter(company_id=membership.company_id)
    if company_id.isdigit():
        if membership and not membership.is_platform_user and membership.company_id != int(company_id):
            return JsonResponse({"error": "company scope mismatch"}, status=403)
        queryset = queryset.filter(company_id=int(company_id))
    return JsonResponse({"departments": [_department_dict(item) for item in queryset]})


@csrf_exempt
@require_POST
def department_create(request: HttpRequest) -> JsonResponse:
    membership, error_response = require_membership(request, permission_code="company.staff.manage")
    if error_response:
        return error_response

    payload = _parse_json_body(request)
    company = Company.objects.filter(id=payload.get("company_id")).first()
    if not company:
        return JsonResponse({"error": "company not found"}, status=404)
    if not membership.is_platform_user and membership.company_id != company.id:
        return JsonResponse({"error": "company scope mismatch"}, status=403)

    location = None
    location_id = payload.get("location_id")
    if location_id:
        location = Location.objects.filter(id=location_id, company=company).first()
        if not location:
            return JsonResponse({"error": "location not found for company"}, status=404)

    name = (payload.get("name") or "").strip()
    code = (payload.get("code") or "").strip()
    if not name or not code:
        return JsonResponse({"error": "name and code are required"}, status=400)

    department = Department.objects.create(
        company=company,
        location=location,
        name=name,
        code=code,
    )
    return JsonResponse({"department": _department_dict(department)}, status=201)


@require_GET
def staff_list(request: HttpRequest) -> JsonResponse:
    membership = get_request_membership(request)
    queryset = StaffMember.objects.select_related("company", "location", "department", "supervisor").all()
    company_id = request.GET.get("company_id", "").strip()
    location_id = request.GET.get("location_id", "").strip()
    include_archived = request.GET.get("include_archived", "").strip().lower() in {"1", "true", "yes", "on"}
    if membership and not membership.is_platform_user and membership.company_id:
        queryset = queryset.filter(company_id=membership.company_id)
    if company_id.isdigit():
        if membership and not membership.is_platform_user and membership.company_id != int(company_id):
            return JsonResponse({"error": "company scope mismatch"}, status=403)
        queryset = queryset.filter(company_id=int(company_id))
    if location_id.isdigit():
        queryset = queryset.filter(location_id=int(location_id))
    if not include_archived:
        queryset = queryset.exclude(employment_status=StaffMember.STATUS_ARCHIVED)
    return JsonResponse({"staff": [_staff_dict(item) for item in queryset.prefetch_related("device_profiles__device")]})


@csrf_exempt
@require_POST
def staff_create(request: HttpRequest) -> JsonResponse:
    membership, error_response = require_membership(request, permission_code="company.staff.manage")
    if error_response:
        return error_response

    payload = _parse_json_body(request)
    company = Company.objects.filter(id=payload.get("company_id")).first()
    if not company:
        return JsonResponse({"error": "company not found"}, status=404)
    if not membership.is_platform_user and membership.company_id != company.id:
        return JsonResponse({"error": "company scope mismatch"}, status=403)
    if not company.can_operate_devices:
        return JsonResponse({"error": "company is not active"}, status=403)

    location = Location.objects.filter(id=payload.get("location_id"), company=company).first()
    if not location:
        return JsonResponse({"error": "location not found for company"}, status=404)

    department = None
    department_id = payload.get("department_id")
    if department_id:
        department = Department.objects.filter(id=department_id, company=company).first()
        if not department:
            return JsonResponse({"error": "department not found for company"}, status=404)

    supervisor = None
    supervisor_id = payload.get("supervisor_id")
    if supervisor_id:
        supervisor = StaffMember.objects.filter(id=supervisor_id, company=company).first()
        if not supervisor:
            return JsonResponse({"error": "supervisor not found for company"}, status=404)

    staff_id = (payload.get("staff_id") or "").strip()
    full_name = (payload.get("full_name") or "").strip()
    if not staff_id or not full_name:
        return JsonResponse({"error": "staff_id and full_name are required"}, status=400)

    existing_staff = StaffMember.objects.filter(company=company, staff_id=staff_id).first()
    if existing_staff:
        status_label = existing_staff.employment_status.replace("_", " ")
        return JsonResponse(
            {
                "error": f"staff_id already exists for this company under {existing_staff.full_name} ({status_label}). Reuse is not allowed.",
            },
            status=400,
        )

    device_profiles_payload = payload.get("device_profiles") or []
    normalized_device_profiles: list[tuple[AttendanceDevice, str, str]] = []
    for item in device_profiles_payload:
        device = AttendanceDevice.objects.filter(id=item.get("device_id"), company=company, location=location).first()
        if not device:
            continue
        normalized_device_user_id = _normalize_terminal_user_id(item.get("device_user_id") or staff_id)
        existing_profile = (
            StaffDeviceProfile.objects.select_related("staff_member", "device")
            .filter(device__company=company, device_user_id=normalized_device_user_id)
            .first()
        )
        if existing_profile:
            existing_owner = existing_profile.staff_member
            owner_name = existing_owner.full_name if existing_owner else "another staff record"
            owner_status = (
                existing_owner.employment_status.replace("_", " ")
                if existing_owner
                else StaffMember.STATUS_ARCHIVED.replace("_", " ")
            )
            return JsonResponse(
                {
                    "error": f"terminal user ID {normalized_device_user_id} was already used by {owner_name} ({owner_status}). Reuse is not allowed.",
                },
                status=400,
            )
        normalized_device_profiles.append(
            (
                device,
                normalized_device_user_id,
                (item.get("privilege") or StaffDeviceProfile.PRIVILEGE_USER).strip(),
            )
        )

    staff = StaffMember.objects.create(
        company=company,
        location=location,
        department=department,
        staff_id=staff_id,
        full_name=full_name,
        role_title=(payload.get("role_title") or "").strip(),
        email=(payload.get("email") or "").strip(),
        phone=(payload.get("phone") or "").strip(),
        employment_status=(payload.get("employment_status") or StaffMember.STATUS_ACTIVE).strip(),
        salary_mode=(payload.get("salary_mode") or StaffMember.SALARY_MODE_HOURLY).strip(),
        monthly_salary=payload.get("monthly_salary") or 0,
        hourly_rate=payload.get("hourly_rate") or 0,
        supervisor=supervisor,
    )

    created_profiles = []
    for device, normalized_device_user_id, privilege in normalized_device_profiles:
        profile = StaffDeviceProfile.objects.create(
            staff_member=staff,
            device=device,
            device_user_id=normalized_device_user_id,
            privilege=privilege,
        )
        created_profiles.append(profile)

    return JsonResponse(
        {
            "staff": _staff_dict(
                StaffMember.objects.select_related("company", "location", "department", "supervisor")
                .prefetch_related("device_profiles__device")
                .get(id=staff.id)
            ),
            "created_device_profiles": len(created_profiles),
        },
        status=201,
    )


@csrf_exempt
@require_POST
def staff_push_to_device(request: HttpRequest, staff_id: int) -> JsonResponse:
    membership, error_response = require_membership(request, permission_code="company.devices.commands.manage")
    if error_response:
        return error_response

    payload = _parse_json_body(request)
    staff = StaffMember.objects.select_related("company").filter(id=staff_id).first()
    if not staff:
        return JsonResponse({"error": "staff not found"}, status=404)
    if not membership.is_platform_user and membership.company_id != staff.company_id:
        return JsonResponse({"error": "company scope mismatch"}, status=403)
    if not staff.company.can_operate_devices:
        return JsonResponse({"error": "company is not active"}, status=403)

    profile = StaffDeviceProfile.objects.select_related("device", "staff_member").filter(id=payload.get("profile_id"), staff_member=staff).first()
    if not profile:
        return JsonResponse({"error": "device profile not found"}, status=404)

    password = (payload.get("password") or "").strip()
    if not password:
        return JsonResponse({"error": "password is required"}, status=400)

    command = DeviceCommand.objects.create(
        device=profile.device,
        command_type="SetUserData",
        payload=_build_set_user_payload(profile, staff, password),
    )
    return JsonResponse(
        {
            "command_id": command.id,
            "device_name": profile.device.name,
            "device_user_id": profile.device_user_id,
            "command_type": command.command_type,
            "status": command.status,
        },
        status=201,
    )


@csrf_exempt
@require_POST
def staff_remote_enroll(request: HttpRequest, staff_id: int) -> JsonResponse:
    membership, error_response = require_membership(request, permission_code="company.staff.enroll")
    if error_response:
        return error_response

    payload = _parse_json_body(request)
    staff = StaffMember.objects.select_related("company").filter(id=staff_id).first()
    if not staff:
        return JsonResponse({"error": "staff not found"}, status=404)
    if not membership.is_platform_user and membership.company_id != staff.company_id:
        return JsonResponse({"error": "company scope mismatch"}, status=403)
    if not staff.company.can_operate_devices:
        return JsonResponse({"error": "company is not active"}, status=403)

    profile = StaffDeviceProfile.objects.select_related("device").filter(id=payload.get("profile_id"), staff_member=staff).first()
    if not profile:
        return JsonResponse({"error": "device profile not found"}, status=404)

    enroll_type = (payload.get("enroll_type") or "Fingerprint").strip()
    command = DeviceCommand.objects.create(
        device=profile.device,
        command_type="RemoteEnroll",
        payload=_build_remote_enroll_payload(profile, enroll_type),
    )
    return JsonResponse(
        {
            "command_id": command.id,
            "device_name": profile.device.name,
            "device_user_id": profile.device_user_id,
            "command_type": command.command_type,
            "enroll_type": enroll_type,
            "status": command.status,
        },
        status=201,
    )


@csrf_exempt
@require_POST
def staff_sync_from_device(request: HttpRequest) -> JsonResponse:
    membership, error_response = require_membership(request, permission_code="company.staff.manage")
    if error_response:
        return error_response

    payload = _parse_json_body(request)
    device = AttendanceDevice.objects.select_related("company", "location").filter(id=payload.get("device_id")).first()
    if not device:
        return JsonResponse({"error": "device not found"}, status=404)
    if not membership.is_platform_user and membership.company_id != device.company_id:
        return JsonResponse({"error": "company scope mismatch"}, status=403)
    if not device.company.can_operate_devices:
        return JsonResponse({"error": "company is not active"}, status=403)

    reset_cache = str(payload.get("reset_cache", "true")).lower() != "false"
    cleared_snapshots = _reset_device_user_snapshot_cache(device) if reset_cache else 0
    sync_queued = _queue_full_device_user_sync(device)
    imported_staff = 0
    linked_profiles = 0
    linked_snapshots = 0
    snapshot_count = 0

    if not reset_cache:
        imported_staff, linked_profiles, linked_snapshots = _import_device_snapshots(device)
        snapshot_count = DeviceUserSnapshot.objects.filter(device=device).count()

    return JsonResponse(
        {
            "device_name": device.name,
            "device_serial_no": device.serial_no,
            "reset_cache": reset_cache,
            "cleared_snapshots": cleared_snapshots,
            "sync_queued": sync_queued,
            "snapshot_count": snapshot_count,
            "imported_staff": imported_staff,
            "linked_profiles": linked_profiles,
            "linked_snapshots": linked_snapshots,
        },
        status=201,
    )


@csrf_exempt
@require_POST
def staff_archive(request: HttpRequest, staff_id: int) -> JsonResponse:
    membership, error_response = require_membership(request, permission_code="company.staff.manage")
    if error_response:
        return error_response

    staff = StaffMember.objects.select_related("company").filter(id=staff_id).first()
    if not staff:
        return JsonResponse({"error": "staff not found"}, status=404)
    if not membership.is_platform_user and membership.company_id != staff.company_id:
        return JsonResponse({"error": "company scope mismatch"}, status=403)

    if staff.employment_status == StaffMember.STATUS_ARCHIVED:
        return JsonResponse({"archived": True, "staff_id": staff_id, "staff_name": staff.full_name})

    staff.employment_status = StaffMember.STATUS_ARCHIVED
    staff.save(update_fields=["employment_status", "updated_at"])
    return JsonResponse({"archived": True, "staff_id": staff_id, "staff_name": staff.full_name})


@csrf_exempt
@require_POST
def staff_bulk_archive(request: HttpRequest) -> JsonResponse:
    membership, error_response = require_membership(request, permission_code="company.staff.manage")
    if error_response:
        return error_response

    payload = _parse_json_body(request)
    raw_staff_ids = payload.get("staff_ids") or []
    staff_ids = [int(item) for item in raw_staff_ids if str(item).isdigit()]
    if not staff_ids:
        return JsonResponse({"error": "at least one staff id is required"}, status=400)

    queryset = StaffMember.objects.select_related("company").filter(id__in=staff_ids)
    if not membership.is_platform_user and membership.company_id:
        queryset = queryset.filter(company_id=membership.company_id)

    matched = list(queryset)
    if not matched:
        return JsonResponse({"error": "no matching staff found"}, status=404)

    archive_ids = [staff.id for staff in matched if staff.employment_status != StaffMember.STATUS_ARCHIVED]
    archived_count = len(archive_ids)
    if archive_ids:
        queryset.filter(id__in=archive_ids).update(employment_status=StaffMember.STATUS_ARCHIVED)
    return JsonResponse({"archived": True, "archived_count": archived_count, "archived_ids": archive_ids})
