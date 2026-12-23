"""Regression coverage with synthetic responses and no external requests."""

from types import SimpleNamespace

import pytest


@pytest.mark.parametrize("language", ["hi", "Hindi", "hindi", "auto"])
def test_devanagari_transcript_passes_cli_filter(language):
    from friday.app import is_unsupported_transcription

    assert not is_unsupported_transcription("आज मुझे क्या पढ़ना चाहिए?", language)
    assert is_unsupported_transcription("你好", "zh")


@pytest.mark.parametrize("followup", [
    "Give me two examples of that in short.",
    "अब इसे आसान भाषा में समझाओ।",
    "Isko thoda simple way mein explain karo.",
    "How is it different from Python?",
    "Which language did I just mention?",
])
def test_multilingual_followup_keeps_previous_exchange(followup):
    from friday.cognition.contextual_interpretation import (
        is_conversational_followup,
        select_context,
    )

    history = [("Explain machine learning.", "A model learns patterns from examples.")]
    assert is_conversational_followup(followup)
    assert select_context(followup, history) == history


@pytest.mark.parametrize("partial", [False, True])
def test_groq_empty_or_interrupted_stream(monkeypatch, partial):
    from friday import brain
    from friday.privacy import (
        authorize_cloud_operation,
        authorize_provider,
        verify_zero_cost_eligibility,
    )

    for provider in ("groq", "gemini"):
        authorize_provider(provider)
        authorize_cloud_operation(provider, "inference")
        verify_zero_cost_eligibility(provider)

    def chunks():
        yield SimpleNamespace(choices=[])
        if partial:
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="Hello"))])
            raise RuntimeError("simulated connection loss")

    def complete(**kwargs):
        assert "machine learning" in kwargs["messages"][-1]["content"]
        return chunks()

    def gemini(*args, **kwargs):
        assert not partial
        assert "machine learning" in kwargs["json"]["contents"][0]["parts"][0]["text"]
        return SimpleNamespace(json=lambda: {
            "candidates": [{"content": {"parts": [{"text": "Hello from Gemini"}]}}]
        })

    monkeypatch.setattr(brain, "cloud_fallback_allowed", lambda: True)
    monkeypatch.setattr(brain, "LLM_PROVIDER", "auto")
    monkeypatch.setattr(brain, "GEMINI_API_KEY", "dummy")
    monkeypatch.setattr(brain, "client", SimpleNamespace(chat=SimpleNamespace(
        completions=SimpleNamespace(create=complete)
    )))
    monkeypatch.setattr(brain.requests, "post", gemini)
    result = list(brain._ask_cloud_stream("Hello", "Persona", messages=[
        {"role": "system", "content": "Persona"},
        {"role": "user", "content": "Earlier topic: machine learning"},
    ]))
    if partial:
        assert result == ["Hello", "\n[Response interrupted by the language model.]"]
        assert brain.get_last_llm_provider() == "groq"
    else:
        assert result == ["Hello from Gemini"]
        assert brain.get_last_llm_provider() == "gemini"


