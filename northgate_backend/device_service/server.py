import asyncio
import logging
import os
import sys
from functools import wraps
from pathlib import Path

import django
import websockets
from asgiref.sync import sync_to_async
from django.db import close_old_connections
from django.utils import timezone


BASE_DIR = Path(__file__).resolve().parents[2]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "northgate_backend.config.settings")
django.setup()

from northgate_backend.device_service.xml_protocol import (  # noqa: E402
    event_response,
    generate_token,
    login_response,
    parse_xml_message,
    register_response,
)
from northgate_backend.modules.attendance.models import AttendanceEvent, DeviceAdminEvent, DeviceUserSnapshot  # noqa: E402
from northgate_backend.modules.devices.models import AttendanceDevice, DeviceCommand, RawDeviceMessage  # noqa: E402
from northgate_backend.modules.staff.models import StaffDeviceProfile  # noqa: E402


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("northgate.device_service")


def db_sync_to_async(func):
    @sync_to_async
    @wraps(func)
    def wrapper(*args, **kwargs):
        close_old_connections()
        try:
            return func(*args, **kwargs)
        finally:
            close_old_connections()

    return wrapper


def _device_queryset():
    return AttendanceDevice.objects.select_related("company", "location")


def _extract_tag_value(xml: str, tag: str) -> str:
    open_tag = f"<{tag}>"
    close_tag = f"</{tag}>"
    start = xml.find(open_tag)
    end = xml.find(close_tag)
    if start == -1 or end == -1 or end <= start:
        return ""
    return xml[start + len(open_tag) : end].strip()


@db_sync_to_async
def get_device_by_serial(serial_no: str):
    if not serial_no:
        return None
    return _device_queryset().filter(serial_no=serial_no).first()


@db_sync_to_async
def save_raw_message(device, direction: str, message_type: str, payload: str):
    return RawDeviceMessage.objects.create(
        device=device,
        direction=direction,
        message_type=message_type,
        payload=payload,
    )


@db_sync_to_async
def register_device(parsed):
    device = _device_queryset().filter(serial_no=parsed.serial_no).first()
    if not device:
        return None
    if parsed.cloud_id:
        device.cloud_id = parsed.cloud_id
    if parsed.product_name or parsed.terminal_type:
        device.terminal_type = parsed.product_name or parsed.terminal_type
    if not device.token:
        device.token = generate_token()
    device.is_online = True
    device.last_seen_at = timezone.now()
    device.last_register_at = timezone.now()
    device.save()
    return device


@db_sync_to_async
def validate_login(serial_no: str, token: str):
    device = _device_queryset().filter(serial_no=serial_no).first()
    if not device:
        return None, "Fail"
    if not device.token:
        return device, "FailUnknownToken"
    if device.token != token:
        return device, "FailUnknownToken"
    device.is_online = True
    device.last_seen_at = timezone.now()
    device.save(update_fields=["is_online", "last_seen_at", "updated_at"])
    return device, "OK"


@db_sync_to_async
def update_keepalive(device):
    if not device:
        return
    device.is_online = True
    device.last_seen_at = timezone.now()
    device.save(update_fields=["is_online", "last_seen_at", "updated_at"])


@db_sync_to_async
def create_attendance_log(device, parsed, raw_xml: str):
    if not device:
        return
    profile = StaffDeviceProfile.objects.select_related("staff_member").filter(
        device=device,
        device_user_id=parsed.user_id,
    ).first()
    AttendanceEvent.objects.create(
        company=device.company,
        location=device.location,
        device=device,
        staff_member=profile.staff_member if profile else None,
        device_user_id=parsed.user_id,
        event_time=parsed.event_time,
        verify_mode=parsed.verify_mode,
        raw_xml=raw_xml,
    )
    device.is_online = True
    device.last_seen_at = timezone.now()
    device.save(update_fields=["is_online", "last_seen_at", "updated_at"])


@db_sync_to_async
def create_admin_log(device, parsed, raw_xml: str):
    if not device:
        return
    DeviceAdminEvent.objects.create(
        company=device.company,
        location=device.location,
        device=device,
        action=parsed.action,
        event_time=parsed.event_time,
        raw_xml=raw_xml,
    )
    device.is_online = True
    device.last_seen_at = timezone.now()
    device.save(update_fields=["is_online", "last_seen_at", "updated_at"])


