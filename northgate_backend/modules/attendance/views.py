from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from xml.etree import ElementTree

from django.http import HttpRequest, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from northgate_backend.modules.core.access import require_membership
from northgate_backend.modules.locations.models import Location
from northgate_backend.modules.staff.models import StaffDeviceProfile, StaffMember

from .models import AttendanceEvent


STATE_CLOCK_IN = "clock_in"
STATE_CLOCK_OUT = "clock_out"
STATE_BREAK_OUT = "break_out"
STATE_BREAK_IN = "break_in"
STATE_OVERTIME_IN = "overtime_in"
STATE_OVERTIME_OUT = "overtime_out"
STATE_UNKNOWN = "unknown"

STATE_LABELS = {
    STATE_CLOCK_IN: "Clock In",
    STATE_CLOCK_OUT: "Clock Out",
    STATE_BREAK_OUT: "Go Out",
    STATE_BREAK_IN: "Return",
    STATE_OVERTIME_IN: "OT On",
    STATE_OVERTIME_OUT: "OT Off",
    STATE_UNKNOWN: "Unknown",
}

ATTEND_STAT_MAP = {
    "DutyOn": STATE_CLOCK_IN,
    "DutyOff": STATE_CLOCK_OUT,
    "Out": STATE_BREAK_OUT,
    "In": STATE_BREAK_IN,
    "OvertimeOn": STATE_OVERTIME_IN,
    "OvertimeOff": STATE_OVERTIME_OUT,
    "OTOn": STATE_OVERTIME_IN,
    "OTOff": STATE_OVERTIME_OUT,
}


def _normalized_device_user_ids(value: str) -> list[str]:
    raw = (value or "").strip()
    if not raw:
        return []
    normalized = raw.lstrip("0") or "0"
    variants = [raw]
    if normalized not in variants:
        variants.append(normalized)
    return variants


def _extract_xml_value(raw_xml: str, *tags: str) -> str:
    if not raw_xml:
        return ""
    try:
        root = ElementTree.fromstring(raw_xml)
    except ElementTree.ParseError:
        return ""
    for tag in tags:
        value = root.findtext(tag, default="").strip()
        if value:
            return value
    return ""


def _normalize_attendance_state(raw_xml: str, verify_mode: str) -> str:
    attend_stat = _extract_xml_value(raw_xml, "AttendStat", "State", "Action")
    if attend_stat:
        return ATTEND_STAT_MAP.get(attend_stat.strip(), STATE_UNKNOWN)
    return ATTEND_STAT_MAP.get((verify_mode or "").strip(), STATE_UNKNOWN)


def _attendance_event_dict(event: AttendanceEvent) -> dict:
    resolved_staff = event.staff_member
    if resolved_staff and resolved_staff.employment_status == StaffMember.STATUS_ARCHIVED:
        resolved_staff = None
    candidate_ids = _normalized_device_user_ids(event.device_user_id)
    if not resolved_staff:
        for candidate_id in candidate_ids:
            profile = StaffDeviceProfile.objects.select_related("staff_member").filter(
                device_id=event.device_id,
                device_user_id=candidate_id,
            ).first()
            if profile and profile.staff_member and profile.staff_member.employment_status != StaffMember.STATUS_ARCHIVED:
                resolved_staff = profile.staff_member
                break
    if not resolved_staff:
        for candidate_id in candidate_ids:
            resolved_staff = StaffMember.objects.filter(
                company_id=event.company_id,
                staff_id=candidate_id,
                employment_status__in=[
                    StaffMember.STATUS_ACTIVE,
                    StaffMember.STATUS_INACTIVE,
                    StaffMember.STATUS_SUSPENDED,
                ],
            ).first()
            if resolved_staff:
                break

    state = _normalize_attendance_state(event.raw_xml, event.verify_mode)
    return {
        "id": event.id,
        "event_time": event.event_time.isoformat(),
        "date": event.event_time.date().isoformat(),
        "state": state,
        "state_label": STATE_LABELS[state],
        "device_user_id": event.device_user_id,
        "staff_member_id": resolved_staff.id if resolved_staff else None,
        "staff_name": resolved_staff.full_name if resolved_staff else "",
        "is_unmatched": resolved_staff is None,
        "location_id": event.location_id,
        "location_name": event.location.name,
        "device_id": event.device_id,
        "device_name": event.device.name,
        "verify_mode": event.verify_mode,
        "attend_stat": _extract_xml_value(event.raw_xml, "AttendStat", "State", "Action"),
    }


