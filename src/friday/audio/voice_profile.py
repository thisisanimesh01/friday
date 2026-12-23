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

Registry activation is deliberately distinct from *production usability*: a
custom profile may be activated in the registry while still being unusable at
runtime (e.g. its private assets are missing). ``VoiceRegistry.is_usable`` is the
production-readiness gate; the actual TTS runtime (Kokoro/native engines) makes
its own availability decision and is never modified here.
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
# (approved Hinata path); ``native`` = macOS ``say`` fallback. ``sarvam`` = Sarvam
# AI Bulbul v4 Flash online TTS. Future adapters (e.g. a custom human-voice backend)
# register under a new id here.
KNOWN_BACKENDS: frozenset[str] = frozenset({"neural", "native", "sarvam", "orpheus"})

# Spoken languages a profile may declare. ``hinglish`` is Romanized Hindi; the
# honest text fallback for Hinglish/mixed responses is routing behaviour and is
# intentionally not a TTS language here.
KNOWN_LANGUAGES: frozenset[str] = frozenset({"en", "hi", "hinglish", "ja"})

# Shared, built-in asset filenames that must never be deleted by custom-voice
# removal (they belong to the approved Kokoro/Hinata path, not to a custom voice).
PROTECTED_ASSET_FILENAMES: frozenset[str] = frozenset(
    {"kokoro-v1.0.onnx", "voices-v1.0.bin", "hinata_voice.npy", "hinata_reference.wav"}
)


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
    # Consent artefact id/reference for custom (e.g. human) voices. This is
    # *metadata only* — it records that a consent artefact exists; it is NOT
    # proof that informed consent was actually obtained.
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

    def declared_assets(self) -> tuple[str, ...]:
        """Return the declared private asset paths (embedding/reference/weights)."""
        return tuple(v for v in (self.embedding_path, self.reference_path, self.model_weights_path) if v)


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
    authorized directory. The base directory itself is not an owned asset.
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
    if resolved == base_resolved:
        return None
    if base_resolved in resolved.parents:
        return resolved
    return None


def backend_available(engine: str) -> bool:
    """Return True if the logical backend is present on this host.

    Lightweight capability probe only — it never imports the heavy backend or
    loads model weights. ``native`` requires the macOS ``say`` binary; ``neural``
    requires the ``kokoro_onnx`` package to be importable; ``sarvam`` requires
    network access and valid SARVAM_API_KEY.
    """
    engine = (engine or "").strip().lower()
    if engine == "native":
        return shutil.which("say") is not None
    if engine == "neural":
        try:
            return importlib.util.find_spec("kokoro_onnx") is not None
        except (ImportError, ValueError):
            return False
    if engine == "sarvam":
        # Sarvam requires API key and online authorization
        if not os.getenv("SARVAM_API_KEY"):
            return False
        return os.getenv("CLOUD_TTS_AUTHORIZED", "false").lower() in ("1", "true", "yes")
    if engine == "orpheus":
        # Lightweight probe: package importable. Never loads weights.
        try:
            if importlib.util.find_spec("mlx") is None:
                return False
            if importlib.util.find_spec("mlx_audio") is None:
                return False
        except (ImportError, ValueError):
            return False
        try:
            from friday.audio.engines.orpheus import OrpheusTTSEngine  # noqa: F401
            return True
        except Exception:
            return False
    return False


