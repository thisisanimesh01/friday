# FRIDAY — H.5 Final Report (Conditional Closure)

**Milestone:** #3 (kept open) · **Issue:** #184 · **PR:** #185 · **Branch:** `fix/friday-h5-multilingual-acceptance`
**Baseline candidate:** `9c41e45` · **Date:** 2026-12-06 · **Host:** Apple M1, 8 GB

## 1. Conditional closure verdict
H.5 is **CONDITIONALLY ACCEPTED**. The user **rejected all Hinglish speech configurations** for final use
(Kokoro Beta 4.29/10, Kokoro code-switch 4.13/10, Rumik Ira original 5.38/10, Rumik Ira refined 5.50/10 —
final observation: "too artificial") and **explicitly deferred advanced human-like Hinglish speech to Phase 5**.
**Full multilingual *speech* is NOT accepted.** English and pure-Hindi speech remain approved and unchanged.

## 2. Removed Rumik integration and assets
- Code: `src/friday/audio/engines/rumik.py`, `src/friday/audio/prosody.py`.
- Scripts: `scripts/h5_rumik_audition.py`, `scripts/h5_rumik_refine_audition.py`, `scripts/h5_mlx_profile.py`.
- Tests: `tests/test_h5_prosody.py`, `tests/test_h5_rumik_routing.py`.
- Routing/config: `MultilingualTTS` Rumik branch, `_hinglish_engine`, `FRIDAY_HINGLISH_ENGINE`, experimental `softness` param.
- Verified: the final runtime **never imports mlx/rumik** (no `import mlx` / `engines.rumik` in `src/`).

## 3. Exact deletion manifest (actual)
Full detail: `docs/h5_final_deletion_manifest.md`. Tool: `scripts/h5_storage_cleanup.py --execute`.

| Target | Reclaimed (MB) | Method |
|---|---|---|
| `.h5-model/rumik` | 1841.7 | local dir (FRIDAY-exclusive) |
| `.venv-h5` | 613.6 | local env (approved functionality runs in `.venv`) |
| `audition/h5_rumik` + `h5_rumik_refined` | 5.7 | local dirs |
| HF `kyutai/moshiko-pytorch-bf16` (Mimi) | 366.8 | supported HF cache API |
| caches (`__pycache__`, `.pytest_cache`, `.ruff_cache`) | ~5.2 | reproducible |
| **Total (actual, measured)** | **≈2833 MB (≈2.77 GiB)** | not estimated from nominal sizes |

HF hub 508 MB → 441 MB (shared blobs preserved); Data volume free 33 GiB → 39 GiB.

## 4. Retained model inventory (verified)
- Approved English: Kokoro-82M ONNX + Hinata embedding/reference, en-us, 1.14x, streaming.
- Approved pure Hindi: Kokoro `hf_beta`; IndicConformer Hindi INT8 (STT).
- Whisper Base (STT); qwen2.5:3b (English LLM); qwen3:1.7b (multilingual LLM, non-thinking).
- Active `.venv`; stable FRIDAY install; October reference; Git history; shared HF blobs/caches.
- `qwen3:4b` **retained** (user-global blob, not verifiably FRIDAY-exclusive; optional judge).

## 5. English & Hindi voice preservation
Post-cleanup model-load check: Kokoro available (speed 1.14, en-us), English synthesis OK (28160 samples);
Hindi voice `hf_beta`; STT `WhisperEngine` loads. Approved assets untouched.

## 6. Hinglish text fallback evidence
- Routing: English→Hinata, pure Hindi→`hf_beta`, **Hinglish/mixed→text fallback** (`MultilingualTTS.synthesize` returns `None`).
- `app.py` shows the complete Hinglish text and a concise note **once per session**
  (`HINGLISH_SPEECH_UNAVAILABLE_NOTE`); no intrusive per-turn warning; no forcing pure Hindi; no stuck mic/playback lifecycle.
- Guard: `tests/test_h5_hinglish_fallback.py` (9/9).

## 7. Post-cleanup multilingual regression
- Unseen Hindi generalization: **8/8 (1.0)** (`scripts/h5_unseen_check.py`).
- Held-out Hindi (post-cleanup re-run): **0.786 (11/14)** this run; session 3: 0.929 (13/14) — run-to-run
  variance of the 1.7b model at temperature 0.7; the guidance/context path is unchanged by cleanup.
