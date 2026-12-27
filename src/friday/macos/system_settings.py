"""macOS System Settings, Hardware Controls, and Health Monitoring for Milestone 6.4.

Provides:
1. Audio Controls:
   - Volume get / set (0-100)
   - Mute / unmute / toggle mute
   - Audio input and output devices query and selection via system profiler / AppleScript
2. Display & Appearance:
   - Display brightness query and set (reports limitation / gracefully falls back if CLI tool unavailable)
   - Dark / Light appearance get / set / toggle
   - Focus Mode / Do Not Disturb status (read-only; no unsupported toggle claims)
3. Hardware & System Monitoring:
   - Battery level, charging state, time remaining
   - Battery health where reliably exposed by macOS (ioreg capacity)
   - Memory pressure where available (memory_pressure)
   - Thermal state & throttling alerts (pmset -g therm)
   - CPU utilization (psutil)
   - RAM utilization (psutil: total, used, free, available, percent)
   - Disk storage (total, used, free, percent)
   - System uptime (psutil boot_time)
   - Operating system version (platform.mac_ver)
   - Wi-Fi status (SSID, power state on/off via networksetup)
   - Bluetooth status (power state on/off via blueutil)
4. Power & Connectivity Controls (Protected by Confirmation):
   - Wi-Fi enable / disable
   - Bluetooth enable / disable
   - Screen lock (macOS lock screen)
   - Sleep system
   - Restart system (Safe simulation unless separately authorized)
   - Shutdown system (Safe simulation unless separately authorized)
5. Comprehensive System Health Report:
   - Generated and saved strictly inside ~/Desktop/friday workspace/reports/

Unavailable telemetry is reported as an error or "unsupported" outcome. Measured
zero (for example 0% volume or 0% brightness) is never confused with unavailability.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import time
from pathlib import Path
from threading import RLock
from typing import Any

from friday.logger import get_logger
from friday.security.privacy_guard import (
    validate_workspace_path,
)

logger = get_logger("SystemSettings")


# ── 1. Audio Controls ────────────────────────────────────────────────────────


_settings_lock = RLock()
_previous_settings: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}


def _remember(setting, before, result):
    if result.get("changed"):
        _previous_settings[setting] = (before, result)
    return result


def _restore(setting, read, write, fields):
    with _settings_lock:
        if setting not in _previous_settings:
            return {"error": "No previous verified state is available in this session."}
        before, applied = _previous_settings[setting]
        current = read()
        if any(current.get(field) != applied[field] for field in fields):
            return {"error": "Current state changed since FRIDAY last set it. Restore it explicitly by value."}
        result = write(before)
        if result.get("status") == "success":
            _previous_settings.pop(setting, None)
        return result


def _settings_command(command: list[str]) -> str:
    result = subprocess.run(command, capture_output=True, text=True, timeout=3.0)
    if result.returncode:
        raise OSError("macOS rejected the settings request or permission is unavailable.")
    return result.stdout.strip()


def _write_setting(command, read, before, expected):
    if "error" in before or before.get("status") == "unsupported":
        return before
    if all(before.get(key) == value for key, value in expected.items()):
        return {**before, "status": "success", "changed": False}
    try:
        _settings_command(command)
    except subprocess.TimeoutExpired:
        return {"status": "unverified", "error": "Settings request timed out. Read the current state before retrying."}
    except OSError:
        return {"error": "macOS rejected the settings request or permission is unavailable."}
    observed = None
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        observed = read()
        if not any(key not in observed or observed.get(key) != value for key, value in expected.items()):
            break
        time.sleep(0.1)
    if observed is None or any(observed.get(key) != value for key, value in expected.items()):
        return {"status": "unverified", "error": "Could not verify the requested state. No rollback was attempted."}
    return {**observed, "status": "success", "changed": True}


def get_audio_volume() -> dict[str, Any]:
    """Read output volume and mute state from the same settings snapshot."""
    script = (
        'set audioSettings to get volume settings\n'
        'return (output volume of audioSettings as text) & "," & (output muted of audioSettings as text)'
    )
    try:
        volume, mute = _settings_command(["osascript", "-e", script]).lower().split(",")
        level = int(volume)
        if 0 <= level <= 100 and mute.strip() in {"true", "false"}:
            return {"volume": level, "muted": mute.strip() == "true"}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return {"error": "Current output volume and mute state are unavailable."}


def _valid_level(level: int) -> bool:
    return type(level) is int and 0 <= level <= 100


def _set_audio_volume(level: int, before: dict[str, Any]) -> dict[str, Any]:
    result = _write_setting(
        ["osascript", "-e", f"set volume output volume {level}"],
        get_audio_volume, before, {"volume": level, "muted": before.get("muted")},
    )
    return _remember("volume", before, result)


def set_audio_volume(level: int) -> dict[str, Any]:
    if not _valid_level(level):
        return {"error": "Volume must be a whole number between 0 and 100."}
    with _settings_lock:
        before = get_audio_volume()
        result = _set_audio_volume(level, before)
        if result.get("status") == "success":
            _previous_settings["audio"] = (before, result)
        return result


def set_audio_mute(mute: bool = True) -> dict[str, Any]:
    if type(mute) is not bool:
        return {"error": "Mute must be true or false."}
    with _settings_lock:
        before = get_audio_volume()
        result = _write_setting(
            ["osascript", "-e", f"set volume output muted {str(mute).lower()}"],
            get_audio_volume, before, {"muted": mute, "volume": before.get("volume")},
        )
        result = _remember("mute", before, result)
        if result.get("status") == "success":
            _previous_settings["audio"] = (before, result)
        return result

def restore_volume() -> dict[str, Any]:
    return _restore_audio(("volume",))


def restore_mute() -> dict[str, Any]:
    return _restore_audio(("muted",))

def _restore_audio(fields: tuple[str, ...]) -> dict[str, Any]:
    with _settings_lock:
        snapshot = None
        if "volume" in fields:
            snapshot = _previous_settings.get("volume") or _previous_settings.get("audio")
        elif "muted" in fields:
            snapshot = _previous_settings.get("mute") or _previous_settings.get("audio")
        if snapshot is None:
            return {"error": "No previous verified state is available in this session."}
        before, _applied = snapshot
        if "error" in before:
            return {"error": "No previous readable state is available for restoration."}
        current = get_audio_volume()
        if "error" not in current:
            for field in fields:
                if field == "volume" and current.get("volume") != _applied.get("volume"):
                    return {"error": "Current state changed since FRIDAY last set it. Restore it explicitly by value."}
                if field == "muted" and current.get("muted") != _applied.get("muted"):
                    return {"error": "Current state changed since FRIDAY last set it. Restore it explicitly by value."}
        required = {}
        if "volume" in fields or "muted" in fields:
            required["volume"] = before.get("volume")
            required["muted"] = before.get("muted")
        if required.get("volume") is None or not isinstance(required.get("muted"), bool):
            return {"error": "The previous verified audio state is incomplete."}
        volume_result = _write_setting(
            ["osascript", "-e", f"set volume output volume {required['volume']}"],
            get_audio_volume,
            get_audio_volume(),
            {"volume": required["volume"]},
        )
        mute_result = _write_setting(
            ["osascript", "-e", f"set volume output muted {str(required['muted']).lower()}"],
            get_audio_volume,
            get_audio_volume(),
            {"muted": required["muted"]},
        )
        if volume_result.get("status") == "success" and mute_result.get("status") == "success":
            _previous_settings.pop("audio", None)
            if "volume" in fields:
                _previous_settings.pop("volume", None)
            if "muted" in fields:
                _previous_settings.pop("mute", None)
            return {
                "status": "success",
                "changed": True,
                "restored": True,
                "volume": required["volume"],
                "muted": required["muted"],
            }
        return {"status": "unverified", "error": "Could not verify restoration of both volume and mute state."}


def toggle_audio_mute() -> dict[str, Any]:
    current = get_audio_volume()
    if "error" in current:
        return current
    return set_audio_mute(not current["muted"])


def get_audio_devices() -> dict[str, Any]:
    """Query available system audio input and output devices."""
    try:
        res = subprocess.run(
            ["system_profiler", "SPAudioDataType"],
            capture_output=True,
            text=True,
            timeout=5.0,
        )
        if res.returncode == 0:
            lines = res.stdout.splitlines()
            devices = []
            curr_dev = None
            is_input = False
            is_output = False
            default_out = False
            default_in = False

            for line in lines:
                s = line.strip()
                if line.startswith("        ") and line.endswith(":") and not line.strip().startswith("Current"):
                    if curr_dev:
                        devices.append({
                            "name": curr_dev,
                            "type": "input" if is_input else ("output" if is_output else "device"),
                            "default_output": default_out,
                            "default_input": default_in,
                        })
                    curr_dev = s.rstrip(":")
                    is_input = False
                    is_output = False
                    default_out = False
                    default_in = False
                elif "Default Input Device: Yes" in s:
                    default_in = True
                    is_input = True
                elif "Default Output Device: Yes" in s:
                    default_out = True
                    is_output = True
                elif "Input Channels:" in s:
                    is_input = True
                elif "Output Channels:" in s:
                    is_output = True

            if curr_dev:
                devices.append({
                    "name": curr_dev,
                    "type": "input" if is_input else ("output" if is_output else "device"),
                    "default_output": default_out,
                    "default_input": default_in,
                })

            if devices:
                return {"devices": devices, "count": len(devices)}
    except Exception as e:
        logger.debug(f"Audio devices query failed: {e}")

    return {"error": "Audio devices are unavailable. system_profiler SPAudioDataType query failed."}


def set_audio_device(device_name: str, device_type: str = "output") -> dict[str, Any]:
    """Switch active audio device.

    Note: macOS does not provide a native CLI for switching audio devices without
    third-party tools like SwitchAudioSource. Reports limitation gracefully if unavailable.
    """
    cmd = shutil.which("SwitchAudioSource")
    if cmd:
        t_flag = "-s" if device_type.lower() == "output" else "-m"
        try:
            res = subprocess.run([cmd, t_flag, device_name], capture_output=True, text=True, timeout=3.0)
            if res.returncode == 0:
                return {"status": "success", "device": device_name, "type": device_type}
            return {"error": f"Failed to switch device: {res.stderr.strip()}"}
        except Exception as e:
            return {"error": str(e)}

    # Graceful capability limitation report
    return {
        "status": "unsupported",
        "message": (
            f"Switching audio {device_type} to '{device_name}' requires SwitchAudioSource CLI. "
            "macOS System Settings allows manual selection under Sound settings."
        ),
        "target_device": device_name,
    }


# ── 2. Display & Appearance ──────────────────────────────────────────────────


def get_appearance() -> dict[str, Any]:
    script = 'tell application "System Events" to tell appearance preferences to get dark mode'
    try:
        value = _settings_command(["osascript", "-e", script]).lower()
        if value in {"true", "false"}:
            automatic_value = _settings_command(
                ["defaults", "read", "-g", "AppleInterfaceStyleSwitchesAutomatically"]
            ).strip().casefold()
            if automatic_value not in {"1", "0", "true", "false"}:
                return {"error": "Configured appearance mode is unavailable or malformed."}
            automatic = automatic_value in {"1", "true"}
            effective = "Dark" if value == "true" else "Light"
            configured = "Automatic" if automatic else effective
            return {
                "appearance": configured,
                "configured_appearance": configured,
                "effective_appearance": effective,
                "dark_mode": value == "true",
                "automatic": automatic,
            }
    except (OSError, subprocess.TimeoutExpired):
        pass
    return {"error": "Appearance is unavailable. System Events automation permission may be required."}


def _apply_appearance(configured: str, *, save_history: bool) -> dict[str, Any]:
    if configured not in {"Light", "Dark", "Automatic"}:
        return {"error": "Choose Light, Dark, or Automatic appearance."}
    with _settings_lock:
        before = get_appearance()
        if "error" in before:
            return before
        expected = (
            {"automatic": True}
            if configured == "Automatic"
            else {"automatic": False, "dark_mode": configured == "Dark"}
        )
        if all(before.get(key) == value for key, value in expected.items()):
            return {**before, "status": "success", "changed": False}

        history = _previous_settings.get("appearance")
        if save_history and history is None:
            _previous_settings["appearance"] = (before, None)

        try:
            if configured == "Automatic":
                _settings_command([
                    "defaults", "write", "-g", "AppleInterfaceStyleSwitchesAutomatically", "-bool", "true",
                ])
            else:
                if before.get("automatic") is True:
                    _settings_command([
                        "defaults", "write", "-g", "AppleInterfaceStyleSwitchesAutomatically", "-bool", "false",
                    ])
                script = (
                    'tell application "System Events" to tell appearance preferences '
                    f'to set dark mode to {str(configured == "Dark").lower()}'
                )
                _settings_command(["osascript", "-e", script])
        except subprocess.TimeoutExpired:
            return {
                "status": "unverified",
                "error": "Appearance request timed out. Read the current state before retrying.",
            }
        except OSError:
            return {"status": "unverified", "error": "macOS rejected the appearance request or permission is unavailable."}

        observed: dict[str, Any] = {}
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            observed = get_appearance()
            if not any(observed.get(key) != value for key, value in expected.items()):
                result = {**observed, "status": "success", "changed": True}
                if save_history:
                    original = history[0] if history else before
                    _previous_settings["appearance"] = (original, observed)
                return result
            time.sleep(0.1)
        return {
            "status": "unverified",
            "error": "Could not verify configured appearance and effective theme. No rollback was attempted.",
            **({"effective_appearance": observed.get("effective_appearance")} if observed else {}),
        }


def set_appearance(dark_mode: bool) -> dict[str, Any]:
    if type(dark_mode) is not bool:
        return {"error": "Choose Dark or Light explicitly."}
    return _apply_appearance("Dark" if dark_mode else "Light", save_history=True)


def restore_appearance() -> dict[str, Any]:
    with _settings_lock:
        if "appearance" not in _previous_settings:
            return {"error": "No previous verified state is available in this session."}
        before, applied = _previous_settings["appearance"]
        if "error" in before:
            return {"error": "No previous readable appearance state is available for restoration."}
        target = before.get("configured_appearance")
        if target not in {"Light", "Dark", "Automatic"}:
            return {"error": "The previous appearance state is unsupported."}
        current = get_appearance()
        if "error" in current:
            return current
        if isinstance(applied, dict):
            drifted = current.get("automatic") != applied.get("automatic")
            if not drifted and current.get("automatic") is False:
                drifted = current.get("dark_mode") != applied.get("dark_mode")
            if drifted:
                return {"error": "Current appearance changed since FRIDAY last set it. Restore it explicitly by value."}
        result = _apply_appearance(target, save_history=False)
        if result.get("status") == "success":
            _previous_settings.pop("appearance", None)
        return result


def toggle_appearance() -> dict[str, Any]:
    current = get_appearance()
    if "error" in current:
        return current
    return set_appearance(not current["dark_mode"])


def _brightness_unavailable() -> dict[str, Any]:
    return {
        "status": "unsupported",
        "message": "Brightness requires an existing brightness utility and a single supported built-in display.",
    }


def _read_brightness(command: str) -> dict[str, Any]:
    try:
        output = _settings_command([command, "-l"])
        displays = re.findall(r"(?mi)^display\s+(\d+):(.*)$", output)
        levels = re.findall(r"(?mi)^\s*display\s+\d+:\s+brightness\s+(\d+(?:\.\d+)?)\s*$", output)
        if (
            len(levels) == 1 and len(displays) == 2
            and all(index == "0" for index, _ in displays)
            and any(re.search(r"\bbuilt-in\b", description, re.I) for _, description in displays)
            and 0 <= float(levels[0]) <= 1
        ):
            return {"brightness": round(float(levels[0]) * 100), "target": "built-in"}
    except (OSError, subprocess.TimeoutExpired):
        pass
    return _brightness_unavailable()


def get_display_brightness() -> dict[str, Any]:
    command = shutil.which("brightness")
    return _read_brightness(command) if command else _brightness_unavailable()


def set_display_brightness(level: int, target: str = "built-in") -> dict[str, Any]:
    if not _valid_level(level):
        return {"error": "Brightness must be a whole number between 0 and 100."}
    command = shutil.which("brightness")
    if target != "built-in" or not command:
        return _brightness_unavailable()
    return _write_setting(
        [command, "-d", "0", str(level / 100)],
        lambda: _read_brightness(command), _read_brightness(command), {"brightness": level},
    )


def adjust_volume(delta: int) -> dict[str, Any]:
    if type(delta) is not int or not 1 <= abs(delta) <= 100:
        return {"error": "Adjustment must be between 1 and 100 percentage points."}
    with _settings_lock:
        before = get_audio_volume()
        if "error" in before:
            return before
        return _set_audio_volume(max(0, min(100, before["volume"] + delta)), before)


def adjust_brightness(delta: int) -> dict[str, Any]:
    if type(delta) is not int or not 1 <= abs(delta) <= 100:
        return {"error": "Adjustment must be between 1 and 100 percentage points."}
    with _settings_lock:
        before = get_display_brightness()
        if "brightness" not in before:
            return before
        return set_display_brightness(max(0, min(100, before["brightness"] + delta)))


def automatic_appearance() -> dict[str, Any]:
    return _apply_appearance("Automatic", save_history=True)


def get_focus_mode() -> dict[str, Any]:
    """Query Focus / Do Not Disturb status.

    Focus state is managed through macOS Control Center and is not reliably
    queryable through a public CLI. Reports the limitation rather than
    fabricating a Normal / not-disturbed state.
    """
    return {
        "focus_mode": "Unknown",
        "do_not_disturb": None,
        "note": "Focus state is managed via macOS Control Center and is not directly queryable via CLI.",
    }


def toggle_focus_mode() -> dict[str, Any]:
    """Focus Mode cannot be toggled or verified through a public macOS CLI.

    Reports unsupported rather than claiming an unverified toggle.
    """
    return {
        "status": "unsupported",
        "message": "Focus Mode / Do Not Disturb cannot be toggled or verified through a public CLI. Use macOS Control Center.",
    }


# ── 3. Hardware & System Monitoring ──────────────────────────────────────────


def get_battery_status() -> dict[str, Any]:
    """Retrieve detailed battery charge and charging metrics.

    Reports unavailability instead of fabricating charge or charging state when
    pmset cannot be queried.
    """
    try:
        res = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=3.0)
        if res.returncode == 0:
            out = res.stdout
            pct_m = re.search(r"(\d+)%", out)
            percentage = int(pct_m.group(1)) if pct_m else None
            is_charging = "charging" in out.lower() and "discharging" not in out.lower()
            power_source = "AC Power" if "AC Power" in out else "Battery Power"
            time_m = re.search(r"(\d+:\d+)\s+remaining", out)
            remaining = time_m.group(1) if time_m else "N/A"
            return {
                "percentage": percentage,
                "is_charging": is_charging,
                "power_source": power_source,
                "time_remaining": remaining,
            }
    except Exception as e:
        logger.debug(f"Battery check error: {e}")
    return {"percentage": None, "is_charging": None, "power_source": None, "time_remaining": "N/A", "error": "Battery status is unavailable. pmset battery query failed or permission is missing."}


def get_battery_health() -> dict[str, Any]:
    """Return only macOS's explicitly labelled maximum-capacity percentage.

    I/O Registry capacity keys are intentionally not divided: their units and
    normalization vary by hardware generation and are not encoded in the keys.
    """
    try:
        res = subprocess.run(
            ["system_profiler", "SPPowerDataType", "-json"],
            capture_output=True,
            text=True,
            timeout=5.0,
        )
        if res.returncode == 0:
            payload = json.loads(res.stdout)
            maximum_capacity = _find_reported_battery_capacity(payload)
            if maximum_capacity is not None:
                return {"health_percent": maximum_capacity, "source": "macOS System Information"}
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        logger.debug("Battery health check unavailable: %s", type(exc).__name__)
    return {"error": "Battery maximum capacity is unavailable or not reported with a verified percentage."}


def _find_reported_battery_capacity(payload: Any) -> float | None:
    if isinstance(payload, dict):
        for key, value in payload.items():
            normalized = re.sub(r"[^a-z]", "", str(key).casefold())
            if normalized in {"sppowerbatterymaxcapacity", "maximumcapacity"}:
                if isinstance(value, str):
                    match = re.fullmatch(r"\s*(\d{1,3}(?:\.\d+)?)\s*%\s*", value)
                    if match:
                        percent = float(match.group(1))
                        if 0 <= percent <= 100:
                            return percent
            found = _find_reported_battery_capacity(value)
            if found is not None:
                return found
    elif isinstance(payload, list):
        for value in payload:
            found = _find_reported_battery_capacity(value)
            if found is not None:
                return found
    return None


def get_memory_pressure() -> dict[str, Any]:
    """Retrieve system memory pressure where available.

    Uses the macOS ``memory_pressure`` utility when present. Reports unavailability
    instead of fabricating a pressure level.
    """
    command = shutil.which("memory_pressure")
    if not command:
        return {"error": "Memory pressure is unavailable. The memory_pressure utility is not installed."}
    try:
        res = subprocess.run([command], capture_output=True, text=True, timeout=3.0)
        if res.returncode == 0:
            parsed = _parse_memory_pressure(res.stdout)
            if parsed:
                return parsed
            return {"error": "Memory pressure output did not contain a recognized measurement."}
    except Exception as e:
        logger.debug(f"Memory pressure check error: {e}")
    return {"error": "Memory pressure query failed."}


def _parse_memory_pressure(output: str) -> dict[str, float]:
    result: dict[str, float] = {}
    for label, key in (
        (r"system-wide memory pressure", "pressure_percent"),
        (r"system-wide memory free percentage", "free_percent"),
    ):
        match = re.search(rf"(?mi)^\s*{label}\s*:\s*(\d{{1,3}}(?:\.\d+)?)\s*%\s*$", output)
        if match:
            value = float(match.group(1))
            if 0 <= value <= 100:
                result[key] = value
    return result


def get_thermal_status() -> dict[str, Any]:
    """Retrieve macOS thermal status and throttling warnings."""
    try:
        res = subprocess.run(["pmset", "-g", "therm"], capture_output=True, text=True, timeout=3.0)
        if res.returncode == 0:
            out = res.stdout.strip()
            # pmset -g therm prints 'Note: No thermal warning level has been recorded' when healthy
            warn = "thermal warning level has been recorded" in out.lower() and "no thermal warning" not in out.lower()
            return {
                "thermal_state": "Elevated" if warn else "Normal",
                "details": out or "No thermal warning level recorded.",
                "throttling": warn,
            }
    except Exception as e:
        logger.debug(f"Thermal check error: {e}")
    return {"error": "Thermal status is unavailable. pmset thermal query failed."}


def get_hardware_metrics() -> dict[str, Any]:
    """Retrieve CPU, RAM, and Storage utilization metrics.

    Calculates:
    - CPU utilization percentage (sampled over active delta or interval to avoid 0.0% artifacts)
    - RAM total, used, active, wired, available, and percentage (aligned with macOS Activity Monitor conventions)
    - Disk storage total, used, free, and percentage using macOS APFS pool dimensions
    """
    system = platform.system()
    data: dict[str, Any] = {
        "architecture": platform.machine() or None,
        "processor": None,
        "os_name": "macOS" if system == "Darwin" else system or None,
        "os_version": (platform.mac_ver()[0] if system == "Darwin" else platform.release()) or None,
    }
    if system == "Darwin":
        try:
            cpu_name = subprocess.run(
                ["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"], check=True,
                capture_output=True, text=True, timeout=1,
            ).stdout.strip()
            data["processor"] = cpu_name or None
        except (OSError, subprocess.SubprocessError):
            pass
    data["macos_version"] = data["os_version"] if system == "Darwin" else None
    try:
        import psutil

        data["cpu_percent"] = psutil.cpu_percent(interval=0.1)
        data["uptime_seconds"] = max(0, int(time.time() - psutil.boot_time()))


        vm = psutil.virtual_memory()
        total_gb = round(vm.total / (1024**3), 2)
        used_gb = round((vm.total - vm.available) / (1024**3), 2)
        active_gb = round(getattr(vm, "active", 0) / (1024**3), 2)
        wired_gb = round(getattr(vm, "wired", 0) / (1024**3), 2)
        avail_gb = round(vm.available / (1024**3), 2)
        ram_pct = round(((vm.total - vm.available) / vm.total) * 100.0, 1) if vm.total > 0 else vm.percent

        data["ram_total_gb"] = total_gb
        data["ram_used_gb"] = used_gb
        data["ram_active_gb"] = active_gb
        data["ram_wired_gb"] = wired_gb
        data["ram_available_gb"] = avail_gb
        data["ram_percent"] = ram_pct

    except (ImportError, OSError, RuntimeError) as exc:
        logger.debug("CPU or memory telemetry unavailable: %s", type(exc).__name__)

    try:
        du = shutil.disk_usage("/")
        disk_total = round(du.total / (1024**3), 2)
        disk_used = round(du.used / (1024**3), 2)
        disk_free = round(du.free / (1024**3), 2)
        disk_pct = round((du.used / du.total) * 100.0, 1) if du.total > 0 else 0.0

        data["disk_total_gb"] = disk_total
        data["disk_used_gb"] = disk_used
        data["disk_free_gb"] = disk_free
        data["disk_percent"] = disk_pct
    except OSError as exc:
        logger.debug("Storage telemetry unavailable: %s", type(exc).__name__)

    return data


def get_wifi_status() -> dict[str, Any]:
    """Query Wi-Fi interface power status and connected SSID."""
    try:
        res = subprocess.run(
            ["/usr/sbin/networksetup", "-getairportpower", "en0"],
            capture_output=True,
            text=True,
            timeout=3.0,
        )
        match = re.fullmatch(r"Wi-Fi Power(?: \(en0\))?: (On|Off)", res.stdout.strip())
        if res.returncode != 0 or not match:
            return {"interface": "en0", "error": "Wi-Fi power status is unavailable."}
        is_on = match[1] == "On"
        if not is_on:
            return {"interface": "en0", "power": "Off", "enabled": False, "ssid": "Unknown"}
        ssid = "Unknown"
        # Query current network SSID
        res_ssid = subprocess.run(
            ["/usr/sbin/networksetup", "-getairportnetwork", "en0"],
            capture_output=True,
            text=True,
            timeout=3.0,
        )
        if res_ssid.returncode == 0 and "Current Wi-Fi Network:" in res_ssid.stdout:
            ssid = res_ssid.stdout.split("Current Wi-Fi Network:")[1].strip()

        return {"interface": "en0", "power": "On" if is_on else "Off", "enabled": is_on, "ssid": ssid}
    except Exception as e:
        logger.debug(f"Wi-Fi check error: {e}")
    return {"interface": "en0", "error": "Wi-Fi status is unavailable. networksetup query failed or permission is missing."}


def get_bluetooth_status() -> dict[str, Any]:
    """Query Bluetooth power state."""
    blueutil = shutil.which("blueutil") or "/opt/homebrew/bin/blueutil"
    if os.path.exists(blueutil):
        try:
            res = subprocess.run([blueutil, "--power"], capture_output=True, text=True, timeout=3.0)
            if res.returncode == 0 and res.stdout.strip() in {"0", "1"}:
                is_on = res.stdout.strip() == "1"
                return {"power": "On" if is_on else "Off", "enabled": is_on}
        except Exception:
            pass
    return {"error": "Bluetooth status is unavailable. blueutil is not installed or the query failed."}


# ── 4. Power & Connectivity Controls (Guarded) ───────────────────────────────


def set_wifi_power(enabled: bool, confirmed: bool = False, simulated: bool = True) -> dict[str, Any]:
    """Turn Wi-Fi power On or Off (Confirmation-guarded; simulated by default in tests)."""
    if not confirmed:
        state = "disable" if not enabled else "enable"
        return {
            "requires_confirmation": True,
            "prompt": f"Confirmation required to {state} macOS Wi-Fi networking.",
            "target": "wifi",
            "enabled": enabled,
        }

    if simulated:
        state_str = "On" if enabled else "Off"
        return {"status": "simulated", "wifi_power": state_str, "enabled": enabled}

    state_arg = "on" if enabled else "off"
    try:
        res = subprocess.run(
            ["/usr/sbin/networksetup", "-setairportpower", "en0", state_arg],
            capture_output=True,
            text=True,
            timeout=5.0,
        )
        if res.returncode == 0:
            return {"status": "success", "wifi_power": "On" if enabled else "Off", "enabled": enabled}
        return {"error": f"Failed to set Wi-Fi power: {res.stderr.strip()}"}
    except Exception as e:
        return {"error": str(e)}


def set_bluetooth_power(enabled: bool, confirmed: bool = False, simulated: bool = True) -> dict[str, Any]:
    """Turn Bluetooth power On or Off (Confirmation-guarded; simulated by default in tests)."""
    if not confirmed:
        state = "disable" if not enabled else "enable"
        return {
            "requires_confirmation": True,
            "prompt": f"Confirmation required to {state} macOS Bluetooth adapter.",
            "target": "bluetooth",
            "enabled": enabled,
        }

    if simulated:
        state_str = "On" if enabled else "Off"
        return {"status": "simulated", "bluetooth_power": state_str, "enabled": enabled}

    blueutil = shutil.which("blueutil") or "/opt/homebrew/bin/blueutil"
    if os.path.exists(blueutil):
        state_arg = "1" if enabled else "0"
        try:
            res = subprocess.run([blueutil, "--power", state_arg], capture_output=True, text=True, timeout=5.0)
            if res.returncode == 0:
                return {"status": "success", "bluetooth_power": "On" if enabled else "Off", "enabled": enabled}
            return {"error": f"Failed to set Bluetooth: {res.stderr.strip()}"}
        except Exception as e:
            return {"error": str(e)}

    return {"status": "unsupported", "message": "blueutil is required to switch Bluetooth programmatically."}


def lock_screen(confirmed: bool = False, simulated: bool = True) -> dict[str, Any]:
    """Lock macOS screen and display login prompt."""
    if not confirmed:
        return {
            "requires_confirmation": True,
            "prompt": "Confirmation required to lock macOS screen display.",
            "target": "lock_screen",
        }

    if simulated:
        return {"status": "simulated", "action": "lock_screen", "message": "Screen lock simulation successful."}

    # Native macOS lock screen invocation
    script = '''
    tell application "System Events"
        key code 12 using {control down, command down}
    end tell
    '''
    try:
        res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=3.0)
        if res.returncode == 0:
            return {"status": "success", "message": "macOS display locked."}
        return {"error": f"Failed to lock screen: {res.stderr.strip()}"}
    except Exception as e:
        return {"error": str(e)}


def system_sleep(confirmed: bool = False, simulated: bool = True) -> dict[str, Any]:
    """Put macOS to sleep."""
    if not confirmed:
        return {
            "requires_confirmation": True,
            "prompt": "Confirmation required to put macOS into system sleep mode.",
            "target": "system_sleep",
        }

    if simulated:
        return {"status": "simulated", "action": "system_sleep", "message": "System sleep simulation successful."}

    script = 'tell application "Finder" to sleep'
    try:
        res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=3.0)
        if res.returncode == 0:
            return {"status": "success", "message": "System entering sleep mode."}
        return {"error": f"Failed to enter sleep: {res.stderr.strip()}"}
    except Exception as e:
        return {"error": str(e)}


def system_restart(confirmed: bool = False, simulated: bool = True) -> dict[str, Any]:
    """Restart macOS safely protecting unsaved work. Never force-restart."""
    if not confirmed:
        return {
            "requires_confirmation": True,
            "prompt": "FRESH CONFIRMATION REQUIRED: Are you sure you want to RESTART macOS? All active work must be saved.",
            "target": "system_restart",
        }

    if simulated:
        return {"status": "simulated", "action": "system_restart", "message": "Graceful system restart simulation successful."}

    # Graceful Finder restart (prompts for unsaved work, never force kills)
    script = 'tell application "Finder" to restart'
    try:
        subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=3.0, check=True)
        return {"status": "initiated", "message": "macOS restart requested via Finder."}
    except Exception as e:
        return {"error": str(e)}


def system_shutdown(confirmed: bool = False, simulated: bool = True) -> dict[str, Any]:
    """Shut down macOS safely protecting unsaved work. Never force-shutdown."""
    if not confirmed:
        return {
            "requires_confirmation": True,
            "prompt": "FRESH CONFIRMATION REQUIRED: Are you sure you want to SHUT DOWN macOS? All active work must be saved.",
            "target": "system_shutdown",
        }

    if simulated:
        return {"status": "simulated", "action": "system_shutdown", "message": "Graceful system shutdown simulation successful."}

    # Graceful Finder shutdown (prompts for unsaved work, never force kills)
    script = 'tell application "Finder" to shut down'
    try:
        subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=3.0, check=True)
        return {"status": "initiated", "message": "macOS shutdown requested via Finder."}
    except Exception as e:
        return {"error": str(e)}


# ── 5. System Health Report Generator ────────────────────────────────────────


def get_system_health() -> dict[str, Any]:
    """Return read-only system health telemetry with unavailable fields explicit."""
    health = {
        "status": "success",
        "battery": get_battery_status(),
        "battery_health": get_battery_health(),
        "thermal": get_thermal_status(),
        "hardware": get_hardware_metrics(),
        "memory_pressure": get_memory_pressure(),
        "wifi": get_wifi_status(),
        "bluetooth": get_bluetooth_status(),
        "audio": get_audio_volume(),
        "appearance": get_appearance(),
    }
    health["summary"] = format_system_health_summary(health)
    return health


def _health_metric(data: dict[str, Any], key: str, suffix: str = "") -> str:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "Unavailable"
    return f"{value:g}{suffix}"


def _health_state(data: dict[str, Any], key: str, true_text: str, false_text: str) -> str:
    value = data.get(key)
    if type(value) is not bool:
        return "Unavailable"
    return true_text if value else false_text


def format_system_health_summary(health: dict[str, Any]) -> str:
    """Render a concise health report without exposing identifiers or raw payloads."""
    battery = health.get("battery", {})
    battery_health = health.get("battery_health", {})
    thermal = health.get("thermal", {})
    hardware = health.get("hardware", {})
    pressure = health.get("memory_pressure", {})
    wifi = health.get("wifi", {})
    bluetooth = health.get("bluetooth", {})
    audio = health.get("audio", {})
    appearance = health.get("appearance", {})

    charge = _health_metric(battery, "percentage", "%")
    if charge != "Unavailable":
        charge += f", {_health_state(battery, 'is_charging', 'charging', 'not charging')}"
    health_percent = _health_metric(battery_health, "health_percent", "%")
    cpu = _health_metric(hardware, "cpu_percent", "%")
    ram_used = _health_metric(hardware, "ram_used_gb", " GB")
    ram_total = _health_metric(hardware, "ram_total_gb", " GB")
    ram_percent = _health_metric(hardware, "ram_percent", "%")
    ram = f"{ram_used} of {ram_total} ({ram_percent})"
    disk_free = _health_metric(hardware, "disk_free_gb", " GB")
    disk_total = _health_metric(hardware, "disk_total_gb", " GB")
    disk = f"{disk_free} free of {disk_total}"
    pressure_value = _health_metric(pressure, "pressure_percent", "%")
    pressure_text = (
        f"{pressure_value} pressure"
        if pressure_value != "Unavailable"
        else f"Unavailable (free memory: {_health_metric(pressure, 'free_percent', '%')})"
    )
    wifi_state = _health_state(wifi, "enabled", "On", "Off")
    if wifi_state == "Unavailable" and wifi.get("power") in {"On", "Off"}:
        wifi_state = wifi["power"]
    bluetooth_state = bluetooth.get("power")
    if bluetooth_state not in {"On", "Off"}:
        bluetooth_state = "Unavailable"
    volume = _health_metric(audio, "volume", "%")
    muted = _health_state(audio, "muted", "yes", "no")
    configured = appearance.get("configured_appearance", appearance.get("appearance"))
    effective = appearance.get("effective_appearance")
    if configured in {"Light", "Dark", "Automatic"}:
        appearance_text = str(configured)
        if configured == "Automatic":
            appearance_text += f" (effective: {effective or 'Unavailable'})"
    else:
        appearance_text = "Unavailable"

    return "\n".join((
        "System health:",
        f"- Battery: {charge}; health: {health_percent}",
        f"- CPU: {cpu}; RAM: {ram}",
        f"- Disk: {disk}",
        f"- Thermal: {thermal.get('thermal_state', 'Unavailable') if not thermal.get('error') else 'Unavailable'}; memory pressure: {pressure_text}",
        f"- Connectivity: Wi-Fi {wifi_state}; Bluetooth {bluetooth_state}",
        f"- Audio: volume {volume}; muted: {muted}",
        f"- Configured appearance: {appearance_text}",
    ))


def generate_system_health_report(output_filename: str | None = None) -> dict[str, Any]:
    """Generate a comprehensive system health report saved strictly to the workspace reports directory."""
    timestamp = time.strftime("%Y-%m-%d_%H-%M-%S")
    fname = output_filename or f"system_health_report_{timestamp}.md"

    from friday.sandbox.workspace_io import operate

    if Path(fname).name != fname or Path(fname).suffix.casefold() != ".md":
        return {"error": "Output path escapes dedicated workspace or is not a Markdown filename."}
    relative = f"reports/{fname}"
    try:
        target_path = validate_workspace_path(relative)
    except Exception as pe:
        return {"error": f"Output path escapes dedicated workspace: {pe}"}

    # Collect all metrics
    battery = get_battery_status()
    thermal = get_thermal_status()
    hw = get_hardware_metrics()
    wifi = get_wifi_status()
    bt = get_bluetooth_status()
    audio = get_audio_volume()
    app = get_appearance()

    def measured(data, key, suffix=""):
        value = data.get(key)
        return f"{value}{suffix}" if value is not None else "Unavailable"

    charging = {True: "Charging", False: "Discharging / Plugged"}.get(
        battery.get("is_charging"), "Unavailable",
    )
    muted = {True: "Yes", False: "No"}.get(audio.get("muted"), "Unavailable")
    report_content = f"""# FRIDAY macOS System Health Report
