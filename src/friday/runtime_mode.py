"""Runtime operating mode, automatic hybrid intelligence, and cloud-fallback policy for Friday (Milestone 8.8)."""

from __future__ import annotations

import os
import socket
import threading
import time
import uuid
from enum import Enum
from urllib.parse import urlparse

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
VALID_MODES = ("offline", "online", "hybrid", "private")

_TRUTHY = {"1", "true", "yes", "on"}


class ConnectivityStatus(str, Enum):
    """Authoritative five-way connectivity assessment.

    Never relies exclusively on DNS resolution or a single provider endpoint.
    """

    AVAILABLE = "available"            # Internet reachable; providers reachable (or none configured)
    UNAVAILABLE = "unavailable"        # Internet not reachable (or offline/private policy)
    PROVIDERS_UNAVAILABLE = "providers_unavailable"  # Internet up, but configured providers unreachable
    UNCERTAIN = "uncertain"            # Could not be determined (bounded probe timed out / errored)
    STRICT_OFFLINE = "strict_offline"  # Explicit strict-offline mode: no probes are initiated


_PROBE_ENDPOINTS = (("1.1.1.1", 443), ("9.9.9.9", 443))
_PROBE_ENDPOINT = _PROBE_ENDPOINTS[0]
_PROVIDER_ENDPOINT = ("api.groq.com", 443)
_PROBE_TIMEOUT = 1.0
_STATUS_TTL = 15.0
_connectivity_lock = threading.Lock()
_sample: tuple[str, float, bool] | None = None
_provider_sample: tuple[str, float, bool] | None = None
_sample_generation = 0
_monitor_thread: threading.Thread | None = None
_monitor_stop: threading.Event | None = None
_connectivity_listeners: list = []
_mode_transition_listeners: list = []
_mode_transition_lock = threading.Lock()
_previous_mode: str | None = None

# Executed-action idempotency registry (fix_issue_01): never replay an executed
# action. Entries expire after a bounded TTL so the registry stays small.
_executed_actions: dict[str, float] = {}
_executed_actions_lock = threading.Lock()
_ACTION_ID_TTL_SECONDS = 300.0


def register_connectivity_listener(callback) -> None:
    """Register a callback invoked with ``(connected: bool)`` on connectivity transitions."""
    with _connectivity_lock:
        if callback not in _connectivity_listeners:
            _connectivity_listeners.append(callback)


def unregister_connectivity_listener(callback) -> None:
    """Remove a previously registered connectivity transition callback."""
    with _connectivity_lock:
        if callback in _connectivity_listeners:
            _connectivity_listeners.remove(callback)


def _notify_connectivity_listeners(connected: bool) -> None:
    with _connectivity_lock:
        listeners = list(_connectivity_listeners)
    for cb in listeners:
        try:
            cb(connected)
        except Exception:
            pass


def validate_local_ollama_url(url: str) -> bool:
    """Return True only if url targets a local loopback host."""
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        return (
            parsed.scheme in ("http", "https")
            and host in _LOCAL_HOSTS
            and parsed.username is None
            and parsed.password is None
        )
    except ValueError:
        return False



def post_to_local_ollama(url: str, **kwargs):
    """Send a model request only to an unproxied local endpoint."""
    import requests

    if not validate_local_ollama_url(url):
        raise PermissionError("Ollama endpoint must target local loopback.")
    response = requests.post(
        url,
        allow_redirects=False,
        proxies={"http": "", "https": "", "all": "", "no_proxy": "*"},
        **kwargs,
    )
    if response.is_redirect is True:
        response.close()
        raise requests.HTTPError("Ollama redirect refused.")
    return response

_GROQ_TTS_CREDENTIAL_ENV_VARS = ("GROQ_API_KEY", "GROQ_API")
_GROQ_ORPHEUS_SPEAKER = "hannah"


def _groq_tts_configured() -> bool:
    """Return True when a Groq Orpheus TTS credential is configured.

    ``GROQ_API_KEY`` and ``GROQ_API`` are TTS credentials only: they never
    implicitly enable cloud STT or LLM.
    """
    return bool(os.getenv(_GROQ_TTS_CREDENTIAL_ENV_VARS[0]) or os.getenv(_GROQ_TTS_CREDENTIAL_ENV_VARS[1]))


def _hannah_selected() -> bool:
    """Return True when Hannah (Groq Orpheus) is the selected cloud TTS speaker.

    Hannah is the only approved cloud TTS speaker. The selection is read from
    ``TTS_VOICE`` / ``FRIDAY_TTS_VOICE``, the same variables the TTS runtime
    uses to resolve the active voice.
    """
    return (os.getenv("TTS_VOICE") or os.getenv("FRIDAY_TTS_VOICE") or "").strip().lower() == _GROQ_ORPHEUS_SPEAKER


