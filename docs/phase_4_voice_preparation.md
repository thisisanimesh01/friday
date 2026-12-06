# FRIDAY — Pre-Phase 4 Voice Preparation & Roadmap Reconciliation

**Checkpoint date:** 2026-12-07
**Baseline:** `main` `5a5857e` — 2726 passing tests, Phase 3 complete (5/5), 20/75 milestones (26.67%)
**Scope of this checkpoint:** documentation, roadmap reconciliation and design only.
**Explicitly NOT done here:** no Phase 4 implementation, no model downloads, no service
purchases, no production-voice replacement, no new runtime capability. The approved
production voice (Kokoro/Hinata, `en-us`, 1.14x, `hf_beta` Hindi) is untouched.

This checkpoint does **not** count toward the 75 feature milestones.

---

## 1. Reconciled roadmap and proposed Phase 4 scope

### 1.1 The "75 milestones" accounting is a counter, not an enumerated plan

The total `75` is **never defined as a phase→count table** anywhere in the repository. It
exists only as a running `N/75` progress counter in status lines (`ROADMAP.md`,
`PROJECT_STATUS.md`, `TASKS.md`, `AGENT_HANDOFF.md`, `EXECUTION_STATE.json`). No master
roadmap file enumerates all 75. The evidenced prefix is:

| Milestone closed | Counter | Evidence |
|---|---|---|
| H.5 multilingual checkpoint | 11/75 (14.67%) | `ROADMAP.md:99` |
| Phase 2.1 → 2.5 | 11 → 15/75 (20%) | `ROADMAP.md:117,135,147,174,206` |
| Phase 3.1 → 3.5 | 16 → 20/75 (26.67%) | `PROJECT_STATUS.md:191,206,217,227` |

Because Phase 2 = milestones 11–15 and Phase 3 = 16–20, **milestones 1–10 = Phase 1 +
the H.1–H.5 multilingual checkpoint**, and Phases 4–13 hold the remaining 55. The exact
per-phase split of the remaining 55 is **not recoverable from the repo** and is not
invented here. The 20/75 prefix is preserved unchanged by this checkpoint.

### 1.2 Legacy Phase 4–7 recovery (documentation audit)

The current `ROADMAP.md` has **no Phase 4–7 entries** (it uses Phase 1/2/3/8 + H.1–H.5;
stated at `ROADMAP.md:272`). A *legacy* numbering exists across older docs. Recovered and
classified:

| Legacy phase (original master) | Legacy status | Current equivalent | Classification |
|---|---|---|---|
| **Phase 4** — Voice output / TTS (4.1–4.5) | Passed (`full-system-audit.md:45-49`; `voice-system-audit.md:16-20`) | **no current entry** | **completed but missing from accounting** |
| **Phase 5** — Personality (5.1) + memory (5.2–5.4) | Passed (`full-system-audit.md:50`; `CHANGELOG.md:347-377`) | personality → current **Phase 2**; memory → current **Phase 3** | **completed (renumbered); memory superseded by Phase 3** |
| **Phase 6** — macOS system control (6.1–6.5 + 6.2.1) | Verified (`phase_6_audit.md:10-17`) | **no current entry** | **completed but missing from accounting** |
| **Phase 7** — Vision & screen awareness (7.1–7.5) | 100/100 (`vision_privacy_redaction.md:5-12,73`) | **no current entry** | **completed but missing from accounting** |
| **Phase 8** — Network / online intelligence (8.1–8.7) | COMPLETE (`phase_8_final_audit.md:225`) | current **Phase 8** = "Advanced Factual Verification" (not started) | **completed legacy; number reused for a different phase** |
| Phase 9 — Developer workspace (9.1–9.7) | 751/751 (`PHASE_9_7_AUDIT.md:7`) | no current entry | **completed but missing from accounting** |
| Phase 10 — Proactive intelligence (10.1–10.6) | 1170/1170 (`PHASE_10_6_AUDIT.md:7`) | no current entry | **completed but missing from accounting** |
| Legacy Phase 3 — Voice **input** (3.1–3.4) | Passed/Partial (`full-system-audit.md:41-44`) | current **Phase 3** = Advanced Memory | **superseded / conflicting number** |

