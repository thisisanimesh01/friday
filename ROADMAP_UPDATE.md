# FRIDAY Roadmap Update

## Phase 6 M3 — Visual and document intelligence (closed)

The development branch hardens source snapshots and native PDF rendering,
replaces generated Swift in image redaction, and routes selected workspace
document commands through deterministic local processing. Selected document
follow-ups verify the source again, and redaction verifies published bytes
through the destination descriptor. The 180-contract inventory and 54
negative controls pass, and the full network-isolated project regression
reports 5612 collected, 5594 passed, 18 skipped, 0 failed, 0 deselected,
0 errors. Interactive cancellation during synchronous processing remains
unavailable in the automated harness. [Architecture and measurements](docs/phase_6_m3_visual_intelligence.md)

## Phase 6 M2 — Local OCR

English OCR now checks capture provenance per session, bounds and validates
local recognition, and keeps recognized content out of action and model routing.
The case inventory and synthetic-engine benchmarks separate automated evidence
from physical acceptance. [Architecture and runbook](docs/phase_6_m2_local_ocr.md)

## Phase 6 M1 — Visual authorization integrity

The capture adapter binds a single Calculator window and display topology to
the approving conversation session. The isolated acceptance inventory grades
production responses, native dispatch, grant transitions and artifact
publication. Physical acceptance is pending.
[Phase 6 M1 architecture and runbook](docs/phase_6_m1_visual_foundation.md)

## Phase 1 Final — Voice and HYBRID Acceptance (closure)
- ✅ Conditional English text acceptance: 13/15 dry-run, 1924 regression, safety/authorization pass, PR #172 merged.
- ✅ Physical voice acceptance (user): avg **6.67/10** — sustained mic conversation, recovery, arithmetic, memory, negation, playback; STT/naturalness need hardening.
- ✅ Voice readiness (synthetic): 11/11 (incl. mic capture stops on termination).
- ✅ HYBRID routing (simulated): 11/11 (incl. authorization dispatch); live hosted validation deferred/unverified.
- ⚠️ Unresolved assigned: multi-turn arithmetic → Phase 1 reasoning; "which … prefer" recall → Phase 3; honorifics/questions → Phase 2; factual accuracy → Phase 8; STT/utterance/goodbye/capability → Phase 1 hardening.
- 🔗 Issue #173 / PR #174 (milestone #2); exact-SHA CI verified; merge only if gates pass.
- ⏳ Closure pending merge + post-merge CI; milestone #2 closes with conditional acceptance. Hindi/Phase 2 not started.

## Phase 1.6.2 — Generalization and Integrity (current)
- ✅ Generalized rate reasoning ("for N days" / "in N days", varied units/quantities); harmless hypotheticals route to the local model.
- ✅ General contextual memory corrections (rename, suffix stripping, preference recall, cross-namespace stored-key resolution) with verified readback; failed updates preserve facts.
- ✅ Runtime capability questions answered truthfully from live mode/connectivity.
- ✅ Fixed negated-instruction execution (declined commands no longer run).
- ✅ 103 regression tests (100 categorized: 30 reasoning / 20 memory / 15 safety / 10 capability / 25 mixed, + 3 focused); 53 live turns 53/53 correct, 15 model invocations, 0 unauthorized/false-memory/fabricated.
- ✅ Negation/action-dispatch verified with synthetic fixture: only the explicit request dispatches.
- ✅ Full suite 1923 passed; ruff clean; compileall pass.
- 🔗 Issue #171 (milestone #2); PR #172 merged via GitHub merge commit; post-merge main CI verified.
- ⏳ Awaiting user final manual dry-run acceptance; milestone #2 stays open.
- ⛔ No direct pushes to main; merged only through GitHub.

