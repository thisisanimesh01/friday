"""Milestone 6.3 tests through the settings adapters and registry."""

import subprocess

import pytest

from friday.macos import system_settings as settings
from friday.macos.registry import create_default_registry
from friday.macos.router import route_macos_intent


@pytest.fixture(autouse=True)
def isolated_previous_settings(monkeypatch):
    monkeypatch.setattr(settings, "_previous_settings", {})


@pytest.mark.parametrize(("request_text", "action", "argument"), [
    ("Friday, set volume to fifty percent.", "set_volume", "'level': 50"),
    ("Friday, volume pachas kar do.", "set_volume", "'level': 50"),
    ("volume teen kar do", "set_volume", "'level': 3"),
    ("Friday, brightness thodi badha do.", "adjust_brightness", "'delta': 10"),
    ("Friday, volume kam kar do.", "adjust_volume", "'delta': -10"),
    ("decrease volume by twenty percent", "adjust_volume", "'delta': -20"),
    ("Friday, Mac mute kar do.", "set_mute", "'mute': True"),
    ("Friday, dark mode on karo.", "set_appearance", "'dark_mode': True"),
    ("Friday, battery kitni hai?", "get_battery", "{}"),
    ("Friday, RAM usage batao.", "get_hardware_metrics", "{}"),
    ("Friday, मुझे स्क्रीन की ब्राइटनेस बताओ।", "get_brightness", "{}"),
])
def test_multilingual_simulation(request_text, action, argument):
    matched, result = route_macos_intent(request_text, dry_run=True)
    assert matched and result.success and result.simulated
    assert result.action_name == action and argument in result.data


@pytest.mark.parametrize("text", [
    "Explain how to set volume to fifty percent.",
    "If I set volume to 10, what happens?",
    "Translate 'mute' into Hindi.",
    "Do not mute.",
    '"brightness 80"',
    "Did I set volume to 40 yesterday?",
    "Maybe we should enable dark mode someday.",
    "set volume to 50.5",
])
def test_conversation_does_not_dispatch(text):
    assert route_macos_intent(text, dry_run=True) == (False, None)


def test_zero_volume_and_explicit_muting_are_independent():
    assert settings.set_audio_volume(0)["muted"] is False
    assert settings.set_audio_mute(True)["volume"] == 0
    assert settings.set_audio_volume(100)["muted"] is True
    assert settings.restore_volume()["volume"] == 0
    assert settings.restore_mute()["muted"] is False


def test_relative_saturates_and_idempotent_does_not_write(monkeypatch):
    assert settings.set_audio_volume(95)["volume"] == 95
    assert settings.adjust_volume(10)["volume"] == 100
    commands = []
    monkeypatch.setattr(settings, "_settings_command", lambda command: commands.append(command) or "100,false")
    assert settings.set_audio_volume(100)["changed"] is False
    assert len(commands) == 1


@pytest.mark.parametrize("level", [-1, 101, True, 2.5, "50"])
def test_invalid_settings_rejected_before_subprocess(monkeypatch, level):
    def fail(_):
        pytest.fail("Invalid settings must not call a subprocess")
    monkeypatch.setattr(settings, "_settings_command", fail)
    assert "error" in settings.set_audio_volume(level)
    assert "error" in settings.set_display_brightness(level)
    assert not create_default_registry().execute("set_volume", level=level).success


def test_registry_reports_unverified_write_as_failure(monkeypatch):
    monkeypatch.setattr(settings, "_settings_command", lambda command: "50,false")
    result = create_default_registry().execute("set_volume", level=60)
    assert not result.success
    assert "verify" in result.error


@pytest.mark.parametrize("exception", [OSError, subprocess.TimeoutExpired])
def test_write_failure_has_safe_diagnostics(monkeypatch, exception):
    def command(args):
        if "set volume output volume" in args[-1]:
            if exception is OSError:
                raise OSError("Private error content")
            raise subprocess.TimeoutExpired(args, 3)
        return "50,false"

    monkeypatch.setattr(settings, "_settings_command", command)
    result = settings.set_audio_volume(60)
    assert "error" in result and "Private error content" not in result["error"]


def test_explicit_restore_does_not_overwrite_external_change(monkeypatch):
    assert settings.set_audio_volume(65)["changed"]
    calls = []
    monkeypatch.setattr(settings, "_settings_command", lambda command: calls.append(command) or "70,false")
    result = settings.restore_volume()
    assert "changed" in result["error"]
    assert len(calls) == 1


def test_appearance_idempotence_and_restore():
    before = settings.get_appearance()["dark_mode"]
    assert settings.set_appearance(not before)["changed"]
    assert not settings.set_appearance(not before)["changed"]
    assert settings.restore_appearance()["dark_mode"] is before
    assert settings.automatic_appearance()["status"] in {"success", "unverified"}


def test_brightness_requires_a_supported_target_and_verifies_readback(monkeypatch):
    monkeypatch.setattr(settings.shutil, "which", lambda name: "brightness")
    display = {"value": 0.5, "extra": ""}
    commands = []

    def command(args):
        if args[-1] == "-l":
            return f"display 0: main, built-in\\ndisplay 0: brightness {display['value']}\\n{display['extra']}".replace("\\n", "\n")
        commands.append(args)
        display["value"] = float(args[-1])
        return ""

    monkeypatch.setattr(settings, "_settings_command", command)
    assert settings.get_display_brightness() == {"brightness": 50, "target": "built-in"}
    assert settings.set_display_brightness(0)["brightness"] == 0
    assert settings.set_display_brightness(100)["brightness"] == 100
    assert settings.set_display_brightness(40, target="external")["status"] == "unsupported"
    display["extra"] = "display 1: external"
    assert settings.set_display_brightness(40)["status"] == "unsupported"
    assert len(commands) == 2


def test_relative_duplicate_uses_existing_registry_guard():
    registry = create_default_registry()
    result = registry.execute("adjust_volume", delta=10)
    assert result.success
    duplicate = registry.execute("adjust_volume", delta=10)
    assert not duplicate.success and duplicate.metadata["duplicate_of"] == result.execution_id


def test_force_quit_remains_confirmation_gated():
    result = create_default_registry().execute("quit_app", app_name="Calculator", force=True)
    assert result.requires_confirmation and not result.success


def test_in_flight_settings_do_not_claim_cancellation(monkeypatch):
    registry = create_default_registry()

    def apply(level):
        active = next(iter(registry._active_executions.values()))
        assert not registry.cancel_execution(active["execution_id"])
        assert not registry.execute("set_volume", level=level).success
        return {"status": "success", "volume": level}

    monkeypatch.setattr(registry.get("set_volume"), "handler", apply)
    assert registry.execute("set_volume", level=55).success
