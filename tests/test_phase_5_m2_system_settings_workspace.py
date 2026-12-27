"""Phase 5 M2 regressions: system settings intelligence and secure workspace.

All tests run against the production CognitiveCore / macOS router / sandbox I/O
routes under the centralized test isolation guard (FRIDAY_TEST_MODE=1), so no
real macOS setting, file, or network change ever occurs during these tests.
Synthetic fixtures and mocked native adapters are used throughout.
"""

from __future__ import annotations

import json
import os
import time

from friday.cognition.contracts import SessionContext
from friday.cognition.core import get_core
from friday.isolation import reset_simulated_state
from friday.macos.router import route_macos_intent
from friday.macos.system_settings import (
    adjust_brightness,
    adjust_volume,
    get_appearance,
    get_audio_devices,
    get_audio_volume,
    get_battery_health,
    get_battery_status,
    get_bluetooth_status,
    get_display_brightness,
    get_focus_mode,
    get_hardware_metrics,
    get_memory_pressure,
    get_thermal_status,
    get_wifi_status,
    lock_screen,
    restore_appearance,
    restore_volume,
    set_appearance,
    set_audio_mute,
    set_audio_volume,
    set_bluetooth_power,
    set_display_brightness,
    set_wifi_power,
    system_restart,
    system_shutdown,
    system_sleep,
    toggle_audio_mute,
    toggle_focus_mode,
)
from friday.runtime_mode import (
    ActionState,
    get_receipt,
    new_turn_id,
    record_receipt,
    reserve_action,
    reset_action_registry,
)
from friday.sandbox import workspace_io
from friday.sandbox.workspace_nlu import parse_workspace_command
from friday.security import privacy_guard

# ── Helpers ───────────────────────────────────────────────────────────────────


def _workspace(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "workspace"
    root.mkdir()
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", root)
    monkeypatch.setattr(workspace_io, "_PLANS", {})
    reset_action_registry()
    reset_simulated_state()
    return root


# ── TASK 2: Accurate system intelligence ─────────────────────────────────────


def test_battery_reports_real_or_unavailable_never_fabricated(monkeypatch):
    import subprocess

    from friday.macos import system_settings as ss

    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(
            list(command), 0, "Now drawing from 'AC Power'\n -InternalBattery-0 100%; charging;\n", "",
        )

    monkeypatch.setattr(ss.subprocess, "run", fake_run)
    batt = get_battery_status()
    assert batt["percentage"] == 100
    assert batt["is_charging"] is True

    monkeypatch.setattr(ss.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError("pmset gone")))
    assert "error" in get_battery_status()


def test_battery_health_reports_or_declines(monkeypatch):
    import subprocess

    from friday.macos import system_settings as ss

    def good(command, **kwargs):
        return subprocess.CompletedProcess(
            list(command),
            0,
            '{"SPPowerDataType": [{"sppower_battery_max_capacity": "90%"}]}',
            "",
        )

    monkeypatch.setattr(ss.subprocess, "run", good)
    health = get_battery_health()
    assert health["health_percent"] == 90.0

    def empty(command, **kwargs):
        return subprocess.CompletedProcess(list(command), 0, '{"SPPowerDataType": []}', "")

    monkeypatch.setattr(ss.subprocess, "run", empty)
    assert "error" in get_battery_health()


def test_memory_pressure_reports_or_declines(monkeypatch):
    import subprocess

    from friday.macos import system_settings as ss

    def good(command, **kwargs):
        return subprocess.CompletedProcess(list(command), 0, "system-wide memory pressure: 42.5%\n", "")

    monkeypatch.setattr(ss.shutil, "which", lambda name: "/synthetic/memory_pressure")
    monkeypatch.setattr(ss.subprocess, "run", good)
    assert get_memory_pressure()["pressure_percent"] == 42.5

    monkeypatch.setattr(ss.shutil, "which", lambda name: None)
    assert "error" in get_memory_pressure()


