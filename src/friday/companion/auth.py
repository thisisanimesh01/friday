"""Device pairing registry, HMAC verification, and per-device rate limiting."""

from __future__ import annotations

import hmac
import time
from collections import deque
from dataclasses import dataclass
from threading import Lock

from friday.companion.protocol import compute_auth_mac


@dataclass
class DeviceCredential:
    device_id: str
    secret: bytes
    revoked: bool = False


class DeviceRegistry:
    def __init__(self, max_requests_per_minute: int = 20) -> None:
        self._lock = Lock()
        self._devices: dict[str, DeviceCredential] = {}
        self._rate_windows: dict[str, deque[float]] = {}
        self._max_rpm = max(1, max_requests_per_minute)

    def pair_device(self, device_id: str, secret: bytes) -> None:
        if not device_id or not secret:
            raise ValueError("device_id and secret must be non-empty")
        with self._lock:
            self._devices[device_id] = DeviceCredential(device_id=device_id, secret=secret, revoked=False)

    def revoke_device(self, device_id: str) -> bool:
        with self._lock:
            cred = self._devices.get(device_id)
            if cred is None:
                return False
            cred.revoked = True
            return True

    def is_paired(self, device_id: str) -> bool:
        with self._lock:
            cred = self._devices.get(device_id)
            return cred is not None and not cred.revoked

    def verify_auth(self, device_id: str, nonce: bytes, session_id: int, mac: bytes) -> bool:
        if len(mac) != 32 or len(nonce) != 16:
            return False
        with self._lock:
            cred = self._devices.get(device_id)
            if cred is None or cred.revoked:
                return False
            expected = compute_auth_mac(cred.secret, nonce, session_id, device_id)
            return hmac.compare_digest(expected, mac)

    def allow_request(self, device_id: str, now_s: float | None = None) -> bool:
        ts = time.monotonic() if now_s is None else now_s
        with self._lock:
            win = self._rate_windows.setdefault(device_id, deque())
            while win and (ts - win[0]) >= 60.0:
                win.popleft()
            if len(win) >= self._max_rpm:
                return False
            win.append(ts)
            return True
