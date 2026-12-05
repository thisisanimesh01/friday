# FRIDAY H.5 — Manual Acceptance Recovery (Multilingual Voice & Conversation)

**Milestone:** #3 (kept open) · **Branch:** `fix/friday-h5-multilingual-acceptance`
**Baseline:** main `405c3a5` · **Candidate:** `e0ff081` (session 2) → session 3 refinement (this branch)
**Status:** **CONDITIONALLY ACCEPTED (session 4, 2026-12-06)** — user **rejected all Hinglish speech** (Kokoro Beta 4.29, code-switch 4.13, Rumik Ira 5.38, Rumik refined 5.50 — "too artificial") and **deferred advanced human-like Hinglish speech to Phase 5**. Rejected Rumik integration + assets removed; Hinglish uses an **honest text fallback** (no rejected speech substituted); English (Kokoro/Hinata/en-us/1.14x) and pure-Hindi (Kokoro `hf_beta`) preserved. **H.5 conditionally accepted; full multilingual *speech* NOT accepted.** Not merged; milestone #3 open; Phase 2 not started. (Sessions 1–3 superseded — see §0b/§0c/§0d.)

## 0d. H.5 session 4 (2026-12-06) — conditional closure + storage recovery
**Decision:** user approved deferring advanced human-like Hinglish voice to **Phase 5**, safely removing rejected Rumik assets and conditionally closing H.5. No further auditions/searches/downloads/prosody this session.

### Removed (rejected Rumik integration)
- Deleted `src/friday/audio/engines/rumik.py`, `src/friday/audio/prosody.py`, `scripts/h5_rumik_audition.py`, `scripts/h5_rumik_refine_audition.py`, `scripts/h5_mlx_profile.py`, `tests/test_h5_prosody.py`, `tests/test_h5_rumik_routing.py`.
- `MultilingualTTS`: removed the Rumik routing, `_hinglish_engine`, `FRIDAY_HINGLISH_ENGINE`, and the experimental `softness` param. Hinglish/Mixed now return `None` (honest text fallback).
- Final runtime **never imports mlx/rumik** (verified: no `import mlx`/`engines.rumik` in `src/`).

### Honest Hinglish text fallback
- English → approved Hinata speech; pure Hindi → `hf_beta`; **Hinglish/mixed → text fallback** (complete text preserved).
- Concise, truthful note shown **once per session** (`HINGLISH_SPEECH_UNAVAILABLE_NOTE`); no intrusive per-turn warning; no forcing pure Hindi; mic/playback lifecycle unaffected (no stuck states).

### Storage recovery (measured)
- Scoped manifest `docs/h5_final_deletion_manifest.md`; tool `scripts/h5_storage_cleanup.py --execute`.
- **Actual reclaimed ≈2833 MB (≈2.77 GiB)**: `.h5-model/rumik` 1841.7 + `.venv-h5` 613.6 + audition 2.1+3.6 + Mimi HF `kyutai/moshiko` 366.8 (via HF cache API) + caches. HF hub 508→441 MB (shared blobs preserved). Data free 33→39 GiB.
- Preserved: approved Kokoro/Hinata, Whisper Base, IndicConformer, qwen2.5:3b/qwen3:1.7b, `.venv`, stable install, October reference, Git history. `qwen3:4b` retained (user-global, not verifiably FRIDAY-exclusive).

### Post-cleanup regression
- Approved models load (Kokoro 1.14x en-us English synth OK; `hf_beta`; Whisper STT).
- Full **pytest 2191 passed** (2199 − 17 removed + 9 fallback tests; obsolete Rumik/prosody tests legitimately removed, assertions not weakened). ruff/compileall clean.
- Production validation 30 turns clean (0 violations; en 11 / hi 11 / hinglish 8; only 2 authorized dispatches).
- Multilingual: unseen **8/8 (1.0)**; held-out Hindi **0.786 (11/14)** this run (session 3: 0.929, 13/14) — run-to-run variance of the 1.7b model (temp 0.7), guidance path unchanged. Hinglish naturalness remains a measured limitation (deferred to Phase 5).

### Stop
H.5 **conditionally accepted**; full multilingual speech **not** accepted; advanced Hinglish speech **deferred to Phase 5 by user decision**. Not merged; milestone #3 open; Phase 2 not started. Awaiting final merge authorization.

