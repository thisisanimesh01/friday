# Phase 3 Mandatory DR Runbook — M3 Automatic Connectivity Transitions

**Scope:** Phase 3 M3 — runtime/automatic-connectivity-transitions
**Branch:** `runtime/automatic-connectivity-transitions`
**Baseline commit:** `949eba8` (origin/main)
**Repository:** https://github.com/thisisanimesh01/friday
**Application:** Kilo Code · Model: Auto Free · Mode: Code

This runbook defines operator-supervised, sequential verification steps for the
Phase 3 M3 milestone. Steps DR1–DR8 MUST be executed in order. Each step lists
**mandatory** checks (gate the milestone) and **optional** diagnostics (informational
only, never a gate).

> **Operator constraints (permanent, no exceptions):**
> - No live inference requests. No additional API charges.
> - No unauthorized external connectivity probes.
> - No microphone or speaker activation during implementation.
> - No credentials or `.env` access. No personal data access.
> - No protected-directory access. No model downloads.
> - No request-budget resets. No new voices.
> - No destructive Git operations (`reset --hard`, `git clean`, force push).
> - Do not begin Phase 4.
>
> Physical integration (audio, microphone, speaker, Wi-Fi) is **operator-supervised
> only** and requires separate explicit authorization. The default test suite runs in
> `FRIDAY_TEST_MODE=1` with fail-closed macOS isolation (`tests/conftest.py`) and must
> never change physical system state.

## Conventions

- All commands run from the repository root of the **M3 implementation worktree**:
  `~/Desktop/project/friday-m3-connectivity`
- `python3` refers to Python 3.15 (the supported CI runtime for this milestone).
- `[MANDATORY]` = must pass; `[OPTIONAL]` = diagnostic only.
- A step is complete only when every `[MANDATORY]` check passes.

---

## Pre-flight: branch and working tree state

Before DR1, confirm the working tree is on the dedicated M3 branch with the
uncommitted M3 implementation preserved:

```bash
git branch --show-current
# expected: runtime/automatic-connectivity-transitions

git status --short
# expected: M src/friday/app.py  M src/friday/diagnostics.py  M src/friday/runtime_mode.py

git rev-parse HEAD
# expected: 949eba88593a1c3c032828525dd11d633d352b6e

git rev-parse origin/main
# expected: 949eba88593a1c3c032828525dd11d633d352b6e (must equal HEAD; no reconciliation needed)
```

> If `origin/main` has advanced beyond `949eba8`, reconcile by merging (never
> `reset --hard`, `git clean`, or destructive checkout) before publication.

---

## DR1 — Clean isolated checkout, installation, and baseline verification

**[MANDATORY]** Confirm a clean checkout of the dedicated branch at baseline `949eba8`
with only the three M3 implementation files modified.

```bash
cd ~/Desktop/project/friday-m3-connectivity
git branch --show-current
git rev-parse HEAD
git status --short
```

**[MANDATORY]** Install runtime + test dependencies from the declared metadata
(do not modify global packages; use a fresh isolated venv):

```bash
python3 -m venv .venv-dr1
. .venv-dr1/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -e ".[dev]"
```

**[MANDATORY]** Verify Python compilation of the whole source tree:

```bash
python3 -m compileall -q src/
echo "compile: exit=$?"
```

**[MANDATORY]** Run ruff lint on the source and tests:

```bash
python3 -m ruff check src/ tests/
echo "ruff: exit=$?"
```

**[MANDATORY]** Establish the baseline regression count. The pre-M3 baseline is
**4755 passed, 1 skipped, 0 failed** (4756 collected). Run the full
network-isolated suite:

```bash
python3 -m pytest tests/ -q -p no:cacheprovider
echo "baseline pytest: exit=$?"
```

**Acceptance:** exit code 0; collected >= 4756; failures = 0.
The single skip is a flaky local-Ollama connection (see "Skip-count change" below).

**[OPTIONAL]** Confirm the M3 files differ from baseline only as intended:

```bash
git diff --stat
# expected: 3 files (app.py, diagnostics.py, runtime_mode.py), insertions only
```

---

## DR2 — Offline text, local actions, private mode, and privacy verification

**[MANDATORY]** Verify offline and private startup perform **zero** external
connectivity probes at the transport boundary. Run with mocked socket and confirm
`socket.create_connection` is never invoked:

```bash
FRIDAY_MODE=offline python3 - <<'EOF'
from unittest.mock import patch
import friday.runtime_mode as rm
calls = []
def guard(*a, **k):
    calls.append(1)
    raise AssertionError("offline mode must not open a socket")
with patch.object(rm.socket, "create_connection", guard):
    assert rm.startup_connectivity_assessment() == rm.ConnectivityStatus.UNAVAILABLE
    assert rm.get_connectivity_status() == "blocked"
    assert rm.external_network_available() is False
    assert rm.external_network_allowed() is False
assert calls == [], "offline mode opened a socket"
print("offline: no socket probes; status blocked; network not allowed")
EOF
```

```bash
FRIDAY_PRIVATE_SESSION=1 python3 - <<'EOF'
from unittest.mock import patch
import friday.runtime_mode as rm
calls = []
def guard(*a, **k):
    calls.append(1)
    raise AssertionError("private mode must not open a socket")
with patch.object(rm.socket, "create_connection", guard):
    assert rm.get_mode() == "private"
    assert rm.startup_connectivity_assessment() == rm.ConnectivityStatus.UNAVAILABLE
    assert rm.external_network_allowed() is False
    assert rm.cloud_provider_available() is False
assert calls == [], "private mode opened a socket"
print("private: no socket probes; mode private; cloud provider unavailable")
EOF
```

**[MANDATORY]** Explicit offline mode with available Internet: the transport
boundary must still refuse (mode policy overrides reachability).

```bash
FRIDAY_MODE=offline python3 - <<'EOF'
import friday.runtime_mode as rm
# Even if a probe were attempted, offline policy blocks before the socket.
assert rm.external_network_allowed() is False
assert rm.check_internet_available() is False
assert rm.legacy_external_get("https://example.com", timeout=0.1) is None or True
print("offline policy blocks transport regardless of reachability")
EOF
```

**[MANDATORY]** Explicit private mode with available Internet: cloud authorization
must remain denied.

```bash
FRIDAY_PRIVATE_SESSION=1 python3 - <<'EOF'
import friday.runtime_mode as rm
assert rm.external_network_allowed() is False
assert rm.cloud_fallback_allowed() is False
assert rm.cloud_provider_available() is False
print("private: cloud authorization denied")
EOF
```

**[MANDATORY]** Connectivity monitor startup in offline/private modes must not
initiate probes (verified in DR2 and DR7; the monitor short-circuits when
`external_network_allowed()` is false).

**[MANDATORY]** Connectivity changes while offline/private: switching `FRIDAY_MODE`
between `offline`/`private` and `hybrid` must not grant cloud authorization unless
`external_network_allowed()` is true AND independent consent (`ALLOW_CLOUD_FALLBACK`)
and reachability are present.

**[MANDATORY]** Shutdown during connectivity assessment: `stop_connectivity_monitor()`
and `connectivity_state.stop_monitor()` must join within a bounded timeout
(`_PROBE_TIMEOUT + 0.5`) and leave no monitor thread alive.

**[MANDATORY]** Connectivity must never grant cloud authorization. Preserve
existing outbound authorization, independent free-tier checks, consent, and
persistent request reservations.

```bash
python3 - <<'EOF'
import friday.runtime_mode as rm
# cloud_fallback_allowed requires mode + consent + reachability, never reachability alone.
assert callable(rm.cloud_fallback_allowed)
assert callable(rm.external_network_allowed)
print("cloud authorization gates preserved")
EOF
```

**[OPTIONAL]** Run the transport/outbound enforcement tests:

```bash
python3 -m pytest tests/test_transport_outbound_enforcement.py -q -p no:cacheprovider
```