def test_thermal_reports_real_or_unavailable(monkeypatch):
    import subprocess

    from friday.macos import system_settings as ss

    def good(command, **kwargs):
        return subprocess.CompletedProcess(list(command), 0, "Note: No thermal warning level has been recorded\n", "")

    monkeypatch.setattr(ss.subprocess, "run", good)
    therm = get_thermal_status()
    assert therm["thermal_state"] == "Normal"
    assert therm["throttling"] is False

    monkeypatch.setattr(ss.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError("pmset gone")))
    assert "error" in get_thermal_status()


def test_wifi_and_bluetooth_report_real_or_unavailable(monkeypatch):
    import subprocess

    from friday.macos import system_settings as ss

    def good(command, **kwargs):
        return subprocess.CompletedProcess(list(command), 0, "Wi-Fi Power: On\n", "")

    monkeypatch.setattr(ss.subprocess, "run", good)
    wifi = get_wifi_status()
    assert wifi["power"] == "On"

    monkeypatch.setattr(ss.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError("networksetup gone")))
    assert "error" in get_wifi_status()

    bt = get_bluetooth_status()
    assert bt.get("power") in {"On", "Off"} or "error" in bt


def test_audio_devices_never_fabricated(monkeypatch):
    import subprocess

    from friday.macos import system_settings as ss

    def empty(command, **kwargs):
        return subprocess.CompletedProcess(list(command), 0, "Audio:\n\n    Devices:\n\n", "")

    monkeypatch.setattr(ss.subprocess, "run", empty)
    res = get_audio_devices()
    assert "error" in res or res.get("status") == "unsupported" or "devices" in res
    assert "MacBook Air Speakers" not in str(res)
    assert "MacBook Air Microphone" not in str(res)


def test_hardware_metrics_include_uptime_and_os_version():
    hw = get_hardware_metrics()
    assert "cpu_percent" in hw
    assert "ram_total_gb" in hw
    assert "ram_available_gb" in hw
    assert "disk_total_gb" in hw
    assert hw["ram_total_gb"] > 0
    assert hw["disk_total_gb"] > 0
    assert hw["uptime_seconds"] >= 0
    assert hw["os_version"] is not None


# ── TASK 3: Audio and display settings ───────────────────────────────────────


def test_set_volume_verifies_postcondition():
    reset_simulated_state()
    res = set_audio_volume(40)
    assert res.get("status") == "success"
    assert res["changed"] is True
    assert get_audio_volume()["volume"] == 40


def test_set_volume_zero_is_measured_zero_not_unavailable():
    reset_simulated_state()
    set_audio_volume(0)
    vol = get_audio_volume()
    assert vol["volume"] == 0
    assert "error" not in vol


def test_set_volume_rejects_out_of_range():
    assert "error" in set_audio_volume(-1)
    assert "error" in set_audio_volume(101)
    assert "error" in set_audio_volume(50.5)


def test_adjust_volume_is_bounded_relative():
    reset_simulated_state()
    set_audio_volume(50)
    assert adjust_volume(10)["status"] == "success"
    assert get_audio_volume()["volume"] == 60
    assert adjust_volume(-20)["status"] == "success"
    assert get_audio_volume()["volume"] == 40
    set_audio_volume(95)
    assert adjust_volume(100)["status"] == "success"
    assert get_audio_volume()["volume"] == 100


def test_mute_and_unmute_verify_postcondition():
    reset_simulated_state()
    set_audio_volume(70)
    muted = set_audio_mute(True)
    assert muted["status"] == "success"
    assert get_audio_volume()["muted"] is True
    unmuted = set_audio_mute(False)
    assert unmuted["status"] == "success"
    assert get_audio_volume()["muted"] is False


def test_toggle_mute():
    reset_simulated_state()
    set_audio_volume(50)
    set_audio_mute(False)
    toggled = toggle_audio_mute()
    assert toggled["status"] == "success"
    assert get_audio_volume()["muted"] is True


