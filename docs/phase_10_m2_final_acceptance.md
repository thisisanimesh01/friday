# Phase 10 M2 — Final Product Acceptance

- **Project:** FRIDAY (`https://github.com/thisisanimesh01/friday`)
- **Baseline commit:** `b4a4e71e398a1c69ff26c02d9390ac7c267dba71`
- **Release-candidate branch:** `release-candidate/phase10-m2`
- **Worktree:** `~/friday-release-candidate` (isolated from the primary checkout)
- **This runbook status:** offline/synthetic verification completed. All physical
  macOS mutations remain PENDING operator-supervised execution and were not
  performed automatically.

## 1. Purpose and scope

Phase 10 M2 closes the Phase 10 proactive milestone set (10.1 proactive
foundation, 10.2 reminders and scheduling, 10.3 contextual suggestions,
10.4 routines and workflows, 10.5 background service, 10.6 security and
integration audit) with the final product acceptance for the product
baseline.

The acceptance covers:

- Natural conversation, contextual memory and follow-ups.
- Hannah speech quality, latency, interruption and continuous listening.
- Desktop automation, workflows, OCR and document intelligence.
- Autonomous planning, execution and proactive assistance.
- Offline recovery, provider quotas, confirmations and privacy.
- Installation, startup, shutdown and extended-session stability.

Boundaries preserved: English-only production default, Hannah-exclusive
speech (with explicit opt-in flags), free-tier limits, and all security
boundaries (isolation, privacy, authorization, offline/private confinement).
No new features, no paid inference, no credential access, and no
fabricated metrics were introduced by this phase.

## 2. Automated verification

All commands were run from the release-candidate worktree root. The full
regression used the network-isolated runner (`bash .github/ci/offline-test.sh`)
with the project Python 3.11 virtual environment. Focused suites were run accordingly.

| Check | Command (representative) | Result |
|---|---|---|
| Full regression (with coverage) | `bash .github/ci/offline-test.sh <python> -m pytest -ra --durations=10 --cov=friday --cov-branch --cov-report=term-missing` | 6041 collected; 6022 passed; 19 skipped; 0 failed; 0 errors; 205.68 s |
| Coverage totals | `python -m coverage json` + `.github/ci/coverage_summary.py` | lines 78.30% (28237/36061); branches 68.75% (9683/14084) |
| Acceptance focused (repair CLI + candidate voice entry) | `pytest -q tests/test_repair_cli_acceptance.py tests/test_candidate_voice_entry.py` | 43 passed |
| Isolation + conversation adherence | `pytest -q tests/test_isolation_enforcement.py tests/test_isolation_regression.py tests/test_phase_2_4_1_conversation.py` | 189 passed |
| Privacy and Isolation matrix (CI focused check) | `pytest -q tests/test_privacy_guard.py tests/test_privacy_boundaries_end_to_end.py tests/test_memory_privacy.py tests/test_vision_privacy_redaction.py tests/test_network_gateway.py tests/test_isolation_enforcement.py tests/test_isolation_regression.py tests/test_ci_publication.py tests/test_ci_provider_consent.py tests/test_ci_security_blockers.py` | 210 passed |
| Voice Intelligence and Memory matrix (CI focused check) | `pytest -q tests/test_candidate_voice_entry.py tests/test_phase4_release_blockers.py tests/test_phase_5_1_baseline.py tests/test_hannah_production.py tests/test_voice_pipeline_reliability.py tests/test_streaming.py tests/test_streaming_tts.py tests/test_continuous_listening.py` | 178 passed |
| Lint | `ruff check tests .github/ci` | clean |
| Production ruff delta | `python .github/ci/ruff_delta.py` | 0 current, 0 baseline, 0 new |
| Syntax | `python -m compileall -q main.py src tests .github/ci` | pass |
| Static security (bandit) | `python .github/ci/static_security.py` | 0 gate-level findings (199 LOW, 4 MEDIUM) |
| Publication scan | `python .github/ci/publication_scan.py` | 0 issues |
| Dependency audit (pip-audit) | `pip-audit --strict -r requirements.txt`, `-r .github/ci/requirements-test.txt`, audio manifest (`sounddevice>=0.4.6`) | no known vulnerabilities |
| Shell syntax | `bash -n scripts/install.sh`, `bash -n .github/ci/offline-test.sh` | pass |
| Interactive dry run (10 turns) | `python scripts/interactive_dry_run_10_turns.py` | PASSED cleanly |
| Manual dry run (30 scenarios) | `python scripts/manual_dry_run_30_turns.py` | all 30 passed cleanly |