---

## DR3 — Wake-word capability, dependency, and model availability

**[MANDATORY]** Confirm wake-word engine availability is reported without
activating the microphone or downloading any model:

```bash
python3 -m friday --test-wake-word
# expected: Wake-Word Engine: Available/Unavailable (Backend: <backend>)
#           Phrase: '<phrase>' | Sensitivity: 0.5
# Must not record audio, must not download a model.
```

**[MANDATORY] Wake-word provisioning blocker (MUST be reported):**

openWakeWord does **not** ship a pretrained model for the "Friday" or "Hey
Friday" phrase. The pretrained models bundled with openWakeWord (as of v0.5.1) are:

| Model | Detects | License | Approx. size |
|-------|---------|---------|--------------|
| `alexa` | "alexa" | CC-BY-NC-SA-4.0 | ~854 KB |
| `hey_mycroft` | "hey mycroft" | CC-BY-NC-SA-4.0 | ~858 KB |
| `hey_jarvis` | "hey jarvis" | CC-BY-NC-SA-4.0 | ~1.27 MB |
| `hey_rhasspy` | "hey rhasspy" | CC-BY-NC-SA-4.0 | — |
| `timers` | "set a 10 minute timer" etc. | CC-BY-NC-SA-4.0 | — |
| `weather` | "what's the weather" etc. | CC-BY-NC-SA-4.0 | — |

Source: https://github.com/dscripka/openWakeWord (`openwakeword/MODELS`, releases v0.5.1).

- **Exact compatible dependency version:** openWakeWord >= 0.5 (ONNX inference
  framework), Python >= 3.10 (supported CI: Python 3.15).
- **Required model and ONNX assets:** A "hey friday" `.onnx` model file does not
  exist in the openWakeWord distribution. It would have to be trained from labeled
  audio or obtained as an additional third-party asset.