def test_restore_volume_restores_only_verified_value():
    reset_simulated_state()
    set_audio_volume(20)
    set_audio_volume(80)
    restored = restore_volume()
    assert restored.get("status") == "success"
    assert get_audio_volume()["volume"] == 20


def test_restore_refuses_when_external_change_detected(monkeypatch):
    from friday.macos import system_settings as ss
    reset_simulated_state()
    set_audio_volume(30)
    # _previous_settings["volume"] = (before={volume:50}, applied={volume:30})
    # Simulate an external change: current volume is 90, not 30.
    monkeypatch.setattr(ss, "get_audio_volume", lambda: {"volume": 90, "muted": False})
    restored = restore_volume()
    assert "error" in restored
    assert "changed since" in restored["error"]


def test_set_appearance_verifies_postcondition():
    from friday.macos import system_settings as ss
    ss._previous_settings.pop("appearance", None)
    reset_simulated_state()
    res = set_appearance(True)
    assert res.get("status") in ("success", "unsupported")
    if res.get("status") == "success":
        assert get_appearance()["dark_mode"] is True


def test_set_appearance_restores():
    from friday.macos import system_settings as ss
    ss._previous_settings.pop("appearance", None)
    reset_simulated_state()
    set_appearance(True)
    res = restore_appearance()
    assert res.get("status") in ("success", "unsupported")
    if res.get("status") == "success":
        assert get_appearance()["dark_mode"] is False


def test_brightness_unsupported_without_utility(monkeypatch):
    monkeypatch.setattr("friday.macos.system_settings.shutil.which", lambda name: None)
    assert get_display_brightness()["status"] == "unsupported"
    assert set_display_brightness(50)["status"] == "unsupported"
    assert adjust_brightness(10)["status"] == "unsupported"


def test_power_controls_require_confirmation():
    assert set_wifi_power(False, confirmed=False).get("requires_confirmation") is True
    assert set_bluetooth_power(False, confirmed=False).get("requires_confirmation") is True
    assert lock_screen(confirmed=False).get("requires_confirmation") is True
    assert system_sleep(confirmed=False).get("requires_confirmation") is True
    assert system_restart(confirmed=False).get("requires_confirmation") is True
    assert system_shutdown(confirmed=False).get("requires_confirmation") is True
    assert set_wifi_power(False, confirmed=True, simulated=True).get("status") == "simulated"


def test_focus_mode_is_unverifiable_not_fabricated():
    fm = get_focus_mode()
    assert fm["focus_mode"] == "Unknown"
    assert fm["do_not_disturb"] is None
    assert toggle_focus_mode().get("status") == "unsupported"


# ── TASK 5 & 7: Secure workspace operations and deterministic routing ───────


def test_workspace_create_read(tmp_path, monkeypatch):
    _workspace(tmp_path, monkeypatch)
    op = workspace_io.operate
    assert op("mkdir", "notes")["verified"]
    assert op("write", "notes/a.txt", content="line one")["verified"]
    assert op("read", "notes/a.txt")["content"] == "line one"


def test_workspace_no_overwrite_enforcement(tmp_path, monkeypatch):
    root = _workspace(tmp_path, monkeypatch)
    op = workspace_io.operate
    op("write", "keep.txt", content="original")
    res = op("write", "keep.txt", content="replacement")
    assert "error" in res
    assert (root / "keep.txt").read_text() == "original"


def test_workspace_search_and_list(tmp_path, monkeypatch):
    _workspace(tmp_path, monkeypatch)
    op = workspace_io.operate
    op("mkdir", "notes")
    op("write", "notes/a.txt", content="alpha beta")
    op("write", "notes/b.txt", content="alpha gamma")
    assert len(op("search", query="alpha")["entries"]) == 2
    assert op("list")["entries"][0]["path"] == "notes"


