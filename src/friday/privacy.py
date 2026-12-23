"""Fail-closed privacy classification and provider authorization for outbound (cloud) processing.

fix_issue_01 Stage 01-B — addresses audit finding F132.

The classification and authorization are deterministic, local, and never
transmit anything. They answer a single question: *may the complete outbound
payload (prompt, system instructions, conversation history, retrieved memory,
tool results, audio, images, metadata, research context) be sent to a cloud
provider?*

Verdicts:

* ``ELIGIBLE``  — the complete payload is public/non-sensitive and cloud
  processing is permitted (subject to the separate runtime-mode, provider
  authorization, operation authorization, and zero-cost eligibility gates).
* ``DENIED``    — the payload is restricted/sensitive; cloud processing is
  denied.
* ``UNCERTAIN`` — the classifier raised an exception, returned an invalid
  (non-enum) result, or otherwise could not determine eligibility. Treated as
  DENIED.

On any ``UNCERTAIN`` or ``DENIED`` outcome:

* Cloud processing is denied.
* The complete outbound payload is never sent to a cloud provider.
* The request is not retried through another cloud provider.
* The caller must use an appropriate local text response or clearly report the
  limitation.

Only :attr:`PrivacyVerdict.ELIGIBLE` authorizes cloud transmission. Invalid
plain-string verdicts (e.g. the string ``"eligible"``), booleans, or other
truthy objects are never accepted — only the genuine enum member authorizes.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from friday.logger import get_logger

logger = get_logger("Privacy")


class PrivacyVerdict(Enum):
    """Strongly typed privacy verdict for the complete outbound payload.

    This is deliberately NOT a ``str`` enum: a plain string such as
    ``"eligible"`` must never compare equal to :attr:`ELIGIBLE`, so
    plain-string / boolean / truthy malformed verdicts fail closed.
    """

    ELIGIBLE = "eligible"
    DENIED = "denied"
    UNCERTAIN = "uncertain"


def is_eligible_verdict(verdict: Any) -> bool:
    """Return True only for the genuine :attr:`PrivacyVerdict.ELIGIBLE` member.

    Plain strings (``"eligible"``), booleans, and other truthy objects are
    rejected. Only the actual enum member authorizes cloud transmission.
    """
    return verdict is PrivacyVerdict.ELIGIBLE


class PrivacyClassificationError(Exception):
    """Raised internally when privacy classification cannot be completed."""


class ProviderAuthorizationState(Enum):
    """Distinguishable provider eligibility states.

    A provider advances through the states only by explicit, independent
    authorization; the existence of an API key never implies any of them.
    Unknown or missing eligibility fails closed.
    """

    CONFIGURED = "configured"
    AVAILABLE = "available"
    PRIVACY_APPROVED = "privacy_approved"
    OPERATION_APPROVED = "operation_approved"
    ZERO_COST_VERIFIED = "zero_cost_verified"
    TEMPORARILY_UNAVAILABLE = "temporarily_unavailable"
    DENIED = "denied"


# Provider eligibility registry. Every grant is explicit and independent;
# authorization for one provider or operation never implies another.
_CONFIGURED_PROVIDERS: set[str] = set()
_AVAILABLE_PROVIDERS: set[str] = set()
_PRIVACY_APPROVED_PROVIDERS: set[str] = set()
_OPERATION_APPROVED: dict[str, set[str]] = {}
_ZERO_COST_VERIFIED: set[str] = set()
_SCOPED_PRIVACY_APPROVALS: set[tuple[str, str, str]] = set()
_SCOPED_ZERO_COST_APPROVALS: set[tuple[str, str, str]] = set()
_DENIED_PROVIDERS: set[str] = set()
_UNAVAILABLE_PROVIDERS: set[str] = set()

# Default operation used for LLM inference dispatch.
DEFAULT_OPERATION = "inference"

# Credential and secret signals scanned across the COMPLETE outbound payload
# (prompt, system instructions, history, memory, tool results, metadata).
# These are genuinely sensitive wherever they appear.
_CREDENTIAL_SIGNALS = (
    "me and she",
    "private_key",
    "id_rsa",
    "secret_key",
    "secret_token",
    "credit_card",
    "credit card",
    ".env",
    "photos library",
    "keychain",
    "api_key",
    "apikey",
    "access_token",
    "refresh_token",
    "password",
    "passcode",
    "personal access token",
    "session token",
    "bearer",
    "oauth",
)

# Permanently protected personal locations. These are path-specific signals so
# that benign system guidance (e.g. "casual messages", "inspected the desktop")
# is not mistaken for a reference to the user's actual protected data. The
# protected locations themselves are never inspected or accessed.
_PROTECTED_LOCATION_SIGNALS = (
    "~/desktop",
    "desktop folder",
    "messages app",
    ".ssh",
    "~/.ssh",
    ".aws",
    "~/.aws",
    ".gnupg",
    "~/.gnupg",
    "login.keychain",
    "me and she",
    "private photograph",
    "private video",
    "personal document",
)


def _normalize_provider(provider_name: str) -> str:
    return provider_name.strip().lower()


def authorize_provider(provider_name: str, consent_verified: bool = True) -> bool:
    """Explicitly authorize a provider for cloud processing.

    Requires consent verification. Authorization is separate from privacy
    classification: even an ELIGIBLE payload cannot be sent to an unauthorized
    provider. Authorization for one provider never authorizes another.
    """
    if not consent_verified:
        return False
    name = _normalize_provider(provider_name)
    _CONFIGURED_PROVIDERS.add(name)
    _AVAILABLE_PROVIDERS.add(name)
    _PRIVACY_APPROVED_PROVIDERS.add(name)
    return True


def is_provider_authorized(provider_name: str) -> bool:
    """Return True if the provider has been explicitly privacy-approved.

    Backward-compatible accessor: privacy approval only. Full dispatch
    eligibility is determined by :func:`provider_dispatch_permitted`.
    """
    return _normalize_provider(provider_name) in _PRIVACY_APPROVED_PROVIDERS


def authorize_cloud_operation(
    provider_name: str, operation: str, consent_verified: bool = True
) -> bool:
    """Explicitly authorize an operation for a provider.

    Operation authorization is independent of privacy authorization: a provider
    may be privacy-approved but not operation-approved, and vice versa. Cloud
    dispatch requires both.
    """
    if not consent_verified:
        return False
    name = _normalize_provider(provider_name)
    op = (operation or "").strip().lower()
    if not op:
        return False
    _CONFIGURED_PROVIDERS.add(name)
    _AVAILABLE_PROVIDERS.add(name)
    _OPERATION_APPROVED.setdefault(name, set()).add(op)
    return True


def verify_zero_cost_eligibility(provider_name: str) -> bool:
    """Synthetically verify zero-cost billing eligibility for a provider.

    No live request is made. Unknown billing eligibility must prevent dispatch,
    so providers are zero-cost-verified only through this explicit synthetic
    marker; the existence of an API key never implies zero-cost eligibility.
    """
    name = _normalize_provider(provider_name)
    _CONFIGURED_PROVIDERS.add(name)
    _AVAILABLE_PROVIDERS.add(name)
    _ZERO_COST_VERIFIED.add(name)
    return True


def mark_provider_available(provider_name: str) -> None:
    _AVAILABLE_PROVIDERS.add(_normalize_provider(provider_name))


def mark_provider_temporarily_unavailable(provider_name: str) -> None:
    _UNAVAILABLE_PROVIDERS.add(_normalize_provider(provider_name))


def deny_provider(provider_name: str) -> None:
    _DENIED_PROVIDERS.add(_normalize_provider(provider_name))


def authorize_scoped_cloud_operation(
    provider_name: str,
    operation: str,
    destination: str,
    *,
    consent_verified: bool,
    free_tier_confirmed: bool,
) -> bool:
    """Register explicit approvals for a single provider, operation and URL."""
    scope = (_normalize_provider(provider_name), operation.strip().lower(), destination)
    if not (all(scope) and consent_verified and free_tier_confirmed):
        return False
    _SCOPED_PRIVACY_APPROVALS.add(scope)
    _SCOPED_ZERO_COST_APPROVALS.add(scope)
    return True


def has_scoped_cloud_consent(provider_name: str, operation: str, destination: str) -> bool:
    return (_normalize_provider(provider_name), operation, destination) in _SCOPED_PRIVACY_APPROVALS


def is_zero_cost_eligible(
    provider_name: str, *, operation: str = "", destination: str = ""
) -> bool:
    name = _normalize_provider(provider_name)
    return name in _ZERO_COST_VERIFIED or (name, operation, destination) in _SCOPED_ZERO_COST_APPROVALS


def provider_authorization_state(provider_name: str) -> ProviderAuthorizationState | None:
    """Return the most specific eligibility state for a provider, or None."""
    name = _normalize_provider(provider_name)
    if name in _DENIED_PROVIDERS:
        return ProviderAuthorizationState.DENIED
    if name in _UNAVAILABLE_PROVIDERS:
        return ProviderAuthorizationState.TEMPORARILY_UNAVAILABLE
    if any(scope[0] == name for scope in _SCOPED_PRIVACY_APPROVALS) or _OPERATION_APPROVED.get(name):
        return ProviderAuthorizationState.OPERATION_APPROVED
    if name in _ZERO_COST_VERIFIED:
        return ProviderAuthorizationState.ZERO_COST_VERIFIED
    if name in _PRIVACY_APPROVED_PROVIDERS:
        return ProviderAuthorizationState.PRIVACY_APPROVED
    if name in _AVAILABLE_PROVIDERS:
        return ProviderAuthorizationState.AVAILABLE
    if name in _CONFIGURED_PROVIDERS:
        return ProviderAuthorizationState.CONFIGURED
    return None


def provider_dispatch_permitted(
    provider_name: str, operation: str = DEFAULT_OPERATION, *, destination: str = ""
) -> bool:
    """Return True only when a provider is fully eligible to receive an outbound
    payload for an operation.

    Dispatch requires all of: privacy approval, operation approval, verified
    zero-cost eligibility, and neither denied nor temporarily unavailable.
    Missing or uncertain approval fails closed.
    """
    name = _normalize_provider(provider_name)
    op = (operation or DEFAULT_OPERATION).strip().lower()
    if name in _DENIED_PROVIDERS:
        return False
    if name in _UNAVAILABLE_PROVIDERS:
        return False
    if has_scoped_cloud_consent(name, op, destination):
        return (name, op, destination) in _SCOPED_ZERO_COST_APPROVALS
    if name not in _PRIVACY_APPROVED_PROVIDERS:
        return False
    if op not in _OPERATION_APPROVED.get(name, set()):
        return False
    if name not in _ZERO_COST_VERIFIED:
        return False
    return True


def reset_provider_authorization() -> None:
    """Clear the provider authorization registry (test hook only)."""
    _CONFIGURED_PROVIDERS.clear()
    _AVAILABLE_PROVIDERS.clear()
    _PRIVACY_APPROVED_PROVIDERS.clear()
    _OPERATION_APPROVED.clear()
    _ZERO_COST_VERIFIED.clear()
    _SCOPED_PRIVACY_APPROVALS.clear()
    _SCOPED_ZERO_COST_APPROVALS.clear()
    _DENIED_PROVIDERS.clear()
    _UNAVAILABLE_PROVIDERS.clear()


def classify_cloud_privacy(
    prompt: str = "",
    system_prompt: str = "",
    history: list[tuple[str, str]] | None = None,
    memory: list[str] | None = None,
    tool_results: list[str] | None = None,
    preferences: list[str] | None = None,
    transcripts: list[str] | None = None,
    metadata: dict[str, str] | None = None,
    research_context: list[str] | None = None,
    audio: bool = False,
    images: list[str] | None = None,
    attachments: list[str] | None = None,
) -> PrivacyVerdict:
    """Classify the COMPLETE outbound payload for cloud processing.

    Every payload component is scanned: user prompt, system instructions,
    conversation history, retrieved memories, user preferences, tool results,
    transcripts, metadata, and research context. Audio, image/screenshot and
    attachment payloads are personal media and are denied for cloud LLM
    processing (cloud transmission of camera or screenshot content requires
    separate per-operation authorization; capture permission alone is
    insufficient).

    Never raises: on any exception or invalid (non-enum) result returns
    :attr:`PrivacyVerdict.UNCERTAIN`, which is treated as DENIED.
    """
    try:
        return _verified_verdict(
            _classify_cloud_privacy(
                prompt=prompt,
                system_prompt=system_prompt,
                history=history,
                memory=memory,
                tool_results=tool_results,
                preferences=preferences,
                transcripts=transcripts,
                metadata=metadata,
                research_context=research_context,
                audio=audio,
                images=images,
                attachments=attachments,
            )
        )
    except Exception:  # pragma: no cover - fail-closed defensive boundary
        logger.debug("Privacy classification failed closed")
        return PrivacyVerdict.UNCERTAIN


def _verified_verdict(verdict: PrivacyVerdict) -> PrivacyVerdict:
    """Reject malformed (non-enum) verdicts fail-closed."""
    if not isinstance(verdict, PrivacyVerdict):
        return PrivacyVerdict.UNCERTAIN
    return verdict


def _classify_cloud_privacy(
    prompt: str = "",
    system_prompt: str = "",
    history: list[tuple[str, str]] | None = None,
    memory: list[str] | None = None,
    tool_results: list[str] | None = None,
    preferences: list[str] | None = None,
    transcripts: list[str] | None = None,
    metadata: dict[str, str] | None = None,
    research_context: list[str] | None = None,
    audio: bool = False,
    images: list[str] | None = None,
    attachments: list[str] | None = None,
) -> PrivacyVerdict:
    """Classify the complete outbound payload. Raises on unexpected input."""
    text_parts: list[str] = []

    if prompt:
        text_parts.append(str(prompt))
    if system_prompt:
        text_parts.append(str(system_prompt))
    if history:
        for user_msg, bot_msg in history:
            if user_msg:
                text_parts.append(str(user_msg))
            if bot_msg:
                text_parts.append(str(bot_msg))
    if memory:
        for entry in memory:
            if entry:
                text_parts.append(str(entry))
    if tool_results:
        for entry in tool_results:
            if entry:
                text_parts.append(str(entry))
    if preferences:
        for entry in preferences:
            if entry:
                text_parts.append(str(entry))
    if transcripts:
        for entry in transcripts:
            if entry:
                text_parts.append(str(entry))
    if research_context:
        for entry in research_context:
            if entry:
                text_parts.append(str(entry))
    if metadata:
        for key, value in metadata.items():
            if key:
                text_parts.append(str(key))
            if value:
                text_parts.append(str(value))

    # Personal media is never part of an eligible cloud LLM payload.
    if audio:
        return PrivacyVerdict.DENIED
    if images:
        return PrivacyVerdict.DENIED
    if attachments:
        return PrivacyVerdict.DENIED

    text = "\n".join(text_parts)
    low = text.casefold()

    # Credentials and secrets anywhere in the complete payload deny cloud.
    for signal in _CREDENTIAL_SIGNALS:
        if signal in low:
            return PrivacyVerdict.DENIED

    # Permanently protected personal locations referenced anywhere deny cloud.
    # These are path-specific to avoid false positives on benign guidance.
    for signal in _PROTECTED_LOCATION_SIGNALS:
        if signal in low:
            return PrivacyVerdict.DENIED

    # Empty payload cannot be positively classified as public.
    if not text.strip():
        return PrivacyVerdict.UNCERTAIN

    # Oversized payloads are denied rather than risked.
    if len(text) > 12000:
        return PrivacyVerdict.DENIED

    return PrivacyVerdict.ELIGIBLE


def cloud_processing_permitted(
    prompt: str = "",
    system_prompt: str = "",
    history: list[tuple[str, str]] | None = None,
    memory: list[str] | None = None,
    tool_results: list[str] | None = None,
    audio: bool = False,
) -> PrivacyVerdict:
    """Return the :class:`PrivacyVerdict` for the complete outbound payload.

    Only :attr:`PrivacyVerdict.ELIGIBLE` authorizes cloud transmission.
    ``DENIED`` and ``UNCERTAIN`` both deny. Invalid results (including plain
    strings) are never accepted — callers must compare against the enum.
    """
    return classify_cloud_privacy(
        prompt=prompt,
        system_prompt=system_prompt,
        history=history,
        memory=memory,
        tool_results=tool_results,
        audio=audio,
    )


def privacy_verdict_for_test(
    prompt: str = "",
    system_prompt: str = "",
    history: list[tuple[str, str]] | None = None,
    memory: list[str] | None = None,
    tool_results: list[str] | None = None,
    audio: bool = False,
) -> PrivacyVerdict:
    """Public accessor used by regression tests to inspect the verdict."""
    return classify_cloud_privacy(
        prompt=prompt,
        system_prompt=system_prompt,
        history=history,
        memory=memory,
        tool_results=tool_results,
        audio=audio,
    )
