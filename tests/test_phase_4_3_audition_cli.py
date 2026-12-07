"""FRIDAY Phase 4.3 — Interactive audition CLI tests (mocked audio only).

Runs the real CLI with --mock (no models, no audio device, no playback) and
scripted stdin. Verifies menu, model switching (load/unload), speed, playback
gating, WAV output, and exit.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "phase_4_3_audition_cli.py"


def _run(stdin: str, out_dir: Path, extra: list[str] | None = None) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(SCRIPT), "--mock", "--out", str(out_dir)] + (extra or [])
    return subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=120)


def test_menu_lists_four_voices(tmp_path):
    result = _run("x\n", tmp_path)
    assert result.returncode == 0, result.stderr
    for label in ("Kokoro Hinata", "Kokoro hf_beta", "Indus Inaya", "Jugnu Lite"):
        assert label in result.stdout


def test_select_generate_and_switch_unloads(tmp_path):
    stdin = "1\nHello there\n2\nनमस्ते\nx\n"
    result = _run(stdin, tmp_path)
    assert result.returncode == 0, result.stderr
    assert "loaded kokoro-hinata" in result.stdout
    assert "unloaded kokoro-hinata" in result.stdout
    assert "loaded kokoro-hf_beta" in result.stdout
    # Two WAVs generated (one per model), inside the authorized out dir.
    wavs = sorted(p.name for p in tmp_path.glob("*.wav"))
    assert len(wavs) == 2, wavs
    assert any("kokoro-hinata" in n for n in wavs)
    assert any("kokoro-hf_beta" in n for n in wavs)


def test_latency_and_model_displayed(tmp_path):
    result = _run("1\nHello\nx\n", tmp_path)
    assert "kokoro-hinata" in result.stdout
    assert "->" in result.stdout  # latency + path line


def test_speed_adjust_supported_and_persisted(tmp_path):
    result = _run("1\ns\n1.2\nx\n", tmp_path)
    assert result.returncode == 0, result.stderr
    assert "speed: 1.20x" in result.stdout


def test_playback_disabled_without_flag(tmp_path):
    result = _run("1\np\nx\n", tmp_path, extra=[])
    assert "[playback disabled" in result.stdout


def test_samples_listed(tmp_path):
    result = _run("l\nx\n", tmp_path)
    assert "everyday_hinglish" in result.stdout
    assert "devanagari_hindi" in result.stdout


def test_no_real_audio_device_touched(tmp_path):
    # Mock mode must never invoke afplay or a real backend.
    result = _run("1\nHello\nx\n", tmp_path)
    assert "afplay" not in result.stdout
    assert result.returncode == 0
    # Only generated WAVs exist; no playback occurred.
    assert list(tmp_path.glob("*.wav"))


def test_missing_dependency_does_not_crash(tmp_path):
    env = dict(os.environ, FRIDAY_AUDITION_TEST_MISSING_KOKORO="1")
    cmd = [sys.executable, str(SCRIPT), "--out", str(tmp_path)]
    result = subprocess.run(
        cmd, input="1\nx\n", capture_output=True, text=True, timeout=120, env=env
    )
    assert result.returncode == 0, result.stderr
    assert "failed to load kokoro-hinata" in result.stdout
    assert "Traceback" not in result.stderr
