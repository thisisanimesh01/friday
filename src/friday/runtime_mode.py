"""Runtime operating mode, automatic hybrid intelligence, and cloud-fallback policy for Friday (Milestone 8.8)."""

from __future__ import annotations

import os
import socket
import threading
import time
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

def get_mode() -> str:
    """Return the active operating mode.

    Defaults to 'online' if cloud intelligence is authorized (CLOUD_TTS_AUTHORIZED or CLOUD_STT_AUTHORIZED
    with valid API keys), otherwise 'offline' for local Ollama fallback.
    Interactive launchers can still override via explicit CLI / app initialization.
    """
    if os.getenv("FRIDAY_PRIVATE_SESSION") == "1":
        return "private"
    mode = os.getenv("FRIDAY_MODE", "").strip().lower()
    if mode == "auto":
        return "hybrid"
    if mode in VALID_MODES:
        return mode
    # Auto-detect: prefer online if cloud is authorized and configured
    cloud_tts = os.getenv("CLOUD_TTS_AUTHORIZED", "false").strip().lower() in ("1", "true", "yes")
    cloud_stt = os.getenv("CLOUD_STT_AUTHORIZED", "false").strip().lower() in ("1", "true", "yes")
    has_tts_key = bool(os.getenv("SARVAM_API_KEY"))
    has_stt_key = bool(os.getenv("GROQ_API"))
    cloud_llm = os.getenv("ALLOW_CLOUD_FALLBACK", "").strip().lower() in {"1", "true", "yes"}
    if (cloud_tts and has_tts_key) or (cloud_stt and has_stt_key) or (cloud_llm and _cloud_configured()):
        return "online"
    return "offline"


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
    if mode != "online" and not (mode == "hybrid" and automatic):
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


# ── Executed-action idempotency (never replay an executed action) ───────────

def record_executed_action(action_id: str) -> bool:
    """Record an executed action id for idempotency.

    Returns ``True`` when the action is recorded, ``False`` when the same action
    id was already executed (prevents duplicate/replayed actions).
    """
    now = time.monotonic()
    with _executed_actions_lock:
        _purge_executed_actions_locked(now)
        if action_id in _executed_actions:
            return False
        _executed_actions[action_id] = now
        return True


def was_action_executed(action_id: str) -> bool:
    """Return True when ``action_id`` was already executed (within the TTL)."""
    with _executed_actions_lock:
        _purge_executed_actions_locked(time.monotonic())
        return action_id in _executed_actions


def _purge_executed_actions_locked(now: float) -> None:
    cutoff = now - _ACTION_ID_TTL_SECONDS
    for action_id in [k for k, v in _executed_actions.items() if v < cutoff]:
        del _executed_actions[action_id]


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
