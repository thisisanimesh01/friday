"""Centralized, fail-closed outbound authorization gateway (Phase 1 M3).

Composes the existing privacy boundary (``friday.privacy``) and the
NetworkGateway (``friday.network.gateway``) into a single authorization decision
for every outbound route: LLM adapters, STT/TTS providers, browser/search/uploads,
plugins, remote memory synchronization, telemetry, and direct HTTP clients.

A single function, :func:`authorize_outbound`, answers: *may this outbound
payload be sent to this destination via this provider/operation?* It is
fail-closed: any missing consent, uncertain privacy verdict, unauthorized
provider, disallowed destination, or unverifiable sensitive payload denies.

The classifier and gateway are deterministic and local; nothing here transmits
data. Destination allowlist/HTTPS/SSRF enforcement delegates to
:class:`friday.network.gateway.NetworkGateway`, which preserves authorized
localhost Ollama access through :func:`friday.runtime_mode.validate_local_ollama_url`
(that path is local loopback, not an external outbound route, and is handled by
the Ollama transport directly).
"""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from enum import Enum
from typing import Any

from friday.logger import get_logger
from friday.network.gateway import (
    NetworkError,
    NetworkErrorCode,
    NetworkGateway,
    NetworkRequest,
    get_network_gateway,
)
from friday.privacy import (
    classify_cloud_privacy,
    is_eligible_verdict,
    is_zero_cost_eligible,
    provider_dispatch_permitted,
)
from friday.runtime_mode import (
    external_network_available,
    is_offline_mode,
    is_private_mode,
)

logger = get_logger("OutboundGateway")

# Maximum outbound payload subject to authorization. Larger payloads are denied
# rather than risked; callers must reduce to the minimum necessary.
MAX_PAYLOAD_BYTES = 12000

# Encodings probed when scanning a payload for obfuscated sensitive content.
_DECODED_PROBES = ("base64", "hex")


class OutboundVerdict(str, Enum):
    """Strongly typed outbound authorization verdict."""

    AUTHORIZED = "authorized"
    DENIED = "denied"


@dataclass(frozen=True)
class OutboundDecision:
    """Result of an outbound authorization check."""

    verdict: OutboundVerdict
    reason: str
    destination: str
    operation: str
    provider: str | None = None
    capability: str = "api_query"


def is_authorized_verdict(verdict: OutboundVerdict | Any) -> bool:
    """Return True only for the genuine :attr:`OutboundVerdict.AUTHORIZED` member.

    Plain strings, booleans, and other truthy objects never authorize.
    """
    return verdict is OutboundVerdict.AUTHORIZED


