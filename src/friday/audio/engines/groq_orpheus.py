"""Groq Orpheus TTS adapter (Hannah) — Phase 2 M2.

Uses Groq's official OpenAI-compatible speech endpoint:
  POST https://api.groq.com/openai/v1/audio/speech
  model=canopylabs/orpheus-v1-english, voice=hannah, response_format=wav
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional

import httpx

logger = logging.getLogger(__name__)

_SPEECH_SDK_CALL = ContextVar("groq_speech_sdk_call", default=False)


def _allow_sdk_log(_record: logging.LogRecord) -> bool:
    return not _SPEECH_SDK_CALL.get()


logging.getLogger("groq._base_client").addFilter(_allow_sdk_log)


@contextmanager
def _suppress_speech_sdk_debug():
    """Groq debug logging can include the full speech request or response headers."""
    token = _SPEECH_SDK_CALL.set(True)
    try:
        yield
    finally:
        _SPEECH_SDK_CALL.reset(token)


MODEL = "canopylabs/orpheus-v1-english"
SPEAKER = "hannah"
SAMPLE_RATE = 24000
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
ENDPOINT = "https://api.groq.com/openai/v1/audio/speech"

# Single shared, long-lived HTTP client for the Groq SDK. Redirects are
# explicitly disabled so the adapter never follows an off-endpoint location;
# the client opens no socket until the first real request.
_GROQ_HTTP_CLIENT = httpx.Client(follow_redirects=False)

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

_SECRET_PATTERNS = (
    re.compile(r"(?i)\b(api[_-]?key|token|secret|password|bearer)\b\s*[:=]\s*\S+"),
    re.compile(r"\b(sk|pk|ghp|gs|xox)[_-]?[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\b[A-Za-z0-9_-]{32,}\b"),
)


def sanitize_error(message: str) -> str:
    """Redact credential-like material before logging or reporting an error."""
    text = str(message)
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[redacted]", text)
    if len(text) > 500:
        text = text[:500] + "..."
    return text


class AudioResponseTooLarge(ValueError):
    """The provider exceeded the bounded speech response size."""


class ProviderErrorCode(str, Enum):
    """Structured provider-error categories for actionable public diagnostics.

    Permanent categories (``PERMANENT_FAILURE``, ``RATE_LIMITED``,
    ``MODEL_TERMS_REQUIRED``) must stop a batch audition immediately and must
    never be automatically retried. Only the engine's caller decides whether a
    new batch is warranted after operator intervention.
    """

    PERMANENT_FAILURE = "permanent_failure"
    RATE_LIMITED = "rate_limited"
    MODEL_TERMS_REQUIRED = "model_terms_required"
    TRANSPORT_ERROR = "transport_error"
    CANCELLED = "cancelled"


PERMANENT_CODES = frozenset(
    {
        ProviderErrorCode.PERMANENT_FAILURE,
        ProviderErrorCode.RATE_LIMITED,
        ProviderErrorCode.MODEL_TERMS_REQUIRED,
    }
)


@dataclass(frozen=True)
class ProviderError:
    """A sanitized, structured provider error for diagnostics and logging."""

    code: ProviderErrorCode
    message: str
    retryable: bool = False
    status_code: Optional[int] = None


def classify_provider_error(exc: Exception) -> ProviderError:
    """Classify a provider/transport error into a structured, sanitized record.

    Never raises. Credential-like material is redacted. Groq SDK errors are
    recognized when the SDK is installed; unknown failures degrade to a generic
    transport error and are never implicitly retried.
    """
    status_code: Optional[int] = None
    body_code: Optional[str] = None
    message = sanitize_error(str(exc))

    try:
        from groq import APIConnectionError, APIStatusError, RateLimitError

        if isinstance(exc, APIStatusError):
            status_code = getattr(exc, "status_code", None)
            body = getattr(exc, "body", None) or {}
            if isinstance(body, dict):
                error_obj = body.get("error") or {}
                if isinstance(error_obj, dict):
                    body_code = error_obj.get("code")
                sdk_message = error_obj.get("message") or getattr(exc, "message", None)
                if sdk_message:
                    message = sanitize_error(str(sdk_message))
        if isinstance(exc, RateLimitError) or status_code == 429:
            return ProviderError(
                ProviderErrorCode.RATE_LIMITED,
                message,
                retryable=False,
                status_code=status_code,
            )
        if body_code == "model_terms_required":
            return ProviderError(
                ProviderErrorCode.MODEL_TERMS_REQUIRED,
                message,
                retryable=False,
                status_code=status_code,
            )
        if isinstance(exc, APIStatusError):
            # Every provider status error is permanent: no implicit retries.
            return ProviderError(
                ProviderErrorCode.PERMANENT_FAILURE,
                message,
                retryable=False,
                status_code=status_code,
            )
        if isinstance(exc, APIConnectionError):
            return ProviderError(
                ProviderErrorCode.TRANSPORT_ERROR,
                message,
                retryable=False,
                status_code=status_code,
            )
    except Exception:  # pragma: no cover - groq SDK unavailable or unexpected shape
        pass
    return ProviderError(
        ProviderErrorCode.TRANSPORT_ERROR,
        message,
        retryable=False,
        status_code=status_code,
    )


class TransportCancelled(Exception):
    """Raised by a transport that supports true in-flight interruption."""


class RequestBudget:
    """Hard, concurrency-safe outbound request budget.

    The counter is incremented immediately before an outbound request reaches
    the transport boundary, so failures, timeouts, and cancellations that
    already reached the transport all consume budget. When ``state_path`` is
    supplied the used count is persisted atomically, preserving the remaining
    audition budget across process executions. Cross-process races are
    serialized with an advisory file lock (fcntl) in addition to the thread
    lock. This is an audition limit, not the production daily quota.
    """

    def __init__(
        self,
        limit: int,
        *,
        per_minute: Optional[int] = None,
        state_path: Optional[Path] = None,
    ):
        if limit < 0:
            raise ValueError("request budget limit must be non-negative")
        self._lock = threading.Lock()
        self._limit = int(limit)
        self._per_minute = int(per_minute) if per_minute is not None else None
        self._state_path = Path(state_path) if state_path is not None else None
        self._used = 0
        self._timestamps: list[float] = []
        if self._state_path is not None:
            self._used = self._load_used()

    def _load_used(self) -> int:
        try:
            data = json.loads(self._state_path.read_text(encoding="utf-8"))
            used = data["requests"]
            if type(used) is not int or used < 0:
                return self._limit
            return used
        except FileNotFoundError:
            # No persisted state yet: a fresh budget starts at zero.
            return 0
        except (OSError, ValueError, TypeError, KeyError):
            # File exists but is corrupt/unreadable: fail closed, preserve the
            # previous audition budget as exhausted so no fresh requests slip
            # through a damaged state file.
            return self._limit

    def _persist(self) -> None:
        if self._state_path is None:
            return
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._state_path.with_name(self._state_path.name + ".tmp")
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(tmp, flags, 0o600), "w", encoding="utf-8") as stream:
            json.dump({"requests": self._used, "limit": self._limit}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, self._state_path)
        directory_fd = os.open(self._state_path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)

    @property
    def limit(self) -> int:
        return self._limit

    @property
    def per_minute(self) -> Optional[int]:
        return self._per_minute

    @property
    def used(self) -> int:
        with self._lock:
            if self._state_path is None:
                self._prune_locked()
            return self._used

    def remaining(self) -> int:
        return max(0, self._limit - self.used)

    def _prune_locked(self) -> None:
        if self._per_minute is None:
            return
        now = time.monotonic()
        self._timestamps = [t for t in self._timestamps if now - t < 60.0]

    def try_acquire(self) -> bool:
        """Reserve one request immediately before it reaches the transport."""
        with self._lock:
            if self._state_path is None:
                self._prune_locked()
                if self._per_minute is not None and len(self._timestamps) >= self._per_minute:
                    return False
                if self._used >= self._limit:
                    return False
                self._used += 1
                self._timestamps.append(time.monotonic())
                return True

            # Cross-process-safe persisted budget: serialize on a sidecar lock.
            import fcntl

            lock_path = self._state_path.with_name(self._state_path.name + ".lock")
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            with open(lock_path, "a+") as lock_file:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
                try:
                    self._used = self._load_used()
                    if self._used >= self._limit:
                        return False
                    self._used += 1
                    self._persist()
                    return True
                finally:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def _natural_cut(text: str, limit: int) -> int:
    """Cut index at or before ``limit`` that prefers clause/space boundaries."""
    window = text[:limit]
    best = -1
    for mark in (",", ";", ":", "\n"):
        idx = window.rfind(mark)
        if idx > best:
            best = idx
    idx = window.rfind(" ")
    if idx > best:
        best = idx
    if best <= 0:
        return limit
    return best + 1


def _split_long_segment(text: str, limit: int) -> list[str]:
    """Split an unbounded segment into natural, ordered pieces of <= limit."""
    out: list[str] = []
    while len(text) > limit:
        cut = _natural_cut(text, limit)
        piece = text[:cut].strip()
        if piece:
            out.append(piece)
        text = text[cut:].strip()
    if text:
        out.append(text)
    return out


def segment_text(text: str) -> list[str]:
    """Split text into ordered sentence segments (bounded)."""
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    out = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if len(p) > MAX_INPUT_CHARS:
            out.extend(_split_long_segment(p, MAX_INPUT_CHARS))
        else:
            out.append(p)
    return out or ([text.strip()] if text.strip() else [])


@dataclass
class CancellationReport:
    attempted: bool = False
    counted: bool = False
    requested: bool = False
    requested_at: Optional[float] = None
    response_discarded: bool = False
    playback_prevented: bool = False
    interrupted: bool = False
    transport_cancellation_claimed: bool = False
    latency_ms: Optional[float] = None
    budget_exhausted: bool = False
    late_cancellation: bool = False
    note: str = ""


class GroqOrpheusTTSEngine:
    def __init__(
        self,
        voice: str = SPEAKER,
        timeout: float = 30.0,
        *,
        transport: Optional[Callable[[str, Optional[str], float, threading.Event], bytes]] = None,
        transport_cancellable: bool = False,
        request_limit: Optional[int] = None,
        per_minute: Optional[int] = None,
        budget_state_path: Optional[Path] = None,
        single_request: bool = False,
        single_request_state_path: Optional[Path] = None,
        mode_override: Optional[str] = None,
        consent_verified: Optional[bool] = None,
    ):
        if voice.strip().lower() != SPEAKER:
            raise ValueError(f"Groq Orpheus adapter supports only '{SPEAKER}'; got '{voice}'.")
        self.voice = SPEAKER
        self.timeout = float(timeout)
        self.sample_rate = SAMPLE_RATE
        self._client = None
        self._lock = threading.Lock()
        self._diag = GroqOrpheusDiagnostics()
        self.response_metadata: dict[str, Any] = {}
        self._availability_error: str | None = None
        self._single_request = bool(single_request)
        if self._single_request:
            # A single-request audition uses a dedicated, persistent one-request
            # budget. Once the single request is consumed the persisted budget is
            # exhausted, so an accidental rerun is refused without reaching the
            # transport. This is the engine-level accidental-rerun protection.
            request_limit = 1
            if single_request_state_path is not None:
                budget_state_path = single_request_state_path
            elif budget_state_path is not None:
                budget_state_path = budget_state_path.with_name(
                    budget_state_path.name + ".single_request"
                )
        self._budget = RequestBudget(
            request_limit if request_limit is not None else QUOTA_REQUESTS_PER_DAY,
            per_minute=per_minute,
            state_path=budget_state_path,
        )
        self._diag.requests_today = self._budget.used
        self._diag.quota_daily = self._budget.limit
        self._diag.quota_per_minute = self._budget.per_minute or QUOTA_REQUESTS_PER_MINUTE
        self._transport = transport
        self._transport_cancellable = bool(transport_cancellable)
        self._mode_override = mode_override
        self._consent_override = consent_verified
        self._cancel = threading.Event()
        self._cancel_requested_at: Optional[float] = None
        self._last_cancellation = CancellationReport()
        self._minute_attempts: list[float] = []
        self._last_error_code: Optional[ProviderErrorCode] = None
        self._last_error_permanent: bool = False

    def _get_api_key(self) -> Optional[str]:
        return os.getenv("GROQ_API_KEY") or os.getenv("GROQ_API")

    def _effective_mode(self) -> str:
        if self._mode_override is not None:
            return self._mode_override.strip().lower()
        from friday.runtime_mode import get_mode

        return get_mode()

    def _effective_consent(self) -> bool:
        if self._consent_override is not None:
            return bool(self._consent_override)
        from friday.privacy import has_scoped_cloud_consent

        if has_scoped_cloud_consent("groq", "tts", ENDPOINT):
            return True
        return os.getenv("CLOUD_TTS_AUTHORIZED", "false").strip().lower() in ("1", "true", "yes")

    def _quota_exhausted(self) -> bool:
        """Return True when the local request budget is exhausted.

        The audition supplies an explicit persisted limit; production uses the
        default synthetic quota. Neither is a live Groq billing claim.
        """
        if self._budget.used >= self._budget.limit:
            return True
        if self._diag.requests_today >= self._diag.quota_daily:
            return True
        if self._budget.per_minute is not None:
            now = time.monotonic()
            self._minute_attempts = [t for t in self._minute_attempts if now - t < 60.0]
            if len(self._minute_attempts) >= self._budget.per_minute:
                return True
        return False

    def is_available(self, *, offline: bool = False) -> bool:
        self._availability_error = None
        if offline:
            return False
        if self._effective_mode() in ("offline", "private"):
            self._availability_error = "Groq TTS unavailable: offline or private mode"
            return False
        try:
            from friday.runtime_mode import is_strict_offline

            if is_strict_offline():
                self._availability_error = "Groq TTS unavailable: strict offline mode"
                return False
        except Exception:
            # Fail closed: an unreadable strict-offline policy must not permit
            # an outbound cloud request.
            self._availability_error = "Groq TTS strict-offline check failed"
            logger.warning("Groq strict-offline check failed: %s", self._availability_error)
            return False
        if self._quota_exhausted():
            self._availability_error = "Groq TTS quota exhausted (request budget exhausted)"
            return False
        return bool(self._get_api_key())

    def stop(self) -> None:
        """Request cancellation.

        This prevents any new request through this engine and discards the
        response if one has not yet been returned. It does not claim to abort
        an in-flight HTTP request: the Groq/OpenAI transport is not queried
        for interruption support. A subsequent :meth:`synthesize` refuses to
        run while the cancellation is active.
        """
        with self._lock:
            if self._cancel_requested_at is None:
                self._cancel_requested_at = time.monotonic()
            self._cancel.set()
            self._client = None

    @property
    def last_cancellation(self) -> CancellationReport:
        return self._last_cancellation

    @property
    def last_error_code(self) -> Optional[ProviderErrorCode]:
        """Last structured provider/transport error code, or None."""
        return self._last_error_code

    @property
    def last_error_permanent(self) -> bool:
        """True when the last error is a permanent failure that must stop a batch."""
        return self._last_error_permanent

    def _reset_attempt(self, **changes: Any) -> CancellationReport:
        report = CancellationReport()
        for key, value in changes.items():
            setattr(report, key, value)
        self._last_cancellation = report
        return report

    def _ensure_client(self):
        if self._client is not None:
            return self._client
        with self._lock:
            if self._client is None:
                from groq import Groq

                # Implicit SDK retries would consume budget without accounting
                # for every actual request, so they are explicitly disabled.
                # Redirects are disabled on the shared HTTP client so no
                # request can be silently forwarded off the Groq endpoint.
                self._client = Groq(
                    base_url="https://api.groq.com",
                    api_key=self._get_api_key(),
                    timeout=self.timeout,
                    max_retries=0,
                    http_client=_GROQ_HTTP_CLIENT,
                )
        return self._client

    def _record_http_metadata(self, status: int, headers: httpx.Headers) -> None:
        self.response_metadata["http_status"] = status
        media = headers.get("content-type", "").split(";", 1)[0].strip().lower()
        self.response_metadata["content_type"] = (
            media if media in {"audio/wav", "audio/x-wav", "audio/wave", "application/octet-stream",
                               "application/json", "text/html", "text/plain"} else "unknown"
        )

    def _default_transport(
        self,
        payload_text: str,
        api_key: Optional[str],
        timeout: float,
        cancel_event: threading.Event,
        *,
        capture_response: Callable[[bytes], None] | None = None,
    ) -> bytes:
        del cancel_event  # the HTTP transport is not interruptible here
        client = self._ensure_client()
        with (
            _suppress_speech_sdk_debug(),
            client.audio.speech.with_streaming_response.create(
                model=MODEL,
                voice=SPEAKER,
                input=payload_text,
                response_format="wav",
            ) as response,
        ):
            self._record_http_metadata(response.status_code, response.headers)
            body = bytearray()
            self.response_metadata.update(response_bytes=0, transport_complete=False)
            length = response.headers.get("content-length", "")
            identity = response.headers.get("content-encoding", "identity").strip().lower() == "identity"
            expected = None
            if identity and "transfer-encoding" not in response.headers:
                if length.isascii() and length.isdecimal() and len(length) <= 19:
                    expected = int(length)
                    self.response_metadata["content_length"] = expected
            try:
                # Let HTTPX yield decoded chunks without rebuffering a partial tail.
                for chunk in response.iter_bytes():
                    self.response_metadata["response_bytes"] = len(body) + len(chunk)
                    if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                        raise AudioResponseTooLarge
                    body.extend(chunk)
                if expected is not None and len(body) != expected:
                    self.response_metadata["validation_reason"] = "content_length_mismatch"
                    raise httpx.RemoteProtocolError("Speech body length differs from Content-Length")
                self.response_metadata["transport_complete"] = True
                return bytes(body)
            finally:
                if (
                    capture_response is not None
                    and 200 == response.status_code
                    and 0 < len(body) <= MAX_RESPONSE_BYTES
                    and self.response_metadata["response_bytes"] <= MAX_RESPONSE_BYTES
                    and self.response_metadata["content_type"] in {
                        "audio/wav", "audio/x-wav", "audio/wave", "application/octet-stream",
                    }
                    and body.startswith(b"RIFF") and body[8:12] == b"WAVE"
                ):
                    capture_response(bytes(body))

    def synthesize(
        self,
        text: str,
        *,
        expression: Optional[str] = None,
        capture_response: Callable[[bytes], None] | None = None,
    ) -> Optional[bytes]:
        self.response_metadata = {}
        if not text or not text.strip():
            return None
        if len(text) > MAX_INPUT_CHARS:
            self._diag.last_error = f"Input exceeds {MAX_INPUT_CHARS} chars"
            self._reset_attempt(budget_exhausted=False, note="input_too_long")
            return None
        self._diag.last_error = None
        self._last_error_code = None
        self._last_error_permanent = False
        if not self.is_available():
            self._diag.last_error = self._availability_error
            if not self._get_api_key() and not self._diag.last_error:
                note = "missing_credential"
            elif self._quota_exhausted() and "quota exhausted" in (self._diag.last_error or ""):
                note = "budget_exhausted"
            else:
                note = "runtime_restricted"
            self._reset_attempt(note=note)
            return None
        if not self._effective_consent():
            self._diag.last_error = "Cloud TTS consent required before outbound synthesis"
            self._reset_attempt(note="consent_required")
            return None

        # Outbound privacy gateway (fail-closed, actual consent/mode checks).
        # The adapter never self-authorizes: production authorization
        # (provider registration, operation approval, zero-cost marking) is an
        # explicit, separate registration performed by the operator/audition
        # setup. Without it the gateway returns provider_not_authorized:groq
        # and synthesis is refused fail-closed.
        try:
            from friday.outbound import authorize_outbound, is_authorized_verdict

            verdict = authorize_outbound(
                ENDPOINT,
                operation="tts",
                payload=text,
                provider="groq",
                consent_verified=self._effective_consent(),
            )
            if not is_authorized_verdict(verdict.verdict):
                self._diag.last_error = f"Outbound authorization denied: {verdict.reason}"
                # A provider/policy denial is permanent: stop batch auditions
                # immediately instead of retrying the same denied route.
                self._last_error_code = ProviderErrorCode.PERMANENT_FAILURE
                self._last_error_permanent = True
                self._reset_attempt(note=f"outbound_denied:{verdict.reason}")
                return None
        except Exception:
            # Fail closed: an authorization error must never permit a request.
            self._diag.last_error = "Outbound authorization error"
            self._reset_attempt(note="outbound_authorization_error")
            return None

        if self._cancel.is_set():
            self._reset_attempt(
                requested=True,
                requested_at=self._cancel_requested_at,
                playback_prevented=True,
                note="cancellation_requested_before_transport",
            )
            return None

        # Initialize and validate the SDK client before any request budget is
        # consumed. Missing dependencies and local preparation failures must
        # fail fast and consume zero budget; only an actual dispatch counts.
        try:
            self._ensure_client()
        except Exception:
            self._diag.last_error = "SDK initialization failed"
            self._reset_attempt(note="client_preparation_failed")
            return None

        direction = EMOTION_TO_DIRECTION.get((expression or "neutral").strip().lower())
        payload_text = text
        if direction:
            payload_text = f"[{direction}] {text}"

        # Enforce the hard budget immediately before the outbound request.
        try:
            reserved = self._budget.try_acquire()
        except OSError:
            self._diag.last_error = "Persistent budget unavailable"
            self._reset_attempt(note="workspace_write_failure")
            return None
        if not reserved:
            self._diag.last_error = "Groq TTS quota exhausted (request budget exhausted)"
            self._reset_attempt(counted=False, budget_exhausted=True, note="budget_exhausted")
            return None
        self._diag.requests_today = max(self._diag.requests_today, self._budget.used)

        start = time.perf_counter()
        try:
            if self._transport is None and capture_response is not None:
                data = self._default_transport(
                    payload_text, self._get_api_key(), self.timeout, self._cancel, capture_response=capture_response,
                )
            elif self._transport is None:
                data = self._default_transport(payload_text, self._get_api_key(), self.timeout, self._cancel)
            else:
                data = self._transport(payload_text, self._get_api_key(), self.timeout, self._cancel)
        except TransportCancelled:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            self._diag.last_error = "Transport cancelled"
            self._reset_attempt(
                attempted=True,
                counted=True,
                requested=self._cancel.is_set(),
                requested_at=self._cancel_requested_at,
                response_discarded=True,
                playback_prevented=True,
                interrupted=True,
                transport_cancellation_claimed=self._transport_cancellable,
                latency_ms=elapsed_ms,
                note="transport_interrupted",
            )
            return None
        except AudioResponseTooLarge:
            self.response_metadata.update(validation_stage="transport", validation_reason="response_size_limit")
            self._diag.last_error = "response_too_large"
            self._reset_attempt(
                attempted=True, counted=True, latency_ms=(time.perf_counter() - start) * 1000,
                note="response_too_large",
            )
            return None
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            classified = classify_provider_error(exc)
            self._last_error_code = classified.code
            self._last_error_permanent = classified.code in PERMANENT_CODES
            status = getattr(exc, "status_code", None)
            if type(status) is int and 100 <= status <= 599:
                response = getattr(exc, "response", None)
                if isinstance(response, httpx.Response):
                    self._record_http_metadata(status, response.headers)
                else:
                    self.response_metadata["http_status"] = status
                note = "provider_rejection"
            elif isinstance(exc, (TimeoutError, httpx.TimeoutException)) or type(exc).__name__ == "APITimeoutError":
                note = "network_timeout"
            elif isinstance(exc, httpx.RemoteProtocolError) and self.response_metadata.get("http_status") == 200:
                note = "truncated_audio"
            else:
                note = "transport_error"
            self.response_metadata["validation_stage"] = "transport"
            self.response_metadata.setdefault(
                "validation_reason", "incomplete_http_body" if note == "truncated_audio" else note,
            )
            self._diag.last_error = classified.code.value
            logger.warning("Groq Orpheus synthesis failed: %s (%s)", note, classified.code.value)
            self._reset_attempt(
                attempted=True,
                counted=True,
                requested=self._cancel.is_set(),
                requested_at=self._cancel_requested_at,
                latency_ms=elapsed_ms,
                note=note,
            )
            return None

        completion = time.perf_counter()
        if not isinstance(data, bytes) or not data:
            note = "empty_response" if isinstance(data, bytes) else "unexpected_response_type"
            self._diag.last_error = note
            self._reset_attempt(attempted=True, counted=True, latency_ms=(completion - start) * 1000, note=note)
            return None
        self.response_metadata["response_bytes"] = len(data)
        requested_at = self._cancel_requested_at
        if self._cancel.is_set() and requested_at is not None and start <= requested_at < completion:
            elapsed_ms = (completion - start) * 1000.0
            self._diag.last_error = "Cancellation requested; response discarded"
            self._reset_attempt(
                attempted=True,
                counted=True,
                requested=True,
                requested_at=requested_at,
                response_discarded=True,
                playback_prevented=True,
                interrupted=False,
                transport_cancellation_claimed=False,
                latency_ms=elapsed_ms,
                note="response_discarded_after_cancellation",
            )
            return None
        if self._cancel.is_set() and requested_at is not None and requested_at >= completion:
            # The request completed before cancellation arrived; this is a late
            # cancellation, not a failed synthesis.
            self._diag.last_error = None
            self._reset_attempt(
                attempted=True,
                counted=True,
                requested=True,
                requested_at=requested_at,
                playback_prevented=False,
                late_cancellation=True,
                note="late_cancellation_after_completion",
            )
        else:
            self._diag.available = True
            self._diag.last_error = None
            self._reset_attempt(
                attempted=True,
                counted=True,
                requested=False,
                latency_ms=(completion - start) * 1000,
                note="completed",
            )
        self._diag.requests_this_minute += 1
        return data

    def synthesize_sentences(self, text: str, *, expression: Optional[str] = None):
        for seg in segment_text(text):
            yield seg, self.synthesize(seg, expression=expression)

    def diagnostics(self) -> dict[str, Any]:
        import dataclasses

        self._diag.available = self.is_available()
        # Preserve an explicitly raised counter (test/diagnostic hook) while
        # keeping the enforced budget authoritative for new requests.
        self._diag.requests_today = max(self._budget.used, self._diag.requests_today)
        report = dataclasses.asdict(self._diag)
        report["quota_exhausted"] = (
            self._quota_exhausted() or self._diag.requests_today >= self._diag.quota_daily
        )
        report["budget_used"] = self._budget.used
        report["budget_limit"] = self._budget.limit
        report["budget_remaining"] = self._budget.remaining()
        report["last_cancellation"] = dataclasses.asdict(self._last_cancellation)
        report["last_error_code"] = self._last_error_code.value if self._last_error_code else None
        report["availability_error"] = self._availability_error
        report["response_metadata"] = dict(self.response_metadata)
        report["last_error_permanent"] = self._last_error_permanent
        return report