def test_cli_diagnostics_and_no_memory_keep_followup(monkeypatch, capsys):
    from friday import app, runtime_mode
    from friday.cli import main
    from friday.diagnostics import disable_diagnostics

    turns = iter(["Explain machine learning.", "Give me two examples of that in short.", "exit"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(turns))
    monkeypatch.setattr(runtime_mode, "start_connectivity_monitor", lambda: None)
    monkeypatch.setattr(runtime_mode, "connectivity_snapshot", lambda: {})
    monkeypatch.setattr(app, "load_plugins", lambda: None)
    monkeypatch.setattr(app, "store_memory", lambda *args: pytest.fail("persistent memory used"))
    monkeypatch.setenv("FRIDAY_MODE", "offline")
    from friday.memory import memory_manager

    monkeypatch.setattr(memory_manager, "_memory_enabled", memory_manager.is_memory_enabled())
    monkeypatch.setenv("FRIDAY_MEMORY_ENABLED", "true")

    def stream(prompt, **kwargs):
        if "examples" in prompt:
            assert "learns patterns" in kwargs["local_context"]
            yield "Spam filtering and recommendation systems."
        else:
            yield "A model learns patterns from examples."

    monkeypatch.setattr(app, "ask_friday_stream", stream)
    try:
        assert main(["--diagnostics", "--no-memory"]) == 0
        assert "Spam filtering and recommendation systems." in capsys.readouterr().out
    finally:
        disable_diagnostics()


@pytest.mark.parametrize(("hint", "text", "detected"), [
    ("en", "Hello Friday", "english"),
    ("hi", "फ्राइडे, तुम कैसी हो?", "hindi"),
    ("auto", "Mujhe Python aur Java ka difference samjhao.", "hindi"),
])
def test_groq_transcription_payload(monkeypatch, hint, text, detected):
    from friday.audio import stt
    from friday.network.gateway import NetworkGateway

    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("CLOUD_STT_AUTHORIZED", "true")
    monkeypatch.setattr("friday.outbound.is_offline_mode", lambda: False)
    monkeypatch.setattr("friday.outbound.is_private_mode", lambda: False)
    monkeypatch.setattr("friday.outbound.external_network_available", lambda: True)
    _gw = NetworkGateway(allowed_domains=("api.groq.com",), allow_private_ips_for_tests=True)
    monkeypatch.setattr("friday.outbound.get_network_gateway", lambda: _gw)

    def post(url, **kwargs):
        assert url.endswith("/audio/transcriptions")
        fields = kwargs["files"]
        assert fields["model"] == (None, "whisper-large-v3")
        assert fields["response_format"] == (None, "verbose_json")
        assert fields.get("language") == (None if hint == "auto" else (None, hint))
        assert fields["file"][1].startswith(b"RIFF")
        return SimpleNamespace(status_code=200, json=lambda: {"text": text, "language": detected})

    monkeypatch.setattr(stt.requests, "post", post)
    from friday.privacy import (
        authorize_cloud_operation,
        authorize_provider,
        verify_zero_cost_eligibility,
    )

    authorize_provider("groq")
    authorize_cloud_operation("groq", "stt")
    verify_zero_cost_eligibility("groq")
    engine = stt.GroqSTTEngine(api_key="dummy", model="whisper-large-v3")
    result = engine.transcribe_pcm16(b"\x01\x00" * 16000, language_hint=hint)
    assert (result.text, result.language, result.error) == (text, detected, None)
    assert result.code_switched is (hint == "auto")


@pytest.mark.parametrize(("text", "language"), [
    ("**Hello**, Friday.", "en-IN"),
    ("तुम कैसी हो?", "hi-IN"),
    ("Mujhe Python aur Java ka difference samjhao.", "hi-IN"),
    ("आज आपका क्या plan है?", "hi-IN"),
])
def test_simran_stream_segment_matches_audition(monkeypatch, text, language):
    import json

    from friday.audio.engines.neural import SarvamTTSEngine
    from friday.audio.tts import LegacyTTSEngine
    from friday.network.gateway import NetworkGateway
    from friday.privacy import (
        authorize_cloud_operation,
        authorize_provider,
        verify_zero_cost_eligibility,
    )

    authorize_provider("sarvam")
    authorize_cloud_operation("sarvam", "tts")
    verify_zero_cost_eligibility("sarvam")

    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "false")
    tts = LegacyTTSEngine.__new__(LegacyTTSEngine)
    tts.engine_type = "sarvam"
    tts.sarvam_engine = SarvamTTSEngine(api_key="dummy")
    payloads = []

    class SyntheticSession:
        def request(self, **kwargs):
            assert kwargs["url"] == SarvamTTSEngine.API_URL
            assert kwargs["allow_redirects"] is False
            payloads.append(json.loads(kwargs["data"]))
            return SimpleNamespace(
                status_code=200, is_redirect=False, headers={},
                iter_content=lambda **_: iter([b'{"audios":[]}']),
                close=lambda: None,
            )

        def close(self):
            pass

    gateway = NetworkGateway(allow_private_ips_for_tests=True)
    monkeypatch.setattr("friday.network.gateway.get_network_gateway", lambda: gateway)
    monkeypatch.setattr("requests.Session", SyntheticSession)
    assert tts.synthesize_segment(text) is None
    assert not payloads
    monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "true")
    assert tts.supports_stream_audio()
    tts.synthesize_segment(text)
    assert payloads == [{
        "text": (
            "मुझे Python और Java का difference समझाओ."
            if text.startswith("Mujhe") else text.replace("*", "")
        ),
        "language_code": language,
        "model": "bulbul:v4-flash",
        "speaker": "simran_enhi_customer",
        "pace": 1.0,
        "pitch": 0.0,
        "loudness": 1.0,
    }]


def test_conversation_test_cli_never_dispatches_desktop_or_plugins(monkeypatch, capsys):
    from friday import app, runtime_mode
    from friday.audio import devices
    from friday.cli import main

    def forbidden(*args, **kwargs):
        pytest.fail("conversation test touched a desktop or persistent-memory adapter")

    for name in ("route_macos_intent", "execute_command", "load_plugins", "handle_plugin",
                 "store_memory", "answer_calendar_question"):
        monkeypatch.setattr(app, name, forbidden)
    monkeypatch.setattr(devices, "get_default_microphone", lambda: None)
    monkeypatch.setattr(runtime_mode, "start_connectivity_monitor", lambda: None)
    monkeypatch.setenv("FRIDAY_MODE", "offline")
    for name in ("STT_PROVIDER", "GROQ_STT_MODEL", "TTS_PROVIDER", "TTS_VOICE",
                 "FRIDAY_MEMORY_ENABLED"):
        monkeypatch.setenv(name, "")
    turns = iter(("open Safari", "Explain machine learning.", "exit"))
    monkeypatch.setattr("builtins.input", lambda prompt: next(turns))
    monkeypatch.setattr(app, "ask_friday_stream", lambda *args, **kwargs: iter(["Models learn."]))
    assert main(["--conversation-test"]) == 0
    output = capsys.readouterr().out
    assert "Desktop actions and persistent memory are disabled" in output
    assert "Models learn." in output
    assert "see you later" in output