@db_sync_to_async
def upsert_device_user(device, parsed, raw_xml: str):
    if not device or not parsed.user_id:
        return
    profile = StaffDeviceProfile.objects.select_related("staff_member").filter(
        device=device,
        device_user_id=parsed.user_id,
    ).first()
    existing = DeviceUserSnapshot.objects.filter(device=device, device_user_id=parsed.user_id).first()
    snapshot, _created = DeviceUserSnapshot.objects.update_or_create(
        device=device,
        device_user_id=parsed.user_id,
        defaults={
            "staff_member": profile.staff_member if profile else (existing.staff_member if existing else None),
            "name": parsed.user_name or (existing.name if existing else ""),
            "privilege": parsed.privilege or (existing.privilege if existing else ""),
            "raw_xml": raw_xml,
        },
    )
    if profile:
        profile.last_synced_at = timezone.now()
        profile.save(update_fields=["last_synced_at", "updated_at"])
    device.is_online = True
    device.last_seen_at = timezone.now()
    device.save(update_fields=["is_online", "last_seen_at", "updated_at"])
    return snapshot


@db_sync_to_async
def get_next_queued_command(device):
    if not device:
        return None
    return DeviceCommand.objects.filter(
        device=device,
        status=DeviceCommand.STATUS_QUEUED,
    ).order_by("created_at", "id").first()


@db_sync_to_async
def mark_command_sent(command):
    command.status = DeviceCommand.STATUS_SENT
    command.sent_at = timezone.now()
    command.save(update_fields=["status", "sent_at", "updated_at"])


@db_sync_to_async
def mark_command_completed(command, response_payload: str):
    command.status = DeviceCommand.STATUS_COMPLETED
    command.response_payload = response_payload
    command.completed_at = timezone.now()
    command.save(update_fields=["status", "response_payload", "completed_at", "updated_at"])


@db_sync_to_async
def mark_command_failed(command, response_payload: str):
    command.status = DeviceCommand.STATUS_FAILED
    command.response_payload = response_payload
    command.completed_at = timezone.now()
    command.save(update_fields=["status", "response_payload", "completed_at", "updated_at"])


@db_sync_to_async
def queue_next_user_command(device, user_id: str):
    if not device or not user_id:
        return
    payload = f"<Message><Request>GetNextUserDataExt</Request><UserID>{user_id}</UserID></Message>"
    if not DeviceCommand.objects.filter(device=device, payload=payload, status=DeviceCommand.STATUS_QUEUED).exists():
        DeviceCommand.objects.create(
            device=device,
            command_type="GetNextUserDataExt",
            payload=payload,
        )


@db_sync_to_async
def queue_user_refresh_command(device, user_id: str):
    if not device or not user_id:
        return
    payload = f"<Message><Request>GetUserData</Request><UserID>{user_id}</UserID></Message>"
    active_statuses = [DeviceCommand.STATUS_QUEUED, DeviceCommand.STATUS_SENT]
    if not DeviceCommand.objects.filter(
        device=device,
        command_type="GetUserData",
        payload=payload,
        status__in=active_statuses,
    ).exists():
        DeviceCommand.objects.create(
            device=device,
            command_type="GetUserData",
            payload=payload,
        )