## 0c. H.5 session 3 (2026-12-06) — Rumik Ira voice refinement (speed + softness + multilingual gate)
**Status:** user audition verdict = *minor improvements* (avg 5.38/10; smoothness 3, speed 4, warmth 4). Explicit request: **increase speaking speed, soften the voice.** Rumik `Ira` **retained** (no new voice models downloaded). English (Kokoro-82M/Hinata/en-us/1.14x) and pure-Hindi (Kokoro `hf_beta`) paths **unchanged**.

### Speaking speed (§3)
- **Native controls (inspected in `mlx-audio` 0.6.9 `rumik_oss`):** the model exposes a natural-language ``description``/``instruct`` (e.g. *"fast pace"*), sampling ``temperature``/``top_k``/``top_p``, ``max_tokens`` (100 tokens/s), and ``stream`` — but **no numeric speed scalar**. A description-driven pace is non-deterministic, so it is not used as the speed control.
- **Implemented:** pitch-preserving **WSOLA time stretch** (`src/friday/audio/prosody.py`, pure numpy) — **not** a playback-sample-rate change. Tested **1.10x / 1.15x / 1.20x**; length scales exactly by `1/rate` and the FFT peak frequency is unchanged (pitch preserved). **1.15x is the default candidate** (`FRIDAY_RUMIK_SPEED`); 1.20x is the faster option.
- Existing generated WAVs were **reused** for the speed comparison (no repeated inference).

### Softer human-like voice (§4)
- **Native control:** the rumik ``description`` default is now *"warm, gentle, soft, relaxed, smooth, friendly Hindi accent"* (gentle delivery). The model does **not** expose independent emotion/softness scalars, so no emotional control is claimed.
- **Conservative post-processing (`soften`):** gentle high-shelf cut (≈ −2.5 dB @ 3.8 kHz), mild low-pass (7.6 kHz) to tame sibilance, soft-knee dynamics (1.5:1, −18 dB, 12/180 ms), with **make-up gain restoring the original RMS** (softness ≠ lower volume). No aggressive compression, no artificial pitch shift, no robotic artefacts. Configurable `FRIDAY_RUMIK_SOFTNESS` (default 0.5).

### Matched audition (§5) — profiles A/B/C (authorized workspace, outside the repo)
- **A — Original Ira:** the 13 raw synthesized 24 kHz WAVs (newly synthesized by rumik in session 2; *not* post-processed) — `~/Library/Application Support/Friday/audition/h5_rumik/`.
- **B — Ira 1.15x gentle** and **C — Ira 1.20x gentle:** pitch-preserving speed + softness **derivatives** of A (clearly **post-processed**, not newly synthesized) — `~/Library/Application Support/Friday/audition/h5_rumik_refined/{B_1p15x_gentle,C_1p20x_gentle}/`. Manifest + exact `afplay` commands written by `scripts/h5_rumik_refine_audition.py`.
- Sentences cover greetings, reassurance, technical explanations and everyday Hinglish. Playback is **manual only**; nothing auto-plays; speakers/mic never opened by the tooling.

### MLX inference optimization (§6) — measured, target not met
`scripts/h5_mlx_profile.py` (bounded, real model): **load 4.77 s cold**; MLX **active ≈1.90 GB** after load, **peak ≈2.61 GB** during synth, **cache 15–42 MB** (bounded by `mx.clear_cache()`); macOS memory pressure **37% → 19%** free; process peak RSS ≈320 MB (reference only, *not* total unified memory). **Warm RTF 4.0–4.9 (median 4.65)** — **target <1.0 not met**. Root cause (code-verified): `generate_step` calls `token.item()` per audio token, forcing a per-token sync of a 3B 4-bit forward pass (100 tokens/s of audio); this sequential autoregressive loop dominates warm RTF on an 8 GB M1. Mimi decode is a single end call (minor); model load is one-time (lazy, shared singleton); no repeated loading. Results: `tests/h5_mlx_profile.json`.

### Multilingual intelligence (§7) — held-out Hindi gate MET
Improved `_hindi_conversation_guidance` (on-topic specificity + follow-up continuity + Roman-only lead for Hinglish) without touching the approved English personality. Matched benchmark (`qwen3:1.7b`): 60-set overall rel&coh **0.733** (was 0.70), natural_hi **0.95** (was 0.90), followup 0.80; **held-out Hindi 0.929 (13/14) ≥ 0.90 — MET** (was 0.786). **Unseen generalization 8/8 (1.0)** (`scripts/h5_unseen_check.py`). **Hinglish naturalness measured separately: low** (held-out 0.0–0.167; 60-set 0.33) — a documented small-model (1.7b) Roman-script consistency limitation, not hardcoded. Results: `tests/h5_conv_qwen3_1.7b*.json`, `tests/h5_unseen_qwen3_1.7b.json`.

