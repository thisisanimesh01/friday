"""FRIDAY H.4 — Unified multilingual speech lifecycle (one turn, no playback).

Integrates the existing components through the real runtime:

    speech input -> Whisper STT -> CognitiveCore -> authorized response ->
    language-aware Kokoro synthesis -> raw audio (caller plays)

Design constraints honoured here:
  * One conversational response per turn; one resident model per session
    (the shared residency manager is untouched).
  * Recognition language (STT) is resolved separately from response language.
  * Low-confidence / partial transcriptions never reach the core, so they can
    never authorize a consequential action.
  * The microphone is never opened and audio is never played; the caller owns
    playback. Generated audio / playback echo can never authorize actions
    because authorization happens on the transcript before synthesis.
  * Lazy engine init, shared engines, bounded work, honest text fallback.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from friday.audio.multilingual import (
    MultilingualTTS,
    detect_response_language,
    resolve_stt_language,
)
from friday.cognition import SessionContext, TurnKind

logger = logging.getLogger(__name__)


@dataclass
class SpeechTurnResult:
    """Outcome of one speech turn (audio is synthesized, never played)."""

    ok: bool
    reason: str = ""
    transcript: str = ""
    stt_language: str = "auto"
    stt_confidence: float | None = None
    response_text: str = ""
    response_language: str = "en"
    kind: str = ""
    audio: Optional[np.ndarray] = None
    audio_available: bool = False
    used_text_fallback: bool = False
    stt_ms: float = 0.0
    llm_ms: float = 0.0
    tts_ms: float = 0.0
    ttft_ms: Optional[float] = None
    rtf: Optional[float] = None
    sample_rate: int = 24000
    model_calls: int = 0
    pending: dict = field(default_factory=dict)


def _apply_effects(session: SessionContext, fx) -> None:
    """Mirror the app entry point's effect application + history recording."""
    session.calculation = fx.calculation
    if fx.set_pending is not None:
        session.pending_action = fx.set_pending
    if fx.clear_pending:
        session.pending_action = None
    if fx.clear_history:
        session.conversation_history = []
    if fx.clear_last_input:
        session.last_input = None
    elif fx.last_input is not None:
        session.last_input = fx.last_input


def _record(session: SessionContext, question: str, answer: str) -> None:
    if not answer:
        return
    session.conversation_history.append((question, answer))
    del session.conversation_history[:-6]