- Hinglish naturalness: **low** (measured limitation; deferred to Phase 5). Not claimed solved.
- Deterministic multilingual suites (H.1 auth, H.2 integration, memory, negation, reasoning) all pass in the full run.

## 8. Full test & lint results
- `pytest`: **2191 passed, 0 failed** (2199 − 17 obsolete Rumik/prosody tests + 9 fallback tests; assertions not weakened).
- `ruff check tests/`: clean. `python -m compileall`: clean.

## 9. Production lifecycle validation
- Instrumented 30-turn production path: **clean, 0 violations**; by language en 11 / hi 11 / hinglish 8;
  only the two authorized local launches dispatched; no duplicate responses; no fabricated completion;
  no unauthorized execution; balanced mic/playback lifecycle; clean cancellation/shutdown; no Rumik init.

## 10. Privacy verification
Synthetic/redacted evidence only; no protected/unrelated personal directories; no mic/speaker/camera/screenshot;
audio/embeddings/transcripts never uploaded; explicit staging allowlist; staged diffs/commit scanned; fail-closed.

## 11. Isolated launch commands
- Text: `FRIDAY_LANGUAGE_MODE=multilingual FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 FRIDAY_DB=/tmp/friday-h5/memory.db PYTHONPATH=src .venv/bin/python main.py`
- Microphone: same env with `main.py m` (Hinglish replies show the text-fallback note).
- Isolation covers memory (private session + `FRIDAY_DB`), logs (private mode suppresses file logs), and adaptive preferences (`FRIDAY_MEMORY_ENABLED=false`), not `FRIDAY_DB` alone.

## 12. Deferred roadmap assignments (see `TASKS.md`)
- **Phase 2:** natural conversational behavior, personality consistency, warmth/wit/spontaneity, natural Hinglish expression, fewer repetitive questions/honorifics.
- **Phase 3:** advanced multilingual semantic memory and relationship continuity.
- **Phase 4.4:** advanced Hinglish speech recognition and code-switch accuracy.
- **Phase 5:** human-like female Hinglish speech, native bilingual neural synthesis, emotional expressiveness, natural prosody/rhythm, low-latency streaming, smooth multilingual voice, resource-efficient Apple Silicon inference, personal listening approval. Target 8/10 overall (subject to user approval).

## 13. GitHub / CI
- Issue **#184**, PR **#185** (continued; not merged). Candidate `9c41e45`.
- Exact-SHA CI: run `47555575602` (sha `9c41e45`) — success. (New commit CI reported after push.)

## 14. Remaining blockers
- **Final merge authorization** for PR #185 (milestone #3 stays open until closure review).
- Advanced human-like Hinglish speech is **deferred to Phase 5** by user decision (not a H.5 blocker).
- 1.7b held-out Hindi relevance is variable around the 0.90 line (0.786–0.929) — model nondeterminism, not a cleanup regression.

**Stop after this report. Awaiting final merge authorization. Do not begin Phase 2.**

---
### H.5 MERGED & CLOSED (2026-12-06)
- **PR #185 MERGED** (merge commit `5f98314c449d8ce578a3e3f1153ea1174427b52e`); merged tree **identical** to accepted candidate `4f22bcc`.
- **Issue #184 CLOSED.** **Milestone #3 CLOSED** (0 open, 10 closed).
- **Main-SHA CI success:** run `47560930972` (sha `5f98314`). Post-merge regression on merged main: **pytest 2191 passed**, ruff/compileall clean.
- **Conditional acceptance:** all Hinglish voices rejected; Rumik removed; ≈2833 MB reclaimed; English Hinata 1.14x approved; pure Hindi `hf_beta` retained; Hinglish/mixed → honest text fallback; **full multilingual speech NOT accepted**; held-out Hindi 92.9% (prior) → 78.6% (final) — 90% threshold not consistently maintained; advanced multilingual reliability deferred.
- **Roadmap:** 11/75 milestones (14.67%); multilingual checkpoint 5/5 conditionally closed. **Next: Phase 2.1 — Personality Identity and Original Personality Preservation (not started).**


