"""Device pairing registry, mutual HMAC verification, key rotation, and rate limiting."""

from __future__ import annotations

import hmac
import time
from collections import deque
from dataclasses import dataclass
from threading import Lock

from friday.companion.protocol import compute_mutual_auth_mac, derive_session_key


@dataclass
class DeviceCredential:
    device_id: str
    secret: bytes
    revoked: bool = False
    key_version: int = 1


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
            self._devices[device_id] = DeviceCredential(device_id=device_id, secret=secret, revoked=False, key_version=1)

    def rotate_device_secret(self, device_id: str, new_secret: bytes) -> int | None:
        if not device_id or not new_secret:
            raise ValueError("device_id and new_secret must be non-empty")
        with self._lock:
            cred = self._devices.get(device_id)
            if cred is None or cred.revoked:
                return None
            cred.secret = new_secret
            cred.key_version += 1
            return cred.key_version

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

    def verify_and_derive_session(
        self,
        device_id: str,
        server_nonce: bytes,
        client_nonce: bytes,
        session_id: int,
        client_mac: bytes,
    ) -> tuple[bytes, bytes] | None:
        """Verify C2S MAC and return (server_mac, session_key) or None on failure."""
        if len(client_mac) != 32 or len(server_nonce) != 16 or len(client_nonce) != 16:
            return None
        with self._lock:
            cred = self._devices.get(device_id)
            if cred is None or cred.revoked:
                return None
            expected = compute_mutual_auth_mac(
                cred.secret, b"C2S", server_nonce, client_nonce, session_id, device_id
            )
            if not hmac.compare_digest(expected, client_mac):
                return None
            server_mac = compute_mutual_auth_mac(
                cred.secret, b"S2C", server_nonce, client_nonce, session_id, device_id
            )
            session_key = derive_session_key(cred.secret, server_nonce, client_nonce, session_id)
            return server_mac, session_key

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