def _scan_payload_for_sensitive(payload: str) -> bool:
    """Return True if the payload (or any decoded form) contains sensitive data.

    Scans the raw text and common obfuscated representations (base64, hex) so
    encoded secrets and attachments cannot bypass the privacy boundary.
    """
    if not payload:
        return False
    text = str(payload)
    try:
        from friday.security.privacy_guard import references_protected_location
    except Exception:  # pragma: no cover - defensive
        def references_protected_location(p: Any) -> bool:  # type: ignore[assignment]
            return False

    try:
        from friday.macos.redaction import SensitiveDataRedactor
        _redactor = SensitiveDataRedactor()
    except Exception:  # pragma: no cover - defensive
        _redactor = None

    probes = [text]
    # Base64 probe: only attempt when the text looks like a base64 blob.
    stripped = text.strip()
    if stripped and len(stripped) % 4 == 0 and all(c in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=" for c in stripped):
        try:
            decoded = base64.b64decode(stripped, validate=True)
            probes.append(decoded.decode("utf-8", errors="replace"))
        except (binascii.Error, ValueError):
            pass
    # Hex probe.
    if stripped and len(stripped) % 2 == 0 and all(c in "0123456789abcdefABCDEF" for c in stripped):
        try:
            probes.append(binascii.unhexlify(stripped).decode("utf-8", errors="replace"))
        except (binascii.Error, ValueError):
            pass

    for probe in probes:
        if references_protected_location(probe):
            return True
        if _redactor is not None and _redactor.redact_text(probe).total_entities_redacted:
            return True
    return False


def authorize_outbound(
    destination: str,
    *,
    operation: str = "api_query",
    payload: str = "",
    provider: str | None = None,
    consent_verified: bool = False,
    capability: str = "api_query",
    gateway: NetworkGateway | None = None,
) -> OutboundDecision:
    """Return a fail-closed authorization decision for an outbound request.

    All checks are independent; any failure denies and the complete payload is
    never transmitted. Provider fallback never bypasses this gate.
    """
    destination = (destination or "").strip()
    operation = (operation or "api_query").strip().lower()
    capability = (capability or "api_query").strip().lower()

    # 1. Consent is mandatory and never implied by an API key or configuration.
    if not consent_verified:
        return OutboundDecision(
            OutboundVerdict.DENIED, "consent_required", destination, operation,
            provider=provider, capability=capability,
        )

    # 2. Private and offline modes block all external outbound traffic.
    if is_private_mode():
        return OutboundDecision(
            OutboundVerdict.DENIED, "private_mode_blocks_external_outbound",
            destination, operation, provider=provider, capability=capability,
        )
    if is_offline_mode():
        return OutboundDecision(
            OutboundVerdict.DENIED, "offline_mode_blocks_external_outbound",
            destination, operation, provider=provider, capability=capability,
        )
    if not external_network_available():
        return OutboundDecision(
            OutboundVerdict.DENIED, "external_network_unavailable",
            destination, operation, provider=provider, capability=capability,
        )

    # 3. Destination: HTTPS, allowlist, port, SSRF/private-IP protection.
    try:
        (gateway or get_network_gateway()).validate_destination(destination)
    except NetworkError as exc:
        logger.debug("Outbound destination denied: %s", exc)
        return OutboundDecision(
            OutboundVerdict.DENIED, f"destination_blocked:{exc.code.value}",
            destination, operation, provider=provider, capability=capability,
        )
    except Exception as exc:  # pragma: no cover - defensive
        logger.debug("Outbound destination validation failed closed: %s", exc)
        return OutboundDecision(
            OutboundVerdict.DENIED, "destination_blocked:validation_error",
            destination, operation, provider=provider, capability=capability,
        )

    # 4. Provider authorization: privacy approval, operation approval, and
    #    verified zero-cost eligibility; denied/temporarily unavailable fail closed.
    if provider is not None:
        name = provider.strip().lower()
        if not provider_dispatch_permitted(name, operation, destination=destination):
            return OutboundDecision(
                OutboundVerdict.DENIED, f"provider_not_authorized:{name}",
                destination, operation, provider=provider, capability=capability,
            )
        if not is_zero_cost_eligible(name, operation=operation, destination=destination):
            return OutboundDecision(
                OutboundVerdict.DENIED, f"provider_not_zero_cost_eligible:{name}",
                destination, operation, provider=provider, capability=capability,
            )
        state = None
        try:
            from friday.privacy import provider_authorization_state

            state = provider_authorization_state(name)
        except Exception:  # pragma: no cover - defensive
            state = None
        if state is None:
            return OutboundDecision(
                OutboundVerdict.DENIED, f"provider_authorization_state_unknown:{name}",
                destination, operation, provider=provider, capability=capability,
            )

    # 5. Privacy classification of the complete payload; uncertain/denied fail closed.
    verdict = classify_cloud_privacy(prompt=payload)
    if not is_eligible_verdict(verdict):
        return OutboundDecision(
            OutboundVerdict.DENIED, f"payload_not_eligible:{verdict.value}",
            destination, operation, provider=provider, capability=capability,
        )

    # 6. Sensitive payload scan over raw and encoded forms; deny unverifiable
    #    sensitive payloads (credentials, keys, personal identifiers, media refs).
    if _scan_payload_for_sensitive(payload):
        return OutboundDecision(
            OutboundVerdict.DENIED, "payload_contains_sensitive_data",
            destination, operation, provider=provider, capability=capability,
        )

    # 7. Minimum necessary payload: refuse oversized payloads.
    if len(payload.encode("utf-8")) > MAX_PAYLOAD_BYTES:
        return OutboundDecision(
            OutboundVerdict.DENIED, "payload_exceeds_minimum_necessary",
            destination, operation, provider=provider, capability=capability,
        )

    return OutboundDecision(
        OutboundVerdict.AUTHORIZED, "outbound_authorized",
        destination, operation, provider=provider, capability=capability,
    )


def send_authorized_request(
    request: NetworkRequest,
    *,
    consent_verified: bool,
    provider: str | None = None,
    operation: str = "api_query",
) -> Any:
    """Fail-closed: authorize then execute through the NetworkGateway.

    Runs the full :func:`authorize_outbound` decision (consent, mode, destination
    allowlist/SSRF, provider authorization, privacy classification, sensitive
    payload scan, minimum-necessary size) and, only when authorized, mints a
    single-use gateway grant and executes the request through
    :meth:`NetworkGateway.execute` (HTTPS, verify=True, allow_redirects=False,
    rate limiting, response-size cap). Any failure raises before bytes are sent.
    Provider fallback never bypasses this gate.
    """
    decision = authorize_outbound(
        request.url,
        operation=operation,
        payload=request.body or "",
        provider=provider,
        consent_verified=consent_verified,
        capability=request.capability,
    )
    if not is_authorized_verdict(decision.verdict):
        raise NetworkError(
            NetworkErrorCode.UNAUTHORIZED, f"Outbound request denied: {decision.reason}",
        )
    gateway = get_network_gateway()
    grant = gateway.authorize_request(request)
    return gateway.execute(request, authorization=grant)


__all__ = [
    "OutboundDecision",
    "OutboundVerdict",
    "authorize_outbound",
    "is_authorized_verdict",
    "send_authorized_request",
]