def test_conversation_test_switches_between_keyboard_and_microphone(monkeypatch, capsys):
    from contextlib import contextmanager
    from io import StringIO

    from friday import app, runtime_mode
    from friday.audio import devices, stt
    from friday.cli import main

    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("ALLOW_CLOUD_FALLBACK", "true")
    monkeypatch.setenv("CLOUD_STT_AUTHORIZED", "true")
    monkeypatch.setenv("CLOUD_TTS_AUTHORIZED", "false")
    monkeypatch.setenv("GROQ_API", "dummy")
    for name in ("LLM_PROVIDER", "STT_PROVIDER", "GROQ_STT_MODEL", "TTS_PROVIDER", "TTS_VOICE",
                 "FRIDAY_MEMORY_ENABLED"):
        monkeypatch.setenv(name, "")
    connected = False
    captures = []

    def connectivity():
        return "connected" if connected else "unavailable"

    monkeypatch.setattr(runtime_mode, "get_connectivity_status", connectivity)
    monkeypatch.setattr(runtime_mode, "start_connectivity_monitor", lambda: None)
    monkeypatch.setattr(devices, "get_default_microphone", lambda: object())
    monkeypatch.setattr(app, "startup_connectivity_assessment", lambda: app.ConnectivityStatus.AVAILABLE)
    monkeypatch.setattr(stt, "make_stt_engine", lambda *args, **kwargs: SimpleNamespace(
        is_available=lambda: connected,
        transcribe_pcm16=lambda *args, **kwargs: pytest.fail("typed input reached transcription"),
    ))
    monkeypatch.setattr("sys.stdin", StringIO("Explain offline facts.\nExplain online facts.\nexit\n"))
    monkeypatch.setattr("select.select", lambda reads, *args: (reads, [], []))

    @contextmanager
    def capture(lifecycle, device, callback):
        assert connected
        captures.append(device)
        yield

    monkeypatch.setattr(app.AudioLifecycle, "capture", capture)

    def stream(prompt, **kwargs):
        nonlocal connected
        if not connected:
            assert not kwargs["allow_cloud"]
            yield "Offline response."
            connected = True
        else:
            assert kwargs["allow_cloud"]
            assert "offline facts" not in kwargs["local_context"]
            yield "Online response."

    monkeypatch.setattr(app, "ask_friday_stream", stream)
    assert main(["--conversation-test"]) == 0
    output = capsys.readouterr().out
    assert "Type your request" in output
    assert "Offline response." in output
    assert "Online response." in output
    assert len(captures) == 2


def test_spoken_study_plan_repair_stays_within_informational_intents():
    from friday.cognition.contextual_interpretation import repair_spoken_conversation

    assert repair_spoken_conversation("फ्राइडे, पढ़ाई का प्लान मना दो।") == (
        "फ्राइडे, पढ़ाई का प्लान बना दो।"
    )
    for text in ("study plan मना दो और भेज दो", "आज का payment मना दो",
                 "उसको study plan के लिए मना दो", "Friday study plan मत बना दो"):
        assert repair_spoken_conversation(text) == text


def test_earlier_topic_context_survives_language_switch():
    from friday.app import _conversation_context

    history = [
        ("My favourite programming language for this session is Python.", "Understood."),
        ("What is photosynthesis?", "Plants convert light into chemical energy."),
        ("Thanks", "You're welcome."),
    ]
    assert "Python" in _conversation_context("मैंने पहले कौन-सी language बताई थी?", history)
    assert "chemical energy" in _conversation_context("अब इसे आसान भाषा में समझाओ।", history)
    assert _conversation_context("New topic: explain gravity.", history) == ""


def test_simran_segments_start_with_short_complete_sentence_without_repeating_text():
    from friday.audio.speech_segmenter import SpeechSegmenter

    segmenter = SpeechSegmenter(first_min_chars=12)
    first = "ज़रूर, सर।"
    following = " पहले Python में एक छोटा example देखते हैं।"
    # A brief acknowledgement alone shouldn't trigger an isolated clip.
    assert segmenter.add_chunk(first) == []
    assert segmenter.add_chunk(following) == [first + following]
    assert segmenter.add_chunk("Good morning, Sir.") == []
    assert segmenter.flush() == ["Good morning, Sir."]
    assert segmenter.add_chunk("Good morning, Sir.") == ["Good morning, Sir."]


