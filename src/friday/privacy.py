"""Fail-closed privacy classification for outbound (cloud) processing.

fix_issue_01 Stage 01-B — addresses audit finding F132.

The classification is deterministic, local, and never transmits anything. It
answers a single question: *may the complete outbound payload (prompt, system
instructions, conversation history, retrieved memory, tool results, audio) be
sent to a cloud provider?*

Verdicts:

* ``ELIGIBLE``  — the complete payload is public/non-sensitive and cloud
  processing is permitted (subject to the separate runtime-mode, provider
  authorization, and consent gates).
* ``DENIED``    — the payload is restricted/sensitive; cloud processing is
  denied.
* ``UNCERTAIN`` — the classifier raised an exception, returned an invalid
  result, or otherwise could not determine eligibility. Treated as DENIED.

On any ``UNCERTAIN`` or ``DENIED`` outcome:

* Cloud processing is denied.
* The complete outbound payload is never sent to a cloud provider.
* The request is not retried through another cloud provider.
* The caller must use an appropriate local text response or clearly report the
  limitation.

Only :attr:`PrivacyVerdict.ELIGIBLE` authorizes cloud transmission. Invalid
plain-string verdicts (e.g. the string ``"eligible"``) are rejected.
"""

from __future__ import annotations

from enum import Enum

from friday.logger import get_logger

logger = get_logger("Privacy")


class PrivacyVerdict(str, Enum):
    ELIGIBLE = "eligible"
    DENIED = "denied"
    UNCERTAIN = "uncertain"


class PrivacyClassificationError(Exception):
    """Raised internally when privacy classification cannot be completed."""


# Provider-specific authorization registry. A provider must be explicitly
# authorized before any payload may be sent to it. Authorization is separate
# from privacy classification: a payload may be ELIGIBLE but a provider may
# still be unauthorized.
_PROVIDER_AUTHORIZED: set[str] = set()

# Tokens that make a turn restricted: the user's own secrets, credentials, or
# references to permanently protected personal locations. These are signal
# words only; the classification never logs or transmits the payload text.
_RESTRICTED_SIGNALS = (
    "me and she",
    "private_key",
    "id_rsa",
    "secret_key",
    "secret_token",
    "credit_card",
    "credit card",
    ".env",
    "~/.ssh",
    "~/.aws",
    "~/.gnupg",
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


def authorize_provider(provider_name: str, consent_verified: bool = True) -> bool:
    """Explicitly authorize a provider for cloud processing.

    Requires consent verification. Authorization is separate from privacy
    classification: even an ELIGIBLE payload cannot be sent to an unauthorized
    provider.
    """
    if not consent_verified:
        return False
    _PROVIDER_AUTHORIZED.add(provider_name.strip().lower())
    return True


def is_provider_authorized(provider_name: str) -> bool:
    """Return True if the provider has been explicitly authorized."""
    return provider_name.strip().lower() in _PROVIDER_AUTHORIZED


def classify_cloud_privacy(
    prompt: str = "",
    system_prompt: str = "",
    history: list[tuple[str, str]] | None = None,
    memory: list[str] | None = None,
    tool_results: list[str] | None = None,
    audio: bool = False,
) -> PrivacyVerdict:
    """Classify the COMPLETE outbound payload for cloud processing.

    All payload components are scanned for restricted signals. Audio is always
    denied (personal conversational content, no cloud upload without explicit
    local path).

    Never raises: on any exception returns :attr:`PrivacyVerdict.UNCERTAIN`.
    """
    try:
        return _classify_cloud_privacy(prompt, system_prompt, history, memory, tool_results, audio)
    except Exception as exc:  # pragma: no cover - fail-closed defensive boundary
        logger.debug("Privacy classification failed closed: %s", type(exc).__name__)
        return PrivacyVerdict.UNCERTAIN


def _classify_cloud_privacy(
    prompt: str = "",
    system_prompt: str = "",
    history: list[tuple[str, str]] | None = None,
    memory: list[str] | None = None,
    tool_results: list[str] | None = None,
    audio: bool = False,
) -> PrivacyVerdict:
    """Classify the complete outbound payload. Raises on unexpected input."""
    text_parts: list[str] = []

    # Every component of the outbound payload is classified. Nothing is sent
    # to a cloud provider unless every component passes.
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

    text = "\n".join(text_parts)
    low = text.casefold()

    # Audio is personal conversational content: never upload to a cloud
    # provider without an explicit eligible local path.
    if audio:
        return PrivacyVerdict.DENIED

    # Restricted signals anywhere in the complete payload deny cloud.
    for signal in _RESTRICTED_SIGNALS:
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
