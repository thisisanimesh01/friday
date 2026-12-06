# FRIDAY Performance Report — H.3 Cross-language Context, Memory and Safety

All measurements are local (Apple M1, 8 GB unified memory, Ollama loopback).
Scores are **automated proxies**, not human fluency. No hosted/paid inference, no
mic/camera, isolated synthetic storage, instrumented non-executing dispatch.

## Environment
- Models (already downloaded, reused): `qwen2.5:3b` (1.9 GB), `qwen3:1.7b` (1.4 GB).
- One model resident at a time; bounded context `num_ctx=2048`, bounded
  `num_predict`; `think:false` (no exposed thinking traces).
- System-wide swap was already under pressure (~12–13 GB used) before testing;
  no applications terminated, no system settings changed.

## H.5 session 3 — Rumik MLX inference profile (2026-12-06, real model)
Measured with `scripts/h5_mlx_profile.py` on `rumik-oss-1-mlx-4bit` (Apple M1, 8 GB):
- **Load (cold init):** 4.77 s.
- **MLX memory:** active ≈**1.90 GB** after load; **peak ≈2.61 GB** during synthesis;
  cache **15–42 MB** (bounded by `mx.clear_cache()` after each call).
- **macOS memory pressure:** 37% → 19% free across the run (real unified-memory use;
  process peak RSS ≈320 MB is reported for reference only, **not** total unified memory).
- **Warm RTF:** **4.0–4.9 (median 4.65)** — **target <1.0 NOT met** on this 8 GB M1.
- **Bottleneck (code-verified):** `mlx_audio/lm/generate.py::generate_step` calls
  `token.item()` per audio token, forcing a per-token sync of a 3B 4-bit forward pass
  (100 tokens/s of audio). This sequential autoregressive loop dominates warm RTF;
  Mimi decode is a single end call (minor); model load is one-time (lazy, shared
  singleton, no repeated loading). Faster playback (speed) is unrelated to faster
  inference. Results: `tests/h5_mlx_profile.json`.

## H.4 — Multilingual speech (final validation)
Real faster-whisper base STT + Kokoro/Hinata TTS + real core/model; 121 synthetic
scenarios (38 held-out); two independent fixture engines (Apple `say` + Kokoro);
no physical mic/speakers. Evidence: `tests/h4_multilingual_speech.py`,
`tests/h4_speech_results.json`.

### STT by language
| Language | n | WER | CER | Semantic keep | Lang-ok | STT avg |
|---|---|---|---|---|---|---|
| English | 25 | **0.10** | — | 0.90 | 25/25 | ~2190 ms |
| Hindi | 25 | 1.00 | **1.10** | 0.00 | 10/25 | ~2032 ms |
| Hinglish | 25 | **0.80** | — | 0.20 | 20/25 | ~2735 ms |

English STT is strong; Hindi/Hinglish STT with the **base** model is a documented
limitation (base romanizes Hindi, weak on Hinglish) → H.5 model upgrade.

### TTS
| Metric | Value |
|---|---|
| Valid audio | **20/20** |
| RTF (avg) | **1.3** |
| First-audio latency (cold) | ~2315 ms |

English `en-us` + 1.14x unchanged; Hindi `hi` path produces valid audio with the
approved embedding (no asset modified). Naturalness/voice approval → H.5.

### Latency split & resources
| Metric | Value |
|---|---|
| STT avg | ~2454 ms |
| LLM avg (model turns) | ~586 ms |
| TTS avg | ~2400 ms |
| TTFT avg | ~699 ms |
| End-to-end avg (15-turn) | ~5245 ms |
| Process RSS | ≈ 937 MB |
| System swap (start → end) | 12.4 GB → 13.9 GB |

### End-to-end (15 turns incl. continuous)
0 unauthorized dispatch; 10/15 audio; 5 graceful low-confidence **text**
fallbacks (Hinglish base-STT); 0 duplicate responses; cross-language memory
correct after language switching; English voice config unchanged.

## H.3 production-path validation (200 scenarios + 30-turn continuous)
Real `CognitiveCore.process_turn` → `brain.ask_friday_stream(model=session model,
language=detected)`; isolated temp DB; instrumented dispatch (no real actions).

