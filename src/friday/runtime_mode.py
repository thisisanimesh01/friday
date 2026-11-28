"""Runtime operating mode and cloud-fallback policy for Friday (Milestone 8.1)."""

from __future__ import annotations

import os
from urllib.parse import urlparse

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
VALID_MODES = ("offline", "online", "hybrid", "private")


def validate_local_ollama_url(url: str) -> bool:
    """Return True only if url targets a local loopback host."""
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        return parsed.scheme in ("http", "https") and host in _LOCAL_HOSTS
    except ValueError:
        return False


def get_mode() -> str:
    """Return the active operating mode.

    Defaults to 'offline' unless explicitly set to 'online', 'hybrid', or 'private'.
    """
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
    return is_online_mode()


def cloud_fallback_allowed() -> bool:
    """Return True only if online mode is active AND cloud fallback is explicitly enabled."""
    if not is_online_mode():
        return False
    return os.getenv("ALLOW_CLOUD_FALLBACK", "false").strip().lower() in ("1", "true", "yes")


def check_connectivity(host: str = "1.1.1.1", port: int = 443, timeout: float = 1.5) -> bool:
    """Check internet connectivity; never probes external hosts in offline or private mode."""
    if not external_network_allowed():
        return False
    import socket

    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False
