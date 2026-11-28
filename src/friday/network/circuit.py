"""Circuit Breaker & Connectivity Assessment for External Capabilities (Milestone 8.6).

Features:
- On-demand connectivity verification (zero background polling).
- Circuit breaker state machine: CLOSED (normal), OPEN (tripped due to errors), HALF_OPEN (probing).
- Failure tracking with error categorization: DNS, timeout, rate limit, SSL, service outage.
- Configurable failure threshold and cooldown period.
- Graceful degradation flags without fabricating information.
"""

from __future__ import annotations

import socket
import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any

from friday.logger import get_logger
from friday.runtime_mode import external_network_allowed

logger = get_logger("CircuitBreaker")


class CircuitState(str, Enum):
    CLOSED = "closed"        # Operating normally, requests pass through
    OPEN = "open"            # Failing repeatedly, requests fail fast
    HALF_OPEN = "half_open"  # Cooldown expired, probing single request


class ConnectivityStatus(str, Enum):
    CONNECTED = "connected"
    OFFLINE = "offline"
    BLOCKED = "blocked"
    DEGRADED = "degraded"


@dataclass
class CircuitMetrics:
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    consecutive_failures: int = 0
    last_failure_time: float = 0.0
    last_failure_reason: str = ""
    state: CircuitState = CircuitState.CLOSED


class CircuitBreaker:
    """Thread-safe circuit breaker protecting external services from cascading failures."""

    def __init__(
        self,
        service_name: str,
        failure_threshold: int = 3,
        cooldown_seconds: float = 30.0,
    ) -> None:
        self.service_name = service_name
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self.metrics = CircuitMetrics()
        self._lock = threading.RLock()

    @property
    def state(self) -> CircuitState:
        with self._lock:
            if self.metrics.state == CircuitState.OPEN:
                if (time.time() - self.metrics.last_failure_time) >= self.cooldown_seconds:
                    logger.info(f"Circuit '{self.service_name}' transitioning from OPEN to HALF_OPEN (probing).")
                    self.metrics.state = CircuitState.HALF_OPEN
            return self.metrics.state

    def allow_request(self) -> tuple[bool, str]:
        """Check if request is permitted through the circuit breaker."""
        st = self.state
        if st == CircuitState.CLOSED or st == CircuitState.HALF_OPEN:
            return True, "Request allowed"
        cooldown_left = max(0.0, self.cooldown_seconds - (time.time() - self.metrics.last_failure_time))
        return False, f"Circuit for '{self.service_name}' is OPEN. Cooldown remaining: {cooldown_left:.1f}s"

    def record_success(self) -> None:
        """Record successful call, resetting failure counters."""
        with self._lock:
            self.metrics.total_requests += 1
            self.metrics.successful_requests += 1
            self.metrics.consecutive_failures = 0
            if self.metrics.state != CircuitState.CLOSED:
                logger.info(f"Circuit '{self.service_name}' recovered to CLOSED.")
                self.metrics.state = CircuitState.CLOSED

    def record_failure(self, reason: str = "") -> None:
        """Record a failure and potentially trip the circuit to OPEN."""
        with self._lock:
            self.metrics.total_requests += 1
            self.metrics.failed_requests += 1
            self.metrics.consecutive_failures += 1
            self.metrics.last_failure_time = time.time()
            self.metrics.last_failure_reason = reason

            if self.metrics.consecutive_failures >= self.failure_threshold:
                if self.metrics.state != CircuitState.OPEN:
                    logger.warning(
                        f"Circuit for '{self.service_name}' TRIPPED to OPEN after "
                        f"{self.metrics.consecutive_failures} failures. Reason: {reason}"
                    )
                    self.metrics.state = CircuitState.OPEN

    def reset(self) -> None:
        """Manually reset the circuit breaker."""
        with self._lock:
            self.metrics = CircuitMetrics()


class ConnectivityManager:
    """Manages on-demand connectivity checks and service circuit breakers."""

    def __init__(self) -> None:
        self._circuits: dict[str, CircuitBreaker] = {}
        self._lock = threading.RLock()

    def get_circuit(self, service_name: str) -> CircuitBreaker:
        name = service_name.strip().lower()
        with self._lock:
            if name not in self._circuits:
                self._circuits[name] = CircuitBreaker(name)
            return self._circuits[name]

    def check_network_connectivity(
        self,
        host: str = "1.1.1.1",
        port: int = 443,
        timeout: float = 1.5,
    ) -> tuple[ConnectivityStatus, str]:
        """Perform on-demand connectivity assessment without polling."""
        if not external_network_allowed():
            return ConnectivityStatus.OFFLINE, "Operating mode prohibits external network access."

        try:
            with socket.create_connection((host, port), timeout=timeout):
                return ConnectivityStatus.CONNECTED, f"Direct TCP handshake to {host}:{port} succeeded."
        except socket.timeout:
            return ConnectivityStatus.DEGRADED, f"Connection to {host}:{port} timed out after {timeout}s."
        except OSError as e:
            return ConnectivityStatus.BLOCKED, f"Network socket connection failed: {e}"

    def status_report(self) -> dict[str, Any]:
        """Return structured summary of connectivity and all active circuits."""
        status, msg = self.check_network_connectivity()
        with self._lock:
            circuits_summary = {
                name: {
                    "state": cb.state.value,
                    "consecutive_failures": cb.metrics.consecutive_failures,
                    "last_failure_reason": cb.metrics.last_failure_reason,
                }
                for name, cb in self._circuits.items()
            }

        return {
            "connectivity_status": status.value,
            "connectivity_message": msg,
            "circuits": circuits_summary,
        }


# Global singleton instance
_GLOBAL_CONNECTIVITY = ConnectivityManager()


def get_connectivity_manager() -> ConnectivityManager:
    return _GLOBAL_CONNECTIVITY