class VoiceProfileValidator:
    """Validates a :class:`VoiceProfile` without side effects.

    Checks (fail-closed where safety matters):

    * backend id is known and (optionally) available on this host;
    * at least one supported language, all of which are known;
    * speaking speed is positive;
    * custom asset paths resolve **within** the authorized voices directory
      (path escape is an error; a missing file is a warning, or an error when
      ``require_assets`` is set — used for production readiness);
    * custom (human) voices carry a consent reference (metadata only).
    """

    def __init__(
        self,
        *,
        base_dir: Optional[Path] = None,
        check_backend: bool = True,
        require_assets: bool = False,
        check_assets: bool = True,
    ):
        self.base_dir = Path(base_dir) if base_dir else default_voices_dir()
        self.check_backend = check_backend
        self.require_assets = require_assets
        self.check_assets = check_assets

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

        # Custom asset paths must stay inside the authorized directory. Asset
        # containment is a runtime/usability concern; registry activation skips
        # it (``check_assets=False``) because the registry does not own a base dir.
        declared = profile.declared_assets()
        if self.check_assets:
            if self.require_assets and profile.is_custom and not declared:
                errors.append("custom voice declares no assets")
            for value in declared:
                resolved = _resolve_within(value, self.base_dir)
                if resolved is None:
                    errors.append("asset path escapes the authorized voices directory")
                    continue
                if not resolved.is_file():
                    message = f"asset not found: {resolved}"
                    if self.require_assets and profile.is_custom:
                        errors.append(message)
                    else:
                        warnings.append(message)

        # Consent is mandatory for custom (e.g. recorded human) voices. This is
        # presence of a metadata reference only, never proof of actual consent.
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
        self._listeners: list = []
        self._register_default_profiles()

    def add_listener(self, callback) -> None:
        """Register a ``callback(profile_id)`` notified on profile/activation changes.

        Used by the voice router to invalidate cached routing decisions and voice
        handles when a profile is registered, removed, activated or rolled back.
        """
        if callback not in self._listeners:
            self._listeners.append(callback)

    def _notify(self, profile_id: Optional[str]) -> None:
        for callback in list(self._listeners):
            try:
                callback(profile_id)
            except Exception:  # noqa: BLE001 - a listener must never break routing
                logger.debug("voice registry listener failed", exc_info=True)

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

        # 3. libra-nina: Temporary unified female voice (Libra-TTS Nina) across
        # English / Hindi / Hinglish. Selected only when FRIDAY_UNIFIED_VOICE is
        # set; Hinata remains the approved rollback target. Non-custom (no cloning).
        self.register(
            VoiceProfile(
                profile_id="libra-nina",
                display_name="Libra-TTS Nina (Temporary Unified Female)",
                engine="neural",
                primary_voice="libra-nina",
                hindi_voice="libra-nina",
                speech_rate=200,
                fallback_voice="Samantha",
                volume=1.0,
                supported_languages=["en", "hi", "hinglish"],
                description="Temporary unified female voice (Libra-TTS Nina) across English/Hindi/Hinglish; rollback to Hinata.",
                target_style="calm",
                rollback_to="hinata",
                is_custom=False,
            )
        )

        # 4. sarvam-ishita: Sarvam AI Bulbul v4 Flash - Ishita (Hinglish customer care)
        # Soft, warm, youthful female voice for natural Hinglish conversation
        self.register(
            VoiceProfile(
                profile_id="sarvam-ishita",
                display_name="Sarvam Ishita (Hinglish Customer Care)",
                engine="sarvam",
                backend="sarvam",
                primary_voice="ishita_enhi_customer",
                hindi_voice="ishita_enhi_customer",
                speech_rate=200,
                fallback_voice="Samantha",
                volume=1.0,
                supported_languages=["en", "hi", "hinglish"],
                description="Sarvam Bulbul v4 Flash - Ishita: soft, warm, youthful female voice for natural Hinglish conversation.",
                target_style="warm",
                rollback_to="hinata",
                is_custom=False,
            )
        )

        # 5. sarvam-simran: Sarvam AI Bulbul v4 Flash - Simran (Hinglish customer care)
        # Soft, warm, youthful female voice for natural Hinglish conversation
        self.register(
            VoiceProfile(
                profile_id="sarvam-simran",
                display_name="Sarvam Simran (Hinglish Customer Care)",
                engine="sarvam",
                backend="sarvam",
                primary_voice="simran_enhi_customer",
                hindi_voice="simran_enhi_customer",
                speech_rate=200,
                fallback_voice="Samantha",
                volume=1.0,
                supported_languages=["en", "hi", "hinglish"],
                description="Sarvam Bulbul v4 Flash - Simran: soft, warm, youthful female voice for natural Hinglish conversation.",
                target_style="warm",
                rollback_to="hinata",
                is_custom=False,
            )
        )

        # 6. sarvam-ritu: Sarvam AI Bulbul v4 Flash - Ritu (Hindi customer care warm)
        # Soft, warm, youthful female voice for Hindi and Hinglish conversation
        self.register(
            VoiceProfile(
                profile_id="sarvam-ritu",
                display_name="Sarvam Ritu (Hindi Customer Care Warm)",
                engine="sarvam",
                backend="sarvam",
                primary_voice="ritu_hi_customer_warm",
                hindi_voice="ritu_hi_customer_warm",
                speech_rate=200,
                fallback_voice="Samantha",
                volume=1.0,
                supported_languages=["en", "hi", "hinglish"],
                description="Sarvam Bulbul v4 Flash - Ritu: soft, warm, youthful female voice for Hindi/Hinglish conversation.",
                target_style="warm",
                rollback_to="hinata",
                is_custom=False,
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
        self._notify(profile.profile_id)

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

    def _validate_for_activation(self, profile: VoiceProfile) -> None:
        """Reject activation of an invalid custom profile (fail closed).

        Registry activation validates identity/config/consent only — asset
        containment and presence are runtime concerns (see ``is_usable``).
        """
        if not profile.is_custom:
            return
        result = VoiceProfileValidator(check_backend=False, check_assets=False).validate(profile)
        if not result.is_valid:
            raise VoiceProfileValidationError(
                f"custom voice profile '{profile.profile_id}' is invalid: " + "; ".join(result.errors)
            )

    def activate(self, profile_id: str) -> VoiceProfile:
        """Activate ``profile_id`` and record the previous one for rollback.

        Invalid custom profiles cannot be activated. Activation is a registry
        operation only — it does not load or prove any TTS runtime asset.
        """
        profile = self._profiles.get(profile_id)
        if profile is None:
            raise VoiceProfileError(f"voice profile '{profile_id}' is not registered")
        self._validate_for_activation(profile)
        if self._active_id is not None and self._active_id != profile_id:
            self._history.append(self._active_id)
        self._active_id = profile_id
        self._notify(profile_id)
        return profile

    def rollback(self) -> VoiceProfile:
        """Revert to the previously activated profile (fail closed if none).

        Skips profiles that are no longer registered or are invalid custom
        profiles (e.g. consent withdrawn), so a revoked/invalid custom voice can
        never be reactivated through rollback.
        """
        while self._history:
            target = self._history.pop()
            profile = self._profiles.get(target)
            if profile is None:
                continue
            if profile.is_custom:
                result = VoiceProfileValidator(check_backend=False, check_assets=False).validate(profile)
                if not result.is_valid:
                    logger.warning("skipping invalid custom profile on rollback: %s", target)
                    continue
            self._active_id = target
            self._notify(target)
            return profile
        raise VoiceRollbackError("no valid previous voice profile to roll back to")

    def is_usable(self, profile_id: str, *, base_dir: Optional[Path] = None) -> bool:
        """Return True if ``profile_id`` is production-usable.

        Built-in profiles are usable (the runtime makes its own availability
        check). A custom profile is usable only when it is valid *and* all of its
        required private assets exist — a missing-asset custom profile can never
        become a usable production voice.
        """
        profile = self._profiles.get(profile_id)
        if profile is None:
            return False
        base = Path(base_dir) if base_dir else default_voices_dir()
        result = VoiceProfileValidator(
            base_dir=base, check_backend=False, require_assets=profile.is_custom
        ).validate(profile)
        return result.is_valid

    def _protected_paths(self, base: Path) -> set[Path]:
        """Return resolved paths that custom-voice removal must never delete."""
        protected: set[Path] = set()
        for profile in self._profiles.values():
            if profile.is_custom:
                continue
            for value in profile.declared_assets():
                resolved = _resolve_within(value, base)
                if resolved is not None:
                    protected.add(resolved)
        for name in PROTECTED_ASSET_FILENAMES:
            try:
                protected.add((base / name).resolve(strict=False))
            except (OSError, RuntimeError):
                continue
        return protected

    def _is_protected(self, resolved: Path, protected: set[Path]) -> bool:
        """Return True if ``resolved`` is (or shares an inode with) a protected asset."""
        for other in protected:
            if resolved == other:
                return True
            try:
                if resolved.exists() and other.exists() and os.path.samefile(resolved, other):
                    return True
            except OSError:
                continue
        return False

    def _owned_asset(self, value: str, base: Path) -> Optional[tuple[Path, Path]]:
        """Return ``(original, resolved)`` for an owned asset, or ``None`` if it escapes.

        ``original`` is the declared path (a symlink is removed, not its target);
        ``resolved`` is the fully-resolved target used for containment/protection.
        """
        original = Path(value).expanduser()
        if not original.is_absolute():
            original = base / original
        resolved = _resolve_within(value, base)
        if resolved is None:
            return None
        return original, resolved

    def remove_custom_voice(
        self, profile_id: str, *, base_dir: Optional[Path] = None
    ) -> VoiceRemovalResult:
        """Remove a custom voice's explicitly owned private assets and unregister it.

        Guarantees (fail closed):

        * refuses non-custom profiles and custom profiles without a consent
          reference (metadata only);
        * pre-flights **all** declared assets first — if any escapes the
          authorized directory, resolves to a directory, or is a shared/built-in
          asset (directly or via symlink/hard link), **nothing** is deleted;
        * deletes only the declared paths (the symlink itself, never its target),
          never shared assets, built-in voices or unrelated files;
        * on a partial deletion failure the profile is **not** unregistered and
          ``ok`` is False, so an incomplete withdrawal never looks successful;
        * on success reverts the active profile to ``rollback_to`` (if registered)
          or clears it.
        """
        profile = self._profiles.get(profile_id)
        if profile is None:
            return VoiceRemovalResult(profile_id, False, error="profile not registered")
        if not profile.is_custom:
            return VoiceRemovalResult(profile_id, False, error="not a custom voice")
        if not (profile.consent_reference or "").strip():
            return VoiceRemovalResult(profile_id, False, error="custom voice requires a consent_reference")

        base = Path(base_dir) if base_dir else default_voices_dir()
        protected = self._protected_paths(base)

        # Phase A — pre-flight every asset; abort before deleting anything.
        preflight: list[tuple[Path, Path]] = []
        for value in profile.declared_assets():
            owned = self._owned_asset(value, base)
            if owned is None:
                return VoiceRemovalResult(
                    profile_id, False, error="asset path escapes the authorized voices directory"
                )
            original, resolved = owned
            if resolved.is_dir():
                return VoiceRemovalResult(profile_id, False, error="refusing to remove a directory")
            if self._is_protected(resolved, protected):
                return VoiceRemovalResult(
                    profile_id, False, error="refusing to remove a shared/built-in asset"
                )
            preflight.append((original, resolved))

        # Phase B — delete owned paths, re-checking containment at deletion time.
        removed: list[str] = []
        failures: list[str] = []
        for original, _resolved in preflight:
            current = self._owned_asset(str(original), base)
            if current is None:
                failures.append("asset path changed to escape the authorized directory")
                continue
            _original, resolved = current
            if resolved.is_dir() or self._is_protected(resolved, protected):
                failures.append("asset became a directory or shared asset")
                continue
            try:
                os.unlink(_original)  # removes the file/symlink, never its target
            except FileNotFoundError:
                pass  # already absent — treated as removed
            except OSError as exc:
                failures.append(f"failed to remove {_original}: {exc}")
                continue
            removed.append(str(_original))

        if failures:
            return VoiceRemovalResult(
                profile_id, False, tuple(removed), error="; ".join(failures)
            )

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

        self._notify(profile_id)
        return VoiceRemovalResult(profile_id, True, tuple(removed), reverted_to)