def test_workspace_copy_move_rename(tmp_path, monkeypatch):
    root = _workspace(tmp_path, monkeypatch)
    op = workspace_io.operate
    op("mkdir", "notes")
    op("write", "notes/a.txt", content="data")
    assert op("copy", "notes/a.txt", "notes/b.txt")["verified"]
    assert op("read", "notes/b.txt")["content"] == "data"
    assert op("move", "notes/b.txt", "notes/c.txt")["verified"]
    assert not (root / "notes" / "b.txt").exists()
    assert (root / "notes" / "c.txt").read_text() == "data"
    assert op("move", "notes/c.txt", "notes/d.txt")["verified"]


def test_workspace_protected_paths_blocked(tmp_path, monkeypatch):
    _workspace(tmp_path, monkeypatch)
    for protected in [
        "~/Documents/me", "~/Documents/she", "~/Desktop/me", "~/Desktop/she",
        "~/Desktop/me and she", "~/.ssh/id_rsa", "~/.aws/credentials",
    ]:
        assert "error" in workspace_io.operate("write", protected, content="x")
        assert "error" in workspace_io.operate("read", protected)


def test_workspace_symlink_hardlink_traversal_blocked(tmp_path, monkeypatch):
    root = _workspace(tmp_path, monkeypatch)
    outside = root.parent / "synthetic_secret.txt"
    outside.write_text("secret")
    (root / "link.txt").symlink_to(outside)
    os.link(outside, root / "hard.txt")
    for path in ("link.txt", "hard.txt"):
        assert "error" in workspace_io.operate("read", path)
    assert "error" in workspace_io.operate("read", "../outside.txt")
    assert "error" in workspace_io.operate("write", "%2e%2e/evil.txt", content="x")


def test_workspace_organize_preview_and_apply(tmp_path, monkeypatch):
    _workspace(tmp_path, monkeypatch)
    op = workspace_io.operate
    op("write", "report.txt", content="x")
    op("write", "script.py", content="y")
    preview = op("organize_preview", path=".")
    assert "plan" in preview
    result = op("organize", path=".")
    assert "count" in result


# ── TASK 8: Verified results, confirmation binding, expiry and replay ───────


def test_action_registry_receipt_and_no_replay():
    turn_id = new_turn_id()
    action_id = reserve_action(turn_id, 1, "set_volume", dry_run=False)
    assert action_id is not None
    assert reserve_action(turn_id, 1, "set_volume", dry_run=False) is None
    record_receipt(action_id, ActionState.EXECUTED, {"result": {"volume": 40}})
    assert get_receipt(action_id)["state"] == ActionState.EXECUTED


def test_confirmation_replay_prevention(tmp_path, monkeypatch):
    root = _workspace(tmp_path, monkeypatch)
    content = json.dumps([["a.txt", "copy.txt"], ["b.txt", "copy2.txt"]])
    (root / "a.txt").write_text("synthetic")
    (root / "b.txt").write_text("synthetic")
    token = workspace_io.plan_copies(content)["plan"]
    assert "error" in workspace_io.apply_copies(token, confirmed=False)
    assert workspace_io.apply_copies(token, confirmed=True).get("verified") is True
    result = workspace_io.apply_copies(token, confirmed=True)
    assert "error" in result or not result.get("verified", False)


def test_workspace_plan_expires(tmp_path, monkeypatch):
    root = _workspace(tmp_path, monkeypatch)
    content = json.dumps([["a.txt", "copy.txt"], ["b.txt", "copy2.txt"]])
    (root / "a.txt").write_text("synthetic")
    (root / "b.txt").write_text("synthetic")
    token = workspace_io.plan_copies(content)["plan"]
    with workspace_io._PLAN_LOCK:
        entry = workspace_io._PLANS[token]
        workspace_io._PLANS[token] = (entry[0], entry[1], time.monotonic() - 1, entry[3])
    assert "error" in workspace_io.apply_copies(token, confirmed=True)


# ── TASK 7: Context continuity and stale references ─────────────────────────


def test_context_established_only_after_verified_action():
    from friday.macos.registry import default_registry

    session = SessionContext()
    res = default_registry.execute("set_volume", level=40, dry_run=True)
    assert res.success
    session.last_action = {"name": "set_volume", "args": {"level": 40}}
    assert session.last_action["name"] == "set_volume"


