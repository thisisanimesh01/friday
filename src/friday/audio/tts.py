"""Production Hannah speech through the authorized voice route."""

import logging
import os
import re
import threading

import numpy as np

from friday.audio.engines.groq_orpheus import MAX_INPUT_CHARS, segment_text

try:
    import sounddevice as sd
except (ImportError, OSError):
    sd = None

logger = logging.getLogger(__name__)


def prepare_speech_text(text: str) -> str:
    """Clean markdown, code blocks, URLs, emojis, and excess whitespace for natural speech synthesis."""
    if not text:
        return ""

    # 1. Remove markdown code blocks ``` ... ```
    cleaned = re.sub(r"```[\s\S]*?```", " [code block omitted] ", text)

    # 2. Convert markdown links [label](url) -> label
    cleaned = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", cleaned)

    # 3. Remove inline code `...`
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)

    # 4. Replace remaining bare URLs with readable placeholder
    cleaned = re.sub(r"https?://\S+", "link", cleaned)

    # 5. Remove markdown headers, blockquotes, bold, italics, bullets
    cleaned = re.sub(r"^#{1,6}\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^\s*>\s?", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"[*_~]{1,3}", "", cleaned)
    cleaned = re.sub(r"^\s*[-*+]\s+", "", cleaned, flags=re.MULTILINE)

    # 6. Improve natural spoken cadence (em-dashes -> comma pause)
    cleaned = re.sub(r"\s*[—–]\s*|\s+--\s+", ", ", cleaned)

    # 7. Strip emoji / pictograph symbols so TTS never spells or stumbles on them
    cleaned = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]+", " ", cleaned)

    cleaned = re.sub(r"<\s*(?:(?:short|long)\s+)?pause\s*/?\s*>", "", cleaned, flags=re.I)

    # 8. Collapse excessive whitespace
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


class PCMPlayer:
    """Play prepared PCM without initializing a synthesis model."""

    def __init__(self, sample_rate: int = 24000):
        self.sample_rate = sample_rate
        self._playback_lock = threading.Lock()
        self._playback_generation = 0

    def play_samples(
        self,
        samples: np.ndarray,
        *,
        generation: int | None = None,
        cancelled: threading.Event | None = None,
        on_audio_start=None,
    ) -> bool:
        """Play a prepared waveform, unless this response has been cancelled."""
        if sd is None:
            logger.error("PCM playback failed: sounddevice is not available.")
            return False

        if samples is None:
            logger.error("PCM playback refused: no waveform was provided.")
            return False
        try:
            samples = np.asarray(samples)
        except Exception as e:
            logger.error("PCM playback failed: invalid waveform (%s: %s)",
                         type(e).__name__, e)
            return False
        if samples.size == 0 or not np.isfinite(samples).all() or not samples.any():
            logger.error("PCM playback refused: empty or silent waveform.")
            return False

        try:
            with self._playback_lock:
                if (generation is not None and generation != self._playback_generation) or (
                    cancelled is not None and cancelled.is_set()
                ):
                    return False
                generation = self._playback_generation
                sd.stop()
                sd.play(samples, samplerate=self.sample_rate)
                stream = sd.get_stream()
            if stream is not None and stream.active and on_audio_start is not None:
                on_audio_start()
            while stream is not None and stream.active:
                sd.sleep(20)
            with self._playback_lock:
                return generation == self._playback_generation
        except Exception as e:
            logger.error("Audio playback error: %s", e)
            return False

    def stop(self) -> None:
        """Immediately interrupt active playback."""
        with self._playback_lock:
            self._playback_generation += 1
            if sd is not None:
                try:
                    sd.stop()
                except Exception:
                    pass


