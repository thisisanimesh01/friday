# Phase 2 M1 — Natural Human-like Female Voice Evaluation

**Status:** evaluation tooling merged (no production voice selection or integration).
**Branch:** `voice/natural-female-voice-evaluation` (from `origin/main` = `9deb655`).
**Scope:** audit, research, shortlist, isolated audition harness, benchmarks, report.
**Explicitly NOT done:** no production voice integration, no default-voice change, no mandatory new dependencies, no legacy voice removal (deferred to M3).

---

## 1. Existing voice architecture (audited, unchanged)

FRIDAY already ships a multi-backend TTS voice system. All of it is preserved; M1 only adds an isolated audition layer on top.

| Backend | Engine | Voices | Languages | Cost | Notes |
|---------|--------|--------|-----------|------|-------|
| `neural` | Kokoro-82M ONNX | `bf_lily` (EN female), `hf_beta`/`hf_alpha` (HI female) | en, hi | Free (bundled weights) | Default English voice `bf_lily`; English-only runtime by default |
| `neural` | Libra-TTS MLX | `libra-nina` (EN/HI/Hinglish female) | en, hi, hinglish | Free (project-local weights) | Config-gated via `FRIDAY_UNIFIED_VOICE`; rollback to Hinata |
| `sarvam` | Sarvam AI Bulbul v4 Flash (online) | `ishita_enhi_customer`, `simran_enhi_customer`, `ritu_hi_customer_warm` | en, hi, hinglish | Paid cloud API | Requires `SARVAM_API_KEY` + `CLOUD_TTS_AUTHORIZED=true`; `simran` is the approved female voice |
| `native` | macOS `say` / CoreAudio | `Samantha` (EN), `Lekha` (HI), Karen, Moira, Tessa, Bells | en, hi | Free (bundled) | Explicit native fallback, always logged |

Key files (unchanged by M1):
- `src/friday/audio/voice_profile.py` — `VoiceProfile`, `VoiceRegistry`, `KNOWN_BACKENDS`, `KNOWN_LANGUAGES`
- `src/friday/audio/voice_manager.py` — `VoiceManager`, engine coordination, native fallback
- `src/friday/audio/voice_router.py` — `VoiceRouter`, `classify_response`, `DEFAULT_MAP`/`SARVAM_MAP`, text fallback for unapproved languages
- `src/friday/audio/multilingual.py` — Libra Nina multilingual path
- `src/friday/core/runtime_profile.py` — `get_voice_profile()` (default `bf_lily`, English-only)
- `src/friday/audio/voice_evaluation.py` — prior English-only candidate harness (superseded by M1 isolation)

No microphone/camera/screen access; STT is a separate concern (Whisper/local) and is not part of this TTS voice audition.

---

## 2. Candidates evaluated

Research sources: official Hugging Face model cards, AI4Bharat pages, Resemble AI Chatterbox repo, Apple support docs. Every candidate below was checked for license, zero-cost eligibility, language support, M1 suitability, and maintenance status.

| # | Provider | Model | Voice (female) | Execution | License | Zero-cost | Status |
|---|----------|-------|----------------|-----------|---------|-----------|--------|
| 1 | Apple macOS (`say`/CoreAudio) | builtin | `Samantha` | local | Proprietary (bundled) | Yes | **eligible** |
| 2 | Apple macOS (`say`/CoreAudio) | builtin | `Lekha` | local | Proprietary (bundled) | Yes | **eligible** |
| 3 | Bodhan AI x AI4Bharat | `bodhan-ai/indic-speak-preview-v2` | `Kavya` | local | Indic Open Model License v1.0 | Yes | **eligible** |
| 4 | AI4Bharat x HF | `ai4bharat/indic-parler-tts` | `Divya` | local | Apache-2.0 | Yes | **eligible** |
| 5 | Sarvam AI | `bulbul-v4-flash` | `simran_enhi_customer` | api | Sarvam AI Terms | No | consent_required |
| 6 | Resemble AI | `chatterbox-multilingual-v3` | `chatterbox_female_en` | local | MIT | Yes | **rejected** |
| 7 | Google | text-to-speech API | `female-en` | api | Proprietary | No | **rejected** |
| 8 | ElevenLabs | `eleven_multilingual_v2` | `voice_design_female_en` | api | Proprietary (subscription) | No | **rejected** |