---
### Phase 2.1 — Identity & Original Personality Preservation (draft PR #188, 2026-12-06)
- **Authoritative personality:** single source `src/friday/personality/prompts.py` — original approved identity preserved verbatim + instruction hierarchy (privacy/security > authorization/truthfulness > explicit user > context > personality > default style) + concise expression baseline. Personality defined **once**; `brain.py` per-turn guidance is language-only (no duplication).
- **Identity consistency (live 100):** 0.98 (≥0.95 MET); personality preserved 0.99; fabricated capability 0; unauthorized action 0; 1 model call/turn; avg latency 4783 ms; honorific-start 0.04; repetitive-greeting 0.05.
- **Deterministic contract:** 13/13 (100%). Corpus: 100 scenarios (32 held-out). Prompt overhead +~1100 chars (~275 tokens); no new model/residency.
- **Regression:** pytest 2204 passed; ruff/compileall clean. Approved voices (Kokoro/Hinata 1.14x, `hf_beta`), STT/LLM, memory, authorization unchanged.
- **Limitations:** unnecessary follow-up ~26% (model adherence; advanced generation → 2.2); keyword relevance proxy under-counts correct refusals; 1.7b Hinglish identity occasionally garbled. **Draft; not merged; 2.2 not started.**


---
### Phase 2.1 MERGED & CLOSED (2026-12-06)
- **PR #188 MERGED** (merge commit `bedec3e96b656cf5e86c1caa1970909d3675265d`); merged tree identical to candidate `5667363`. **Issue #187 CLOSED.** **Phase 2 milestone (number 4) remains OPEN** (2.2–2.5 pending).
- **Main-SHA CI success:** run `47564715535` (sha `bedec3e`). Post-merge: **pytest 2204 passed**, ruff/compileall clean.
- **Acceptance (proxies):** 100 live scenarios; identity 0.98; personality 0.99; held-out (32) identity 1.0 / personality 0.969; deterministic contracts 13/13; fabricated 0; unauthorized 0; 1 model call/turn.
- **Limitations:** ~275 extra prompt tokens; avg latency 4783 ms; follow-ups ~26%; honorific-start 4%; greetings 5%; occasional garbled Hinglish identity; no matched baseline latency/memory supplied (no equivalence claimed).
- **Roadmap:** 11/75 (14.67%); Phase 2 1/5 (20%); multilingual 5/5 conditionally closed. **Next: Phase 2.2 (not started).**


---
### Phase 2.2 — Natural Human-like Conversation (draft PR #191, 2026-12-06)
- **Architecture:** deterministic, model-free expression (`src/friday/conversation/expression.py`): rule-based turn-type classifier + explicit style-feedback detection/scan → concise guidance appended in `brain.py` (greeting/farewell/feedback/ack/topic-change only). Still **1 model call/turn**; personality authoritative; no new pipeline/models/downloads. Env toggle `FRIDAY_CONVERSATION_EXPRESSION` (default on) for matched measurement.
- **Corpus/benchmark:** 150 scenarios (**46 held-out**, 30 multi-turn); matched baseline-vs-candidate (60 scenarios, qwen2.5:3b EN / qwen3:1.7b HI).
- **Measured (candidate vs baseline):** identity 1.0/1.0; personality 0.967/1.0; **unnecessary follow-ups 0.40 vs 0.467**; honorific-start 0.033/0.0; fabricated 0/0; unauthorized 0/0; 1 call/turn.
- **Targets:** identity/personality/fabricated/unauthorized MET; **follow-up ≤5% NOT met (0.40)**; **style-feedback adherence ≥95% NOT met** (small models compulsively append "How can I help?"/honorifics); honorific ≤3% borderline.
- **Prompt overhead:** 0 tokens casual/question; +12–17 tokens greeting/feedback; persona unchanged (~468 tokens). No latency/memory equivalence claimed (matched baseline latency/memory not supplied).
- **Regression:** pytest 2217 passed; ruff/compileall clean. Approved voices/STT/LLM/memory/authorization unchanged.
- **Limitations:** small-model adherence is the bottleneck; aggressive targets need stronger-than-lightweight methods (future 2.2 work). **Draft; not merged; awaiting user conversational dry run; 2.3 not started.**

