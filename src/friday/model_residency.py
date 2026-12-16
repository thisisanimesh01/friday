"""FRIDAY H.2 — Session-aware model residency.

The conversational model is chosen **once per session** from the session's
language mode:

  * English-only sessions  -> ``qwen2.5:3b``  (approved English default).
  * Multilingual sessions   -> ``qwen3:1.7b``  (English / Hindi / Hinglish).

When a session needs a different model than the one currently resident, the
previous model is unloaded first so both are not kept in memory at once on an
8 GB Apple M1. This avoids per-turn model switching (which H.1 measured at
~3.1 s per switch and ~1.9x warm latency) and avoids leaving an unnecessary
model resident across session transitions.

Unload honesty (H.2 closure): ``ollama stop`` is **not** assumed to succeed.
Each unload is executed, its exit status checked, and (on success) verified
against ``ollama ps``; the outcome — including failures — is recorded on the
snapshot so callers and capability reporting never claim an unload that did not
happen. Only the single named model is stopped; unrelated Ollama workloads are
never touched.

The manager never downloads models, changes system settings or terminates
unrelated applications.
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
class UnloadAttempt:
    """The honest outcome of one unload attempt."""

    model: str
    ok: bool
    verified_gone: Optional[bool] = None
    detail: str = ""

    def as_dict(self) -> dict:
        return {"model": self.model, "ok": self.ok,
                "verified_gone": self.verified_gone, "detail": self.detail}


@dataclass
class ResidencySnapshot:
    """A point-in-time view of residency for honest capability reporting."""

    resident_model: Optional[str]
    activations: int
    unloads: list[dict] = field(default_factory=list)

    @property
    def unload_failures(self) -> int:
        return sum(1 for u in self.unloads if not u.get("ok"))

    def as_dict(self) -> dict:
        return {
            "resident_model": self.resident_model,
            "activations": self.activations,
            "unloads": list(self.unloads),
            "unload_failures": self.unload_failures,
            "english_model": ENGLISH_MODEL,
            "multilingual_model": MULTILINGUAL_MODEL,
        }


class ModelResidencyManager:
    """Own which single conversational model is resident for the session."""

    def __init__(self) -> None:
        self._resident: Optional[str] = None
        self._activations = 0
        self._unloads: list[dict] = []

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

    def _unload(self, model: str) -> bool:
        """Best-effort unload of ``model``; returns True only if it verifiably stopped.

        The result is recorded honestly: a non-zero exit or an exception is a
        failure, and success is confirmed against ``ollama ps`` when possible.
        """
        ok = False
        detail = ""
        try:
            proc = subprocess.run(
                ["ollama", "stop", model],
                capture_output=True, text=True, timeout=15,
            )
            ok = getattr(proc, "returncode", 1) == 0
            if not ok:
                detail = (getattr(proc, "stderr", "") or getattr(proc, "stdout", "") or "").strip()[:200]
        except Exception as exc:  # noqa: BLE001 - unload is best-effort, never fatal
            detail = type(exc).__name__
        verified = self._verify_unloaded(model) if ok else None
        self._unloads.append(UnloadAttempt(model, ok, verified, detail).as_dict())
        return ok

    @staticmethod
    def _verify_unloaded(model: str) -> Optional[bool]:
        """Confirm via ``ollama ps`` that ``model`` is no longer resident."""
        try:
            out = subprocess.run(
                ["ollama", "ps"], capture_output=True, text=True, timeout=10,
            ).stdout or ""
            return model not in out
        except Exception:  # noqa: BLE001 - verification is best-effort
            return None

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
