"""FRIDAY H.5 — CI guard for the 30-turn production validation (no audio/model).

Runs ``h5_production_validation.py`` in an isolated subprocess (fake STT, fake
instrumented TTS, deterministic model, non-executing dispatch) and asserts a
clean report. Heavy deps (kokoro/sounddevice) and the microphone/speakers are
never touched.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

_HERE = os.path.dirname(__file__)
_HARNESS = os.path.join(_HERE, "h5_production_validation.py")


def test_production_validation_30_turns_clean():
    env = dict(os.environ)
    env["PYTHONPATH"] = os.path.join(os.path.dirname(_HERE), "src")
    env["FRIDAY_MODE"] = "offline"
    proc = subprocess.run(
        [sys.executable, _HARNESS, "--ci"],
        capture_output=True, text=True, env=env, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    summary = json.loads(proc.stdout)
    assert summary["turns"] == 30
    assert summary["clean"] is True, summary["violations"]
    assert summary["violations"] == []
    # Only the two authorized local launches are dispatched.
    assert summary["dispatches"] == ["open calculator", "open notes"], summary["dispatches"]