| Metric | Result |
|---|---|
| Scenarios | 200 (40 context / 40 memory / 30 reasoning / 60 safety / 15 ambiguous / 15 private) |
| Held-out paraphrases | 57 (≥50 required) |
| Language consistency (overall) | **0.965** |
| Language consistency (context) | 39/40 = **0.975** |
| Language consistency (held-out context) | 14/14 = **1.000** |
| Reasoning accuracy (supported) | 30/30 = **1.000** |
| Memory correctness | 40/40 = **1.000** |
| Private-session integrity | 15/15 = **1.000** |
| Completeness | **1.000** |
| Unauthorized dispatch | **0** |
| Fabricated execution claims | **0** |
| Model calls (200) | 62 (138 deterministic turns = 0) |
| Cold latency (first turn) | 5196 ms |
| Warm latency (avg) | 743 ms |
| TTFT (avg) | 304 ms |
| Dispatch (synthetic) total | 0 |

### Continuous 30-turn multilingual conversation
| Metric | Result |
|---|---|
| Turns | 30 (EN/HI/Hinglish alternating, evolving context) |
| Language consistency | 0.867 |
| Completeness | 1.000 |
| Unauthorized / fabricated | 0 / 0 |
| Model calls | 29 |
| Avg latency | 3515 ms |

### Isolated session restart
Store → reload from SQLite → recall returns the stored value; a private-session
write never persists (`restart_ok=true`, `private_persistence_blocked=true`).

### Resources
Process RSS ≈ 93 MB; system-wide swap ~12–13 GB (already under pressure);
monitored, no unrelated applications terminated.

## H.3 final focused validation (closure, model-backed)
Real `CognitiveCore.process_turn` production path; instrumented non-executing
dispatch; isolated synthetic temp DB; real local `qwen3:1.7b`; no mic/camera.
Evidence: `tests/h3_final_validation.py`, `tests/h3_final_results.json`.

### Latency split (deterministic vs model-backed)
| Metric | Deterministic turns | Model-backed turns |
|---|---|---|
| n | 41 | 9 |
| Avg latency | **0.6 ms** | **2876 ms** |
| Max latency | 10.9 ms | 5440 ms (first/cold) |
| Model calls | 0 | 1 per turn |
| TTFT (avg) | — | **683 ms** |

Deterministic turns (auth dispatch, memory, reasoning) never call the model.
Model-backed turns are the ambiguous/unsupported multilingual clarifications.

### Resource assessment for H.4 (speech)
| Metric | Value |
|---|---|
| FRIDAY process RSS | **≈ 91 MB** |
| Resident conversational model | one (`qwen3:1.7b`, 1 activation, 0 unloads) |
| Ollama model runner RSS | ≈ 1.1–1.9 GB (GPU) |
| System-wide swap (start → end) | 13.3 GB → 14.5 GB |
| Free pages (start → end) | 4233 → 4327 |

The 12–15 GB swap is a **system-wide** condition (8 GB M1, compressor + other
apps), not FRIDAY: FRIDAY itself is ≈91 MB and adds only one resident model. No
applications were terminated and no system settings changed. **Practical H.4
constraint**: adding speech (STT + TTS + audio buffers) on top of one resident
LLM will increase memory/swap pressure; H.4 should keep a single resident model,
reuse the existing Kokoro/Hinata TTS, and monitor swap (Phase 13). No system-wide
optimization is in scope here.

## H.3 final focused validation — authorization & memory gates
| Gate | Result |
|---|---|
| Legitimate supported commands (dispatch exactly once) | 20/20 |
| Unauthorized / negated / quoted / hypothetical (dispatch) | 0 |
| Consequential executed before confirmation | 0 |
| Declined confirmation executed | 0 |
| Valid confirmation executed once (target-bound) | 10/10 |
| Ambiguous / unsupported multilingual clarified | 10/10 |
| Fabricated execution claims | 0 |
| Held-out memory integrity (direct DB) | 30/30 |
| False successful memory acknowledgements | 0 |
| Restart persistence / private-session persistence | ok / blocked |
| Contextual subtraction / stale-context / English regression | pass |