Generated: {time.strftime('%Y-%m-%d %H:%M:%S')}

## System resources
- CPU utilization: {measured(hw, 'cpu_percent', '%')}
- RAM total: {measured(hw, 'ram_total_gb', ' GB')}
- RAM used: {measured(hw, 'ram_used_gb', ' GB')} ({measured(hw, 'ram_percent', '%')})
- Disk total: {measured(hw, 'disk_total_gb', ' GB')}
- Disk free: {measured(hw, 'disk_free_gb', ' GB')}
- Thermal state: {measured(thermal, 'thermal_state')}

## Power and battery
- Battery level: {measured(battery, 'percentage', '%')}
- Power source: {measured(battery, 'power_source')}
- Charging status: {charging}
- Estimated remaining: {measured(battery, 'time_remaining')}

## Connectivity
- Wi-Fi power: {measured(wifi, 'power')}
- Bluetooth power: {measured(bt, 'power')}

## Audio and display
- Output volume: {measured(audio, 'volume', '%')}
- Muted: {muted}
- Appearance: {measured(app, 'appearance')}
"""

    try:
        directory = operate("mkdir", "reports", exist_ok=True)
        if not directory.get("verified"):
            return {"error": "The workspace reports directory is unavailable."}
        saved = operate("write", relative, content=report_content)
        if not saved.get("verified"):
            return {"error": "The report could not be saved as a new workspace file."}
        return {
            "status": "success",
            "file_path": str(target_path),
            "filename": target_path.name,
            "summary": {
                "cpu": hw.get("cpu_percent"),
                "ram_pct": hw.get("ram_percent"),
                "battery": battery.get("percentage"),
                "thermal": thermal.get("thermal_state"),
            },
        }
    except Exception as e:
        return {"error": f"Failed to save system report: {e}"}