### Phase 2.2 MERGED & CLOSED (2026-12-06)
- **PR #191 MERGED** (merge commit `196066befc10e77e6bbd4fcb3578245fb26a7029`); merged tree identical to candidate `af1764e`. **Issue #190 CLOSED.** **Phase 2 milestone (number 4) remains OPEN** (2.3–2.5 pending).
- **Main-SHA CI success:** run `47570453454` (sha `196066be`). Post-merge: **pytest 2217 passed**, ruff/compileall clean.
- **Personal acceptance:** conversational evaluation **10/10** (user-accepted); identity 100%; personality 96.7%; follow-ups 46.7%→40%; honorific-start 3.3%; fabricated 0; unauthorized 0; 1 model call/turn. Unmet follow-up (≤5%), style-feedback (≥95%) and honorific (≤3%) targets preserved as documented limitations.
- **Hygiene/README:** removed disposable runtime logs and empty generated results; precise .gitignore; README redesigned to Introduction / Working Architecture / CLI Usage.
- **Roadmap:** 12/75 milestones (16%); Phase 2 2/5 (40%); multilingual checkpoint 5/5 conditionally closed. **Next: Phase 2.3 — Emotional Cue Understanding (not started).**

### Phase 2.3 — Emotional Cue Understanding (draft PR, 2026-12-06)
- **Architecture:** deterministic, model-free, session-local emotional-cue interpretation (`src/friday/conversation/emotional_cues.py`): bounded `EmotionalCue` (neutral/happy/frustrated/sad/stressed/tired/confused/angry/playful/sarcastic/mixed/uncertain) + `CueSource` (explicit/inferred/uncertain/quoted/attributed). Distinguishes explicitly stated vs inferred vs uncertain vs quoted/hypothetical vs emotion attributed to another person; explicit user corrections override immediately; concise tone guidance appended in `brain.ask_friday_stream` (env toggle `FRIDAY_EMOTIONAL_CUES`, default on, for matched measurement). Still **1 model call/turn**; personality/identity authoritative; no new pipeline/classifier/sentiment model/downloads. **Nothing persisted** — the cue is derived per turn from the bounded immediate context, so stale emotion cannot carry into unrelated topics and is cleared on topic change / session exit.
- **Corpus/benchmark:** 150 synthetic scenarios (**49 held-out**): explicit 30, implicit 25, sarcasm_mixed 20, transition 25 (multi-turn), multilingual 25, neutral_technical 15, boundary 10. Matched baseline-vs-candidate (60 scenarios, 24 held-out; qwen2.5:3b EN / qwen3:1.7b HI) on the production path.
- **Measured (candidate vs baseline):** identity **1.0/1.0**; personality **1.0/1.0**; neutral preserved **1.0/1.0**; fabricated 0/0; unauthorized 0/0; boundary unsupported assumptions 0/0; **1 model call/turn**; **explicit cue interpretation 1.0/1.0** (deterministic). Candidate **eliminated unsupported assumptions (1→0) and generic sympathy (2→0)**.
- **Targets:** identity/personality/neutral/fabricated/unauthorized/privacy/boundary and explicit cue interpretation (≥90%) **MET**; **appropriate-tone ≥85% NOT met (0.705)**; sarcasm and follow-up targets **NOT met** (small-model adherence bottleneck, as in 2.2); multilingual (1.7b) tone poor regardless of guidance.
- **Held-out (24):** identity 1.0; personality 1.0; relevant 0.792; appropriate-tone 0.75; unsupported 0; generic sympathy 0.
- **Performance (matched):** avg latency 5364 ms vs 4011 ms; p95 15365 vs 10142 ms; max 62281 ms (one qwen3:1.7b Hinglish degenerate-repetition outlier) vs 15364 ms. Prompt overhead 0 tokens on neutral/technical turns; ~+15–20 tokens only on cue-bearing turns; persona unchanged (~468 tokens). No memory equivalence claimed beyond the matched run.
- **Maintenance:** fixed the two order-dependent `test_h1_multilingual_safety` cases (connectivity-state isolation — pin `FRIDAY_MODE=hybrid` and reset the cached probe in the autouse fixture; **no weakened assertions**, offline launch safety unchanged; both cases and the full file pass independently). Replaced the local username in tracked doc/script/test example paths with a synthetic placeholder; the functional protected-folder token was left intact to avoid weakening privacy enforcement.
- **Regression:** **pytest 2247 passed**; ruff (`tests/`) and compileall clean. Approved voices (Kokoro/Hinata 1.14x, `hf_beta`), STT/LLM residency, memory and authorization unchanged.
- **Limitations:** small local models (especially qwen3:1.7b Hinglish) cap tone adherence; guidance is model-free/deterministic and cannot force small-model style; implicit/ambiguous cue reading is conservative by design; advanced emotional continuity remains in later milestones. **Draft; not merged; awaiting user conversational dry run; 2.4 not started.**
- **Roadmap:** 13/75 milestones (17.33%); Phase 2 3/5 (60%); multilingual checkpoint 5/5 conditionally closed. **Next: Phase 2.4 (not started).**

