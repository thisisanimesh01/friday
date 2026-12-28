import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from friday.cognition.contracts import SessionContext
from friday.cognition.core import get_core
from friday.macos import media_capture
from friday.macos.registry import create_default_registry
from friday.macos.router import route_macos_intent
from friday.security import privacy_guard

SESSION = "fixture-session"
DISPLAY = (150, 1, 0, 0, 1440, 900, 1)
DISPLAY_METADATA = [dict(zip(("id", "index", "x", "y", "width", "height", "scale"), DISPLAY, strict=True))]
IDENTITY = ("com.apple.calculator", 100, 101, "Calculator", (1, 2, 200, 300), (DISPLAY, (DISPLAY,)))


@pytest.fixture
def capture_fixture(monkeypatch, tmp_path):
    root = tmp_path.resolve()
    (root / "screenshots").mkdir()
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", root)
    permission = Mock(return_value={"granted": True})
    snapshot = Mock(return_value=("eligible", IDENTITY))
    commands = []

    def native(command, **kwargs):
        commands.append(command)
        media_capture.create_synthetic_test_png(Path(command[-1]), width=200, height=300)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(media_capture, "check_screen_recording_permission", permission)
    monkeypatch.setattr(media_capture, "_inspect_capture_window", snapshot)
    monkeypatch.setattr(media_capture.subprocess, "run", native)
    media_capture.revoke_capture_authorization()
    yield root / "screenshots", permission, snapshot, commands
    media_capture.revoke_capture_authorization()


def test_capture_requires_matching_unexpired_single_use_grant(capture_fixture):
    root, permission, snapshot, commands = capture_fixture
    assert media_capture.capture_screen(capture_session=SESSION)["status"] == "authorization_required"
    expired = media_capture.issue_single_use_capture_authorization("window", timeout_s=-1, window_identity=IDENTITY, session=SESSION)
    assert media_capture.capture_screen(capture_session=SESSION, auth_token=expired.nonce)["status"] == "authorization_required"
    permission.assert_not_called()
    snapshot.assert_not_called()
    registry = create_default_registry()
    preview = registry.execute("capture_screen", mode="window", output_filename="synthetic.png", capture_session=SESSION)
    assert preview.requires_confirmation and commands == []
    assert not registry.execute("capture_screen", mode="window", confirmed=True, auth_token="wrong").success
    result = registry.execute("capture_screen", confirmed=True, capture_session=SESSION, **preview.confirmation_args)
    assert result.success and (root / "synthetic.png").is_file()
    assert commands[0][-3:-1] == ["-l", "101"]
    assert "-a" in commands[0]
    assert not Path(commands[0][-1]).parent.exists()
    assert not registry.execute("capture_screen", confirmed=True, capture_session=SESSION, **preview.confirmation_args).success
    assert len(commands) == 1


@pytest.mark.parametrize("stage", ["before", "after"])
def test_changed_window_never_publishes_image(capture_fixture, stage):
    root, _, snapshot, commands = capture_fixture
    preview = media_capture.prepare_screen_capture(capture_session=SESSION)
    changed = ("eligible", (*IDENTITY[:2], 102, *IDENTITY[3:]))
    stable = ("eligible", IDENTITY)
    snapshot.side_effect = [changed] if stage == "before" else [stable, stable, changed]
    result = media_capture.capture_screen(capture_session=SESSION, auth_token=preview["auth_token"])
    assert result["status"] == "window_identity_changed" and list(root.iterdir()) == []
    assert len(commands) == (stage == "after")
    if commands:
        assert not Path(commands[0][-1]).parent.exists()


def test_permission_denied_uncertain_and_broad_modes_do_not_capture(capture_fixture):
    root, permission, snapshot, commands = capture_fixture
    permission.return_value = {"granted": False, "status": "denied", "error": "Denied."}
    assert media_capture.prepare_screen_capture(capture_session=SESSION)["status"] == "permission_denied"
    snapshot.assert_not_called()
    permission.return_value = {"granted": True}
    snapshot.return_value = ("privacy_blocked", None)
    assert media_capture.prepare_screen_capture(capture_session=SESSION)["status"] == "privacy_blocked"
    for mode in ("fullscreen", "region"):
        grant = media_capture.issue_single_use_capture_authorization(mode, geometry=(0, 0, 1, 1))
        assert media_capture.capture_screen(mode, capture_session=SESSION, auth_token=grant.nonce, region=(0, 0, 1, 1))["status"] == "unsupported"
    assert commands == [] and list(root.iterdir()) == []