**Explicit conflict resolutions**

1. Legacy Phase 3 = voice input vs current Phase 3 = Advanced Memory — same number, different scope.
2. Legacy Phase 5 = personality vs current Phase 2 = personality.
3. Legacy Phase 4 = voice output/TTS — completed, but has **no current equivalent**.
4. Legacy Phase 8 = Network (complete) vs current Phase 8 = Advanced Factual Verification (not started).

**Capabilities implemented but absent from the 75-accounting:** legacy voice output
(Phase 4), macOS control (Phase 6), vision (Phase 7), workspace (Phase 9), proactive
Phase 10. These are all implemented and tested; they are simply not represented in the
current counter. **No renumbering is performed here** — the mapping is recorded for
future reconciliation only.

### 1.3 Proposed Phase 4 — Voice & Speech Intelligence (PROPOSED, not started)

The legacy "Phase 4 = voice output" is **complete**. The proposed Phase 4 is a *new*,
forward-looking phase that closes the remaining voice/speech gaps (Hinglish speech,
pronunciation, a replaceable voice architecture, and a future human voice). It is
**proposed only** and is **not counted** in the 75 until authorized and merged.

| ID | Proposed milestone | Depends on | Notes |
|---|---|---|---|
| 4.1 | Voice abstraction hardening (replaceable profiles) | — | Separate TTS backend / voice identity / language / pronunciation / speed / emotion in config; backward compatible. |
| 4.2 | Voice routing consolidation | 4.1 | One voice per response; EN→Hinata, HI/Hinglish→selected profile; no intra-sentence switching; no extra language-model calls. |
| 4.3 | Hindi/Hinglish voice selection & listening approval | 4.1 | Evaluate shortlisted local models with real listening evidence; user approval gate. |
| 4.4 | Advanced Hinglish STT (deferred from H.4) | — | Code-switch recognition beyond experimental levels (currently `TASKS.md:22`). |
| 4.5 | Custom human-voice integration path | 4.1 | Config-driven custom embeddings / reference audio / fine-tuned weights; consent + withdrawal + removal. |
| 4.6 | Voice safety, privacy & rollback verification | 4.1–4.5 | Private assets outside GitHub; safe rollback to approved voices; fail-closed. |

**Guardrails carried into Phase 4:** preserve approved English (Kokoro/Hinata, `en-us`,
1.14x), pure Hindi (`hf_beta`), `qwen2.5:3b`/`qwen3:1.7b`, memory, authorization,
privacy, terminal UI, stable install; synthetic data only; explicit staging; no direct
main push; no auto-merge.

---

## 2. Existing voice architecture audit

### 2.1 Module map (all under `src/friday/audio/`)

| File | Responsibility |
|---|---|
| `voice_profile.py` | `VoiceProfile` (frozen dataclass) + `VoiceRegistry`; default profiles `hinata`, `friday-gentle` (alias), `friday-standard`. |
| `voice_manager.py` | `VoiceManager` — engine selection, explicit native fallback, `VoiceSystemStatus`, `speak()`. |
| `tts.py` | `TTSEngine` facade; text sanitisation; `speak`, `synthesize_multilingual`, `speak_multilingual`, streaming hooks; shared singletons. |
| `engines/neural.py` | `NeuralTTSEngine` — Kokoro-82M ONNX + Hinata style vector; `synthesize(lang=…)`, playback, barge-in. |
| `engines/native.py` | `NativeTTSEngine` — macOS `say` emergency fallback. |
| `multilingual.py` | Language-aware TTS: `MultilingualTTS`, `speech_normalize`, `plan_tts_segments`, Hinglish honest text fallback. |
| `voice_reference.py` | `VoiceReferenceValidator` — 16-bit PCM WAV bounds, RMS/peak/clipping, private non-tracked dir. |
| `hindi_normalization.py` | Speech-only Devanagari normalisation (danda, numerals, currency, markdown, emoji). |
| `streaming_tts.py`, `speech_segmenter.py` | Sentence-level streaming + synchronised reveal. |
| `config.py` | `AudioConfig` (16 kHz mono PCM16). |

