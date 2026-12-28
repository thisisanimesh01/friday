"""Held-out visual requests, synthetic recognition metadata and local output boundaries."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from friday.audio import stt
from friday.audio.speech_pipeline import MultilingualSpeechPipeline
from friday.cognition.contracts import SessionContext
from friday.cognition.core import CognitiveCore
from friday.macos.registry import ActionResult, default_registry
from friday.macos.router import classify_screenshot_intent
from friday.network.gateway import NetworkGateway

HELD_OUT = (
    ("Fryday, grab one screen-shot of the focused window.", "capture"),
    ("Fridai, save a screenshot of Calculator.", "capture"),
    ("Could you snap a screen shot?", "capture"),
    ("फ्राईडे, कृपया एक स्क्रिन शोट लीजिए।", "capture"),
    ("कैलकुलेटर का स्क्रीनशॉट खींच दो।", "capture"),
    ("Fridey, Calculator की ek screen-shot कैप्चर करो।", "capture"),
    ("स्क्रीनशॉट लेलो।", "capture"),
    ("स्क्रीन शॉट खींचिए।", "capture"),
    ("कैप्चर करो", "clarify"),
    ("दो स्क्रीनशॉट ले दो।", "clarify"),
    ("Grab multiple screenshots.", "clarify"),
    ("स्क्रीनशॉट बना दो।", "clarify"),
    ("Take a screenshot of the full screen.", "unsupported"),
    ("कैलकुलेटर और टर्मिनल का स्क्रीनशॉट लो।", "unsupported"),
    ("Capture a screenshot of this region.", "unsupported"),
    ("How can I grab a screenshot?", "other"),
    ("Did you take a screenshot earlier?", "other"),
    ("If you could save a screenshot, where would it go?", "other"),
    ("'Grab a screenshot of Calculator'", "other"),
    ("फ्राईडे स्क्रीनशॉट मत लो।", "other"),
    ("Do not grab a screenshot.", "other"),
    ("Fridai, show me the focused application.", "desktop"),
    ("फ्राईडे अभी कौन सी app open है।", "desktop"),
    ("ये full screen है?", "desktop"),
    ("इस का size बताओ।", "desktop"),
    ("Ye किस display पर hai?", "desktop"),
    ("Fryday, current display information.", "desktop"),
    ("What’s visible on my screen?", "desktop_limit"),
    ("Read text from images/fixture.png", "ocr"),
    ("What does this image say?", "ocr_clarify"),
)


@pytest.mark.parametrize(("phrase", "expected"), HELD_OUT)
def test_held_out_enters_shared_core_and_registered_handlers(phrase, expected, monkeypatch):
    calls = []
    real_execute = default_registry.execute

    def registry_call(name, **kwargs):
        calls.append((name, kwargs))
        assert kwargs.get("dry_run")
        return real_execute(name, **kwargs)

    monkeypatch.setattr(default_registry, "execute", registry_call)
    outcome = CognitiveCore().process_turn(phrase, SessionContext(), dry_run=True)
    text = outcome.response or ""

    if expected == "capture":
        assert classify_screenshot_intent(phrase) == "review"
        assert [name for name, _ in calls] == ["capture_screen"]
        assert outcome.effects.local_only
    elif expected == "clarify":
        assert not calls and "Do you want one screenshot" in text
    elif expected == "unsupported":
        assert not calls and "other app captures are unavailable" in text
    elif expected in {"desktop", "desktop_limit"}:
        assert len(calls) == 1 and calls[0][0] in {
            "get_desktop_context", "get_active_window_context", "get_display_layout",
        }
        assert outcome.effects.local_only
        if expected == "desktop_limit":
            assert calls[0][1]["scope"] == "unsupported"
    elif expected == "ocr":
        assert calls == [("extract_text", {"image_path": "images/fixture.png", "dry_run": True})]
        assert outcome.effects.local_only
    elif expected == "ocr_clarify":
        assert not calls and "Which workspace PNG" in text and outcome.effects.local_only
    else:
        assert not calls


@pytest.mark.parametrize(("segments", "expected", "error"), [
    ([{"avg_logprob": -0.13}, {}], pytest.approx(0.8781, rel=0.001), None),
    ([{}, {"avg_logprob": "invalid"}], None, None),
    ([], None, None),
    ([{"avg_logprob": -1.4, "no_speech_prob": 0.86}], pytest.approx(0.2466, rel=0.001), "low_confidence"),
    ([{"no_speech_prob": 0.95}], None, "low_confidence"),
])
def test_groq_only_reports_measured_metadata(segments, expected, error, monkeypatch):
    monkeypatch.setattr("friday.outbound.is_offline_mode", lambda: False)
    monkeypatch.setattr("friday.outbound.is_private_mode", lambda: False)
    monkeypatch.setattr("friday.outbound.external_network_available", lambda: True)
    monkeypatch.setenv("CLOUD_STT_AUTHORIZED", "1")
    from friday.privacy import (
        authorize_cloud_operation,
        authorize_provider,
        verify_zero_cost_eligibility,
    )
    authorize_provider("groq")
    authorize_cloud_operation("groq", "stt")
    verify_zero_cost_eligibility("groq")
    _gw = NetworkGateway(
        allowed_domains=("api.groq.com",),
        allow_private_ips_for_tests=True,
    )
    monkeypatch.setattr("friday.outbound.get_network_gateway", lambda: _gw)

    engine = stt.GroqSTTEngine.__new__(stt.GroqSTTEngine)
    engine.api_key, engine.model, engine.language, engine.temperature = "fixture", "whisper-large-v3", "auto", 0.0
    monkeypatch.setattr(engine, "is_available", lambda: True)
    monkeypatch.setattr(stt.requests, "post", lambda *args, **kwargs: SimpleNamespace(
        status_code=200, json=lambda: {"text": "नमस्ते", "language": "hi", "segments": segments},
    ))
    got = engine.transcribe_pcm16(bytes(3200))
    assert got.confidence == expected and got.error == error


@pytest.mark.parametrize(("text", "confidence", "final", "language"), [
    ("Tell me", 0.95, True, "en"),
    ("Where is", 0.99, True, "en"),
    ("कौन", 0.97, True, "hi"),
    ("Could you", 0.97, True, "en"),
    ("क्या आप", 0.97, True, "hi"),
    ("Mujhe batao", 0.97, True, "hi"),
    ("aaj aaj aaj aaj", 0.99, True, "hi"),
    ("Show me this window", 0.99, False, "en"),
    ("Take one screenshot", None, True, "en"),
    ("Calculator की screenshot ले लो", 0.63, True, "hi"),
    ("你好", 0.99, True, "zh"),
])
def test_uncertain_speech_clarifies_before_core_and_tts(text, confidence, final, language):
    engine = Mock()
    engine.transcribe_pcm16.return_value = stt.TranscriptionResult(
        text, language, 0.1, confidence=confidence, is_final=final,
    )
    core, tts = Mock(), Mock()
    result = MultilingualSpeechPipeline(core=core, stt_engine=engine, tts=tts).process(b"synthetic")
    assert not result.ok and result.reason == "uncertain" and result.response_text.endswith("?")
    core.process_turn.assert_not_called()
    tts.synthesize.assert_not_called()


def test_voice_bridge_cannot_confirm_capture_as_typed_input(monkeypatch):
    review = {"type": "screen_capture", "capture_session": "fixture-session", "args": {}, "code": "31415926", "expires": float("inf")}
    session = SessionContext(pending_action=review, session_key="fixture-session")
    observed = Mock(return_value=ActionResult(success=True, action_name="capture_screen", data={
        "status": "success", "media_type": "screenshot", "mode": "window", "simulated": False,
        "filename": "fixture.png", "file_path": "screenshots/fixture.png",
        "file_size_bytes": 42, "metadata_stripped": True,
    }))
    monkeypatch.setattr(default_registry, "execute", observed)
    engine, tts = Mock(), Mock()
    engine.transcribe_pcm16.side_effect = [
        stt.TranscriptionResult("yes", "en", 1.1, confidence=0.96),
        stt.TranscriptionResult("yes 31415926", "en", 1.1, confidence=0.2),
        stt.TranscriptionResult("yes 31415926", "en", 1.1, confidence=0.96),
        stt.TranscriptionResult("yes 31415926", "en", 1.1, confidence=0.96),
    ]
    tts.synthesize.return_value = None
    pipe = MultilingualSpeechPipeline(stt_engine=engine, tts=tts)
    first, second, third, replay = (pipe.process(b"synthetic", session=session) for _ in range(4))
    assert "entire code" in first.response_text and first.pending == {}
    assert second.reason == "low_confidence"
    observed.assert_called_once_with("capture_screen", confirmed=True, dry_run=False, capture_session="fixture-session")
    assert third.ok and not third.transcript and not second.transcript
    assert "no screenshot request" in replay.response_text and not replay.transcript
    assert session.conversation_history == []
    assert [call.args[0] for call in tts.synthesize.call_args_list] == ["I saved one screenshot in your workspace."]


def test_legacy_visual_results_are_confined_to_the_terminal(monkeypatch, tmp_path, caplog):
    from friday.macos import registry

    audit = tmp_path / "audit.json"
    monkeypatch.setattr(registry, "AUDIT_LOG_FILE", audit)
    document = default_registry.get("inspect_document")
    synthetic = "private-report-fixture"
    monkeypatch.setattr(document, "handler", lambda **kwargs: {
        "file_name": synthetic, "page_count": 1, "full_text": "Synthetic document text",
    })
    result = CognitiveCore().process_turn("Inspect document report.pdf", SessionContext())
    assert result.effects.local_only and result.effects.clear_last_input and not result.record
    assert not result.effects.public_speech and synthetic in result.response
    assert not audit.exists() and synthetic not in caplog.text

    sensitive = "User: someone@example.test, +1-555-123-4567; account id: REF998; password: sample-value; private filename: draft-plan.pdf"
    redacted = default_registry.execute("redact_text", text=sensitive)
    assert redacted.success and "original_text" not in redacted.data
    for item in ("someone@example.test", "+1-555-123-4567", "REF998", "sample-value", "draft-plan.pdf"):
        assert item not in redacted.data["redacted_text"]
    assert not audit.exists()


def test_pending_code_never_reaches_online_recognition():
    groq = Mock(spec=stt.GroqSTTEngine)
    session = SessionContext(pending_action={"type": "screen_capture"})
    result = MultilingualSpeechPipeline(stt_engine=groq).process(b"synthetic", session=session)
    assert result.reason == "local_confirmation_required"
    groq.transcribe_pcm16.assert_not_called()


@pytest.mark.parametrize(("utterance", "authorized"), [
    ("yes", False),
    ("yes 11112222", False),
    ("yes 31415926", True),
])
@pytest.mark.parametrize("source", ["local_capture_code", "text"])
def test_keyboard_confirmation_requires_the_visible_code(utterance, authorized, source, monkeypatch):
    session = SessionContext(
        input_source=source,
        session_key="fixture-session",
        pending_action={"type": "screen_capture", "capture_session": "fixture-session", "args": {}, "code": "31415926", "expires": float("inf")},
    )
    execute = Mock(return_value=ActionResult(success=True, action_name="capture_screen"))
    monkeypatch.setattr(default_registry, "execute", execute)
    result = CognitiveCore().process_turn(utterance, session)
    assert execute.called is authorized
    assert result.effects.local_only and result.effects.clear_pending is authorized


@pytest.mark.parametrize("phrase", [
    "So what about that one?", "Aur iska kya?", "और इसका क्या?",
])
def test_ambiguous_reference_clarifies_without_model_or_observation(phrase, monkeypatch):
    execute = Mock(side_effect=AssertionError("Ambiguous references cannot observe the desktop"))
    monkeypatch.setattr(default_registry, "execute", execute)
    result = CognitiveCore().process_turn(phrase, SessionContext())
    assert "Which desktop detail" in result.response
    assert result.effects.local_only and result.model_request is None
    execute.assert_not_called()
