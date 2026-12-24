"""Voice profile abstraction and registry for the Hannah-exclusive route.

Defines parameters for stylistic voice presentation and a small registry that
resolves the approved production profile. Only the Hannah voice is production
usable; no legacy neural, Kokoro/Hinata, Libra, Sarvam, or native ``say``
profile is registered here.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

# Logical TTS backends understood by the registry. ``hannah`` is the sole
# production backend (Groq Orpheus, canopylabs/orpheus-v1-english).
KNOWN_BACKENDS: frozenset[str] = frozenset({"hannah"})

# Spoken languages a profile may declare. English only in the Hannah-exclusive
# route; non-English responses use the honest text fallback.
KNOWN_LANGUAGES: frozenset[str] = frozenset({"en"})

# Shared, built-in asset filenames that must never be deleted. The Hannah route
# streams PCM from the provider and ships no voice weights locally.
PROTECTED_ASSET_FILENAMES: frozenset[str] = frozenset()


class VoiceProfileError(Exception):
    """Base error for voice-profile configuration problems."""


class VoiceProfileValidationError(VoiceProfileError):
    """Raised when a profile fails validation and validation is required."""


class VoiceRollbackError(VoiceProfileError):
    """Raised when a rollback is requested with no recorded history (fail closed)."""


@dataclass(frozen=True)
class VoiceProfile:
    """Configuration profile defining acoustic and stylistic voice characteristics.

    The default profile is ``hannah`` (Groq Orpheus, English, speaker hannah).
    All fields are optional with defaults that reproduce a neutral production
    profile, so existing construction sites remain valid.
    """

    profile_id: str = "hannah"
    display_name: str = "Hannah"
    engine: str = "hannah"
    primary_voice: str = "hannah"
    hindi_voice: str = ""
    speech_rate: int = 24000
    fallback_voice: str = ""
    volume: float = 1.0
    pitch_adjustment: float = 0.0
    style_strength: float = 1.0
    reference_path: Optional[str] = None
    description: str = "Production Hannah voice (Groq Orpheus, canopylabs/orpheus-v1-english)."
    target_style: str = "gentle"
    supported_languages: list[str] = field(default_factory=lambda: ["en"])

    backend: Optional[str] = None
    model_weights_path: Optional[str] = None
    embedding_path: Optional[str] = None
    pronunciation: Optional[str] = None
    expressiveness: Optional[str] = None
    consent_reference: Optional[str] = None
    rollback_to: Optional[str] = None
    is_custom: bool = False
    profile_version: str = "1.0"

    @property
    def resolved_backend(self) -> str:
        """Return the effective backend id (``backend`` or ``engine``)."""
        return self.backend or self.engine

    @property
    def is_usable(self) -> bool:
        """Identify the supported profile. Runtime authorization is checked separately."""
        return self.engine == "hannah"


class VoiceRegistry:
    """Registry of voice profiles.

    The Hannah-exclusive registry holds a single production profile
    (``hannah``). Custom/legacy profile registration, activation, rollback and
    removal are intentionally not supported: there is exactly one approved
    voice and no alternate voice can be activated.
    """

    def __init__(self) -> None:
        self._profiles: dict[str, VoiceProfile] = {
            "hannah": VoiceProfile(),
        }
        self._active: Optional[str] = "hannah"

    def get_profile(self, profile_id: Optional[str] = None) -> VoiceProfile:
        """Return the requested profile, or the production Hannah profile."""
        if profile_id is None:
            profile_id = self._active or "hannah"
        profile = self._profiles.get(profile_id)
        if profile is None:
            raise VoiceProfileError(f"Unknown voice profile: {profile_id!r}")
        return profile

    def list_profiles(self) -> list[VoiceProfile]:
        """List the registered production profiles."""
        return list(self._profiles.values())

    def is_usable(self, profile_id: str = "hannah") -> bool:
        """Return True only for the production Hannah profile."""
        try:
            return self.get_profile(profile_id).is_usable
        except VoiceProfileError:
            return False

    def register(self, profile: VoiceProfile) -> None:
        """Registration of alternate profiles is not supported (Hannah-exclusive)."""
        raise VoiceProfileError("Alternate voice profiles are not supported.")

    def __contains__(self, profile_id: object) -> bool:
        if not isinstance(profile_id, str):
            return False
        return profile_id in self._profiles
