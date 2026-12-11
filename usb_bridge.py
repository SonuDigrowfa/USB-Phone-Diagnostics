"""Lightweight Local USB Bridge for Shopkeeper PCs.

Allows a cloud-hosted Diagnostics Dashboard (opened via direct HTTPS/HTTP link)
to read USB-connected phones from the shopkeeper's own PC via localhost:8766.
"""

from __future__ import annotations

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from diagnostics import (
    capture_screenshot,
    get_environment_status,
    list_connected_devices,
    perform_device_action,
    run_diagnostics,
)

BRIDGE_HOST = "127.0.0.1"
BRIDGE_PORT = 8766


class UsbBridgeHandler(BaseHTTPRequestHandler):
    """CORS-enabled local ADB/Fastboot bridge."""

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        return

    def _cors_headers(self) -> None:
        origin = self.headers.get("Origin", "*")
        self.send_header("Access-Control-Allow-Origin", origin if origin else "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def _send_json(self, payload: dict, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self._cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(HTTPStatus.NO_CONTENT)
        self._cors_headers()
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)

        if parsed.path == "/status":
            self._send_json({"ok": True, "bridge": True, "environment": get_environment_status()})
            return

        if parsed.path == "/devices":
            self._send_json({"ok": True, "devices": list_connected_devices()})
            return

        if parsed.path == "/screenshot":
            serial = query.get("serial", [""])[0].strip()
            if not serial:
                self._send_json({"ok": False, "error": "Serial is required"}, HTTPStatus.BAD_REQUEST)
                return
            try:
                png = capture_screenshot(serial)
                self.send_response(HTTPStatus.OK)
                self._cors_headers()
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(png)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(png)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        self._send_json({"ok": False, "error": "Unknown bridge endpoint"}, HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(length).decode("utf-8")) if length > 0 else {}
        except Exception:
            self._send_json({"ok": False, "error": "Invalid JSON"}, HTTPStatus.BAD_REQUEST)
            return

        serial = str(data.get("serial", "")).strip()
        mode = str(data.get("mode", "adb")).strip()

        if parsed.path == "/diagnose":
            if not serial:
                self._send_json({"ok": False, "error": "Serial is required"}, HTTPStatus.BAD_REQUEST)
                return
            try:
                report = run_diagnostics(serial=serial, mode=mode)
                self._send_json({"ok": True, "report": report})
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        if parsed.path == "/action":
            action = str(data.get("action", "")).strip()
            if not serial or not action:
                self._send_json({"ok": False, "error": "serial and action required"}, HTTPStatus.BAD_REQUEST)
                return
            try:
                msg = perform_device_action(serial=serial, mode=mode, action=action)
                self._send_json({"ok": True, "message": msg})
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return

        self._send_json({"ok": False, "error": "Unknown bridge endpoint"}, HTTPStatus.NOT_FOUND)


def main() -> None:
    server = ThreadingHTTPServer((BRIDGE_HOST, BRIDGE_PORT), UsbBridgeHandler)
    print(f"Local USB Bridge active on http://{BRIDGE_HOST}:{BRIDGE_PORT}")
    print("Keep this running on the shopkeeper PC while using the live web link.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping USB Bridge...")
        server.server_close()


if __name__ == "__main__":
    main()