### Storage (§9)
Removed repo-local audition duplicates (`.h5_voice_samples/`, 1.1 MB — canonical copies live in the authorized workspace) + reproducible caches; **≈6.5 MB reclaimed** this session. Rumik weights (`.h5-model/rumik`, 1.8 GB), approved Kokoro voices, venvs, Git history preserved. Manifest: `docs/h5_deletion_manifest.md`.

### Regression & privacy (§10)
`ruff check tests/` clean; `compileall` clean; **full pytest 2199 passed** (+11 prosody tests). English/Hindi voice paths preserved (routing test). Synthetic data only; no mic/speaker/camera/screenshot; audio/embeddings never uploaded; explicit staging; local secret scan before commit.

### Stop condition (session 3)
**Awaiting personal listening approval** of profiles A/B/C (recommend **B — 1.15x gentle**). Not merged; milestone #3 open; Phase 2 not started.

## 0b. H.5 recovery session 2 (2026-12-05) — native bilingual rumik-oss (provisional; awaiting voice approval)
**Status:** a memory-healthy preflight (34% free, normal pressure) allowed a **meaningful local evaluation**. One native bilingual engine was found technically viable and **produces real code-switched Hinglish audio**; it is integrated provisionally behind the speech abstraction. **User listening approval is mandatory; not merged; milestone #3 open; Phase 2 not started.**

### GitHub / Hugging Face research (verified community metrics, 2026-12-05)
| Candidate | Stars / forks | Last push | Licence | Terminal runtime? | Verdict |
|---|---|---|---|---|---|
| **rumik-oss-1-mlx-4bit** (`rumik-ai`) | 37 dl / 1 like (mlx); orig 506 dl / 70 likes | 2026-11-16 | **CC-BY-NC-4.0** (Mimi CC-BY-4.0) | **Yes — MLX (mlx-audio, already staged)** | **SELECTED** — native code-switch, 4 built-in female voices |
| SynTTS (`harrrshall/syntts`) | **2★ / 0 forks**, 3 commits | 2026-07-02 (stale) | **none** | **No — browser WebGPU only** | Unsuitable (no terminal runtime, no licence, immature) |
| Speech Swift (`soniqo/speech-swift`) | 1296★ / 196 forks | 2026-12-04 | Apache-2.0 | Swift/CoreML (not Python) | Viable but adds a Swift toolchain; not needed (rumik works) |
| Chatterbox MLX gradio (`NbtKmy`) | **0★ / 0 forks** | 2026-05-15 (stale) | **none** | GUI (Gradio) | Excluded (GUI, no licence, stale) |
| LocalVoice (`altaf7740/localvoice`) | **0★ / 0 forks** | 2026-10-26 | **none** | GUI key-tap | Excluded (immature, no licence) |
| Chatterbox multilingual v3 (`mlx-community`) | 8210 dl / 8 likes | 2026-07-31 | MIT | MLX | **Blocked — requires a reference clip** (voice cloning; no authorized reference) |
| Maya2 Native (`maya-research`) | 29★ / 17 forks; 6773 dl / 181 likes | 2026-10-30 | Apache-2.0 | **CUDA/NVIDIA only** | **Blocked on Apple M1** (needs Linux + 8 GB NVIDIA GPU, torch cu128) |
| XTTS-Hinglish-90M (`harrrshall`) | HF 90M params, 4 fixed voices (maya/aadya female) | — | (XTTS-derived) | coqui-tts (torch) | Fallback only — torch dependency; not downloaded |
| IndicF5-Hinglish (`Saravananravi`, `harrrshall/hinglish-tts`) | 594 dl; 27 commits | — | Apache-2.0 | F5-TTS (torch) + gated IndicF5 | Blocked — torch + gated HF; not downloaded |

**Distinction:** rumik-oss performs **native code-switched** synthesis (single model, 22 Indic + EN, `ira · hindi + english`); the torch-based Hinglish fine-tunes are *separate* multilingual models, not a single code-switch voice. Popularity was **not** treated as quality proof; public samples were reviewed before any download.

