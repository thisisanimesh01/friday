# FRIDAY

## Introduction

FRIDAY is a macOS assistant for text and voice conversation in English, Hindi
and Hinglish.

## Working Architecture

FRIDAY operates online first with Groq as the primary intelligence provider and
Gemini as the secondary provider. Voice recognition uses Groq
`whisper-large-v3`. Production spoken replies use Hannah in English through Groq
`canopylabs/orpheus-v1-english`. Other replies remain available as text.

FRIDAY routes text inference adaptively across Groq, Gemini, DeepSeek, and
local Ollama. Selection uses capability, cost, health, and availability, while
cloud dispatch still requires independent privacy/operation/zero-cost
authorization. Offline and private modes are local-only; privacy denial uses
Ollama when available and otherwise fails closed. DeepSeek requires an explicit
paid-authorization marker. Automatic mode prefers local Ollama and falls back
only to independently authorized providers; conversational context is bounded
to the session. See
[`docs/phase_4_m1_adaptive_routing.md`](docs/phase_4_m1_adaptive_routing.md)
for the M1 audit, synthetic 160-scenario benchmark results, and publication
gates.

Phase 5 M1 — Advanced macOS Application and Window Control — is implemented on
branch `macos/advanced-application-window-control`: safe app/window lifecycle and
window actions (launch/activate/quit/force-quit/hide, minimize/restore/fullscreen/
zoom/position/focus) with centralized risk tiers, confirmation boundaries,
graceful-quit save-dialog protection, fail-closed ambiguous/unknown resolution,
and no-unknown-auto-launch routing. All automated tests mock the native layer
(zero physical mutations); a synthetic 120-scenario benchmark reports 0
unauthorized dispatches and 0 duplicate spawns. See
[`docs/phase_5_m1_application_window_control.md`](docs/phase_5_m1_application_window_control.md).

Phase 5 M2 adds verified system settings and workspace routes, explicit
unavailable telemetry, and confirmation for connectivity and power controls.
The synthetic benchmark passed 120 scenarios with zero security violations.
See the [Phase 5 M2 audit and benchmark](docs/phase_5_m2_system_settings_workspace.md).

Phase 5 M3 adds bounded intelligent desktop workflow planning, exact preview
approval, session binding, dependency-aware execution, cooperative cancellation,
and declarative custom-workflow storage. It uses the existing WorkflowEngine and
ActionRegistry; preview and synthetic benchmark execution remain mutation-free.
See [Phase 5 M3 Desktop Automation](docs/phase_5_m3_desktop_automation.md).

Phase 6 M1 adds scoped read-only display and window observation and a
session-bound, single-use screenshot review for the active system Calculator
window. Fullscreen, display and region capture are unavailable. The isolated
acceptance suite exercises target changes, authorization and publication
without reading real pixels. Physical acceptance remains pending.
[Phase 6 M1 architecture and runbook](docs/phase_6_m1_visual_foundation.md)

Phase 6 M2 adds local English OCR for selected workspace PNGs and verified
Calculator captures from the current conversation. It supports session-local
recall and explicit workspace exports. See the
[local OCR architecture and operator runbook](docs/phase_6_m2_local_ocr.md).

Phase 6 M3 development adds bounded workspace document ingestion, cited local
excerpts, CSV comparison, confirmed PNG redaction, and read-only OCR region
previews. The final M3 inventory has 180 acceptance contracts and 54 negative
controls; the focused contract suite and the full network-isolated project
regression pass (5612 collected, 5594 passed, 18 skipped, 0 failed, 0
deselected, 0 errors). See the
[M3 implementation status](docs/phase_6_m3_visual_intelligence.md) and
[Phase 6 operator runbook](docs/phase_6_operator_acceptance.md).

Phase 6 final runtime hardening adds bounded cooperative cancellation for
document analysis (PNG OCR path) and redaction publication, rewrites the
AppleScript template verification to extract and compile templates
correctly, and adds focused regression tests for in-flight cancellation and
deliberately incorrect cancellation outcomes. Native OCR was re-measured on
local synthetic fixtures: Tesseract recognized all 8 fixtures (CER 0.92%,
WER 9.52%, exact numeric 4/5, p50 202.7 ms, p95 532.0 ms, max 532.0 ms,
peak engine RSS about 37.9 MiB); Apple Vision timed out on all 8 fixtures.
See [Phase 6 final runtime hardening](docs/phase6_final_runtime_hardening.md).

Phase 7 M1 (revised roadmap) — Intelligent Goal Decomposition and Safe
Autonomous Planning — is implemented on branch
`intelligence/autonomous-goal-planning`. It reuses the ActionRegistry,
WorkflowEngine approval pattern and protected-path checks; it adds
typed goal/plan structures, deterministic decomposition, dependency
validation, risk classification, session-bound single-use approval,
conversational plan management, offline-only planning, 151 planning
contracts and 27 negative controls. See
[Phase 7 M1 planning architecture](docs/phase_7_m1_planning.md) and
[Phase 7 M1 operator runbook](docs/phase_7_m1_operator_runbook.md).

Phase 7 M2 (Authorized Autonomous Execution and Recovery) is implemented on
branch `intelligence/authorized-autonomous-execution`. It adds session-bound
single-use approvals with replay prevention, runtime registry argument and
target validation, atomic duplicate prevention, action-specific outcome
verification, bounded-deadline cancellation and recovery, and privacy-safe
execution receipts, routed through CognitiveCore and ActionRegistry in the
text and voice conversation paths. Tracking issue #468, PR #469.