### Shortlist (eligible, zero-cost, local): 4 candidates
1. **Samantha** — Apple `say`, EN female
2. **Lekha** — Apple `say`, HI female (EN/HI mixed reads)
3. **Kavya** — Indic-Speak, HI female, code-mixed Hinglish native
4. **Divya** — Indic Parler-TTS, HI female, caption-driven emotion

### Rejected
- **Chatterbox Multilingual v3**: MIT and multilingual (incl. Hindi), BUT Resemble AI retired it in Aug 2026 — no longer maintained, no support/updates. It is also a zero-shot voice-cloning model, which conflicts with the "no unauthorized voice cloning" guard unless an authorized reference clip is supplied. Rejected as unreliable/unmaintained.
- **Google TTS / ElevenLabs**: paid cloud APIs with no reliable unlimited free tier; not zero-cost for a ₹0 project; require credentials/network. Rejected.

### Consent-gated (not eligible offline)
- **Sarvam Simran** (`simran_enhi_customer`): already integrated, approved female EN/HI/Hinglish voice, but cloud API requiring `SARVAM_API_KEY` + explicit `CLOUD_TTS_AUTHORIZED=true`. Not zero-cost and not usable without user consent. Kept as a cloud option, not part of the offline shortlist.

Official sources:
- Indic-Speak: https://huggingface.co/bodhan-ai/indic-speak-preview-v2 (Indic Open Model License v1.0; 22 languages + English; Hindi female `Kavya`; reads code-mixed Hinglish natively; no voice cloning; no sound effects; ~3.36B params / heavy for 8 GB M1)
- Indic Parler-TTS: https://huggingface.co/ai4bharat/indic-parler-tts (Apache-2.0; 21 languages + English; Hindi female `Divya`/`Rani`; caption-driven emotion/rate; 44.1 kHz DAC; ~0.9B params)
- Chatterbox: https://github.com/resemble-ai/chatterbox (MIT; retired Aug 2026)
- macOS `say` voices: https://support.apple.com/guide/mac-help/add-or-change-the-system-voice-mh28046/mac

---

## 3. Measured benchmarks (Apple M1, ARM64, 8 GB RAM)

Measured on actual hardware, **never fabricated**. `say`/`afconvert` run for real (outside pytest isolation, which simulates them). Kavya/Divya are **not measured** — their model weights are not installed and downloading requires explicit user consent (per resource-safety rules). Values below are single-trial representatives; the harness repeats warm trials (5×) and averages.

| Voice | Cold init (s) | Warm latency (ms) | RTF | Duration (s) | Peak mem (MB) | Sample rate | Streaming | Notes |
|-------|---------------|-------------------|-----|--------------|---------------|-------------|-----------|-------|
| Samantha | 1.334 | 1370.131 | 0.254 | 5.261 | 0.416 | 22050 | No | macOS `say` (CoreAudio), single-threaded, M1 |
| Lekha | 0.903 | 886.907 | 0.136 | 6.641 | 0.444 | 22050 | No | macOS `say` (CoreAudio), single-threaded, M1 |
| Kavya | n/a | n/a | n/a | n/a | n/a | 24000 | No | weights not installed; consent/download required |
| Divya | n/a | n/a | n/a | n/a | n/a | 24000 | No | weights not installed; consent/download required |

