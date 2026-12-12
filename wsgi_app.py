"""WSGI entrypoint for PythonAnywhere, Gunicorn, and standard WSGI servers.

Supports all Auth, Admin Panel, Shop Workbench, Remote Support, and Static routes
using only Python's standard library.
"""

from __future__ import annotations

import json
import mimetypes
import sys
from http import HTTPStatus
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from database import (
    authenticate_user,
    create_firmware,
    create_remote_session,
    create_shop_user,
    delete_firmware,
    delete_session,
    delete_shop_user,
    get_remote_session,
    get_user_by_token,
    init_db,
    list_firmwares,
    list_reports_for_user,
    list_shops,
    save_report,
    update_firmware,
    update_remote_session,
    update_shop_user,
)
from diagnostics import (
    capture_screenshot,
    get_environment_status,
    list_connected_devices,
    perform_device_action,
    run_diagnostics,
)

STATIC_DIR = BASE_DIR / "static"
SESSION_COOKIE = "diag_session"

init_db()


def _status_str(code: int) -> str:
    phrase = HTTPStatus(code).phrase
    return f"{code} {phrase}"


def _json_response(
    start_response: Callable,
    payload: dict[str, Any],
    code: int = 200,
    extra_headers: list[tuple[str, str]] | None = None,
) -> list[bytes]:
    body = json.dumps(payload).encode("utf-8")
    headers = [
        ("Content-Type", "application/json; charset=utf-8"),
        ("Content-Length", str(len(body))),
    ]
    if extra_headers:
        headers.extend(extra_headers)
    start_response(_status_str(code), headers)
    return [body]


def _get_session_token(environ: dict[str, Any]) -> str:
    raw_cookie = environ.get("HTTP_COOKIE", "")
    if not raw_cookie:
        return ""
    cookie = SimpleCookie()
    cookie.load(raw_cookie)
    morsel = cookie.get(SESSION_COOKIE)
    return morsel.value if morsel else ""


def _read_json(environ: dict[str, Any]) -> dict[str, Any] | None:
    try:
        length = int(environ.get("CONTENT_LENGTH") or "0")
        raw = environ["wsgi.input"].read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return None


def _serve_static(start_response: Callable, rel_path: str) -> list[bytes]:
    if rel_path in ("", "/"):
        rel_path = "index.html"
    elif rel_path == "/admin":
        rel_path = "admin.html"
    elif rel_path == "/login":
        rel_path = "login.html"
    rel_path = rel_path.lstrip("/")
    target = (STATIC_DIR / rel_path).resolve()

    if STATIC_DIR not in target.parents and target != STATIC_DIR:
        start_response(_status_str(403), [("Content-Type", "text/plain")])
        return [b"Forbidden"]
    if not target.is_file():
        start_response(_status_str(404), [("Content-Type", "text/plain")])
        return [b"Not Found"]

    ctype, _ = mimetypes.guess_type(str(target))
    data = target.read_bytes()
    headers = [
        ("Content-Type", ctype or "application/octet-stream"),
        ("Content-Length", str(len(data))),
    ]
    if target.suffix.lower() == ".html":
        headers.append(("Cache-Control", "no-cache"))
    start_response(_status_str(200), headers)
    return [data]