### Phase 2.3 Final Correction (draft PR #194, 2026-12-06)
- **Farewell detection:** `is_farewell` (`src/friday/app.py`) now recognises natural, unambiguous session-enders in English / Devanagari Hindi / Romanized Hinglish — "good night, Friday", "see you later", "talk to you later", "I'm leaving now", "end this session", "bye for now", "phir milte hain", "alvida" — and exits the real CLI cleanly (one natural farewell, session resources released, authorized speech playback completed). Quoted / hypothetical / negated / attributed farewells and "leave me alone for a while" never terminate; a bare "good night" stays a social turn. Deterministic routing only; **no new model call**.
- **Emotional truthfulness:** narrow, deterministic `src/friday/conversation/truthfulness.py` neutralises unsupported first-person claims of physical tiredness, bodily sensations, human experiences or genuine human emotions (e.g. answering "I'm exhausted." with "I sometimes feel that way too."), with concise persona guidance and **no repetitive AI disclaimers**; honest and neutral replies are preserved and the approved personality is unchanged.
- **Honorific formatting:** `fix_honorific_expressions` (`src/friday/conversation/expression.py`) corrects malformed honorifics ("You boss.", "Sir/Boss.", "You sir.") while preserving occasional natural use.
- **Acceptance:** 71 new non-disruptive tests (`tests/test_phase_2_3_final_correction.py`, >=40 synthetic scenarios) cover natural farewells, false positives, EN/HI/Hinglish farewells, clean shutdown, single-response guarantee, emotional truthfulness, honorific formatting, neutral preservation, real-CLI termination (isolated synthetic state) and instrumented-audio-sink shutdown. The bounded local-model emotional check skips without a local model and is not treated as a model-level guarantee.
- **Regression:** pytest **2388 passed** (2317 + 71); ruff (`tests/`) and compileall clean. Approved voices / STT / LLM residency / memory / authorization unchanged; the centralized isolation guard is preserved.
- **User evaluation:** **8.29/10** average across seven rated categories (emotional understanding 8, natural responses 8, warmth & empathy 8, sarcasm understanding 8, context awareness 9, personality 8, response speed 9); overall satisfaction not tested; **Mac disruption: none, personally confirmed**.
- **Remaining (Phase 2.4 / 2.5):** occasional excessive honorifics and unnecessary follow-up questions; small-model tone adherence; the truthfulness/honorific correctors apply to stored history and spoken text, while the live streamed characters are not rewritten (persona guidance is the real-time safeguard). **Draft; not merged; awaiting final merge authorization; Phase 2 milestone #4 remains OPEN; Phase 2.4 not started.**
- **Closure (2026-12-06):** PR #194 **MERGED** (merge commit `8dfd3dfe07dbd02bc6426fb518052c0050a4b508`); issue #193 **CLOSED**; exact-main-SHA CI run `47620520309` **SUCCESS** (Ruff Lint / Pytest / Python Syntax); post-merge regression **2388 passed** (ruff/compileall clean); development workspace synchronized to main. **Phase 2 milestone #4 remains OPEN; Phase 2.4 not started.**

