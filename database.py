"""SQLite database, authentication, and subscription management for the SaaS workbench."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).resolve().parent / "workbench.db"


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def hash_password(password: str, salt: str | None = None) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256."""
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against stored salt$hash."""
    try:
        salt, expected = stored_hash.split("$", 1)
        actual = hash_password(password, salt).split("$", 1)[1]
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def init_db() -> None:
    """Create tables and seed default admin if none exists."""
    with _connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'shop',
                shop_name TEXT NOT NULL DEFAULT '',
                owner_name TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                plan TEXT NOT NULL DEFAULT 'pro',
                status TEXT NOT NULL DEFAULT 'active',
                expires_at TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS diagnostic_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                serial TEXT NOT NULL,
                model TEXT NOT NULL,
                brand TEXT NOT NULL,
                health_score INTEGER NOT NULL,
                report_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS remote_sessions (
                code TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'waiting',
                device_json TEXT,
                report_json TEXT,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS firmwares (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                brand TEXT NOT NULL,
                model TEXT NOT NULL,
                version TEXT NOT NULL DEFAULT '',
                mode TEXT NOT NULL DEFAULT 'sideload',
                partition TEXT NOT NULL DEFAULT '',
                download_url TEXT NOT NULL,
                file_size TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            """
        )

        admin = conn.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1").fetchone()
        if not admin:
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn.execute(
                """
                INSERT INTO users (username, password_hash, role, shop_name, owner_name, phone, plan, status, expires_at, created_at)
                VALUES (?, ?, 'admin', 'Platform Admin', 'Super Admin', '', 'enterprise', 'active', NULL, ?)
                """,
                ("admin", hash_password("Admin@123"), now),
            )


def _user_dict(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d.pop("password_hash", None)
    expires_at = d.get("expires_at")
    is_expired = False
    if d.get("role") != "admin" and expires_at:
        try:
            exp_dt = datetime.strptime(expires_at, "%Y-%m-%d %H:%M:%S")
            is_expired = datetime.now() > exp_dt
        except ValueError:
            is_expired = False
    d["is_expired"] = is_expired
    d["can_access"] = d.get("status") == "active" and not is_expired
    return d


def authenticate_user(username: str, password: str) -> tuple[dict[str, Any] | None, str | None]:
    """Verify credentials and return (user_dict, session_token) or (None, error_msg)."""
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE LOWER(username) = LOWER(?)", (username.strip(),)
        ).fetchone()
        if not row or not verify_password(password, row["password_hash"]):
            return None, "Invalid Shop ID or password."

        user = _user_dict(row)
        if user["status"] != "active":
            return None, "Account is suspended. Contact Admin."
        if user["is_expired"]:
            return None, f"Subscription expired on {user['expires_at']}. Contact Admin to renew."

        token = secrets.token_urlsafe(32)
        now = datetime.now()
        sess_exp = (now + timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (token, user["id"], now.strftime("%Y-%m-%d %H:%M:%S"), sess_exp),
        )
        return user, token


def get_user_by_token(token: str) -> dict[str, Any] | None:
    """Return user for a valid session token."""
    if not token:
        return None
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT u.*, s.expires_at AS session_expires_at
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
        if not row:
            return None
        try:
            if datetime.now() > datetime.strptime(row["session_expires_at"], "%Y-%m-%d %H:%M:%S"):
                conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                return None
        except ValueError:
            return None
        return _user_dict(row)


def delete_session(token: str) -> None:
    if not token:
        return
    with _connect() as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