Notes:

- The full regression was run with the network-isolated runner (`offline-test.sh`),
  so no network access was available to the tests.
- The 19 skipped tests are environment-gated: 17 in the phase 5 native
  acceptance matrix (10 "no native read-only observation in the isolated
  run" and 7 "operator-supervised physical evidence required") and 2 skips
  for a missing live local Ollama server (in
  `tests/test_phase_2_3_final_correction.py` and
  `tests/test_repair_cli_acceptance.py`).
- Critical module coverage (coverage summary): Privacy lines 655/785 (83.44%), branches 229/294 (77.89%); Intelligence lines 3423/4081 (83.88%), branches 1362/1820 (74.84%); Persistent memory lines 2064/2575 (80.16%), branches 660/956 (69.04%); Audio lifecycle and speech lines 762/995 (76.58%), branches 191/294 (64.97%).
- The dry runs are offline/synthetic: they mock stdin and assert startup
  animation, the truthful `[Connectivity: ...]` indicator, scripted turns,
  and clean shutdown.

## 3. Area-by-area verification

### 3.1 Natural conversation, contextual memory and follow-ups

Suites: `tests/test_contextual_memory.py`, `tests/test_intelligent_memory.py`,
`tests/test_conversation_runtime.py`, `tests/test_phase_2_4_1_conversation.py`,
`tests/test_personality.py`, `tests/test_contextual_session_phase_1_5.py`,
`tests/test_phase_2_4_humour.py`, `tests/test_phase_2_4_humour_scenarios.py`.

Result: all pass as part of the full regression; the focused conversational
adherence run (189 passed) covers honourific suppression, humour follow-up
improvement, negativity handling and session-local preference enforcement.

### 3.2 Hannah speech quality, latency, interruption and continuous listening

Suites: `tests/test_hannah_production.py`, `tests/test_groq_orpheus_hannah.py`,
`tests/test_voice_pipeline_reliability.py`, `tests/test_continuous_listening.py`,
`tests/test_streaming_tts.py`, `tests/test_streaming.py`,
`tests/test_microphone_activation.py`, `tests/test_microphone_noise.py`,
`tests/test_phase9_4_3_turn_interruption.py`, `tests/test_phase9_5_3_barge_in.py`,
`tests/test_phase957_runtime_correction.py`,
`tests/test_phase958_acoustic_speaker_isolation.py`, `tests/test_phase959_audio.py`,
`tests/test_phase959_native_voice.py`.

Documented behaviour (asserted by the named tests):

- Turn interruption cancels the turn and stops within 250 ms
  (`tests/test_phase9_4_3_turn_interruption.py`).
- Concurrent microphone monitoring (barge-in) interrupts playback within
  250 ms (`tests/test_phase9_5_3_barge_in.py`).
- Continuous listening uses a 1200 ms silence window and a 250 ms minimum
  speech duration with adaptive noise-floor lowering after 250 ms of quiet
  (`tests/test_continuous_listening.py`).
- Phase 10 E2E latency `3.09 ms`, process peak RSS `95.3 MB`
  (Apple M1, 8 GB RAM) per `docs/PHASE_10_6_AUDIT.md`.

### 3.3 Desktop automation, workflows, OCR and document intelligence

Suites: `tests/test_workflows.py`, `tests/test_apps_windows.py`,
`tests/test_macos_control.py`, `tests/test_terminal_workflows.py`,
`tests/test_file_manager.py`, `tests/test_controlled_browser.py`,
`tests/test_screen_capture.py`, `tests/test_code_editor.py`,
`tests/test_desktop_context.py`, `tests/test_desktop_followup.py`,
`tests/test_local_ocr.py`, `tests/test_ocr.py`,
`tests/test_document_intelligence.py`, `tests/test_phase6_m2_ocr_acceptance.py`,
`tests/test_phase6_m3_document_routing.py`, `tests/test_phase6_m3_document_snapshot.py`,
`tests/test_phase6_m3_redaction.py`, `tests/test_phase6_m3_visual_cases.py`.

Documented results:

- Phase 5 M1/M2/M3 synthetic benchmarks: 120 scenarios each; M1 108 dispatched
  with 0 violations; M2 120/120 (100%); M3 120/120 completed; 0 unauthorized
  dispatches, 0 duplicate spawns, 0 false successes, 0 confirmation bypasses.
- Phase 6 M3 acceptance inventory: 180 contracts and 54 negative controls
  (235 collected tests including the strict inventory check).
- OCR (local synthetic fixtures, Tesseract 5.5.2): 8/8 recognized; character
  error rate 0.92% (1 error / 109 characters); word error rate 9.52%
  (2 errors / 21 words); exact numeric 4/5; latency p50 202.66 ms, p95
  531.98 ms, max 531.98 ms; peak engine RSS about 37.9 MiB; timeout frequency
  0/8. Apple Vision recognized 0/8 with 8/8 timeouts.

### 3.4 Autonomous planning, execution and proactive assistance

Suites: `tests/test_phase7_m1_planning_contracts.py`,
`tests/test_phase7_m1_planning_negative_controls.py`,
`tests/test_phase7_m2_batch_b.py`, `tests/test_phase7_m3_orchestration.py`,
`tests/test_phase_8_m2_proactive_intelligence.py`,
`tests/test_phase9_m2_planning.py`, `tests/test_phase10_1_action_gateway.py`,
`tests/test_phase10_2_macos_control.py`, `tests/test_phase10_3_file_desktop.py`,
`tests/test_phase10_4_workflows.py`, `tests/test_phase10_5_acceptance.py`,
`tests/test_phase_10_6_audit.py`, `tests/test_proactive_foundation.py`,
`tests/test_reminders_scheduling.py`, `tests/test_routines.py`,
`tests/test_background_service.py`, `tests/test_contextual_suggestions.py`.

Documented results:

- Phase 7 M1: 151 planning contract scenarios (152 collected including the
  inventory check) and 27 negative controls.
- Phase 10.6: verified end-to-end 14-step proactive workflow
  (enable -> propose -> confirm -> persist -> deliver -> deduplicate ->
  snooze -> contextual suggestion -> routine -> background delivery ->
  restart recovery -> emergency stop) plus 200 security/privacy/integration
  scenarios; AppleScript special characters escaped in notifications.

### 3.5 Offline recovery, provider quotas, confirmations and privacy

Suites: `tests/test_offline_enforcement.py`, `tests/test_network_gateway.py`,
`tests/test_privacy_guard.py`, `tests/test_memory_privacy.py`,
`tests/test_vision_privacy_redaction.py`, `tests/test_privacy_boundaries_end_to_end.py`,
`tests/test_isolation_enforcement.py`, `tests/test_isolation_regression.py`,
`tests/test_outbound_authorization.py`,
`tests/test_transport_outbound_enforcement.py`,
`tests/test_legacy_egress_boundary.py`, `tests/test_ci_provider_consent.py`,
`tests/test_ci_security_blockers.py`, `tests/test_phase874_tavily.py`,
`tests/test_phase877_newsdata.py`, `tests/test_phase9_m2_confirmation_gates.py`.

Result: all pass; the privacy and isolation matrix (210 passed) and the full
regression show 0 unauthorized dispatches, 0 credential access, and
confirmation/approval boundaries enforced (single-use, hash-bound,
session-bound where applicable).

### 3.6 Installation, startup, shutdown and extended-session stability

Suites: `tests/test_repair_cli_acceptance.py`, `tests/test_candidate_voice_entry.py`,
`tests/test_cli_launcher_regression.py`, `tests/test_stt_and_startup_fixes.py`,
`tests/test_audio_lifecycle_repair.py`, `tests/test_connectivity_session.py`,
`tests/test_connectivity_state_manager.py`.

Additional checks: `bash -n scripts/install.sh` (pass), the 10-turn and 30-turn
interactive dry runs (both PASSED cleanly), and the focused acceptance run
(43 passed). The dry runs verify the startup animation, the truthful
`[Connectivity: online]` indicator, scripted conversational turns, and a
clean exit.

## 4. Operator-controlled physical acceptance (pending)

Per the mandatory non-disruptive development rules, the agent did not perform
any physical macOS mutation. Physical acceptance requires the operator and
must be supervised. The command lists and physical procedures are:

- Phase 5 acceptance runbook (`docs/phase_5_acceptance_runbook.md`) for
  system settings, workspace, and desktop automation retests (window moves,
  appearance, volume, show system health).
- Phase 6 operator acceptance (`docs/phase_6_operator_acceptance.md`) for
  document inspection, CSV totals, local OCR of synthetic workspace PNGs,
  sensitive-region preview, and redaction publication.
- Phase 7 M1 operator runbook (`docs/phase_7_m1_operator_runbook.md`) for
  planning contracts and conversational planning commands.
- Phase 10 M1 product polish runbook (`docs/phase_10_m1_product_polish_runbook.md`)
  for voice acceptance: `friday --speak` with the Hannah consent flags
  (`--hannah`, `--confirm-cloud-tts`, `--confirm-free-tier`), `start listening`
  / `stop listening`, interruption by pressing Enter during speech, and
  Ctrl-C shutdown.

Physical checks that remain to be executed by the operator (not claimed as
verified by automated runs): real microphone capture and speech recognition
on the MacBook Air M1, spoken Hannah replies on the built-in speaker,
interruption latency on real audio, continuous listening behaviour on real
hardware, and macOS window/app/system-control mutations.

Operator-controlled commands (to be run on the physical MacBook Air M1;
none were executed). Read-only device and speech smoke checks:

```bash
friday --list-mics
friday --test-mic
friday --test-stt
friday --test-tts
friday --benchmark-tts
```

Hannah speech with the explicit consent flags (spoken replies on the built-in
speaker; without the consent flags the response stays in text):

```bash
friday --speak --hannah --confirm-cloud-tts --confirm-free-tier
```

Interactive-session voice controls (supervised physical): `start listening`
activates listening; `stop listening` pauses it; press Enter while Hannah is
speaking to interrupt; Ctrl-C interrupts a turn and shuts the session down
cleanly.

macOS system control: list the allowlisted macOS system control actions first
(`friday --list-actions`), then execute only explicitly authorized,
allowlisted actions. The full macOS retest command lists live in the
Phase 5, Phase 6, and Phase 7 M1 operator runbooks referenced above.

Release-blocker repair retest (supervised, physical): after the offline
run (`pytest tests/test_release_blocker_repairs.py`), re-run the repaired
paths on the physical MacBook Air M1 using the commands above: long
Hannah responses (longer than the `MAX_INPUT_CHARS=200` engine input
limit) must be spoken as multiple ordered segments, each engine request
must stay within the 200-character input limit, request budgets must not
be reset or increased by segmentation, and no standalone "Sir"/"Boss"
may appear in the displayed output, stored history, or authorized speech.

## 5. VoiceOS comparison

VOICEOS was inspected read-only from its public repository
(`https://github.com/AjayRajan05/VoiceOS`) for feature documentation only.
VOICEOS was not executed in this environment, so every VoiceOS measurement
is unverified.

Equivalent real-world tasks and measured dimensions:

| Task / dimension | FRIDAY (this run) | VOICEOS (static documentation only) |
|---|---|---|
| Natural conversation, memory, follow-ups | Verified via synthetic suites (contextual memory, intelligent memory, conversation runtime, phase 2.4.1 adherence: 189 passed) | Feature documented; unverified |
| Hannah speech quality, latency, interruption, continuous listening | Verified via synthetic suites; interruption stops within 250 ms; Phase 10 E2E latency 3.09 ms, RSS 95.3 MB | Feature documented (listener, voice pipeline, interrupt modules); unverified |
| Desktop automation, workflows, OCR, document intelligence | Verified via synthetic suites and documented benchmarks (Phase 5: 120 scenarios each; Phase 6 M3: 180 contracts + 54 negative controls; OCR CER 0.92%, WER 9.52%, p95 531.98 ms) | Feature documented (os automation, agent workflows, screen awareness); unverified |
| Autonomous planning, execution, proactive assistance | Verified via synthetic suites (Phase 7 M1: 151 contracts + 27 negative controls; Phase 10.6: 14-step workflow + 200 scenarios) | Agent mode and confirmation documented; unverified |
| Offline recovery, provider quotas, confirmations, privacy | Verified via synthetic suites (0 unauthorized dispatches; 210 privacy/isolation matrix tests passed) | Local-first and permission levels documented; unverified |
| Installation, startup, shutdown, extended-session stability | Verified via CLI acceptance suites, dry runs (10-turn and 30-scenario manual dry runs) | Setup and doctor commands documented; unverified |
| Accuracy | Verified where measured (synthetic contract accuracy); physical accuracy unverified | unverified |
| Latency | Measured where documented (OCR p50 202.66 ms / p95 531.98 ms; Phase 5 M2 median 0.147 ms; Phase 10 E2E 3.09 ms) | unverified |
| Reliability | 6022 passed / 19 skipped / 0 failed in the full regression | unverified |
| Privacy | Verified via isolation, privacy, network-gateway and offline suites | Documented local-first, transcripts on device, private mode; unverified |
| Resource usage | Measured where documented (Phase 10 E2E RSS 95.3 MB; OCR engine RSS ~37.9 MiB; Phase 5 M2/M3 process peak RSS ~41 MiB / ~32 MiB) | unverified (Docker compute plane optional) |
| Operating cost | Free-tier limits preserved (no paid inference used or claimed) | Pricing documented: Free $0 (unlimited dictation, 50 Agent Mode sessions/week); Pro $11.99/month annual or $29.99/month; Enterprise custom (https://www.voiceos.com/pricing.md) |

Unavailable comparisons are marked unverified.

## 6. Release notes

- **Phase 10 M2** adds the final product acceptance record for the Phase 10
  proactive milestone set (10.1–10.6).
- No production code changes were required: the baseline already passes the
  full offline regression, lint, compile, static security, publication scan,
  and dependency audit gates.
- Added `docs/phase_10_m2_final_acceptance.md` (this document) with the
  automated verification matrix, area-by-area verification, operator
  physical acceptance procedure (pending), the VoiceOS comparison, release
  notes, installation instructions, and final evidence.

## 7. Installation instructions

From the release-candidate worktree root:

```bash
python3 -m venv .venv
.venv/bin/pip install -e .[audio]
```

Or install the runtime requirements plus the CI test requirements:

```bash
.venv/bin/pip install -r requirements.txt -r .github/ci/requirements-test.txt
```

Optional global launcher:

```bash
bash scripts/install.sh
```

Verify the CLI without a live provider:

```bash
.venv/bin/python main.py --version
.venv/bin/python main.py --help
```

Offline deterministic check (for example arithmetic): run the session in
offline mode and ask `2 to the power of 10?`; the expected answer is `1024`.

## 8. Final evidence

- Full offline regression: 6022 passed, 19 skipped, 0 failed (6041 collected), 205.68 s.
- Coverage: 78.30% lines, 68.75% branches.
- Focused suites: acceptance 43 passed; isolation + conversation 189 passed;
  privacy/isolation matrix 210 passed; voice/intelligence matrix 178 passed.
- Dry runs: interactive 10-turn PASSED cleanly; manual 30-scenario PASSED cleanly.
- Security gates: ruff clean; ruff delta 0 new; compileall pass; bandit 0
  gate-level findings; publication scan 0 issues; pip-audit clean.
- Physical acceptance: PENDING operator-supervised execution (not claimed).
