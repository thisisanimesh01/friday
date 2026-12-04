# FRIDAY Roadmap Update

## Phase 1 Final — Voice and HYBRID Acceptance (current)
- ✅ Conditional English text acceptance: 13/15 dry-run, 1924 regression, safety/authorization pass, PR #172 merged.
- ✅ Voice readiness (synthetic fixtures): 10/10 — mic init, STT, endpointing, TTS 1.14x, playback, recovery, self-listening prevention, cancellation, cleanup.
- ✅ HYBRID routing (simulated providers): 9/9 — deterministic/local/cloud-when-authorized/private-never-cloud/graceful-offline/no-duplicate/no-fabrication.
- ⚠️ Unresolved (tracked, no sentence-specific patches): multi-turn arithmetic (900−200≠700); "Which fruit do I prefer?" recall.
- 🔗 Issue #173 (milestone #2); branch `test/friday-phase-1-final-acceptance`; PR with exact-SHA CI.
- ⏳ Awaiting user physical mic/playback acceptance; milestone #2 stays open. No merge without approval.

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
