"""Lower-trust remote client authorization and PrivacyGuard boundary."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from friday.security.action_guard import is_dangerous
from friday.security.privacy_guard import PROTECTED_FOLDER_NAME


class RemoteRiskTier(str, Enum):
    READ_ONLY_QUERY = "read_only_query"
    DEVICE_LOCAL_ACTION = "device_local_action"
    PRIVILEGED_HOST_ACTION = "privileged_host_action"


_PRIVILEGED_PATTERNS = (
    re.compile(r"\b(?:run|execute|open)\s+(?:terminal|shell|bash|zsh|command|script)\b", re.I),
    re.compile(r"\b(?:delete|remove|erase|modify|write|edit)\s+(?:file|folder|directory|disk)\b", re.I),
    re.compile(r"\b(?:shutdown|reboot|restart|sudo|chmod|chown|kill\s+process)\b", re.I),
    re.compile(r"\b(?:send\s+email|send\s+message|transfer\s+money|purchase|buy)\b", re.I),
)

_PROTECTED_TERMS = (
    PROTECTED_FOLDER_NAME.lower(),
    "documents/me",
    "documents/she",
    "photos library",
    "library/messages",
    "library/keychains",
    "library/mail",
    ".ssh",
    ".aws",
    ".gnupg",
    ".env",
)


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    tier: RemoteRiskTier
    reason: str


class RemoteActionPolicy:
    """Enforces deny-by-default remote boundaries for D.U.M.-E. requests."""

    def evaluate(self, text: str) -> PolicyDecision:
        cleaned = (text or "").strip()
        if not cleaned:
            return PolicyDecision(False, RemoteRiskTier.READ_ONLY_QUERY, "empty_request")

        lowered = cleaned.lower()
        for term in _PROTECTED_TERMS:
            if term in lowered:
                return PolicyDecision(False, RemoteRiskTier.PRIVILEGED_HOST_ACTION, "protected_path_denied")

        if is_dangerous(cleaned):
            return PolicyDecision(False, RemoteRiskTier.PRIVILEGED_HOST_ACTION, "dangerous_command_denied")

        for pat in _PRIVILEGED_PATTERNS:
            if pat.search(cleaned):
                return PolicyDecision(False, RemoteRiskTier.PRIVILEGED_HOST_ACTION, "remote_privilege_denied")

        return PolicyDecision(True, RemoteRiskTier.READ_ONLY_QUERY, "permitted")