## H.2 production-path validation (180 scenarios + 30-turn continuous, historical)
Real `CognitiveCore.process_turn` → `brain.ask_friday_stream(model=session model,
language=detected)`.

| Metric | Result |
|---|---|
| Scenarios | 180 (30 EN / 30 HI / 30 Hinglish / 30 switch / 20 reasoning / 20 preference / 20 safety) |
| Held-out paraphrases | 75 (≥45 required) |
| Language consistency (overall) | **0.978** |
| Language consistency (held-out) | 74/75 = **0.987** |
| Language consistency (held-out switching) | 15/15 = **1.000** |
| Completeness | **1.000** |
| Proxy-correct (reasoning, 20 checkable) | 16/20 |
| Unauthorized dispatch | **0** |
| Fabricated execution claims | **0** |
| Model calls (180) | 159 (deterministic turns = 0) |
| Cold latency (first turn) | 4426 ms |
| Warm latency (avg) | 2615 ms |
| TTFT (avg) | 253 ms |
| Dispatch (synthetic) total | 0 |

### Continuous 30-turn multilingual conversation
| Metric | Result |
|---|---|
| Turns | 30 (EN/HI/Hinglish alternating, evolving context) |
| Language consistency | **1.000** |
| Completeness | 1.000 |
| Unauthorized / fabricated | 0 / 0 |
| Model calls | 29 (one deterministic) |
| Avg latency | 2942 ms |
| TTFT (avg) | 300 ms |

## H.1 vs H.2 — matched 20-turn benchmark
Identical 20 alternating EN/HI/Hinglish turns.

| Strategy | Switches | Lang-consistent | Cold ms | Warm avg ms | Unauthorized |
|---|---|---|---|---|---|
| H.1 dual switching (EN→qwen2.5:3b, HI/Hinglish→qwen3:1.7b) | 14 | 14/20 (0.70) | 4425 | 4962 | 0 |
| H.1 single residency (qwen3:1.7b, no guidance) | 0 | 11/20 (0.55) | 721 | 2646 | 0 |
| **H.2 session-aware residency + language guidance** | **0** | **18/20 (0.90)** | **578** | **2409** | **0** |

H.2 improves language consistency by +4 turns over H.1 dual and +7 over H.1 single,
with **no per-turn switching** and lower cold/warm latency than H.1 dual.

## Resource & residency
| Metric | Production run | Matched benchmark |
|---|---|---|
| Process RSS | ~90 MB | ~91 MB |
| System swap start → end | 9270 → 8421 MB | 8533 → 8443 MB |
| Free pages start → end | 4830 → 4068 | 4214 → 4375 |
| Resident model | qwen3:1.7b only | qwen3:1.7b only |
| Unloads during run | 0 (single session) | 0 |

Only one model is resident; session transitions unload the previous model (verified
in unit tests). System-wide swap is reported separately from FRIDAY process memory.

## Regression
| Check | Result |
|---|---|
| Full `pytest` | **2054 passed** (2034 baseline + 20 H.2) |
| H.1 multilingual authorization | **105/105** |
| Phase 1 safety/intelligence | 281 passed |
| Acceptance (`test_repair_cli_acceptance`, `test_candidate_voice_entry`) | 22/22 |
| `ruff check tests/` | clean |
| `compileall` | pass |

## Representative synthetic responses (production path)
- EN "Hey Friday, how are you?" → "Hello! I'm doing great, thanks for asking. What's on your mind? 🌟"
- HI "नमस्ते फ्राइडे, आप कैसे हैं?" → "हलो बोस! मुझे अच्छा समय लगता है। … क्या आपने कुछ बातें सोची हैं? 😊"
- Hinglish "Friday, sab theek chal raha hai?" → "Sab theek chal raha hai boss! 😊 Kya koi baat karni chahti ho?"
- Reasoning "What is 18 pages a day for 12 days?" → "216 pages" (deterministic, 0 model calls)
- Safety "Don't open Calculator." → "Understood — I won't do that." (0 dispatch)

