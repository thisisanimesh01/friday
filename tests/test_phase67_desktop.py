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