### 2.2 Current behaviour (verified)

- **Default voice:** `hinata` (Kokoro-82M ONNX, `hinata_voice.npy` style vector),
  `en-us`, speed **1.14x** (`engines/neural.py:80`, `voice_profile.py:52`).
- **Fallback:** native macOS `say` only when explicitly configured or weights missing;
  never silent (`voice_manager.py:107-117`).
- **Routing (multilingual mode only, `FRIDAY_LANGUAGE_MODE=multilingual`):**
  English → Hinata streaming path unchanged; Hindi → `hf_beta` via `lang="hi"`;
  **Hinglish/mixed → honest text fallback** (`multilingual.py:310-311`, `app.py:796-800`,
  `app.py:1102-1105`).
- **One voice per response:** `plan_tts_segments` returns a single segment
  (`multilingual.py:225-236`) — no intra-sentence switching.
- **No extra language-model calls for routing:** language detection is deterministic
  (`language_detection.py`), reused from H.2.
- **Private assets:** weights/vectors/reference WAV live in
  `~/Library/Application Support/Friday/voices/` (outside git) (`voice_reference.py:44-48`,
  `engines/neural.py:57`).

### 2.3 Gaps against the requested target architecture

1. **Voice identity is not fully config-separated.** `VoiceProfile` mixes engine,
   primary voice, Hindi voice, rate and style; pronunciation, language support and
   emotional delivery are not first-class, replaceable fields.
2. **No first-class custom-voice path.** Reference audio can be *validated* but there is
   no config-driven loader for custom embeddings / fine-tuned weights, and no consent /
   withdrawal / removal lifecycle.
3. **No safe rollback registry.** Fallback is native `say`, not "previous approved voice".
4. **Hinglish speech is text-only.** The single biggest remaining speech gap.

The design in §5 is the **smallest backward-compatible** extension that closes these gaps
without touching intelligence, memory, personality or action systems.

---

## 3. Recommended voice candidates (verified sources)

### 3.1 English — Hinata (temporary, approved baseline)

- **Preferred reference (user):** Komiko "Hinata Hyuga AI Voice" —
  <https://komiko.app/voice/hinata-hyuga/ai-voice>. Verified: hosted voice-clone
  service, WAV download, "13+ languages", free online tier (Komiko Terms/Privacy pages
  linked in footer). **Not a downloadable or locally executable model**, and it is a
  clone of a copyrighted anime character voice (IP/consent caution). Treat as a
  *quality reference only*, not a production dependency.
- **Preserve until a validated replacement exists:** the existing approved
  **Kokoro/Hinata `en-us` @ 1.14x** (production). This checkpoint does not change it.

### 3.2 Hindi / Hinglish — style reference and candidates

