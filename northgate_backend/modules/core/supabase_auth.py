from __future__ import annotations

import json
import os
from urllib import error, parse, request


SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "").strip()
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()


class SupabaseAuthError(Exception):
    pass


def _require_supabase_url() -> str:
    if not SUPABASE_URL:
        raise SupabaseAuthError("SUPABASE_URL is not configured.")
    return SUPABASE_URL


def _parse_json_response(response) -> dict:
    payload = response.read().decode("utf-8") if response else ""
    if not payload:
        return {}
    try:
        return json.loads(payload)
    except json.JSONDecodeError as exc:
        raise SupabaseAuthError("Supabase returned an invalid JSON response.") from exc


def _request_json(
    path: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: dict | None = None,
) -> dict:
    base_url = _require_supabase_url()
    data = None
    request_headers = headers.copy() if headers else {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        request_headers["Content-Type"] = "application/json"

    api_request = request.Request(
        f"{base_url}{path}",
        data=data,
        method=method,
        headers=request_headers,
    )

    try:
        with request.urlopen(api_request, timeout=20) as response:
            return _parse_json_response(response)
    except error.HTTPError as exc:
        body = exc.read().decode("utf-8") if exc.fp else ""
        try:
            payload = json.loads(body) if body else {}
        except json.JSONDecodeError:
            payload = {}
        message = (
            payload.get("msg")
            or payload.get("error_description")
            or payload.get("message")
            or payload.get("error")
            or f"Supabase request failed with status {exc.code}."
        )
        raise SupabaseAuthError(message) from exc
    except error.URLError as exc:
        raise SupabaseAuthError("Unable to reach Supabase authentication service.") from exc


def sign_in_with_password(email: str, password: str) -> dict:
    if not SUPABASE_ANON_KEY:
        raise SupabaseAuthError("SUPABASE_ANON_KEY is not configured.")
    return _request_json(
        "/auth/v1/token?grant_type=password",
        method="POST",
        headers={
            "apikey": SUPABASE_ANON_KEY,
        },
        payload={
            "email": email,
            "password": password,
        },
    )


def get_user_from_access_token(access_token: str) -> dict:
    if not SUPABASE_ANON_KEY:
        raise SupabaseAuthError("SUPABASE_ANON_KEY is not configured.")
    return _request_json(
        "/auth/v1/user",
        headers={
            "apikey": SUPABASE_ANON_KEY,
            "Authorization": f"Bearer {access_token}",
        },
    )


def create_auth_user(email: str, password: str, *, full_name: str = "", email_confirm: bool = True) -> dict:
    if not SUPABASE_SERVICE_ROLE_KEY:
        raise SupabaseAuthError("SUPABASE_SERVICE_ROLE_KEY is not configured.")
    return _request_json(
        "/auth/v1/admin/users",
        method="POST",
        headers={
            "apikey": SUPABASE_SERVICE_ROLE_KEY,
            "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        },
        payload={
            "email": email,
            "password": password,
            "email_confirm": email_confirm,
            "user_metadata": {
                "full_name": full_name,
            },
        },
    )


def list_auth_users(email: str) -> list[dict]:
    if not SUPABASE_SERVICE_ROLE_KEY:
        raise SupabaseAuthError("SUPABASE_SERVICE_ROLE_KEY is not configured.")
    query = parse.urlencode({"email": email})
    payload = _request_json(
        f"/auth/v1/admin/users?{query}",
        headers={
            "apikey": SUPABASE_SERVICE_ROLE_KEY,
            "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        },
    )
    return payload.get("users") or []