def list_shops() -> list[dict[str, Any]]:
    """List all shop accounts with scan counts."""
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT u.*,
                   (SELECT COUNT(*) FROM diagnostic_reports r WHERE r.user_id = u.id) AS scan_count
            FROM users u
            WHERE u.role = 'shop'
            ORDER BY u.id DESC
            """
        ).fetchall()
        return [_user_dict(r) for r in rows]


def create_shop_user(
    username: str,
    password: str,
    shop_name: str,
    owner_name: str,
    phone: str,
    plan: str,
    duration_days: int,
) -> dict[str, Any]:
    """Create a new mobile shop user account."""
    username = username.strip()
    if not username or not password or not shop_name.strip():
        raise ValueError("Shop ID, password, and shop name are required.")
    if duration_days < 1:
        raise ValueError("Duration must be at least 1 day.")

    now = datetime.now()
    expires_at = (now + timedelta(days=duration_days)).strftime("%Y-%m-%d %H:%M:%S")

    with _connect() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE LOWER(username) = LOWER(?)", (username,)
        ).fetchone()
        if existing:
            raise ValueError(f"Shop ID '{username}' already exists.")

        cur = conn.execute(
            """
            INSERT INTO users (username, password_hash, role, shop_name, owner_name, phone, plan, status, expires_at, created_at)
            VALUES (?, ?, 'shop', ?, ?, ?, ?, 'active', ?, ?)
            """,
            (
                username,
                hash_password(password),
                shop_name.strip(),
                owner_name.strip(),
                phone.strip(),
                plan.strip() or "pro",
                expires_at,
                now.strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )
        row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
        res = _user_dict(row)
        res["scan_count"] = 0
        return res


def update_shop_user(
    shop_id: int,
    status: str | None = None,
    plan: str | None = None,
    extend_days: int | None = None,
    new_password: str | None = None,
    shop_name: str | None = None,
    owner_name: str | None = None,
    phone: str | None = None,
) -> dict[str, Any]:
    """Update a shop account's details, status, plan, expiry, or password."""
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE id = ? AND role = 'shop'", (shop_id,)
        ).fetchone()
        if not row:
            raise ValueError("Shop account not found.")

        updates: list[str] = []
        params: list[Any] = []

        if shop_name is not None and shop_name.strip():
            updates.append("shop_name = ?")
            params.append(shop_name.strip())
        if owner_name is not None:
            updates.append("owner_name = ?")
            params.append(owner_name.strip())
        if phone is not None:
            updates.append("phone = ?")
            params.append(phone.strip())
        if status in ("active", "suspended"):
            updates.append("status = ?")
            params.append(status)
        if plan in ("trial", "pro", "enterprise"):
            updates.append("plan = ?")
            params.append(plan)
        if new_password and new_password.strip():
            updates.append("password_hash = ?")
            params.append(hash_password(new_password.strip()))
        if extend_days and extend_days > 0:
            base = datetime.now()
            if row["expires_at"]:
                try:
                    cur_exp = datetime.strptime(row["expires_at"], "%Y-%m-%d %H:%M:%S")
                    if cur_exp > base:
                        base = cur_exp
                except ValueError:
                    pass
            new_exp = (base + timedelta(days=extend_days)).strftime("%Y-%m-%d %H:%M:%S")
            updates.append("expires_at = ?")
            params.append(new_exp)

        if updates:
            params.append(shop_id)
            conn.execute(f"UPDATE users SET {', '.join(updates)} WHERE id = ?", params)

        updated = conn.execute(
            """
            SELECT u.*,
                   (SELECT COUNT(*) FROM diagnostic_reports r WHERE r.user_id = u.id) AS scan_count
            FROM users u WHERE u.id = ?
            """,
            (shop_id,),
        ).fetchone()
        return _user_dict(updated)


def delete_shop_user(shop_id: int) -> None:
    """Delete a shop user and its sessions/reports."""
    with _connect() as conn:
        cur = conn.execute("DELETE FROM users WHERE id = ? AND role = 'shop'", (shop_id,))
        if cur.rowcount == 0:
            raise ValueError("Shop account not found.")


def save_report(user_id: int, report: dict[str, Any]) -> int:
    """Save a diagnostic report for a shop user."""
    dev = report.get("device", {})
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO diagnostic_reports (user_id, serial, model, brand, health_score, report_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                str(dev.get("serial", "unknown")),
                str(dev.get("model", "Unknown")),
                str(dev.get("brand", "Unknown")),
                int(report.get("health_score", 0)),
                json.dumps(report),
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )
        return int(cur.lastrowid)


def list_reports_for_user(user_id: int, limit: int = 25) -> list[dict[str, Any]]:
    """Return recent diagnostic summaries for a shop."""
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT id, serial, model, brand, health_score, created_at
            FROM diagnostic_reports
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def create_remote_session(user_id: int, ttl_minutes: int = 60) -> dict[str, Any]:
    """Create a temporary one-time remote support session code."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    code = "".join(secrets.choice(alphabet) for _ in range(8))
    now = datetime.now()
    expires = now + timedelta(minutes=ttl_minutes)
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO remote_sessions (code, user_id, status, created_at, expires_at)
            VALUES (?, ?, 'waiting', ?, ?)
            """,
            (code, user_id, now.strftime("%Y-%m-%d %H:%M:%S"), expires.strftime("%Y-%m-%d %H:%M:%S")),
        )
    return {
        "code": code,
        "status": "waiting",
        "created_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "expires_at": expires.strftime("%Y-%m-%d %H:%M:%S"),
    }