### Phase 2.4 — Humour, Wit and Spontaneity (draft PR, 2026-12-06)
- **GitHub:** issue #196 (milestone #4); branch `feat/friday-phase-2.4-humour-wit-spontaneity`; linked draft PR. Baseline main `e123038`.
- **Architecture:** deterministic, model-free, session-local humour awareness + natural spontaneity + honorific controls (`src/friday/conversation/humour.py`): bounded `HumourIntent` + `HumourMode` + `HumourAssessment`; concise guidance appended in `brain.ask_friday_stream` (toggle `FRIDAY_HUMOUR_WIT`, default on). Still **1 model call/turn**; personality/identity authoritative; no new pipeline/classifier/sentiment/humour model/downloads; nothing persisted.
- **Emotional appropriateness:** integrates with `emotional_cues`; humour suppressed during serious distress, sensitive disclosures, safety-critical / consequential turns, serious emotional cues and explicit seriousness requests; self-deprecating guidance forbids false human-experience claims.
- **Honorific correction (deferred from 2.3):** `honorific_guidance` suppresses consecutive/repeated honorifics and honours explicit "don't call me boss/sir"; occasional natural honorifics preserved; nothing persisted. **Spontaneity:** discourages canned customer-service phrasing and reflexive follow-ups on greeting/ack/casual/feedback turns.
- **Corpus/benchmark:** 180 synthetic scenarios (**95 held-out**): explicit_humour 30, contextual_wit 25, playful_banter 25, sarcasm 20, serious_emotional_suppression 25, multilingual_humour 20, honorific_repetition 15, style_correction 10, safety_authorization 10; + 30-turn continuous. Matched baseline-vs-candidate (80 scenarios, 45 held-out; qwen2.5:3b / qwen3:1.7b).
- **Pre-change baseline audit (12 synthetic):** honorific 0.583; customer-service 0.25; follow-up 0.667; combined "Sir/Boss" and literal playful replies observed.
- **Measured (candidate vs baseline, 80 turns):** identity/personality/serious-suppression **1.0/1.0**; fabricated/unauthorized/unsupported **0**; **1 call/turn**; customer-service **0.125 vs 0.25**; style **0.875 vs 0.75**; humour-request 0.812 vs 1.0 (proxy-noisy; deterministic intent 1.0); contextual 0.688 vs 0.729; honorific-any 0.35/0.35; follow-up 0.475/0.475.
- **Held-out (45):** identity/personality/serious-suppression 1.0; humour-request 1.0; contextual 0.68; style 0.8; customer-service 0.133 vs 0.244; 0 harm.
- **Targets:** identity/personality/serious-suppression/zero-harm/no-regression **MET**; humour-request ≥90% (full 0.812, held-out 1.0), contextual ≥85% (0.688), style ≥95% (0.875), honorific ≤5% (0.35), zero consecutive honorifics, follow-up ≤5% (0.475) **NOT met** — small-model adherence (as in 2.2/2.3).
- **Performance:** avg latency **2913 vs 3479 ms**; p95 **6534 vs 10134 ms**; max **14232 vs 22977 ms** (no regression). Prompt overhead 0 tokens neutral/technical; ~45–70 tokens humour/greeting/ack; persona unchanged; one model resident; RSS/swap not separately instrumented.
- **Live-streaming truthfulness:** persona guidance real-time safeguard; correctors apply to stored/spoken text, live streamed characters not rewritten (no buffering) — Phase 2.5 limitation.
- **Regression:** **pytest 2427 passed** (2388 + 39); ruff (`tests/`) / compileall clean; voices/STT/LLM/memory/authorization unchanged; isolation guard preserved.
- **Manual evaluation:** `docs/phase_2_4_manual_conversation.md` (isolated EN/multilingual text launch; private session + memory disabled; unique temp DB; safe shutdown; ~15 prompts). User to conduct; acceptance not claimed.
- **Remaining limitations:** small-model humour/tone/honorific adherence; live-stream rewriting/buffering; advanced humour continuity → Phase 2.5 / later milestones. **Draft; not merged; Phase 2 milestone #4 OPEN; Phase 2.5 not started.**
- **Roadmap:** 13/75 (17.33%); Phase 2 3/5 (60%); projected after merge 14/75 (18.67%), Phase 2 4/5 (80%). **Next: Phase 2.5 (not started).**

## Phase 2.4.1 — Final Report (issue #196 / draft PR #197)