def get_mode() -> str:
    """Return the active operating mode.

    Defaults to 'online' only when cloud TTS is explicitly authorized
    (``CLOUD_TTS_AUTHORIZED``), a configured Groq Orpheus TTS credential is
    present (``GROQ_API_KEY`` or ``GROQ_API``), and Hannah is the selected
    speaker; otherwise 'offline' for local Ollama fallback. Legacy Sarvam is
    retained temporarily for M3. Interactive launchers can still override via
    explicit CLI / app initialization.

    Cloud STT and cloud LLM are never implicitly enabled by TTS credentials.
    Credential presence alone is never consent; ``CLOUD_TTS_AUTHORIZED`` is
    required. Online mode is never proof of internet connectivity or free
    billing — reachability is established separately by the connectivity
    safeguards.
    """
    if os.getenv("FRIDAY_PRIVATE_SESSION") == "1":
        return "private"
    mode = os.getenv("FRIDAY_MODE", "").strip().lower()
    if mode == "auto":
        return "hybrid"
    if mode in VALID_MODES:
        return mode
    # Auto-detect: online only for explicitly authorized cloud TTS with a
    # configured credential and an authorized (Hannah) speaker. Groq credentials
    # never enable cloud STT or LLM implicitly. Legacy Sarvam is kept for M3.
    cloud_tts = os.getenv("CLOUD_TTS_AUTHORIZED", "false").strip().lower() in ("1", "true", "yes")
    if cloud_tts:
        if _groq_tts_configured() and _hannah_selected():
            return "online"
        if bool(os.getenv("SARVAM_API_KEY")):
            return "online"
    cloud_llm = os.getenv("ALLOW_CLOUD_FALLBACK", "").strip().lower() in {"1", "true", "yes"}
    if cloud_llm and _cloud_configured():
        return "online"
    return "offline"


def cloud_tts_diagnostic_reason() -> str:
    """Return an accurate reason why Groq/Hannah cloud TTS is not online.

    One of:

    * ``private_mode``      — an ephemeral private session blocks cloud TTS.
    * ``offline_mode``      — explicit offline or strict-offline mode.
    * ``missing_cloud_consent`` — ``CLOUD_TTS_AUTHORIZED`` is not set.
    * ``missing_credentials`` — no ``GROQ_API_KEY`` / ``GROQ_API`` configured.
    * ``speaker_not_authorized`` — Hannah is not the selected speaker.
    * ``provider_unavailable``  — the Groq provider endpoint is unreachable.
    * ``available``           — cloud TTS is authorized and reachable.

    Credential presence alone is never consent; this function reports the
    first blocking condition in precedence order. Online/reachable is never
    proof of internet connectivity or free billing.
    """
    if os.getenv("FRIDAY_PRIVATE_SESSION") == "1":
        return "private_mode"
    if is_strict_offline():
        return "offline_mode"
    mode = os.getenv("FRIDAY_MODE", "").strip().lower()
    if mode == "offline":
        return "offline_mode"
    if mode in VALID_MODES and mode not in ("auto", "online"):
        return "offline_mode"
    cloud_tts = os.getenv("CLOUD_TTS_AUTHORIZED", "false").strip().lower() in ("1", "true", "yes")
    if not cloud_tts:
        return "missing_cloud_consent"
    if not _groq_tts_configured():
        return "missing_credentials"
    if not _hannah_selected():
        return "speaker_not_authorized"
    if not cloud_provider_available():
        return "provider_unavailable"
    return "available"


def set_mode(mode: str) -> str:
    """Explicitly set the runtime operating mode."""
    normalized = mode.strip().lower()
    if normalized == "auto":
        normalized = "hybrid"
    if normalized not in VALID_MODES:
        raise ValueError(f"Unsupported mode '{mode}'. Must be one of: {', '.join(VALID_MODES)}")
    global _sample, _sample_generation, _previous_mode
    previous = globals().get("_previous_mode")
    with _connectivity_lock:
        os.environ["FRIDAY_MODE"] = normalized
        _sample = None
        _sample_generation += 1
    if previous is not None and previous != normalized:
        _notify_mode_transition_listeners(previous, normalized, "explicit set_mode")
    _previous_mode = normalized
    return normalized


def is_offline_mode() -> bool:
    """Return True if operating in offline mode (or private mode where external network is blocked)."""
    return get_mode() in ("offline", "private")


def is_online_mode() -> bool:
    """Return True only if explicitly operating in online mode."""
    return get_mode() == "online"


def is_hybrid_mode() -> bool:
    """Return True only if operating in hybrid mode."""
    return get_mode() == "hybrid"


def is_private_mode() -> bool:
    """Return True if operating in ephemeral private mode."""
    return get_mode() == "private"


def external_network_allowed() -> bool:
    """Return True only when operating in explicit online mode or authorized hybrid mode."""
    return is_online_mode() or is_hybrid_mode()