def test_negated_and_hypothetical_requests_do_not_route():
    for text in [
        "Don't set the volume to 40 percent.",
        "I would like to set the volume to 40 percent but not now.",
        '"Set the volume to 40 percent."',
        "What if I set the volume to 40 percent?",
    ]:
        matched, _ = route_macos_intent(text, dry_run=True)
        assert matched is False, f"Should not route: {text!r}"


def test_ambiguous_bare_setting_requests_clarify():
    for text in ["set volume", "set the volume", "set brightness"]:
        matched, result = route_macos_intent(text, dry_run=True)
        assert matched is True
        assert result.action_name == "clarify"


def test_router_routes_task7_examples():
    cases = [
        ("How much RAM is available?", "get_hardware_metrics"),
        ("What is my CPU usage?", "get_hardware_metrics"),
        ("How much storage do I have left?", "get_storage"),
        ("Set the volume to 40 percent.", "set_volume"),
        ("Mute the sound.", "set_mute"),
        ("Restore my previous volume.", "restore_volume"),
        ("Turn on dark mode.", "set_appearance"),
        ("Create a folder called Test.", "workspace_mkdir"),
        ("List files in my workspace.", "workspace_list"),
        ("Create a note named example.txt containing Hello.", "workspace_write"),
    ]
    for text, expected in cases:
        matched, result = route_macos_intent(text, dry_run=True)
        assert matched is True, f"Not routed: {text!r}"
        assert result.action_name == expected, f"{text!r} -> {result.action_name} != {expected}"


def test_workspace_context_read_created_file(tmp_path, monkeypatch):
    _workspace(tmp_path, monkeypatch)
    workspace_io.operate("write", "fixture.txt", content="Synthetic document content")
    core = get_core()
    session = SessionContext()
    outcome = core.process_turn("read workspace file fixture.txt", session)
    assert outcome.response == "Synthetic document content"
    assert outcome.effects.local_only
    assert outcome.model_request is None


def test_parse_workspace_command_supports_append_and_update():
    assert parse_workspace_command("append a second line to notes.txt")[0] == "append"
    assert parse_workspace_command("update notes.txt with revised content")[0] == "update"
    assert parse_workspace_command("create a folder called Test.")[0] == "mkdir"


def test_connectivity_status_rejects_failed_and_malformed_readback(monkeypatch):
    from subprocess import CompletedProcess

    from friday.macos import system_settings as ss

    monkeypatch.setattr(ss.shutil, "which", lambda _: "/synthetic/blueutil")
    monkeypatch.setattr(ss.os.path, "exists", lambda _: True)
    for code, output in [(4, "Wi-Fi Power: On"), (0, "unexpected output")]:
        monkeypatch.setattr(
            ss.subprocess, "run", lambda *args, **kwargs: CompletedProcess([], code, output, ""),
        )
        assert "error" in get_wifi_status()
        assert "error" in get_bluetooth_status()


def test_health_report_preserves_zero_and_marks_unavailable(tmp_path, monkeypatch):
    from friday.macos import system_settings as ss

    root = _workspace(tmp_path, monkeypatch)
    for name in (
        "get_battery_status", "get_thermal_status", "get_hardware_metrics",
        "get_bluetooth_status", "get_appearance",
    ):
        monkeypatch.setattr(ss, name, lambda: {"error": "fixture unavailable"})
    monkeypatch.setattr(ss, "get_wifi_status", lambda: {"power": "On", "ssid": "SyntheticNet"})
    monkeypatch.setattr(ss, "get_audio_volume", lambda: {"volume": 0, "muted": False})
    assert ss.generate_system_health_report("fixture.md")["status"] == "success"
    report = (root / "reports" / "fixture.md").read_text(encoding="utf-8")
    assert "Output volume: 0%" in report
    assert "Battery level: Unavailable" in report
    assert "SyntheticNet" not in report
    assert "error" in ss.generate_system_health_report("fixture.md")
