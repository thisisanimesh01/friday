"""Voice Profile abstraction and registry for FRIDAY.

Defines parameters for stylistic voice presentation (e.g. 'friday-gentle'
inspired by gentle, warm, and soft conversational delivery), managing voice
selection, speech rate, pitch/tone hints, language fallbacks, and engine routing.

Phase 4.1 (Voice Abstraction Hardening) extends this module — additively and
backward compatibly — so that a voice is described by *separable*, replaceable
concerns:

  * identity        — ``profile_id`` / ``display_name`` / ``primary_voice``
  * TTS backend     — ``engine`` (+ optional ``backend`` / ``model_weights_path``)
  * languages       — ``supported_languages``
  * speaking speed  — ``speech_rate`` (and the derived neural speed scalar)
  * pronunciation   — ``pronunciation`` (speech-only lexicon/normalisation id)
  * expressiveness  — ``expressiveness`` / ``target_style`` / ``style_strength``
  * custom assets   — ``embedding_path`` / ``reference_path`` (private, non-tracked)
  * consent         — ``consent_reference`` (custom/human voices only)
  * rollback        — ``rollback_to`` (previous approved profile id)

The default profiles are unchanged: ``hinata`` (Kokoro-82M ONNX, en-us, 1.14x)
and ``friday-standard`` (native) keep their exact existing parameters, so current
behaviour and routing are preserved. New fields are all optional with neutral
defaults. No intelligence, personality, memory or action code is touched.
"""

import importlib.util
import logging
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# Logical TTS backends understood by the registry. ``neural`` = Kokoro-82M ONNX
# (approved Hinata path); ``native`` = macOS ``say`` fallback. Future adapters
# (e.g. a custom human-voice backend) register under a new id here.
KNOWN_BACKENDS: frozenset[str] = frozenset({"neural", "native"})

# Spoken languages a profile may declare. ``hinglish`` is Romanized Hindi; the
# honest text fallback for Hinglish/mixed responses is routing behaviour and is
# intentionally not a TTS language here.
KNOWN_LANGUAGES: frozenset[str] = frozenset({"en", "hi", "hinglish", "ja"})


class VoiceProfileError(Exception):
    """Base error for voice-profile configuration problems."""


class VoiceProfileValidationError(VoiceProfileError):
    """Raised when a profile fails validation and validation is required."""


class VoiceRollbackError(VoiceProfileError):
    """Raised when a rollback is requested with no recorded history (fail closed)."""


@dataclass(frozen=True)
class VoiceProfile:
    """Configuration profile defining acoustic and stylistic voice characteristics.

    All Phase 4.1 fields are optional with defaults that reproduce the previous
    behaviour, so existing construction sites remain valid.
    """

    profile_id: str
    display_name: str
    engine: str
    primary_voice: str
    hindi_voice: str
    speech_rate: int
    fallback_voice: str = "Samantha"
    volume: float = 1.0
    pitch_adjustment: float = 0.0  # Semitone offset where supported (-5.0 to +5.0)
    style_strength: float = 1.0    # Conditioning/style strength (0.0 to 1.0)
    reference_path: Optional[str] = None
    description: str = ""
    target_style: str = "gentle"
    supported_languages: list[str] = field(default_factory=lambda: ["en", "hi", "ja"])

    # --- Phase 4.1 additive, separable concerns (all optional) ---
    # Logical backend id; defaults to ``engine`` when ``None`` (resolved_backend).
    backend: Optional[str] = None
    # Future custom model weights (private, non-tracked absolute/relative path).
    model_weights_path: Optional[str] = None
    # Custom voice embedding (e.g. a Kokoro-style ``.npy`` style vector).
    embedding_path: Optional[str] = None
    # Speech-only pronunciation/lexicon profile id (e.g. "hi-devanagari").
    pronunciation: Optional[str] = None
    # Expressive delivery profile id (complements target_style/style_strength).
    expressiveness: Optional[str] = None
    # Consent artefact id/reference for custom (e.g. human) voices.
    consent_reference: Optional[str] = None
    # Previous approved profile id to revert to on rollback/removal.
    rollback_to: Optional[str] = None
    # Marks a custom (e.g. recorded human) voice that carries private assets.
    is_custom: bool = False
    profile_version: str = "1.0"

    @property
    def resolved_backend(self) -> str:
        """Return the effective backend id (``backend`` or ``engine``)."""
        return self.backend or self.engine

    def supports_language(self, language: str) -> bool:
        """Return True if ``language`` is declared supported by this profile."""
        return (language or "").strip().lower() in {lang.lower() for lang in self.supported_languages}


@dataclass(frozen=True)
class VoiceValidationResult:
    """Outcome of validating a :class:`VoiceProfile`."""

    profile_id: str
    is_valid: bool
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class VoiceRemovalResult:
    """Outcome of removing a custom voice's private assets."""

    profile_id: str
    ok: bool
    removed_paths: tuple[str, ...] = ()
    reverted_to: Optional[str] = None
    error: str = ""