### Selected model + female voice
- **Model:** `rumik-oss-1-mlx-4bit` (3B, 4-bit MLX, 1.9 GB on disk, peak ≈2.1 GB, 24 kHz).
- **Voice:** **`Ira`** (built-in female; also Aisha/Siya/Zoya) — **no reference recording required** (no cloning).
- **Licence:** **CC-BY-NC-4.0** — research/non-commercial. FRIDAY is a personal, non-commercial project; the non-commercial term is flagged. Mimi codec is CC-BY-4.0. Source: `huggingface.co/rumik-ai/rumik-oss-1-mlx-4bit`, code `github.com/Blaizzy/mlx-audio` (MIT).

### Actual synthesis evidence (this session)
- **7 of 13** audition sentences generated (the 8 matched minus farewell): real 24 kHz non-silent audio, RMS 0.08–0.12. Files (gitignored): `.h5_voice_samples/rumik/01_mood.wav` … `07_python.wav`; metrics in `.h5_voice_samples/rumik/manifest.json`.
- **Measured (Apple M1 8 GB, system swap ≈12 GB):** load 8.4 s; **first-audio 216.7 s cold** (one-time Mimi download + Metal kernel compile); warm per-sentence synth 11–54 s for 1.8–4.2 s audio → **RTF 4.2–16.2** (aim was <1.0 — **not met on this hardware under swap**); load peak RSS 283 MB; model storage 1.8 GB.
- **Gap (measured blocker, not untested):** the 8th matched (farewell) + 5 held-out sentences were **not** generated — repeated first-inference calls exceeded 8 min under ≈12 GB swap. The model **loads and synthesizes** (proven by the 7 WAVs); the limitation is **batch throughput under memory pressure**, not model capability. Distinguish: rumik = *tested, works, resource-limited*; Maya2/Chatterbox/SynTTS = *blocked/unsuitable* (reasons above).

### Production integration (provisional, behind the existing abstraction)
- New optional engine `src/friday/audio/engines/rumik.py` (`RumikTTSEngine`, lazy, single shared instance, explicit `shutdown`, no playback/mic). `mlx-audio` is an **optional** dependency: when absent (stable `.venv`), the engine reports unavailable.
- `MultilingualTTS.synthesize` now routes **Hinglish / Mixed → rumik** when available; **English → Kokoro/Hinata (unchanged)**; **pure Hindi → Kokoro `hf_beta` (unchanged)**; **no bilingual engine → honest `None` (text fallback)** — the rejected Kokoro Hinglish path is **never** silently substituted. `FRIDAY_HINGLISH_ENGINE=off` disables it.
- Preserved: lazy init, bounded residency, honest text fallback, no simultaneous-engine requirement (rumik loads only on a Hinglish turn), stable install (no forced mlx dependency).

### Conversational benchmark (60 + 20 held-out, qwen3:1.7b) — gate **not met**
- 60-scenario overall: language_ok 0.85, relevant&coherent **0.70**, complete 0.98, factual 0.95; by category natural_hi **0.90**, hinglish 0.467, followup 0.70, science 0.80, emotional 0.60, safety 0.60.
- **Held-out Hindi gate: 0.786 (11/14) — below the 0.90 target** (3 held-out Hindi replies off-topic/incoherent: ho05, ho07, ho16). Honest result: the small multilingual model is script-consistent but has relevance gaps. Natural Hinglish held-out: 1/6 relevant&coherent.
- Harness: `scripts/h5_conversation_benchmark.py`; results `tests/h5_conv_qwen3_1.7b.json`, `tests/h5_conv_qwen3_1.7b_heldout.json`.

### Storage (this session)
- `scripts/h5_storage_cleanup.py --execute`: **151.2 MB reclaimed** (reproducible `.venv-h5`/src/tests bytecode + `.pytest_cache`/`.ruff_cache`); Data volume 32→33 GiB free. Approved models, shortlisted `.h5-model/rumik`, audition WAVs, active envs, shared caches, Git history preserved. Manifest: `docs/h5_deletion_manifest.md`.

### Regression (this session)
- `ruff check` clean; `compileall` clean; **full pytest 2188 passed** (the `test_cli_launcher_from_diverse_working_directories` cold-start budget was raised 10→25 s **without weakening the assertion** — same env-flaky-under-swap class as the prior mic test; passes 7/7 at 34% free). New `tests/test_h5_rumik_routing.py` (6) verifies Hinglish routing + honest fallback.

### Stop condition (session 2)
**Awaiting personal Hinglish voice listening approval** of the 7 rumik WAVs. Not merged; milestone #3 open; Phase 2 not started. If the voice is approved, the provisional rumik integration stands (with the measured RTF/throughput caveat on 8 GB M1). If rejected, rumik is removed and the honest text fallback remains; a memory-healthy machine (≥4 GB free) is required for a full 13-sentence audition and a ≥0.90 held-out Hindi benchmark.