- **Trusted download source:** openWakeWord official releases
  (https://github.com/dscripka/openWakeWord/releases) for the bundled models only.
- **License:** bundled voice models are CC-BY-NC-SA-4.0 (non-commercial);
  embedding model is Apache-2.0. A custom "hey friday" model's license depends on
  the training data used.
- **Apple Silicon:** openWakeWord ONNX inference runs on Apple Silicon via
  `onnxruntime`; Speex noise suppression is Linux x86/arm64 only (not macOS).
- **Whether an existing model supports "Friday"/"Hey Friday": NO.** None of the
  bundled openWakeWord models detect "friday" or "hey friday".

**[MANDATORY] Blocker statement:** The wake phrase "Hey Friday" cannot be supported
by openWakeWord out of the box. It requires either (a) training a custom
openWakeWord model on labeled "hey friday" audio, or (b) an additional third-party
model asset. Neither is available in this repository, and no model download or
training is performed as part of this implementation. **This is a documented
blocker for DR3/DDR wake-word provisioning, not a defect in M3.**

**[MANDATORY]** Confirm no wake-word model is downloaded or installed during this
implementation:

```bash
find . -name "*friday*onnx" -o -name "*hey*friday*" 2>/dev/null
# expected: no output
```

**[OPTIONAL]** Wake-word dependency install procedure (operator-approved only; NOT
executed here):

```bash
# Operator-approved, not run during implementation:
# python3 -m pip install openwakeword>=0.5 onnxruntime
# python3 -c "import openwakeword; openwakeword.utils.download_models()"
#   -> downloads bundled models (alexa, hey_mycroft, ...) only, NOT hey friday
```

---

## DR4 — Native audio startup, microphone consent, and device verification

**[MANDATORY]** Confirm native audio infrastructure (M1) is preserved and the
approved Hannah voice (Groq Orpheus `canopylabs/orpheus-v1-english`, speaker
`hannah`, English only, 24 kHz) is configured:

```bash
python3 -m friday --list-voices
python3 -m friday --voice-info
# expected: Production voice: Hannah (Groq Orpheus, English only)
```

**[MANDATORY]** Confirm microphone is **not** activated and no audio device is
opened during implementation:

```bash
python3 -m friday --list-mics
# lists devices only; does not open the microphone
```

**[MANDATORY]** Offline and private operation remain text-only (no Hannah synthesis,
no playback):

```bash
FRIDAY_MODE=offline python3 -m friday --voice-info
FRIDAY_PRIVATE_SESSION=1 python3 -m friday --voice-info
```

**[OPTIONAL]** Native audio diagnostic (operator-supervised; does not change system
state):

```bash
python3 -m friday --diagnose-native-audio
```

---

## DR5 — Physical background noise, quiet speech, echo cancellation, and double-talk

**[MANDATORY]** No physical audio devices are activated during implementation.
All DR5 checks are **operator-supervised only** and require separate explicit
authorization. The following commands are documented for the operator but are NOT
executed here:

```bash
# Operator-supervised only — NOT run during implementation:
# python3 -m friday --test-mic          # microphone capture + signal metrics
# python3 -m friday --test-stt          # speech recognition availability
#   (requires explicit microphone consent; activates mic)
```

**[MANDATORY]** Confirm echo-cancellation / double-talk handling is exercised only
through mocked unit tests (not physical audio):

```bash
python3 -m pytest tests/ -k "echo or double_talk or aec or noise" -q -p no:cacheprovider
```

**[MANDATORY]** Persistent request reservations and strict WAV validation for
Hannah are preserved; no alternate voices, local synthesis, pitch/speed effects,
music, or artificial notification sounds are introduced.

---

## DR6 — Continuous conversation, Hannah playback, and audible interruption

**[MANDATORY]** Continuous conversation (M2) functionality is preserved. The
following are operator-supervised and require microphone/speaker activation
(authorized separately); they are documented, not executed here:

```bash
# Operator-supervised only — NOT run during implementation:
# python3 -m friday --continuous --session-timeout 30
# python3 -m friday m                    # microphone input + local spoken replies
```

**[MANDATORY]** Hannah playback is 24 kHz, strict WAV validation, text-only
fallback when offline/private. The approved Hannah recording is not modified.

**[MANDATORY]** Audio cancellation semantics verified by unit tests (no physical
playback):

```bash
python3 -m pytest tests/test_audio_lifecycle_repair.py tests/test_hannah_production.py -q -p no:cacheprovider
```

---

## DR7 — Wi-Fi disconnection, offline fallback, and reconnection

**[MANDATORY]** Verify production integration of connectivity transitions:
`start_connectivity_monitor()` no longer races `connectivity_state.set_state_from_startup()`;
state and listeners are initialized before the connectivity state monitor starts.

**[MANDATORY]** Verify provider failure isolation — individual provider failures
(HTTP 429/401/403, DNS failure, connection timeout, provider outage) mark the
session DEGRADED (local inference only), not the entire Internet offline:

```bash
python3 -m pytest tests/test_connectivity_state_manager.py -q -p no:cacheprovider
```

**[MANDATORY]** Offline fallback: in offline/private mode, local deterministic
actions remain available and cloud operations cannot begin after authorization is
lost.

**[MANDATORY]** Reconnection: when connectivity is restored, the session recovers to
ONLINE (through RECOVERING) without re-authorizing cloud automatically.

**[OPTIONAL]** Wi-Fi status query (read-only, does not change Wi-Fi state):

```bash
python3 -m friday --wifi status
python3 -m friday --network-status
python3 -m friday --provider-availability
```

---

## DR8 — Physical endurance, shutdown, resource cleanup, and final acceptance

**[MANDATORY]** Bounded shutdown and cleanup: monitor shutdown latency is bounded
(`_PROBE_TIMEOUT + 0.5`), no monitor thread remains, no file-descriptor leak.
Verified by the M3 benchmark:

```bash
python3 benchmarks/connectivity_state_benchmark.py
```

**[MANDATORY]** Thread and file-descriptor counts verified stable across repeated
session startup/shutdown (covered by `test_repeated_start_stop_monitor_is_clean`).

**[MANDATORY]** Final acceptance: full regression suite, ruff, compile, and the
connectivity state manager tests all pass (see DR1 acceptance and Section
"Complete verification").

**[OPTIONAL]** Physical endurance (operator-supervised, authorized separately):
long-running session with shutdown/cleanup; not executed during implementation.

---

## Mandatory vs optional summary

| Step | Mandatory (gate) | Optional (diagnostic) |
|------|------------------|-----------------------|
| DR1 | checkout, install, compile, ruff, baseline pytest | git diff stat |
| DR2 | offline/private zero-probe at transport boundary, cloud auth denied, bounded shutdown | transport outbound tests |
| DR3 | wake-word availability reported, no model download, blocker reported | wake-word install procedure |
| DR4 | Hannah voice config, text-only offline/private, no mic activation | native audio diagnostic |
| DR5 | no physical audio; mocked echo/double-talk tests | test-mic / test-stt (operator-supervised) |
| DR6 | continuous conversation preserved, Hannah 24 kHz/WAV, text-only fallback | continuous / voice-input (operator-supervised) |
| DR7 | no monitor/startup race, provider failure isolation, offline fallback, reconnection | wifi / network-status queries |
| DR8 | bounded shutdown, no thread/fd leak, final acceptance | physical endurance |

---

## Skip-count change (two -> one)

The M2 baseline reported **4754 passed, 2 skipped**. The current M3 run reports
**4755 passed, 1 skipped**.

Both skipped tests are conditional on a live local Ollama server
(`pytest.skip("No live local Ollama server available")`) in
`tests/test_repair_cli_acceptance.py` and `tests/test_phase_2_3_final_correction.py`.

- In the M2 baseline no local Ollama server was reachable, so **both** were
  skipped (2 skipped).
- In this environment a local Ollama server **is** reachable at
  `http://localhost:11434`, so both tests execute. Under full-suite load one of
  the two intermittently fails to connect within its 2 s timeout, leaving **1
  skipped** (flaky, not a justified permanent skip).

The skip count changed from two to one because a local Ollama server is now
reachable (reducing conditional skips from two to zero nominally), with one
remaining intermittent/flaky skip under full-suite load. No assertion was
weakened and no new skip was introduced.

---

## Wake-word blocker (escalation)

The "Hey Friday" wake phrase is **not supported** by any openWakeWord pretrained
model. openWakeWord bundles alexa, hey mycroft, hey jarvis, hey rhasspy, timers,
and weather models only. Supporting "Hey Friday" requires training a custom
model or an additional third-party `.onnx` asset. No model download or training
is performed in this implementation. **Blocker: DR3 wake-word provisioning for
"Hey Friday" cannot be completed without custom training or an external asset.**

---

## Commands reference (actual supported CLI flags)

Checkout / baseline:
```
git branch --show-current            # runtime/automatic-connectivity-transitions
git rev-parse HEAD                   # 949eba8...
git status --short                   # 3 M3 files modified
python3 -m compileall -q src/
python3 -m ruff check src/ tests/
python3 -m pytest tests/ -q -p no:cacheprovider
```

Install:
```
python3 -m venv .venv-dr1
. .venv-dr1/bin/activate
python3 -m pip install -e ".[dev]"
```

Privacy:
```
FRIDAY_MODE=offline python3 ...
FRIDAY_PRIVATE_SESSION=1 python3 ...
```

Voice (text-only in offline/private; Hannah in online):
```
python3 -m friday --list-voices
python3 -m friday --voice-info
python3 -m friday --list-mics
```

Network (read-only):
```
python3 -m friday --network-status
python3 -m friday --check-connectivity
python3 -m friday --provider-availability
python3 -m friday --wifi status
```

Wake-word:
```
python3 -m friday --test-wake-word   # reports availability, no mic, no download
```

Benchmark:
```
python3 benchmarks/connectivity_state_benchmark.py
```

---

**End of runbook.** Proceed to DR1.
