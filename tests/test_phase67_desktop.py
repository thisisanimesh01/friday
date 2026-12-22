"""Phase 6.7 workflow usability and authorization with simulated actions."""

import pytest

from friday.cognition.contracts import SessionContext
from friday.cognition.core import get_core
from friday.macos.registry import default_registry


def turn(text, pending=None, *, voice=False, conversation_test=False):
    return get_core().process_turn(
        text, SessionContext(pending_action=pending, input_source="voice" if voice else "text"),
        mic_active=voice, dry_run=True, conversation_test=conversation_test,
    )


@pytest.mark.parametrize("text", ["Yes, proceed.", "Go ahead.", "Haan, kar do.", "हाँ, कर दो।"])
def test_contextual_confirmation_consumes_exact_preview(text):
    preview = turn("Friday, open Safari and set volume to thirty percent.")
    assert "Safari" in preview.response and "30%" in preview.response
    assert "then" in preview.response and "Shall I proceed?" in preview.response
    assert "launch_app" not in preview.response and "com.apple.Safari" not in preview.response
    pending = preview.effects.set_pending
    result = turn(text, pending)
    assert "Simulated" in result.response and "Safari" in result.response
    assert "already been used" in turn(text, pending).response


def test_replacement_preserves_no_previous_authority():
    pending = turn("Open Safari and set volume to 30 percent.").effects.set_pending
    replacement = turn("Open VS Code and set volume to 40 percent.", pending)
    assert "Visual Studio Code" in replacement.response and "40%" in replacement.response
    assert "Shall I proceed?" in replacement.response
    assert "already been used" in turn("yes", pending).response
    assert "40%" in turn("yes", replacement.effects.set_pending).response


@pytest.mark.parametrize("text", ["No, cancel it.", "Rehne do.", "Yes, but leave the volume alone.",
                                  "I was talking about something else."])
def test_unrelated_or_negative_replies_cannot_authorize(text):
    pending = turn("Open Safari and set volume to 30 percent.").effects.set_pending
    declined = turn(text, pending)
    assert "cancel" in declined.response.lower()
    assert "already been used" in turn("yes", pending).response


def test_voice_challenge_survives_replay_and_tts_feedback():
    first = turn("Open Safari and set volume to 30 percent.", voice=True)
    pending = first.effects.set_pending
    assert pending["code"] in first.response
    assert pending["code"] not in first.effects.public_speech
    for reply in ("yes", "go ahead", first.effects.public_speech):
        result = turn(reply, pending, voice=True)
        assert "Simulated: open" not in result.response
    # The preview's spoken text is not a confirmation. If it invalidates the
    # preview, show a fresh plan before testing a correctly spoken code.
    fresh = turn("Open Safari and set volume to 30 percent.", voice=True)
    replacement = turn("Open VS Code and set volume to 40 percent.", fresh.effects.set_pending, voice=True)
    stale = turn("yes proceed " + fresh.effects.set_pending["code"], replacement.effects.set_pending, voice=True)
    assert "code shown for this plan" in stale.response
    assert not stale.effects.clear_pending
    result = turn("yes, proceed " + replacement.effects.set_pending["code"], replacement.effects.set_pending, voice=True)
    assert "Simulated: open Visual Studio Code" in result.response


def test_private_folder_name_local_only_and_conversation_test_isolated():
    preview = turn("Create a synthetic fixture folder in my workspace and set volume to 30 percent.")
    assert "synthetic fixture" in preview.response
    assert "synthetic fixture" not in preview.effects.public_speech
    assert preview.effects.local_only and preview.effects.clear_last_input
    default_registry.execute("workflow_followup", token=preview.effects.set_pending["token"], instruction="cancel",
                             dry_run=True)
    disabled = turn("Open Safari and set volume to 30 percent.", conversation_test=True)
    assert disabled.effects.set_pending is None
    assert not disabled.effects.public_speech
    assert "disabled" in turn("Open Safari", conversation_test=True).response


def test_unsupported_steps_have_no_internal_identifiers():
    result = turn("Open Safari and run shortcut Synthetic.")
    assert result.effects.set_pending is None
    assert "No workflow actions ran" in result.response
    assert "workflow_followup" not in result.response and "macOS action" not in result.response