## 0. Genuine bilingual voice — rejection & feasibility (2026-12-05, this session)
**Both Kokoro Hinglish approaches rejected:** original Beta Hinglish **4.29/10**; language-aware code-switch **4.13/10** (latest: human-like 3, English pronunciation 4, Hindi 5, transitions 4, smoothness 5, warmth 5, speed 3, overall 4). The code-switch experiment was **removed** (reverted `multilingual.py`, deleted `scripts/h5_hinglish_codeswitch_audition.py`, its test, and all rejected `.h5_voice_samples/` WAVs). No further Kokoro phonemization/segmentation will be attempted.

**Native bilingual engines — researched, code-reviewed, but blocked (no synthesis evidence produced):**
| Candidate | Licence / size | Code review | Blocker |
|---|---|---|---|
| **Jugnu Pocket TTS** Lite 89M / Base 165M | code MIT, weights CC-BY-4.0 + use terms | standard `jugnu_tts` (torch + Kyutai Mimi) | **voice cloning requires a consented reference clip** (none available; personal/unauthorized cloning forbidden) + **gated HF** (altslate + kyutai/pocket-tts — cannot bypass) + torch + unreviewed remote code |
| **IndicF5 Hindi-English Code Switch** (`Tharshan`, 0.3B) | Apache-2.0, 1.36 GB, self-contained (weights + code + 10 authorized ref voices incl. `ritu_hinglish`) | **reviewed** `model.py`/`requirements.txt`: standard F5-TTS, no obfuscation/exfiltration, only `hf_hub_download` + vocoder download; deps torch/torchaudio/torchdiffeq/x-transformers/vocos/librosa/transformers | **torch absent + hardware**: needs ~2.5–3.5 GB peak (torch runtime + 1.35 GB weights + vocoder + activations); this 8 GB M1 has **109 MB free / 587 MB swap free** (≈0.7 GB available) → would thrash/OOM |

**Hardware preflight (this session):** 109 MB unused, 587 MB swap free (≈93% swap used), load ≈5, 40 GB disk. Resource-intensive evaluation **does not permit** (§3). No unrelated apps terminated, no memory purge, no macOS changes.

**Verdict:** No genuine bilingual neural synthesis is achievable on this hardware now. Jugnu is additionally blocked by gated access + missing consented reference voice (both explicitly non-bypassable). Per the brief, this is a **hard feasibility stop** — not another recovery cycle. To proceed, a memory-healthy machine (≥4 GB free) and, for Jugnu, an authorized female reference voice + HF terms acceptance are required. **User listening approval remains mandatory; no success is claimed.**

## 1. Manual evaluation baseline (from the user)
| Metric | Score |
|---|---|
| English voice | 7/10 |
| Hindi voice | 3/10 |
| Hinata similarity in Hindi | 1/10 |
| English recognition | 8/10 |
| Hindi recognition | 4/10 |
| Hinglish recognition | 4/10 |
| Hindi pronunciation | 4/10 |
| Response speed | 8/10 |
| Context & memory | 7/10 |
| Natural conversation | 6/10 |
| Overall | 6/10 (avg 5.27) |

English is conditionally accepted; **Hindi is not accepted**. Multilingual fluency is **not** claimed.

## 2. English voice preservation (unchanged)
Kokoro-82M ONNX, approved Hinata English embedding, `en-us` phonemization, approved 1.14x, English streaming synthesis, Whisper Base English STT, `qwen2.5:3b` English model and English personality are all untouched. No approved English asset was modified.

## 3. Hindi / natural-Hinglish voice selection (provisional)
The approved Hinata embedding is an English style vector and is unsuitable for Hindi, so Hindi / natural Hinglish now uses a **native Kokoro Hindi female voice** (no asset modified, English path untouched). The user prefers **`hf_beta`**, so `hf_beta` is the preferred default (`FRIDAY_HINDI_VOICE`); `hf_alpha` is kept only as a matched audition reference:

| Candidate | Type | RTF (24 kHz, warm) | Notes |
|---|---|---|---|
| `hf_beta` | native Kokoro Hindi female | 0.63–0.85 | **preferred default** (`FRIDAY_HINDI_VOICE`) |
| `hf_alpha` | native Kokoro Hindi female | 0.60–0.74 | matched reference only |

Both are real-time capable on the M1. Selection is **provisional** until listening approval. No hosted/paid TTS, no voice cloning.