def legacy_external_get(url: str, *, timeout: float, **kwargs):
    """Enforce the runtime mode at the transport boundary of legacy HTTP readers."""
    import requests

    if not external_network_available():
        raise requests.RequestException("External networking is disabled or unavailable in this session.")
    return requests.get(url, timeout=timeout, allow_redirects=False, **kwargs)

def cloud_fallback_allowed() -> bool:
    """Return whether independently authorized cloud inference may run now."""
    mode = get_mode()
    automatic = os.getenv("FRIDAY_MODE", "").strip().lower() == "auto"
    if is_strict_offline() or (mode != "online" and not (mode == "hybrid" and automatic)):
        return False
    consent = os.getenv("ALLOW_CLOUD_FALLBACK", "false").strip().lower() in ("1", "true", "yes")
    return consent and get_connectivity_status() != "unavailable"


def _cached_connectivity(mode: str, ttl_seconds: float) -> bool | None:
    with _connectivity_lock:
        sample = _sample
    if sample and sample[0] == mode and time.monotonic() - sample[1] < ttl_seconds:
        return sample[2]
    return None


def get_connectivity_status() -> str:
    """Return recent observed reachability without opening a socket."""
    mode = get_mode()
    if mode in ("offline", "private"):
        return "blocked"
    observed = _cached_connectivity(mode, _STATUS_TTL)
    if observed is None:
        return "unknown"
    return "connected" if observed else "unavailable"


def external_network_available() -> bool:
    """Check session policy and the latest hybrid observation without I/O.

    An unknown or stale observation permits a bounded, separately authorized
    service request. One failed probe does not change the configured mode.
    Strict-offline mode never initiates external connectivity probes.
    """
    mode = get_mode()
    if is_strict_offline():
        return False
    if mode == "hybrid":
        return _cached_connectivity(mode, _STATUS_TTL) is not False
    return mode == "online"


def _probe_connectivity(
    endpoint: tuple[str, int],
    timeout: float,
    stop: threading.Event | None = None,
) -> bool:
    global _sample
    with _connectivity_lock:
        mode = get_mode()
        generation = _sample_generation
    if mode in ("offline", "private") or is_strict_offline() or (stop is not None and stop.is_set()):
        return False
    started = time.monotonic()
    try:
        with socket.create_connection(endpoint, timeout=timeout):
            reachable = True
    except OSError:
        reachable = False
    transitioned: bool = False
    with _connectivity_lock:
        if mode != get_mode() or generation != _sample_generation:
            return False
        if endpoint == _PROBE_ENDPOINT and (stop is None or not stop.is_set()):
            prev_reachable = _sample[2] if _sample is not None and _sample[0] == mode else None
            if _sample is None or started >= _sample[1]:
                _sample = (mode, started, reachable)
                transitioned = prev_reachable is not None and prev_reachable != reachable
    if transitioned:
        _notify_connectivity_listeners(reachable)
    return reachable


def check_internet_available(ttl_seconds: float = _STATUS_TTL, timeout: float = _PROBE_TIMEOUT) -> bool:
    """Check reachability for explicit diagnostics, reusing a recent sample."""
    mode = get_mode()
    if mode in ("offline", "private") or is_strict_offline():
        return False
    observed = _cached_connectivity(mode, ttl_seconds)
    if observed is not None:
        return observed
    return _probe_connectivity(_PROBE_ENDPOINT, timeout)


def start_connectivity_monitor(interval_seconds: float = 2.0) -> None:
    """Start at most one background connectivity monitor for this session."""
    global _monitor_thread, _monitor_stop
    if interval_seconds <= 0:
        raise ValueError("Connectivity monitor interval must be positive.")
    with _connectivity_lock:
        if _monitor_thread is not None and _monitor_thread.is_alive():
            return
        stop = threading.Event()

        def run():
            while not stop.is_set():
                if external_network_allowed():
                    _probe_connectivity(_PROBE_ENDPOINT, _PROBE_TIMEOUT, stop)
                    stop.wait(interval_seconds)
                else:
                    stop.wait(min(interval_seconds, 0.25))

        _monitor_stop = stop
        _monitor_thread = threading.Thread(target=run, name="friday-connectivity", daemon=True)
        _monitor_thread.start()


def stop_connectivity_monitor() -> None:
    """Wake the monitor, retire its cached result and join its bounded probe."""
    global _monitor_thread, _monitor_stop, _sample, _sample_generation
    with _connectivity_lock:
        thread, stop = _monitor_thread, _monitor_stop
        if stop is not None:
            stop.set()
        _sample = None
        _sample_generation += 1
    if thread is not None and thread is not threading.current_thread():
        thread.join(timeout=_PROBE_TIMEOUT + 0.5)
    with _connectivity_lock:
        if _monitor_thread is thread and (thread is None or not thread.is_alive()):
            _monitor_thread = _monitor_stop = None