def test_workspace_storage_no_follow_no_overwrite_and_safe_names(capture_fixture, tmp_path):
    root, _, _, commands = capture_fixture
    old = root / "existing.png"
    old.write_bytes(b"preserve")
    for name in ("../escaped.png", "%2e%2e.png"):
        assert "error" in media_capture.prepare_screen_capture(capture_session=SESSION, output_filename=name)
    grant = media_capture.prepare_screen_capture(capture_session=SESSION, output_filename="existing.png")
    assert "error" in media_capture.capture_screen(capture_session=SESSION, auth_token=grant["auth_token"], output_filename="existing.png")
    assert old.read_bytes() == b"preserve"
    root.rename(tmp_path / "original")
    root.symlink_to(tmp_path / "original", target_is_directory=True)
    grant = media_capture.prepare_screen_capture(capture_session=SESSION)
    assert "error" in media_capture.capture_screen(capture_session=SESSION, auth_token=grant["auth_token"])
    assert commands == []
    assert {path.name for path in (tmp_path / "original").iterdir()} == {"existing.png"}


@pytest.mark.parametrize("request_text", [
    "Friday, take a screenshot.", "Friday, capture the current window.",
    "Friday, screenshot le lo.", "Friday, screenshot ले लो.",
    "Friday, स्क्रीन का स्क्रीनशॉट लो।", "फ्राइडे स्क्रीनशॉट लो।",
])
def test_exact_multilingual_capture_requests_are_simulated(request_text, capture_fixture):
    _, permission, snapshot, commands = capture_fixture
    matched, result = route_macos_intent(request_text, dry_run=True)
    assert matched and result.success and result.simulated
    permission.assert_not_called()
    snapshot.assert_not_called()
    assert commands == []


@pytest.mark.parametrize("text", [
    "Explain how to take a screenshot.", "Do not take a screenshot.",
    '"take a screenshot"', "What if I take a screenshot?", "Did you take a screenshot?",
    "Friday, screenshot मत लो", "कैसे screenshot ले लो",
])
def test_informational_and_negated_requests_never_capture(capture_fixture, text):
    assert route_macos_intent(text, dry_run=True) == (False, None)


def test_incomplete_or_explicitly_broad_intents_do_not_review(capture_fixture):
    _, permission, snapshot, commands = capture_fixture
    for text, expected in (
        ("Friday, screenshot ले", "Do you want one screenshot"),
        ("take a screenshot of the screen", "Full-screen, region, and other app captures are unavailable"),
    ):
        matched, result = route_macos_intent(text)
        assert matched and not result.success and not result.requires_confirmation
        assert expected in result.error
    permission.assert_not_called()
    snapshot.assert_not_called()
    assert commands == []


@pytest.mark.parametrize("phrase", ["Friday, take a screenshot.", "Friday, screenshot ले लो", "फ्राइडे स्क्रीनशॉट लो।"])
def test_voice_code_is_local_and_binds_exactly_one_capture(capture_fixture, phrase):
    _, _, _, commands = capture_fixture
    core = get_core()
    voice = SessionContext(input_source="voice", mic_active=True, session_key=SESSION)
    preview = core.process_turn(phrase, voice)
    assert preview.effects.local_only and preview.model_request is None
    pending = preview.effects.set_pending
    assert pending["code"] in preview.response and pending["code"] not in preview.effects.public_speech
    assert commands == []
    voice.pending_action = pending
    result = core.process_turn(f"yes proceed {pending['code']}", voice)
    assert result.effects.local_only and result.model_request is None
    assert ".png" in result.response and ".png" not in result.effects.public_speech
    assert len(commands) == 1
    core.process_turn(f"yes proceed {pending['code']}", voice)
    assert len(commands) == 1


