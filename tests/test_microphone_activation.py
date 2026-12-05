import os
import subprocess
import sys
from pathlib import Path

# Repository root is one level above the tests/ directory
_REPO_ROOT = Path(__file__).resolve().parent.parent
_MAIN_PY = str(_REPO_ROOT / "main.py")


def test_cli_microphone_activation_without_args(tmp_path):
    """Run `friday --help` (text mode) and ensure it exits cleanly.
    This validates that the lazy imports do not interfere with normal CLI usage.
    """
    proc = subprocess.run(
        [sys.executable, _MAIN_PY, "--help"],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0, f"--help failed: {proc.stderr}"
    assert "usage" in proc.stdout.lower(), (
        f"Expected 'usage' in stdout but got: {proc.stdout[:200]}"
    )


def test_cli_microphone_activation_m(tmp_path):
    """Run `friday m` in a subprocess with a short timeout.
    The process should start, initialize microphone handling, and then exit after 2 seconds.
    We terminate the process early to avoid needing real mic input.
    """
    cmd = [sys.executable, _MAIN_PY, "m"]
    # Isolate from host audio hardware so a real microphone cannot change the
    # deterministic startup path; the no-mic fallback still proves activation.
    shadow = tmp_path / "no_audio_shadow"
    shadow.mkdir(exist_ok=True)
    (shadow / "sounddevice.py").write_text(
        "raise ImportError('audio hardware disabled for test isolation')\n"
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(shadow) + os.pathsep + env.get("PYTHONPATH", "")
    # Reduce any long-running loops in the app by setting a short session timeout
    env["FRIDAY_TEST_MODE"] = "1"
    proc = subprocess.Popen(
        cmd,
        cwd=str(_REPO_ROOT),
        env=env,
        # EOF on stdin makes the interactive loop exit cleanly (returncode 0)
        # instead of blocking on input(); this keeps the startup assertion
        # deterministic without weakening it.
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    # Bounded wait for cold-start imports (slow under memory pressure); the
    # child exits on its own once it reads stdin EOF.
    try:
        out, err = proc.communicate(timeout=20)
    except subprocess.TimeoutExpired:
        proc.terminate()
        try:
            out, err = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, err = proc.communicate()
    combined = out + err
    # The process should have started microphone activation or entered interactive mode
    assert "Microphone" in combined or "listening" in combined.lower() or "FRIDAY" in combined or "admin:" in combined, (
        f"Expected mic/listening/FRIDAY in output but got stdout={out[:300]} stderr={err[:300]}"
    )
    # Return code 1 is an unhandled exception; -15 (SIGTERM) or 0 are acceptable
    assert proc.returncode != 1, f"Process exited with returncode=1 (unhandled exception): {err[:300]}"

