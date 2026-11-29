import subprocess, os, json, time


def test_cli_microphone_activation_without_args(tmp_path):
    """Run `friday` (text mode) and ensure it exits cleanly.
    This validates that the lazy imports do not interfere with normal CLI usage.
    """
    proc = subprocess.run([
        "python",
        "main.py",
        "--help",
    ], cwd=os.path.abspath(os.path.join(os.getcwd(), "..", "..", "friday-p882")), capture_output=True, text=True)
    assert proc.returncode == 0
    assert "Usage" in proc.stdout


def test_cli_microphone_activation_m(tmp_path):
    """Run `friday m` in a subprocess with a short timeout.
    The process should start, initialize microphone handling, and then exit after 2 seconds.
    We terminate the process early to avoid needing real mic input.
    """
    cmd = ["python", "main.py", "m"]
    env = os.environ.copy()
    # Reduce any long‑running loops in the app by setting a short session timeout
    env["FRIDAY_TEST_MODE"] = "1"
    proc = subprocess.Popen(cmd, cwd=os.path.abspath(os.path.join(os.getcwd(), "..", "..", "friday-p882")), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    # Allow it to run briefly then terminate
    time.sleep(2)
    proc.terminate()
    try:
        out, err = proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
    # The process should have started microphone activation message in stdout
    assert "Microphone" in out or "listening" in out.lower()
    # No unhandled exception should be present
    assert proc.returncode != 1