def get_remote_session(code: str) -> dict[str, Any] | None:
    """Fetch a remote session by code, returning None if missing or expired."""
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT rs.*, u.shop_name, u.phone AS shop_phone
            FROM remote_sessions rs
            JOIN users u ON u.id = rs.user_id
            WHERE rs.code = ?
            """,
            (code.strip().upper(),),
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        try:
            if datetime.now() > datetime.strptime(d["expires_at"], "%Y-%m-%d %H:%M:%S"):
                d["status"] = "expired"
        except ValueError:
            pass
        d["device"] = json.loads(d["device_json"]) if d.get("device_json") else None
        d["report"] = json.loads(d["report_json"]) if d.get("report_json") else None
        d.pop("device_json", None)
        d.pop("report_json", None)
        return d


def update_remote_session(
    code: str,
    status: str,
    device: dict[str, Any] | None = None,
    report: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Update a remote session's status and uploaded device/report data."""
    sess = get_remote_session(code)
    if not sess or sess["status"] in ("expired", "closed"):
        return None
    with _connect() as conn:
        conn.execute(
            """
            UPDATE remote_sessions
            SET status = ?,
                device_json = COALESCE(?, device_json),
                report_json = COALESCE(?, report_json)
            WHERE code = ?
            """,
            (
                status,
                json.dumps(device) if device is not None else None,
                json.dumps(report) if report is not None else None,
                code.strip().upper(),
            ),
        )
    return get_remote_session(code)


def list_firmwares(query: str = "") -> list[dict[str, Any]]:
    """List verified firmware packages, optionally filtered by brand/model/version."""
    q = query.strip().lower()
    with _connect() as conn:
        if q:
            like = f"%{q}%"
            rows = conn.execute(
                """
                SELECT * FROM firmwares
                WHERE lower(brand) LIKE ? OR lower(model) LIKE ? OR lower(version) LIKE ? OR lower(notes) LIKE ?
                ORDER BY id DESC
                """,
                (like, like, like, like),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM firmwares ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


def create_firmware(
    brand: str,
    model: str,
    download_url: str,
    version: str = "",
    mode: str = "sideload",
    partition: str = "",
    file_size: str = "",
    notes: str = "",
) -> dict[str, Any]:
    """Add a verified firmware download entry to the catalog."""
    clean_brand = brand.strip()
    clean_model = model.strip()
    clean_url = download_url.strip()
    if not clean_brand or not clean_model or not clean_url:
        raise ValueError("Brand, model, and download URL are required.")
    if not (clean_url.startswith("http://") or clean_url.startswith("https://")):
        raise ValueError("Download URL must start with http:// or https://")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO firmwares (brand, model, version, mode, partition, download_url, file_size, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                clean_brand,
                clean_model,
                version.strip(),
                mode.strip() or "sideload",
                partition.strip(),
                clean_url,
                file_size.strip(),
                notes.strip(),
                now,
            ),
        )
        row = conn.execute("SELECT * FROM firmwares WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


def delete_firmware(fw_id: int) -> None:
    """Delete a firmware entry by ID."""
    with _connect() as conn:
        conn.execute("DELETE FROM firmwares WHERE id = ?", (fw_id,))


def update_firmware(
    fw_id: int,
    brand: str,
    model: str,
    download_url: str,
    version: str = "",
    mode: str = "sideload",
    partition: str = "",
    file_size: str = "",
    notes: str = "",
) -> dict[str, Any]:
    """Update an existing firmware catalog entry."""
    clean_brand = brand.strip()
    clean_model = model.strip()
    clean_url = download_url.strip()
    if not clean_brand or not clean_model or not clean_url:
        raise ValueError("Brand, model, and download URL are required.")
    if not (clean_url.startswith("http://") or clean_url.startswith("https://")):
        raise ValueError("Download URL must start with http:// or https://")
    with _connect() as conn:
        conn.execute(
            """
            UPDATE firmwares
            SET brand = ?, model = ?, version = ?, mode = ?, partition = ?,
                download_url = ?, file_size = ?, notes = ?
            WHERE id = ?
            """,
            (
                clean_brand,
                clean_model,
                version.strip(),
                mode.strip() or "sideload",
                partition.strip(),
                clean_url,
                file_size.strip(),
                notes.strip(),
                fw_id,
            ),
        )
        row = conn.execute("SELECT * FROM firmwares WHERE id = ?", (fw_id,)).fetchone()
        if not row:
            raise ValueError("Firmware not found.")
        return dict(row)