@pytest.mark.parametrize("connectivity", ["available", "unavailable"])
def test_online_workflow_speech_is_redacted_and_offline_is_text_only(monkeypatch, capsys, connectivity):
    from unittest.mock import Mock

    from friday import app, runtime_mode
    from friday.audio import tts

    monkeypatch.setenv("TTS_PROVIDER", "sarvam")
    monkeypatch.setenv("FRIDAY_MODE", "online" if connectivity == "available" else "offline")
    monkeypatch.setattr(app, "startup_connectivity_assessment", lambda: (
        app.ConnectivityStatus.AVAILABLE if connectivity == "available"
        else app.ConnectivityStatus.UNAVAILABLE
    ))
    monkeypatch.setattr(runtime_mode, "start_connectivity_monitor", lambda: None)
    monkeypatch.setattr(runtime_mode, "get_connectivity_status", lambda: connectivity)
    monkeypatch.setattr(app, "store_memory", lambda *_: None)
    engine = Mock()
    engine.is_available.return_value = True
    monkeypatch.setattr(tts, "TTSEngine", lambda: engine)
    spoken = []

    class SyntheticCoordinator:
        def __init__(self, *, tts_engine):
            assert tts_engine is engine
            self.output_failed = False

        def stream_and_speak(self, chunks):
            spoken.extend(chunks)
            return iter(())

    monkeypatch.setattr(app, "StreamingTTSCoordinator", SyntheticCoordinator)
    turns = iter(("Create a synthetic fixture folder in my workspace and set volume to 30 percent.",
                  "No, cancel it.", "exit"))
    monkeypatch.setattr("builtins.input", lambda _: next(turns))
    # Use the existing workspace fixture boundary, without creating a real folder.
    from friday.sandbox import workspace_io
    monkeypatch.setattr(workspace_io, "review_new_directory", lambda path, **_: ("synthetic-root", 0, 0))
    app.run_friday(speak=True)
    assert "synthetic fixture" in capsys.readouterr().out
    if connectivity == "available":
        assert any("new folder" in item for item in spoken)
        assert all("synthetic fixture" not in item for item in spoken)
    else:
        assert spoken == []


@pytest.mark.parametrize(("utterance", "action", "data", "expected"), [
    ("Friday, get volume.", "get_volume", {"volume": 38, "muted": False}, "38%"),
    ("Friday, what is my current volume?", "get_volume", {"volume": 38}, "38%"),
    ("Friday, volume kitna hai?", "get_volume", {"volume": 38}, "38%"),
    ("Friday मुझे screen का brightness बताओ", "get_brightness", {"brightness": 52}, "52%"),
    ("Friday, screen brightness kitni hai?", "get_brightness", {"brightness": 52}, "52%"),
    ("फ्राइडे बैटरी कितनी है?", "get_battery", {"percentage": 73}, "73%"),
    ("Friday, battery kitni hai?", "get_battery", {"percentage": 73}, "73%"),
    ("Friday, how much RAM am I using?", "get_hardware_metrics",
     {"ram_total_gb": 16.0, "ram_available_gb": 7.0}, "9.0 GB used"),
])
def test_desktop_reads_take_priority_in_all_three_routes(monkeypatch, utterance, action, data, expected):
    from unittest.mock import Mock

    handler = Mock(return_value=data)
    monkeypatch.setattr(default_registry.get(action), "handler", handler)
    for mode, source in (("offline", "text"), ("online", "text"), ("online", "voice")):
        outcome = get_core().process_turn(utterance, SessionContext(mode=mode, input_source=source))
        assert expected in outcome.response
        assert outcome.model_request is None and outcome.effects.local_only
        assert expected not in outcome.effects.public_speech
    assert handler.call_count == 3


@pytest.mark.parametrize("text", [
    "Explain how to get volume.", '"get volume"', "What if I get volume?",
    "Don't get volume.", "Did you get volume?", "Translate get volume into Hindi.",
])
def test_read_priority_does_not_reinterpret_conversational_requests(text):
    from friday.macos.router import desktop_read_action

    assert desktop_read_action(text) is None


def test_unavailable_and_private_workspace_receipts(monkeypatch, tmp_path):
    from friday.security import privacy_guard

    monkeypatch.setattr(default_registry.get("get_brightness"), "handler", lambda: {
        "status": "unsupported", "message": "Brightness control is unavailable on this display.",
    })
    result = get_core().process_turn("Friday मुझे screen का brightness बताओ", SessionContext())
    assert "unavailable" in result.response
    assert result.effects.public_speech == "I couldn’t read the display brightness."
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", tmp_path.resolve())
    result = get_core().process_turn("Create a folder called SyntheticReceipt in my workspace.", SessionContext())
    assert (tmp_path / "SyntheticReceipt").is_dir()
    assert result.response == "I created the folder SyntheticReceipt in your workspace."
    assert result.effects.local_only
    assert "SyntheticReceipt" not in result.effects.public_speech


def test_clean_greeting_after_unclear_speech_remains_conversational():
    outcome = get_core().process_turn("Friday, Hello!", SessionContext(input_source="voice"))
    assert outcome.response == "Hello. How can I help?"
    assert outcome.effects.set_pending is None and outcome.model_request is None