def _default_date_range() -> tuple[date, date]:
    today = timezone.localdate()
    return today - timedelta(days=6), today


def _parse_date(value: str | None, fallback: date) -> date:
    if not value:
        return fallback
    try:
        return date.fromisoformat(value)
    except ValueError:
        return fallback


def _minutes_between(start_iso: str | None, end_iso: str | None) -> int:
    if not start_iso or not end_iso:
        return 0
    start = timezone.datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
    end = timezone.datetime.fromisoformat(end_iso.replace("Z", "+00:00"))
    return max(0, round((end - start).total_seconds() / 60))


def _expected_day_count(date_from: date, date_to: date) -> int:
    return ((date_to - date_from).days + 1) if date_to >= date_from else 0


def _build_daily_rows(events: list[dict]) -> list[dict]:
    grouped: dict[tuple[int | None, str, str], list[dict]] = defaultdict(list)
    for event in events:
        grouped[(event["staff_member_id"], event["device_user_id"], event["date"])].append(event)

    rows: list[dict] = []
    for (staff_member_id, device_user_id, day), day_events in grouped.items():
        ordered = sorted(day_events, key=lambda item: item["event_time"])
        first_clock_in = next((item["event_time"] for item in ordered if item["state"] == STATE_CLOCK_IN), None)
        first_clock_out = next(
            (
                item["event_time"]
                for item in ordered
                if item["state"] == STATE_CLOCK_OUT and first_clock_in and item["event_time"] >= first_clock_in
            ),
            None,
        )
        first_break_out = next((item["event_time"] for item in ordered if item["state"] == STATE_BREAK_OUT), None)
        first_return = next((item["event_time"] for item in ordered if item["state"] == STATE_BREAK_IN), None)
        first_overtime_in = next((item["event_time"] for item in ordered if item["state"] == STATE_OVERTIME_IN), None)
        first_overtime_out = next((item["event_time"] for item in ordered if item["state"] == STATE_OVERTIME_OUT), None)
        ignored_early_clock_out_count = sum(
            1
            for item in ordered
            if item["state"] == STATE_CLOCK_OUT and (not first_clock_in or item["event_time"] < first_clock_in)
        )
        break_out_count = sum(1 for item in ordered if item["state"] == STATE_BREAK_OUT)
        break_in_count = sum(1 for item in ordered if item["state"] == STATE_BREAK_IN)
        overtime_in_count = sum(1 for item in ordered if item["state"] == STATE_OVERTIME_IN)
        overtime_out_count = sum(1 for item in ordered if item["state"] == STATE_OVERTIME_OUT)

        rows.append(
            {
                "staff_member_id": staff_member_id,
                "device_user_id": device_user_id,
                "staff_name": ordered[-1]["staff_name"] or f"User {device_user_id}",
                "date": day,
                "location_name": ordered[-1]["location_name"],
                "first_clock_in": first_clock_in,
                "first_clock_out": first_clock_out,
                "worked_minutes": _minutes_between(first_clock_in, first_clock_out),
                "first_break_out": first_break_out,
                "first_return": first_return,
                "first_overtime_in": first_overtime_in,
                "first_overtime_out": first_overtime_out,
                "ignored_early_clock_out_count": ignored_early_clock_out_count,
                "break_out_count": break_out_count,
                "return_count": break_in_count,
                "overtime_in_count": overtime_in_count,
                "overtime_out_count": overtime_out_count,
                "event_count": len(ordered),
                "last_state_label": ordered[-1]["state_label"],
                "last_event_time": ordered[-1]["event_time"],
            }
        )

    rows.sort(key=lambda item: (item["date"], item["staff_name"], item["device_user_id"]), reverse=True)
    return rows


