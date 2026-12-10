# Phase 5 release-integrity audit

Phase 5.4 is released through [PR #238](https://github.com/thisisanimesh01/friday/pull/238)
at `2022cf57249356b354818c6c96e99e45dcf44b51`. The user approved voice quality
**86/100**, all **5/5** streaming observations and all **8/8** microphone checks.
[Issue #239](https://github.com/thisisanimesh01/friday/issues/239) tracks this
audit. Phase 6 development remains outside scope.

## Regression reconciliation

Both released trees were archived into separate source-only directories.
The same Apple Silicon host, Python 3.11.13, pytest 9.2.0, dependency set
and coverage configuration were used. The workflow's isolation helper
supplied a disposable home, cleared inherited variables, disabled dotenv
and denied networking. No project credentials, private files, model weights
or databases were copied.

| Exact release | Collected | Passed | Failed | Skipped | Deselected | Errors | Line | Branch |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 5.3 `9092f4f` | 3,045 | 3,003 | 0 | 42 | 0 | 0 | 68.44% | 56.64% |
| 5.4 `2022cf5` | 3,087 | 3,045 | 0 | 42 | 0 | 0 | 68.55% | 56.77% |
| 5.4 GitHub Ubuntu Python 3.12 | 3,087 | 3,045 | 0 | 42 | 0 | 0 | 68.44% | 56.63% |

GitHub's [post-merge run](https://github.com/thisisanimesh01/friday/actions/runs/48560650584)
passed all ten checks. The full regression command runs
`bash .github/ci/offline-test.sh python -m pytest -ra --durations=10 --cov=friday --cov-branch --cov-report=term-missing`.
Pytest discovers `tests/test_*.py` and has no default deselection expression.
The wrapper uses `set -euo pipefail` and returns pytest's exit code. The
Pytest job has no failure override. Its log records the 42 skips, which are
model-backed Libra tests, two live Ollama checks and one optional soundfile
WAV check. Neither the original local command nor its raw log was retained
in the project. The original zero-skip count cannot be authenticated or
derived from the twelve failures.

### The twelve reproduced failures

In both released trees, the same twelve cases failed under network isolation
when only synthetic Groq/Sarvam keys, cloud consent and provider-selection
settings were injected after the shell's environment cleanup. These settings
selected different runtime branches than the mocks exercised. Every case
below already failed on 5.3 under the same configuration.

| Test ID | Reproduced reason |
| --- | --- |
| `test_candidate_voice_entry.py::test_candidate_voice_entry_reopens_capture_only_after_reply[m]` | Inherited Groq selection went to typed fallback offline, so the expected synthetic voice turn never occurred. |
| `test_candidate_voice_entry.py::test_candidate_voice_entry_reopens_capture_only_after_reply[--voice-input]` | The same Groq branch bypassed the local capture fake. |
| `test_candidate_voice_entry.py::test_candidate_voice_entry_reopens_capture_only_after_reply[--wake-word]` | Cloud STT was unavailable offline, so the local wake/capture sequence never ran. |
| `test_candidate_voice_entry.py::test_candidate_voice_entry_reopens_capture_only_after_reply[--hands-free]` | The runtime selected typed fallback before the synthetic capture sequence. |
| `test_candidate_voice_entry.py::test_candidate_voice_entry_reopens_capture_only_after_reply[--continuous]` | The runtime selected typed fallback before the synthetic continuous capture sequence. |
| `test_candidate_voice_entry.py::test_candidate_voice_entry_reopens_capture_only_after_reply[overflow]` | The capture fake never received the injected overflow frame. |
| `test_candidate_voice_entry.py::test_speak_flag_uses_audio_output_without_opening_microphone` | Inherited Sarvam selection bypassed the fake local speech sink, so the expected playback was absent. |
| `test_h4_production_integration.py::test_production_voice_integration` | Cloud STT was selected instead of the local fake and the typed fallback attempted to read pytest's captured stdin. |
| `test_h4_production_integration.py::test_english_only_mode_uses_base_engine` | The factory chose a Groq engine instead of the expected local Whisper engine. |
| `test_h4_production_integration.py::test_multilingual_mode_selects_indic_engine` | The factory chose a Groq engine instead of Sherpa or local Whisper. |
| `test_network_gateway.py::test_operating_modes_default_offline` | With consent and synthetic credentials present, removing only `FRIDAY_MODE` correctly resolved to online. The fixture expected unconfigured offline defaults. |
| `test_phase_2_3_final_correction.py::test_voice_session_shuts_down_after_farewell` | Cloud STT bypassed the farewell fake and typed fallback attempted to read pytest's captured stdin. |

The corrections pin only the provider branches and default-mode conditions
that these fixtures assert. The shell runner still supplies the OS network
boundary and disposable home. Direct pytest startup also disables dotenv
before application modules are imported. No assertions or skip conditions
were relaxed.

## Microphone and model audit

The released microphone implementation selects **2,000 ms endpoint silence
and a 1.50 s adaptive floor** with `FRIDAY_LANGUAGE_MODE=multilingual`.
English uses the existing **1,200 ms and 0.85 s** floor. Both use 250 ms
minimum speech and the detector's 15-second cap. `--language auto` controls
recognition and does not by itself select multilingual endpoint settings.
Use the existing `FRIDAY_LANGUAGE_MODE=multilingual` opt-in when checking that
profile. Both Phase 5.4 test files are in the merged tree.

The diagnostics change preserves the finished detector timing before reset.
The runtime reports PCM frame counts in consistent mono units, the endpoint
reason, and the actual detector-limit indicator. The STT duration includes the
transcription call. Encoding duration remains unmeasured separately. This
audit changes telemetry only. Capture, thresholds, playback and permissions
retain the released behavior.

The approved conversation-test command uses `OLLAMA_MODEL` or
`qwen2.5:3b` by default, including when speech recognition switches languages.
The project configuration had no model override. Ordinary sessions use the
older residency settings: `FRIDAY_ENGLISH_MODEL` defaults to `qwen2.5:3b`,
and `FRIDAY_MULTILINGUAL_MODEL` defaults to `qwen3:1.7b` when explicitly
in multilingual mode. Supported overrides depend on installed local models.
The Phase 5.4 diff changed neither model selection nor model assets. Simran
remains Sarvam `bulbul:v4-flash`, speaker `simran_enhi_customer`,
`sarvam-simran` at 1.00×, with Groq `whisper-large-v3` in
conversation-test mode.

## Authoritative milestone inventory

The denominator below counts named milestones in the current release
sequence. An issue remaining open does not undo release when a merge and
accepted capability exist. The Hindi/Hinglish checkpoint counts its
accepted scope. Sub-fixes, audits and infrastructure releases do not create
extra milestones.

| Phase | Released milestones and objectives | Deferred or pending | Released / total |
| --- | --- | --- | ---: |
| 0 — Foundation | 0.1 recovery and reliability (#150); 0.2 comparative intelligence benchmark (#152); 0.3 architectural simplification (#154); 0.4 stable foundation acceptance (#156) | None enumerated | 4/4 |
| 1 — Core intelligence | 1.1 unified cognition (#158); 1.2 language understanding (#160); 1.3 reasoning (#162); 1.4 automatic model selection (#164); 1.5 contextual intention (#166); 1.6 intelligence and performance validation (#168, final acceptance #174) | None enumerated; 1.6.1/1.6.2 are corrections | 6/6 |
| H — Multilingual checkpoint | H.1 model benchmark (#176); H.2 multilingual cognition (#178); H.3 cross-language context and safety (#180); H.4 speech integration (#183); H.5 multilingual acceptance (#185) | H.4/H.5 released with conditional scope; unresolved extension work assigned to Phase 4/5 | 5/5 |
| 2 — Personality and conversation | 2.1 identity (#188); 2.2 human-like conversation (#191); 2.3 emotional cues (#194); 2.4 humour and wit (#197); 2.5 consolidation (#199) | None enumerated; 2.4.1 is a corrective checkpoint | 5/5 |
| 3 — Advanced memory | 3.1 foundation (#202); 3.2 semantic retrieval (#205); 3.3 multilingual memory (#208); 3.4 relationship/context continuity (#211); 3.5 consolidation (#214) | None enumerated | 5/5 |
| 4 — Voice and speech intelligence | 4.1 voice abstraction (#219); 4.2 routing (#221); 4.3 evaluation and audition preparation (#224); 4.4 Hinglish recognition (#226); 4.6 voice safety and rollback (#228) | **4.5 custom offline human voice deferred** | 5/6 |
| 5 — Human-like Hinglish speech | 5.1 baseline (#230); 5.2 bilingual delivery (#234); 5.3 streaming and efficiency (#236); 5.4 final voice and regression acceptance (#238) | None enumerated | 4/4 |
| **Current enumerated total** | **34 released** | **1 deferred, 0 pending within this denominator** | **34/35 (97.14%)** |

Future Phase 6 work and the current Phase 8 advanced factual-verification
scope are pending planning. No numbered release denominator for either is
established. The older delivered macOS, vision, network, workspace and
proactive phases remain part of the historical record below.

| Legacy phase | Delivered objectives and merge evidence | Released / total |
| --- | --- | ---: |
| 6 — macOS system control | 6.1 permissions (#58); 6.2 applications and windows (#61); 6.3 AppleScript and Shortcuts (#65); 6.4 settings (#67); 6.5 multi-step workflows (#69) | 5/5 |
| 7 — Vision and screen awareness | 7.1 capture permission (#71); 7.2 OCR (#73); 7.3 window context (#75); 7.4 documents (#77); 7.5 privacy validation (#79) | 5/5 |
| 8 — Network and online intelligence | 8.1 permission gateway (#83); 8.2 web search (#85); 8.3 web research (#89); 8.4 browsing (#91); 8.5 plugin/API integration (#95); 8.6 online/offline routing (#97); 8.7 integration audit (#99) | 7/7 |
| 9 — Developer workspace | 9.1 understanding (#110); 9.2 analysis (#112); 9.3 debugging (#114); 9.4 editing (#116); 9.5 Git/GitHub (#118); 9.6 terminal workflows (#120); 9.7 integration audit (#122) | 7/7 |
| 10 — Proactive assistance | 10.1 foundation (#124); 10.2 reminders (#126); 10.3 context (#128); 10.4 routines (#130); 10.5 background notifications (#132); 10.6 integration audit (#134) | 6/6 |

Legacy 6.2.1 and 8.8.x are follow-up corrections. Legacy memory and earlier
voice/personality work are superseded or overlap the current Phase 2–5
accounting. The legacy table is reported separately to avoid adding overlapping
scopes. The old **20/75** is a historical checkpoint. A repository-wide
percentage against 75 cannot be substantiated with the enumerated plan.

## Verification after the audit corrections

- The twelve reproduced failures all pass under the same synthetic cloud
  configuration, together with two endpoint telemetry cases (**14/14**).
- The numbered Phase 5 test files collect **127**, with **123 passed** and
  **4 optional Libra skips**, zero failures, deselections or errors. Counts by
  file are 43 + 31 + 11 + 21 + 21. The earlier 128 figure counted 12 Phase 5.3
  cases where pytest collects 11.
- Full isolated regression collected **3,089**, passed **3,047**, and skipped
  **42**, with zero failures, deselections or errors in **71.22 s**. Line
  coverage was **68.57%** and branch coverage **56.77%**.
- Test and production delta lint, compileall, Bandit gate, workflow
  validation, CLI help and version, and Git whitespace checks passed.