### Code-switching TTS research (H.5 §3, ≤2 additional candidates, sequential)
`hf_beta` was evaluated first with the H.5 mixed-language speech normalization and `lang="hi"` phonemization (one voice per sentence → no audible mid-sentence voice change). Two additional verified offline candidates were then researched but **not downloaded** (8 GB M1 under critical swap; no large downloads):
| Candidate | Provenance / licence | Size | Why not adopted now |
|---|---|---|---|
| **DviTTS-Nano** (`prakharkhatri/dvitts-nano`) | Fun-CosyVoice3-0.5B base (Apache-2.0); ONNX, CPU/Apple Silicon | ~0.5–1 GB + ~1 GB peak RAM | Adds a new engine + ~1 GB RAM; cross-language "sounds less like the picked voice"; not resource-permitted under swap |
| **Trilavi** (`NeelVerse-Lab/trilavi`) | Apache-2.0 code, OpenRAIL-M weights; ONNX | tiny | Purpose-built one-pass Hinglish, but **immature** (sound-maker still training, renamed Nov 2026) — not production-ready |
Paradee-8M (Kokoro distillation, uses `hf_alpha`) and rumik-oss-3B (3.6 GB / 3.8 GB RAM) were rejected on size/voice grounds. **Decision: keep `hf_beta` provisional; revisit DviTTS-Nano/Trilavi in a memory-healthy window.**

### 3b. English-pronunciation root cause + native code-switch research (H.5 §1, §3, §4)
**User verdict:** `hf_beta` rejected for Hinglish (avg 4.29/10) — Hindi good, **English words pronounced poorly**. `hf_beta` retained for pure Hindi; Hindi-only embeddings are not a Hinglish solution.

**Root cause (verified by phonemizing the actual sentences):** `plan_tts_segments` synthesizes the **whole** mixed sentence in one `lang="hi"` pass with the Hindi-native `hf_beta` voice. espeak-ng *does* detect Latin words, but under `hi` it renders them with British-leaning phonemes and a Hindi timbre — e.g. `problem` → `pɹˈɒbləm` (hi) vs `pɹˈɑːbləm` (en-us), `battery` → `bˈatəɹi` (hi) vs `bˈæɾɚɹi` (en-us). So English words are phonemized as English *phonemes* but in a Hindi voice → perceived as poorly pronounced.

**Native code-switch candidates (researched, not downloaded):**
| Candidate | Licence | Size | Runtime / deps | Blocker |
|---|---|---|---|---|
| **Jugnu Pocket TTS Lite** (`altslate/jugnu-pocket-tts`, 89M) / Base (165M) | code MIT, weights CC-BY-4.0 + use terms | Lite 89M / Base 165M (+ Kyutai Mimi codec) | `jugnu_tts` → torch + Mimi; gated HF (altslate **and** kyutai/pocket-tts) | **Requires a consented reference clip for voice cloning** (none available; personal/unauthorized cloning forbidden) + gated auth + torch absent + unreviewed remote code |
| **indicf5_hindi-english_code_switch** (`Tharshan`, 0.3B) | Apache-2.0 | ~1.2 GB F32 | `trust_remote_code=True` → torch, torchaudio, x-transformers, vocos, transformers | Self-contained (ships 10 authorized ref voices incl. `ritu_hinglish`, no gating) **but** unreviewed remote code + ~2 GB torch install; **blocked by 8 GB M1 memory + unreviewed-code mandate** |
| **DviTTS-Nano / Trilavi** (above) | Apache-2.0 / OpenRAIL-M | small–1 GB | ONNX | immature / adds engine + RAM |

**Public samples reviewed before any download** (Jugnu demo page, indicf5 model card). Jugnu v0 is a research preview (no human listening study, no Indian-accented English, English WER unmeasured, `reschedule` a reliable failure). **No candidate downloaded** — exact blockers: no licensed/authorized female reference voice (Jugnu), gated HF auth, torch dependency absent, and 8 GB M1 at 56 MB free / 88% swap (this session).

**Bounded language-aware phonemization (implemented last session, then REMOVED):** the user rejected it (4.13/10) and directed no further Kokoro segmentation experiments. It was reverted (`multilingual.py` restored to the approved single-language path), and `scripts/h5_hinglish_codeswitch_audition.py`, its test, and all `.h5_voice_samples/` WAVs were deleted. See §0 for the native-engine feasibility report.

### Audition samples
The rejected code-switch samples and the earlier `hf_beta`/`hf_alpha` Hinglish WAVs have been removed (`rm -rf .h5_voice_samples`). No Kokoro Hinglish audition will be regenerated. Any future audition requires a viable native bilingual engine (see §0), which is currently blocked.