class TTSEngine:
    """Production English speech through the authorized Hannah route."""

    voice = "hannah"
    engine_type = "hannah"

    def __init__(
        self,
        voice: str | None = None,
        rate: int | None = None,
        engine_type: str | None = None,
        *,
        hannah_acceptance: bool = False,
        hannah_follow_up: bool = False,
    ):
        from friday.audio.hannah import production_engine

        self.configured_voice = voice or os.getenv("TTS_VOICE") or os.getenv("FRIDAY_TTS_VOICE")
        self.rate = rate
        self.hannah_diagnostic: dict = {}
        self._hannah_lock = threading.Lock()
        self._playback_cancelled = threading.Event()
        self.hannah_engine = production_engine(acceptance=hannah_acceptance, follow_up=hannah_follow_up)
        self._hannah_player = PCMPlayer() if self.hannah_engine is not None else None

    def warm_up(self) -> bool:
        return False

    def is_available(self) -> bool:
        from friday.runtime_mode import get_connectivity_status

        return (
            self.hannah_engine is not None
            and get_connectivity_status() not in {"blocked", "unavailable"}
            and self.hannah_engine.is_available()
        )

    def select_voice_for_text(self, text: str) -> str:
        return self.voice

    def supports_stream_audio(self) -> bool:
        return False

    def speak(self, text: str, voice: str | None = None, rate: int | None = None) -> bool:
        cleaned = prepare_speech_text(text)
        if not cleaned or self._playback_cancelled.is_set():
            return False
        if len(cleaned) > MAX_INPUT_CHARS:
            # Complete response longer than the engine input limit: the engine
            # rejects any single call above MAX_INPUT_CHARS, so send the
            # bounded, ordered segments instead of dropping the whole
            # response. Each segment is synthesized and played in order;
            # no artificial delay is inserted between segments.
            segments = segment_text(cleaned)
            if not segments:
                return False
            for segment in segments:
                if self._playback_cancelled.is_set():
                    return False
                audio = self.synthesize_hannah(segment)
                if audio is None:
                    return False
                if self._playback_cancelled.is_set():
                    return False
                if not self.play_segment(audio[1], self._playback_cancelled):
                    self.hannah_diagnostic["category"] = "playback_failure"
                    return False
            return True
        audio = self.synthesize_hannah(cleaned)
        if audio is None:
            return False
        if self._playback_cancelled.is_set():
            return False
        if not self.play_segment(audio[1], self._playback_cancelled):
            self.hannah_diagnostic["category"] = "playback_failure"
            return False
        return True

    def synthesize_segment(self, text: str, *, voice: str | None = None, rate: int | None = None) -> np.ndarray | None:
        cleaned = prepare_speech_text(text)
        audio = self.synthesize_hannah(cleaned) if cleaned else None
        return audio[1] if audio is not None else None

    def speak_multilingual(self, text: str, response_lang=None, **options) -> bool:
        if response_lang is not None and getattr(response_lang, "value", response_lang) != "en":
            return False
        return self.speak(text)

    def synthesize_hannah(self, text: str) -> tuple[bytes, np.ndarray] | None:
        """Synthesize English and validate the complete PCM WAV before playback."""
        from friday.audio.hannah_wav import decode_wav, normalize_groq_streaming_wav
        from friday.audio.multilingual import detect_response_language
        from friday.runtime_mode import get_connectivity_status, get_mode, is_strict_offline

        self.hannah_diagnostic = {"category": "runtime_restricted", "request_reserved": False}
        if get_mode() != "online" or is_strict_offline():
            return None
        if get_connectivity_status() == "unavailable":
            self.hannah_diagnostic["category"] = "network_unavailable"
            return None
        engine = self.hannah_engine
        if engine is None:
            self.hannah_diagnostic["category"] = "missing_scoped_authorization"
            logger.warning("Hannah requires online mode, cloud TTS consent, and free-tier confirmation.")
            return None
        if (detect_response_language(text).value != "en"
                or any(ch.isalpha() and not ch.isascii() for ch in text)):
            self.hannah_diagnostic["category"] = "unsupported_language"
            return None
        with self._hannah_lock:
            if engine.last_error_permanent:
                self.hannah_diagnostic["category"] = "provider_halted"
                return None
            data = engine.synthesize(text)
            report = engine.last_cancellation
            metadata = dict(engine.response_metadata)
            if engine.last_error_code is not None:
                metadata["provider_error_code"] = engine.last_error_code.value
        category = {
            "consent_required": "missing_consent",
            "client_preparation_failed": "sdk_initialization_failure",
            "outbound_denied:provider_not_authorized:groq": "missing_scoped_authorization",
            "outbound_denied:provider_not_zero_cost_eligible:groq": "zero_cost_eligibility_denied",
        }.get(report.note, report.note)
        self.hannah_diagnostic = {
            "category": category,
            "request_reserved": report.counted,
            "latency_ms": round(report.latency_ms, 2) if report.latency_ms is not None else None,
            **metadata,
        }
        if data is None:
            return None
        data = normalize_groq_streaming_wav(data, self.hannah_diagnostic)
        category, samples = decode_wav(data, self.hannah_diagnostic)
        self.hannah_diagnostic["category"] = category
        return (data, samples) if samples is not None else None

    def play_segment(self, samples: np.ndarray, cancelled: threading.Event) -> bool:
        """Play a prepared segment without changing the selected voice."""
        engine = self._hannah_player
        if engine is None or cancelled.is_set() or self._playback_cancelled.is_set():
            return False
        submit = getattr(self, "on_audio_submit", None)
        if submit is not None:
            submit()
        reference = getattr(self, "on_playback_reference", None)
        finished = getattr(self, "on_playback_finished", None)

        def started():
            callback = getattr(self, "on_audio_start", None)
            if callback is not None:
                callback()
            if reference is not None:
                reference(samples, engine.sample_rate)

        try:
            native_session = getattr(self, "native_voice_session", None)
            if native_session is not None:
                if not native_session.active:
                    return False
                return native_session.play_samples(
                    samples,
                    engine.sample_rate,
                    cancelled=cancelled,
                    on_audio_start=started,
                )
            return engine.play_samples(samples, cancelled=cancelled, on_audio_start=started)
        finally:
            if finished is not None:
                finished()

    def stop(self) -> None:
        self._playback_cancelled.set()
        native_session = getattr(self, "native_voice_session", None)
        if native_session is not None and getattr(native_session, "active", False):
            native_session.cancel()
        if self.hannah_engine is not None:
            self.hannah_engine.stop()
        if self._hannah_player is not None:
            self._hannah_player.stop()
