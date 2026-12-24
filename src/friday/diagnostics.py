"""FRIDAY Phase 4 — Runtime Diagnostics.

Provides optional, privacy-safe runtime diagnostics showing:
- Operating mode
- Selected LLM provider/model
- Selected STT provider/model
- Detected language
- STT success/failure category
- Selected TTS model/speaker
- Audio lifecycle state
- First-text and first-audio latency

Never exposes credentials, saves private transcripts, or retains microphone recordings.
"""

from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass, field
from typing import Optional

from friday.audio.lifecycle import AudioState
from friday.runtime_mode import (
    connectivity_snapshot,
    connectivity_state,
    get_mode,
)


@dataclass
class DiagnosticsSnapshot:
    """A single diagnostics snapshot for the current session."""

    # Operating mode
    operating_mode: str
    requested_mode: str
    effective_mode: str
    connectivity: dict

    # LLM
    llm_provider: str
    llm_model: str

    # STT
    stt_provider: str
    stt_model: str
    stt_language: str

    # TTS
    tts_provider: str
    tts_model: str
    tts_speaker: str

    # Optional fields with defaults
    transition_reason: Optional[str] = None
    configured_llm_provider: str = "auto"
    planned_llm_provider: str = "ollama"
    planned_tts_provider: str = "groq"
    planned_tts_speaker: str = "hannah"
    configured_stt_provider: str = "local"
    configured_tts_provider: str = "default"
    llm_status: str = "inactive"
    stt_status: str = "inactive"
    tts_status: str = "inactive"
    llm_strategy: Optional[str] = None
    requested_llm_strategy: Optional[str] = None
    llm_fallback_reason: Optional[str] = None
    streaming_metrics: dict[str, int | float] = field(default_factory=dict)
    last_stt_result: Optional[dict] = None
    tts_language_code: Optional[str] = None

    # Audio lifecycle
    audio_state: str = AudioState.IDLE.value
    streams_opened: int = 0
    streams_closed: int = 0
    recovery_count: int = 0

    # Cloud authorization and stream state
    cloud_auth_status: str = "unknown"
    mic_stream_active: bool = False
    playback_stream_active: bool = False

    # Microphone capture diagnostics
    capture_duration_ms: Optional[float] = None
    speech_duration_ms: Optional[float] = None
    silence_duration_ms: Optional[float] = None
    endpoint_reason: Optional[str] = None
    frames_captured: Optional[int] = None
    frames_speech: Optional[int] = None
    frames_silence: Optional[int] = None
    buffer_limit_reached: bool = False
    audio_encoding_duration_ms: Optional[float] = None
    stt_processing_duration_ms: Optional[float] = None

    # Latency (ms)
    first_text_latency_ms: Optional[float] = None
    first_audio_latency_ms: Optional[float] = None
    stage_times_ms: dict[str, float] = field(default_factory=dict)

    # Timestamp
    timestamp: float = field(default_factory=time.time)