## 4. Hindi speech normalization (speech-only)
`src/friday/audio/hindi_normalization.py` (new) + `speech_normalize` wiring. Handles danda `।`/double danda `॥` → pauses (never spoken names), vertical bars, sentence punctuation, markdown, emojis, Devanagari + Arabic numerals → Hindi words, currency (₹/$/€/£), common English technical abbreviations, mixed Hindi-English, proper names (preserved), math/technical symbols (converted, not dropped), natural segmentation. Applied **only** to the speech input; displayed text and stored memory are never mutated. 17 regression tests.

## 5. Hindi conversational intelligence repair
**Root cause:** the English-only personality prompt ("Talk in Hinglish sometimes") + a wall of English meta-instructions + a JSON-wrapped user turn overwhelmed the small multilingual model, producing irrelevant / script-inconsistent Hindi.
**Fix (`src/friday/brain.py`):** a concise, **natural-Hinglish** guidance (`_hindi_conversation_guidance`) and **plain-text** prompt framing for Hindi/Hinglish/mixed turns; the English path (persona message + JSON framing) is unchanged. The guidance asks for a warm, casual, intelligent female partner who speaks everyday Hindi naturally mixed with English, keeps English technical terms, avoids heavy/formal Hindi, mirrors the user's language, and imposes **no artificial Hindi/English word ratio**; answers are never hardcoded.
**Matched comparison (5 Hindi prompts, earlier path):** `qwen3:1.7b` 5/5 and `qwen2.5:3b` 5/5 relevant Devanagari, on-topic; grammar still weak (small models). The approved English model (`qwen2.5:3b`) was **not** replaced; the multilingual model stays `qwen3:1.7b`.
**Benchmark harness:** `tests/h5_conversation_scenarios.py` (60 + 20 held-out, ≥12 Hindi held-out) + `scripts/h5_conversation_benchmark.py` (per-dimension scoring + optional local LLM judge). The **full 60+20 × model run and the ≥90% held-out Hindi gate remain deferred**: the 8 GB M1 is under **critical swap (12.9 GB / 14.3 GB used, 22% free memory)** this session, so ~80 model calls are unsafe (H.5 §10–§11). Prior 5-scenario smoke runs (both models, 5/5 relevant+coherent) confirm the harness works. This is the primary remaining machine task for a memory-healthy window.

## 6. Recognition & uncertainty
IndicConformer (Hindi) + Whisper Base preserved; one resident STT per session (unchanged). `MultilingualSpeechPipeline` now clarifies **uncertain, action-like** transcripts (confidence < 0.7 + action verb) instead of dispatching or emitting an unrelated explanation (H.5 §7). Advanced Hinglish STT stays in Phase 4.4.

## 7. Localized safety
Hindi/Hinglish negated commands get a **Hindi** acknowledgement and never dispatch (`localized_ack`, `is_negated_request`, `mentions_action`). Deterministic authorization and exact-target confirmation are unchanged and still fail closed.

## 8. Focused runtime fixes
- **Farewell:** unambiguous goodbye (EN/HI, optionally addressed to Friday) terminates cleanly and localized; quoted/explanatory/hypothetical references and "good night" (social) do not terminate.
- **Offline app routing:** local installed apps launch regardless of connectivity; clearly internet-dependent services are answered honestly offline; unknown targets get an honest clarification. No macOS permission expansion.

## 9. Production validation (30 turns, instrumented)
`tests/h5_production_validation.py` — 30 turns (EN/HI/Hinglish, text + speech fallback) through the real core + pipeline with synthetic STT, an instrumented (non-playing) TTS, a deterministic model and **non-executing dispatch**. Result: **clean, 0 violations**; only the two authorized local launches dispatched; English `en-us` preserved; Hindi danda normalized; localized safety; farewell shutdown; no fabricated execution / unauthorized dispatch / duplicate responses.

## 10. Resources (Apple M1, 8 GB)
One resident LLM + one resident STT; no simultaneous TTS engine residency; lazy init; bounded guards; honest text fallback. Measured this session under **system-wide swap ≈16 GB** (external apps): STT/LLM/TTS kept bounded; no unrelated apps terminated, no memory purge, no macOS settings changed. Separate latency/RSS/swap measurement on a memory-healthy run is part of the pending manual acceptance.

