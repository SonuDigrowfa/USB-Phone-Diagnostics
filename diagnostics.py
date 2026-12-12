"""Core USB phone diagnostics engine using ADB and Fastboot."""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import subprocess
import sys
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent

_FRP_DEBUG_LOG: list[str] = []
_FRP_DEBUG_LOCK = threading.Lock()


def _frp_log_path() -> Path:
    """Location of frp_debug.log — next to the exe when frozen by PyInstaller,
    because __file__-based BASE_DIR points to a hidden temp dir in that case."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "frp_debug.log"
    return BASE_DIR / "frp_debug.log"


def log_frp_debug(line: str) -> None:
    """Append a debug line to the in-memory FRP log and frp_debug.log file."""
    entry = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {line}"
    with _FRP_DEBUG_LOCK:
        _FRP_DEBUG_LOG.append(entry)
        if len(_FRP_DEBUG_LOG) > 500:
            del _FRP_DEBUG_LOG[:-500]
    try:
        with open(_frp_log_path(), "a", encoding="utf-8") as fh:
            fh.write(entry + "\n")
    except Exception:
        pass


def get_frp_debug_logs() -> list[str]:
    """Return the recent FRP action debug log lines."""
    with _FRP_DEBUG_LOCK:
        return list(_FRP_DEBUG_LOG)


def find_tool(name: str) -> str | None:
    """Locate adb or fastboot in bundled PyInstaller dir, local folders, Android SDK, or system PATH."""
    exe_name = f"{name}.exe" if os.name == "nt" else name
    local_candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        local_candidates.extend([
            Path(meipass) / "platform-tools" / exe_name,
            Path(meipass) / exe_name,
        ])
    local_candidates.extend([
        BASE_DIR / "platform-tools" / exe_name,
        BASE_DIR / exe_name,
    ])
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            local_candidates.append(Path(local_app_data) / "Android" / "Sdk" / "platform-tools" / exe_name)
        local_candidates.extend([
            Path("C:/platform-tools") / exe_name,
            Path("C:/adb") / exe_name,
        ])
    for candidate in local_candidates:
        if candidate.is_file():
            return str(candidate)
    return shutil.which(name)


def run_cmd(cmd: list[str], timeout: int = 10) -> tuple[int, str, str]:
    """Run a subprocess command safely and return (returncode, stdout, stderr)."""
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except subprocess.TimeoutExpired:
        return -1, "", "Command timed out"
    except FileNotFoundError:
        return -1, "", f"Tool not found: {cmd[0]}"
    except Exception as exc:
        return -1, "", str(exc)


def _ios_available() -> bool:
    """Return True if pymobiledevice3 is available for iOS diagnostics."""
    try:
        import pymobiledevice3  # noqa: F401
        return True
    except Exception:
        return False


def get_environment_status() -> dict[str, Any]:
    """Return availability of ADB, Fastboot, and iOS tools.

    Availability is verified by actually executing the tools (`adb version` /
    `fastboot --version`), not just checking that the file exists on disk.
    """
    adb_path = find_tool("adb")
    fastboot_path = find_tool("fastboot")

    adb_working = False
    adb_version = ""
    if adb_path:
        rc, out, _ = run_cmd([adb_path, "version"], timeout=8)
        adb_working = rc == 0 and "Android Debug Bridge" in out
        if adb_working:
            first_line = out.splitlines()[0].strip() if out else ""
            adb_version = first_line

    fastboot_working = False
    fastboot_version = ""
    if fastboot_path:
        rc, out, _ = run_cmd([fastboot_path, "--version"], timeout=8)
        fastboot_working = rc == 0
        if fastboot_working:
            for line in out.splitlines():
                if "Version" in line:
                    fastboot_version = line.strip()
                    break
            if not fastboot_version and out:
                fastboot_version = out.splitlines()[0].strip()

    return {
        "adb_available": adb_path is not None,
        "adb_working": adb_working,
        "adb_version": adb_version,
        "adb_path": adb_path,
        "fastboot_available": fastboot_path is not None,
        "fastboot_working": fastboot_working,
        "fastboot_version": fastboot_version,
        "fastboot_path": fastboot_path,
        "ios_available": _ios_available(),
    }


def list_connected_devices() -> list[dict[str, str]]:
    """List connected Android devices in ADB or Fastboot mode."""
    devices: list[dict[str, str]] = []
    adb_path = find_tool("adb")
    if adb_path:
        rc, out, _ = run_cmd([adb_path, "devices", "-l"], timeout=8)
        if rc == 0:
            for line in out.splitlines()[1:]:
                line = line.strip()
                if not line:
                    continue
                parts = line.split()
                serial = parts[0]
                state = parts[1] if len(parts) > 1 else "unknown"
                model_match = re.search(r"model:(\S+)", line)
                device_match = re.search(r"device:(\S+)", line)
                devices.append({
                    "serial": serial,
                    "mode": "adb",
                    "state": state,
                    "model": (model_match.group(1).replace("_", " ") if model_match else "Android Device"),
                    "codename": device_match.group(1) if device_match else "",
                })

    fastboot_path = find_tool("fastboot")
    if fastboot_path:
        rc, out, _ = run_cmd([fastboot_path, "devices"], timeout=6)
        if rc == 0:
            for line in out.splitlines():
                line = line.strip()
                if not line:
                    continue
                parts = line.split()
                if len(parts) >= 2:
                    devices.append({
                        "serial": parts[0],
                        "mode": "fastboot",
                        "state": parts[1],
                        "model": "Fastboot Device",
                        "codename": "",
                    })

    if _ios_available():
        try:
            async def _list_ios() -> list[dict[str, str]]:
                from pymobiledevice3.lockdown import create_using_usbmux
                from pymobiledevice3.usbmux import list_devices

                found: list[dict[str, str]] = []
                for dev in await list_devices():
                    if getattr(dev, "connection_type", "USB") != "USB":
                        continue
                    udid = getattr(dev, "serial", "")
                    if not udid:
                        continue
                    model = "iPhone / iPad"
                    codename = ""
                    state = "device"
                    try:
                        ld = await create_using_usbmux(serial=udid)
                        vals = ld.all_values or {}
                        model = str(vals.get("ProductType") or vals.get("DeviceName") or "iPhone / iPad")
                        codename = str(vals.get("HardwareModel") or "")
                    except Exception:
                        state = "unpaired (Tap Trust)"
                    found.append({
                        "serial": udid,
                        "mode": "ios",
                        "state": state,
                        "model": model,
                        "codename": codename,
                    })
                return found

            devices.extend(asyncio.run(_list_ios()))
        except Exception:
            pass

    return devices


def _adb_shell(adb_path: str, serial: str, shell_cmd: str, timeout: int = 8) -> str:
    rc, out, _ = run_cmd([adb_path, "-s", serial, "shell", shell_cmd], timeout=timeout)
    return out if rc == 0 else ""


def _parse_battery(raw: str) -> dict[str, Any]:
    health_map = {
        "1": "Unknown",
        "2": "Good",
        "3": "Overheat",
        "4": "Dead",
        "5": "Over Voltage",
        "6": "Unspecified Failure",
        "7": "Cold",
    }
    status_map = {
        "1": "Unknown",
        "2": "Charging",
        "3": "Discharging",
        "4": "Not Charging",
        "5": "Full",
    }
    data: dict[str, Any] = {
        "level": None,
        "status": "Unknown",
        "health": "Unknown",
        "temperature_c": None,
        "voltage_mv": None,
        "technology": "Unknown",
        "charge_counter_mah": None,
        "ac_powered": False,
        "usb_powered": False,
    }
    for line in raw.splitlines():
        if ":" not in line:
            continue
        k, v = [p.strip() for p in line.split(":", 1)]
        kl = k.lower()
        if kl == "level" and v.isdigit():
            data["level"] = int(v)
        elif kl == "status":
            data["status"] = status_map.get(v, v)
        elif kl == "health":
            data["health"] = health_map.get(v, v)
        elif kl == "temperature" and v.lstrip("-").isdigit():
            data["temperature_c"] = round(int(v) / 10.0, 1)
        elif kl == "voltage" and v.isdigit():
            val = int(v)
            data["voltage_mv"] = val if val > 100 else val * 1000
        elif kl == "technology" and v:
            data["technology"] = v
        elif kl == "charge counter" and v.isdigit():
            data["charge_counter_mah"] = round(int(v) / 1000.0, 1)
        elif kl == "ac powered":
            data["ac_powered"] = v.lower() == "true"
        elif kl == "usb powered":
            data["usb_powered"] = v.lower() == "true"
    return data


def _parse_storage(raw: str) -> dict[str, Any]:
    """Parse `df -k /data` output."""
    for line in raw.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 5 and parts[1].isdigit() and parts[2].isdigit() and parts[3].isdigit():
            total_gb = round(int(parts[1]) / (1024 * 1024), 2)
            used_gb = round(int(parts[2]) / (1024 * 1024), 2)
            free_gb = round(int(parts[3]) / (1024 * 1024), 2)
            pct = round((used_gb / total_gb) * 100, 1) if total_gb > 0 else 0.0
            return {
                "total_gb": total_gb,
                "used_gb": used_gb,
                "free_gb": free_gb,
                "used_percent": pct,
            }
    return {"total_gb": None, "used_gb": None, "free_gb": None, "used_percent": None}


def _parse_memory(raw: str) -> dict[str, Any]:
    """Parse `/proc/meminfo` output."""
    mem_total_kb = None
    mem_avail_kb = None
    for line in raw.splitlines():
        if line.startswith("MemTotal:"):
            m = re.search(r"(\d+)", line)
            if m:
                mem_total_kb = int(m.group(1))
        elif line.startswith("MemAvailable:"):
            m = re.search(r"(\d+)", line)
            if m:
                mem_avail_kb = int(m.group(1))
    if mem_total_kb:
        total_gb = round(mem_total_kb / (1024 * 1024), 2)
        avail_gb = round((mem_avail_kb or 0) / (1024 * 1024), 2)
        used_pct = round(((total_gb - avail_gb) / total_gb) * 100, 1) if total_gb > 0 else 0.0
        return {
            "total_gb": total_gb,
            "available_gb": avail_gb,
            "used_percent": used_pct,
        }
    return {"total_gb": None, "available_gb": None, "used_percent": None}


def _parse_uptime(raw: str) -> str:
    """Parse `/proc/uptime` seconds into human-readable duration."""
    try:
        secs = int(float(raw.split()[0]))
        days, rem = divmod(secs, 86400)
        hours, rem = divmod(rem, 3600)
        mins, _ = divmod(rem, 60)
        if days > 0:
            return f"{days}d {hours}h {mins}m"
        return f"{hours}h {mins}m"
    except Exception:
        return "Unknown"


def _parse_top_processes(raw: str) -> list[dict[str, str]]:
    """Extract top CPU/memory processes from `top -n 1 -b`."""
    procs: list[dict[str, str]] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or not line[0].isdigit():
            continue
        parts = line.split()
        if len(parts) >= 12:
            procs.append({
                "pid": parts[0],
                "user": parts[1],
                "cpu": parts[8] + "%",
                "mem": parts[9] + "%",
                "name": parts[-1],
            })
        if len(procs) >= 8:
            break
    return procs


def _parse_sensors(raw: str) -> list[str]:
    """Extract unique sensor names from `dumpsys sensorservice`."""
    sensors: list[str] = []
    seen: set[str] = set()
    for line in raw.splitlines():
        if "|" in line and "0x" in line:
            name = line.split("|")[0].strip()
            # Strip leading handle like "0x00000001) "
            name = re.sub(r"^0x[0-9a-fA-F]+\)\s*", "", name).strip()
            if name and name not in seen:
                seen.add(name)
                sensors.append(name)
    return sensors[:20]


def _analyze_faults(report: dict[str, Any]) -> tuple[int, list[dict[str, str]]]:
    """Evaluate collected metrics and produce health score + issue list."""
    score = 100
    issues: list[dict[str, str]] = []

    mode = report.get("device", {}).get("mode", "adb")
    if mode == "fastboot":
        score -= 40
        issues.append({
            "severity": "critical",
            "category": "Boot / OS",
            "title": "Device Stuck in Fastboot Mode",
            "detail": "Phone normal Android OS mein boot nahi ho raha aur Fastboot/Bootloader mode mein hai.",
            "recommendation": "Bootloader status check karein; agar bootloop hai toh official stock firmware re-flash karne ki zaroorat ho sakti hai.",
        })
        return max(score, 0), issues

    bat = report.get("battery", {})
    health = bat.get("health", "Unknown")
    temp = bat.get("temperature_c")
    level = bat.get("level")

    if health not in ("Good", "Unknown"):
        score -= 30
        issues.append({
            "severity": "critical",
            "category": "Battery",
            "title": f"Battery Health Issue: {health}",
            "detail": f"System battery health '{health}' report kar raha hai.",
            "recommendation": "Battery replacement ya charging IC inspection ki zaroorat hai.",
        })
    if temp is not None and temp >= 43.0:
        score -= 20
        issues.append({
            "severity": "warning",
            "category": "Thermal",
            "title": f"High Battery Temperature ({temp}°C)",
            "detail": "Device normal limit (42°C) se zyada garam ho raha hai.",
            "recommendation": "Background heavy apps close karein, charger/cable check karein, aur thermal paste/hardware inspect karein.",
        })
    if level is not None and level <= 10 and not (bat.get("ac_powered") or bat.get("usb_powered")):
        score -= 5
        issues.append({
            "severity": "info",
            "category": "Battery",
            "title": f"Low Battery Level ({level}%)",
            "detail": "Diagnostic test ke dauran battery kaafi kam hai.",
            "recommendation": "Testing ya firmware update se pehle phone ko kam se kam 30% charge karein.",
        })

    storage = report.get("storage", {})
    used_pct = storage.get("used_percent")
    if used_pct is not None and used_pct >= 90.0:
        score -= 15
        issues.append({
            "severity": "warning",
            "category": "Storage",
            "title": f"Internal Storage Almost Full ({used_pct}%)",
            "detail": f"Sirf {storage.get('free_gb')} GB free bacha hai, jisse phone hang ya slow ho sakta hai.",
            "recommendation": "Unused apps, cache, aur media backup karke kam se kam 15-20% space free karein.",
        })

    mem = report.get("memory", {})
    mem_pct = mem.get("used_percent")
    if mem_pct is not None and mem_pct >= 88.0:
        score -= 10
        issues.append({
            "severity": "warning",
            "category": "Memory (RAM)",
            "title": f"High RAM Usage ({mem_pct}%)",
            "detail": "Memory pressure zyada hone se apps background mein crash ya reload ho sakti hain.",
            "recommendation": "Heavy background services aur bloatware apps disable/uninstall karein.",
        })

    logs = report.get("software_logs", {})
    fatal_count = logs.get("fatal_errors", 0)
    anr_count = logs.get("anr_count", 0)
    if fatal_count > 0 or anr_count > 0:
        penalty = min(25, fatal_count * 5 + anr_count * 4)
        score -= penalty
        issues.append({
            "severity": "warning" if fatal_count < 3 else "critical",
            "category": "Software / OS",
            "title": f"App Crashes / Freezes Detected ({fatal_count} Fatal, {anr_count} ANR)",
            "detail": "System logs mein app crashes (FATAL EXCEPTION) ya 'App Not Responding' errors mile hain.",
            "recommendation": "Crash Logs tab mein affected package name dekhein, app update/reinstall karein ya OS cache wipe karein.",
        })

    if not issues:
        issues.append({
            "severity": "ok",
            "category": "System",
            "title": "No Major Hardware or Software Faults Detected",
            "detail": "Battery, storage, RAM, thermal, aur system logs normal range mein hain.",
            "recommendation": "Device healthy condition mein hai.",
        })

    return max(score, 0), issues


def _build_hardware_health(report: dict[str, Any]) -> list[dict[str, str]]:
    """Build per-part Pass/Warning/Fault summary for quick visual inspection."""
    mode = report.get("device", {}).get("mode", "adb")
    if mode == "fastboot":
        return [
            {"part": "Boot / OS", "status": "fault", "label": "Bootloader Stuck"},
            {"part": "Battery", "status": "info", "label": "N/A in Fastboot"},
            {"part": "Storage", "status": "info", "label": "N/A in Fastboot"},
            {"part": "RAM", "status": "info", "label": "N/A in Fastboot"},
            {"part": "Sensors", "status": "info", "label": "N/A in Fastboot"},
            {"part": "SIM / Modem", "status": "info", "label": "N/A in Fastboot"},
        ]

    bat = report.get("battery", {})
    bat_health = bat.get("health", "Unknown")
    temp = bat.get("temperature_c")
    sto_pct = report.get("storage", {}).get("used_percent")
    ram_pct = report.get("memory", {}).get("used_percent")
    sensors = report.get("sensors", [])
    sim_state = str(report.get("connectivity", {}).get("sim_state", "Unknown"))
    fatal = report.get("software_logs", {}).get("fatal_errors", 0)

    items: list[dict[str, str]] = []

    if bat_health in ("Good", "Unknown"):
        items.append({"part": "Battery", "status": "ok", "label": f"{bat_health} ({bat.get('level', '--')}%)"})
    else:
        items.append({"part": "Battery", "status": "fault", "label": bat_health})

    if temp is not None and temp >= 43.0:
        items.append({"part": "Thermal", "status": "warning", "label": f"Hot ({temp}°C)"})
    else:
        items.append({"part": "Thermal", "status": "ok", "label": f"Normal ({temp}°C)" if temp is not None else "Normal"})

    if sto_pct is not None and sto_pct >= 90.0:
        items.append({"part": "Storage", "status": "warning", "label": f"Nearly Full ({sto_pct}%)"})
    else:
        items.append({"part": "Storage", "status": "ok", "label": f"Healthy ({sto_pct}%)" if sto_pct is not None else "OK"})

    if ram_pct is not None and ram_pct >= 88.0:
        items.append({"part": "RAM Memory", "status": "warning", "label": f"High Load ({ram_pct}%)"})
    else:
        items.append({"part": "RAM Memory", "status": "ok", "label": f"Normal ({ram_pct}%)" if ram_pct is not None else "OK"})

    items.append({
        "part": "Sensors",
        "status": "ok" if len(sensors) > 0 else "warning",
        "label": f"{len(sensors)} Active" if len(sensors) > 0 else "Not Detected",
    })

    sim_ok = "READY" in sim_state.upper()
    items.append({
        "part": "SIM / Modem",
        "status": "ok" if sim_ok else "info",
        "label": "SIM Ready" if sim_ok else sim_state,
    })

    items.append({
        "part": "OS Stability",
        "status": "ok" if fatal == 0 else ("warning" if fatal < 3 else "fault"),
        "label": "No Crashes" if fatal == 0 else f"{fatal} Fatal Crashes",
    })

    return items


async def _run_ios_diagnostics_async(serial: str, timestamp: str) -> dict[str, Any]:
    """Collect hardware, battery, and storage diagnostics from a USB-connected iOS device."""
    from pymobiledevice3.lockdown import create_using_usbmux
    from pymobiledevice3.services.diagnostics import DiagnosticsService

    ld = await create_using_usbmux(serial=serial)
    vals = ld.all_values or {}

    product_type = str(vals.get("ProductType") or "iPhone")
    ios_ver = str(vals.get("ProductVersion") or "Unknown")
    build_ver = str(vals.get("BuildVersion") or "Unknown")
    hw_model = str(vals.get("HardwareModel") or "Unknown")
    cpu_arch = str(vals.get("CPUArchitecture") or "arm64")
    sim_status = str(vals.get("SIMStatus") or "Unknown")
    wifi_mac = str(vals.get("WiFiAddress") or "")
    bt_mac = str(vals.get("BluetoothAddress") or "")

    disk: dict[str, Any] = {}
    try:
        disk = (await ld.get_value(domain="com.apple.disk_usage")) or {}
    except Exception:
        disk = {}
    total_bytes = int(disk.get("TotalDataCapacity") or 0)
    avail_bytes = int(disk.get("TotalDataAvailable") or 0)
    total_gb = round(total_bytes / (1024 ** 3), 2) if total_bytes else None
    free_gb = round(avail_bytes / (1024 ** 3), 2) if avail_bytes else None
    used_gb = round((total_bytes - avail_bytes) / (1024 ** 3), 2) if total_bytes else None
    used_pct = round(((total_bytes - avail_bytes) / total_bytes) * 100.0, 1) if total_bytes else None

    bat_raw: dict[str, Any] = {}
    try:
        async with DiagnosticsService(ld) as diag:
            bat_raw = (await diag.get_battery()) or {}
    except Exception:
        bat_raw = {}

    level = bat_raw.get("CurrentCapacity")
    cycles = bat_raw.get("CycleCount")
    design_cap = bat_raw.get("DesignCapacity")
    nominal_cap = bat_raw.get("NominalChargeCapacity") or bat_raw.get("AppleRawMaxCapacity")
    raw_temp = bat_raw.get("Temperature")
    temp_c = round(raw_temp / 100.0, 1) if isinstance(raw_temp, (int, float)) and raw_temp > 100 else raw_temp
    is_charging = bool(bat_raw.get("IsCharging", False))

    health_str = "Good"
    if isinstance(design_cap, (int, float)) and isinstance(nominal_cap, (int, float)) and design_cap > 0:
        cap_pct = round((nominal_cap / design_cap) * 100.0, 1)
        if cap_pct < 80:
            health_str = f"Service ({cap_pct}%)"
        else:
            health_str = f"Good ({cap_pct}%)"

    report = {
        "timestamp": timestamp,
        "device": {
            "serial": serial,
            "mode": "ios",
            "brand": "Apple",
            "model": product_type,
            "android_version": f"iOS {ios_ver}",
            "security_patch": "Apple iOS",
            "build_id": build_ver,
            "bootloader": "Locked (Apple)",
        },
        "battery": {
            "level": level,
            "health": health_str,
            "temperature_c": temp_c,
            "voltage_mv": bat_raw.get("Voltage"),
            "status": "Charging" if is_charging else "Discharging",
            "plugged": "USB" if bat_raw.get("ExternalConnected") else "None",
            "cycle_count": cycles,
        },
        "storage": {
            "total_gb": total_gb,
            "used_gb": used_gb,
            "free_gb": free_gb,
            "used_percent": used_pct,
        },
        "memory": {
            "total_mb": None,
            "used_mb": None,
            "free_mb": None,
            "used_percent": None,
        },
        "network": {
            "wifi_enabled": bool(wifi_mac),
            "bluetooth_enabled": bool(bt_mac),
            "sim_state": "READY" if "Ready" in sim_status else sim_status,
        },
        "hardware": {
            "soc": hw_model,
            "cpu_abi": cpu_arch,
            "cpu_cores": "Apple Silicon",
            "resolution": "N/A",
            "density_dpi": "N/A",
            "uptime_hours": None,
            "third_party_apps": None,
            "sensors": ["iOS CoreMotion / Proximity / ALS"],
        },
        "top_processes": [],
        "logs": {"fatal_count": 0, "anr_count": 0, "recent_errors": []},
    }
    score, issues = _analyze_faults(report)
    report["health_score"] = score
    report["issues"] = issues
    report["hardware_health"] = _build_hardware_health(report)
    return report


def run_diagnostics(serial: str, mode: str = "adb") -> dict[str, Any]:
    """Run full diagnostics on a connected USB device."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if mode == "ios":
        if not _ios_available():
            raise RuntimeError("iOS diagnostics library (pymobiledevice3) is not available.")
        return asyncio.run(_run_ios_diagnostics_async(serial, timestamp))

    if mode == "fastboot":
        fastboot_path = find_tool("fastboot")
        if not fastboot_path:
            raise RuntimeError("Fastboot tool not found on this system.")
        unlocked = "Unknown"
        product = "Unknown"
        _, out, err = run_cmd([fastboot_path, "-s", serial, "getvar", "all"], timeout=6)
        combined = f"{out}\n{err}"
        m_prod = re.search(r"product:\s*(\S+)", combined)
        m_unlk = re.search(r"unlocked:\s*(\S+)", combined)
        if m_prod:
            product = m_prod.group(1)
        if m_unlk:
            unlocked = m_unlk.group(1)
        report = {
            "timestamp": timestamp,
            "device": {
                "serial": serial,
                "mode": "fastboot",
                "brand": "Unknown",
                "model": product,
                "android_version": "N/A (Bootloader)",
                "security_patch": "N/A",
                "build_id": "N/A",
                "bootloader_unlocked": unlocked,
                "uptime": "N/A",
            },
            "hardware": {},
            "battery": {},
            "storage": {},
            "memory": {},
            "connectivity": {},
            "sensors": [],
            "top_processes": [],
            "software_logs": {"fatal_errors": 0, "anr_count": 0, "recent_errors": []},
        }
        score, issues = _analyze_faults(report)
        report["health_score"] = score
        report["issues"] = issues
        report["hardware_health"] = _build_hardware_health(report)
        return report

    adb_path = find_tool("adb")
    if not adb_path:
        raise RuntimeError("ADB tool not found. Please install Android Platform Tools.")

    brand = _adb_shell(adb_path, serial, "getprop ro.product.brand") or "Unknown"
    model = _adb_shell(adb_path, serial, "getprop ro.product.model") or "Android Device"
    android_ver = _adb_shell(adb_path, serial, "getprop ro.build.version.release") or "Unknown"
    sec_patch = _adb_shell(adb_path, serial, "getprop ro.build.version.security_patch") or "Unknown"
    build_id = _adb_shell(adb_path, serial, "getprop ro.build.display.id") or "Unknown"
    bootloader = _adb_shell(adb_path, serial, "getprop ro.boot.flash.locked")
    bootloader_state = "Locked" if bootloader == "1" else ("Unlocked" if bootloader == "0" else "Unknown")

    cpu_abi = _adb_shell(adb_path, serial, "getprop ro.product.cpu.abi") or "Unknown"
    soc = _adb_shell(adb_path, serial, "getprop ro.board.platform") or _adb_shell(adb_path, serial, "getprop ro.hardware") or "Unknown"
    cpu_cores = _adb_shell(adb_path, serial, "nproc") or "Unknown"
    wm_size = _adb_shell(adb_path, serial, "wm size")
    wm_density = _adb_shell(adb_path, serial, "wm density")
    uptime_raw = _adb_shell(adb_path, serial, "cat /proc/uptime")
    pkg_count_raw = _adb_shell(adb_path, serial, "pm list packages -3 | wc -l")

    battery_raw = _adb_shell(adb_path, serial, "dumpsys battery")
    storage_raw = _adb_shell(adb_path, serial, "df -k /data")
    mem_raw = _adb_shell(adb_path, serial, "cat /proc/meminfo")
    wifi_raw = _adb_shell(adb_path, serial, "dumpsys wifi | head -n 20")
    bt_state = _adb_shell(adb_path, serial, "settings get global bluetooth_on")
    sim_state = _adb_shell(adb_path, serial, "getprop gsm.sim.state") or "Unknown"
    sensor_raw = _adb_shell(adb_path, serial, "dumpsys sensorservice | head -n 45")
    top_raw = _adb_shell(adb_path, serial, "top -n 1 -b -m 10", timeout=10)

    log_raw = _adb_shell(adb_path, serial, "logcat -d -t 250 *:E", timeout=10)
    recent_errors: list[str] = []
    fatal_count = 0
    anr_count = 0
    for line in log_raw.splitlines():
        if "FATAL EXCEPTION" in line:
            fatal_count += 1
        if "ANR in " in line:
            anr_count += 1
        if line.strip() and not line.startswith("---------"):
            recent_errors.append(line.strip())
    recent_errors = recent_errors[-50:]

    resolution = wm_size.replace("Physical size:", "").strip() if wm_size else "Unknown"
    density = wm_density.replace("Physical density:", "").strip() if wm_density else "Unknown"

    report = {
        "timestamp": timestamp,
        "device": {
            "serial": serial,
            "mode": "adb",
            "brand": brand,
            "model": model,
            "android_version": android_ver,
            "security_patch": sec_patch,
            "build_id": build_id,
            "bootloader_unlocked": bootloader_state,
            "uptime": _parse_uptime(uptime_raw),
        },
        "hardware": {
            "soc": soc,
            "cpu_abi": cpu_abi,
            "cpu_cores": cpu_cores,
            "screen_resolution": resolution,
            "screen_density": f"{density} dpi" if density != "Unknown" else "Unknown",
            "user_apps_count": pkg_count_raw.strip() if pkg_count_raw.strip().isdigit() else "Unknown",
        },
        "battery": _parse_battery(battery_raw),
        "storage": _parse_storage(storage_raw),
        "memory": _parse_memory(mem_raw),
        "connectivity": {
            "wifi_enabled": "Wi-Fi is enabled" in wifi_raw,
            "bluetooth_enabled": bt_state.strip() == "1",
            "sim_state": sim_state,
        },
        "sensors": _parse_sensors(sensor_raw),
        "top_processes": _parse_top_processes(top_raw),
        "software_logs": {
            "fatal_errors": fatal_count,
            "anr_count": anr_count,
            "recent_errors": recent_errors,
        },
    }
    score, issues = _analyze_faults(report)
    report["health_score"] = score
    report["issues"] = issues
    report["hardware_health"] = _build_hardware_health(report)
    return report