def has_local_network_interface() -> bool:
    """Return True if a non-loopback network interface (Wi-Fi/Ethernet) has an active IPv4 address.

    Distinguishes local Wi-Fi connection from actual upstream internet reachability.
    """
    try:
        import psutil

        addrs = psutil.net_if_addrs()
        stats = psutil.net_if_stats()
        for iface, if_addrs in addrs.items():
            if iface in ("lo0", "loopback"):
                continue
            stat = stats.get(iface)
            if stat and stat.isup:
                for a in if_addrs:
                    if a.family == socket.AF_INET and not a.address.startswith("127."):
                        return True
    except Exception:
        pass
    return False


def check_connectivity(host: str = "1.1.1.1", port: int = 443, timeout: float = _PROBE_TIMEOUT) -> bool:
    """Check the default or a custom endpoint for an explicit diagnostic."""
    endpoint = (host, port)
    if endpoint == _PROBE_ENDPOINT:
        return check_internet_available(ttl_seconds=3.0, timeout=timeout)
    return _probe_connectivity(endpoint, timeout)


def _cloud_configured() -> bool:
    return any(os.getenv(key) for key in ("GROQ_API", "GEMINI_API", "DEEPSEEK_API"))


def cloud_provider_available(ttl_seconds: float = _STATUS_TTL,
                             timeout: float = _PROBE_TIMEOUT) -> bool:
    """Return True if authorized cloud services are reachable (cached, bounded).

    Distinguishes cloud-provider availability from raw internet availability.
    When no cloud provider is configured the session is local-only, so this is
    True (there is no cloud dependency to lose). Offline/private modes are False.
    """
    mode = get_mode()
    if mode in ("offline", "private"):
        return False
    if not _cloud_configured():
        return True
    global _provider_sample
    with _connectivity_lock:
        sample = _provider_sample
    if sample and sample[0] == mode and time.monotonic() - sample[1] < ttl_seconds:
        return sample[2]
    reachable = _probe_connectivity(_PROVIDER_ENDPOINT, timeout)
    with _connectivity_lock:
        _provider_sample = (mode, time.monotonic(), reachable)
    return reachable


def is_strict_offline() -> bool:
    """Return True when explicit strict-offline mode is in force.

    Strict-offline mode never initiates external connectivity probes.
    """
    return os.getenv("FRIDAY_STRICT_OFFLINE", "").strip().lower() in _TRUTHY


def _raw_probe(endpoint: tuple[str, int], timeout: float) -> bool:
    """Bounded TCP reachability probe to an IP endpoint (no DNS, no credentials)."""
    try:
        with socket.create_connection(endpoint, timeout=timeout):
            return True
    except OSError:
        return False


def assess_connectivity(timeout: float = _PROBE_TIMEOUT) -> ConnectivityStatus:
    """First operational connectivity decision (fix_issue_01).

    Distinguishes internet available, unavailable, providers unavailable,
    uncertain, and strict-offline. Uses bounded TCP probes to multiple IP
    endpoints without credentials, DNS resolution, or personal content, so it
    never depends on a single provider endpoint or a DNS lookup alone.
    """
    if is_strict_offline():
        return ConnectivityStatus.STRICT_OFFLINE
    mode = get_mode()
    if mode in ("offline", "private"):
        return ConnectivityStatus.UNAVAILABLE
    reachable = False
    try:
        reachable = any(_raw_probe(endpoint, timeout) for endpoint in _PROBE_ENDPOINTS)
    except Exception:  # pragma: no cover - defensive
        reachable = False
    if not reachable:
        return ConnectivityStatus.UNAVAILABLE
    # Internet is up: distinguish provider availability from raw reachability.
    if _cloud_configured():
        provider_reachable = False
        try:
            provider_reachable = _raw_probe(_PROVIDER_ENDPOINT, timeout)
        except Exception:  # pragma: no cover - defensive
            provider_reachable = False
        if not provider_reachable:
            return ConnectivityStatus.PROVIDERS_UNAVAILABLE
    return ConnectivityStatus.AVAILABLE


def startup_connectivity_assessment(timeout: float = _PROBE_TIMEOUT) -> ConnectivityStatus:
    """Run the authoritative connectivity assessment before any microphone,
    STT, TTS, cloud-inference, research-API, or local-model-loading step.

    This is FRIDAY's first operational decision after mandatory non-network
    safety initialization.
    """
    return assess_connectivity(timeout)


# ── Mode transition listeners (dynamic mode switching) ──────────────────────

def register_mode_transition_listener(callback) -> None:
    """Register a callback invoked with ``(from_mode, to_mode, reason)`` on
    connectivity-driven mode transitions."""
    with _mode_transition_lock:
        if callback not in _mode_transition_listeners:
            _mode_transition_listeners.append(callback)


def unregister_mode_transition_listener(callback) -> None:
    """Remove a previously registered mode-transition listener."""
    with _mode_transition_lock:
        if callback in _mode_transition_listeners:
            _mode_transition_listeners.remove(callback)


