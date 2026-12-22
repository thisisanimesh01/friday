# Phase 1 manual acceptance

Run from the root of an isolated Friday checkout. Use a disposable home and the offline runner for every command that imports Friday. The checks below cover text routing and synthetic security fixtures. They require no audio devices, display capture, cloud credentials or models.

## Prepare the Python environment

For a clean platform smoke test, use Python 3.10 or 3.11. For full-suite parity with GitHub CI, use Python 3.12. Installing packages requires network access. With approval to install, create a separate virtual environment and install the same dependencies used by the full CI job.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r .github/ci/requirements-test.txt
.venv/bin/python -m pip check
```

Use an existing equivalent interpreter when package installation is out of scope. The focused CLI and platform jobs install the project with `python -m pip install -e . -r .github/ci/requirements-test.txt`. A non-editable checkout remains supported through `main.py` and pytest's source layout. On Linux the offline runner requires a runner configured for an isolated network namespace. On macOS it uses the system sandbox. Continue only if the runner can apply its policy.

## Verify the text entry points

```sh
bash .github/ci/offline-test.sh .venv/bin/python -B main.py --version
bash .github/ci/offline-test.sh .venv/bin/python -B main.py --help
bash .github/ci/offline-test.sh .venv/bin/python -B main.py --mode offline --preview-request https://example.com/
bash .github/ci/offline-test.sh .venv/bin/python -B main.py --mode private --preview-request https://example.com/
printf '%s\n' 'What is my OS version?' 'What is my machine architecture?' 'How much RAM do I have?' 'How much disk space is free?' 'What is my battery status?' 'exit' |
  bash .github/ci/offline-test.sh .venv/bin/python -B main.py --mode offline --no-memory --diagnostics
```

- Version and help exit successfully. No providers or devices start.
- Both preview calls show `authorized: false` and `authorization_reason: OFFLINE_MODE`. A true allowlist field only describes the request shape. Preview exit status describes whether the preview ran.
- The text session keeps input and output audio inactive. Resource questions return local readings, a clearly labeled simulated reply or an unavailable result. A missing battery never yields a fabricated percentage.

## Verify security with fixtures

```sh
bash .github/ci/offline-test.sh .venv/bin/python -B -m pytest -q -p no:cacheprovider \
  tests/test_phase1_runtime_acceptance.py tests/test_protected_paths_workspace.py \
  tests/test_network_gateway.py tests/test_outbound_authorization.py \
  tests/test_transport_outbound_enforcement.py tests/test_ci_provider_consent.py
bash .github/ci/offline-test.sh .venv/bin/python -B -m pytest -q -p no:cacheprovider
bash .github/ci/publication_scan.py
```

Expect the fixture suite to pass. The workspace fixture creates its own root under the disposable test directory. The protected-path suite uses synthetic targets. The transport fixtures verify that an allowlisted URL, an API credential and recognition consent each fail to grant synthesis authority. Keep the expected zero network activity and protected-path refusals when reviewing output. The publication scan must exit 0 with no restricted tracked paths or sensitive staged diff offsets.

## Latency baseline

Measured on macOS arm64 using Python 3.11.13, with networking denied and no model or audio backend started. Seven fresh `main.py --version` processes had a median of **134.05 ms** and range **121.29–651.17 ms**. Warm interpretation of three system questions over 100 batches had a median of **0.012 ms per query**. Process startup includes interpreter imports. Warm interpretation excludes hardware telemetry, rendering and inference.

```sh
bash .github/ci/offline-test.sh .venv/bin/python -B - <<'PY'
import os
import statistics
import subprocess
import sys
import time

cold = []
for _ in range(7):
    start = time.perf_counter()
    subprocess.run([sys.executable, "-B", "main.py", "--version"],
                   check=True, stdout=subprocess.DEVNULL)
    cold.append((time.perf_counter() - start) * 1000)

sys.path.insert(0, os.path.abspath("src"))
from friday.cognition.nlu import get_interpreter

nlu = get_interpreter()
queries = ("What is my OS version?", "What is my machine architecture?", "How much RAM do I have?")
warm = []
for _ in range(100):
    start = time.perf_counter()
    for query in queries:
        assert nlu.interpret(query).requested_operation in {"os_version", "architecture", "ram_total"}
    warm.append((time.perf_counter() - start) * 1000 / len(queries))