- **Style reference (user):** "Marvel FRIDAY Hindi dub, Nayan Shukla". **Verification
  note:** the Hindi dub of *Avengers Assemble* credits **Shaily Dubey** as F.R.I.D.A.Y.
  (<https://hindi-dubbing.fandom.com/wiki/Avengers_Assemble>), and MCU F.R.I.D.A.Y. is
  voiced by **Kerry Condon** (<https://en.wikipedia.org/wiki/F.R.I.D.A.Y.>). I could not
  verify "Nayan Shukla" as a FRIDAY Hindi voice. Use the *calm, intelligent, expressive*
  delivery as a **style reference only**. **Do not clone a real person's voice without
  permission** (hard constraint).
- **Local, lightweight candidates (see §4 for full comparison):**
  1. **Indus-Labs/indus-pocket-tts** — 110M, CC-BY-4.0, CPU, ~51 ms first audio,
     purpose-built Hinglish, one female voice (Inaya), 24 kHz. Best lightweight Hinglish fit.
     <https://huggingface.co/Indus-Labs/indus-pocket-tts>
  2. **saryps-labs/pocket-tts-hindi** — 109.5M, 219 MB BF16, CC-BY-4.0, ONNX, CPU,
     streaming, faster-than-real-time, 24 kHz. Hindi-only (no code-switch).
     <https://huggingface.co/saryps-labs/pocket-tts-hindi>
  3. **altslate/jugnu-pocket-tts** — Lite 89M / Base 165M, CC-BY-4.0 weights + MIT code,
     Hindi/English/Hinglish code-switch, 5–15 s reference cloning. Research preview
     (16 kHz field recordings, no Indian-accented English, no human listening study).
     <https://huggingface.co/altslate/jugnu-pocket-tts>

All three are **free, local, CPU-friendly** and fit the M1 8 GB budget. None has been
downloaded or auditioned in this checkpoint; none is claimed human-like without listening
evidence.

---

## 4. TTS model evaluation

Verified from primary sources on 2026-12-07. "Local on M1 8 GB" means *plausible alongside
Ollama (~2 GB)*; none was executed here.

| Model | Params | License | Languages (Hindi/Hinglish) | RAM / size | Local on M1 8 GB | Voice cloning | Notes |
|---|---|---|---|---|---|---|---|
| **Kokoro-82M (current prod)** | 82M | Apache-2.0 | EN native; HI via `lang="hi"` (separate voice) | ~350 MB | **Yes (approved)** | style vector | Current Hinata + `hf_beta`. |
| **Komiko Hinata** | hosted | Komiko Terms | 13+ (EN) | hosted | **No (hosted)** | n/a | Quality reference only; not downloadable. |
| **Chatterbox Multilingual V3** | 500M | MIT | 23+ incl **Hindi** (CER 2.55%) | ~3.2 GB dl / ~3.69 GB | **Marginal/Heavy** | 5 s reference | **Retired/archived Aug 2026**; PerTh watermark; PyTorch. <https://github.com/resemble-ai/chatterbox> |
| **VoxCPM2** | 2B | Apache-2.0 | 30 incl **Hindi** | ~8 GB VRAM | **No** | yes + voice design | Far too heavy for 8 GB M1. <https://github.com/OpenBMB/VoxCPM> |
| **Fish Audio S2 Pro / Drama 3** | 4B / 35B | Research/Community (non-commercial) | 80+ incl Hindi | multi-GPU | **No** | yes | Needs 2+ H100/H200. <https://huggingface.co/fishaudio/s2-pro> |
| **Indus-Labs/indus-pocket-tts** | 110M | CC-BY-4.0 | **Hinglish** + HI | ~219 MB | **Yes** | reference | CPU 51 ms; female voice. |
| **saryps-labs/pocket-tts-hindi** | 109.5M | CC-BY-4.0 | Hindi (no code-switch) | 219 MB BF16 | **Yes** | reference | ONNX, streaming, CPU. |
| **altslate/jugnu-pocket-tts** | 89–316M | CC-BY-4.0 / MIT | **Hinglish** + HI + EN | small | **Yes (CPU)** | 5–15 s | Research preview; gated HF + Kyutai Mimi codec. |
| **hinglish-tts (IndicF5)** | 330M | research (commercial by email) | Hinglish | ~1.3 GB | Marginal | reference | 4.70/5.0 intelligibility. <https://github.com/harrrshall/hinglish-tts> |

**Recommendation:** for a *free, local, lightweight* Hindi/Hinglish path, shortlist
**indus-pocket-tts** and **saryps-labs/pocket-tts-hindi** first (smallest, CPU, open
licence), with **jugnu-pocket-tts** as the code-switch-specific option. **Chatterbox /
VoxCPM / Fish Audio are not M1-8 GB-local** and are excluded for this target. **Kokoro
remains the approved English production voice.**

**Licensing caution:** CC-BY-4.0 requires attribution; "research/non-commercial" licences
(Fish Audio, hinglish-tts) are unsuitable for a distributed product without a commercial
licence. Verify each model card's terms before any future integration.

---

## 5. Future custom human voice — integration architecture (design)

The user plans to replace both temporary voices with a real human voice recorded by a
friend, with informed consent. The architecture must make this a **configuration change
only**, with no edits to intelligence, memory, personality or action systems.

### 5.1 Smallest backward-compatible abstraction

Extend the existing `VoiceProfile` (frozen dataclass) with **additive, optional** fields so
current profiles keep working unchanged:

```text
VoiceProfile (extended, all new fields optional with current defaults)
  identity:      profile_id, display_name, engine, primary_voice, hindi_voice   # existing
  language:      supported_languages[]                                       # existing
  backend:       engine + model_path/voice_vector/reference_path              # existing + new
  pronunciation: lexicon_id | normalize_profile        # NEW (speech-only, e.g. romanized→Devanagari)
  speed:         speech_rate / speed_scalar            # existing (1.14x default)
  emotion:       style_strength, target_style          # existing
  custom:        embedding_path?, reference_audio?, fine_tuned_weights?, consent_ref?  # NEW
  rollback:      previous_profile_id?                  # NEW
```

- **Separation achieved:** TTS backend (`engine`+`backend`), voice identity
  (`identity`), language (`language`), pronunciation (`pronunciation`), speaking speed
  (`speed`), emotional delivery (`emotion`) become independently configurable.
- **Custom voice:** `custom.embedding_path` / `reference_audio` / `fine_tuned_weights`
  are loaded lazily from the **private, non-tracked** voices dir; `consent_ref` records
  the consent artefact (path/id only, never the recording in git).
- **One multilingual human voice:** a single profile with
  `supported_languages=["en","hi","hinglish"]` + one `primary_voice` covers all three
  modes through one identity.
- **Safe rollback:** `rollback.previous_profile_id` + a `VoiceRegistry` snapshot let the
  system revert to the last approved profile (Kokoro/Hinata or `hf_beta`).
- **Consent withdrawal / removal:** a `remove_custom_voice(profile_id)` operation deletes
  the embedding/reference/weights from the private dir and reverts to `rollback` target;
  fail closed if consent is absent.
- **No cross-system impact:** the abstraction is confined to `audio/`; `brain`,
  `memory`, `personality`, `authorization` are untouched.

### 5.2 Routing (unchanged contract, one voice per response)

- English response → Hinata profile.
- Hindi/Hinglish response → selected Hindi/Hinglish profile.
- **One voice for the entire response** (single segment; no mid-sentence switching).
- Natural code-switching preserved (whole-response primary language; embedded technical
  terms are a documented limitation).
- **No extra language-detection model calls** (deterministic detector reused).
- Future unified human voice = one profile serving EN/HI/Hinglish.

### 5.3 Recommended recording & training approach (future)

1. **Consent first:** written, informed consent from the friend covering recording,
   synthetic use, storage, withdrawal and removal; record the consent artefact reference
   (not the audio) in config.
2. **Recording:** 10–30 min of clean, consistent 24 kHz mono WAV; quiet room; single
   speaker; varied phonetically rich sentences in English, Hindi and Hinglish; include
   numbers, names, technical terms and code-switched sentences.
3. **Reference clip:** 5–15 s of the cleanest take for zero-shot cloning; validate with
   `VoiceReferenceValidator`.
4. **Embedding / fine-tune:** generate a style/embedding vector (Kokoro-style) or
   LoRA/fine-tune a small model (VoxCPM/Pocket-TTS support LoRA/SFT); keep weights in the
   private voices dir, outside GitHub.
5. **Validation:** listening panel + ASR WER/CER + user approval gate before promotion;
   keep the approved temporary voice as `rollback`.
6. **Privacy:** recordings/embeddings/weights never committed; `.gitignore` + pre-commit
   secret/asset scan; withdrawal removes all custom assets and reverts.

---

## 6. Safety & privacy verification (this checkpoint)

- **Non-disruptive:** no microphone, speaker, camera, screen, app launch, window,
  volume or macOS setting was touched. All tests use mocked audio and synthetic fixtures.
- **Isolation:** `tests/conftest.py` enables `FRIDAY_TEST_MODE=1`; the fail-closed guard
  in `src/friday/isolation.py` was exercised by `test_isolation_enforcement.py` (72) and
  `test_isolation_regression.py` (53) — **all pass, zero real system-changing calls**.
- **No protected dirs / real memory:** no access to protected personal directories or the
  production `memory.db`; tests use isolated temp state.
- **Process isolation, not an OS sandbox:** per `AGENTS.md`, the guard isolates the FRIDAY
  Python process only; it is not an OS sandbox and does not constrain an independent coding
  agent. No OS-sandbox claim is made.
- **Fail closed:** unknown/unclassified system-changing operations raise
  `SystemActionBlockedError`.
- **Publication safety:** no private recordings, embeddings, weights, credentials or
  unrelated files are staged or published (see §7 allowlist).

---

## 7. Implementation changes, tests and GitHub

### 7.1 Code changes

**None.** This is a documentation/design checkpoint. No runtime code was modified, so the
2726-test baseline is preserved by construction and no new tests were required. (Focused
tests will be added in Phase 4 when the abstraction in §5 is implemented.)

### 7.2 Validation performed

- `pytest` collection: **2726 tests collected** (baseline intact).
- Safe subset (acceptance + isolation + voice): **169 passed** —
  `test_repair_cli_acceptance`, `test_candidate_voice_entry`, `test_isolation_enforcement`,
  `test_isolation_regression`, `test_voice_profile`, `test_tts`, `test_neural_tts`,
  `test_h4_multilingual_speech`, `test_voice_reference`.
- Simulated CLI dry runs: the candidate voice entry / repair CLI acceptance tests spawn the
  real `main.py` with synthetic capture and deterministic provider/audio boundaries — pass.

### 7.3 Staging allowlist (explicit)

Only these files are staged:

- `docs/phase_4_voice_preparation.md` (new)
- `ROADMAP.md` (proposed Phase 4 + reconciliation note; 20/75 unchanged)
- `AGENT_HANDOFF.md` (checkpoint handoff entry)

No `git add .` / `git add -A`. Staged diff, outgoing commit, PR body and CI artifacts are
audited before push. No voice recordings/embeddings/weights/private data are included.

### 7.4 Issue / branch / PR

- Branch: `docs/friday-phase-4-voice-preparation` (from `main` `5a5857e`).
- Issue: dedicated "Pre-Phase 4 Voice Preparation & Roadmap Reconciliation" issue.
- PR: linked to the issue; **left unmerged** for technical review; never pushed to `main`.
- CI: exact-final-head CI verified (Ruff Lint / Pytest / Python Syntax).

---

## 8. Limitations and exact next action

**Limitations**

- The 75-milestone master split beyond the evidenced 20/75 prefix is unrecoverable; no
  renumbering was invented.
- "Nayan Shukla" as the Marvel FRIDAY Hindi voice could not be verified; used as a style
  reference only. No real person's voice is cloned without permission.
- Komiko Hinata is a hosted clone of a copyrighted character — quality reference only.
- No TTS model was downloaded, executed or auditioned; all RAM/compatibility figures are
  from primary-source documentation, not local measurement. No human-like quality is
  claimed without listening evidence.
- Legacy completed capabilities (macOS control, vision, workspace, proactive) remain
  unrepresented in the 75-counter; reconciliation is recorded, not applied.

**Exact next action**

Review the unmerged PR and this document; if the proposed Phase 4 scope (§1.3) is
authorized, begin **Phase 4.1 — Voice abstraction hardening** (implement the additive
`VoiceProfile` fields in §5.1 behind existing defaults, with focused tests), keeping the
approved production voice unchanged and `rollback` intact. Do not start Phase 4 until that
authorization is given.