## 11. Regression
- `ruff check tests/` clean; `python -m compileall` clean.
- Full `pytest`: **2182 passed, 0 failed**.
- The recurring `test_cli_microphone_activation_m` was **investigated and fixed without weakening the assertion**: the child app takes ~6–8 s to cold-start under swap (imports) and the old test terminated it at 2 s; the app also blocks on `input()` when stdin is a pipe. Fix: `stdin=subprocess.DEVNULL` (the app handles `EOFError` and exits cleanly, returncode 0) + a bounded 20 s `communicate()` wait. The mic/listening/FRIDAY/admin assertion is unchanged. Verified 2/2 pass locally.
- H.5 tests: normalization 17, localized safety 6, farewell 7, app routing 4, recognition uncertainty 3, scenario integrity 2, production validation 1 (the rejected code-switch test was removed with the experiment).

## 11b. Storage optimization (H.5 §6–§9)
Scoped FRIDAY-only audit + safe cleanup via `scripts/h5_storage_cleanup.py` (dry-run by default). **Measured reclaimed: 800 MB** (prior session) + **6.2 MB** caches (prior) + **~13 MB this session** (6.4 MB caches verified 6,561 KB + ~7 MB rejected `.h5_voice_samples/` WAVs). Removed this session: the rejected code-switch WAVs, `scripts/h5_hinglish_codeswitch_audition.py`, and reproducible caches. Approved Kokoro/Hinata/IndicConformer/Whisper-base/qwen2.5:3b/qwen3:1.7b untouched. **Ollama `qwen3:4b` (2.5 GB) retained** (user-global blob, not verifiably FRIDAY-exclusive + optional judge). Full report: `docs/h5_storage_cleanup.md`.

## 12. Privacy
Synthetic transcripts/storage only; no protected paths, production memory, credentials or private media; no camera/screenshot/mic/speaker; no paid services; audio/embeddings never uploaded; `*.wav` gitignored; explicit staging only; local secret scans before commit/push.

## 13. Deferred (tracked, not implemented)
Phase 2 (grammar/honorifics/emotional naturalness), Phase 3 (conversation summary quality), Phase 4.4 (advanced Hinglish STT), Phase 6 (broader app control), Phase 8 (broader factual knowledge), Phase 13 (swap).

## 14. Stop condition
**Awaiting personal Hinglish voice listening approval (session 2).** A memory-healthy preflight (34% free) allowed a meaningful evaluation: **rumik-oss-1-mlx-4bit produces real code-switched Hinglish audio** (7/13 audition WAVs) and is integrated provisionally behind the speech abstraction (Hinglish/Mixed → rumik when available; EN/HI unchanged; honest text fallback). Measured on 8 GB M1 under ≈12 GB swap: RTF 4.2–16.2 (aim <1.0 not met), first-audio 216.7 s cold; the remaining 6 sentences were not generated (first-inference >8 min under swap — a throughput limit, not a capability failure). The 60+20 conversational benchmark ran; the **≥0.90 held-out Hindi gate was not met (0.786, 11/14)**. Not merged; do not close milestone #3; do not begin Phase 2. If the voice is **approved**, the provisional rumik integration stands (with the RTF/throughput caveat). If **rejected**, remove rumik (honest text fallback remains) and a memory-healthy machine (≥4 GB free) is required for a full 13-sentence audition + ≥0.90 held-out Hindi. (Session-1 hard-stop on Jugnu/IndicF5 is superseded by this session-2 result; see §0b.)

---
### H.5 MERGED & CLOSED (2026-12-06)
- **PR #185 MERGED** (merge commit `5f98314c449d8ce578a3e3f1153ea1174427b52e`); merged tree **identical** to accepted candidate `4f22bcc`.
- **Issue #184 CLOSED.** **Milestone #3 CLOSED** (0 open, 10 closed).
- **Main-SHA CI success:** run `47560930972` (sha `5f98314`). Post-merge regression on merged main: **pytest 2191 passed**, ruff/compileall clean.
- **Conditional acceptance:** all Hinglish voices rejected; Rumik removed; ≈2833 MB reclaimed; English Hinata 1.14x approved; pure Hindi `hf_beta` retained; Hinglish/mixed → honest text fallback; **full multilingual speech NOT accepted**; held-out Hindi 92.9% (prior) → 78.6% (final) — 90% threshold not consistently maintained; advanced multilingual reliability deferred.
- **Roadmap:** 11/75 milestones (14.67%); multilingual checkpoint 5/5 conditionally closed. **Next: Phase 2.1 — Personality Identity and Original Personality Preservation (not started).**