Phase 7 M3 (Intelligent Agent Orchestration) is implemented on branch
`intelligence/agent-orchestration`. It adds an Orchestrator layer that
coordinates PlanningEngine, WorkflowEngine, CognitiveCore and ActionRegistry:
context-aware coordination of multiple actions and workflows, dependency-aware
execution with bounded task decomposition, intelligent clarification, progress
reporting and follow-ups, safe recovery and replanning after failures with
fresh approval when required, accurate partial-success and completion
reporting, and cooperative cancellation with resource limits. It closes the
remaining M2 gaps — action-specific postcondition verification (never trusting
generic verified=True), verified recovery with idempotent-retry safety (no
automatic retry of uncertain mutations), atomic duplicate prevention across
concurrent plans, bounded execution deadlines and current-policy revalidation
— while preserving session isolation, authorization boundaries, offline/private
behavior and protected paths. See
[Phase 7 M3 orchestration architecture](docs/phase_7_m3_orchestration.md).

Phase 8 M1 (Advanced Memory Intelligence) is implemented on branch
`intelligence/advanced-memory`. It adds a MemoryIntelligence layer that
coordinates memory_manager, records, retrieval, consolidate, intelligence and
normalize into a single context-aware memory API: short-term and persistent
conversational memory, context-aware recall across authorized conversations,
user preferences and explicit fact storage, relevant memory retrieval and
context prioritization, correction/forgetting/expiry/duplicate prevention,
contradictory-memory resolution, bounded storage and resource-efficient
retrieval, and clear user controls for viewing and deleting memories. Prompt
injection is prevented (stored text is sanitized; memory blocks are framed as
untrusted reference data). Remembered preferences are never treated as
authorization. Session isolation, offline/private behavior and protected paths
are preserved. See
[Phase 8 M1 memory intelligence architecture](docs/phase_8_m1_memory_intelligence.md).

Phase 8 M2 (Proactive Intelligence) is implemented on branch
`intelligence/proactive-assistance`. It adds a ProactiveIntelligence layer that
coordinates ProactiveManager, ReminderService, ContextEngine, NotificationService
and MemoryIntelligence: context-aware proactive suggestions (advisory-only),
user-authorized reminders and task tracking, intelligent follow-ups for
unfinished objectives, preference-aware workflow recommendations, system-health
alerts with cooldowns and deduplication, user controls to enable/disable/dismiss
suggestions, and lightweight scheduling with bounded resource usage. Proactive
suggestions never authorize actions; reminders require explicit propose-then-confirm
approval; no automatic physical mutations, surveillance or unauthorized cloud
requests. Session isolation, private/no-memory behavior and protected paths are
preserved. See
[Phase 8 M2 proactive intelligence architecture](docs/phase_8_m2_proactive_intelligence.md).

Phase 5 final live-correction work is isolated on
`fix/phase5-final-live-acceptance`. It improves generalized application
resolution, bounded window and settings readback, deterministic system-health
telemetry, combined audio restoration, appearance restoration, and
single-use workflow replay feedback. Physical acceptance remains pending
operator retest; automated tests are mutation-free.

The Phase 5 strict acceptance suite runs 39 original cases and seven exact
operator prompts through the offline conversation path with simulated native
calls. It rejects injected identity, geometry, dispatch, and response errors.
See the [acceptance integrity runbook](docs/phase_5_acceptance_runbook.md#strict-automated-window-acceptance)
for the evidence categories and report format.

## CLI Usage

On macOS, install FRIDAY inside a Python virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[audio]"
```

Alternatively, run `bash scripts/install.sh` to create the project virtual
environment and install a global `friday` command at `/usr/local/bin/friday`
(with a sudo fallback).

Use `.env.example` to configure the project-local `.env`. Keep the file
private with `chmod 600 .env`. Configure `GROQ_API`, `GEMINI_API`,
`DEEPSEEK_API` (set `DEEPSEEK_PAID_AUTHORIZED=1` only when paid DeepSeek is
authorized) and `SARVAM_API_KEY` for the providers you use. Enable
`ALLOW_CLOUD_FALLBACK`, `CLOUD_STT_AUTHORIZED` and `CLOUD_TTS_AUTHORIZED`
only when you authorize those services. Install Ollama and the configured local
model before testing offline operation.

```bash
friday --help
friday --mode auto --no-memory
friday --mode offline --provider ollama --no-memory
friday --mode online --speak --confirm-cloud-tts --confirm-free-tier
friday --voice-info
```

The CLI defaults to automatic hybrid mode for interactive sessions.
`--speak` enables spoken audio response output using the production Hannah
(Groq Orpheus) speech pipeline. `--hannah` is an equivalent explicit
selection. Microphone input requires a separate input option. The two
confirmation flags authorize cloud speech and attest to free-tier eligibility
for the invocation. Production speech requires online mode and working Groq
credentials. Offline or private mode, unavailable connectivity, missing
authorization or credentials, exhausted quota, provider errors, and invalid
audio leave the response in text.

Legacy voice, profile, and provider selections have no effect on production
speech. `--voice-info` reports the production voice and availability under
the current authorization. Use the mocked Hannah dry-run check for validation
without live inference.
