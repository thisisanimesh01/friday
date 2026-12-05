"""FRIDAY H.5 — rumik-oss native bilingual (Hinglish) TTS engine (optional).

Loads the 4-bit MLX ``rumik-oss-1`` model lazily and synthesizes **native
code-switched** Hindi-English speech (22 Indic languages + English, four
built-in female voices, no reference recording required).

The MLX runtime (``mlx-audio``) is an **optional** dependency. When it is not
importable (e.g. the stable ``.venv`` used by the test-suite and the installed
app), :meth:`RumikTTSEngine.is_available` returns ``False`` and callers fall
back to honest text — the rejected Kokoro Hinglish phonemization path is never
silently substituted.

Design constraints honoured:
  * Lazy initialization (model loaded on first use, once).
  * Bounded residency (single shared instance; explicit :meth:`shutdown`).
  * No playback and no microphone access; returns raw float32 samples only.
  * Fully offline; loads already-downloaded local weights only.
"""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Optional

import numpy as np

from friday.audio.prosody import DEFAULT_SOFTNESS, DEFAULT_SPEED, refine

logger = logging.getLogger(__name__)

# Default voice is a built-in female speaker; no reference clip is used.
DEFAULT_VOICE = "Ira"
# Gentle, warm delivery description (native rumik prosody control). The model
# exposes a natural-language ``description`` but no numeric speed scalar, so the
# speaking speed is refined with pitch-preserving time stretching (see prosody).
DEFAULT_DESCRIPTION = "warm, gentle, soft, relaxed, smooth, friendly Hindi accent"
SAMPLE_RATE = 24000


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    try:
        return float(raw) if raw else float(default)
    except ValueError:
        return float(default)


def _candidate_model_paths() -> list[Path]:
    """Ordered candidate locations for the rumik MLX weights."""
    paths: list[Path] = []
    env = os.getenv("FRIDAY_RUMIK_MODEL_PATH", "").strip()
    if env:
        paths.append(Path(env))
    paths.append(Path.home() / ".friday" / "models" / "rumik")
    # Workspace-local staging used during H.5 evaluation.
    paths.append(Path(__file__).resolve().parents[4] / ".h5-model" / "rumik")
    return paths


class RumikTTSEngine:
    """Lazy, optional native bilingual (Hinglish) MLX TTS engine."""

    def __init__(
        self,
        model_path: Optional[str | Path] = None,
        *,
        voice: Optional[str] = None,
        description: Optional[str] = None,
        speed: Optional[float] = None,
        softness: Optional[float] = None,
    ):
        self._model_path = Path(model_path) if model_path else self._resolve_model_path()
        self.voice = (voice or os.getenv("FRIDAY_RUMIK_VOICE", DEFAULT_VOICE)).strip() or DEFAULT_VOICE
        self.description = (
            description or os.getenv("FRIDAY_RUMIK_DESC", DEFAULT_DESCRIPTION)
        ).strip() or DEFAULT_DESCRIPTION
        # H.5 refinement: configurable speaking speed (pitch-preserving) and
        # softness. Defaults: 1.15x and mild softness; override with env vars.
        self.speed = _env_float("FRIDAY_RUMIK_SPEED", DEFAULT_SPEED) if speed is None else float(speed)
        self.softness = (
            _env_float("FRIDAY_RUMIK_SOFTNESS", DEFAULT_SOFTNESS)
            if softness is None
            else float(softness)
        )
        self._model = None
        self._init_lock = threading.Lock()
        self._synth_lock = threading.Lock()
        self._unavailable_reason = ""

    @staticmethod
    def _resolve_model_path() -> Path:
        for p in _candidate_model_paths():
            if (p / "model.safetensors").is_file():
                return p
        # Return the primary candidate so is_available() can report precisely.
        return _candidate_model_paths()[0]

    def is_available(self) -> bool:
        """True only if the MLX runtime is importable and local weights exist."""
        if self._unavailable_reason:
            return False
        if not (self._model_path / "model.safetensors").is_file():
            self._unavailable_reason = f"weights not found at {self._model_path}"
            return False
        try:
            import mlx_audio  # noqa: F401
        except Exception as exc:  # noqa: BLE001 - optional dependency
            self._unavailable_reason = f"mlx-audio unavailable ({type(exc).__name__})"
            return False
        return True

    def _ensure_loaded(self) -> bool:
        if self._model is not None:
            return True
        if not self.is_available():
            return False
        with self._init_lock:
            if self._model is not None:
                return True
            try:
                from mlx_audio.tts.utils import load

                self._model = load(str(self._model_path))
            except Exception as exc:  # noqa: BLE001
                self._unavailable_reason = f"load failed ({type(exc).__name__})"
                logger.warning("RumikTTS load failed: %s", type(exc).__name__)
                return False
        return True

    def synthesize(
        self,
        text: str,
        *,
        voice: Optional[str] = None,
        description: Optional[str] = None,
        max_tokens: int = 600,
        speed: Optional[float] = None,
        softness: Optional[float] = None,
        refine_audio: bool = True,
    ) -> Optional[np.ndarray]:
        """Synthesize ``text`` to float32 24 kHz samples, or ``None`` on failure.

        When ``refine_audio`` is True (default) the raw model audio is refined
        with the configured pitch-preserving speed and softness (H.5). Pass
        ``refine_audio=False`` to obtain the raw synthesized audio (used by the
        audition harness to capture the unrefined baseline).
        """
        if not text or not text.strip():
            return None
        if not self._ensure_loaded():
            return None
        target_voice = (voice or self.voice).strip() or DEFAULT_VOICE
        target_desc = (description or self.description).strip() or DEFAULT_DESCRIPTION
        target_speed = self.speed if speed is None else float(speed)
        target_soft = self.softness if softness is None else float(softness)
        try:
            with self._synth_lock:
                result = None
                for res in self._model.generate(
                    text,
                    voice=target_voice,
                    description=target_desc,
                    max_tokens=int(max_tokens),
                ):
                    result = res
                if result is None:
                    return None
                samples = np.asarray(result.audio, dtype=np.float32).reshape(-1)
                if samples.size == 0:
                    return None
                if refine_audio:
                    samples = refine(
                        samples,
                        speed=target_speed,
                        softness=target_soft,
                        sample_rate=SAMPLE_RATE,
                    )
                return samples
        except Exception as exc:  # noqa: BLE001
            logger.warning("RumikTTS synthesis failed: %s", type(exc).__name__)
            return None

    def shutdown(self) -> None:
        """Drop the resident model and release its memory."""
        with self._init_lock:
            self._model = None
        import gc

        gc.collect()


_SHARED: Optional[RumikTTSEngine] = None
_SHARED_LOCK = threading.Lock()


def get_shared_rumik_engine() -> RumikTTSEngine:
    """Return the single shared rumik engine (lazy, never loads until used)."""
    global _SHARED
    if _SHARED is None:
        with _SHARED_LOCK:
            if _SHARED is None:
                _SHARED = RumikTTSEngine()
    return _SHARED
