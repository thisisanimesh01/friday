import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock

from friday.audio.speech_segmenter import SpeechSegmenter
from friday.audio.streaming_tts import StreamingTTSCoordinator
from friday.audio.stt import WhisperEngine
from friday.audio.vad import SpeechEndpointDetector


def test_first_sentence_plays_before_provider_finishes_and_queue_preserves_order():
    started = threading.Event()
    heard = []

    def speak(text):
        heard.append(text)
        started.set()
        return True

    def tokens():
        yield "This is the first sentence. "
        assert started.wait(2)
        yield "Second sentence finishes here. Third one follows. Fourth one also follows."

    tts = Mock(speak=Mock(side_effect=speak))
    coordinator = StreamingTTSCoordinator(tts_engine=tts, min_segment_chars=5, max_queue_size=1)
    text = "".join(coordinator.stream_and_speak(tokens()))
    assert text.startswith("This is the first sentence.")
    assert heard == [
        "This is the first sentence.",
        "Second sentence finishes here.",
        "Third one follows.",
        "Fourth one also follows.",
    ]
    assert not coordinator._worker_thread.is_alive()


def test_closing_stream_stops_playback_and_closes_token_source():
    started = threading.Event()
    stopped = threading.Event()
    closed = threading.Event()

    def speak(_text):
        started.set()
        assert stopped.wait(2)
        return False

    def tokens():
        try:
            yield "First segment will start. "
            yield "This segment is not played."
        finally:
            closed.set()

    tts = Mock(speak=Mock(side_effect=speak), stop=Mock(side_effect=stopped.set))
    coordinator = StreamingTTSCoordinator(tts_engine=tts, min_segment_chars=5)
    stream = coordinator.stream_and_speak(tokens())
    assert next(stream).startswith("First segment")
    assert next(stream).startswith("This segment")
    assert started.wait(2)
    stream.close()
    assert closed.is_set()
    assert stopped.is_set()
    assert not coordinator._worker_thread.is_alive()
    tts.speak.assert_called_once_with("First segment will start.")


def test_vad_bounds_continuous_voice_and_resets_between_utterances():
    detector = SpeechEndpointDetector(
        min_speech_duration_ms=40, speech_end_silence_ms=100, max_recording_s=0.1,
    )
    speech = b"\x50\x20" * 320
    silence = b"\x00\x00" * 320
    assert [detector.process_chunk(speech) for _ in range(5)] == [(True, False)] * 4 + [(False, True)]
    assert detector.process_chunk(silence) == (False, False)
    assert detector.process_chunk(speech) == (True, False)
    assert detector.process_chunk(speech) == (True, False)
    assert [detector.process_chunk(silence) for _ in range(3)][-1] == (False, True)










def test_whisper_missing_local_model_does_not_retry_with_download(monkeypatch):
    load = Mock(side_effect=FileNotFoundError)
    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=load))
    engine = WhisperEngine(binary_path="/not/a/real/binary")
    response = engine.transcribe_pcm16(b"\x50\x20" * 320)
    assert response.error
    load.assert_called_once()
    assert load.call_args.kwargs["local_files_only"] is True


def test_fifty_synthetic_voice_turns_keep_one_transcript_and_no_playback_worker(monkeypatch):
    phrases = ("What is the time?", "अभी समय क्या है?", "Friday, time kya hai?")
    expected = [phrases[i % len(phrases)] for i in range(50)]
    transcripts = iter(expected)
    model = Mock()

    def transcribe(data, **kwargs):
        assert len(data) == 1600
        return [SimpleNamespace(text=next(transcripts))], SimpleNamespace(language="hi")

    model.transcribe.side_effect = transcribe
    load = Mock(return_value=model)
    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=load))
    engine = WhisperEngine(binary_path="/not/a/real/binary")
    detector = SpeechEndpointDetector(min_speech_duration_ms=40, speech_end_silence_ms=60)
    playback = Mock(speak=Mock(return_value=True))
    coordinator = StreamingTTSCoordinator(tts_engine=playback, min_segment_chars=5)
    mic = [b"\x50\x20" * 320] * 2 + [b"\x00\x00" * 320] * 3
    actual = []
    for _ in range(50):
        frames = bytearray()
        for frame in mic:
            active, done = detector.process_chunk(frame)
            if active or done:
                frames.extend(frame)
            if done:
                text = engine.transcribe_pcm16(bytes(frames)).text
                actual.extend(coordinator.stream_and_speak([text]))
                assert not coordinator._worker_thread.is_alive()
    assert actual == expected
    assert playback.speak.call_count == 50
    assert model.transcribe.call_count == 50
    load.assert_called_once()


def test_speech_omits_code_split_across_chunks_and_keeps_decimals():
    segmenter = SpeechSegmenter(min_chars=5)
    tokens = ["Pi is 3.", "14 approximately. `", "``sh\n", "test code. ", "``", "` End here."]
    segments = [segment for token in tokens for segment in segmenter.add_chunk(token)]
    segments.extend(segmenter.flush())
    assert segments == ["Pi is 3.14 approximately.", "[code block omitted]  End here."]