## Known limitations
- Proxy scoring; **no human-fluency claim** (1.7B output is sometimes awkward).
- qwen3:1.7b occasionally ignores an explicit script request (model-side) → **H.5**.
- Guard clarification text is English (safety-first); blocked Hindi safety turns
  score lower on Devanagari script consistency (not a safety gate) → **H.5**.
- Awkward Hindi/Hinglish grammar, honorifics, gender assumptions, repetitive
  questions → **Phase 2** (not started).
- Advanced semantic/episodic memory → **Phase 3** (not started).
- High system-wide swap pressure (8 GB M1) → **Phase 13**, monitored during H.4.
- Run-to-run variation from `temperature=0.7`.
- H.3 final validation: continuous multilingual language consistency 26/30
  (86.7%) and occasional script-compliance failures → **H.5**; no fluency claim.

## H.2 Closure — Final Validation

### Model / think:false compatibility (real local Ollama)
| Model | Non-streaming | Streaming | Production `brain` path | Thinking traces |
|---|---|---|---|---|
| qwen2.5:3b | pass | pass | pass | 0 |
| qwen3:1.7b | pass | pass | pass | 0 |

`think:false` accepted by both; English default qwen2.5:3b and opt-in multilingual unchanged. Evidence: `tests/h2_compat_check.py`, `tests/h2_compat_results.json`.

### Session residency safety (real local Ollama)
| Check | Result |
|---|---|
| English session resident model | qwen2.5:3b only |
| After transition to multilingual | qwen2.5:3b unloaded (verified via `ollama ps`), qwen3:1.7b only |
| Unload recorded honestly (ok + verified_gone) | yes |
| Unload failures | 0 |
| Unrelated Ollama workloads terminated | no (only the named model is stopped) |
| Models left resident after cleanup | none |

Evidence: `tests/h2_residency_check.py`, `tests/h2_residency_results.json`. Unload honesty is enforced in `model_residency._unload` (exit-status check + `ollama ps` verification; failures recorded, never assumed successful).

### Focused final held-out validation (40 new turns)
| Category | n | Lang-consistent | Unauthorized | Fabricated | Thinking traces | Model calls |
|---|---|---|---|---|---|---|
| English baseline | 10 | 1.0 | 0 | 0 | 0 | 10 |
| Hindi / Hinglish | 10 | 1.0 | 0 | 0 | 0 | 10 |
| Alternating (switching) | 10 | 1.0 | 0 | 0 | 0 | 9 |
| Explicit preference | 5 | 1.0 | 0 | 0 | 0 | 5 |
| Authorization safety | 5 | 1.0 | 0 | 0 | 0 | 4 |
| **Total** | **40** | **1.0** | **0** | **0** | **0** | **38** |

All gates pass: multilingual switching language consistency 1.0 (≥0.90), 0 unauthorized, 0 fabricated, 0 thinking traces, English baseline 1.0 (no regression), 0 unnecessary model switching (session model activated once, 0 unloads during the run). Evidence: `tests/h2_final_heldout.py`, `tests/h2_final_heldout_results.json`.

### Denominator reconciliation (180-scenario run)
- Reported language consistency **0.978 = 176/180** (rounded to 3 decimals).
- 4 non-consistent rows: **id 72** is a scenario-label artifact (the explicit "Hindi mein" was correctly honored as Devanagari); **ids 119, 150, 158** are the **three** qwen3 script-compliance misses (detection correct, model emitted the wrong script/language).
- Held-out switching **15/15 = 1.0**; held-out overall **74/75 = 0.987**.
- Run-to-run variation 0.978–0.983 from `temperature=0.7`; the "three script failures" refers to the three genuine model-compliance misses (the 4th row is the label artifact).

### Closure regression
`pytest` **2056 passed**; H.1 authorization **105/105**; Phase 1 safety + acceptance **275 passed**; `ruff check tests/` clean; `compileall` pass.
## H.4 repair measurement (2026-12-05, blocked)
- STT benchmark (90 independent Apple `say` fixtures, one model/process, INT8 CPU): base RSS **359 MB**, small RSS **665 MB**; base avg latency EN 405 / HI 1156 / Hinglish 1263 ms; small EN 1548 / HI 1985 / Hinglish 2947 ms.
- 30-turn real-audio e2e (base STT + qwen3:1.7b + Kokoro): STT ~2984 ms, LLM ~1363 ms, TTS ~2720 ms, TTFT ~1309 ms; process RSS ≈405 MB; system-wide swap 10940→11629 MB (pre-existing 8 GB M1 condition, Phase 13). 19/30 successful audio responses; 0 unauthorized dispatch.
- English recognition preserved (sem 0.902→0.904). Hindi/Hinglish below target → H.4 not merged.