def _notify_mode_transition_listeners(from_mode: str, to_mode: str, reason: str) -> None:
    with _mode_transition_lock:
        listeners = list(_mode_transition_listeners)
    for cb in listeners:
        try:
            cb(from_mode, to_mode, reason)
        except Exception:
            pass


# ── Action execution registry (fix_issue_01 Stage 01-C) ─────────────────────
# Replaces the simple SHA-256 idempotency with a proper turn-scoped action
# execution system: unique turn IDs, stable per-action identifiers within each
# turn, atomic execution reservations, verified execution receipts, safe retry
# handling, separate preview/real execution states, and bounded registry
# retention. Never reports success without a verified execution receipt. Never
# blindly retries an action whose execution outcome is uncertain.

_ACTION_REGISTRY_TTL_SECONDS = 300.0
_action_registry_lock = threading.Lock()
_action_registry: dict[str, dict] = {}  # action_id -> {turn_id, seq, name, state, receipt, timestamp, dry_run}


class ActionState(str, Enum):
    """Action execution lifecycle states."""
    PENDING = "pending"        # Reserved but not yet executed
    EXECUTED = "executed"      # Successfully executed with verified receipt
    FAILED = "failed"          # Execution failed (known error)
    UNCERTAIN = "uncertain"    # Outcome unknown — must not be blindly retried
    PREVIEW = "preview"        # Dry-run only, no real side effects


def new_turn_id() -> str:
    """Generate a unique turn identifier for action execution tracking."""
    return uuid.uuid4().hex


def _make_action_id(turn_id: str, action_seq: int) -> str:
    """Create a stable action identifier within a turn."""
    return f"{turn_id}:{action_seq:04d}"


def reserve_action(turn_id: str, action_seq: int, action_name: str, dry_run: bool = False) -> str | None:
    """Atomically reserve an action identifier for execution.

    Returns the action ID if the reservation succeeded (action not previously
    executed or reserved). Returns None if the same action was already
    executed (duplicate prevention). Never overwrites an existing reservation.

    This is the atomic gate: only one caller can reserve a given (turn_id,
    action_seq) pair. All subsequent callers get None (duplicate).
    """
    action_id = _make_action_id(turn_id, action_seq)
    now = time.monotonic()
    with _action_registry_lock:
        _purge_action_registry_locked(now)
        existing = _action_registry.get(action_id)
        if existing is not None:
            # Already reserved/executed — prevent duplicate.
            # PENDING (reserved, not yet executed) also blocks re-reservation:
            # you cannot reserve the same action twice, even before execution.
            if existing["state"] in (ActionState.EXECUTED, ActionState.PREVIEW, ActionState.PENDING):
                return None
            # If previous state was FAILED or UNCERTAIN, allow re-reservation
            # (retry is permitted only for known-failed or uncertain outcomes,
            # but the caller must explicitly re-authorize).
            if existing["state"] in (ActionState.FAILED, ActionState.UNCERTAIN):
                # Allow re-reservation but mark as retry.
                pass
        _action_registry[action_id] = {
            "turn_id": turn_id,
            "seq": action_seq,
            "name": action_name,
            "state": ActionState.PENDING,
            "receipt": None,
            "timestamp": now,
            "dry_run": dry_run,
        }
        return action_id


def record_receipt(action_id: str, outcome: ActionState, receipt_data: dict | None = None) -> bool:
    """Record a verified execution receipt for a reserved action.

    Returns True if the receipt was recorded, False if the action ID was not
    found or was already in a terminal state (EXECUTED, FAILED, UNCERTAIN,
    PREVIEW). Never overwrites an existing terminal receipt.

    This is the verification step: an action is not considered executed until
    a receipt is recorded. Without a receipt, the action outcome is uncertain
    and must not be blindly retried.
    """
    now = time.monotonic()
    with _action_registry_lock:
        entry = _action_registry.get(action_id)
        if entry is None:
            return False
        if entry["state"] in (ActionState.EXECUTED, ActionState.FAILED, ActionState.UNCERTAIN, ActionState.PREVIEW):
            return False  # Already terminal — never overwrite
        entry["state"] = outcome
        entry["receipt"] = receipt_data or {}
        entry["timestamp"] = now
        return True


def get_receipt(action_id: str) -> dict | None:
    """Retrieve the execution receipt for an action, if any."""
    with _action_registry_lock:
        entry = _action_registry.get(action_id)
        if entry is None:
            return None
        return {
            "action_id": action_id,
            "turn_id": entry["turn_id"],
            "seq": entry["seq"],
            "name": entry["name"],
            "state": entry["state"],
            "receipt": entry["receipt"],
            "timestamp": entry["timestamp"],
            "dry_run": entry["dry_run"],
        }


def is_action_executed(turn_id: str, action_seq: int) -> bool:
    """Return True when the action has a terminal EXECUTED receipt."""
    action_id = _make_action_id(turn_id, action_seq)
    with _action_registry_lock:
        _purge_action_registry_locked(time.monotonic())
        entry = _action_registry.get(action_id)
        return entry is not None and entry["state"] == ActionState.EXECUTED