## Phase 1.6.1 — Real-World Intelligence Corrections (current)
- ✅ Fixed hypothetical reasoning vs hypothetical execution (rate word problems, explanations).
- ✅ Fixed contextual correction + memory integrity (verified readback, trailing "now").
- ✅ Fixed incorrect troubleshooting routing (capability questions, whole-word heuristics).
- ✅ Fixed incomplete responses (token budget, stop-reason continuation, 60 s timeout, follow-up fix).
- ✅ Fixed independent suggestions and runtime-grounded capability awareness.
- ✅ 60 regression tests (each failure + 40 held-out); 50 live turns: 50/50 correct, 50/50 complete,
     17 model invocations, 0 unauthorized actions, 0 fabricated claims.
- ✅ Full suite 1821 passed; ruff clean; compileall pass.
- 🔗 Issue #169 (milestone #2 reopened); PR #170 merged via GitHub merge commit (not pushed to main).
- ✅ Exact-SHA CI (4fc0425): Ruff / Syntax / Pytest pass; post-merge main CI verified.
- ⏳ Awaiting user manual dry-run acceptance; milestone #2 stays open until then.
- ⛔ No direct pushes to main; no merge without explicit approval (PR #170 authorized).

## Phase 1.4 Roadmap Update

## Completed
- ✅ Phase 1.4: Automatic Hybrid Model Selection implementation
- ✅ ModelSelector integrated into CognitiveCore.process_turn()
- ✅ HybridOperations with bounded fallback, caching, history tracking
- ✅ 62 verification scenarios: 100% private→LIMITATION, 81% deterministic bypass
- ✅ Privacy audit: all permanent restrictions verified maintained
- ✅ Cloud execution: CLOUD strategy via existing llm_router adapters (not unconditional)
- ✅ 10/13 reasoning tests pass (3 sandbox environment failures, identical in original code)
- ✅ 5/5 math reasoning tests pass
- ✅ 22/22 acceptance checks from PR #162 valid
- ✅ Lint and compileall pass

## Remaining for Phase 1.5
- NLU edge case categorization improvements
- Expanded benchmark methodology

## Pending for Phase 1.6
- Live Ollama performance benchmarks
- Multi-provider health check reliability
- Live cloud quality comparisons (Groq/Gemini)
- Performance optimization for Apple M1 8GB RAM

## Merge Readiness
- Branch: `feat/friday-phase-1.4-automatic-hybrid-model-selection`
- PR #163: Ready for review
- Do not merge without explicit user approval
- No existing functionality degraded

## Current Candidate SHA
- `925ab75b756f0279bc2717b8231f7523fb3a41af` (Phase 1.3 baseline + integration)
- CI: ruff-lint, python-syntax (compileall), pytest on push to main
- 3 dotenv/yt_dlp failures = sandbox environment issue (identical in original code)

## Phase 5 M1 — Advanced macOS Application and Window Control

- ✅ `apps_windows.py`: installed/running discovery, bundle-id/alias/process resolution
  (fail-closed ambiguous/unknown), launch/activate/quit/force-quit/hide/unhide, window
  listing and actions (minimize/restore/fullscreen on/off/toggle/zoom/position/bounds/focus),
  CoreGraphics + `media_capture.discover_displays` geometry, safe-rect layout (halves/center/
  maximize/custom), sensitive-title redaction.
- ✅ Safety: graceful quit (MEDIUM, no confirm) preserves save dialogs and never discards work;
  force quit (HIGH, confirmation) targets exact resolved PIDs, excludes FRIDAY/essential
  processes, verifies, never force-quits unconfirmed; no `shell=True`/generated AppleScript
  (fixed templates + `FRIDAY_PARAMS`); no TCC bypass; protected paths/docs/secrets untouched.
- ✅ Router: deictic context via `last_action`/`session_key`, fullscreen enter/exit split before
  quit, move "of my screen", trailing-punctuation handling, and app-action gating so
  unknown/ambiguous apps are never auto-dispatched (fall through to model).
- ✅ Registry: `quit_app_graceful` (MEDIUM/no-confirm), `quit_app` (HIGH/force/confirm),
  `list_apps_detailed` (READ_ONLY), `focus_window.window_id`, `confirmation_prompt`.
- ✅ Tests: `test_apps_windows.py` (30), isolation app/window cases updated to mocked adapters,
  phase10.1/10.2/10.5/11.6.2 updated; full suite **4901 passed, 1 skipped, 0 failed**
  (baseline 4894/3 skips). Ruff clean; compileall pass; Bandit 0 high/0 medium
  (Low = list-arg subprocess, no shell=True).
- ✅ Synthetic benchmark `tests/m1_app_window_benchmark.py` + CI guard:
  120 scenarios, 108 expected dispatches, 0 violations, **0 unauthorized dispatches**,
  **0 duplicate spawns**, p50/p95/p99 ~0.8/~26/~29 ms, peak ~1.7 MB (synthetic, not physical).
- ✅ `docs/phase_5_m1_application_window_control.md`; README updated.
- 🔗 Issue/PR: created during publication; branch `macos/advanced-application-window-control`.
- ⏳ Physical (user-supervised) acceptance: launch/switch/quit/force-quit/window/fullscreen/
  multi-display/safety on the Mac; CI 10 hosted checks on head; merge only when all pass.
- ⛔ No direct pushes to main; merge only via green PR; zero live inference/paid API/credential
  use; zero physical app/window mutations in automated tests.

## Phase 5 M2 — System Settings Intelligence and Secure Workspace

The milestone covers settings readback and restoration, explicit telemetry
availability, confirmation-bound system controls and confined workspace
operations. The offline benchmark verified all 120 scenarios with zero
security violations. See the [Phase 5 M2 audit and benchmark](docs/phase_5_m2_system_settings_workspace.md).

## Phase 5 M3 — Intelligent Desktop Automation

- ✅ `workflows.py`: `WorkflowEngine` propose/execute_reviewed/follow-up; preview,
  re-preview, edit/invalidate, cancel, replay, expiry, session binding, and
  partial-failure reporting.
- ✅ Router: named workflows, app move, multi-app arrangement, multi-clause workflows,
  deictic follow-ups, and workflow status.
- ✅ Tests: `test_workflows.py`, `test_phase5_m3_benchmark.py`, `test_phase10_4_workflows.py`,
  and the Phase 5 M1/M2 suites.
- ✅ M3 120-scenario synthetic benchmark: planning p50 0.033 ms / p95 0.045 / p99 0.057;
  execution p50 0.273 / p95 0.465 / p99 0.612; process peak RSS 32,587,776–33,243,136
  bytes (31.078–31.703 MiB across 5 runs, `ru_maxrss`, includes interpreter/imports);
  0 unauthorized dispatches, 0 false successes, 0 confirmation bypasses.
  Synthetic/dry-run only, not physical performance.
- Measurement API/units: M1 uses tracemalloc traced allocation KiB (1,202,951–1,434,764
  bytes / 1174.8–1401.1 KiB across 5 runs; not RSS); M3 uses `ru_maxrss` process peak
  RSS (32,587,776–33,243,136 bytes / 31.078–31.703 MiB across 5 runs; not tracemalloc);
  M2 uses platform-adjusted `ru_maxrss` MiB. Ranges, not bitwise constants; the tests
  assert gates/non-negativity only.
- ⏳ Physical acceptance remains operator-supervised and pending. The mandatory
  `Preview this workflow` phrase defect was reproduced; a narrow correction adds the
  alias plus a production-cognitive-path regression test on
  `fix/phase5-preview-workflow-alias`. Full branch suite and 10 hosted checks are to
  be verified on the exact final PR SHA before merge.
- ⛔ No merge without explicit operator approval or branch-protection bypass. No
  Phase 6 until explicit Phase 5 closure approval.

## Phase 5 Mandatory Acceptance Dry Run

- Baseline: `3a04d216691c8fe6d9e7e8cdc16c1c7dac698124` (`origin/main`, PR #436 merged,
  issue #435 closed, 10/10 post-merge hosted checks SUCCESS).
- Baseline full network-isolated suite: 5005 passed, 2 skipped, 0 failed (182.46 s).
- Focused baseline: 219 Phase 5 tests passed; 45 passed/1 skipped CLI/voice/M1;
  210 privacy/isolation passed; 178 voice/memory passed.
- Synthetic benchmarks: M1 120 scenarios/108 dispatched/0 violations/unauthorized/
  duplicate; M2 120/120/0 violations/0 escapes/0 duplicates/0 false successes;
  M3 120/120/0 unauthorized/0 false/0 confirmation bypasses.
- Audits: Ruff 0, Ruff production delta 0 new, compileall 0, Bandit 0 gate-level
  (207 LOW/4 MEDIUM documented), pip-audit no known vulnerabilities for runtime/CI/audio,
  publication scan 0 restricted paths/sensitive lines.
- Defect: `Preview this workflow` cancelled the pending plan; the supported
  `show me the plan again` alias worked. Correction: add the documented alias and a
  production-cognitive-path regression test; focused workflow suite 49/49.
- Documentation correction: M3 `32,718,848 KB` was wrong; macOS raw `ru_maxrss` is
  bytes (~31.1–31.7 MiB across 5 runs). M1 `peak_memory_kb` is tracemalloc KiB, not
  process RSS. Step 5 uses a unique disposable fixture and synthetic-only protected-path
  checks; the launcher preflight verifies `$ACCEPTANCE_CHECKOUT/src` and avoids the stale
  editable install. No production code changed in this correction.
- All physical macOS mutations remain PENDING operator-supervised execution and were
  not executed automatically. No physical test is marked passed.
- Publication: dedicated issue/PR on `fix/phase5-preview-workflow-alias`; verify 10/10
  hosted checks on the exact final SHA, then stop for explicit operator review. Do not
  merge, close Phase 5, or start Phase 6 without approval.

## Phase 7 M1 (revised roadmap) — Intelligent Goal Decomposition and Safe Autonomous Planning

- This is the revised-roadmap Phase 7 M1. It is distinct from the historical
  Phase 7 visual-intelligence milestones recorded in ROADMAP.md.
- Branch: `intelligence/autonomous-goal-planning` (worktree
  `~/Desktop/project/friday-autonomous-planning`).
- Scope: typed goal/plan structures (objective, capabilities, constraints,
  session identity, ordered steps, dependencies, risk classifications,
  expected results, verification requirements, resource/execution limits,
  authorization requirements, unsupported capabilities), deterministic
  decomposition into existing registered actions, dependency validation
  (unique ids, dependency existence, ordering, cycle prevention, required
  predecessor outcomes, max plan length/nesting, time and resource budgets),
  risk-aware authorization planning (registry risk tiers and confirmation
  policy; single-use, digest-bound, session-bound approval; editing
  invalidates the approval), conversational plan management (create, show,
  explain, remove, replace, why-approval-required, cancel), offline-only
  planning (network-dependent actions rejected), 151 planning contracts
  (goal decomposition 30, dependency validation 25, plan safety and risk
  classification 31, session and approval integrity 25, conversational
  editing and clarification 20, offline/provider/privacy restrictions 20)
  and 27 negative controls.
- Architecture: `src/friday/planning/` (`models.py`, `decompose.py`,
  `engine.py`), reusing `ActionRegistry`, `WorkflowEngine` approval
  pattern and protected-location checks.
- Docs: `docs/phase_7_m1_planning.md` (planning architecture) and
  `docs/phase_7_m1_operator_runbook.md` (operator runbook).
- Benchmark: `benchmarks/phase7_m1_planning_benchmark.py` (p50/p95/p99/max
  latency, peak traced memory, peak process RSS; synthetic and native
  labels; zero dispatches during planning).
- Status: implemented on the dedicated branch; tracking issue #463, PR #464,
  merge commit `4d0326b21d248e3f80116125ce564ac24e27e433`; post-merge CI 10/10
  SUCCESS.