def test_passive_permission_probe_never_starts_capture(monkeypatch):
    framework = SimpleNamespace(CGPreflightScreenCaptureAccess=Mock(return_value=False))
    native = Mock()
    monkeypatch.setattr(media_capture, "os", SimpleNamespace(getenv=lambda key: None))
    monkeypatch.setattr(media_capture, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(media_capture.ctypes, "CDLL", lambda name: framework)
    monkeypatch.setattr(media_capture.subprocess, "run", native)
    assert media_capture.check_screen_recording_permission()["status"] == "denied"
    framework.CGPreflightScreenCaptureAccess.assert_called_once()
    native.assert_not_called()


def test_window_identity_requires_system_app_native_identity_and_clear_metadata(monkeypatch):
    from friday.macos import desktop_context

    window = SimpleNamespace(
        owner_pid=100, window_id=101, title="Calculator", is_protected_or_sensitive=False,
        layer=0, is_on_screen=True, x=1, y=2, width=200, height=300,
    )
    metadata = SimpleNamespace(
        status="success", contains_sensitive_content=False, frontmost_bundle_id="com.apple.calculator",
        frontmost_app_name="Calculator",
        frontmost_bundle_path="/System/Applications/Calculator.app", frontmost_pid=100,
        is_minimized=False, active_window_title="Calculator", visible_windows=[window],
        capture_displays=DISPLAY_METADATA,
    )
    inspect = Mock(return_value=metadata)
    monkeypatch.setattr(desktop_context, "get_desktop_context", inspect)
    monkeypatch.setattr(media_capture, "os", SimpleNamespace(getenv=lambda key: None))
    assert media_capture._inspect_capture_window() == ("eligible", IDENTITY)
    inspect.assert_called_once_with(native_only=True)
    metadata.contains_sensitive_content = True
    assert media_capture._inspect_capture_window() == ("privacy_blocked", None)
    metadata.contains_sensitive_content = False
    metadata.frontmost_bundle_path = "/Applications/Unreviewed.app"
    assert media_capture._inspect_capture_window() == ("calculator_identity_unverified", None)
    metadata.frontmost_bundle_path = "/System/Applications/Calculator.app"
    metadata.visible_windows.insert(0, SimpleNamespace(owner_pid=99))
    assert media_capture._inspect_capture_window() == ("calculator_window_not_topmost", None)
    metadata.visible_windows.pop(0)
    metadata.visible_windows.append(SimpleNamespace(owner_pid=100))
    assert media_capture._inspect_capture_window() == ("multiple_calculator_windows", None)
    metadata.visible_windows.pop()
    metadata.is_minimized = True
    assert media_capture._inspect_capture_window() == ("calculator_window_missing", None)
    metadata.is_minimized = False
    window.title = ""
    assert media_capture._inspect_capture_window() == ("window_title_unavailable", None)
    window.title = "Calculator"
    window.width = float("nan")
    assert media_capture._inspect_capture_window() == ("invalid_window_metadata", None)


def test_failed_capture_discards_private_scratch(capture_fixture, monkeypatch):
    output, _, _, _ = capture_fixture
    scratch = []

    def incomplete(command, **kwargs):
        path = Path(command[-1])
        scratch.append(path.parent)
        path.write_bytes(b"bogus pixel fixture")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(media_capture.subprocess, "run", incomplete)
    result = media_capture.capture_screen(capture_session=SESSION, auth_token=media_capture.prepare_screen_capture(capture_session=SESSION)["auth_token"])
    assert "invalid" in result["error"] and list(output.iterdir()) == []
    assert len(scratch) == 1 and not scratch[0].exists()


def test_all_simulation_entry_points_leave_workspace_and_scratch_untouched(monkeypatch, tmp_path):
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", tmp_path)
    output = tmp_path / "screenshots"
    output.mkdir()
    png = Mock(side_effect=AssertionError("Simulation tried to generate pixels"))
    monkeypatch.setattr(media_capture, "create_synthetic_test_png", png)
    assert media_capture.capture_screenshot()["status"] == "dry_run"
    assert media_capture.capture_screen(capture_session=SESSION, dry_run=True)["status"] == "dry_run"
    assert create_default_registry().execute("capture_screen", mode="window", simulated=True).success
    png.assert_not_called()
    assert list(output.iterdir()) == []


def test_native_metadata_parser_does_not_log_malformed_private_output(monkeypatch, caplog):
    from friday.macos import desktop_context

    monkeypatch.setattr(desktop_context.Path, "exists", lambda _: True)
    monkeypatch.setattr(desktop_context.os, "access", lambda *_: True)
    run = Mock(return_value=SimpleNamespace(returncode=0, stdout='malformed private fixture'))
    monkeypatch.setattr(desktop_context.subprocess, "run", run)
    assert desktop_context.get_desktop_context(native_only=True).status == "failed"
    assert run.call_args.args[0][-2] == "--capture-inspection"
    assert "malformed private fixture" not in caplog.text
    run.return_value.stdout = '{"status":"helper_permission_unavailable"}'
    assert desktop_context.get_desktop_context(native_only=True).status == "helper_permission_unavailable"
    run.return_value.stdout = '{"status":"success"}'
    assert desktop_context.get_desktop_context(native_only=True).status == "helper_outdated"
    payload = json.loads("""{
        "status": "success", "capture_inspection_version": 3,
        "frontmost_bundle_id": "com.apple.calculator",
        "frontmost_bundle_path": "/System/Applications/Calculator.app",
        "frontmost_app_name": "Calculator", "frontmost_pid": 100,
        "active_window_title": "Calculator", "visible_windows": [
            {"owner_pid": 100, "window_id": 101, "title": "Calculator",
             "x": 1, "y": 2, "width": 200, "height": 300, "layer": 0, "is_on_screen": true}
        ]
    }""")
    monkeypatch.setattr(media_capture, "os", SimpleNamespace(getenv=lambda _: None))
    nonces = iter(("first", "second", "third"))
    monkeypatch.setattr(desktop_context.secrets, "token_hex", lambda _: next(nonces))
    payload["capture_inspection_nonce"] = "first"
    payload["capture_displays"] = DISPLAY_METADATA
    run.return_value.stdout = json.dumps(payload)
    assert media_capture._inspect_capture_window() == ("eligible", IDENTITY)
    assert media_capture._inspect_capture_window() == ("stale_metadata", None)
    assert run.call_args.args[0][-1] == "second"
    run.return_value.stdout = '{"status":"foreground_changed"}'
    assert media_capture._inspect_capture_window() == ("foreground_changed", None)


def test_spoken_cancellation_revokes_capture(capture_fixture):
    output, _, _, commands = capture_fixture
    voice = SessionContext(input_source="voice", mic_active=True, session_key=SESSION)
    core = get_core()
    voice.pending_action = core.process_turn("Friday, screenshot ले लो", voice).effects.set_pending
    code = voice.pending_action["code"]
    result = core.process_turn("cancel", voice)
    assert result.effects.clear_pending
    voice.pending_action = None
    core.process_turn(f"yes proceed {code}", voice)
    assert commands == [] and list(output.iterdir()) == []


@pytest.mark.parametrize("spoken", [
    "Yes, {code}.", "yes proceed {code}", "haan kar do {code}",
    "हाँ, कर दो {code}।", "yes {devanagari}", "yes {digit_words}",
])
def test_exact_spoken_confirmation_normalizes_digits(capture_fixture, spoken):
    output, _, _, commands = capture_fixture
    core = get_core()
    voice = SessionContext(input_source="voice", mic_active=True, session_key=SESSION)
    voice.pending_action = core.process_turn("Friday, screenshot ले लो", voice).effects.set_pending
    # Canonical code with leading zeroes to exercise spoken digit normalization.
    voice.pending_action["code"] = code = "01234567"
    phrase = spoken.format(
        code=code, devanagari="०१२३४५६७", digit_words="zero one two three four five six seven",
    )
    result = core.process_turn(phrase, voice)
    assert result.effects.clear_pending
    assert result.effects.local_only and result.model_request is None
    assert len(commands) == len(list(output.iterdir())) == 1
    assert code not in result.effects.public_speech
    voice.pending_action = None
    replay = core.process_turn(phrase, voice)
    assert "request a new screenshot" in replay.response and replay.model_request is None
    assert len(commands) == 1


@pytest.mark.parametrize("phrase", ["yes", "yes 01234568", "yes {code} maybe", "say yes {code}", "yes 0123"])
def test_incomplete_incorrect_or_ambiguous_confirmation_cannot_capture(capture_fixture, phrase):
    output, _, _, commands = capture_fixture
    voice = SessionContext(input_source="voice", mic_active=True, session_key=SESSION)
    core = get_core()
    voice.pending_action = core.process_turn("Friday, take a screenshot", voice).effects.set_pending
    voice.pending_action["code"] = "01234567"
    rejected = core.process_turn(phrase.format(code=voice.pending_action["code"]), voice)
    assert rejected.effects.local_only and not rejected.effects.clear_pending
    assert rejected.model_request is None and not rejected.effects.public_speech
    assert commands == [] and list(output.iterdir()) == []


def test_expired_voice_confirmation_revokes_capture_grant(capture_fixture):
    output, _, _, commands = capture_fixture
    voice = SessionContext(input_source="voice", mic_active=True, session_key=SESSION)
    core = get_core()
    voice.pending_action = core.process_turn("Friday, take a screenshot", voice).effects.set_pending
    voice.pending_action["expires"] = 0
    result = core.process_turn(f"yes {voice.pending_action['code']}", voice)
    assert "expired" in result.response and result.effects.clear_pending
    assert media_capture.get_active_capture_authorization() is None
    assert commands == [] and list(output.iterdir()) == []


def test_changed_foreground_on_confirmation_requires_a_fresh_request(capture_fixture):
    output, _, snapshot, commands = capture_fixture
    core = get_core()
    voice = SessionContext(input_source="voice", mic_active=True, session_key=SESSION)
    voice.pending_action = core.process_turn("Friday, take a screenshot", voice).effects.set_pending
    snapshot.return_value = ("foreground_changed", None)
    refused = core.process_turn(f"yes {voice.pending_action['code']}", voice)
    assert "[confirmation: foreground_changed]" in refused.response
    assert refused.effects.clear_pending and refused.effects.local_only
    assert not refused.effects.public_speech and refused.model_request is None
    assert media_capture.get_active_capture_authorization() is None
    assert commands == [] and list(output.iterdir()) == []


def test_concurrent_confirmation_claims_only_one_capture(capture_fixture, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    output, _, snapshot, commands = capture_fixture
    preview = media_capture.prepare_screen_capture(capture_session=SESSION)
    entered = Event()
    release = Event()

    def inspect():
        entered.set()
        assert release.wait(5)
        return "eligible", IDENTITY

    monkeypatch.setattr(media_capture, "_inspect_capture_window", inspect)
    kwargs = {"capture_session": SESSION, "auth_token": preview["auth_token"]}
    with ThreadPoolExecutor(2) as workers:
        first = workers.submit(media_capture.capture_screen, **kwargs)
        assert entered.wait(5)
        try:
            second = workers.submit(media_capture.capture_screen, **kwargs)
            assert second.result(timeout=5)["status"] == "authorization_required"
        finally:
            release.set()
        assert first.result(timeout=5)["status"] == "success"
    assert len(commands) == len(list(output.iterdir())) == 1
    assert snapshot.call_count == 1
    assert media_capture.get_active_capture_authorization() is None


def test_cancelling_a_claim_blocks_native_dispatch(capture_fixture, monkeypatch):
    output, _, _, commands = capture_fixture
    preview = media_capture.prepare_screen_capture(capture_session=SESSION)

    def inspect():
        media_capture.revoke_capture_authorization(SESSION)
        return "eligible", IDENTITY

    monkeypatch.setattr(media_capture, "_inspect_capture_window", inspect)
    result = media_capture.capture_screen(capture_session=SESSION, auth_token=preview["auth_token"])
    assert result["status"] == "authorization_required"
    assert not commands and not list(output.iterdir())


@pytest.mark.parametrize(("command", "scope"), [
    ("Show screen information.", "displays"),
    ("Show the screen information.", "displays"),
    ("Show display information.", "displays"),
    ("Show my active window geometry.", "window"),
])
def test_visual_information_commands_use_scoped_observation(command, scope, monkeypatch):
    from friday.macos import desktop_context

    observe = Mock(return_value={
        "status": "success",
        **({"displays": [{"number": 1, "primary": True, "pixel_width": 2400, "pixel_height": 1200}]}
           if scope == "displays" else {"window": {"x": 10, "y": 20, "width": 300, "height": 200}}),
    })
    monkeypatch.setattr(desktop_context, "observe_desktop_context", observe)
    native = Mock(side_effect=AssertionError("A read-only request entered the capture path"))
    monkeypatch.setattr(media_capture, "_capture_observation", native)
    result = get_core().process_turn(command, SessionContext(session_key=SESSION, mode="offline"))
    assert result.effects.local_only and result.effects.set_pending is None and result.model_request is None
    assert ("2400 × 1200 pixels" if scope == "displays" else "300 × 200 points at (10, 20)") in result.response
    observe.assert_called_once_with(scope)
    native.assert_not_called()