def _build_range_rows(daily_rows: list[dict], date_from: date, date_to: date) -> list[dict]:
    grouped: dict[tuple[int | None, str], list[dict]] = defaultdict(list)
    for row in daily_rows:
        grouped[(row["staff_member_id"], row["device_user_id"])].append(row)

    expected_days = _expected_day_count(date_from, date_to)
    rows: list[dict] = []
    for (_, device_user_id), staff_rows in grouped.items():
        duty_on_days = sum(1 for row in staff_rows if row["first_clock_in"])
        duty_off_days = sum(1 for row in staff_rows if row["first_clock_out"])
        rows.append(
            {
                "staff_member_id": staff_rows[-1]["staff_member_id"],
                "device_user_id": device_user_id,
                "staff_name": staff_rows[-1]["staff_name"] or f"User {device_user_id}",
                "location_name": staff_rows[-1]["location_name"],
                "expected_days": expected_days,
                "days_with_any_events": len(staff_rows),
                "duty_on_days": duty_on_days,
                "duty_off_days": duty_off_days,
                "missing_duty_on_days": max(0, expected_days - duty_on_days),
                "missing_duty_off_days": max(0, expected_days - duty_off_days),
                "ignored_early_clock_out_count": sum(row["ignored_early_clock_out_count"] for row in staff_rows),
            }
        )

    rows.sort(key=lambda item: (item["missing_duty_on_days"], item["missing_duty_off_days"], item["staff_name"]), reverse=True)
    return rows


@require_GET
def attendance_dashboard(request: HttpRequest) -> JsonResponse:
    membership, error_response = require_membership(request, permission_code="company.attendance.view")
    if error_response:
        return error_response

    default_from, default_to = _default_date_range()
    date_from = _parse_date(request.GET.get("date_from"), default_from)
    date_to = _parse_date(request.GET.get("date_to"), default_to)
    if date_from > date_to:
        date_from, date_to = date_to, date_from

    queryset = AttendanceEvent.objects.select_related("staff_member", "location", "device", "company").filter(
        event_time__date__gte=date_from,
        event_time__date__lte=date_to,
    )

    if not membership.is_platform_user and membership.company_id:
        queryset = queryset.filter(company_id=membership.company_id)

    location_id = request.GET.get("location_id", "").strip()
    staff_member_id = request.GET.get("staff_member_id", "").strip()
    include_deleted = request.GET.get("include_deleted", "").strip().lower() in {"1", "true", "yes", "on"}
    if location_id.isdigit():
        queryset = queryset.filter(location_id=int(location_id))
    if staff_member_id.isdigit():
        queryset = queryset.filter(staff_member_id=int(staff_member_id))

    events = [_attendance_event_dict(event) for event in queryset.order_by("-event_time", "-id")[:400]]
    if not include_deleted:
        events = [event for event in events if not event["is_unmatched"]]
    daily_rows = _build_daily_rows(events)
    range_rows = _build_range_rows(daily_rows, date_from, date_to)
    state_counts = defaultdict(int)
    for event in events:
        state_counts[event["state"]] += 1

    company_filter = {}
    if not membership.is_platform_user and membership.company_id:
        company_filter["company_id"] = membership.company_id

    locations = [
        {"id": location.id, "name": location.name, "code": location.code}
        for location in Location.objects.filter(**company_filter).order_by("name")
    ]
    staff_members = [
        {"id": staff.id, "full_name": staff.full_name, "staff_id": staff.staff_id}
        for staff in StaffMember.objects.filter(**company_filter).order_by("full_name")
    ]

    return JsonResponse(
        {
            "filters": {
                "date_from": date_from.isoformat(),
                "date_to": date_to.isoformat(),
                "location_id": location_id,
                "staff_member_id": staff_member_id,
                "include_deleted": include_deleted,
                "expected_days": _expected_day_count(date_from, date_to),
            },
            "summary": {
                "total_events": len(events),
                "tracked_staff": len({(row["staff_member_id"], row["device_user_id"]) for row in daily_rows}),
                "clock_in_count": state_counts[STATE_CLOCK_IN],
                "clock_out_count": state_counts[STATE_CLOCK_OUT],
                "break_out_count": state_counts[STATE_BREAK_OUT],
                "return_count": state_counts[STATE_BREAK_IN],
                "overtime_in_count": state_counts[STATE_OVERTIME_IN],
                "overtime_out_count": state_counts[STATE_OVERTIME_OUT],
                "unmatched_event_count": sum(1 for event in events if event["is_unmatched"]),
            },
            "locations": locations,
            "staff_members": staff_members,
            "daily_rows": daily_rows,
            "range_rows": range_rows,
            "events": events,
        }
    )
