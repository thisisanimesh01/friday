"""Centralized Network Gateway & Online Permission Framework (Milestones 8.1 & 8.2).

Enforces:
- Deny-by-default outbound network access.
- Offline / Online / Private operating modes (Offline default).
- Explicit cryptographic single-use or bounded-lifetime authorization tokens.
- Domain and capability allowlists.
- SSRF, DNS rebinding, private IPv4/IPv6, unauthorized port/protocol, and proxy bypass protection.
- Safe redirect validation (every hop validated before connecting).
- Rate limiting, bounded retries with exponential backoff, timeouts, cancellation, and max response size.
- PrivacyGuard & SensitiveDataRedactor integration for outbound data minimization.
- Structural UntrustedExternalData boundary.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
import secrets
import socket
import threading
import time
from collections import deque
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from email.utils import format_datetime, parsedate_to_datetime
from enum import Enum
from typing import Any
from urllib.parse import parse_qsl, unquote_plus, urldefrag, urlparse

import requests

from friday.logger import get_logger
from friday.macos.redaction import SensitiveDataRedactor
from friday.runtime_mode import (
    external_network_allowed,
    external_network_available,
    get_mode,
    is_private_mode,
)
from friday.security.privacy_guard import references_protected_location

logger = get_logger("NetworkGateway")

MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # 2 MB hard cap
DEFAULT_TIMEOUT_SECONDS = 10.0
DEFAULT_MAX_RETRIES = 2
DEFAULT_RATE_LIMIT_PER_MINUTE = 60
DEFAULT_ALLOWED_DOMAINS: tuple[str, ...] = (
    "api.github.com",
    "api.groq.com",
    "api.sarvam.ai",
    "api.deepseek.com",
    "generativelanguage.googleapis.com",
    "api.opencagedata.com",
    "ipinfo.io",
    "httpbin.org",
    "example.com",
    "1.1.1.1",
    "api.tavily.com",
    "newsdata.io",
    "en.wikipedia.org",
    "wikipedia.org",
    "python.org",
    "docs.python.org",
    "raw.githubusercontent.com",
    "api.open-meteo.com",
    "api.crossref.org",
    "export.arxiv.org",
    "api.frankfurter.app",
    "api.frankfurter.dev",
)
DEFAULT_ALLOWED_CAPABILITIES: tuple[str, ...] = (
    "connectivity_check",
    "api_query",
    "inference",
    "speech_synthesis",
    "stt",
    "docs_fetch",
    "web_search",
    "read_url",
    "summarize_url",
    "research",
    "weather",
    "news",
    "papers",
    "market",
)


class NetworkErrorCode(str, Enum):
    OFFLINE_MODE = "OFFLINE_MODE"
    UNAUTHORIZED = "UNAUTHORIZED"
    DOMAIN_NOT_ALLOWED = "DOMAIN_NOT_ALLOWED"
    CAPABILITY_NOT_ALLOWED = "CAPABILITY_NOT_ALLOWED"
    SSRF_BLOCKED = "SSRF_BLOCKED"
    DNS_ERROR = "DNS_ERROR"
    INVALID_URL = "INVALID_URL"
    RATE_LIMITED = "RATE_LIMITED"
    TIMEOUT = "TIMEOUT"
    CANCELLED = "CANCELLED"
    SIZE_EXCEEDED = "SIZE_EXCEEDED"
    SSL_ERROR = "SSL_ERROR"
    HTTP_ERROR = "HTTP_ERROR"
    QUOTA_EXHAUSTED = "QUOTA_EXHAUSTED"
    QUOTA_UNAVAILABLE = "QUOTA_UNAVAILABLE"
    AUTHENTICATION_FAILED = "AUTHENTICATION_FAILED"
    CREDENTIAL_MISSING = "CREDENTIAL_MISSING"
    TRANSPORT_ERROR = "TRANSPORT_ERROR"
    CONNECTION_ERROR = "CONNECTION_ERROR"
    INVALID_RESPONSE = "INVALID_RESPONSE"
    PROVIDER_BLOCKED = "PROVIDER_BLOCKED"
    PRIVACY_VIOLATION = "PRIVACY_VIOLATION"


@dataclass
class NetworkError(Exception):
    code: NetworkErrorCode
    message: str
    status_code: int | None = None

    def __str__(self) -> str:
        return f"[{self.code.value}] {self.message}"


@dataclass
class NetworkAuthorization:
    nonce: str
    domain: str
    capability: str
    method: str = "GET"
    payload_hash: str | None = None
    issued_at: float = field(default_factory=time.time)
    ttl_seconds: float = 30.0
    single_use: bool = True
    consumed: bool = False
    revoked: bool = False

    def is_valid(
        self,
        domain: str,
        capability: str,
        method: str = "GET",
        payload: str | bytes | None = None,
    ) -> tuple[bool, str]:
        if self.revoked:
            return False, "Authorization token has been revoked."
        if self.single_use and self.consumed:
            return False, "Authorization token has already been consumed."
        if (time.time() - self.issued_at) > self.ttl_seconds:
            return False, f"Authorization token expired after {self.ttl_seconds}s."
        if self.domain.lower() != domain.lower() and self.domain != "*":
            return False, f"Token bound to domain '{self.domain}', got '{domain}'."
        if self.capability != capability and self.capability != "*":
            return False, f"Token bound to capability '{self.capability}', got '{capability}'."
        if self.method.upper() != method.upper() and self.method != "*":
            return False, f"Token bound to method '{self.method}', got '{method}'."
        if self.payload_hash is not None:
            raw_b = payload.encode("utf-8") if isinstance(payload, str) else (payload or b"")
            h = hashlib.sha256(raw_b).hexdigest()
            if h != self.payload_hash:
                return False, f"Token payload hash mismatch. Expected {self.payload_hash[:8]}..., got {h[:8]}..."
        return True, ""

    def consume(self) -> None:
        if self.single_use:
            self.consumed = True

    def revoke(self) -> None:
        self.revoked = True


@dataclass(frozen=True)
class UntrustedExternalData:
    """Structural boundary wrapping all external network responses.

    External content is strictly marked untrusted and non-executable.
    """

    source_domain: str
    content: str
    trusted: bool = False
    execution_allowed: bool = False
    framed_text: str = ""

    @classmethod
    def from_raw(cls, source_domain: str, raw_text: str) -> UntrustedExternalData:
        quoted = "\n".join(f"> {line}" for line in raw_text.splitlines())
        framed = f"[UNTRUSTED EXTERNAL DATA from {source_domain}]\n{quoted}\n[/UNTRUSTED EXTERNAL DATA]"
        return cls(
            source_domain=source_domain,
            content=raw_text,
            trusted=False,
            execution_allowed=False,
            framed_text=framed,
        )


@dataclass
class NetworkRequest:
    url: str
    capability: str = "api_query"
    method: str = "GET"
    headers: dict[str, str] = field(default_factory=dict)
    params: dict[str, str] = field(default_factory=dict)
    body: str | None = None
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    max_retries: int = DEFAULT_MAX_RETRIES
    max_response_bytes: int = MAX_RESPONSE_BYTES
    request_id: str = field(default_factory=lambda: secrets.token_hex(8))
    dry_run: bool = False


@dataclass
class NetworkResponse:
    request_id: str
    status_code: int
    url: str
    domain: str
    body_bytes: int
    latency_ms: float
    untrusted_data: UntrustedExternalData
    headers: dict[str, str] = field(default_factory=dict)
    dry_run: bool = False


def _is_ip_blocked(ip_str: str) -> bool:
    """Return True if IPv4 or IPv6 address is private, loopback, link-local, multicast, or reserved."""
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (
        not ip_obj.is_global
        or ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


# Set only for a confirmed conversational lookup. The worker owns its deadline.
def _retry_after(raw):
    """Return only bounded seconds or a canonical HTTP date. Never echo arbitrary text."""
    if raw is None:
        return "absent"
    if not isinstance(raw, str) or len(raw) > 64:
        return "invalid"
    value = raw.strip()
    if re.fullmatch(r"[0-9]{1,9}", value):
        return f"{int(value)} s"
    if re.fullmatch(r"[A-Z][a-z]{2}, [0-9]{2} [A-Z][a-z]{2} [0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2} GMT", value):
        try:
            stamp = format_datetime(parsedate_to_datetime(value), usegmt=True)
            if stamp == value:
                return stamp
        except (TypeError, ValueError, OverflowError):
            pass
    return "invalid"


@dataclass
class SearchTrace:
    """One lookup worker only. No request, response object, raw header, or URL."""
    started: float | None = None
    finished: float | None = None
    metadata: tuple[int | None, str, str] = (None, "absent", "absent")

    def observe(self, status, headers):
        raw = headers.get("Content-Type")
        mime = raw.split(";", 1)[0].strip().lower() if isinstance(raw, str) else ""
        allowed = {"application/json", "application/xhtml+xml", "text/html", "text/plain",
                   "application/octet-stream", "application/problem+json", "application/xml", "text/xml"}
        self.metadata = (status if type(status) is int and 100 <= status <= 599 else None,
                         mime if mime in allowed else "other" if raw else "absent",
                         _retry_after(headers.get("Retry-After")))


reviewed_search_query: ContextVar[str | None] = ContextVar("reviewed_search_query", default=None)
search_trace: ContextVar[SearchTrace | None] = ContextVar("search_trace", default=None)
lookup_deadline: ContextVar[float | None] = ContextVar("lookup_deadline", default=None)


def check_lookup_deadline():
    deadline = lookup_deadline.get()
    if deadline is not None and time.monotonic() >= deadline:
        raise NetworkError(NetworkErrorCode.TIMEOUT, "Lookup deadline exceeded.")


class NetworkGateway:
    """Centralized, deny-by-default outbound network gateway."""

    def __init__(
        self,
        allowed_domains: tuple[str, ...] = DEFAULT_ALLOWED_DOMAINS,
        allowed_capabilities: tuple[str, ...] = DEFAULT_ALLOWED_CAPABILITIES,
        rate_limit_per_minute: int = DEFAULT_RATE_LIMIT_PER_MINUTE,
        allow_http_for_tests: bool = False,
        allow_private_ips_for_tests: bool = False,
    ) -> None:
        self.allowed_domains: set[str] = {d.lower() for d in allowed_domains}
        self.allowed_capabilities: set[str] = set(allowed_capabilities)
        self.rate_limit_per_minute = rate_limit_per_minute
        self.allow_http_for_tests = allow_http_for_tests
        self.allow_private_ips_for_tests = allow_private_ips_for_tests

        self._lock = threading.Lock()
        self._authorizations: dict[str, tuple[NetworkAuthorization, str | None]] = {}
        self._cancelled_requests: set[str] = set()
        self._rate_windows: dict[str, deque[float]] = {}
        self._audit_log: deque[dict[str, Any]] = deque(maxlen=200)
        self._redactor = SensitiveDataRedactor()

    @staticmethod
    def _request_scope(request: NetworkRequest) -> str:
        """Bind the effective wire target and the data associated with it."""
        prepared = requests.Request(request.method, request.url, params=request.params).prepare()
        scope = repr((
            urldefrag(prepared.url or "").url,
            request.method.upper(),
            request.capability,
            request.body,
            sorted((key.lower(), value) for key, value in request.headers.items()),
        ))
        return hashlib.sha256(scope.encode("utf-8")).hexdigest()

    def authorize_request(self, request: NetworkRequest, *, ttl_seconds: float = 30.0) -> NetworkAuthorization:
        """Mint a single-use grant for an already approved outbound request."""
        scope = self._request_scope(request)
        return self.issue_authorization(
            urlparse(request.url).hostname or "", capability=request.capability,
            method=request.method, payload=request.body, ttl_seconds=ttl_seconds, request_scope=scope,
        )

    def allow_domain(self, domain: str) -> None:
        """Dynamically add an authorized domain (e.g. for user-requested read_url)."""
        with self._lock:
            self.allowed_domains.add(domain.strip().lower())

    def issue_authorization(
        self,
        domain: str,
        capability: str = "api_query",
        method: str = "GET",
        payload: str | bytes | None = None,
        ttl_seconds: float = 30.0,
        single_use: bool = True,
        *,
        request_scope: str | None = None,
    ) -> NetworkAuthorization:
        """Issue a cryptographic authorization token bound to domain, capability, method, and optional payload."""
        if domain != "*" and domain.lower() not in self.allowed_domains:
            raise NetworkError(
                NetworkErrorCode.DOMAIN_NOT_ALLOWED,
                f"Domain '{domain}' is not in the allowlist.",
            )
        if capability != "*" and capability not in self.allowed_capabilities:
            raise NetworkError(
                NetworkErrorCode.CAPABILITY_NOT_ALLOWED,
                f"Capability '{capability}' is not allowed.",
            )

        p_hash: str | None = None
        if payload is not None:
            raw_b = payload.encode("utf-8") if isinstance(payload, str) else payload
            p_hash = hashlib.sha256(raw_b).hexdigest()

        auth = NetworkAuthorization(
            nonce=secrets.token_hex(16),
            domain=domain.lower(),
            capability=capability,
            method=method.upper(),
            payload_hash=p_hash,
            ttl_seconds=ttl_seconds,
            single_use=single_use,
        )
        with self._lock:
            now = time.time()
            self._authorizations = {
                nonce: entry for nonce, entry in self._authorizations.items()
                if now - entry[0].issued_at <= entry[0].ttl_seconds
            }
            self._authorizations[auth.nonce] = (auth, request_scope)
        return auth

    def revoke_authorization(self, nonce: str) -> bool:
        with self._lock:
            entry = self._authorizations.pop(nonce, None)
            if entry:
                entry[0].revoke()
                return True
        return False

    def cancel_request(self, request_id: str) -> None:
        with self._lock:
            self._cancelled_requests.add(request_id)

    def _is_cancelled(self, request_id: str) -> bool:
        with self._lock:
            return request_id in self._cancelled_requests

    def _check_rate_limit(self, domain: str) -> None:
        now = time.time()
        with self._lock:
            window = self._rate_windows.setdefault(domain, deque())
            while window and (now - window[0]) > 60.0:
                window.popleft()
            if len(window) >= self.rate_limit_per_minute:
                raise NetworkError(
                    NetworkErrorCode.RATE_LIMITED,
                    f"Rate limit exceeded for '{domain}' ({self.rate_limit_per_minute}/min).",
                )
            window.append(now)

    def _record_audit(self, entry: dict[str, Any]) -> None:
        if is_private_mode():
            return
        with self._lock:
            self._audit_log.append(entry)

    def get_audit_logs(self) -> list[dict[str, Any]]:
        if is_private_mode():
            return []
        with self._lock:
            return list(self._audit_log)

    def validate_destination(self, url: str) -> tuple[str, int, list[str]]:
        """Validate URL scheme, port, allowlist, and resolved IP addresses against SSRF."""
        try:
            parsed = urlparse(url)
        except ValueError as exc:
            raise NetworkError(NetworkErrorCode.INVALID_URL, f"Malformed URL: {exc}") from exc

        scheme = (parsed.scheme or "").lower()
        allowed_schemes = ("https", "http") if self.allow_http_for_tests else ("https",)
        if scheme not in allowed_schemes:
            raise NetworkError(
                NetworkErrorCode.SSRF_BLOCKED,
                f"Protocol '{scheme}' is not permitted. Only HTTPS is allowed.",
            )

        host = (parsed.hostname or "").lower()
        if not host or parsed.username is not None or parsed.password is not None:
            raise NetworkError(NetworkErrorCode.INVALID_URL, "Expected a hostname without user information.")

        port = parsed.port or (443 if scheme == "https" else 80)
        allowed_ports = (443, 80) if self.allow_http_for_tests else (443,)
        if port not in allowed_ports and not self.allow_http_for_tests:
            raise NetworkError(
                NetworkErrorCode.SSRF_BLOCKED,
                f"Port {port} is not permitted.",
            )

        if host not in self.allowed_domains:
            raise NetworkError(
                NetworkErrorCode.DOMAIN_NOT_ALLOWED,
                f"Destination domain '{host}' is not in the allowlist.",
            )

        if not self.allow_private_ips_for_tests:
            try:
                addr_info = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            except socket.gaierror as exc:
                raise NetworkError(
                    NetworkErrorCode.DNS_ERROR,
                    f"DNS resolution failed for '{host}': {exc}",
                ) from exc

            resolved_ips = []
            for info in addr_info:
                ip_str = info[4][0]
                if _is_ip_blocked(ip_str):
                    raise NetworkError(
                        NetworkErrorCode.SSRF_BLOCKED,
                        f"Resolved IP '{ip_str}' for '{host}' is blocked (private/loopback/reserved).",
                    )
                resolved_ips.append(ip_str)
            return host, port, resolved_ips

        return host, port, ["127.0.0.1"]

    def _validate_synthesis(self, request: NetworkRequest, host: str) -> None:
        if host != "api.sarvam.ai" and request.capability != "speech_synthesis":
            return
        import json
        import os

        from friday.outbound import authorize_outbound, is_authorized_verdict
        from friday.privacy import provider_dispatch_permitted

        if (request.url != "https://api.sarvam.ai/text-to-speech"
                or request.capability != "speech_synthesis" or request.method.upper() != "POST"
                or request.params or not provider_dispatch_permitted("sarvam", "tts")
                or os.getenv("CLOUD_TTS_AUTHORIZED", "").strip().lower() not in {"1", "true", "yes"}):
            raise NetworkError(NetworkErrorCode.UNAUTHORIZED, "Speech synthesis is not authorized.")
        try:
            payload = json.loads(request.body or "")
            if not isinstance(payload["text"], str) or not payload["text"].strip():
                raise ValueError("Missing speech text")
            decision = authorize_outbound(
                request.url, operation="tts", provider="sarvam",
                capability=request.capability, payload=request.body or "",
                consent_verified=True, gateway=self,
            )
        except Exception:
            raise NetworkError(NetworkErrorCode.PRIVACY_VIOLATION, "Speech payload could not be verified.") from None
        if not is_authorized_verdict(decision.verdict):
            code = (NetworkErrorCode.PRIVACY_VIOLATION if decision.reason.startswith("payload_")
                    else NetworkErrorCode.UNAUTHORIZED)
            raise NetworkError(code, "Speech synthesis was denied by outbound policy.")

    def _validate_outbound_payload(self, request: NetworkRequest) -> None:
        """Enforce PrivacyGuard and redaction checks on outbound URLs, headers, and bodies."""
        try:
            url = urlparse(request.url)
            query = [value for _, value in parse_qsl(url.query, keep_blank_values=True)]
        except ValueError as exc:
            raise NetworkError(NetworkErrorCode.INVALID_URL, "Invalid outbound URL.") from exc
        values = [unquote_plus(url.path), *query, *(str(v) for v in request.params.values())]
        if request.body:
            values.append(unquote_plus(request.body))
        for value in values:
            if references_protected_location(value):
                raise NetworkError(NetworkErrorCode.PRIVACY_VIOLATION, "Outbound data refers to a protected location.")
            if self._redactor.redact_text(value).total_entities_redacted:
                raise NetworkError(NetworkErrorCode.PRIVACY_VIOLATION, "Outbound data contains sensitive information.")

    def preview_request(self, request: NetworkRequest) -> dict[str, Any]:
        """Dry-run preview without generating any external network traffic."""
        host = ""
        reason = NetworkErrorCode.UNAUTHORIZED
        try:
            parsed = urlparse(request.url)
            host = (parsed.hostname or "").lower()
            if self._is_cancelled(request.request_id):
                reason = NetworkErrorCode.CANCELLED
            elif not external_network_available():
                reason = NetworkErrorCode.OFFLINE_MODE
            elif request.capability not in self.allowed_capabilities:
                reason = NetworkErrorCode.CAPABILITY_NOT_ALLOWED
            elif host not in self.allowed_domains:
                reason = NetworkErrorCode.DOMAIN_NOT_ALLOWED
            elif (parsed.username is not None or parsed.password is not None
                  or parsed.scheme not in ({"https", "http"} if self.allow_http_for_tests else {"https"})
                  or (parsed.port not in (None, 443) and not self.allow_http_for_tests)):
                reason = NetworkErrorCode.INVALID_URL
            else:
                self._validate_outbound_payload(request)
        except NetworkError as exc:
            reason = exc.code
        except ValueError:
            reason = NetworkErrorCode.INVALID_URL
        return {
            "dry_run": True,
            "authorized": False,
            "authorization_reason": reason.value,
            "mode": get_mode(),
            "external_network_allowed": external_network_allowed(),
            "url": self._redactor.redact_text(request.url).redacted_text,
            "domain": host,
            "domain_allowed": host in self.allowed_domains,
            "capability": request.capability,
            "capability_allowed": request.capability in self.allowed_capabilities,
            "method": request.method.upper(),
            "timeout_seconds": request.timeout_seconds,
            "max_response_bytes": request.max_response_bytes,
        }

    def execute(
        self,
        request: NetworkRequest,
        authorization: NetworkAuthorization | None = None,
    ) -> NetworkResponse:
        """Execute an explicitly authorized external network request."""
        if self._is_cancelled(request.request_id):
            raise NetworkError(NetworkErrorCode.CANCELLED, "Request was cancelled before execution.")

        if request.dry_run:
            preview = self.preview_request(request)
            return NetworkResponse(
                request_id=request.request_id,
                status_code=0,
                url=preview["url"],
                domain=preview["domain"],
                body_bytes=0,
                latency_ms=0.0,
                untrusted_data=UntrustedExternalData.from_raw(preview["domain"], "[DRY_RUN]"),
                dry_run=True,
            )

        if not external_network_available():
            from friday.runtime_mode import get_mode as _get_mode
            raise NetworkError(
                NetworkErrorCode.OFFLINE_MODE,
                f"External network access is prohibited in '{_get_mode()}' mode.",
            )

        if request.capability not in self.allowed_capabilities:
            raise NetworkError(
                NetworkErrorCode.CAPABILITY_NOT_ALLOWED,
                f"Capability '{request.capability}' is not permitted.",
            )

        request = replace(request, params=dict(request.params), headers=dict(request.headers))
        self._validate_outbound_payload(request)
        if authorization is None:
            raise NetworkError(NetworkErrorCode.UNAUTHORIZED, "An exact request grant is required.")
        try:
            scope = self._request_scope(request)
            host = urlparse(request.url).hostname or ""
        except (ValueError, requests.RequestException) as exc:
            raise NetworkError(NetworkErrorCode.INVALID_URL, "Invalid outbound request.") from exc
        with self._lock:
            entry = self._authorizations.get(authorization.nonce)
            if entry is None or entry[0] is not authorization or entry[1] != scope:
                raise NetworkError(NetworkErrorCode.UNAUTHORIZED, "Grant does not match this request.")
            valid, reason = authorization.is_valid(host, request.capability, request.method, request.body)
            if not valid:
                raise NetworkError(NetworkErrorCode.UNAUTHORIZED, reason)
            authorization.consume()
            del self._authorizations[authorization.nonce]

        self._validate_synthesis(request, host.lower())

        import json

        from friday.network.tavily import DOMAIN, ENDPOINT, search_body
        from friday.runtime_mode import get_mode

        if host in {"duckduckgo.com", "html.duckduckgo.com", "api.duckduckgo.com", "api.search.brave.com"}:
            raise NetworkError(NetworkErrorCode.CAPABILITY_NOT_ALLOWED, "Search provider retired.")
        if host == DOMAIN or request.capability == "web_search":
            is_online_mode = get_mode() == "online"
            if is_online_mode:
                # In online mode, extract query from request body for authorized requests.
                try:
                    body_data = json.loads(request.body) if request.body else {}
                    query = body_data.get("query", "")
                except Exception:
                    query = ""
                if (request.url != ENDPOINT or request.method.upper() != "POST"
                        or request.capability != "web_search" or request.params
                        or not query
                        or request.body != search_body(query)):
                    raise NetworkError(NetworkErrorCode.UNAUTHORIZED, "A reviewed Tavily search is required.")
            else:
                query = reviewed_search_query.get()
                if (request.url != ENDPOINT or request.method.upper() != "POST"
                        or request.capability != "web_search" or request.params
                        or lookup_deadline.get() is None or query is None
                        or request.body != search_body(query)):
                    raise NetworkError(NetworkErrorCode.UNAUTHORIZED, "A reviewed Tavily search is required.")
            reviewed_search_query.set(None)

        if host == "newsdata.io" and request.capability == "news":
            from friday.network.newsdata import build_newsdata_params, newsdata_url
            from friday.runtime_mode import get_mode
            is_online_mode = get_mode() == "online"
            expected_params = build_newsdata_params()
            expected_url = newsdata_url(expected_params)
            # In online mode, authorized requests are permitted; in hybrid/offline, URL must match expected.
            if not is_online_mode and not request.url.startswith(expected_url.split("?")[0]):
                raise NetworkError(NetworkErrorCode.UNAUTHORIZED, "A reviewed NewsData.io news request is required.")

        trace = search_trace.get() if request.capability == "web_search" else None
        if trace is not None:
            trace.started = time.monotonic()
        check_lookup_deadline()
        host, _port, _ips = self.validate_destination(request.url)
        self._check_rate_limit(host)

        check_lookup_deadline()
        if lookup_deadline.get() is not None:
            request = replace(request, timeout_seconds=3, max_retries=0, max_response_bytes=524288)
        if host == DOMAIN:
            from friday.network.tavily_quota import QuotaExhausted, QuotaUnavailable, reserve

            try:
                reserve()
            except QuotaExhausted:
                raise NetworkError(NetworkErrorCode.QUOTA_EXHAUSTED, "Monthly search limit reached.") from None
            except QuotaUnavailable:
                raise NetworkError(NetworkErrorCode.QUOTA_UNAVAILABLE, "Research ledger unavailable.") from None
            check_lookup_deadline()
        if host == "newsdata.io":
            from friday.network.newsdata_quota import QuotaExhausted as NewsDataQuotaExhausted
            from friday.network.newsdata_quota import QuotaUnavailable as NewsDataQuotaUnavailable
            from friday.network.newsdata_quota import reserve as newsdata_reserve

            try:
                newsdata_reserve()
            except NewsDataQuotaExhausted:
                raise NetworkError(NetworkErrorCode.QUOTA_EXHAUSTED, "Daily NewsData.io credit limit reached.") from None
            except NewsDataQuotaUnavailable:
                raise NetworkError(NetworkErrorCode.QUOTA_UNAVAILABLE, "NewsData.io quota ledger unavailable.") from None
            check_lookup_deadline()
        session = requests.Session()
        session.trust_env = False  # Block proxy environment-variable bypasses

        t0 = time.perf_counter()
        last_exc: Exception | None = None
        for attempt in range(request.max_retries + 1):
            resp = None
            try:
                if self._is_cancelled(request.request_id):
                    raise NetworkError(NetworkErrorCode.CANCELLED, "Request cancelled during execution.")
                resp = session.request(
                    method=request.method.upper(),
                    url=request.url,
                    headers=request.headers,
                    params=request.params,
                    data=request.body,
                    timeout=request.timeout_seconds,
                    verify=True,
                    allow_redirects=False,
                    stream=True,
                )

                if trace is not None:
                    trace.observe(resp.status_code, resp.headers)

                # Validate redirects manually before following
                if resp.is_redirect or resp.status_code in (301, 302, 303, 307, 308):
                    resp.close()
                    raise NetworkError(
                        NetworkErrorCode.SSRF_BLOCKED,
                        "Redirect blocked by single-hop policy.",
                    )

                if lookup_deadline.get() is not None or request.capability == "read_url":
                    html = request.capability == "read_url"
                    expected = {"text/html", "application/xhtml+xml"} if html else {"application/json"}
                    mime = resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
                    if resp.status_code != 200 or mime not in expected:
                        resp.close()
                        code = {
                            200: NetworkErrorCode.INVALID_RESPONSE,
                            403: NetworkErrorCode.PROVIDER_BLOCKED,
                            429: NetworkErrorCode.RATE_LIMITED,
                        }.get(resp.status_code, NetworkErrorCode.HTTP_ERROR)
                        if host == DOMAIN and resp.status_code == 401:
                            code = NetworkErrorCode.AUTHENTICATION_FAILED
                        raise NetworkError(code, "Unexpected provider response.")
                chunks: list[bytes] = []
                total_bytes = 0
                for chunk in resp.iter_content(chunk_size=8192):
                    check_lookup_deadline()
                    if self._is_cancelled(request.request_id):
                        resp.close()
                        raise NetworkError(NetworkErrorCode.CANCELLED, "Request cancelled during download.")
                    total_bytes += len(chunk)
                    if total_bytes > request.max_response_bytes:
                        resp.close()
                        raise NetworkError(
                            NetworkErrorCode.SIZE_EXCEEDED,
                            f"Response exceeded max size of {request.max_response_bytes} bytes.",
                        )
                    chunks.append(chunk)

                try:
                    raw_text = b"".join(chunks).decode("utf-8", errors="strict" if host == DOMAIN else "replace")
                except UnicodeDecodeError:
                    raise NetworkError(NetworkErrorCode.INVALID_RESPONSE, "Invalid response encoding.") from None
                latency_ms = (time.perf_counter() - t0) * 1000.0
                self._record_audit(
                    {
                        "request_id": request.request_id,
                        "domain": host,
                        "capability": request.capability,
                        "status_code": resp.status_code,
                        "body_bytes": total_bytes,
                        "latency_ms": round(latency_ms, 2),
                        "timestamp": time.time(),
                    }
                )
                return NetworkResponse(
                    request_id=request.request_id,
                    status_code=resp.status_code,
                    url=self._redactor.redact_text(request.url).redacted_text,
                    domain=host,
                    body_bytes=total_bytes,
                    latency_ms=round(latency_ms, 2),
                    untrusted_data=UntrustedExternalData.from_raw(host, raw_text),
                    headers=dict(resp.headers),
                )
            except NetworkError:
                raise
            except requests.exceptions.SSLError as exc:
                raise NetworkError(NetworkErrorCode.SSL_ERROR, "SSL verification failed.") from exc
            except requests.exceptions.Timeout as exc:
                last_exc = exc
                if attempt < request.max_retries:
                    time.sleep(0.1 * (2**attempt))
                    continue
                raise NetworkError(NetworkErrorCode.TIMEOUT, "Request timed out.") from exc
            except (requests.exceptions.ChunkedEncodingError, requests.exceptions.ContentDecodingError) as exc:
                raise NetworkError(NetworkErrorCode.INVALID_RESPONSE, "Incomplete or undecodable response.") from exc
            except requests.exceptions.RequestException as exc:
                last_exc = exc
                if attempt < request.max_retries:
                    time.sleep(0.1 * (2**attempt))
                    continue
                code = (NetworkErrorCode.CONNECTION_ERROR if isinstance(exc, requests.ConnectionError)
                        else NetworkErrorCode.TRANSPORT_ERROR)
                raise NetworkError(code, "Network request failed.") from exc

            finally:
                if trace is not None:
                    trace.finished = time.monotonic()
                if resp is not None:
                    resp.close()
                session.close()

        raise NetworkError(NetworkErrorCode.HTTP_ERROR, f"Request failed: {last_exc}")


_default_gateway = NetworkGateway()


def get_network_gateway() -> NetworkGateway:
    """Return the singleton NetworkGateway instance."""
    return _default_gateway