def test_study_plan_reaches_model_in_conversation_test(monkeypatch):
    from friday.cognition.contextual_interpretation import repair_spoken_conversation
    from friday.cognition.contracts import SessionContext, TurnKind
    from friday.cognition.core import CognitiveCore

    monkeypatch.setenv("FRIDAY_MODE", "offline")
    utterance = repair_spoken_conversation("फ्राइडे, पढ़ाई का प्लान मना दो।")
    outcome = CognitiveCore().process_turn(utterance, SessionContext(), conversation_test=True)
    assert outcome.kind == TurnKind.MODEL
    assert "पढ़ाई का प्लान बना दो" in outcome.model_request.prompt


def test_simran_long_response_drains_ordered_playback_before_next_turn(monkeypatch):
    import numpy as np

    from friday.audio.streaming_tts import StreamingTTSCoordinator
    from friday.audio.tts import LegacyTTSEngine

    engine = LegacyTTSEngine.__new__(LegacyTTSEngine)
    engine.engine_type = "sarvam"
    engine.stop = lambda: None
    played = []
    synthesized = []
    sentences = [
        "Of course, Sir.",
        "पहले एक छोटा Python example देखते हैं।",
        "Next we will inspect the output and explain each part.",
    ]

    def synthesize(text):
        synthesized.append(text)
        return np.array([len(synthesized)], dtype=np.float32)

    def play(samples, cancelled):
        assert not cancelled.is_set()
        played.append(int(samples[0]))
        return True

    monkeypatch.setattr(engine, "synthesize_segment", synthesize)
    monkeypatch.setattr(engine, "play_segment", play)
    coordinator = StreamingTTSCoordinator(tts_engine=engine)
    text = "".join(coordinator.stream_and_speak(iter(sentence + " " for sentence in sentences)))
    assert text.strip() == " ".join(sentences)
    assert synthesized == sentences
    assert played == [1, 2, 3]
    assert not coordinator.output_failed


def test_sarvam_skips_input_without_letters_or_numbers(monkeypatch):
    from friday.audio.engines.neural import SarvamTTSEngine

    def unexpected_request(*args, **kwargs):
        pytest.fail("Sarvam must not receive input without letters or numbers")

    monkeypatch.setattr("requests.post", unexpected_request)
    engine = SarvamTTSEngine(api_key="dummy")
    for text in ("", " \t ", "...", "… ।!?"):
        assert engine.synthesize(text) is None


def test_diagnostics_reports_offline_fallback_and_online_recovery(monkeypatch):
    from friday import diagnostics

    monkeypatch.setattr(diagnostics, "get_mode", lambda: "online")
    collector = diagnostics.DiagnosticsCollector()
    for connected, effective in ((False, "offline"), (True, "online")):
        monkeypatch.setattr(
            diagnostics, "connectivity_snapshot",
            lambda: {"internet": connected, "provider": connected},
        )
        snapshot = collector.collect_snapshot(
            llm_strategy="CLOUD" if connected else "LOCAL_OLLAMA",
            actual_llm_provider="groq" if connected else "ollama",
        )
        output = collector.format_snapshot(snapshot)
        assert "Configured Mode:    online" in output
        assert f"Effective Mode:     {effective}" in output


@pytest.mark.parametrize("synchronized", [False, True])
def test_empty_sarvam_segment_keeps_text_and_plays_other_segments_once(monkeypatch, synchronized):
    import numpy as np

    from friday.audio.streaming_tts import StreamingTTSCoordinator
    from friday.audio.tts import LegacyTTSEngine

    engine = LegacyTTSEngine.__new__(LegacyTTSEngine)
    engine.engine_type = "sarvam"
    engine.supports_stream_audio = lambda: True
    attempted = []
    played = []

    def synthesize(text):
        attempted.append(text)
        return np.array([], dtype=np.float32) if text.startswith("Second") else np.array([len(text)])

    engine.synthesize_segment = synthesize
    engine.play_segment = lambda samples, cancellation: played.append(int(samples[0])) or True
    engine.stop = lambda: None
    coordinator = StreamingTTSCoordinator(tts_engine=engine, min_segment_chars=12)
    segments = ["First sentence.", "Second misses audio.", "Third is still played."]
    response = " ".join(segments)
    if synchronized:
        output = list(coordinator.stream_and_speak_synchronized([response]))
    else:
        output = list(coordinator.stream_and_speak([response]))
    assert "".join(output) == response
    assert attempted == segments
    assert played == [len(segments[0]), len(segments[2])]
    assert coordinator.output_error == "segment synthesis returned no audio"