def capture_screenshot(serial: str) -> bytes:
    """Capture a live PNG screenshot from an ADB or iOS device."""
    adb_path = find_tool("adb")
    if adb_path:
        proc = subprocess.run(
            [adb_path, "-s", serial, "exec-out", "screencap", "-p"],
            capture_output=True,
            timeout=12,
        )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout

    if _ios_available():
        try:
            async def _shot_ios() -> bytes:
                from pymobiledevice3.lockdown import create_using_usbmux
                from pymobiledevice3.services.screenshot import ScreenshotService

                ld = await create_using_usbmux(serial=serial)
                async with ScreenshotService(ld) as shot:
                    return await shot.take_screenshot()

            return asyncio.run(_shot_ios())
        except Exception as exc:
            raise RuntimeError(f"Failed to capture iOS screenshot: {exc}") from exc

    raise RuntimeError("Failed to capture screenshot from device.")


def perform_device_action(serial: str, mode: str, action: str, old_pin: str = "") -> str:
    """Execute safe diagnostic/reboot/utility actions on a connected device."""
    allowed_adb = {
        "reboot_normal": ["reboot"],
        "reboot_recovery": ["reboot", "recovery"],
        "reboot_bootloader": ["reboot", "bootloader"],
        "clear_logcat": ["logcat", "-c"],
        "wake_screen": ["shell", "input", "keyevent", "KEYCODE_WAKEUP"],
        "open_settings": ["shell", "am", "start", "-a", "android.settings.SETTINGS"],
        "open_battery_settings": ["shell", "am", "start", "-a", "android.intent.action.POWER_USAGE_SUMMARY"],
        "open_device_info": ["shell", "am", "start", "-a", "android.settings.DEVICE_INFO_SETTINGS"],
        "frp_factory_reset": ["shell", "recovery", "--wipe_data"],
    }
    allowed_fastboot = {
        "reboot_normal": ["reboot"],
        "reboot_bootloader": ["reboot-bootloader"],
        "frp_factory_reset": ["erase", "userdata"],
    }

    if mode == "ios":
        if not _ios_available():
            raise RuntimeError("iOS diagnostics library is not available.")

        async def _act_ios() -> str:
            from pymobiledevice3.lockdown import create_using_usbmux
            from pymobiledevice3.services.diagnostics import DiagnosticsService

            ld = await create_using_usbmux(serial=serial)
            if action == "frp_check":
                vals = ld.all_values or {}
                product_type = str(vals.get("ProductType") or "iPhone/iPad")
                activation_locked = str(vals.get("ActivationLocked") or vals.get("ActivationBootstrappedInUnlockState") or "Unknown")
                return (
                    f"FRP (Activation Lock) status on {serial} ({product_type}): "
                    f"ActivationLock={activation_locked}. Check iCloud settings on device for full status."
                )
            async with DiagnosticsService(ld) as diag:
                if action == "reboot_normal":
                    await diag.restart()
                    return f"Restarted iOS device {serial}"
                if action == "shutdown":
                    await diag.shutdown()
                    return f"Shut down iOS device {serial}"
                if action == "frp_factory_reset":
                    await diag.erase()
                    return f"Erased iOS device {serial} (all content & settings)."
            raise ValueError(f"Action '{action}' is not supported for iOS devices.")

        return asyncio.run(_act_ios())

    if mode == "fastboot":
        fastboot_path = find_tool("fastboot")
        if not fastboot_path:
            raise RuntimeError("Fastboot tool not found.")
        if action == "frp_check":
            rc, out, _ = run_cmd([fastboot_path, "-s", serial, "getvar", "unlocked"], timeout=6)
            unlocked = out.strip().split(":")[-1].strip() if rc == 0 else "unknown"
            log_frp_debug(f"[frp_check fastboot] getvar unlocked: rc={rc} -> {unlocked!r}")
            return (
                f"FRP status on {serial} (Fastboot mode): detailed FRP check requires ADB mode "
                f"(USB debugging ON). Bootloader unlocked state: {unlocked}. "
                "Use FRP Factory Reset here to erase userdata."
            )
        if action == "frp_remove_lock":
            return (
                f"FRP Remove Lock requires ADB mode on {serial}. Reboot the phone to Android "
                "(USB debugging ON) and run 'FRP Remove Lock (No Data Loss)' there, or use "
                "'FRP Factory Reset' here (fastboot erase userdata) which wipes all data."
            )
        if action not in allowed_fastboot:
            raise ValueError(f"Action '{action}' is not supported in fastboot mode.")
        rc, _, err = run_cmd([fastboot_path, "-s", serial, *allowed_fastboot[action]], timeout=10)
        if rc != 0:
            raise RuntimeError(err or "Fastboot command failed.")
        return f"Executed {action} on {serial}"

    adb_path = find_tool("adb")
    if not adb_path:
        raise RuntimeError("ADB tool not found.")

    if action == "frp_remove_lock":
        # Probe: does the ADB shell have write access to /data/system?
        # On Infinix XOS / MIUI etc. this fails when 'USB debugging
        # (Security settings)' is OFF, which is why changes get ignored.
        rc, out, _ = run_cmd(
            [adb_path, "-s", serial, "shell",
             "touch /data/system/.frp_probe 2>/dev/null && rm -f /data/system/.frp_probe && echo PROBE_OK"],
            timeout=10,
        )
        system_writable = "PROBE_OK" in out
        log_frp_debug(
            f"[frp_remove_lock] probe /data/system writable: rc={rc} out={out.strip()!r} -> writable={system_writable}"
        )

        # --- Step 1: unlink Google account (multiple methods, soft failures) ---
        # Some devices lack the GMS content provider; 'pm clear' is the fallback.
        account_ok = False
        account_steps = [
            ("Delete GMS accounts via content provider",
             ["shell", "content", "delete", "--uri", "content://com.google.android.gms.settings/.accounts"]),
            ("Clear Google Play Services data (pm clear)",
             ["shell", "pm", "clear", "com.google.android.gms"]),
        ]
        for label, args in account_steps:
            rc, out, err = run_cmd([adb_path, "-s", serial, *args], timeout=15)
            ok = rc == 0 and "Exception" not in err and "Error" not in err
            log_frp_debug(
                f"[frp_remove_lock] account step '{label}': rc={rc} ok={ok} "
                f"out={out.strip()[:200]!r} err={err.strip()[:200]!r}"
            )
            account_ok = account_ok or ok

        # --- Step 2: screen lock — try candidate commands, stop at first clean
        # success. Some OEM skins (e.g. Infinix XOS) reject 'locksettings clear'
        # without --old or 'set-pin', and these devices return rc=0 even when
        # the command threw, so success is judged by output text too. When the
        # old PIN is unknown, a few common default PINs are tried; wrong guesses
        # only log a mismatch and never wipe user data.
        lock_candidates = []
        if old_pin.strip():
            lock_candidates.append(("clear --old <provided PIN>",
                                    ["shell", "locksettings", "clear", "--old", old_pin.strip()]))
        for guess in ("1234", "0000", "1111", "2580"):
            lock_candidates.append((f"clear --old {guess}",
                                    ["shell", "locksettings", "clear", "--old", guess]))
        lock_candidates.append(("clear (no old credential)",
                                ["shell", "locksettings", "clear"]))
        lock_candidates.append(("set-pin 1234",
                                ["shell", "locksettings", "set-pin", "1234"]))
        lock_candidates.append(("set-pin --credential 1234",
                                ["shell", "locksettings", "set-pin", "--credential", "1234"]))

        lock_clear_ok = False
        used_set_pin = False
        winning_candidate = ""
        for label, args in lock_candidates:
            rc, out, err = run_cmd([adb_path, "-s", serial, *args], timeout=15)
            combined = f"{out} {err}"
            # Real success: rc 0, no Error/Exception, and no credential-mismatch
            # text (rc=0 alone is not trustworthy on these devices).
            ok = (rc == 0 and "Error" not in combined and "Exception" not in combined
                  and "didn't match" not in combined)
            log_frp_debug(
                f"[frp_remove_lock] lock candidate '{label}': rc={rc} ok={ok} "
                f"out={out.strip()[:200]!r} err={err.strip()[:200]!r}"
            )
            if ok:
                lock_clear_ok = True
                used_set_pin = "set-pin" in label
                winning_candidate = label
                break

        # --- Step 3: best-effort lock file cleanup. Some devices deny the
        # shell user write access to /data/system (probe showed writable=False
        # on Infinix); failures are logged but not fatal — the locksettings
        # commands above run through LockSettingsService and don't need it.
        lock_files = [
            "/data/system/locksettings.db",
            "/data/system/locksettings.db-journal",
            "/data/system/locksettings.db-wal",
            "/data/system/locksettings.db-shm",
            "/data/system/password.key",
            "/data/system/access_control.key",
            "/data/system/gatekeeper.password.key",
            "/data/system/gatekeeper.pattern.key",
            "/data/system/gesture.key",
        ]
        for path in lock_files:
            rc, _, err = run_cmd([adb_path, "-s", serial, "shell", "rm", "-f", path], timeout=10)
            log_frp_debug(f"[frp_remove_lock] rm {path}: rc={rc} err={err.strip()[:120]!r}")
        for path in ("/data/system/users/0/fpdata", "/data/system/users/0/settings_fingerprint.xml"):
            rc, _, err = run_cmd([adb_path, "-s", serial, "shell", "rm", "-rf", path], timeout=10)
            log_frp_debug(f"[frp_remove_lock] rm -rf {path}: rc={rc} err={err.strip()[:120]!r}")

        # --- Step 4: verify the final state ---
        rc, out, _ = run_cmd(
            [adb_path, "-s", serial, "shell",
             "ls /data/system/locksettings.db /data/system/password.key /data/system/gesture.key 2>/dev/null | wc -l"],
            timeout=10,
        )
        lock_files_left = out.strip().isdigit() and int(out.strip()) > 0
        log_frp_debug(f"[frp_remove_lock] verify lock files: rc={rc} remaining={out.strip()!r} -> files_left={lock_files_left}")

        # If the lock still exists, make sure the phone ends up usable by
        # setting a known fallback PIN. Several syntaxes are tried; success is
        # judged by output text because these devices return rc=0 even on
        # failure (e.g. "Old password '1234' didn't match" also comes rc=0).
        fallback_pin_set = False
        fallback_verified = False
        if lock_files_left or not lock_clear_ok:
            for label, args in (
                ("set-pin 1234", ["shell", "locksettings", "set-pin", "1234"]),
                ("set-pin --credential 1234", ["shell", "locksettings", "set-pin", "--credential", "1234"]),
            ):
                rc, out, err = run_cmd([adb_path, "-s", serial, *args], timeout=15)
                combined = f"{out} {err}"
                ok = rc == 0 and "Error" not in combined and "Exception" not in combined
                log_frp_debug(
                    f"[frp_remove_lock] fallback '{label}': rc={rc} ok={ok} "
                    f"out={out.strip()[:200]!r} err={err.strip()[:200]!r}"
                )
                if ok:
                    fallback_pin_set = True
                    break
            if fallback_pin_set:
                rc_v, out_v, err_v = run_cmd(
                    [adb_path, "-s", serial, "shell", "locksettings", "verify", "--old", "1234"],
                    timeout=15,
                )
                combined_v = f"{out_v} {err_v}"
                fallback_verified = rc_v == 0 and "didn't match" not in combined_v
                log_frp_debug(
                    f"[frp_remove_lock] verify --old 1234: rc={rc_v} verified={fallback_verified} "
                    f"out={out_v.strip()[:200]!r} err={err_v.strip()[:200]!r}"
                )

        # Capture lock-related logcat lines BEFORE reboot for diagnosis
        # (GateKeeper, locksettings, etc.).
        rc_lg, out_lg, _ = run_cmd(
            [adb_path, "-s", serial, "shell",
             "logcat -d -t 300 | grep -iE 'locksettings|gatekeeper|access_control|keyguard|gsid' | tail -n 40"],
            timeout=20,
        )
        log_frp_debug(
            f"[frp_remove_lock] logcat lock-related lines: rc={rc_lg} lines={out_lg.strip()[:800]!r}"
        )

        # Reboot last so all changes are applied.
        rc_reboot, _, err_reboot = run_cmd([adb_path, "-s", serial, "reboot"], timeout=15)
        log_frp_debug(f"[frp_remove_lock] reboot: rc={rc_reboot} err={err_reboot.strip()[:200]!r}")

        brand = _adb_shell(adb_path, serial, "getprop ro.product.brand").strip().lower()
        brand_tips = {
            "infinix": (
                " Infinix (XOS) tip: if the lock still appears after reboot, enable "
                "'USB debugging (Security settings)' in Developer Options and run FRP Remove Lock again — "
                "XOS silently ignores settings changes when this toggle is off."
            ),
            "xiaomi": (
                " Xiaomi (MIUI) tip: if the lock persists, enable 'USB debugging (Security settings)' "
                "in Developer Options and retry — MIUI ignores settings changes when it is off."
            ),
            "samsung": (
                " Samsung tip: if One UI still shows the old lock, wipe the cache partition from "
                "Recovery mode (Vol Up + Power) — user data is preserved."
            ),
        }
        tip = brand_tips.get(brand, "")

        account_note = (
            "Google accounts unlinked / Google Play Services data cleared."
            if account_ok else
            "WARNING: Google account unlink steps failed — see frp_debug.log."
        )
        via_note = f" (via '{winning_candidate}')" if winning_candidate else ""
        if used_set_pin and fallback_verified:
            lock_result = f"Lock replaced with PIN 1234, verified via locksettings verify{via_note}."
            unlock_note = " After reboot, unlock with PIN 1234, then change it in Settings > Security > Screen lock."
        elif used_set_pin:
            lock_result = f"Fallback PIN 1234 set, but verification was inconclusive{via_note}."
            unlock_note = " After reboot try PIN 1234; if the old PIN still appears, see the tip below."
        elif lock_clear_ok and not lock_files_left:
            lock_result = f"Screen lock fully cleared — lock files verified gone{via_note}."
            unlock_note = " After reboot, the phone opens with no PIN — set a new one in Settings > Security."
        elif lock_clear_ok:
            lock_result = f"Lock clear command succeeded but credential files may remain{via_note}."
            unlock_note = " If the old PIN still appears, enable 'USB debugging (Security settings)' and retry."
        else:
            lock_result = ("No locksettings command succeeded cleanly — the old PIN may still be active. "
                           "Re-run with the customer's current PIN entered in the app's PIN box.")
            unlock_note = (" Last resort: FRP Factory Reset (wipes all data). You can also remove the lock "
                           "manually via Settings > Security > Screen lock if the PIN is known.")

        write_note = "" if system_writable else (
            " NOTE: shell has no write access to /data/system on this device — "
            "locksettings commands were used instead; file cleanup was best-effort."
        )
        return (
            f"FRP lock removal on {serial} (no data loss): {account_note} {lock_result}{write_note} "
            "Photos, apps, and files are safe. The phone is rebooting to apply the change."
            + unlock_note + tip
        )

    if action == "frp_factory_reset":
        # Step 1: remove Google accounts so FRP does not re-lock after wipe.
        # Step 2: clear Google Play Services data/cache.
        # Step 3: factory wipe /data via recovery.
        steps = [
            (
                "Remove Google accounts",
                ["shell", "content", "delete", "--uri", "content://com.google.android.gms.settings/.accounts"],
            ),
            ("Clear Google Play Services data", ["shell", "pm", "clear", "com.google.android.gms"]),
            ("Factory wipe data", ["shell", "recovery", "--wipe_data"]),
        ]
        for label, args in steps:
            rc, out, err = run_cmd([adb_path, "-s", serial, *args], timeout=15)
            log_frp_debug(
                f"[frp_factory_reset] step '{label}': rc={rc} out={out.strip()[:200]!r} err={err.strip()[:200]!r}"
            )
            if rc != 0:
                raise RuntimeError(f"{label} failed: {err or 'ADB command failed'}")
        return (
            f"FRP factory reset completed on {serial}: Google accounts removed, "
            "Google Play Services data cleared, and /data wiped."
        )

    if action == "frp_check":
        frp_pst = _adb_shell(adb_path, serial, "getprop ro.frp.pst").strip()
        accounts = _adb_shell(adb_path, serial, "dumpsys account | grep -i google")
        has_google_account = "Account {" in accounts or "com.google" in accounts
        log_frp_debug(
            f"[frp_check adb] ro.frp.pst={frp_pst!r} google_account_found={has_google_account} "
            f"accounts_sample={accounts.strip()[:200]!r}"
        )
        if frp_pst and frp_pst not in ("null", "(null)", ""):
            return f"FRP status on {serial}: LOCKED (FRP partition: {frp_pst})."
        if has_google_account:
            return f"FRP status on {serial}: Google account found — FRP lock may be active after factory reset."
        return f"FRP status on {serial}: No FRP lock detected (no FRP partition, no Google account)."

    if action not in allowed_adb:
        raise ValueError(f"Unsupported action: {action}")
    rc, _, err = run_cmd([adb_path, "-s", serial, *allowed_adb[action]], timeout=10)
    if rc != 0:
        raise RuntimeError(err or "ADB command failed.")
    return f"Executed {action} on {serial}"


