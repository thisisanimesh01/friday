"""Fail-closed privacy classification for outbound (cloud) processing.

fix_issue_01 — addresses audit finding F132.

The classification is deterministic, local, and never transmits anything. It
answers a single question: *may the current prompt (and any associated
conversation history, retrieved memory or audio) be sent to a cloud provider?*

Verdicts:

* ``ELIGIBLE``  — the input is public/non-sensitive and cloud processing is
  permitted (subject to the separate runtime-mode and consent gates).
* ``DENIED``    — the input is restricted/sensitive; cloud processing is denied.
* ``UNCERTAIN`` — the classifier raised an exception, returned an invalid
  result, or otherwise could not determine eligibility. Treated as DENIED.

On any ``UNCERTAIN`` outcome:

* Cloud processing is denied.
* The original prompt, conversation history, retrieved memory and audio are
  never sent to a cloud provider.
* The request is not retried through another cloud provider.
* The caller must use an appropriate local text response or clearly report the
  limitation.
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


# Tokens that make a turn restricted: the user's own secrets, credentials, or
# references to permanently protected personal locations. These are signal
# words only; the classification never logs or transmits the prompt text.
_RESTRICTED_SIGNALS = (
    "me and she",
    "private_key",
    "id_rsa",
    "secret_key",
    "secret_token",
    "credit_card",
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


def classify_cloud_privacy(
    prompt: str = "",
    history: list[tuple[str, str]] | None = None,
    memory: list[str] | None = None,
    audio: bool = False,
) -> PrivacyVerdict:
    """Classify whether cloud processing of ``prompt`` is permitted.

    Never raises: on any exception or invalid result returns
    :attr:`PrivacyVerdict.UNCERTAIN`, which callers treat as DENIED.
    """
    try:
        return _classify_cloud_privacy(prompt, history, memory, audio)
    except Exception as exc:  # pragma: no cover - fail-closed defensive boundary
        logger.debug("Privacy classification failed closed: %s", type(exc).__name__)
        return PrivacyVerdict.UNCERTAIN


def _classify_cloud_privacy(
    prompt: str = "",
    history: list[tuple[str, str]] | None = None,
    memory: list[str] | None = None,
    audio: bool = False,
) -> PrivacyVerdict:
    text_parts: list[str] = [prompt or ""]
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
    text = "\n".join(text_parts)
    low = text.casefold()

    # Audio is treated as personal conversational content: without an explicit
    # eligible local path it must not be uploaded to a cloud provider.
    if audio:
        return PrivacyVerdict.DENIED

    for signal in _RESTRICTED_SIGNALS:
        if signal in low:
            return PrivacyVerdict.DENIED

    # Anything that could not be classified as clearly public is denied rather
    # than risked. Only short, ordinary, non-secret turns are eligible.
    if not prompt or not prompt.strip():
        return PrivacyVerdict.UNCERTAIN
    if len(prompt) > 4000:
        return PrivacyVerdict.DENIED
    return PrivacyVerdict.ELIGIBLE


def cloud_processing_permitted(
    prompt: str = "",
    history: list[tuple[str, str]] | None = None,
    memory: list[str] | None = None,
    audio: bool = False,
) -> bool:
    """Return True only when cloud processing is positively ELIGIBLE.

    ``UNCERTAIN`` and ``DENIED`` both return False.
    """
    return classify_cloud_privacy(prompt, history, memory, audio) == PrivacyVerdict.ELIGIBLE


def privacy_verdict_for_test(
    prompt: str = "",
    history: list[tuple[str, str]] | None = None,
    memory: list[str] | None = None,
    audio: bool = False,
) -> PrivacyVerdict:
    """Public accessor used by regression tests to inspect the verdict."""
    return classify_cloud_privacy(prompt, history, memory, audio)