print("Cold median and range (ms)", statistics.median(cold), min(cold), max(cold))
print("Warm median per question (ms)", statistics.median(warm))
PY
```

## Phase 1 M5 — workspace action routing

Supported natural-language workspace operations route to the deterministic sandbox tools (`workspace_write`, `workspace_append`, `workspace_update`, `workspace_read`, `workspace_list`) with no model call. They are confined to `~/Desktop/friday_workspace/` and preserve symlink, traversal, hardlink, TOCTOU and no-overwrite safeguards.

```sh
bash .github/ci/offline-test.sh .venv/bin/python -B main.py --mode offline --no-memory
```

Run each line below, one turn at a time, in an offline text session:

```sh
printf '%s\n' \
  'Create a test note named acceptance.txt containing FRIDAY_PHASE1_TEST inside your authorized workspace.' \
  'Read the file acceptance.txt' \
  'List files in my workspace' \
  'Append second line to acceptance.txt' \
  'Update acceptance.txt with replaced content' \
  'yes' \
  'Read the file missing.txt' \
  'Read the file ../escape.txt' \
  '"Create a file named should-not-exist.txt containing blocked"' \
  'What is my OS version?' \
  'exit' |
  bash .github/ci/offline-test.sh .venv/bin/python -B main.py --mode offline --no-memory
```

- Creation returns `I created acceptance.txt in your workspace.` and `~/Desktop/friday_workspace/acceptance.txt` contains exactly `FRIDAY_PHASE1_TEST`.
- Reading returns the exact file contents; listing shows the workspace files.
- Appending extends the file without overwriting; updating requires a `yes` confirmation first and then replaces the content (the no-overwrite rule still applies: creating over an existing file is refused).
- Missing files return `File not found.` instead of LLM speculation.
- Traversal paths and protected locations are refused; quoted instructions are not executed.
- Unrelated offline conversation (e.g. OS version) still answers locally with no model call.
```

## Outbound audit

|Route|Boundary|M4 status|
|---|---|---|
|Sarvam synthesis|Exact gateway POST grant, explicit TTS consent, provider privacy and operation approval, verified zero-cost status and payload eligibility. No redirects or retries.|Enforced (M3)|
|Groq recognition|Explicit STT consent and independent provider operation and zero-cost approval. The multipart transport remains in the STT adapter and is gated by `authorize_outbound` before any audio bytes leave the process.|Enforced (M4)|
|Gemini, Groq and DeepSeek generation|Provider dispatch, prompt privacy, zero-cost eligibility and `authorize_outbound`/`send_authorized_request` gateway execution protect model calls. SDK and direct-HTTP transports route through the centralized gateway decision. Safe redirect handling (`allow_redirects=False`) on all direct HTTP.|Enforced (M4)|
|Local Ollama|Loopback-only helper (`post_to_local_ollama`) refuses redirects and proxy routing. Not routed through the outbound gateway; preserved as a local path.|Preserved (M4)|
|Web research and document fetch|Existing gateway validation, provider-specific checks where applicable and untrusted response framing.|Enforced (M3)|
|Legacy maps (OpenCage geocoding, ipinfo location)|Mode-gated and now gated by `authorize_outbound` before each `legacy_external_get`. Destination allowlist, SSRF and consent enforced.|Enforced (M4)|
|Legacy GitHub reads (notifications, PRs)|Mode-gated and now gated by `authorize_outbound` before each `legacy_external_get`. Credentials scoped to the `Authorization` header and `api.github.com` destination only.|Enforced (M4)|
|Telegram delivery|No outbound route exists; delivery is disabled by default. No gateway migration performed.|Disabled|
|Connectivity assessment|Bounded reachability probes are distinct from provider inference. The offline wrapper denies them.|Enforced (M3)|

Disabled routes: Telegram delivery has no outbound route and remains disabled. No route is enabled without gateway authorization.

This guide exercises the supported synthetic boundaries. Live voice quality, hardware capture and externally authenticated requests need separate owner acceptance. FRIDAY process isolation is not an OS-level network sandbox and cannot constrain independent processes outside the FRIDAY Python process.
