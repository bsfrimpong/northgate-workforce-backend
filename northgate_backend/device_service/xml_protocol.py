import base64
import logging
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone as dt_timezone
from typing import Optional
from xml.etree import ElementTree as ET

from django.utils import timezone


logger = logging.getLogger(__name__)


@dataclass
class ParsedMessage:
    message_type: str
    serial_no: str = ""
    cloud_id: str = ""
    terminal_type: str = ""
    product_name: str = ""
    token: str = ""
    event_name: str = ""
    trans_id: str = ""
    dev_time: str = ""
    user_id: str = ""
    user_name: str = ""
    privilege: str = ""
    has_more: bool = False
    verify_mode: str = ""
    action: str = ""
    event_time: Optional[datetime] = None
    fields: dict = field(default_factory=dict)


def child_text(root: ET.Element, *names: str) -> str:
    for name in names:
        found = root.find(f".//{name}")
        if found is not None and found.text:
            return found.text.strip()
    return ""


def child_bool(root: ET.Element, *names: str) -> bool:
    value = child_text(root, *names)
    return value in {"Yes", "True", "Y", "T", "1"}


def parse_base64_utf16(value: str) -> str:
    if not value:
        return ""
    try:
        decoded = base64.b64decode(value)
        text = decoded.decode("utf-16")
        return text.rstrip("\x00")
    except Exception:
        logger.warning("Could not decode base64 UTF-16 payload")
        return ""


def parse_event_time(value: str) -> datetime:
    if not value:
        return timezone.now()

    candidates = [
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d-T%H:%M:%SZ",
        "%Y-%m-%d-T%H:%M:%S",
    ]
    for fmt in candidates:
        try:
            dt = datetime.strptime(value, fmt)
            return timezone.make_aware(dt, dt_timezone.utc)
        except ValueError:
            continue

    logger.warning("Unrecognized event time %s, using current time", value)
    return timezone.now()


def guess_message_type(root: ET.Element) -> str:
    if root.tag.lower() == "message":
        event = child_text(root, "Event")
        if event:
            return event
        wrapped = child_text(root, "Request", "Response")
        if wrapped:
            return wrapped

    tag = root.tag.lower()
    if "register" in tag:
        return "Register"
    if "login" in tag:
        return "Login"
    if "keepalive" in tag or "ping" in tag:
        return "KeepAlive"
    if "attendance" in tag or "transaction" in tag:
        return "AttendanceLog"
    if "user" in tag:
        return "UserSync"
    if "admin" in tag or "management" in tag or "operate" in tag:
        return "AdminLog"

    explicit = child_text(root, "MessageType", "MsgType", "Type", "Request", "Response")
    return explicit or root.tag


def parse_xml_message(xml_text: str) -> ParsedMessage:
    root = ET.fromstring(xml_text)
    message_type = guess_message_type(root)
    return ParsedMessage(
        message_type=message_type,
        serial_no=child_text(root, "DeviceSerialNo", "SerialNo", "SN"),
        cloud_id=child_text(root, "CloudId", "CloudID"),
        terminal_type=child_text(root, "TerminalType", "Terminal"),
        product_name=child_text(root, "ProductName"),
        token=child_text(root, "Token"),
        event_name=child_text(root, "Event"),
        trans_id=child_text(root, "TransID"),
        dev_time=child_text(root, "DevTime"),
        user_id=child_text(root, "UserId", "UserID", "EnrollID", "Pin"),
        user_name=parse_base64_utf16(child_text(root, "Name")) or child_text(root, "UserName", "Name"),
        privilege=child_text(root, "Privilege", "Role"),
        has_more=child_bool(root, "More"),
        verify_mode=child_text(root, "VerifyMode", "VerifyType"),
        action=child_text(root, "Action", "Operation", "OpType"),
        event_time=parse_event_time(child_text(root, "EventTime", "Time", "Timestamp", "DevTime")),
        fields={child.tag: child.text or "" for child in root},
    )


def generate_token() -> str:
    return secrets.token_hex(16)


def wrapped_response(message_type: str, **fields: str) -> str:
    root = ET.Element("Message")
    response = ET.SubElement(root, "Response")
    response.text = message_type
    for key, value in fields.items():
        child = ET.SubElement(root, key)
        child.text = value
    return '<?xml version="1.0"?>\n' + ET.tostring(root, encoding="unicode")


def register_response(serial_no: str, token: str, result: str = "OK") -> str:
    return wrapped_response(
        "Register",
        DeviceSerialNo=serial_no,
        Token=token,
        Result=result,
    )


def login_response(serial_no: str, result: str) -> str:
    return wrapped_response("Login", DeviceSerialNo=serial_no, Result=result)


def event_response(event_name: str, result: str = "OK", **fields: str) -> str:
    merged = {"Result": result}
    merged.update({key: value for key, value in fields.items() if value != ""})
    return wrapped_response(event_name, **merged)