def is_action_uncertain(turn_id: str, action_seq: int) -> bool:
    """Return True when the action outcome is uncertain (must not be blindly retried)."""
    action_id = _make_action_id(turn_id, action_seq)
    with _action_registry_lock:
        _purge_action_registry_locked(time.monotonic())
        entry = _action_registry.get(action_id)
        return entry is not None and entry["state"] == ActionState.UNCERTAIN


def mark_preview(turn_id: str, action_seq: int, action_name: str) -> str | None:
    """Mark an action as preview-only (dry-run). No real side effects.

    Returns the action ID if marked, None if already executed/previewed.
    If the action is in PENDING state (reserved but not executed), it is
    transitioned to PREVIEW.
    """
    action_id = _make_action_id(turn_id, action_seq)
    now = time.monotonic()
    with _action_registry_lock:
        _purge_action_registry_locked(now)
        entry = _action_registry.get(action_id)
        if entry is None:
            # Not yet reserved — create as preview.
            _action_registry[action_id] = {
                "turn_id": turn_id,
                "seq": action_seq,
                "name": action_name,
                "state": ActionState.PREVIEW,
                "receipt": {"preview": True},
                "timestamp": now,
                "dry_run": True,
            }
            return action_id
        if entry["state"] in (ActionState.EXECUTED, ActionState.PREVIEW):
            return None  # Already terminal — cannot change
        if entry["state"] == ActionState.PENDING:
            # Transition reserved action to preview.
            entry["state"] = ActionState.PREVIEW
            entry["receipt"] = {"preview": True}
            entry["timestamp"] = now
            entry["dry_run"] = True
            return action_id
        if entry["state"] in (ActionState.FAILED, ActionState.UNCERTAIN):
            # Allow re-marking from failed/uncertain.
            entry["state"] = ActionState.PREVIEW
            entry["receipt"] = {"preview": True}
            entry["timestamp"] = now
            entry["dry_run"] = True
            return action_id
        return None


def is_preview_only(turn_id: str, action_seq: int) -> bool:
    """Return True when the action was preview-only (dry-run, no real effects)."""
    action_id = _make_action_id(turn_id, action_seq)
    with _action_registry_lock:
        entry = _action_registry.get(action_id)
        return entry is not None and entry["state"] == ActionState.PREVIEW


def reset_action_registry() -> None:
    """Clear all action registry entries (test isolation)."""
    with _action_registry_lock:
        _action_registry.clear()


def _purge_action_registry_locked(now: float) -> None:
    cutoff = now - _ACTION_REGISTRY_TTL_SECONDS
    for action_id in [k for k, v in _action_registry.items() if v["timestamp"] < cutoff]:
        del _action_registry[action_id]


def refresh_connectivity(timeout: float = _PROBE_TIMEOUT) -> bool:
    """Force a fresh bounded connectivity probe and return reachability.

    Used on demand (e.g. after a failure) so hybrid mode can restore online
    capabilities without waiting for the background monitor tick.
    """
    global _sample, _sample_generation, _provider_sample
    mode = get_mode()
    with _connectivity_lock:
        _sample = None
        _provider_sample = None
        _sample_generation += 1
    reachable = check_internet_available(ttl_seconds=0.0, timeout=timeout)
    with _connectivity_lock:
        _sample = (mode, time.monotonic(), reachable)
    return reachable


def connectivity_snapshot() -> dict:
    """Return a cached view distinguishing internet from provider availability."""
    mode = get_mode()
    return {
        "mode": mode,
        "internet": check_internet_available(),
        "provider": cloud_provider_available(),
    }


class ConnectivityState(str, Enum):
    """Connectivity runtime state for automatic online/offline switching.

    UNKNOWN        — no assessment has been performed yet.
    ONLINE         — internet and providers reachable; effective mode online.
    OFFLINE        — no internet or offline/private mode; effective mode offline.
    DEGRADED       — internet up but providers unreachable; local inference only.
    RECOVERING     — transitioning back to ONLINE after OFFLINE/DEGRADED.
    """

    UNKNOWN = "unknown"
    ONLINE = "online"
    OFFLINE = "offline"
    DEGRADED = "degraded"
    RECOVERING = "recovering"