def application(environ: dict[str, Any], start_response: Callable) -> list[bytes]:
    """PEP 3333 WSGI application entrypoint."""
    method = environ.get("REQUEST_METHOD", "GET").upper()
    path = environ.get("PATH_INFO", "/")
    query = parse_qs(environ.get("QUERY_STRING", ""))

    def current_user() -> dict[str, Any] | None:
        return get_user_by_token(_get_session_token(environ))

    def require_auth(admin_only: bool = False) -> tuple[dict[str, Any] | None, list[bytes] | None]:
        user = current_user()
        if not user:
            return None, _json_response(start_response, {"ok": False, "error": "Authentication required"}, 401)
        if not user.get("can_access"):
            return None, _json_response(
                start_response,
                {"ok": False, "error": "Subscription expired or account suspended"},
                403,
            )
        if admin_only and user.get("role") != "admin":
            return None, _json_response(start_response, {"ok": False, "error": "Admin access required"}, 403)
        return user, None

    if method == "GET":
        if path == "/api/auth/me":
            user = current_user()
            if not user:
                return _json_response(start_response, {"ok": False, "authenticated": False}, 401)
            return _json_response(start_response, {"ok": True, "authenticated": True, "user": user})

        if path == "/api/admin/shops":
            _, err = require_auth(admin_only=True)
            if err:
                return err
            return _json_response(start_response, {"ok": True, "shops": list_shops()})

        if path == "/api/download-connector":
            exe_path = BASE_DIR / "dist" / "PhoneDiagConnector.exe"
            if exe_path.is_file():
                data = exe_path.read_bytes()
                fname = "PhoneDiagConnector.exe"
            else:
                data = (
                    "@echo off\r\n"
                    "title Phone Diagnostics USB Connector\r\n"
                    "echo Starting USB Connector...\r\n"
                    "python usb_bridge.py\r\n"
                    "pause\r\n"
                ).encode("utf-8")
                fname = "Start_USB_Connector.bat"
            start_response(
                _status_str(200),
                [
                    ("Content-Type", "application/octet-stream"),
                    ("Content-Disposition", f'attachment; filename="{fname}"'),
                    ("Content-Length", str(len(data))),
                ],
            )
            return [data]

        if path == "/api/status":
            _, err = require_auth()
            if err:
                return err
            return _json_response(start_response, {"ok": True, "environment": get_environment_status()})

        if path == "/api/devices":
            _, err = require_auth()
            if err:
                return err
            return _json_response(start_response, {"ok": True, "devices": list_connected_devices()})

        if path == "/api/remote/info":
            code = query.get("code", [""])[0].strip()
            sess = get_remote_session(code) if code else None
            if not sess or sess["status"] in ("expired", "closed"):
                return _json_response(start_response, {"ok": False, "error": "Invalid or expired support link"}, 404)
            return _json_response(
                start_response,
                {
                    "ok": True,
                    "code": sess["code"],
                    "shop_name": sess["shop_name"],
                    "status": sess["status"],
                    "expires_at": sess["expires_at"],
                },
            )

        if path == "/api/remote/status":
            user, err = require_auth()
            if err or not user:
                return err or []
            code = query.get("code", [""])[0].strip()
            sess = get_remote_session(code) if code else None
            if not sess or (sess["user_id"] != user["id"] and user.get("role") != "admin"):
                return _json_response(start_response, {"ok": False, "error": "Session not found"}, 404)
            return _json_response(start_response, {"ok": True, "session": sess})

        if path == "/api/reports":
            user, err = require_auth()
            if err or not user:
                return err or []
            return _json_response(start_response, {"ok": True, "reports": list_reports_for_user(user["id"])})

        if path == "/api/firmwares":
            _, err = require_auth()
            if err:
                return err
            q = query.get("q", [""])[0]
            return _json_response(start_response, {"ok": True, "firmwares": list_firmwares(q)})

        if path == "/api/screenshot":
            _, err = require_auth()
            if err:
                return err
            serial = query.get("serial", [""])[0].strip()
            if not serial:
                return _json_response(start_response, {"ok": False, "error": "Serial is required"}, 400)
            try:
                png = capture_screenshot(serial)
                start_response(
                    _status_str(200),
                    [
                        ("Content-Type", "image/png"),
                        ("Content-Length", str(len(png))),
                        ("Cache-Control", "no-store"),
                    ],
                )
                return [png]
            except Exception as exc:
                return _json_response(start_response, {"ok": False, "error": str(exc)}, 500)

        return _serve_static(start_response, path)

    if method == "POST":
        data = _read_json(environ)
        if data is None:
            return _json_response(start_response, {"ok": False, "error": "Invalid JSON body"}, 400)

        if path == "/api/auth/login":
            user, res = authenticate_user(str(data.get("username", "")), str(data.get("password", "")))
            if not user or not res:
                return _json_response(start_response, {"ok": False, "error": res or "Login failed"}, 401)
            cookie = f"{SESSION_COOKIE}={res}; Path=/; HttpOnly; SameSite=Lax; Max-Age=604800"
            return _json_response(start_response, {"ok": True, "user": user}, 200, [("Set-Cookie", cookie)])

        if path == "/api/auth/logout":
            delete_session(_get_session_token(environ))
            cookie = f"{SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
            return _json_response(start_response, {"ok": True}, 200, [("Set-Cookie", cookie)])

        if path == "/api/admin/shops":
            _, err = require_auth(admin_only=True)
            if err:
                return err
            try:
                shop = create_shop_user(
                    username=str(data.get("username", "")),
                    password=str(data.get("password", "")),
                    shop_name=str(data.get("shop_name", "")),
                    owner_name=str(data.get("owner_name", "")),
                    phone=str(data.get("phone", "")),
                    plan=str(data.get("plan", "pro")),
                    duration_days=int(data.get("duration_days", 30)),
                )
                return _json_response(start_response, {"ok": True, "shop": shop}, 201)
            except Exception as exc:
                return _json_response(start_response, {"ok": False, "error": str(exc)}, 400)

        if path == "/api/admin/firmwares":
            _, err = require_auth(admin_only=True)
            if err:
                return err
            try:
                fw = create_firmware(
                    brand=str(data.get("brand", "")),
                    model=str(data.get("model", "")),
                    download_url=str(data.get("download_url", "")),
                    version=str(data.get("version", "")),
                    mode=str(data.get("mode", "sideload")),
                    partition=str(data.get("partition", "")),
                    file_size=str(data.get("file_size", "")),
                    notes=str(data.get("notes", "")),
                )
                return _json_response(start_response, {"ok": True, "firmware": fw}, 201)
            except Exception as exc:
                return _json_response(start_response, {"ok": False, "error": str(exc)}, 400)

        if path == "/api/remote/create":
            user, err = require_auth()
            if err or not user:
                return err or []
            sess = create_remote_session(user["id"], ttl_minutes=60)
            return _json_response(start_response, {"ok": True, "session": sess}, 201)

        if path == "/api/remote/upload":
            code = str(data.get("code", "")).strip()
            sess = get_remote_session(code) if code else None
            if not sess or sess["status"] in ("expired", "closed"):
                return _json_response(start_response, {"ok": False, "error": "Invalid or expired support session"}, 404)
            device = data.get("device")
            report = data.get("report")
            updated = update_remote_session(
                code=code,
                status="connected",
                device=device if isinstance(device, dict) else None,
                report=report if isinstance(report, dict) else None,
            )
            if isinstance(report, dict):
                save_report(sess["user_id"], report)
            return _json_response(start_response, {"ok": True, "status": updated["status"] if updated else "closed"})

        if path == "/api/remote/close":
            code = str(data.get("code", "")).strip()
            if code:
                update_remote_session(code=code, status="closed")
            return _json_response(start_response, {"ok": True})

        if path == "/api/reports":
            user, err = require_auth()
            if err or not user:
                return err or []
            report = data.get("report")
            if not isinstance(report, dict):
                return _json_response(start_response, {"ok": False, "error": "report object required"}, 400)
            report_id = save_report(user["id"], report)
            return _json_response(start_response, {"ok": True, "id": report_id}, 201)

        if path == "/api/diagnose":
            user, err = require_auth()
            if err or not user:
                return err or []
            serial = str(data.get("serial", "")).strip()
            mode = str(data.get("mode", "adb")).strip()
            if not serial:
                return _json_response(start_response, {"ok": False, "error": "Device serial is required"}, 400)
            try:
                report = run_diagnostics(serial=serial, mode=mode)
                save_report(user["id"], report)
                return _json_response(start_response, {"ok": True, "report": report})
            except Exception as exc:
                return _json_response(start_response, {"ok": False, "error": str(exc)}, 500)

        if path == "/api/action":
            _, err = require_auth()
            if err:
                return err
            serial = str(data.get("serial", "")).strip()
            mode = str(data.get("mode", "adb")).strip()
            action = str(data.get("action", "")).strip()
            if not serial or not action:
                return _json_response(start_response, {"ok": False, "error": "serial and action are required"}, 400)
            try:
                msg = perform_device_action(
                    serial=serial, mode=mode, action=action, old_pin=str(data.get("old_pin", ""))
                )
                return _json_response(start_response, {"ok": True, "message": msg})
            except Exception as exc:
                return _json_response(start_response, {"ok": False, "error": str(exc)}, 400)

    if method == "PATCH" and path == "/api/admin/shops":
        _, err = require_auth(admin_only=True)
        if err:
            return err
        data = _read_json(environ)
        if data is None:
            return _json_response(start_response, {"ok": False, "error": "Invalid JSON body"}, 400)
        try:
            shop_id = int(data.get("id", 0))
            shop = update_shop_user(
                shop_id=shop_id,
                status=data.get("status"),
                plan=data.get("plan"),
                extend_days=int(data["extend_days"]) if data.get("extend_days") else None,
                new_password=data.get("new_password"),
                shop_name=data.get("shop_name"),
                owner_name=data.get("owner_name"),
                phone=data.get("phone"),
            )
            return _json_response(start_response, {"ok": True, "shop": shop})
        except Exception as exc:
            return _json_response(start_response, {"ok": False, "error": str(exc)}, 400)

    if method == "PATCH" and path == "/api/admin/firmwares":
        _, err = require_auth(admin_only=True)
        if err:
            return err
        data = _read_json(environ)
        if data is None:
            return _json_response(start_response, {"ok": False, "error": "Invalid JSON body"}, 400)
        try:
            fw = update_firmware(
                fw_id=int(data.get("id", 0)),
                brand=str(data.get("brand", "")),
                model=str(data.get("model", "")),
                download_url=str(data.get("download_url", "")),
                version=str(data.get("version", "")),
                mode=str(data.get("mode", "sideload")),
                partition=str(data.get("partition", "")),
                file_size=str(data.get("file_size", "")),
                notes=str(data.get("notes", "")),
            )
            return _json_response(start_response, {"ok": True, "firmware": fw})
        except Exception as exc:
            return _json_response(start_response, {"ok": False, "error": str(exc)}, 400)

    if method == "DELETE" and path == "/api/admin/shops":
        _, err = require_auth(admin_only=True)
        if err:
            return err
        try:
            shop_id = int(query.get("id", ["0"])[0])
            delete_shop_user(shop_id)
            return _json_response(start_response, {"ok": True})
        except Exception as exc:
            return _json_response(start_response, {"ok": False, "error": str(exc)}, 400)

    if method == "DELETE" and path == "/api/admin/firmwares":
        _, err = require_auth(admin_only=True)
        if err:
            return err
        try:
            fw_id = int(query.get("id", ["0"])[0])
            delete_firmware(fw_id)
            return _json_response(start_response, {"ok": True})
        except Exception as exc:
            return _json_response(start_response, {"ok": False, "error": str(exc)}, 400)

    return _json_response(start_response, {"ok": False, "error": "Unknown endpoint"}, 404)