def default_voices_dir() -> Path:
    """Resolve the private, non-tracked base directory for voice assets.

    Mirrors ``friday.audio.voice_reference.VoiceReferenceValidator`` so all voice
    assets share one authorized root outside the git repository.
    """
    return Path.home() / "Library" / "Application Support" / "Friday" / "voices"


def _resolve_within(path: str, base: Path) -> Optional[Path]:
    """Resolve ``path`` and return it only if it stays within ``base``.

    Relative paths are anchored at ``base``. Absolute paths and ``..`` traversal
    that escape ``base`` (including via symlinks) return ``None`` — this is the
    fail-closed guard that prevents private voice assets from escaping the
    authorized directory.
    """
    if not path:
        return None
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        candidate = base / candidate
    try:
        resolved = candidate.resolve(strict=False)
        base_resolved = base.resolve(strict=False)
    except (OSError, RuntimeError):
        return None
    if resolved == base_resolved or base_resolved in resolved.parents:
        return resolved
    return None


def backend_available(engine: str) -> bool:
    """Return True if the logical backend is present on this host.

    Lightweight capability probe only — it never imports the heavy backend or
    loads model weights. ``native`` requires the macOS ``say`` binary; ``neural``
    requires the ``kokoro_onnx`` package to be importable.
    """
    engine = (engine or "").strip().lower()
    if engine == "native":
        return shutil.which("say") is not None
    if engine == "neural":
        try:
            return importlib.util.find_spec("kokoro_onnx") is not None
        except (ImportError, ValueError):
            return False
    return False


class VoiceProfileValidator:
    """Validates a :class:`VoiceProfile` without side effects.

    Checks (fail-closed where safety matters):

    * backend id is known and (optionally) available on this host;
    * at least one supported language, all of which are known;
    * speaking speed is positive;
    * custom asset paths resolve **within** the authorized voices directory
      (path escape is an error; a missing file is a warning);
    * custom (human) voices carry a consent reference.
    """

    def __init__(self, *, base_dir: Optional[Path] = None, check_backend: bool = True):
        self.base_dir = Path(base_dir) if base_dir else default_voices_dir()
        self.check_backend = check_backend

    def validate(self, profile: VoiceProfile) -> VoiceValidationResult:
        errors: list[str] = []
        warnings: list[str] = []

        backend = profile.resolved_backend
        if backend not in KNOWN_BACKENDS:
            errors.append(f"unknown backend '{backend}'")
        elif self.check_backend and not backend_available(backend):
            warnings.append(f"backend '{backend}' not available on this host")

        if not profile.supported_languages:
            errors.append("no supported languages declared")
        else:
            for lang in profile.supported_languages:
                if lang.strip().lower() not in KNOWN_LANGUAGES:
                    errors.append(f"unsupported language '{lang}'")

        if profile.speech_rate <= 0:
            errors.append("speech_rate must be positive")

        # Custom asset paths must stay inside the authorized directory.
        asset_fields = (
            ("embedding_path", profile.embedding_path),
            ("reference_path", profile.reference_path),
            ("model_weights_path", profile.model_weights_path),
        )
        for name, value in asset_fields:
            if not value:
                continue
            resolved = _resolve_within(value, self.base_dir)
            if resolved is None:
                errors.append(f"{name} escapes the authorized voices directory")
                continue
            if not resolved.is_file():
                warnings.append(f"{name} not found: {resolved}")

        # Consent is mandatory for custom (e.g. recorded human) voices.
        if profile.is_custom and not (profile.consent_reference or "").strip():
            errors.append("custom voice requires a consent_reference")

        return VoiceValidationResult(
            profile_id=profile.profile_id,
            is_valid=not errors,
            errors=tuple(errors),
            warnings=tuple(warnings),
        )