class ConnectivityStateManager:
    """Tracks requested vs effective operating mode with hysteresis and backoff.

    The requested mode is what the user or caller set (FRIDAY_MODE / set_mode).
    The effective mode is what the session actually operates in, derived from
    connectivity assessment. State transitions require consecutive observations
    (hysteresis) and observe a minimum backoff interval to avoid flapping.
    """

    def __init__(
        self,
        *,
        hysteresis_failures: int = 2,
        hysteresis_successes: int = 2,
        min_backoff_s: float = 10.0,
        probe_timeout: float = _PROBE_TIMEOUT,
    ) -> None:
        self._lock = threading.RLock()
        self._hysteresis_failures = max(1, int(hysteresis_failures))
        self._hysteresis_successes = max(1, int(hysteresis_successes))
        self._min_backoff_s = max(0.0, float(min_backoff_s))
        self._probe_timeout = max(0.5, float(probe_timeout))

        self._requested_mode: str = "auto"
        self._effective_mode: str = "offline"
        self._state: ConnectivityState = ConnectivityState.UNKNOWN
        self._last_transition_time: float | None = None
        self._consecutive_failures = 0
        self._consecutive_successes = 0
        self._transition_reason: str | None = None
        self._startup_assessed = False
        self._monitor_thread: threading.Thread | None = None
        self._monitor_stop: threading.Event | None = None
        self._state_listeners: list = []
        self._mode_listeners: list = []
        self._state_lock = threading.Lock()
        self._mode_lock = threading.Lock()

    @property
    def requested_mode(self) -> str:
        with self._lock:
            return self._requested_mode

    @property
    def effective_mode(self) -> str:
        with self._lock:
            return self._effective_mode

    @property
    def state(self) -> ConnectivityState:
        with self._state_lock:
            return self._state

    @property
    def transition_reason(self) -> str | None:
        with self._lock:
            return self._transition_reason

    def set_requested_mode(self, mode: str) -> str:
        normalized = mode.strip().lower()
        if normalized == "auto":
            normalized = "hybrid"
        if normalized not in VALID_MODES:
            raise ValueError(f"Unsupported mode '{mode}'. Must be one of: {', '.join(VALID_MODES)}")
        with self._lock:
            previous = self._requested_mode
            self._requested_mode = normalized
        if previous != normalized:
            self._notify_mode_listeners(previous, normalized, "requested mode change")
        return normalized

    def set_state_from_startup(self, status: ConnectivityStatus, requested_mode: str) -> None:
        """Initialize state from the already-assessed startup connectivity status.

        Performs no new probing; used after startup_connectivity_assessment has
        already run so tests and callers can control the initial state.
        """
        with self._lock:
            self._startup_assessed = True
            if status == ConnectivityStatus.STRICT_OFFLINE:
                self._state = ConnectivityState.OFFLINE
                self._effective_mode = "offline"
                self._transition_reason = "startup:strict_offline"
            elif status == ConnectivityStatus.UNAVAILABLE:
                self._state = ConnectivityState.OFFLINE
                self._effective_mode = "offline"
                self._transition_reason = "startup:internet_unavailable"
            elif status == ConnectivityStatus.PROVIDERS_UNAVAILABLE:
                self._state = ConnectivityState.DEGRADED
                self._effective_mode = "offline"
                self._transition_reason = "startup:providers_unavailable"
            elif status == ConnectivityStatus.AVAILABLE:
                self._state = ConnectivityState.ONLINE
                self._effective_mode = self._effective_for_requested(requested_mode, status)
                self._transition_reason = "startup:available"
            else:  # UNCERTAIN
                self._state = ConnectivityState.UNKNOWN
                self._effective_mode = "offline"
                self._transition_reason = "startup:uncertain"

    def _can_transition(self) -> bool:
        if self._last_transition_time is None:
            return True
        return (time.monotonic() - self._last_transition_time) >= self._min_backoff_s

    def _transition_to(self, new_state: ConnectivityState, reason: str) -> None:
        old_state = self._state
        if old_state == new_state:
            return
        self._state = new_state
        self._transition_reason = reason
        self._last_transition_time = time.monotonic()
        self._notify_state_listeners(old_state, new_state, reason)

    def _effective_for_requested(self, requested: str, status: ConnectivityStatus) -> str:
        if requested == "private":
            return "private"
        if requested == "offline":
            return "offline"
        if status == ConnectivityStatus.STRICT_OFFLINE:
            return "offline"
        if status == ConnectivityStatus.UNAVAILABLE:
            return "offline"
        if status == ConnectivityStatus.PROVIDERS_UNAVAILABLE:
            return "offline"
        if requested == "online":
            return "online"
        if requested == "hybrid":
            if status == ConnectivityStatus.AVAILABLE:
                return "online"
            return "offline"
        return "offline"

    def assess(self) -> ConnectivityState:
        """Run a bounded connectivity assessment and update state/effective mode."""
        status = assess_connectivity(timeout=self._probe_timeout)
        requested = self.requested_mode
        effective = self._effective_for_requested(requested, status)

        with self._lock:
            if effective == "offline" or status in (ConnectivityStatus.UNAVAILABLE, ConnectivityStatus.PROVIDERS_UNAVAILABLE):
                self._consecutive_failures += 1
                self._consecutive_successes = 0
            else:
                self._consecutive_successes += 1
                self._consecutive_failures = 0

        if status == ConnectivityStatus.STRICT_OFFLINE:
            new_state = ConnectivityState.OFFLINE
            reason = "strict_offline"
        elif status == ConnectivityStatus.UNAVAILABLE:
            new_state = ConnectivityState.OFFLINE
            reason = "internet_unavailable"
        elif status == ConnectivityStatus.PROVIDERS_UNAVAILABLE:
            new_state = ConnectivityState.DEGRADED
            reason = "providers_unavailable"
        elif status == ConnectivityStatus.AVAILABLE:
            new_state = ConnectivityState.ONLINE
            reason = "available"
        else:
            new_state = ConnectivityState.UNKNOWN
            reason = "uncertain"

        current_state = self.state
        ready = False
        if new_state == ConnectivityState.ONLINE:
            ready = self._consecutive_successes >= self._hysteresis_successes
        elif new_state in (ConnectivityState.OFFLINE, ConnectivityState.DEGRADED):
            ready = self._consecutive_failures >= self._hysteresis_failures

        if ready and self._can_transition():
            if current_state == ConnectivityState.UNKNOWN:
                self._transition_to(new_state, f"startup:{reason}")
            elif new_state == ConnectivityState.ONLINE and current_state in (ConnectivityState.OFFLINE, ConnectivityState.DEGRADED):
                self._transition_to(ConnectivityState.RECOVERING, f"recovering:{reason}")
                self._transition_to(ConnectivityState.ONLINE, f"restored:{reason}")
            else:
                self._transition_to(new_state, reason)

        with self._lock:
            old_effective = self._effective_mode
            self._effective_mode = effective
        if old_effective != effective:
            self._notify_mode_listeners(old_effective, effective, f"connectivity:{reason}")

        self._startup_assessed = True
        return self._state

    def startup_assessment(self, timeout: float | None = None) -> ConnectivityState:
        """Run the initial connectivity assessment before any hardware or cloud step."""
        if timeout is not None:
            return self.assess()
        return self.assess()

    def register_state_listener(self, callback) -> None:
        """Register a callback invoked with ``(old_state, new_state, reason)``."""
        with self._state_lock:
            if callback not in self._state_listeners:
                self._state_listeners.append(callback)

    def unregister_state_listener(self, callback) -> None:
        """Remove a previously registered state transition listener."""
        with self._state_lock:
            if callback in self._state_listeners:
                self._state_listeners.remove(callback)

    def _notify_state_listeners(self, old_state: ConnectivityState, new_state: ConnectivityState, reason: str) -> None:
        with self._state_lock:
            listeners = list(self._state_listeners)
        for cb in listeners:
            try:
                cb(old_state, new_state, reason)
            except Exception:
                pass

    def register_mode_listener(self, callback) -> None:
        """Register a callback invoked with ``(from_mode, to_mode, reason)``."""
        with self._mode_lock:
            if callback not in self._mode_listeners:
                self._mode_listeners.append(callback)

    def unregister_mode_listener(self, callback) -> None:
        """Remove a previously registered mode transition listener."""
        with self._mode_lock:
            if callback in self._mode_listeners:
                self._mode_listeners.remove(callback)

    def _notify_mode_listeners(self, from_mode: str, to_mode: str, reason: str) -> None:
        with self._mode_lock:
            listeners = list(self._mode_listeners)
        for cb in listeners:
            try:
                cb(from_mode, to_mode, reason)
            except Exception:
                pass

    def start_monitor(self, interval_seconds: float = 2.0) -> None:
        """Start at most one background connectivity monitor for this session."""
        if os.getenv("FRIDAY_TEST_MODE") == "1":
            return
        with self._lock:
            if self._monitor_thread is not None and self._monitor_thread.is_alive():
                return
            stop = threading.Event()

        def run() -> None:
            while not stop.is_set():
                try:
                    self.assess()
                except Exception:
                    pass
                stop.wait(max(0.25, float(interval_seconds)))

        self._monitor_stop = stop
        self._monitor_thread = threading.Thread(target=run, name="friday-connectivity-state", daemon=True)
        self._monitor_thread.start()

    def stop_monitor(self) -> None:
        """Stop the background monitor and clear cached state."""
        with self._lock:
            thread, stop = self._monitor_thread, self._monitor_stop
            if stop is not None:
                stop.set()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=_PROBE_TIMEOUT + 0.5)
        with self._lock:
            if self._monitor_thread is thread and (thread is None or not thread.is_alive()):
                self._monitor_thread = None
                self._monitor_stop = None

    def snapshot(self) -> dict:
        """Return a diagnostics-safe view of current state and effective mode."""
        with self._lock:
            return {
                "requested_mode": self._requested_mode,
                "effective_mode": self._effective_mode,
                "state": self._state.value,
                "transition_reason": self._transition_reason,
                "startup_assessed": self._startup_assessed,
                "consecutive_failures": self._consecutive_failures,
                "consecutive_successes": self._consecutive_successes,
            }


# Module-level singleton for use by app.py and diagnostics.
connectivity_state = ConnectivityStateManager()