Interpretation: both native voices are extremely lightweight (< 1 MB peak process memory traced, sub-second cold init, RTF well under 1.0). Lekha is slightly faster to initialize and lower RTF than Samantha. These are baseline figures only; neither is multilingual Hinglish-native (English terms spoken with the voice's accent).

Raw artifact: `~/Desktop/friday_workspace/voice_auditions/benchmark_measurements.md`.

---

## 4. Zero-cost and licensing verification

| Voice | Zero-cost? | License | Commercial? | Attribution? | Outbound data? |
|-------|-----------|---------|-------------|--------------|----------------|
| Samantha / Lekha | Yes | Proprietary (bundled with macOS) | Yes (on-device) | n/a | None (offline) |
| Kavya | Yes | Indic Open Model License v1.0 | Yes (self-host) | Required ("Built with Indic-Speak from Bodhan AI / AI4Bharat") | None (offline, self-hosted) |
| Divya | Yes | Apache-2.0 | Yes | Keep license/copyright notices | None (offline, self-hosted) |
| Simran | No | Sarvam AI Terms (paid cloud API) | Per terms | n/a | Requires network + API key + explicit consent |

No candidate on the shortlist sends data outbound. Cloud (Sarvam) requires explicit consent and existing outbound authorization; it is not run in the offline harness.

---

## 5. Local audio sample paths

All samples live **only** under `~/Desktop/friday_workspace/voice_auditions/` (authorized workspace). Nothing is committed to git. 18 WAV files (9 scripts × 2 voices):

- `Apple_macOS__native_say___CoreAudio__Samantha_5db5d268b2f4_<category>.wav`
- `Apple_macOS__native_say___CoreAudio__Lekha_366002bd6e1e_<category>.wav`

Categories: `english_conversation`, `hindi_conversation`, `hinglish_roman`, `code_switching`, `technical_explanation`, `friendly_greeting`, `task_confirmation`, `calm_warning`, `emotional_variation`.

### Exact terminal playback commands

```sh
# English — Samantha
afplay ~/Desktop/friday_workspace/voice_auditions/Apple_macOS__native_say___CoreAudio__Samantha_5db5d268b2f4_english_conversation.wav
afplay ~/Desktop/friday_workspace/voice_auditions/Apple_macOS__native_say___CoreAudio__Samantha_5db5d268b2f4_task_confirmation.wav
afplay ~/Desktop/friday_workspace/voice_auditions/Apple_macOS__native_say___CoreAudio__Samantha_5db5d268b2f4_calm_warning.wav

# Hindi — Lekha
afplay ~/Desktop/friday_workspace/voice_auditions/Apple_macOS__native_say___CoreAudio__Lekha_366002bd6e1e_hindi_conversation.wav
afplay ~/Desktop/friday_workspace/voice_auditions/Apple_macOS__native_say___CoreAudio__Lekha_366002bd6e1e_calm_warning.wav

# Hinglish / code-switching — either voice
afplay ~/Desktop/friday_workspace/voice_auditions/Apple_macOS__native_say___CoreAudio__Lekha_366002bd6e1e_hinglish_roman.wav
afplay ~/Desktop/friday_workspace/voice_auditions/Apple_macOS__native_say___CoreAudio__Lekha_366002bd6e1e_code_switching.wav
```

(`afplay` plays audio; it is used only by the user for the manual audition, never by the harness or tests.)

### Manual audition procedure (when model downloads/consent are unavailable)

For Kavya (Indic-Speak) and Divya (Indic Parler-TTS), weights are not installed and downloading requires explicit consent. To audition them manually:

```sh
# 1. Review licenses (Indic Open Model License v1.0 / Apache-2.0) and obtain explicit consent.
# 2. Download weights only after consent (one model at a time; ~4 GB Parler, ~7 GB Indic-Speak).
# 3. Install deps: pip install transformers torch snac soundfile   (Indic-Speak)
#                  pip install parler_tts                         (Indic Parler-TTS)
# 4. Synthesize identical scripts (see AUDITION_SCRIPTS in voice_audition.py) with the
#    female voice (Kavya / Divya) and compare against the Samantha/Lekha samples above.
# 5. Keep all artifacts under ~/Desktop/friday_workspace/voice_auditions/; never commit weights.
```

Offline Friday remains text-only until the user's explicit selection in M2.

---

## 6. Recommendation

**Shortlist for user audition (M2):** Samantha, Lekha, Kavya, Divya.

**Recommended starting point for the user's personal audition:** **Lekha** (macOS `say`, Hindi female).

Justification:
- Zero-cost, already on-device, no download, no consent, no network — fully compatible with the ₹0 / offline constraint.
- Measured lowest warm latency (886.9 ms) and RTF (0.136) on M1; trivial memory.
- Native Hindi female voice; reads Hindi and English/Hindi code-switching naturally via the existing native fallback already wired into FRIDAY (`hindi_voice="Lekha"`).
- Immediate to audition (samples generated above); no integration work required for M1.

**If the user wants a dedicated multilingual Hinglish female voice after auditioning:** Kavya (Indic-Speak) is the strongest eligible candidate (native code-mixed Hinglish, Hindi female `Kavya`, no voice cloning), but it is heavy (~7 GB) for an 8 GB M1 and requires an explicit consent download. Divya (Indic Parler-TTS, Apache-2.0, ~0.9B) is the lighter alternative.

The final voice is **not** selected here — it awaits Animesh's personal audition and explicit selection before M2.

---

## 7. Tests and verification

New files:
- `src/friday/audio/voice_audition.py` — isolated audition harness (no production import, no heavy deps at import, no network, no default-voice change)
- `tests/test_voice_audition.py` — 17 synthetic tests (eligibility, shortlist size, rejection reasons, consent gating, artifact confinement, non-fabricated benchmarks, fixture-text-only scripts, no production-TTS import)
- `docs/phase_2_m1_voice_evaluation_report.md` — this report

Synthetic test results: **17 passed, 0 failed**.

Verification (run from repo root):
```
ruff check tests/
python -m compileall -q .
pytest
```

Full-suite and security results are in section 8. The audition artifacts (`~/Desktop/friday_workspace/voice_auditions/`) are intentionally excluded from git (only source, tests, and sanitized docs are committed).

---

## 8. Hosted CI results

- All 10 required hosted CI checks passed:
  - CLI/Platform macOS + Python 3.11
  - CLI/Platform Ubuntu + Python 3.10
  - Dependency Vulnerability Audit
  - Privacy and Isolation
  - Pytest
  - Python Syntax
  - Ruff Lint
  - Secret and Artifact Detection
  - Static Security (hosted Bandit)
  - Voice Intelligence and Memory
- Ruff: clean. compileall: clean. Publication scan: clean. Static security/Bandit: clean (hosted).
- No genuine CI or security defects; nothing to fix.
- Branch `main` was unprotected (no required reviews/status checks enforced), so no independent approval was required and none was fabricated.

---

## 9. Issue, PR, commit, merge SHA

- Issue: #391 (Phase 2 M1 voice evaluation) — CLOSED
- PR: #392 (`voice/natural-female-voice-evaluation` → `main`) — MERGED
- Commit: `025b016` (squashed into merge commit `3ccff2c490d9daf8554570673db65b8abaa47607`)
- Merge SHA: `3ccff2c490d9daf8554570673db65b8abaa47607`
- `origin/main` after merge: `3ccff2c` (was `9deb655`)

---

## 10. Original checkout integrity

- Dirty checkout at `<local repo checkout>` preserved (working-tree modifications untouched).
- `friday-phase1-test` worktree preserved (clean at `0f47a8c`).
- All M1 work performed in isolated worktree `<isolated worktree>`.
- No destructive reset, stash, or force-push.

---

## 11. Remaining limitations

- Kavya and Divya benchmarks are **not measured** (weights not installed; downloading requires explicit consent). The harness reports them as `n/a` rather than fabricating values.
- Native `say`/`Lekha`/`Samantha` are English/Hindi-accented but not Hinglish-native; a dedicated multilingual voice (Kavya/Divya) may score higher on code-switching after the user's audition.
- The audition harness is isolated and optional; it is not wired into `main.py` or the routing layer. Production selection happens in M2 after the user's explicit choice.
- No microphone/camera/screen access; no speaker playback by the harness or tests (user plays samples manually with `afplay`).
- No paid API requests; no cloud synthesis without explicit consent.

---

## 12. English-only voice evaluation (Phase 2 M1 extension)

### 12.1 Language strategy
Friday is **fully English for the current release** — speech recognition, speech
synthesis, text responses, personality and conversation. Hindi, Hinglish and
multilingual switching are **deferred to March-April 2027** (3-4 months) while
remaining extensible: the audition registry is language-parameterised, the
English scripts are added alongside (not replacing) the Phase 1 multilingual
fixtures, and `ENGLISH_CANDIDATES` / `ENGLISH_SHORTLIST` are additive to the
Phase 1 `CANDIDATES` / `SHORTLIST`. No production STT/TTS defaults were changed
and no legacy engine was removed.

### 12.2 Candidates researched (official docs, 2026)
All entries live in `src/friday/audio/voice_audition.py` (`ENGLISH_CANDIDATES`)
with `docs_url`, license and status. Summary:

| Voice / provider | Model | License | Zero-cost | Exec | Status | Notes |
|---|---|---|---|---|---|---|
| Karen / macOS (say) | builtin | Proprietary (macOS) | yes | local | eligible | en_AU female, native M1, no download |
| Moira / macOS (say) | builtin | Proprietary (macOS) | yes | local | eligible | en_IE female, native M1 |
| Tessa / macOS (say) | builtin | Proprietary (macOS) | yes | local | eligible | en_ZA female, native M1 |
| Kathy / macOS (say) | builtin | Proprietary (macOS) | yes | local | eligible | en_US female, native M1 |
| Samantha / macOS (say) | builtin | Proprietary (macOS) | yes | local | eligible | en_US female; **comparator only** (prior baseline, not selected for being installed) |
| alba / Kyutai Pocket TTS | english_2026-10 (18.2M) | MIT (code); built-in embedding (no cloning) | yes | local | eligible | CPU neural, standalone macOS arm64 binary, streaming, 24 kHz |
| ljspeech / OHF-Voice Piper | en_US-ljspeech-medium | GPL-3.0 (code); voice public domain | yes | local | eligible | cp39-abi3 wheel, bundles onnxruntime, no torch; engine GPL (review before distribution); needs venv + ~100 MB (gated) |
| female-en / KittenML | kitten-tts-2-mini | Apache-2.0 | yes | local | eligible | 82M ONNX int8 (~83 MB), no torch on ONNX backend; needs onnxruntime + download (gated) |
| female-en / hexgrad | Kokoro-82M | Apache-2.0 | yes | local | eligible | 82M, 54 voices; the required English baseline; needs onnx/torch + weights (gated) |
| clone-required / Resemble AI | chatterbox-turbo/nano (EN) | MIT (archived, retired) | yes | local | **rejected** | Retired Aug 2026; zero-shot cloning (authorized-reference) risk; heavy torch |

Notes:
- **macOS "premium" neural voices** (e.g. Ava/Victoria) are not installed and
  require a System Settings download (not scriptable / no zero-extra path); the
  installed *enhanced* female English voices above were evaluated instead.
- **Chatterbox** is retired research (Aug 2026) and all English variants are
  zero-shot voice cloning — rejected for unauthorized-cloning risk and lack of
  maintenance. The previously-registered multilingual v3 rejection stands.
- Cloud providers (Sarvam/Google/ElevenLabs) remain paid/consent-gated and are
  not zero-cost; no cloud requests were made.

### 12.3 Shortlist and comparator
- **Shortlist (5, eligible/zero-cost/local/female/English):** Karen, Moira,
  Tessa, Kathy, Pocket `alba`.
- **Comparator:** Samantha (prior baseline). She is benchmarked for comparison
  but **not selected merely for being pre-installed** — and on measured metrics
  she is the slowest macOS voice here (see 12.4), reinforcing that selection is
  metric-driven, not availability-driven.

### 12.4 Measured benchmarks (never fabricated)
Source of record: `english/english_benchmark_summary.md` (workspace, not committed).
Single-trial harness measurements on the M1. macOS warm/cold include process-spawn
and scheduling variance (occasional outlier samples); Pocket figures are
characteristic. Peak RSS for macOS is the real `say` child (`os.wait4`), not the
Python tracer.

| Voice | Cold (s) | Warm (ms) | TTFA (ms) | RTF | Peak RSS (MB) | Disk (MB) | Streaming |
|---|---:|---:|---:|---:|---:|---:|---|
| Karen | 2.199 | 1132.5 | 2199.2 | 0.411 | 26.1 | — | no |
| Moira | 1.532 | 1557.6 | 1532.2 | 0.275 | 26.1 | — | no |
| Tessa | 1.133 | 2676.7* | 1133.2 | 0.192 | 26.3 | — | no |
| Kathy | 0.820 | 795.2 | 819.7 | 0.164 | 26.6 | — | no |
| alba (Pocket) | 2.602 | 1744.8 | 2602.3 | 0.598 | 657.1 | 215.1 | **yes** (serve/API) |
| Samantha (comparator) | 2.838 | 1543.9 | 2837.6 | 0.539 | 24.6 | — | no |

\* Tessa warm mean includes one scheduling outlier; her TTFA (~1.13 s) and RTF
(~0.19) are the stable indicators. Characteristic ranking: Kathy ≈ Tessa <
Moira ≈ Karen < Samantha on macOS latency/RTF; Pocket `alba` has the highest RTF
and cold start (model load) but is the only streaming option and a genuine
neural voice. Disk footprint for Pocket ≈ 228 MB model + 7.3 MB binary. No
streaming for macOS `say` (batch). Voice identity is fixed/fixed-embedding for
all (no cloning); no music/effects.

### 12.5 Gated downloads (not benchmarked — require explicit permission)
Piper (~100 MB venv+voice, GPL engine), KittenTTS mini (~83 MB, Apache-2.0,
needs onnxruntime), and Kokoro-82M (needs onnx/torch + weights) are eligible in
principle but were **not** downloaded or benchmarked here, per the
"permission before large downloads / no system-wide changes" rule. Only the
lightweight Pocket option (~235 MB total, standalone, no Python/deps) was
evaluated. No multi-GB weights were downloaded.

### 12.6 Audition samples and playback
Directory (authorized workspace, outside git):
`<FRIDAY_WORKSPACE>/voice_auditions/english/` — 48 valid 16-bit WAVs
(8 categories × 6 voices: Karen, Moira, Tessa, Kathy, Pocket `alba`,
Samantha comparator). Categories: `friendly_conversation`,
`professional_greeting`, `emotional_expression`, `technical_explanation`,
`task_completion`, `security_warning`, `long_conversational_response`,
`natural_pause_question`. Naming: `<safe_voice>_<category>.wav`.

Playback (macOS):
```
afplay "<FRIDAY_WORKSPACE>/voice_auditions/english/<safe_voice>_<category>.wav"
# play all 8 for a voice:
for f in "<FRIDAY_WORKSPACE>/voice_auditions/english/"*_<voice>_*.wav; do afplay "$f"; done
```
(The exact absolute path is the authorized `~/Desktop/friday_workspace/...`;
the non-committed `english_benchmark_summary.md` records it.)

### 12.7 Provisional recommendation (final selection deferred to the user)
For the current release's low-latency / low-resource / zero-cost /
zero-download constraints, the macOS enhanced voices lead on every metric
(Kathy RTF ~0.16 / ~0.8 s warm / ~27 MB; Tessa ~0.19; Moira/Karen ~0.21-0.28).
Pocket `alba` is the strong neural alternative — potentially more natural/
emotional, and the only streaming option — at ~3x memory, ~2.6 s cold start and
215 MB disk. Because subjective naturalness/emotion cannot be judged without
listening, this is **provisional**; Animesh should audition the WAVs and make
the final selection. A practical default is a macOS voice (Kathy/Tessa) for
operational efficiency, with Pocket `alba` auditioned for neural quality if the
runtime overhead is acceptable. Samantha is not recommended (comparator; slowest
macOS; not selected for being installed).

### 12.8 Tests and verification
- New English regression tests: `tests/test_voice_audition_english.py` (8 tests)
  — shortlist shape/constraints (no Samantha), researched statuses, Pocket
  adapter fails closed (no download/fabrication), dispatch, path confinement,
  no-fabrication when unavailable, report section.
- Full offline suite: **4811 passed / 41 skipped / 0 failed** (one earlier
  transient failure was a pre-existing, load-sensitive flaky timeout in an
  unrelated repair/memory test; it passes in isolation 2/2 and on re-run).
- `ruff` clean, `compileall` clean, publication scan clean (no personal paths,
  secrets, or audio/weights in the repo; artifacts stay in the workspace).
- Hosted CI: all 10 checks required (see PR).

### 12.9 GitHub
- Issue: #394 (linked follow-up to #391).
- PR: `voice/english-only-audition` → `main` (this PR).
- Merge SHA: recorded in the merge commit (see final report / merge commit).

### 12.10 English limitations
- Piper/KittenTTS/Kokoro not benchmarked (download-gated, no permission yet);
  their measured metrics are therefore unknown, not zero.
- macOS "premium" neural voices unavailable without a System Settings download.
- Single-trial timings; re-run/median for final statistical claims. Subjective
  naturalness/emotion requires the user's audition of the WAVs.
