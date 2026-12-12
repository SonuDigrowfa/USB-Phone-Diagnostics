"""Local HTTP server for the USB Phone Diagnostics SaaS Workbench & Admin Panel."""

from __future__ import annotations

import json
import mimetypes
import os
import webbrowser
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from database import (
    authenticate_user,
    create_remote_session,
    create_shop_user,
    delete_session,
    delete_shop_user,
    get_remote_session,
    get_user_by_token,
    init_db,
    list_reports_for_user,
    list_shops,
    save_report,
    update_remote_session,
    update_shop_user,
)
from diagnostics import (
    capture_screenshot,
    get_environment_status,
    get_frp_debug_logs,
    list_connected_devices,
    perform_device_action,
    run_diagnostics,
)

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8765"))
SESSION_COOKIE = "diag_session"


class DiagnosticsHandler(BaseHTTPRequestHandler):
    """Serve static dashboard/admin files and authenticated JSON APIs."""

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        return

    def _get_session_token(self) -> str:
        raw_cookie = self.headers.get("Cookie", "")
        if not raw_cookie:
            return ""
        cookie = SimpleCookie()
        cookie.load(raw_cookie)
        morsel = cookie.get(SESSION_COOKIE)
        return morsel.value if morsel else ""

    def _current_user(self) -> dict[str, Any] | None:
        return get_user_by_token(self._get_session_token())

    def _require_auth(self, admin_only: bool = False) -> dict[str, Any] | None:
        user = self._current_user()
        if not user:
            self._send_json({"ok": False, "error": "Authentication required"}, HTTPStatus.UNAUTHORIZED)
            return None
        if not user.get("can_access"):
            self._send_json(
                {"ok": False, "error": "Subscription expired or account suspended"},
                HTTPStatus.FORBIDDEN,
            )
            return None
        if admin_only and user.get("role") != "admin":
            self._send_json({"ok": False, "error": "Admin access required"}, HTTPStatus.FORBIDDEN)
            return None
        return user

    def _send_json(
        self,
        payload: dict,
        status: int = HTTPStatus.OK,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length) if length > 0 else b"{}"
            return json.loads(raw_body.decode("utf-8"))
        except Exception:
            return None

    def _serve_static(self, rel_path: str) -> None:
        if rel_path in ("", "/"):
            rel_path = "index.html"
        elif rel_path == "/admin":
            rel_path = "admin.html"
        elif rel_path == "/login":
            rel_path = "login.html"
        rel_path = rel_path.lstrip("/")
        target = (STATIC_DIR / rel_path).resolve()

        if STATIC_DIR not in target.parents and target != STATIC_DIR:
            self.send_error(HTTPStatus.FORBIDDEN, "Forbidden")
            return
        if not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
            return

        content_type, _ = mimetypes.guess_type(str(target))
        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path == "/api/auth/me":
            user = self._current_user()
            if not user:
                self._send_json({"ok": False, "authenticated": False}, HTTPStatus.UNAUTHORIZED)
                return
            self._send_json({"ok": True, "authenticated": True, "user": user})
            return

        if path == "/api/admin/shops":
            if not self._require_auth(admin_only=True):
                return
            self._send_json({"ok": True, "shops": list_shops()})
            return

        if path == "/api/download-connector":
            exe_path = BASE_DIR / "dist" / "PhoneDiagConnector.exe"
            if exe_path.is_file():
                data = exe_path.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", 'attachment; filename="PhoneDiagConnector.exe"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            # Fallback: bundle usb_bridge.py + diagnostics.py as a self-contained launcher script
            bat_content = (
                "@echo off\r\n"
                "title Phone Diagnostics USB Connector\r\n"
                "echo Starting USB Connector...\r\n"
                "python usb_bridge.py\r\n"
                "pause\r\n"
            ).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="Start_USB_Connector.bat"')
            self.send_header("Content-Length", str(len(bat_content)))
            self.end_headers()
            self.wfile.write(bat_content)
            return

        if path == "/api/frp-debug":
            if not self._require_auth():
                return
            self._send_json({"ok": True, "logs": get_frp_debug_logs()})
            return

        if path == "/api/status":
            if not self._require_auth():
                return
            self._send_json({"ok": True, "environment": get_environment_status()})
            return

        if path == "/api/devices":
            if not self._require_auth():
                return
            self._send_json({"ok": True, "devices": list_connected_devices()})
            return

        if path == "/api/remote/info":
            code = query.get("code", [""])[0].strip()
            sess = get_remote_session(code) if code else None
            if not sess or sess["status"] in ("expired", "closed"):
                self._send_json({"ok": False, "error": "Invalid or expired support link"}, HTTPStatus.NOT_FOUND)
                return
            self._send_json({
                "ok": True,
                "code": sess["code"],
                "shop_name": sess["shop_name"],
                "status": sess["status"],
                "expires_at": sess["expires_at"],
            })
            return

        if path == "/api/remote/status":
            user = self._require_auth()
            if not user:
                return
            code = query.get("code", [""])[0].strip()
            sess = get_remote_session(code) if code else None
            if not sess or (sess["user_id"] != user["id"] and user.get("role") != "admin"):
                self._send_json({"ok": False, "error": "Session not found"}, HTTPStatus.NOT_FOUND)
                return
            self._send_json({"ok": True, "session": sess})
            return

        if path == "/api/reports":
            user = self._require_auth()
            if not user:
                return
            self._send_json({"ok": True, "reports": list_reports_for_user(user["id"])})
            return

        if path == "/api/screenshot":
            if not self._require_auth():
                return
            serial = query.get("serial", [""])[0].strip()
            if not serial:
                self._send_json({"ok": False, "error": "Serial is required"}, HTTPStatus.BAD_REQUEST)
                return
            try:
                png = capture_screenshot(serial)
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(png)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(png)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        self._serve_static(path)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        data = self._read_json_body()
        if data is None:
            self._send_json({"ok": False, "error": "Invalid JSON body"}, HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/auth/login":
            username = str(data.get("username", ""))
            password = str(data.get("password", ""))
            user, res = authenticate_user(username, password)
            if not user or not res:
                self._send_json({"ok": False, "error": res or "Login failed"}, HTTPStatus.UNAUTHORIZED)
                return
            cookie_val = f"{SESSION_COOKIE}={res}; Path=/; HttpOnly; SameSite=Lax; Max-Age=604800"
            self._send_json({"ok": True, "user": user}, extra_headers={"Set-Cookie": cookie_val})
            return

        if path == "/api/auth/logout":
            delete_session(self._get_session_token())
            cookie_val = f"{SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
            self._send_json({"ok": True}, extra_headers={"Set-Cookie": cookie_val})
            return

        if path == "/api/admin/shops":
            if not self._require_auth(admin_only=True):
                return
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
                self._send_json({"ok": True, "shop": shop}, HTTPStatus.CREATED)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/remote/create":
            user = self._require_auth()
            if not user:
                return
            sess = create_remote_session(user["id"], ttl_minutes=60)
            self._send_json({"ok": True, "session": sess}, HTTPStatus.CREATED)
            return

        if path == "/api/remote/upload":
            code = str(data.get("code", "")).strip()
            sess = get_remote_session(code) if code else None
            if not sess or sess["status"] in ("expired", "closed"):
                self._send_json({"ok": False, "error": "Invalid or expired support session"}, HTTPStatus.NOT_FOUND)
                return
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
            self._send_json({"ok": True, "status": updated["status"] if updated else "closed"})
            return

        if path == "/api/remote/close":
            code = str(data.get("code", "")).strip()
            if code:
                update_remote_session(code=code, status="closed")
            self._send_json({"ok": True})
            return

        if path == "/api/reports":
            user = self._require_auth()
            if not user:
                return
            report = data.get("report")
            if not isinstance(report, dict):
                self._send_json({"ok": False, "error": "report object required"}, HTTPStatus.BAD_REQUEST)
                return
            report_id = save_report(user["id"], report)
            self._send_json({"ok": True, "id": report_id}, HTTPStatus.CREATED)
            return

        if path == "/api/diagnose":
            user = self._require_auth()
            if not user:
                return
            serial = str(data.get("serial", "")).strip()
            mode = str(data.get("mode", "adb")).strip()
            if not serial:
                self._send_json({"ok": False, "error": "Device serial is required"}, HTTPStatus.BAD_REQUEST)
                return
            try:
                report = run_diagnostics(serial=serial, mode=mode)
                report["shop_info"] = {
                    "shop_name": user.get("shop_name"),
                    "phone": user.get("phone"),
                    "username": user.get("username"),
                }
                save_report(user["id"], report)
                self._send_json({"ok": True, "report": report})
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        if path == "/api/action":
            if not self._require_auth():
                return
            serial = str(data.get("serial", "")).strip()
            mode = str(data.get("mode", "adb")).strip()
            action = str(data.get("action", "")).strip()
            if not serial or not action:
                self._send_json({"ok": False, "error": "serial and action are required"}, HTTPStatus.BAD_REQUEST)
                return
            try:
                msg = perform_device_action(
                    serial=serial, mode=mode, action=action, old_pin=str(data.get("old_pin", ""))
                )
                self._send_json({"ok": True, "message": msg})
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return

        self._send_json({"ok": False, "error": "Unknown endpoint"}, HTTPStatus.NOT_FOUND)

    def do_PATCH(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path != "/api/admin/shops":
            self._send_json({"ok": False, "error": "Unknown endpoint"}, HTTPStatus.NOT_FOUND)
            return
        if not self._require_auth(admin_only=True):
            return
        data = self._read_json_body()
        if data is None:
            self._send_json({"ok": False, "error": "Invalid JSON body"}, HTTPStatus.BAD_REQUEST)
            return
        try:
            shop_id = int(data.get("id", 0))
            shop = update_shop_user(
                shop_id=shop_id,
                status=data.get("status"),
                plan=data.get("plan"),
                extend_days=int(data["extend_days"]) if data.get("extend_days") else None,
                new_password=data.get("new_password"),
            )
            self._send_json({"ok": True, "shop": shop})
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path != "/api/admin/shops":
            self._send_json({"ok": False, "error": "Unknown endpoint"}, HTTPStatus.NOT_FOUND)
            return
        if not self._require_auth(admin_only=True):
            return
        query = parse_qs(parsed.query)
        try:
            shop_id = int(query.get("id", ["0"])[0])
            delete_shop_user(shop_id)
            self._send_json({"ok": True})
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)


def main() -> None:
    init_db()
    server = ThreadingHTTPServer((HOST, PORT), DiagnosticsHandler)
    url = f"http://{HOST}:{PORT}/login.html"
    print(f"USB Phone Diagnostics SaaS running at http://{HOST}:{PORT}")
    print("Default Admin Login -> Username: admin | Password: Admin@123")
    print("Press Ctrl+C to stop the server.")
    if os.environ.get("NO_BROWSER", "").lower() not in ("1", "true") and HOST in ("127.0.0.1", "localhost"):
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
        server.server_close()


if __name__ == "__main__":
    main()