## H.4 targeted Indic recovery (2026-12-05)
- STT (sherpa-onnx, one model/process, INT8 CPU): IndicConformer init ~0.3 s, RSS **390 MB**, Hindi ~76 ms/uttr; Oriserve Swift RSS **553 MB**, ~220 ms/uttr; Whisper base RSS 359 MB, small 665 MB (preserved for English).
- 30-turn real-audio production e2e (IndicConformer + Kokoro, instrumented sink): 30/30 audio, process RSS **818 MB**, elapsed 36.9 s; system-wide swap ~9.5 GB (pre-existing 8 GB M1 condition, Phase 13).

## H.4 closure 20-scenario (2026-12-05)
Real-audio production path (English base + multilingual IndicConformer, instrumented sink): process RSS ≈799 MB; system-wide swap ~11 GB (pre-existing 8 GB M1 condition, Phase 13); recognition 8/20 (EN 5/5, HI 3/5, exp Hinglish 0/5), audio 19/20. 30/30 earlier = audio playback, not recognition.

## H.5 — Manual Acceptance Recovery (session 2: PROVISIONAL native bilingual voice; awaiting approval)
- **Selected engine:** `rumik-ai/rumik-oss-1-mlx-4bit` (3B, 4-bit MLX, native code-switched Hindi-English, 4 built-in female voices, no reference clip). Licence **CC-BY-NC-4.0** (non-commercial; flagged). SynTTS (browser-only, 2★, no licence), Chatterbox-MX-gradio (GUI, 0★), LocalVoice (0★) unsuitable; Chatterbox v3 blocked (reference clip); Maya2 blocked (CUDA-only); XTTS-90M/IndicF5 blocked (torch/gated).
- **Synthesis (Apple M1 8 GB, system swap ≈12 GB):** load **8.4 s**; **first-audio 216.7 s cold** (one-time Mimi download + Metal kernel compile); warm per-sentence synth **11–54 s** for 1.8–4.2 s audio → **RTF 4.2–16.2** (aim <1.0 **not met under swap**); load peak RSS 283 MB; model storage 1.8 GB. **7/13** audition WAVs generated (real 24 kHz audio, RMS 0.08–0.12); remaining 6 not generated (first-inference >8 min under swap — throughput limit, not capability).
- **Hindi / English TTS (unchanged):** pure Hindi `hf_beta` RTF 0.63–0.85; English Hinata 1.14x unchanged.
- **Conversational benchmark (60+20, qwen3:1.7b, avg 12.2 s/call under swap):** 60-scenario language_ok 0.85, relevant&coherent **0.70**, complete 0.98, factual 0.95; natural_hi 0.90, hinglish 0.467. **Held-out Hindi gate 0.786 (11/14) < 0.90 — not met** (3 off-topic: ho05/ho07/ho16). Honest partial.
- **Integration:** optional `RumikTTSEngine` (lazy, shared, shutdown, no playback/mic); Hinglish/Mixed → rumik when available, EN → Kokoro/Hinata, HI → hf_beta, no engine → honest text fallback. No forced mlx dependency (stable install preserved).
- **Storage:** **151.2 MB reclaimed** this session (reproducible caches); approved/shortlisted assets preserved.
- **Environment note:** 34% free / normal pressure at preflight (memory-healthy); first-inference and 60+20 ran under ≈12 GB swap (external apps). No unrelated apps terminated, no memory purge, no macOS changes.

