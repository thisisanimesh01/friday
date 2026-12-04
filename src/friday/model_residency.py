"""FRIDAY H.2 — Session-aware model residency.

The conversational model is chosen **once per session** from the session's
language mode, never per turn:

  * English-only sessions  -> ``qwen2.5:3b``  (approved English default).
  * Multilingual sessions   -> ``qwen3:1.7b``  (English / Hindi / Hinglish).

When a session needs a different model than the one currently resident, the
previous model is unloaded first so both are not kept in memory at once on an
8 GB Apple M1. This avoids per-turn model switching (which H.1 measured at
~3.1 s per switch and ~1.9x warm latency) and avoids leaving an unnecessary
model resident across session transitions.

The manager is deterministic and side-effect bounded: the only external effect
is a best-effort ``ollama stop`` of the previous model during a transition.
It never downloads models, changes system settings or terminates unrelated
applications.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field
from typing import Optional

# Model names are overridable via configuration but default to the approved
# H.1 selection. English default is unchanged (qwen2.5:3b).
ENGLISH_MODEL = os.getenv("FRIDAY_ENGLISH_MODEL", "qwen2.5:3b").strip() or "qwen2.5:3b"
MULTILINGUAL_MODEL = os.getenv("FRIDAY_MULTILINGUAL_MODEL", "qwen3:1.7b").strip() or "qwen3:1.7b"


@dataclass
class ResidencySnapshot:
    """A point-in-time view of residency for honest capability reporting."""

    resident_model: Optional[str]
    activations: int
    unloads: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "resident_model": self.resident_model,
            "activations": self.activations,
            "unloads": list(self.unloads),
            "english_model": ENGLISH_MODEL,
            "multilingual_model": MULTILINGUAL_MODEL,
        }


class ModelResidencyManager:
    """Own which single conversational model is resident for the session."""

    def __init__(self) -> None:
        self._resident: Optional[str] = None
        self._activations = 0
        self._unloads: list[str] = []

    def model_for_session(self, multilingual: bool) -> str:
        """Return the model name a session of the given mode should use."""
        return MULTILINGUAL_MODEL if multilingual else ENGLISH_MODEL

    def activate(self, model: str, *, unload_previous: bool = True) -> str:
        """Make ``model`` the resident model, unloading any different one first."""
        if unload_previous and self._resident and self._resident != model:
            self._unload(self._resident)
        self._resident = model
        self._activations += 1
        return model

    def _unload(self, model: str) -> None:
        """Best-effort unload of ``model`` so it is not left resident."""
        try:
            subprocess.run(
                ["ollama", "stop", model],
                capture_output=True, text=True, timeout=15,
            )
        except Exception:  # noqa: BLE001 - unload is best-effort, never fatal
            pass
        self._unloads.append(model)

    @property
    def resident_model(self) -> Optional[str]:
        return self._resident

    def snapshot(self) -> ResidencySnapshot:
        return ResidencySnapshot(self._resident, self._activations, list(self._unloads))


_MANAGER: Optional[ModelResidencyManager] = None


def get_residency_manager() -> ModelResidencyManager:
    """Return the process-wide residency manager singleton."""
    global _MANAGER
    if _MANAGER is None:
        _MANAGER = ModelResidencyManager()
    return _MANAGER
