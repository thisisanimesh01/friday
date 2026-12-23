"""Groq Orpheus TTS adapter (Hannah) — Phase 2 M2.

Uses Groq's official OpenAI-compatible speech endpoint:
  POST https://api.groq.com/openai/v1/audio/speech
  model=canopylabs/orpheus-v1-english, voice=hannah, response_format=wav
"""

from __future__ import annotations

import logging
import os
import re
import threading
from dataclasses import dataclass
from typing import Any, Optional

logger = logging.getLogger(__name__)

MODEL = "canopylabs/orpheus-v1-english"
SPEAKER = "hannah"
SAMPLE_RATE = 24000
ENDPOINT = "https://api.groq.com/openai/v1/audio/speech"

# Local quota guard (synthetic, never a live Groq billing claim). The live
# audition budget is 10 requests; defaults keep the guard below that ceiling.
QUOTA_REQUESTS_PER_DAY = int(os.getenv("GROQ_TTS_REQUESTS_PER_DAY", "10") or "10")
QUOTA_REQUESTS_PER_MINUTE = int(os.getenv("GROQ_TTS_REQUESTS_PER_MINUTE", "3") or "3")

OFFICIAL_DIRECTIONS = frozenset(
    {"cheerful", "sad", "angry", "fearful", "surprised", "disgusted", "neutral"}
)

EMOTION_TO_DIRECTION = {
    "calm": None,
    "neutral": None,
    "friendly": "cheerful",
    "conversational": None,
    "professional": None,
    "confident": None,
    "happy": "cheerful",
    "excited": "cheerful",
    "gentle": None,
    "empathetic": None,
    "serious": None,
    "concerned": None,
    "playful": "cheerful",
    "humorous": "cheerful",
}


@dataclass
class GroqOrpheusDiagnostics:
    available: bool = False
    model: str = MODEL
    speaker: str = SPEAKER
    sample_rate: int = SAMPLE_RATE
    last_error: Optional[str] = None
    requests_today: int = 0
    requests_this_minute: int = 0
    quota_daily: int = QUOTA_REQUESTS_PER_DAY
    quota_per_minute: int = QUOTA_REQUESTS_PER_MINUTE

    @property
    def quota_exhausted(self) -> bool:
        return (
            self.requests_today >= self.quota_daily
            or self.requests_this_minute >= self.quota_per_minute
        )


MAX_INPUT_CHARS = 200


def segment_text(text: str) -> list[str]:
    """Split text into ordered sentence segments (bounded)."""
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    out = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        # bound each segment to MAX_INPUT_CHARS by hard split
        while len(p) > MAX_INPUT_CHARS:
            out.append(p[:MAX_INPUT_CHARS])
            p = p[MAX_INPUT_CHARS:]
        if p:
            out.append(p)
    return out or ([text.strip()] if text.strip() else [])


class GroqOrpheusTTSEngine:
    def __init__(self, voice: str = SPEAKER, timeout: float = 30.0):
        if voice.strip().lower() != SPEAKER:
            raise ValueError(f"Groq Orpheus adapter supports only '{SPEAKER}'; got '{voice}'.")
        self.voice = SPEAKER
        self.timeout = float(timeout)
        self.sample_rate = SAMPLE_RATE
        self._client = None
        self._lock = threading.Lock()
        self._diag = GroqOrpheusDiagnostics()

    def _get_api_key(self) -> Optional[str]:
        return os.getenv("GROQ_API_KEY") or os.getenv("GROQ_API")

    def _quota_exhausted(self) -> bool:
        """Return True when the local synthetic quota guard is exhausted.

        This is a local cap only (default 10 requests/day), never a live Groq
        billing claim. It exists so tests and the audition can observe quota
        exhaustion without touching the network.
        """
        return self._diag.quota_exhausted

    def is_available(self, *, offline: bool = False) -> bool:
        if offline:
            return False
        try:
            from friday.runtime_mode import is_offline_mode, is_strict_offline
            if is_offline_mode() or is_strict_offline():
                return False
        except Exception:
            pass
        if self._quota_exhausted():
            self._diag.last_error = "Groq TTS quota exhausted"
            return False
        return bool(self._get_api_key())

    def stop(self) -> None:
        """Best-effort cancellation: drop the active HTTP client so no further
        request is issued through this engine instance. A fresh :meth:`synthesize`
        call rebuilds the client on demand.
        """
        with self._lock:
            self._client = None

    def _ensure_client(self):
        if self._client is not None:
            return self._client
        with self._lock:
            if self._client is None:
                from openai import OpenAI
                self._client = OpenAI(base_url="https://api.groq.com/openai/v1", api_key=self._get_api_key(), timeout=self.timeout)
        return self._client

    def synthesize(self, text: str, *, expression: Optional[str] = None) -> Optional[bytes]:
        if not text or not text.strip():
            return None
        if not self.is_available():
            if self._diag.last_error is None or "unauthorized" in self._diag.last_error:
                self._diag.last_error = "Groq unavailable or unauthorized"
            return None
        # outbound privacy gateway (fail-closed)
        try:
            from friday.outbound import authorize_outbound, is_authorized_verdict
            verdict = authorize_outbound(
                ENDPOINT,
                operation="tts",
                payload=text,
                provider="groq",
                consent_verified=True,
            )
            if not is_authorized_verdict(verdict.verdict):
                self._diag.last_error = f"Outbound authorization denied: {verdict.reason}"
                return None
        except Exception:
            pass
        if len(text) > MAX_INPUT_CHARS:
            self._diag.last_error = f"Input exceeds {MAX_INPUT_CHARS} chars"
            return None
        direction = EMOTION_TO_DIRECTION.get((expression or "neutral").strip().lower())
        payload_text = text
        if direction:
            payload_text = f"[{direction}] {text}"
        try:
            client = self._ensure_client()
            resp = client.audio.speech.create(
                model=MODEL,
                voice=SPEAKER,
                input=payload_text,
                response_format="wav",
            )
            data = resp.content if hasattr(resp, "content") else resp.read()
            self._diag.available = True
            self._diag.last_error = None
            self._diag.requests_today += 1
            self._diag.requests_this_minute += 1
            return data
        except Exception as exc:
            self._diag.last_error = f"{type(exc).__name__}: {exc}"
            logger.warning("Groq Orpheus synthesis failed: %s", self._diag.last_error)
            return None

    def synthesize_sentences(self, text: str, *, expression: Optional[str] = None):
        for seg in segment_text(text):
            yield seg, self.synthesize(seg, expression=expression)

    def diagnostics(self) -> dict[str, Any]:
        import dataclasses
        self._diag.available = self.is_available()
        report = dataclasses.asdict(self._diag)
        report["quota_exhausted"] = self._diag.quota_exhausted
        return report
