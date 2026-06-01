from urllib.parse import urlparse

from .models import AttendanceDevice


def build_device_onboarding_guide(device: AttendanceDevice, websocket_base_url: str) -> dict:
    parsed = urlparse(websocket_base_url)
    ws_scheme = parsed.scheme or "wss"
    host = parsed.hostname or "api.yourdomain.com"
    port = parsed.port
    path = parsed.path or device.websocket_path_hint or "/devicews"

    url = f"{ws_scheme}://{host}"
    if port:
        url += f":{port}"
    url += path

    return {
        "device_name": device.name,
        "location_name": device.location.name,
        "company_name": device.company.name,
        "websocket_url": url,
        "communication_mode": "WebSocket / Web Server URL mode",
        "device_id_guidance": "Use device ID 1 unless you intentionally manage multiple terminals with a different local convention.",
        "network_priority": "Prove the flow first on Wi-Fi or LAN, then move to SIM/mobile data.",
        "ssl_mode": "Use WSS in production when a domain and SSL are ready. Use WS only for controlled testing.",
        "settings": [
            {
                "label": "Communication mode",
                "value": "WebSocket / Web Server URL mode",
                "help_text": "Choose the mode that makes the terminal initiate connection to the server URL.",
            },
            {
                "label": "Web Server URL",
                "value": url,
                "help_text": "Enter this exact URL on the device.",
            },
            {
                "label": "Server-Client mode",
                "value": "Client / terminal initiates connection",
                "help_text": "The device should call your server, not wait for inbound connections.",
            },
            {
                "label": "Communication password",
                "value": "Leave off initially",
                "help_text": "Add later after connectivity is stable.",
            },
            {
                "label": "Realtime upload",
                "value": "On",
                "help_text": "Required for attendance events and live updates.",
            },
            {
                "label": "KeepAlive",
                "value": "Enabled",
                "help_text": "Lets the platform reflect device online state.",
            },
        ],
        "first_test_checklist": [
            "Device connects and appears online",
            "Register or Login succeeds",
            "KeepAlive updates last seen time",
            "One attendance punch appears in the live feed",
        ],
        "troubleshooting": [
            "Re-save the Web Server URL and reboot the device if no connection appears.",
            "Verify the device is on the expected company location and internet path.",
            "Use Wi-Fi/LAN first before SIM if onboarding is failing.",
            "If the device keeps reconnecting, inspect raw device messages and login responses.",
        ],
    }
