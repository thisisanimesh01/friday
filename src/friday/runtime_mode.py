"""Runtime operating mode, automatic hybrid intelligence, and cloud-fallback policy for Friday (Milestone 8.8)."""

from __future__ import annotations

import os
import socket
from urllib.parse import urlparse

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
VALID_MODES = ("offline", "online", "hybrid", "private")

# Last on-demand connectivity cache to prevent repetitive socket checks within a brief window (e.g. 5s)
_last_conn_check: float = 0.0
_last_conn_result: bool = False
_last_wifi_result: bool = False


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

    Defaults to 'offline' if environment variable FRIDAY_MODE is not set.
    Interactive dry-runs/launchers default to 'hybrid' via explicit CLI / app initialization.
    """
    if os.getenv("FRIDAY_PRIVATE_SESSION") == "1":
        return "private"
    mode = os.getenv("FRIDAY_MODE", "offline").strip().lower()
    if mode in VALID_MODES:
        return mode
    return "offline"


def set_mode(mode: str) -> str:
    """Explicitly set the runtime operating mode."""
    normalized = mode.strip().lower()
    if normalized == "auto":
        normalized = "offline"
    if normalized not in VALID_MODES:
        raise ValueError(f"Unsupported mode '{mode}'. Must be one of: {', '.join(VALID_MODES)}")
    os.environ["FRIDAY_MODE"] = normalized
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

    if not external_network_allowed():
        raise requests.RequestException("External networking is disabled in this session.")
    return requests.get(url, timeout=timeout, allow_redirects=False, **kwargs)

def cloud_fallback_allowed() -> bool:
    """Return True only if online mode is active AND cloud fallback is explicitly enabled."""
    if not is_online_mode():
        return False
    return os.getenv("ALLOW_CLOUD_FALLBACK", "false").strip().lower() in ("1", "true", "yes")


_net_cache = {"ts": 0.0, "ok": False}


def check_internet_available(ttl_seconds: float = 15.0, timeout: float = 1.5) -> bool:
    """Lightweight cached internet reachability check (non-blocking for local queries)."""
    import socket
    import time

    if is_offline_mode():
        return False
    now = time.monotonic()
    if now - _net_cache["ts"] < ttl_seconds:
        return bool(_net_cache["ok"])
    try:
        with socket.create_connection(("1.1.1.1", 53), timeout=timeout):
            _net_cache["ok"] = True
    except OSError:
        _net_cache["ok"] = False
    _net_cache["ts"] = now
    return bool(_net_cache["ok"])


_monitor_started = False


def start_connectivity_monitor(interval_seconds: float = 15.0) -> None:
    """Start a background daemon thread that refreshes internet reachability."""
    global _monitor_started
    if _monitor_started:
        return
    _monitor_started = True
    import threading
    import time

    def _loop():
        while True:
            try:
                check_internet_available(ttl_seconds=0.0)
            except Exception:
                pass
            time.sleep(interval_seconds)

    threading.Thread(target=_loop, daemon=True).start()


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


def check_connectivity(host: str = "1.1.1.1", port: int = 443, timeout: float = 1.0) -> bool:
    """On-demand internet reachability check.

    - Returns False immediately in offline or private mode without socket probe.
    - Caches result for up to 3 seconds to avoid redundant socket handshakes within a single conversational turn.
    """
    global _last_conn_check, _last_conn_result

    if not external_network_allowed():
        return False

    import time

    now = time.monotonic()
    if (now - _last_conn_check) < 3.0:
        return _last_conn_result

    try:
        with socket.create_connection((host, port), timeout=timeout):
            _last_conn_result = True
    except OSError:
        _last_conn_result = False

    _last_conn_check = now
    return _last_conn_result