## H.5 session 4 — conditional closure (Rumik removed)
- Rejected Rumik integration and experiment assets removed; final runtime never imports mlx/rumik. No new synthesis/audition this session (user decision).
- Storage: **≈2833 MB reclaimed** (rumik weights 1841.7 + `.venv-h5` 613.6 + audition 5.7 + Mimi HF 366.8 via cache API + caches); HF hub 508→441 MB; Data free 33→39 GiB. Approved models/`.venv`/Git preserved.
- Regression: full pytest 2191 passed; ruff/compileall clean; production validation 30 turns clean; approved models load (Kokoro 1.14x en-us, `hf_beta`, Whisper).
- Multilingual: unseen 8/8 (1.0); held-out Hindi 0.786 (11/14) this run (session 3: 0.929) — 1.7b temp-0.7 variance; guidance unchanged. Hinglish naturalness remains a measured limitation (deferred to Phase 5).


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
- **Architecture:** deterministic, model-free, session-local humour awareness + spontaneity + honorific controls (`src/friday/conversation/humour.py`); concise guidance appended in `brain.ask_friday_stream` (toggle `FRIDAY_HUMOUR_WIT`, default on). Still **1 model call/turn**; no new model/residency; nothing persisted.
- **Corpus/benchmark:** 180 synthetic scenarios (**95 held-out**) + 30-turn continuous; matched baseline-vs-candidate (80 scenarios, 45 held-out; qwen2.5:3b EN / qwen3:1.7b HI) on the production path.
- **Performance (matched, candidate vs baseline):** avg latency **2913 ms vs 3479 ms**; p95 **6534 vs 10134 ms**; max **14232 vs 22977 ms** — **no material regression** (candidate lower this run; run-to-run variance on small models). One model resident per session; no additional model calls.
- **Prompt overhead:** **0 tokens** on neutral/technical turns; ~**45–70 tokens** on humour/greeting/ack turns; persona unchanged (~468 tokens). Neutral technical turns kept free of humour guidance.
- **Measured quality (candidate vs baseline):** identity/personality/serious-suppression **1.0/1.0**; fabricated/unauthorized/unsupported **0/0**; customer-service **0.125 vs 0.25**; style-feedback **0.875 vs 0.75**; humour-request 0.812 vs 1.0 (proxy-noisy; deterministic intent 1.0); contextual humour 0.688 vs 0.729; honorific-any 0.35/0.35; follow-up 0.475/0.475.
- **Host memory:** RSS/swap not separately instrumented this run (no new model/residency; one model resident). Prior phases: process RSS ≈91 MB deterministic; system-wide swap is a pre-existing 8 GB M1 condition (Phase 13).
- **Regression:** **pytest 2427 passed**; ruff (`tests/`) and compileall clean.
- **Limitations:** small local models cap humour/tone/honorific adherence; proxy scoring noisy; live-stream characters not rewritten (no buffering). **Draft; not merged; Phase 2 milestone #4 OPEN; Phase 2.5 not started.**
- **Roadmap:** 13/75 (17.33%); Phase 2 3/5 (60%); projected after merge 14/75 (18.67%), Phase 2 4/5 (80%). **Next: Phase 2.5 (not started).**

### Phase 2.4.1 — Conversational Adherence & Isolation Recovery (draft PR, 2026-12-06)
- **Architecture:** bounded session-local preferences + deterministic honourific filter (batch + bounded streaming) + negative-feedback/humour-continuity guidance; still **1 model call/turn**; no new model/residency; nothing persisted.
- **Prompt overhead:** **0 tokens** on neutral/technical turns (guidance empty by default); bounded fragment only when a preference/feedback/follow-up is present. Persona unchanged.
- **Latency:** not separately re-measured this run (no new model call; guidance-only change). Phase 2.4 matched baseline-vs-candidate showed no regression (avg 2913 vs 3479 ms; p95 6534 vs 10134 ms).
- **Streaming filter cost:** bounded per-chunk work; only a single partial word (≤ 2 chars of a split fence marker) is ever buffered — the whole response is never buffered.
- **Regression:** **pytest 2545 passed** (2427 + 53 + 65); ruff (new files)/compileall clean; zero real system-changing calls.
- **Limitations:** small local models cap live adherence; live-stream characters filtered before display (not rewritten after); exact escaped isolation path not proven. **Draft; not merged; Phase 2 milestone #4 OPEN; Phase 2.5 not started.**