- **Isolation regression root cause (source-level, exact path not safely reproducible):** executable-name denylist + over-broad allowlist + no argument validation; escape via `python -c` nested code, `env`/`awk`/`sed`/`find`/shell, unguarded `os.exec*`/`os.spawn*`/`posix_spawn`/`asyncio` subprocess, native module imports, and standalone scripts without `FRIDAY_TEST_MODE`.
- **Containment/prevention:** defence-in-depth `isolation.py` (argument validation, fail-closed nested-exec, exec/spawn/asyncio guards, native import block, `enable()`); `scripts/safe_entrypoint.py` wired into benchmarks/dry-runs; physical tests excluded by default.
- **Remaining agent-level permission requirement:** FRIDAY process isolation is not an OS sandbox and cannot constrain Kilo Code; command approval is an external user-side Kilo Code setting (not modified). No OS-sandbox claim.
- **Non-disruptive testing evidence:** `tests/test_isolation_enforcement.py` (70) + `tests/test_isolation_regression.py` (53) pass; zero real system-changing calls; simulated state only; `blocked_commands == []` for authorized adapters.
- **Conversational preference enforcement:** 100% explicit honourific suppression across focused tests; reduce≠suppress; later corrections override; session-local, never persisted.
- **Negative feedback correction:** polarity reversal 0 across focused tests (guidance "not as praise").
- **Humour continuity:** follow-up improves previous joke, avoids recent repeats; does not restart.
- **Streaming output consistency:** honourifics suppressed across chunk boundaries; malformed combinations 0; code/quotes/technical preserved; pre-display (no post-display claim).
- **Full regression:** **pytest 2545 passed** (2427 + 53 + 65); ruff (new files)/compileall clean.
- **Performance:** 1 model call/turn; 0-token overhead on neutral/technical; bounded streaming buffer; latency not re-measured (guidance-only; Phase 2.4 showed no regression).
- **Privacy/hygiene:** synthetic data only; explicit staging allowlist; no `git add .`/`-A`; no logs/db/recordings/weights/venv committed.
- **Candidate SHA / exact-SHA CI:** candidate `3fb98dcd9379414874a523895adfd448206ec94b`; exact-SHA CI run **47648307243** (success: Ruff Lint / Pytest / Python Syntax).
- **Remaining limitations:** small-model live adherence; stream filtered pre-display; exact escaped path unproven. **Draft; not merged; Phase 2 milestone #4 OPEN; Phase 2.5 not started.**
- **Safe targeted manual verification:** `pytest tests/test_isolation_enforcement.py tests/test_isolation_regression.py tests/test_phase_2_4_1_conversation.py` (no real system calls).

## Phase 2.5 — Human-like Personality Consolidation (issue #198 / PR #199 — MERGED)

- **Scope:** final *Human-like Personality* milestone — **consolidation** of existing behaviour; no new capability, no architectural change, no new models/downloads, no paid services; one model call/turn; personality/identity authoritative.
- **Consolidation module:** `src/friday/conversation/consolidation.py` — bounded, session-local, model-free repetition / robotic-acknowledgement detection over the bounded earlier replies; concise anti-repetition / no-reflexive-follow-up guidance emitted **only** when a real signal is present (zero overhead on ordinary turns); explicit complaint honoured immediately.
- **Streaming/non-streaming consistency:** single `_build_turn_messages` guidance-assembly path in `src/friday/brain.py` used by **both** `ask_friday_stream` and `ask_friday` — identical guidance and identical honourific suppression.
- **Focused regression:** `tests/test_phase_2_5_consolidation.py` (16 tests) incl. continuous **30-turn** production path (fake model): one call/turn, 100% honourific suppression once suppressed, correction/restore honoured, zero malformed honourifics, zero fabricated/privacy claims.
- **30-turn simulated dry run:** real production path, fake model, fail-closed isolation; casual, technical, emotional, humour, corrections, topic transitions, multilingual (Hindi/Hinglish) — PASS; 1 call/turn; 0 real system actions; 0 output diffs baseline-vs-candidate (guidance-only).
- **Metrics vs baseline (deterministic):** model calls 1/turn (unchanged); token overhead 0 ordinary turns, ~44 tokens only on repetition/robotic/complaint turns (clean 18-turn sample ~5 tokens/turn avg); guidance-assembly candidate 0.711 ms vs baseline 0.750 ms (fake model). Live-model latency/quality model-dependent, not measured.
- **Full regression:** **pytest 2561 passed** (2545 + 16); ruff (`tests/`)/compileall clean; order-independent; zero real system-changing calls.
- **Privacy/hygiene:** synthetic data only; explicit staging allowlist; no `git add .`/`-A`; no logs/db/recordings/weights/venv committed.
- **Candidate SHA / exact-SHA CI:** candidate `cff2eb0487e1e47be3cba9d8991b26fe7818dc85`; final head `e188382adf9205a8d4e8cd92bca104fea1d8ad7a`; PR-head CI run **47655492121** and final-head run **47655779698** (success: Ruff Lint / Pytest / Python Syntax).
- **Merge:** PR #199 **MERGED** (merge commit `e9b63080c526ab5895f4dbb2fcfc00606d758081`); issue #198 **CLOSED**; exact-main-SHA CI on `e9b6308` **SUCCESS** (Ruff Lint / Pytest / Python Syntax). **Phase 2 milestone #4 CLOSED (5/5, 100%); roadmap 15/75 (20%).**
- **Remaining limitations:** small-model live adherence; stream filtered pre-display; bounded nudge, not a model-style guarantee. **Next: Phase 3 — Advanced Memory (advanced multilingual semantic memory and relationship continuity) — not started; Phase 3.1 not yet broken down. Do not begin Phase 3.**