class DiagnosticsCollector:
    """Collects and reports runtime diagnostics."""

    def __init__(self, enabled: bool = False):
        self.enabled = enabled
        self._first_text_time: Optional[float] = None
        self._first_audio_time: Optional[float] = None
        self._turn_start_time: Optional[float] = None
        self._stage_times: dict[str, float] = {}

    def enable(self) -> None:
        self.enabled = True

    def disable(self) -> None:
        self.enabled = False

    def mark_turn_start(self) -> None:
        """Mark the start of a new turn."""
        self._turn_start_time = time.perf_counter()
        self._first_text_time = None
        self._first_audio_time = None
        self._stage_times.clear()

    def mark_speech_end(self, trailing_silence: float) -> None:
        """Use measured VAD silence to estimate speech end, excluding idle time."""
        self.mark_turn_start()
        self._turn_start_time -= trailing_silence
        if self.enabled:
            self._stage_times["Estimated speech end"] = 0.0
            self.mark_stage("Endpoint detected")

    def mark_stage(self, stage: str) -> None:
        if self.enabled and self._turn_start_time is not None:
            self._stage_times.setdefault(stage, (time.perf_counter() - self._turn_start_time) * 1000)

    def mark_first_text(self) -> None:
        """Mark when first text chunk is emitted."""
        if self._turn_start_time is not None and self._first_text_time is None:
            self._first_text_time = time.perf_counter()

    def mark_first_audio(self) -> None:
        """Mark when first audio playback starts."""
        if self._turn_start_time is not None and self._first_audio_time is None:
            self._first_audio_time = time.perf_counter()

    def get_latencies(self) -> tuple[Optional[float], Optional[float]]:
        """Return (first_text_latency_ms, first_audio_latency_ms)."""
        text_latency = None
        audio_latency = None
        if self._turn_start_time is not None:
            if self._first_text_time is not None:
                text_latency = (self._first_text_time - self._turn_start_time) * 1000
            if self._first_audio_time is not None:
                audio_latency = (self._first_audio_time - self._turn_start_time) * 1000
        return text_latency, audio_latency

    def _model_for_strategy(self, strategy: str, mode: str) -> str:
        """Return the expected model name for a given strategy."""
        strategy = strategy.upper()
        if strategy == "CLOUD":
            # Cloud strategy prefers Groq
            if os.getenv("GROQ_API"):
                from friday.core.provider_selector import groq_model

                return groq_model()
            if os.getenv("GEMINI_API"):
                return "gemini-flash-latest"
            if os.getenv("DEEPSEEK_API"):
                return "deepseek-chat"
            return "unselected"
        if strategy == "LOCAL_OLLAMA":
            return os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
        if strategy in ("DETERMINISTIC", "LIMITATION"):
            return "N/A (no model call)"
        return os.getenv("OLLAMA_MODEL", "qwen2.5:3b")

    def _provider_for_strategy(self, strategy: str, mode: str) -> str:
        """Return the expected provider name for a given strategy."""
        strategy = strategy.upper()
        if strategy == "CLOUD":
            if os.getenv("GROQ_API"):
                return "groq"
            if os.getenv("GEMINI_API"):
                return "gemini"
            if os.getenv("DEEPSEEK_API"):
                return "deepseek"
            return "groq (preferred)"
        if strategy == "LOCAL_OLLAMA":
            return "ollama"
        if strategy == "DETERMINISTIC":
            return "deterministic (no model)"
        if strategy == "LIMITATION":
            return "limitation (no model)"
        return "unknown"

    def collect_snapshot(
        self,
        *,
        stt_engine=None,
        tts_engine=None,
        audio_input_requested: bool = False,
        audio_output_requested: bool = False,
        lifecycle=None,
        voice_router_decision=None,
        llm_strategy: Optional[str] = None,
        detected_language: Optional[str] = None,
        stt_result: Optional[dict] = None,
        actual_llm_provider: Optional[str] = None,
        actual_llm_model: Optional[str] = None,
        llm_fallback_reason: Optional[str] = None,
        streaming_metrics: Optional[dict[str, int | float]] = None,
    ) -> DiagnosticsSnapshot:
        """Collect a full diagnostics snapshot."""
        # Operating mode
        mode = get_mode()
        state_snapshot = connectivity_state.snapshot()
        connectivity = connectivity_snapshot()
        automatic = mode == "hybrid" and os.getenv("FRIDAY_MODE", "").strip().lower() == "auto"

        requested_mode = state_snapshot["requested_mode"]
        transition_reason = state_snapshot["transition_reason"]
        # Effective mode computed from connectivity (monkeypatchable) for
        # backward compatibility with diagnostics tests.
        if mode in {"online", "hybrid", "auto (hybrid)"}:
            internet = connectivity.get("internet")
            effective_mode = {True: "online", False: "offline"}.get(internet, "unknown")
        else:
            effective_mode = mode

        configured_llm = os.getenv("LLM_PROVIDER") or "auto"
        from friday.runtime_mode import cloud_fallback_allowed

        planned_llm = "ollama"
        if cloud_fallback_allowed():
            if configured_llm == "auto":
                planned_llm = "groq > gemini > ollama (subject to authorization)"
            else:
                planned_llm = configured_llm
        llm_provider = actual_llm_provider or "none"
        llm_status = "effective" if actual_llm_provider else ("unavailable" if llm_strategy else "inactive")
        llm_model = actual_llm_model or "N/A"

        # STT
        from friday.core.runtime_profile import get_stt_language, is_english_only_runtime

        default_lang = get_stt_language()
        stt_provider = os.getenv("STT_PROVIDER", "local")
        if stt_provider.lower() == "groq":
            stt_model = os.getenv("GROQ_STT_MODEL", "whisper-large-v3-turbo")
            stt_language = default_lang if is_english_only_runtime() else os.getenv("GROQ_STT_LANGUAGE", default_lang)
        else:
            stt_model = "base" if is_english_only_runtime() else "small"
            stt_language = default_lang
        configured_stt = stt_provider
        stt_status = "inactive"
        if audio_input_requested:
            stt_status = "effective" if stt_engine is not None and not (stt_result or {}).get("error") else "unavailable"
        if stt_status == "effective":
            stt_provider = type(stt_engine).__name__
            stt_model = getattr(stt_engine, "model", None) or getattr(stt_engine, "model_name", "unknown")
            stt_language = getattr(stt_engine, "language", default_lang)

        from friday.audio.engines.groq_orpheus import MODEL, SPEAKER

        tts_provider = "groq"
        tts_model = MODEL
        tts_speaker = SPEAKER

        configured_tts = os.getenv("TTS_PROVIDER") or os.getenv("TTS_ENGINE") or tts_provider
        tts_status = "inactive"
        if audio_output_requested:
            available = (
                tts_engine is not None
                and getattr(tts_engine, "engine_type", None) == "hannah"
                and mode == "online"
                and tts_engine.is_available()
            )
            tts_status = "initialized" if available else "unavailable"

        # Audio lifecycle
        audio_state = AudioState.IDLE.value
        streams_opened = 0
        streams_closed = 0
        recovery_count = 0
        if lifecycle is not None:
            audio_state = lifecycle.state.value
            streams_opened = lifecycle.streams_opened
            streams_closed = lifecycle.streams_closed
            recovery_count = lifecycle.recovery_count

        # Cloud authorization and stream state
        cloud_auth = "denied"
        try:
            from friday.runtime_mode import cloud_fallback_allowed, external_network_allowed
            if external_network_allowed():
                cloud_auth = "authorized" if cloud_fallback_allowed() else "connectivity_blocked"
            else:
                cloud_auth = "not_allowed"
        except Exception:
            cloud_auth = "unknown"
        mic_stream_active = bool(lifecycle is not None and lifecycle.state == AudioState.LISTENING)
        playback_stream_active = bool(lifecycle is not None and lifecycle.state == AudioState.SPEAKING)

        # Latencies
        text_latency, audio_latency = self.get_latencies()

        # STT result info
        last_stt_result = None
        if stt_result is not None:
            last_stt_result = {
                "text_length": stt_result.get("text_length", 0),
                "language": stt_result.get("language"),
                "confidence": stt_result.get("confidence"),
                "error": "recognition failure" if stt_result.get("error") else None,
                "needs_clarification": stt_result.get("needs_clarification", False),
                "code_switched": stt_result.get("code_switched", False),
            }

        tts_language_code = "en" if tts_status == "initialized" else None

        if stt_status != "effective":
            stt_provider = stt_model = "N/A"
        if tts_status != "initialized":
            tts_provider = tts_model = tts_speaker = "N/A"
            tts_language_code = None

        # Microphone capture diagnostics (passed via stt_result or separate)
        capture_duration_ms = None
        speech_duration_ms = None
        silence_duration_ms = None
        endpoint_reason = None
        frames_captured = None
        frames_speech = None
        frames_silence = None
        buffer_limit_reached = False
        audio_encoding_duration_ms = None
        stt_processing_duration_ms = None
        if stt_result is not None:
            capture_duration_ms = stt_result.get("capture_duration_ms")
            speech_duration_ms = stt_result.get("speech_duration_ms")
            silence_duration_ms = stt_result.get("silence_duration_ms")
            endpoint_reason = stt_result.get("endpoint_reason")
            frames_captured = stt_result.get("frames_captured")
            frames_speech = stt_result.get("frames_speech")
            frames_silence = stt_result.get("frames_silence")
            buffer_limit_reached = stt_result.get("buffer_limit_reached", False)
            audio_encoding_duration_ms = stt_result.get("audio_encoding_duration_ms")
            stt_processing_duration_ms = stt_result.get("stt_processing_duration_ms")

        return DiagnosticsSnapshot(
            operating_mode="auto (hybrid)" if automatic else mode,
            requested_mode=requested_mode,
            effective_mode=effective_mode,
            transition_reason=transition_reason,
            connectivity=connectivity,
            configured_llm_provider=configured_llm,
            planned_llm_provider=planned_llm,
            planned_tts_provider="groq",
            planned_tts_speaker=SPEAKER,
            configured_stt_provider=configured_stt,
            configured_tts_provider=configured_tts,
            llm_status=llm_status,
            stt_status=stt_status,
            tts_status=tts_status,
            llm_provider=llm_provider,
            llm_model=llm_model,
            llm_strategy=("LOCAL_OLLAMA" if actual_llm_provider == "ollama" else
                          "CLOUD" if actual_llm_provider else None),
            requested_llm_strategy=llm_strategy,
            llm_fallback_reason=llm_fallback_reason,
            streaming_metrics=streaming_metrics or {},
            stt_provider=stt_provider,
            stt_model=stt_model,
            stt_language=stt_language,
            last_stt_result=last_stt_result,
            tts_provider=tts_provider,
            tts_model=tts_model,
            tts_speaker=tts_speaker,
            tts_language_code=tts_language_code,
            audio_state=audio_state,
            streams_opened=streams_opened,
            streams_closed=streams_closed,
            recovery_count=recovery_count,
            cloud_auth_status=cloud_auth,
            mic_stream_active=mic_stream_active,
            playback_stream_active=playback_stream_active,
            first_text_latency_ms=text_latency,
            first_audio_latency_ms=audio_latency,
            stage_times_ms=self._stage_times.copy(),
            capture_duration_ms=capture_duration_ms,
            speech_duration_ms=speech_duration_ms,
            silence_duration_ms=silence_duration_ms,
            endpoint_reason=endpoint_reason,
            frames_captured=frames_captured,
            frames_speech=frames_speech,
            frames_silence=frames_silence,
            buffer_limit_reached=buffer_limit_reached,
            audio_encoding_duration_ms=audio_encoding_duration_ms,
            stt_processing_duration_ms=stt_processing_duration_ms,
        )

    def format_snapshot(self, snapshot: DiagnosticsSnapshot) -> str:
        """Format a diagnostics snapshot for display."""
        effective_mode = snapshot.effective_mode
        if effective_mode is None or snapshot.transition_reason is None:
            effective_mode = snapshot.operating_mode
            if effective_mode in {"online", "hybrid", "auto (hybrid)"}:
                internet = snapshot.connectivity.get("internet")
                effective_mode = {True: "online", False: "offline"}.get(internet, "unknown")
        lines = [
            "═══ FRIDAY Runtime Diagnostics ═══",
            f"Python:             {sys.version.split()[0]}",
            f"Configured Mode:    {snapshot.operating_mode}",
            f"Requested Mode:     {snapshot.requested_mode}",
            f"Effective Mode:     {effective_mode}",
            f"Transition Reason:  {snapshot.transition_reason or 'none'}",
            f"Internet:           {snapshot.connectivity.get('internet', 'unknown')}",
            f"Cloud Provider:     {snapshot.connectivity.get('provider', 'unknown')}",
            f"Cloud Auth:         {snapshot.cloud_auth_status}",
            f"Mic Stream:         {'active' if snapshot.mic_stream_active else 'inactive'}",
            f"Playback Stream:    {'active' if snapshot.playback_stream_active else 'inactive'}",
            "",
            "LLM:",
            f"  Configured:       {snapshot.configured_llm_provider}",
            f"  Planned:          {snapshot.planned_llm_provider}",
            f"  Status:           {snapshot.llm_status}",
            f"  Provider:         {snapshot.llm_provider}",
            f"  Model:            {snapshot.llm_model}",
            f"  Strategy:         {snapshot.llm_strategy or 'N/A'}",
            f"  Planned strategy: {snapshot.requested_llm_strategy or 'N/A'}",
            *(
                [f"  Fallback Reason:  {snapshot.llm_fallback_reason}"]
                if snapshot.llm_fallback_reason
                else []
            ),
            "",
            "STT:",
            f"  Configured:       {snapshot.configured_stt_provider}",
            f"  Status:           {snapshot.stt_status}",
            f"  Provider:         {snapshot.stt_provider}",
            f"  Model:            {snapshot.stt_model}",
            f"  Language:         {snapshot.stt_language}",
            "",
            "TTS:",
            f"  Configured:       {snapshot.configured_tts_provider}",
            f"  Default profile:  {snapshot.planned_tts_provider}/{snapshot.planned_tts_speaker}",
            f"  Status:           {snapshot.tts_status}",
            f"  Provider:         {snapshot.tts_provider}",
            f"  Model:            {snapshot.tts_model}",
            f"  Speaker:          {snapshot.tts_speaker}",
            f"  Language Code:    {snapshot.tts_language_code or 'N/A'}",
            "",
            "Audio Lifecycle:",
            f"  State:            {snapshot.audio_state}",
            f"  Streams Opened:   {snapshot.streams_opened}",
            f"  Streams Closed:   {snapshot.streams_closed}",
            f"  Recovery Count:   {snapshot.recovery_count}",
            "",
            "Latency (ms):",
            f"  First Text:       {snapshot.first_text_latency_ms:.1f}" if snapshot.first_text_latency_ms is not None else "  First Text:       N/A",
            f"  First Audio:      {snapshot.first_audio_latency_ms:.1f}" if snapshot.first_audio_latency_ms is not None else "  First Audio:      N/A",
            "",
            "Microphone Capture:",
            f"  Capture Duration: {snapshot.capture_duration_ms:.1f} ms" if snapshot.capture_duration_ms is not None else "  Capture Duration: N/A",
            f"  Speech Duration:  {snapshot.speech_duration_ms:.1f} ms" if snapshot.speech_duration_ms is not None else "  Speech Duration:  N/A",
            f"  Silence Duration: {snapshot.silence_duration_ms:.1f} ms" if snapshot.silence_duration_ms is not None else "  Silence Duration: N/A",
            f"  Endpoint Reason:  {snapshot.endpoint_reason or 'N/A'}",
            f"  Frames Captured:  {snapshot.frames_captured}" if snapshot.frames_captured is not None else "  Frames Captured:  N/A",
            f"  Speech Frames:    {snapshot.frames_speech}" if snapshot.frames_speech is not None else "  Speech Frames:    N/A",
            f"  Silence Frames:   {snapshot.frames_silence}" if snapshot.frames_silence is not None else "  Silence Frames:   N/A",
            f"  Buffer Limit:     {'Yes' if snapshot.buffer_limit_reached else 'No'}",
            f"  Audio Encoding:   {snapshot.audio_encoding_duration_ms:.1f} ms" if snapshot.audio_encoding_duration_ms is not None else "  Audio Encoding:   N/A",
            f"  STT Processing:   {snapshot.stt_processing_duration_ms:.1f} ms" if snapshot.stt_processing_duration_ms is not None else "  STT Processing:   N/A",
            "",
        ]
        for stage, elapsed in snapshot.stage_times_ms.items():
            lines.append(f"  {stage:<22} {elapsed:.1f} ms")
        if snapshot.last_stt_result:
            lines.extend([
                "Last STT Result:",
                f"  Text Length:      {snapshot.last_stt_result['text_length']}",
                f"  Language:         {snapshot.last_stt_result['language']}",
                f"  Confidence:       {snapshot.last_stt_result['confidence']:.2f}" if snapshot.last_stt_result['confidence'] is not None else "  Confidence:       N/A",
                f"  Error:            {snapshot.last_stt_result['error'] or 'None'}",
                f"  Needs Clarification: {snapshot.last_stt_result['needs_clarification']}",
                f"  Code Switched:    {snapshot.last_stt_result['code_switched']}",
                "",
            ])
        lines.append("══════════════════════════════════")
        if snapshot.streaming_metrics:
            lines.extend(["", "Streaming:"])
            lines.extend(f"  {name}: {value}" for name, value in snapshot.streaming_metrics.items())
        return "\n".join(lines)


# Global collector instance
_collector: Optional[DiagnosticsCollector] = None


def get_collector() -> DiagnosticsCollector:
    global _collector
    if _collector is None:
        _collector = DiagnosticsCollector()
    return _collector


def enable_diagnostics() -> None:
    get_collector().enable()


def disable_diagnostics() -> None:
    get_collector().disable()


def is_diagnostics_enabled() -> bool:
    return get_collector().enabled