async def process_message(websocket, raw_xml: str, session_state: dict):
    parsed = parse_xml_message(raw_xml)
    device = session_state.get("device")

    if parsed.serial_no and not device:
        device = await get_device_by_serial(parsed.serial_no)
        session_state["device"] = device

    await save_raw_message(device, RawDeviceMessage.DIRECTION_INBOUND, parsed.message_type, raw_xml)
    logger.info("Inbound %s from %s", parsed.message_type, parsed.serial_no or "unknown-device")

    if parsed.message_type == "Register":
        device = await register_device(parsed)
        if device and device.company.can_operate_devices:
            session_state["device"] = device
            response = register_response(device.serial_no, device.token, result="OK")
        elif device:
            response = register_response(device.serial_no, device.token or "", result="FailInactiveCompany")
        else:
            response = register_response(parsed.serial_no, "", result="FailNotRegistered")
    elif parsed.message_type == "Login":
        device, result = await validate_login(parsed.serial_no, parsed.token)
        session_state["device"] = device
        response = login_response(serial_no=parsed.serial_no, result=result)
    elif parsed.message_type == "KeepAlive":
        if device:
            await update_keepalive(device)
        response = event_response(
            "KeepAlive",
            result="OK",
            DevTime=parsed.dev_time,
            ServerTime=timezone.now().strftime("%Y-%m-%d-T%H:%M:%SZ"),
        )
    elif parsed.message_type in {"AttendanceLog", "TimeLog", "TimeLog_v2"}:
        if device:
            await create_attendance_log(device, parsed, raw_xml)
        response = event_response(
            parsed.message_type,
            result="OK",
            TransID=parsed.trans_id,
            UserID=parsed.user_id,
        )
    elif parsed.message_type in {"AdminLog", "AdminLog_v2"}:
        if device:
            await create_admin_log(device, parsed, raw_xml)
        response = event_response(parsed.message_type, result="OK", TransID=parsed.trans_id)
    elif parsed.message_type in {"GetUserData", "GetNextUserDataExt"}:
        pending_command = session_state.get("pending_command")
        if device and parsed.user_id:
            await upsert_device_user(device, parsed, raw_xml)
        if pending_command:
            if parsed.fields.get("Result", "OK") == "OK":
                await mark_command_completed(pending_command, raw_xml)
                if parsed.has_more and parsed.user_id:
                    await queue_next_user_command(device, parsed.user_id)
            else:
                await mark_command_failed(pending_command, raw_xml)
            session_state["pending_command"] = None
        response = ""
    elif parsed.message_type == "SetUserData":
        pending_command = session_state.get("pending_command")
        if device and parsed.user_id and parsed.fields.get("Result", "OK") == "OK":
            await upsert_device_user(device, parsed, raw_xml)
        if pending_command:
            if parsed.fields.get("Result", "OK") == "OK":
                await mark_command_completed(pending_command, raw_xml)
                refresh_user_id = parsed.user_id or _extract_tag_value(pending_command.payload, "UserID")
                if device and refresh_user_id:
                    await queue_user_refresh_command(device, refresh_user_id)
            else:
                await mark_command_failed(pending_command, raw_xml)
            session_state["pending_command"] = None
        response = ""
    elif parsed.message_type in {"RemoteEnroll", "ExitRemoteEnroll"}:
        pending_command = session_state.get("pending_command")
        if pending_command:
            result_code = parsed.fields.get("ResultCode", "")
            success_codes = {"Success", "SuccessExitRemoteEnroll"}
            if result_code in success_codes:
                await mark_command_completed(pending_command, raw_xml)
                if parsed.message_type == "RemoteEnroll":
                    refresh_user_id = parsed.user_id or _extract_tag_value(pending_command.payload, "UserID")
                    if device and refresh_user_id:
                        await queue_user_refresh_command(device, refresh_user_id)
            else:
                await mark_command_failed(pending_command, raw_xml)
            session_state["pending_command"] = None
        response = ""
    elif parsed.message_type == "UserSync":
        if device:
            await upsert_device_user(device, parsed, raw_xml)
        response = ""
    else:
        logger.warning("Unknown message type %s stored as raw only", parsed.message_type)
        response = ""

    if response:
        await websocket.send(response)
        await save_raw_message(
            session_state.get("device"),
            RawDeviceMessage.DIRECTION_OUTBOUND,
            f"{parsed.message_type}Response",
            response,
        )
        logger.info(
            "Outbound response for %s to %s: %s",
            parsed.message_type,
            parsed.serial_no or "unknown-device",
            response.replace("\n", " "),
        )


async def poll_commands(websocket, session_state: dict):
    while True:
        await asyncio.sleep(1)
        device = session_state.get("device")
        pending_command = session_state.get("pending_command")
        if not device or pending_command:
            continue

        command = await get_next_queued_command(device)
        if not command:
            continue

        await websocket.send(command.payload)
        await save_raw_message(device, RawDeviceMessage.DIRECTION_OUTBOUND, command.command_type, command.payload)
        await mark_command_sent(command)
        session_state["pending_command"] = command
        logger.info("Sent queued command %s to %s", command.command_type, device.serial_no)


async def handler(websocket):
    session_state = {"device": None, "pending_command": None}
    peer = getattr(websocket, "remote_address", None)
    logger.info("Device socket connected from %s", peer)
    poll_task = asyncio.create_task(poll_commands(websocket, session_state))
    try:
        async for message in websocket:
            await process_message(websocket, message, session_state)
    except websockets.ConnectionClosed:
        logger.info("Device socket closed from %s", peer)
    except Exception:
        logger.exception("Unexpected websocket error")
    finally:
        poll_task.cancel()


async def main():
    host = os.getenv("WS_HOST", "0.0.0.0")
    port = int(os.getenv("WS_PORT", "8001"))
    logger.info("Starting websocket server on ws://%s:%s", host, port)
    async with websockets.serve(handler, host, port):
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