class MultilingualSpeechPipeline:
    """One-turn multilingual speech pipeline reusing the shared engines."""

    def __init__(
        self,
        core=None,
        stt_engine=None,
        tts: Optional[MultilingualTTS] = None,
        *,
        low_confidence_threshold: float = 0.5,
        uncertain_threshold: float = 0.7,
    ):
        self._core = core
        self._stt = stt_engine
        self._tts = tts
        self.low_confidence_threshold = float(low_confidence_threshold)
        # Above the low-confidence floor but still uncertain: an action-like
        # transcript is clarified, never dispatched (H.5 §7).
        self.uncertain_threshold = float(uncertain_threshold)

    @property
    def core(self):
        if self._core is None:
            from friday.cognition import get_core

            self._core = get_core()
        return self._core

    @property
    def stt(self):
        if self._stt is None:
            from friday.audio.stt import WhisperEngine

            self._stt = WhisperEngine()
        return self._stt

    @property
    def tts(self) -> MultilingualTTS:
        if self._tts is None:
            self._tts = MultilingualTTS()
        return self._tts

    def process(
        self,
        pcm16: bytes,
        sample_rate: int = 16000,
        session: Optional[SessionContext] = None,
        *,
        response_language=None,
    ) -> SpeechTurnResult:
        """Run one speech turn. Never opens the mic or plays audio."""
        from friday.audio.stt import (
            GroqSTTEngine,
            is_incomplete_transcription,
            is_unsupported_transcription,
        )
        from friday.macos.desktop_context import DesktopSession
        from friday.macos.router import (
            classify_context_query,
            classify_ocr_intent,
            classify_screenshot_intent,
            is_screenshot_confirmation_attempt,
        )

        own_session = session is None
        session = session or SessionContext(conversation_history=[])

        # 1. STT (recognition language resolved separately from response language).
        stt_hint = resolve_stt_language()
        t0 = time.perf_counter()
        if isinstance(self.stt, GroqSTTEngine) and (session.pending_action or {}).get("type") == "screen_capture":
            return SpeechTurnResult(ok=False, reason="local_confirmation_required",
                                    response_text="Type yes followed by the on-screen code, or cancel.")
        try:
            tr = self.stt.transcribe_pcm16(pcm16, sample_rate, language_hint=stt_hint)
        except Exception as exc:  # noqa: BLE001 - STT must fail soft
            logger.debug("STT failed: %s", type(exc).__name__)
            return SpeechTurnResult(ok=False, reason="stt_error", stt_language=stt_hint)
        stt_ms = (time.perf_counter() - t0) * 1000.0
        transcript = (tr.text or "").strip()

        if not transcript:
            return SpeechTurnResult(ok=False, reason="no_speech", stt_language=stt_hint,
                                    stt_ms=stt_ms)
        raw = (getattr(tr, "raw_text", None) or transcript).strip()
        pending_capture = (session.pending_action or {}).get("type") == "screen_capture"
        capture_code = pending_capture or is_screenshot_confirmation_attempt(raw)
        # Low-confidence / partial transcripts never reach the core (no dispatch).
        confidence = tr.confidence
        if confidence is not None and not self.low_confidence_threshold <= confidence <= 1:
            return SpeechTurnResult(
                ok=False, reason="low_confidence", transcript="" if capture_code else transcript,
                stt_language=tr.language, stt_confidence=tr.confidence,
                response_text="Sorry, I didn't catch that clearly. Could you repeat?",
                response_language="en", stt_ms=stt_ms,
            )
        # Uncertain but above the floor: an action-like transcript is clarified
        # rather than risking an unrelated explanation or a wrong dispatch (H.5
        # §7). The original transcript is never used to authorize anything here.
        from friday.authorization_guard import mentions_action

        # Only inspect the raw wording here when it can affect recognition
        # recovery or transcript selection. Core always checks the final input.
        desktop_query = screenshot = None
        ocr_request = False
        if raw != transcript or confidence is None or confidence < self.uncertain_threshold:
            desktop_query = classify_context_query(raw)
            screenshot = classify_screenshot_intent(raw)
            ocr_request = classify_ocr_intent(raw) is not None
        needs_capture_score = capture_code or screenshot == "review"
        if (
            not getattr(tr, "is_final", True)
            or getattr(tr, "needs_clarification", False)
            or getattr(tr, "error", None)
            or is_incomplete_transcription(transcript)
            or is_unsupported_transcription(transcript, tr.language)
            or (needs_capture_score and confidence is None)
            or (confidence is not None and confidence < self.uncertain_threshold
                and (desktop_query or screenshot or ocr_request or capture_code or mentions_action(raw)))
        ):
            return SpeechTurnResult(
                ok=False, reason="uncertain", transcript="" if capture_code else transcript,
                stt_language=tr.language, stt_confidence=tr.confidence,
                response_text="I'm not fully sure I heard that correctly. "
                              "Could you confirm what you'd like me to do?",
                response_language="en", stt_ms=stt_ms,
            )

        # 2. CognitiveCore (authorization happens here, on the transcript).
        t0 = time.perf_counter()
        visual_request = desktop_query or screenshot or ocr_request
        if raw != transcript and not visual_request and (
            classify_context_query(transcript) or classify_screenshot_intent(transcript)
            or classify_ocr_intent(transcript) is not None
        ):
            return SpeechTurnResult(ok=False, reason="uncertain",
                                    response_text="Could you repeat the full request?")
        # Like the typed loop, own an empty session handle. Construction
        # opens no observer. Only a scoped core query can request an observation.
        if session.desktop_session is None:
            session.desktop_session = DesktopSession()
        session.input_source = "voice"
        prior_origin = session.user_initiated
        session.user_initiated = not (visual_request or capture_code) and (
            confidence is None or confidence >= self.uncertain_threshold
        )
        try:
            outcome = self.core.process_turn(raw if visual_request or capture_code else transcript, session)
        finally:
            session.user_initiated = prior_origin
            if own_session and session.desktop_session is not None:
                session.desktop_session.close()
        _apply_effects(session, outcome.effects)
        session.previous_verification = outcome.verification
        model_calls = 0
        ttft = None
        if outcome.kind == TurnKind.MODEL and outcome.model_request is not None:
            model_calls = 1
            from friday.brain import ask_friday_stream
            from friday.cognition.contracts import ModelStrategy
            from friday.model_residency import get_residency_manager
            from friday.runtime_mode import cloud_fallback_allowed

            chunks: list[str] = []
            cloud = (session.mode in {"online", "hybrid"} and outcome.model_request.strategy == ModelStrategy.CLOUD
                     and cloud_fallback_allowed())
            gen = ask_friday_stream(
                outcome.model_request.prompt,
                # This adapter has no separate cloud-safe history.
                local_context="" if cloud else outcome.model_request.local_context,
                prefer_cloud=cloud,
                allow_cloud=cloud,
                model=get_residency_manager().resident_model,
                language=outcome.model_request.language,
            )
            from friday.conversation.truthfulness import grounded_stream

            for piece in grounded_stream(gen, outcome.model_request.prompt):
                if piece and ttft is None:
                    ttft = (time.perf_counter() - t0) * 1000.0
                if piece:
                    chunks.append(piece)
            response_text = "".join(chunks).strip()
        else:
            response_text = outcome.response or ""
        llm_ms = (time.perf_counter() - t0) * 1000.0
        from friday.brain import PROVIDER_UNAVAILABLE

        if PROVIDER_UNAVAILABLE in response_text and outcome.kind == TurnKind.MODEL:
            from friday.cognition.verification import EvidenceState, Requirement, Verification

            session.previous_verification = Verification(Requirement.PROVIDER, EvidenceState.UNAVAILABLE)
        elif not outcome.effects.local_only and outcome.effects.retain_response:
            _record(session, transcript, response_text)
        speech_text = outcome.effects.public_speech if outcome.effects.local_only else response_text

        # 3. Language-aware synthesis (response language separate from STT).
        if response_language is None:
            response_language = detect_response_language(
                transcript, session.conversation_history
            )
        t0 = time.perf_counter()
        audio = None
        used_fallback = True
        try:
            if speech_text:
                audio = self.tts.synthesize(speech_text, response_language)
            used_fallback = audio is None
        except Exception as exc:  # noqa: BLE001
            logger.debug("TTS failed: %s", type(exc).__name__)
            audio = None
            used_fallback = True
        tts_ms = (time.perf_counter() - t0) * 1000.0
        rtf = None
        if audio is not None and len(audio):
            dur = len(audio) / 24000.0
            rtf = round(tts_ms / 1000.0 / dur, 3) if dur > 0 else None

        return SpeechTurnResult(
            ok=True, transcript="" if capture_code else transcript, stt_language=tr.language,
            stt_confidence=tr.confidence, response_text=response_text,
            response_language=getattr(response_language, "value", str(response_language)),
            kind=outcome.kind.value, audio=audio, audio_available=audio is not None,
            used_text_fallback=used_fallback, stt_ms=round(stt_ms, 1),
            llm_ms=round(llm_ms, 1), tts_ms=round(tts_ms, 1), ttft_ms=ttft,
            rtf=rtf, model_calls=model_calls,
            pending={} if (session.pending_action or {}).get("type") == "screen_capture" else session.pending_action or {},
        )
