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

IDENTITY = ("com.apple.calculator", 100, 101, "Calculator")


@pytest.fixture
def capture_fixture(monkeypatch, tmp_path):
    root = tmp_path.resolve()
    (root / "screenshots").mkdir()
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", root)
    permission = Mock(return_value={"granted": True})
    snapshot = Mock(return_value=IDENTITY)
    commands = []

    def native(command, **kwargs):
        commands.append(command)
        media_capture.create_synthetic_test_png(Path(command[-1]), width=16, height=16)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(media_capture, "check_screen_recording_permission", permission)
    monkeypatch.setattr(media_capture, "_capture_window_identity", snapshot)
    monkeypatch.setattr(media_capture.subprocess, "run", native)
    media_capture.revoke_capture_authorization()
    yield root / "screenshots", permission, snapshot, commands
    media_capture.revoke_capture_authorization()


def test_capture_requires_matching_unexpired_single_use_grant(capture_fixture):
    root, permission, snapshot, commands = capture_fixture
    assert media_capture.capture_screen()["status"] == "authorization_required"
    expired = media_capture.issue_single_use_capture_authorization("window", timeout_s=-1, window_identity=IDENTITY)
    assert media_capture.capture_screen(auth_token=expired.nonce)["status"] == "authorization_required"
    permission.assert_not_called()
    snapshot.assert_not_called()
    registry = create_default_registry()
    preview = registry.execute("capture_screen", mode="window", output_filename="synthetic.png")
    assert preview.requires_confirmation and commands == []
    assert not registry.execute("capture_screen", mode="window", confirmed=True, auth_token="wrong").success
    result = registry.execute("capture_screen", confirmed=True, **preview.confirmation_args)
    assert result.success and (root / "synthetic.png").is_file()
    assert commands[0][-3:-1] == ["-l", "101"]
    assert "-a" in commands[0]
    assert not Path(commands[0][-1]).parent.exists()
    assert not registry.execute("capture_screen", confirmed=True, **preview.confirmation_args).success
    assert len(commands) == 1


@pytest.mark.parametrize("stage", ["before", "after"])
def test_changed_window_never_publishes_image(capture_fixture, stage):
    root, _, snapshot, commands = capture_fixture
    preview = media_capture.prepare_screen_capture()
    snapshot.side_effect = [None] if stage == "before" else [IDENTITY, IDENTITY, None]
    result = media_capture.capture_screen(auth_token=preview["auth_token"])
    assert "changed" in result["error"] and list(root.iterdir()) == []
    assert len(commands) == (stage == "after")
    if commands:
        assert not Path(commands[0][-1]).parent.exists()


def test_permission_denied_uncertain_and_broad_modes_do_not_capture(capture_fixture):
    root, permission, snapshot, commands = capture_fixture
    permission.return_value = {"granted": False, "status": "denied", "error": "Denied."}
    assert media_capture.prepare_screen_capture()["status"] == "permission_denied"
    snapshot.assert_not_called()
    permission.return_value = {"granted": True}
    snapshot.return_value = None
    assert "couldn’t verify" in media_capture.prepare_screen_capture()["error"]
    for mode in ("fullscreen", "region"):
        grant = media_capture.issue_single_use_capture_authorization(mode, geometry=(0, 0, 1, 1))
        assert media_capture.capture_screen(mode, auth_token=grant.nonce, region=(0, 0, 1, 1))["status"] == "unsupported"
    assert commands == [] and list(root.iterdir()) == []


def test_workspace_storage_no_follow_no_overwrite_and_safe_names(capture_fixture, tmp_path):
    root, _, _, commands = capture_fixture
    old = root / "existing.png"
    old.write_bytes(b"preserve")
    for name in ("../escaped.png", "%2e%2e.png", "existing.png"):
        assert "error" in media_capture.capture_screen(simulated=True, output_filename=name)
    assert old.read_bytes() == b"preserve"
    root.rename(tmp_path / "original")
    root.symlink_to(tmp_path / "original", target_is_directory=True)
    assert "error" in media_capture.capture_screen(simulated=True)
    assert commands == []
    assert {path.name for path in (tmp_path / "original").iterdir()} == {"existing.png"}


@pytest.mark.parametrize("request_text", [
    "Friday, take a screenshot.", "Friday, capture the current window.",
    "Friday, screenshot le lo.", "Friday, स्क्रीन का स्क्रीनशॉट लो।",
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
])
def test_informational_and_negated_requests_never_capture(capture_fixture, text):
    assert route_macos_intent(text, dry_run=True) == (False, None)


def test_voice_code_is_local_and_binds_exactly_one_capture(capture_fixture):
    _, _, _, commands = capture_fixture
    core = get_core()
    voice = SessionContext(input_source="voice", mic_active=True)
    preview = core.process_turn("Friday, screenshot le lo", voice)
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
        layer=0, is_on_screen=True,
    )
    metadata = SimpleNamespace(
        status="success", contains_sensitive_content=False, frontmost_bundle_id="com.apple.calculator",
        frontmost_bundle_path="/System/Applications/Calculator.app", frontmost_pid=100,
        is_minimized=False, active_window_title="Calculator", visible_windows=[window],
    )
    inspect = Mock(return_value=metadata)
    monkeypatch.setattr(desktop_context, "get_desktop_context", inspect)
    monkeypatch.setattr(media_capture, "os", SimpleNamespace(getenv=lambda key: None))
    assert media_capture._capture_window_identity() == IDENTITY
    inspect.assert_called_once_with(native_only=True)
    metadata.contains_sensitive_content = True
    assert media_capture._capture_window_identity() is None
    metadata.contains_sensitive_content = False
    metadata.frontmost_bundle_path = "/Applications/Unreviewed.app"
    assert media_capture._capture_window_identity() is None


def test_failed_capture_discards_private_scratch(capture_fixture, monkeypatch):
    output, _, _, _ = capture_fixture
    scratch = []

    def incomplete(command, **kwargs):
        path = Path(command[-1])
        scratch.append(path.parent)
        path.write_bytes(b"bogus pixel fixture")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(media_capture.subprocess, "run", incomplete)
    result = media_capture.capture_screen(auth_token=media_capture.prepare_screen_capture()["auth_token"])
    assert "invalid" in result["error"] and list(output.iterdir()) == []
    assert len(scratch) == 1 and not scratch[0].exists()
