"""Production desktop observation with synthetic helper responses."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from friday.cognition.contracts import SessionContext
from friday.cognition.core import CognitiveCore
from friday.macos import desktop_context
from friday.macos.registry import default_registry, record_audit_log
from friday.macos.router import classify_context_query, route_macos_intent


@pytest.fixture
def helper(monkeypatch, tmp_path):
    executable = tmp_path / "observer"
    executable.touch(mode=0o700)
    monkeypatch.setattr(desktop_context, "get_desktop_context_helper_path", lambda: executable)
    changes = {}
    calls = []

    def run(command, *, capture_output, text, timeout):
        binary, operation, scope, nonce = command
        assert binary == str(executable)
        assert operation == "--observe"
        assert capture_output and text and timeout == 5
        calls.append(scope)
        data = {"version": 1, "nonce": nonce, "scope": scope, "status": "success"}
        if scope != "displays":
            data.update(bundle="com.apple.calculator", pid=43)
        if scope in {"window", "associated", "context"}:
            data["window"] = {"owner_pid": 43, "x": -800, "y": -100, "width": 400, "height": 250}
            if scope != "associated":
                data["window"]["fullscreen"] = False
        if scope in {"displays", "associated", "context"}:
            data["displays"] = [
                {"id": 3, "primary": True, "x": 0, "y": 0, "width": 1440, "height": 900,
                 "pixel_width": 2880, "pixel_height": 1800,
                 "visible_x": 0, "visible_y": 25, "visible_width": 1440, "visible_height": 850},
                {"id": 4, "primary": False, "x": -1000, "y": -250, "width": 1000, "height": 800,
                 "pixel_width": 2000, "pixel_height": 1600,
                 "visible_x": -1000, "visible_y": -220, "visible_width": 1000, "visible_height": 770},
            ]
        if mutate := changes.get("mutate"):
            data = mutate(data)
        return SimpleNamespace(returncode=0, stdout=json.dumps(data), stderr="")

    monkeypatch.setattr(desktop_context.subprocess, "run", run)
    return calls, changes


def test_foreground_observation_is_fresh_and_application_only(helper):
    calls, changes = helper
    first = desktop_context.observe_desktop_context("app")
    assert first == {"status": "success", "scope": "app", "app": "Calculator"}

    def new_foreground(data):
        return {**data, "bundle": "com.apple.TextEdit", "pid": 44}

    changes["mutate"] = new_foreground
    assert desktop_context.observe_desktop_context("app")["app"] == "TextEdit"
    assert calls == ["app", "app"]


def test_window_display_layout_and_association_are_separately_scoped(helper):
    calls, _ = helper
    display = desktop_context.observe_desktop_context("displays")
    assert [item["pixel_width"] for item in display["displays"]] == [2880, 2000]
    assert display["displays"][1]["visible_frame"] == {
        "x": -1000, "y": -220, "width": 1000, "height": 770,
    }
    assert "app" not in display
    window = desktop_context.observe_desktop_context("window")
    assert window["window"]["x"] == -800
    assert window["window"]["fullscreen"] is False
    assert "minimized" not in window["window"] and "displays" not in window
    result = desktop_context.observe_desktop_context("associated")
    assert result["display"]["number"] == 2
    assert "window" not in result and "app" not in result
    assert calls == ["displays", "window", "associated"]


@pytest.mark.parametrize(("field", "value", "status"), [
    ("owner_pid", 44, "ambiguous_context"),
    ("owner_pid", True, "ambiguous_context"),
    ("width", 0, "provider_failure"),
    ("height", float("nan"), "provider_failure"),
    ("x", "zero", "provider_failure"),
    ("fullscreen", "yes", "provider_failure"),
    ("title", "https://example.test/private-document", "provider_failure"),
])
def test_invalid_window_fields_fail_closed(helper, field, value, status):
    _, changes = helper

    def corrupt(data):
        data["window"][field] = value
        return data

    changes["mutate"] = corrupt
    result = desktop_context.observe_desktop_context("window")
    assert result["status"] == status


def test_visible_display_frame_outside_physical_bounds_fails_closed(helper):
    _, changes = helper
    changes["mutate"] = lambda data: (
        data["displays"][0].update(visible_x=-1) or data
    )
    result = desktop_context.observe_desktop_context("displays")
    assert result["status"] == "provider_failure"
    assert result.keys() == {"status", "error"}
    assert "private-document" not in desktop_context.format_desktop_observation(result)


@pytest.mark.parametrize("status", [
    "missing_permission", "stale_context", "no_eligible_window", "unsupported_metadata",
    "protected_application", "ambiguous_context", "provider_failure",
])
def test_helper_refusals_are_kept_distinct(helper, status):
    _, changes = helper
    changes["mutate"] = lambda data: {
        **{key: data[key] for key in ("version", "nonce", "scope")}, "status": status,
    }
    result = default_registry.execute("get_active_window_context")
    assert not result.success
    assert result.data["status"] == status
    assert result.error


@pytest.mark.parametrize(("corruption", "status"), [
    ({"bundle": "com.apple.mail"}, "protected_application"),
    ({"nonce": "old"}, "stale_context"),
    ({"scope": "context"}, "stale_context"),
    ({"version": True}, "provider_failure"),
    ({"private_path": "synthetic confidential metadata"}, "provider_failure"),
])
def test_provider_rejects_unauthorized_identity_or_extra_fields(helper, corruption, status):
    _, changes = helper
    changes["mutate"] = lambda data: {**data, **corruption}
    result = desktop_context.observe_desktop_context("app")
    assert result["status"] == status
    assert result.keys() == {"status", "error"}


def test_display_overlap_tie_is_ambiguous(helper):
    _, changes = helper

    def tie(data):
        data["window"]["x"] = -200
        data["window"]["y"] = 0
        return data

    changes["mutate"] = tie
    assert desktop_context.observe_desktop_context("associated")["status"] == "ambiguous_context"


@pytest.mark.parametrize("value", [None, "invalid type", True])
def test_malformed_helper_response_is_safe(helper, value):
    _, changes = helper
    changes["mutate"] = lambda data: value
    assert desktop_context.observe_desktop_context("window")["status"] == "provider_failure"


@pytest.mark.parametrize(("phrase", "scope"), [
    ("Friday, which application has focus?", "app"),
    ("What app is currently active?", "app"),
    ("Abhi kaunsi app open hai?", "app"),
    ("मैं अभी कौन-सी ऐप इस्तेमाल कर रहा हूँ?", "app"),
    ("Please tell me about this window.", "window"),
    ("Is this window minimized?", "window"),
    ("Active window ka position batao.", "window"),
    ("Which display is the focused window on?", "associated"),
    ("यह विंडो किस मॉनिटर पर है?", "associated"),
    ("How many monitors are active?", "displays"),
    ("What is my display resolution?", "displays"),
    ("Display ka resolution batao.", "displays"),
    ("What am I working on?", "unsupported"),
    ("Read text on my screen", "unsupported"),
])
def test_held_out_routing_variants(phrase, scope):
    assert classify_context_query(phrase)[1] == scope


@pytest.mark.parametrize("phrase", [
    "Explain how to find which app is active.",
    "Suppose I asked which display am I using?",
    "Don't tell me about this window.",
    '"What app is currently active?"',
    "Maybe tell me about this window.",
])
def test_non_requests_do_not_observe(phrase, helper):
    calls, _ = helper
    assert classify_context_query(phrase) is None
    assert route_macos_intent(phrase)[0] is False
    assert calls == []


def test_visual_requests_and_simulation_never_read_metadata_or_pixels(helper, monkeypatch):
    from friday.macos import media_capture

    capture = Mock(side_effect=AssertionError("Unexpected screen capture"))
    monkeypatch.setattr(media_capture, "capture_screen", capture)
    calls, _ = helper
    for phrase in ("Read text on my screen", "What am I working on?"):
        matched, result = route_macos_intent(phrase)
        assert matched
        assert result.data["status"] == "unsupported_metadata"
    assert route_macos_intent("Tell me about this window", dry_run=True)[1].simulated
    assert not calls
    capture.assert_not_called()


def test_core_response_is_local_ephemeral_and_speaks_intent_specific_ack(helper):
    calls, _ = helper
    outcome = CognitiveCore().process_turn(
        "Which display am I using?", SessionContext(input_source="voice"),
    )
    assert "display 2" in outcome.response
    assert outcome.effects.local_only and outcome.effects.clear_last_input
    assert outcome.effects.public_speech == "I’ve shown which display the window is on."
    assert outcome.model_request is None
    assert not outcome.record
    assert calls == ["associated"]


def test_context_does_not_create_audit_records(helper, monkeypatch, tmp_path, caplog):
    from friday.macos import registry

    audit = tmp_path / "audit.jsonl"
    monkeypatch.setattr(registry, "AUDIT_LOG_FILE", audit)
    result = default_registry.execute("get_active_window_context", scope="app")
    assert result.success
    record_audit_log("get_active_window_context", "read_only", {"app": "Calculator"}, True)
    assert not audit.exists()
    assert "Calculator" not in caplog.text


def test_production_cli_uses_scoped_provider_and_synthetic_preview(helper, capsys):
    from friday.cli import main

    calls, _ = helper
    assert main(["--foreground-app"]) == 0
    assert "foreground app is Calculator" in capsys.readouterr().out
    assert main(["--ask-desktop", "Which display am I using?"]) == 0
    assert "display 2" in capsys.readouterr().out
    assert main(["--active-window", "--dry-run"]) == 0
    assert "No desktop metadata was read" in capsys.readouterr().out
    assert calls == ["app", "associated"]


def test_typed_session_displays_context_without_persisting_or_using_a_model(helper, monkeypatch, capsys):
    from friday import app, model_residency, runtime_mode

    monkeypatch.setattr(
        desktop_context.DesktopSession, "observe",
        lambda self, scope, *, follow: desktop_context.observe_desktop_context(scope),
    )
    persist = Mock()
    provider = Mock(side_effect=AssertionError("Unexpected model provider"))
    monkeypatch.setattr(runtime_mode, "post_to_local_ollama", provider)
    monkeypatch.setattr(model_residency, "get_residency_manager", lambda: Mock())
    monkeypatch.setattr(app, "load_plugins", lambda: None)
    turns = iter(["Abhi kaunsi app open hai?", "exit"])
    monkeypatch.setattr("builtins.input", lambda _: next(turns))
    app._run_session(False, persist, None, 10, "auto", False)
    assert "The foreground app is Calculator." in capsys.readouterr().out
    assert helper[0] == ["app"]
    persist.assert_called_once()
    assert persist.call_args.args[0] == "exit"
    assert "Calculator" not in str(persist.call_args)
    provider.assert_not_called()