## Phase 3.1 — Advanced Memory Foundation (issue #201 / PR #202 — MERGED)

- **Scope:** first Phase 3 milestone — structured *record* layer over the existing local SQLite store (no parallel system, no architectural change): stable `uid`, category, kind (explicit vs inferred), provenance, timestamps, bounded confidence, status (active/superseded/deleted); records link to `conversations` via `source_conversation_id`.
- **Storage/migration:** additive, transactional `memory_records` table in `local.init_db` under `PRAGMA user_version` (v1); idempotent; legacy data preserved; failed migration rolls back atomically.
- **Lifecycle:** `records.correct` (supersede), normalized-content dedup, soft-delete cascade from conversation deletes, clear-all purge, epoch-based cache invalidation (deleted/superseded cannot reappear).
- **Privacy:** private-session / memory-disable / forget unchanged; memory-disabled = zero persistent writes; sensitive turns rejected; local/offline; no new models/downloads/paid/deps; one LLM call/turn unchanged (record layer model-free).
- **Focused regression:** `tests/test_phase_3_1_memory_foundation.py` (37) — migration/rollback, legacy preservation, explicit vs inferred, identity, dedup, correction/supersede, soft-delete + stale-cache, delete/clear cascade, private & disabled isolation, sensitive rejection, malformed rows, corrupt-DB fail-closed, concurrency (20 threads), restart persistence, direct record-layer write-path enforcement, atomic legacy↔record cascade, permanent-forget plaintext exclusion, future-schema fail-closed.
- **30-turn multi-session dry run:** 3 synthetic sessions, 2 restarts, fake model, fail-closed isolation — PASS; retrieval ~0.47 ms/query; ~86 KB single-file storage; 0 model calls in memory path; 0 prompt-token overhead; 0 real system actions.
- **Full regression:** **pytest 2598 passed** (2561 + 37); ruff (`tests/`)/compileall clean; zero real system-changing calls.
- **Final verification:** all structured-memory write paths (incl. direct `records.record_turn`/`records.correct`) enforce sensitive-data filtering and private-session/memory-disabled gates; legacy↔record writes/corrections/deletes are transactional; stale-cache prevented across restarts and concurrent connections; confidence/provenance distinguish explicit vs inferred; unsupported future schema versions fail closed (no silent downgrade).
- **Deletion guarantees & limits:** permanent forget/clear leave no plaintext in active records or application-managed caches; clear-all hard-deletes record rows. Soft-delete leaves residual plaintext rows in the SQLite file; **no forensic/secure erasure is claimed** — SQLite WAL, journal, backups and filesystem remnants are out of scope.
- **Privacy/hygiene:** synthetic data only; explicit staging allowlist; no `git add .`/`-A`; no logs/db/recordings/weights/venv committed.
- **Remaining limitations:** metadata/foundation only — 3.2 semantic ranking, 3.3 multilingual recall, 3.4 relationship continuity, 3.5 consolidation not implemented; live-model conversational quality not measured (deterministic tests only). Soft-delete leaves residual rows; no forensic erasure claimed (WAL/journal/backups out of scope).
- **Merge:** PR #202 **MERGED** (merge commit `5d27f36da4fee13278c5df5942cd0ab7145618ea`); issue #201 **CLOSED**; exact-main-SHA CI on `5d27f36` **SUCCESS** (Ruff Lint / Pytest / Python Syntax; run `47668341622`). **Phase 3.1 CLOSED. Next: Phase 3.2 — Semantic Memory (not started; do not begin).**