class VoiceRegistry:
    """Manages available voice profiles, defaults, activation and rollback."""

    def __init__(self) -> None:
        self._profiles: dict[str, VoiceProfile] = {}
        self._active_id: Optional[str] = None
        self._history: list[str] = []
        self._register_default_profiles()

    def _register_default_profiles(self) -> None:
        # 1. hinata / friday-gentle: Default Hinata Hyuga neural voice
        # Soft, warm, calm feminine voice with gentle conversational pacing (+20% approved speed: 200 wpm / 1.14x)
        self.register(
            VoiceProfile(
                profile_id="hinata",
                display_name="Hinata Hyuga (Neural Conditioning)",
                engine="neural",
                primary_voice="hinata",
                hindi_voice="Lekha",
                speech_rate=200,
                fallback_voice="Samantha",
                volume=1.0,
                description="Soft, gentle, warm feminine voice with calm delivery conditioned for Hinata Hyuga.",
                target_style="gentle",
            )
        )

        # Alias friday-gentle -> hinata
        self.register(
            VoiceProfile(
                profile_id="friday-gentle",
                display_name="Friday Gentle (Hinata Hyuga Neural)",
                engine="neural",
                primary_voice="hinata",
                hindi_voice="Lekha",
                speech_rate=200,
                fallback_voice="Samantha",
                volume=1.0,
                description="Soft, calm, and reassuring feminine voice with gentle conversational pacing.",
                target_style="gentle",
            )
        )

        # 2. friday-standard: Standard assistant voice
        self.register(
            VoiceProfile(
                profile_id="friday-standard",
                display_name="Friday Standard",
                engine="native",
                primary_voice="Samantha",
                hindi_voice="Lekha",
                speech_rate=185,
                fallback_voice="Samantha",
                volume=1.0,
                description="Clear, articulate, standard assistant voice.",
                target_style="standard",
            )
        )

    def register(self, profile: VoiceProfile, *, validate: bool = False) -> None:
        """Register a voice profile.

        ``validate=True`` runs :class:`VoiceProfileValidator` first and raises
        :class:`VoiceProfileValidationError` on an invalid profile. The default
        (``False``) preserves the previous zero-validation behaviour.
        """
        if validate:
            result = VoiceProfileValidator().validate(profile)
            if not result.is_valid:
                raise VoiceProfileValidationError(
                    f"invalid voice profile '{profile.profile_id}': " + "; ".join(result.errors)
                )
        self._profiles[profile.profile_id] = profile

    def get_profile(self, profile_id: Optional[str] = None) -> VoiceProfile:
        """Retrieve voice profile by ID, falling back to environment or default."""
        target_id = profile_id or os.getenv("TTS_VOICE_PROFILE", "hinata")
        if target_id in self._profiles:
            return self._profiles[target_id]
        logger.warning(f"Voice profile '{target_id}' not found. Falling back to 'hinata'.")
        return self._profiles["hinata"]

    def list_profiles(self) -> list[VoiceProfile]:
        """Return list of all registered voice profiles."""
        return list(self._profiles.values())

    # --- Phase 4.1: activation + rollback (additive; no effect on get_profile) ---

    @property
    def active_profile_id(self) -> Optional[str]:
        """Return the currently activated profile id, or ``None`` if unset."""
        return self._active_id

    def activate(self, profile_id: str) -> VoiceProfile:
        """Activate ``profile_id`` and record the previous one for rollback."""
        if profile_id not in self._profiles:
            raise VoiceProfileError(f"voice profile '{profile_id}' is not registered")
        if self._active_id is not None and self._active_id != profile_id:
            self._history.append(self._active_id)
        self._active_id = profile_id
        return self._profiles[profile_id]

    def rollback(self) -> VoiceProfile:
        """Revert to the previously activated profile (fail closed if none)."""
        if not self._history:
            raise VoiceRollbackError("no previous voice profile to roll back to")
        target = self._history.pop()
        self._active_id = target
        return self._profiles[target]

    def remove_custom_voice(
        self, profile_id: str, *, base_dir: Optional[Path] = None
    ) -> VoiceRemovalResult:
        """Remove a custom voice's private assets and unregister it.

        Fail-closed: refuses non-custom profiles, custom profiles without a
        consent reference, and any asset path that escapes the authorized voices
        directory. On success the active profile reverts to ``rollback_to`` (if
        registered) or is cleared. Never touches the default approved profiles.
        """
        profile = self._profiles.get(profile_id)
        if profile is None:
            return VoiceRemovalResult(profile_id, False, error="profile not registered")
        if not profile.is_custom:
            return VoiceRemovalResult(profile_id, False, error="not a custom voice")
        if not (profile.consent_reference or "").strip():
            return VoiceRemovalResult(profile_id, False, error="custom voice requires a consent_reference")

        base = Path(base_dir) if base_dir else default_voices_dir()
        removed: list[str] = []
        for value in (profile.embedding_path, profile.reference_path, profile.model_weights_path):
            if not value:
                continue
            resolved = _resolve_within(value, base)
            if resolved is None:
                return VoiceRemovalResult(
                    profile_id, False, error="asset path escapes the authorized voices directory"
                )
            try:
                resolved.unlink(missing_ok=True)
            except OSError as exc:
                return VoiceRemovalResult(profile_id, False, error=f"failed to remove asset: {exc}")
            removed.append(str(resolved))

        self._profiles.pop(profile_id, None)
        self._history = [pid for pid in self._history if pid != profile_id]

        reverted_to: Optional[str] = None
        if self._active_id == profile_id:
            target = profile.rollback_to
            if target and target in self._profiles:
                self._active_id = target
                reverted_to = target
            else:
                self._active_id = None

        return VoiceRemovalResult(profile_id, True, tuple(removed), reverted_to)