ALLOWED_FLASH_PARTITIONS = {
    "boot",
    "init_boot",
    "recovery",
    "vbmeta",
    "dtbo",
    "super",
    "system",
    "vendor",
    "vendor_boot",
    "userdata",
    "radio",
    "bootloader",
}

_FLASH_JOBS: dict[str, dict[str, Any]] = {}
_FLASH_LOCK = threading.Lock()


def _append_flash_log(job_id: str, line: str) -> None:
    with _FLASH_LOCK:
        job = _FLASH_JOBS.get(job_id)
        if not job:
            return
        job["logs"].append(line)
        if len(job["logs"]) > 400:
            job["logs"] = job["logs"][-400:]


def start_firmware_flash(serial: str, mode: str, file_path: str, partition: str = "") -> str:
    """Start an asynchronous firmware flash job via ADB sideload or Fastboot."""
    clean_serial = serial.strip()
    clean_mode = mode.strip().lower()
    clean_path = file_path.strip().strip('"').strip("'")
    clean_part = partition.strip().lower()

    if not clean_serial:
        raise ValueError("Device serial is required.")
    if not clean_path:
        raise ValueError("Firmware file path is required.")

    target = Path(clean_path)
    if not target.is_file():
        raise ValueError(f"Firmware file not found on PC: {clean_path}")

    if clean_mode == "sideload":
        if target.suffix.lower() != ".zip":
            raise ValueError("ADB Sideload requires a .zip firmware/OTA package.")
        adb_path = find_tool("adb")
        if not adb_path:
            raise RuntimeError("ADB tool not found.")
        cmd = [adb_path, "-s", clean_serial, "sideload", str(target)]
    elif clean_mode == "fastboot_zip":
        if target.suffix.lower() != ".zip":
            raise ValueError("Fastboot update requires a .zip image package.")
        fastboot_path = find_tool("fastboot")
        if not fastboot_path:
            raise RuntimeError("Fastboot tool not found.")
        cmd = [fastboot_path, "-s", clean_serial, "update", str(target)]
    elif clean_mode == "fastboot_img":
        if target.suffix.lower() != ".img":
            raise ValueError("Fastboot partition flash requires a .img file.")
        if clean_part not in ALLOWED_FLASH_PARTITIONS:
            raise ValueError(f"Unsupported or unsafe partition: '{clean_part}'")
        fastboot_path = find_tool("fastboot")
        if not fastboot_path:
            raise RuntimeError("Fastboot tool not found.")
        cmd = [fastboot_path, "-s", clean_serial, "flash", clean_part, str(target)]
    else:
        raise ValueError(f"Unsupported flash mode: '{clean_mode}'")

    job_id = uuid.uuid4().hex[:12]
    with _FLASH_LOCK:
        _FLASH_JOBS[job_id] = {
            "job_id": job_id,
            "serial": clean_serial,
            "mode": clean_mode,
            "file": str(target),
            "partition": clean_part,
            "status": "running",
            "exit_code": None,
            "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "finished_at": None,
            "logs": [f"$ {' '.join(cmd)}"],
        }

    def _worker() -> None:
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                line = raw_line.rstrip()
                if line:
                    _append_flash_log(job_id, line)
            rc = proc.wait()
            with _FLASH_LOCK:
                job = _FLASH_JOBS[job_id]
                job["exit_code"] = rc
                job["status"] = "success" if rc == 0 else "failed"
                job["finished_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                job["logs"].append(
                    "Firmware flash completed successfully." if rc == 0 else f"Flash failed with exit code {rc}."
                )
        except Exception as exc:
            with _FLASH_LOCK:
                job = _FLASH_JOBS[job_id]
                job["exit_code"] = -1
                job["status"] = "failed"
                job["finished_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                job["logs"].append(f"Error: {exc}")

    threading.Thread(target=_worker, daemon=True).start()
    return job_id


def get_flash_job(job_id: str) -> dict[str, Any] | None:
    """Return a snapshot of a firmware flash job."""
    with _FLASH_LOCK:
        job = _FLASH_JOBS.get(job_id)
        if not job:
            return None
        return {**job, "logs": list(job["logs"])}
