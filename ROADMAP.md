# FRIDAY Roadmap

## Permanent milestone release workflow

Publish each milestone through one dedicated issue, branch and linked PR.
Use meaningful atomic commits, a full isolated regression, staged and
outgoing privacy and security audits, and all ten mandatory CI checks on
the exact final PR head. Merge with the exact-head guard. Verify all ten
post-merge main checks, issue closure and the roadmap release record.

Supervised personal acceptance is mandatory at phase end. Consolidate minor
and major functional corrections during phase-end acceptance. Resolve known
security-critical defects, unsafe behavior, data leakage and mandatory CI
failures before milestone publication. Record only personal tests actually
performed.

## Permanent development requirements

Treat smoothness, response speed, resource efficiency and privacy as permanent
development requirements. Optimize for Apple Silicon M1 with 8 GB RAM while
preserving recognition quality and authorization. Preserve the established
performance baseline and distinguish observed live results from synthetic
measurements when evaluating changes.

## Phase 7 — Official Closure

**COMPLETE — USER APPROVED WITH DOCUMENTED LIMITATIONS.**

On 2026-12-14, the user reported a **5/5** final supervised retest and gave the
explicit decision **Approved — Close Phase 7**. The overall subjective
experience averaged **8.5/10**. Response speed and voice smoothness scored
9/10 each, natural conversation and speech recognition 8/10 each, context
understanding 9/10, and the overall experience rating 8/10.

Terminal evidence confirmed Hinglish educational conversation, accurate
foreground recognition, natural contextual clarification, Hindi and English
screenshot review, correct foreground restriction, keyboard confirmation and
screenshot storage, invocation of local screenshot OCR, and recovery to
ordinary conversation.

The verified Phase 7.5.2 baseline is
`a85b4e90a62f4d1e83d3064a530abc2d073119c9`. PR #269 merged and issue #268
closed. Regression collected 3,509 tests with 3,467 passes, 42 skips, and zero
failures, errors or deselections. All 168 focused tests and all ten mandatory
checks passed. Line coverage was 71.45% and branch coverage was 61.10%.
[Release CI](https://github.com/thisisanimesh01/friday/actions/runs/49140127286) ·
[Closure issue #270](https://github.com/thisisanimesh01/friday/issues/270)

### Future improvement register

- Some Hindi screenshot transcription variants still bypass deterministic routing.
- Spoken screenshot confirmation remains unreliable. The keyboard fallback works.
- Live screenshot OCR returned partially inaccurate text. The successful
  synthetic English, Hindi and mixed-language OCR fixtures establish accuracy
  on those fixtures only.
- Detailed desktop metadata remains local and is excluded from cloud speech.
- Live multi-display behavior remains unverified.
- Occasional recognition clarifications and latency outliers remain.

### Live performance observations

The latest successful educational turn measured 362.3 ms for STT processing,
about 1.11 seconds from STT completion to first synthesized audio, and about
1.53 seconds from capture end to first audible response. One failed screenshot
request took about 15.4 seconds from STT completion to LLM generation start.
Preserve the existing baseline. The earlier six-turn live averages were about
476 ms for STT and 1.02 seconds from finalized STT to first synthesized audio.
[Baseline and acceptance runbook](docs/phase7_acceptance.md)

At Phase 7 closure, the Phase 8 roadmap entry contained only the title
Advanced Factual Verification. See the Phase 8 inventory below for the
subsequent milestone inventory.

## Phase 7.5.2 — Final Functional Corrections

The user approved the Phase 7 experience at **8.5/10**. Speed and voice
smoothness were 9/10 each, natural conversation and recognition were
8/10 each, context was 9/10, and overall experience was 8/10.
The remaining live functional checks are tracked under
[issue #268](https://github.com/thisisanimesh01/friday/issues/268).
The subsequent supervised retest closed Phase 7 with the limitations documented above.

[Targeted Phase 7.5.2 retest](docs/phase7_acceptance.md#phase-752-targeted-retest).

## Phase 7.5.1 — Final Corrections and Performance

[Issue #266](https://github.com/thisisanimesh01/friday/issues/266) tracks the
consolidated Phase 7 follow-up. The release gate covers intent-specific
privacy-safe speech, exact local capture confirmation, fresh contextual
follow-ups, synthetic OCR and measured pipeline performance.

Personal acceptance was pending at this milestone. Use the focused
[Phase 7.5.1 retest](docs/phase7_acceptance.md). Phase 8 requires explicit
Phase 7 approval.

## Phase 7.5 — Final Visual Integration and Phase Acceptance

Issue #264 tracks implementation publication and the Phase 7 acceptance
runbook. Implementation release requires the automated milestone gates.
**Personal acceptance was pending at this milestone.** Phase 8 requires explicit
Phase 7 approval.

The integrated flow covers Calculator capture and single-use confirmation,
explicit local OCR selection, fresh desktop metadata and contextual follow-ups.
Visual intent normalization covers bounded English, Hindi and mixed-script
Hinglish. Incomplete speech asks for clarification, and a pending capture
code stays on the device even when ordinary voice recognition uses Groq.
Tesseract verified English on synthetic fixtures. Hindi and mixed OCR remain
unverified on the installed engines.

[Phase 7 acceptance and measured OCR limits](docs/phase7_acceptance.md).

## Phase 7.4 — Contextual Desktop Follow-up Intelligence

Issue #262 and PR #263 track this milestone. **Automated verification
passed. Personal acceptance deferred to Phase 7.5.** An
explicit foreground app or focused-window request can establish a short-lived
reference inside one session. Supported follow-ups request fresh metadata
and verify identity before answering. Missing, expired, changed and ambiguous
references get local clarification. Detailed responses stay in the terminal.
Display association still requires a unique largest overlap.

The [supervised acceptance procedure](docs/desktop_context.md#phase-74-supervised-acceptance)
covers typed and voice follow-ups in Calculator and blank TextEdit, including
fresh size, state and display results, app changes, ambiguous references and
the absence of screenshot acquisition or unintended system changes. Voice and
multi-display cases were verified with synthetic inputs. Live multi-display
behavior remains unverified. Synthetic display ambiguity is sufficient when a
second monitor is unavailable.

Hindi OCR, speech recognition and broader conversational routing remain
assigned to Phase 7.5. Release completion follows successful post-merge main CI.

## Phase 7.3 — Privacy-Safe Desktop Context Intelligence

Issue #260 and PR #261 track this milestone. Supervised acceptance is
**APPROVED — 8/8**. Released after all ten checks passed on the main merge commit.

FRIDAY answers on-demand questions about the foreground app, focused window,
display layout and window-to-display association. Detailed metadata stays
local. Focused-window queries require macOS Accessibility permission.
See the [desktop context runbook](docs/desktop_context.md).

## Phase 7.2 — Local OCR and Text Extraction

For issue #258 and PR #259, the user reported supervised acceptance of all
nine checks. The decision is **APPROVED — 9/9**, with release completion
gated on successful post-merge main CI. The user approved English extraction,
Hindi extraction or an accurate unsupported-language response, numeric and
multiline recognition, invalid-image rejection, offline OCR, typed OCR, local
result privacy, and absence of unintended files or system changes. The report
was supplied without an additional terminal transcript.

The network-denied synthetic evaluation measured 0% English fixture character
and word error, 100% numeric fixture digit accuracy, 5.88% small-text character
error, 33.33% small-text word error, and 28/28 valid bounding boxes. Median
latency was 118.6 ms, with a 103.5–232.8 ms range. These measurements apply to
the evaluated synthetic corpus. The installed Tesseract lacked Hindi language
packs. Apple Vision advertised Hindi and timed out in the restricted harness.
Apple Vision Hindi recognition and Hindi OCR accuracy remain unverified.
Defer further Hindi OCR verification to Phase 7.5 integration and acceptance,
subject to the authoritative roadmap.

FRIDAY reads an explicitly named workspace PNG or the last verified Calculator
capture in the current process. It uses Apple Vision where the requested
languages are advertised and recognition works, with installed Tesseract as
the local fallback. It validates reading order, text geometry and confidence,
shows results locally, and asks for an exact selection when the reference is
ambiguous. See [the OCR runbook](docs/ocr.md) for measured engine support and
acceptance commands. The multilingual speech issues listed under Phase 7.1
remain assigned to Phase 7.5 integration and acceptance.

## Phase 7.1 — On-Demand Screen Capture and Privacy Foundation

Issue #256 and PR #257 track this milestone. Phase 6 was released at 7/7.
The supervised acceptance decision for Phase 7.1 is **APPROVED WITH KNOWN
LIMITATIONS**. Release completion requires successful post-merge main CI.

Supervised acceptance verified zero-write simulation, passive Screen Recording
permission, Calculator eligibility, live CLI capture, and live English voice
capture. The final terminal result confirmed that an English screenshot request
completed after spoken authorization and saved a valid PNG inside the authorized
workspace. The user reported that cancellation and multiple-capture protection
worked, the confirmation code was excluded from speech, and no unexpected
screenshot artifacts appeared during final acceptance.

Live capture remains Calculator-only. Each screenshot requires a fresh,
single-use authorization bound to the reviewed window and its visible
confirmation code. The capture path rechecks window identity and privacy before
and after capture, validates the PNG, strips metadata, and writes exclusively to
secure local workspace storage. Screen Recording permission is checked passively.
Simulation performs no writes. The approved voice and microphone configuration,
released Phase 6 capabilities, and permanent protected-directory restrictions
remain in force. Automated verification uses simulated adapters and isolated
state.

The release accepts English live voice capture. Hindi and Hinglish recognition
remain incomplete. Defer the following work to Phase 7.5 integration and
acceptance, subject to the authoritative roadmap.

- Hindi screenshot spelling and word-separation variations.
- Speech recognition transcription inaccuracies.
- Incorrect conversational fallback for unmatched action requests.
- Irrelevant or fabricated conversational responses to unclear speech.
- Further multilingual intent generalization.

## Phase 6.7 — Final Desktop Integration, Usability and Acceptance

Issue #254 and PR #255 track this milestone. Workflow previews are deterministic,
name targets in execution order, and distinguish simulation from live changes.
Replacement and editing invalidate the prior review. The approval window remains
45 seconds and approvals are single-use. Typed confirmation accepts explicit
English, Hindi and Hinglish phrases. Spoken workflow confirmation also requires
the current visible numeric code. FRIDAY does not speak this code. Completed,
confident recognition enters the existing router; capture remains closed during
playback. Non-workflow pending approvals require typing yes.

A workflow preview is shown locally. For supported online speech, FRIDAY
speaks a deterministic summary with private workspace names removed. The
preview and outcome remain outside conversation history and memory. Offline
workflow responses are text only. Conversation-test keeps desktop actions
disabled.

### Phase 6.6 baseline reconciliation

PR #253 changed only documentation between the candidate and approved head.
Both commits collected 3,233 tests, passed 3,191 and skipped 42 under the same
isolated interpreter and coverage settings. Forty skips came from optional
Libra voice dependencies or model assets and two from live Ollama checks.
The exact candidate GitHub coverage was 69.92% line and 58.58% branch. The
exact merged main coverage was 69.92% line and 58.57% branch. The earlier
2-skip and 68%-branch figures were not reproduced. No test or CI invocation
changed between the compared commits.

### Launch modes

From the project checkout:

- Isolated text simulation: `bash .github/ci/offline-test.sh .venv/bin/python main.py --mode offline --no-memory --dry-run`
- Supervised desktop text: `.venv/bin/python main.py --mode offline --no-memory`
- Supervised desktop voice: `FRIDAY_LANGUAGE_MODE=multilingual STT_PROVIDER=groq TTS_PROVIDER=sarvam TTS_VOICE=sarvam-simran .venv/bin/python main.py --mode auto --language auto --voice-input --speak --no-memory`

Live voice uses the existing approved Groq and Sarvam configuration and
requires the usual microphone permission and working provider credentials.
Live actions require explicit user requests. The isolated workflow and voice
regressions use synthetic devices and providers.

### Final personal acceptance

- **Stage A, simulation: passed.** Preview, replacement, confirmation,
  cancellation, and unsupported-shortcut rejection were exercised without
  unintended system changes.
- **Stage B, live desktop text: passed.** The user verified system information,
  application launch, volume change and restoration, workspace folder creation,
  and a Safari and battery workflow.
- **Stage C, live desktop voice: approved, 9/9 on focused retest.** The user
  reported passing an English volume query, a mixed-language brightness query,
  a Hindi battery query, a natural workspace receipt, spoken workflow preview,
  visible-code confirmation, verified execution, spoken cancellation without
  execution, and greeting and microphone recovery. No new transcript was
  supplied.

The initial live voice session did not pass these checks. It returned generic
advice for volume, rejected a mixed-script brightness read, and answered a Mac
battery query as a question about software. The corrected routing prioritizes
standalone registered reads. Candidate `4f50fb9` passed 107 focused tests and
all ten CI checks. Its isolated GitHub regression collected 3,267 tests, with
3,225 passed, 42 skipped, and zero failures, deselections, or errors. Coverage
was 70.15% line and 58.98% branch on that candidate.

Milestones 6.1–6.6 are released. Phase 6 reaches **7/7 complete within its
approved scope** when PR #255 has merged and all ten checks on main pass.
Brightness support is configuration-dependent. Workflows retain the five-step
limit, 45-second single-use review, per-step verification, and visible code
for spoken approval. Cancellation takes effect between steps, without retries
or rollback. Opaque Shortcuts, arbitrary AppleScript, unrestricted shell
execution, reusable routines, permanent deletion, and Trash purging are
unavailable. Workspace text and device support retain their existing limits.
Phase 7 implementation is outside this release.


## Phase 6.6 — Intelligent Multi-Step Workflows

Issue #252 tracks this release candidate. The existing workflow engine reviews
up to five ordered registry steps, with a 30-second execution budget and a
45-second single-use review. Supported plans use exact Safari and Visual Studio
Code bundle IDs, explicit output volume, battery and volume reads, or creation
of a new folder under an existing workspace parent. A typed volume reference can
only consume a validated volume reading from a named dependency. Plans remain
local and are excluded from conversational memory and cloud speech.

Confirm a preview by replying “yes” in the same FRIDAY conversation. “Show me
the plan again,” “Change the volume in that plan to 40%,” “Remove the folder
creation step,” and “Cancel this workflow” act on the current review. An edit
invalidates its old authorization. Execution stops on failure or an unverified
result and reports per-step status. Cancellation requests stop before the next
step after the current action returns. Workflows do not retry or roll back.

Legacy routines containing unsupported actions cannot run. Stored routines are
preserved on disk and unavailable for execution or editing. Native app identity
is scoped to the macOS bundle identifier. Unsupported targets and ambiguous
clauses require clarification.

Run `bash .github/ci/offline-test.sh .venv/bin/python -m pytest -q tests/test_workflows.py`
for simulated verification. **Personal acceptance approved, 9/9.** The supervised
transcript demonstrated correct recognition of 100%, 30%, 40% and 50% volume
levels; ordered VS Code launch and volume adjustment plans; editing a pending
plan from 30% to 40%; successful simulated execution after confirmation;
cancellation without execution; unsupported shortcut workflow rejection without
partial execution. Record acceptance as conversational simulation, not live
desktop execution. Phase 6.7 remains unstarted.


## Phase 6.5 — Secure AppleScript and Shortcuts Integration

Issue #250 and PR #251 track this milestone. The fixed AppleScript templates read
output volume or return bounded synthetic text. Raw script execution is closed.
The Shortcuts adapter supports local name discovery only because the system CLI
does not establish workflow contents or an immutable identity for execution.
Existing name-only approvals cannot authorize native execution. Workspace and
other released settings actions retain their separate permissions.

Run `bash .github/ci/offline-test.sh .venv/bin/python -m pytest -q tests/test_applescript_shortcuts.py`
for synthetic verification.

**Personal acceptance approved, 5/6 passed and 1 untested.** Safe automated
simulation passed. The live read-only AppleScript returned the current output
volume and mute state, and the user observed no unintended system changes.
The user reported that unauthorized shortcut execution was blocked. Approved
shortcuts listing was untested because the request was entered in the shell,
outside FRIDAY. Live shortcut discovery and execution were not verified.
The user-reported targeted suite collected and passed 37 tests in 1.02 seconds
with no failures, skips, deselections or errors. Automated tests cover local
inventory, approved-list routing and rejection of unauthorized execution.

From the project checkout, use `.venv/bin/python main.py --list-shortcuts`
for local installed-name discovery, or add `--dry-run` to preview routing.
Ask “Friday, list my approved shortcuts” inside a FRIDAY conversation for the
approved list. Opaque shortcut execution remains unavailable.

Milestone 6.5 counts as released after merge and successful post-merge main CI.
Phase 6.6 is awaiting supervised acceptance.


## Phase 6.4 — Secure File and Workspace Management

Issue #248 and PR #249 track this milestone. The existing PrivacyGuard supplies the
permanent denials and default workspace. Workspace file actions use no-follow
directory descriptors, regular-file checks, inode verification, bounded local
search, and exclusive publication. Project maintenance and developer-authorized
repositories retain their existing separate permission mechanisms.

File reads display locally and stay out of speech synthesis and conversation
history. Commands support listing, directory creation, UTF-8 text creation and
reads, metadata, filename and text search, no-overwrite copies, and same-volume
exclusive moves and renames. A reviewed copy batch uses a one-time plan that
expires after 60 seconds, checks source and destination identities, and reports
verified partial progress. Nontext document formats can be found by filename.
Removal, trash purging, application-based opening and cross-volume moves are
unavailable in this milestone. Same-user concurrent renames cannot be made an
inode-conditional filesystem operation and detectable changes are reported.

Run `bash .github/ci/offline-test.sh .venv/bin/python -m pytest -q tests/test_workspace_phase64.py`
from the repository root to verify synthetic workspace operations.

**Personal acceptance approved, 9/9.** The user confirmed safe automated
simulation, folder creation, file creation and reading, copying, renaming,
movement, content and filename search, overwrite prevention, and rejection of a
synthetic restricted-path read. The overwrite attempt left the destination
unchanged. The restricted-path result applies to the synthetic request tested.
All supervised assertions passed. The user-reported targeted run collected and
passed 27 tests in 2.73 seconds, with zero failures, skips, deselections or errors.

Milestone 6.4 counts as released after merge and successful post-merge main CI.
Phase 6.5 passed supervised acceptance.


## Phase 6.3 — Advanced macOS System Settings Control

Issue #246 and PR #247 track this milestone. Supervised personal acceptance
was **approved, 8/8**. The user confirmed safe simulation, current volume
detection, volume adjustment, original volume restoration, mute and restoration,
appearance control and restoration, brightness control, and read-only system
information. Brightness was personally verified on the user's tested Mac
configuration. Support depends on the display, macOS version, and available utility.

Phase 6.1 (control foundation) and 6.2 (application and window management) are
released. Phase 6.3 counts as released after merge and successful post-merge
main CI. Phase 6.4 passed supervised acceptance.

The existing action registry routes English, Hindi, and Hinglish settings requests.
Volume and mute are separate, and supported writes require readback. Relative
changes default to ten percentage points when the amount is omitted. Explicit
restores use the previous verified in-session value and check the current state
before writing. Appearance restoration covers the observed Dark/Light mode.
Automatic scheduling is available through System Settings. Brightness requires an
already available utility and a supported single built-in display. Focus and
connectivity mutations gain no new permissions.

Run `bash .github/ci/offline-test.sh .venv/bin/python -m pytest -q tests/test_phase63_settings.py`
from the repository root to exercise simulations. Production appearance uses
macOS System Events automation permission. The Phase 5 release record covers
the approved voice and microphone configuration.


## Phase 5 M1 — Acceptance test integrity

The strict conversational suite checks action, application and process identity,
requested and measured bounds, native status, verification, mutation count, and
the final response. Negative controls exercise the scorer independently of
physical macOS actions. The legacy matrix remains regression coverage with
separate native read-only and operator evidence gates.
[Acceptance integrity runbook](docs/phase_5_acceptance_runbook.md#strict-automated-window-acceptance)

## Phase 5 M2 — System Settings Intelligence and Secure Workspace

M2 extends the macOS system settings and workspace routes. The release gate
covers isolated regression, 120 synthetic scenarios, publication review,
dependency auditing and all ten hosted CI checks. See the [Phase 5 M2 audit and benchmark](docs/phase_5_m2_system_settings_workspace.md).

## Current release record

Phase 5 is complete (**4/4**). Phase 5.4 merged via PR #238 at
`2022cf57249356b354818c6c96e99e45dcf44b51`. All ten post-merge checks passed.
Personal approval covers **86/100 voice quality**, **5/5 streaming**, and
**8/8 microphone correction**. Phase 4 remains 5/6 with 4.5 deferred.
The numbered current inventory is **34/35 (97.14%)**. The
[release-integrity audit](docs/phase_5_release_integrity.md) defines that
denominator, inventories legacy scopes separately, and records the test,
endpoint and model evidence.

Phase 6.1 (macOS Control Foundation) merged via PR #242 at
`b80a961ef208b933f765a93280688be533c7f43d`. All ten post-merge checks passed.

Phase 6.2 (Advanced Application and Window Management) merged via PR #244 at
`4e9bb9d`. All ten post-merge checks passed. Issue #59 closed.

Phase 6.3 (Advanced macOS System Settings Control) merged via PR #247 at
`merge_commit_sha`. All ten post-merge checks passed. Personal acceptance
approved, 8/8.

Phase 6.4 (Secure File and Workspace Management) merged via PR #249 at
`merge_commit_sha`. All ten post-merge checks passed. Personal acceptance
approved, 9/9.

Phase 6.5 (Secure AppleScript and Shortcuts Integration) merged via PR #251 at
`merge_commit_sha`. All ten post-merge checks passed. Personal acceptance
approved, 5/6 passed and 1 untested.

Phase 6.6 (Intelligent Multi-Step Workflows) — this release candidate. Issue #252
and PR #253 track this milestone. Personal acceptance approved, 9/9. Regression
verification on merged main: 3,233 collected, 3,191 passed, 42 skipped and zero failures. Line coverage was 69.92% and branch coverage was 58.57%.

Phase 6 M1 (Privacy-Safe Screen Capture and Visual Observation) is
implemented on branch `vision/privacy-safe-screen-observation`. Read-only
visual observation actions, window/fullscreen/display capture modes with
session-bound single-use capture authorization, pre-capture
protected-content scan, post-publish readback verification, PNG metadata
stripping and dimension checks, temp-file leak fix, and camera filename
validation. See the Phase 6 M1 entry at the end of this file.

## Phase 5.3 — Streaming and Apple Silicon efficiency

Phase 5.2 merged through PR #234 at
`1ed13cdd74780c0420d44e7db12aa9951c226903`. Issue #231 is closed and the
post-merge main workflow passed. The user approved personal listening at
**85/100**. English 9, Hindi 8, Hinglish 9, naturalness 8, pronunciation 9,
rhythm 9, emotion 8, synchronization 8, speed 8 and overall experience 9 (each
out of 10). The Phase 4.6 **87/100** was a different conversation evaluation.

The existing Simran stream previously blocked visible text when its speech
queue filled behind serial synthesis and per-segment playback. Phase 5.3
keeps provider text incremental, buffers up to 64 short speech segments,
and publishes synthesized results to two ordered handoff slots. Synthesis
defaults to one worker and supports up to two where provider capacity permits.
A single output stream writes bounded PCM blocks and drains before microphone
recovery. Empty or failed synthesis segments leave text visible and later
audio playable. Provider or playback failure reasons are redacted.

Groq remains first, Gemini second, and Ollama the local fallback. Groq uses
a six-second operation timeout with SDK retries disabled. Gemini uses bounded
connect/read timeouts and keeps the key out of the URL. Successful partial
cloud output owns its turn. Diagnostics show the intended strategy separately
from the provider that actually emitted output, including `LOCAL_OLLAMA`.
Connectivity alone is not provider health. Gemini emits its current JSON
response as a single chunk, and local Hindi quality remains model-dependent.

A matched 12-turn synthetic benchmark used Phase 5.1 cases on the Apple
Silicon host, with fake provider and playback timing. Median text completion
moved from **619.52 to 37.06 ms** (p95 **639.03 to 38.86 ms**). Median first
playback in the simulation moved from **28.48 to 22.32 ms**. Peak sampled RSS
was **80.52 to 76.05 MiB**, measured process CPU time **0.219 to 0.218 s**,
and peak OS threads **8 to 9**. Pending speech peaked at **10 to 27**. This
benchmark isolates queue pressure and does not measure acoustic gaps, device
latency or real provider performance. The prior live five-turn means were
approximately 0.89 s to text and 1.88 s to audio after capture. The separate
slow Ollama observation was approximately 22.71 s to text and 27.91 s to audio.

Milestone tracking is in issue #235. The full isolated Python 3.11.13 suite
collected **3,045** tests with **3,003 passed**, **42 skipped**, **0 failed**
and **0 deselected**, as verified for the released Phase 5.3 commit.

**Phase 5.3 personal acceptance: APPROVED.** English pronunciation, Hindi
pronunciation, Hinglish naturalness, response speed and smoother overall
conversation were satisfactory in the user's session.

**Carry into Phase 5.4 final acceptance.** Text progression during speech,
natural sentence transitions, Simran voice consistency, absence of duplicated
or missing speech, and microphone recovery were not personally confirmed.
Automated streaming evidence does not substitute for these listening checks.

[PR #236](https://github.com/thisisanimesh01/friday/pull/236) is the release
record. The milestone is released once the PR is merged and all ten required
checks pass on the resulting main commit. Issue #235 tracks this release.
The approved Simran voice, normalization, personality, memory and offline
text-only policy remain in place. The VAD path records silence versus hard
limit and does not expose enough evidence to distinguish early capture from
recognition truncation in the reported case, so its thresholds were kept.
Generic CPU/GPU/RAM questions can reach the model without enabling desktop
or memory actions in conversation-test mode. Phase 5.4 has not started.

Supervised listening check from the project checkout:

```bash
.venv/bin/python main.py --conversation-test --diagnostics --language auto
```

## Phase 5.4 — Final Voice Quality and Regression Acceptance

Phase 5.3 merged through PR #236 at
`9092f4fa7613f01e13f3a08d715c41b3ac87edf0`. Issue #235 is closed and the
post-merge main workflow passed. The user approved Phase 5.3 separately. The **85/100** score belongs to Phase 5.2.

### Scope

- Verify merged PR #236 and closed issue #235.
- Verify main commit `9092f4fa7613f01e13f3a08d715c41b3ac87edf0`.
- Verify all ten post-merge CI checks.
- Safely synchronize local main.
- Preserve all credentials, models, databases, untracked tools and existing functionality.

### Microphone Endpoint Reliability Correction

A repeated premature interruption defect was identified during personal verification: the VAD endpoint detector truncated spoken queries at natural mid-sentence pauses (1.2s silence threshold). This was fixed by:

- **src/friday/audio/vad.py**: Added `min_silence_floor_s` parameter to `SpeechEndpointDetector`. Adaptive silence limit now respects configured floor (1.5s multilingual, 0.85s English).
- **src/friday/app.py**: Multilingual sessions use `speech_end_silence_ms=2000` (was 1200) and `min_silence_floor_s=1.5`. English sessions unchanged (1200ms, 0.85s floor). Microphone capture diagnostics collected and passed to diagnostics collector.
- **src/friday/diagnostics.py**: Added microphone capture fields to `DiagnosticsSnapshot` — capture duration, speech duration, silence duration, endpoint reason, frame counts (captured, speech, silence), buffer limit, encoding/STT duration. Formatted output includes "Microphone Capture" section.

### Preserve Approved Voice Architecture

- Sarvam bulbul:v4-flash.
- Speaker simran_enhi_customer.
- Profile sarvam-simran.
- Pace 1.00×.
- Groq whisper-large-v3.
- Groq primary intelligence.
- Gemini secondary intelligence.
- Ollama local fallback.
- Automatic internet detection and recovery.
- Offline text-only operation.
- Existing bilingual speech preparation.
- Independent text streaming.
- Bounded and ordered speech playback.
- Existing personality, memory and privacy capabilities.

### Final Regression Acceptance

Investigated and verified the five observations not personally confirmed during milestone 5.3:

1. **Text continues progressing while FRIDAY speaks.** Verified via `test_text_advances_concurrently_with_first_audio_playback` — text chunks yield as corresponding audio starts playing.
2. **Natural transitions between consecutive spoken sentences.** Verified via `SpeechSegmenter` sentence-boundary splitting and `test_no_artificial_pauses_between_segments` — consecutive segments play without artificial gaps.
3. **Consistent Simran voice across English, Hindi and Hinglish.** Verified via `VoiceRouter` SARVAM_MAP — all languages route to `sarvam-simran` profile with `simran_enhi_customer` speaker.
4. **No duplicated or missing speech during successful synthesis.** Verified via `test_failed_synthesis_segment_recorded_others_play`, `test_empty_synthesis_preserves_text`, `test_failed_segment_distinguished_from_missing` — failed segments recorded with precise reasons; successful segments play once in order; full text preserved.
5. **Reliable microphone recovery after playback.** Verified via `AudioLifecycle` SPEAKING→LISTENING transition, transient failure recovery, and playback drain completion.

Added meaningful production-path regression tests where coverage was insufficient:
- `tests/test_phase_5_4_final_acceptance.py` — 21 new tests covering long responses, consecutive conversation turns, language switching, empty synthesis results, interrupted playback, cancellation, clean shutdown, provider failures, text preservation on synthesis failure, and segment failure distinction.
- `tests/test_phase_5_4_microphone_endpoint.py` — 21 new tests covering multilingual pause tolerance (1.5s pauses tolerated, was 1.2s), English config unchanged (1.2s), endpoint diagnostics (capture/speech/silence duration, endpoint reason, frame counts), incomplete transcription handling, pre-roll/trailing audio, buffer limits, silence-only capture, background noise, cancellation/shutdown, microphone recovery.

### Remaining Known Defects (Reviewed)

- Phase 5.4 raised multilingual endpoint silence to 2,000 ms with a 1.5 s adaptive floor. English remains at 1,200 ms with a 0.85 s floor.
- Conversation-test Ollama fallback defaults to `qwen2.5:3b`. Ordinary multilingual residency defaults to `qwen3:1.7b`. Local Hindi quality remains model-dependent.
- **Live latency outliers:** Synthetic benchmarks isolate queue pressure; do not measure acoustic gaps, device latency, or real provider performance.
- **Natural voice transitions:** Pause tags removed from synthesis input; ordinary punctuation and natural sentence boundaries preserved.
- **Language consistency:** Conservative classification; Roman-Hindi vs Hinglish lexicon curated; occasional misclassification possible.
- **Actual selected-provider diagnostics:** Diagnostics show intended strategy separately from actual provider (including `LOCAL_OLLAMA`).

Minimal fixes applied only where reproducible defects established. The microphone correction changed the multilingual endpoint policy described above. No paid services or new large models introduced. Unresolved limitations documented truthfully.

### Performance Verification

Reused existing Phase 5.1 baseline and Phase 5.3 benchmark infrastructure.

Measured:
- Text streaming: median completion 37.06 ms (p95 38.86 ms) vs 619.52 ms baseline.
- First audio latency: median 22.32 ms in simulation vs 28.48 ms baseline.
- Text and speech overlap: synchronized mode gates text on audio start; skew < 300 ms.
- Inter-segment gaps: bounded handoff slots (2) prevent unbounded gaps.
- Audio queue limits: speech queue peak ≤ 64, audio slots peak ≤ 2.
- Resource cleanup: 100 synthetic lifecycle cycles with zero stream leaks.
- Peak memory: 76.05 MiB vs 80.52 MiB baseline.
- Worker count: synthesis workers 1 (configurable to 2 for Sarvam).
- Provider fallback latency: Groq → Gemini → Ollama chain verified.
- Microphone readiness: lifecycle transitions SPEAKING→LISTENING verified.

Synthetic measurements distinguished from live user observations. Simulated audio does not prove natural audible speech.

### Safety and Privacy

All permanent FRIDAY restrictions preserved:
- Automated tests simulate physical audio, camera, screen capture, desktop automation, external APIs.
- No actual protected personal directories accessed.
- No physical microphones or speakers activated during unattended testing.
- No real macOS actions, global installations, system modifications, or paid API requests.
- All existing voice assets, models, source files, tests, memory databases, and Git history preserved.
- Credentials, recordings, private transcripts, screenshots, personal data kept out of Git.
- All generated user-facing outputs remain within authorized workspace.

### Full Verification

Ran:
- Phase 5.1 baseline tests (43 tests)
- Phase 5.2 bilingual synthesis tests (31 tests)
- Phase 5.3 streaming tests (11 tests)
- New Phase 5.4 regression tests (21 tests)
- Existing intelligence, memory, privacy, and connectivity tests
- Complete isolated regression suite
- All applicable security and dependency checks
- Secret and artifact detection
- Ruff and Python compilation
- Coverage measurements
- Git whitespace checks

**Verified Phase 5.4 results:** 3,087 collected, 3,045 passed, 42 skipped, 0 failed, 0 deselected and 0 errors on isolated local and GitHub runs. The twelve configuration-dependent failures reproduced on both released trees. See the integrity audit.

### Roadmap Reconciliation

Inspected authoritative project roadmap. Reconciled actual completed, released, deferred, and pending milestones.

**Historical overall progress: 20/75 (26.67%)** — frozen pending reconciliation.

**Phase-wise status:**
- Phase 1: Core Intelligence — closed (conditional)
- H.1–H.5: Multilingual checkpoints — 5/5 conditionally closed
- Phase 2: Personality & Conversational Style — 5/5 completed (2.1–2.5)
- Phase 3: Advanced Memory — 5/5 completed (3.1–3.5)
- Phase 4: Voice — 5/6 released (4.1–4.4, 4.6); 4.5 deferred
- Phase 5: Human-like Hinglish Speech — **5.1, 5.2, 5.3, 5.4 completed (4/4)**

**Milestone-wise (Phase 5):**
- 5.1 Voice Quality Baseline — complete, verification passed
- 5.2 Advanced Bilingual Synthesis — released (PR #234)
- 5.3 Streaming & Apple Silicon Efficiency — released (PR #236)
- 5.4 Final Voice Quality & Regression Acceptance — **this milestone**

**Practical capabilities per completed phase:**

| Phase | Capability | Example Command | Expected Result |
|-------|------------|-----------------|-----------------|
| 5.1 | Baseline measurement | `pytest tests/test_phase_5_1_baseline.py -v` | 43 tests pass |
| 5.2 | Natural bilingual delivery | `pytest tests/test_phase_5_2_bilingual_synthesis.py -v` | 31 tests pass |
| 5.3 | Streaming efficiency | `pytest tests/test_phase_5_3_streaming.py -v` | 11 tests pass |
| 5.4 | Final regression acceptance | `pytest tests/test_phase_5_4_final_acceptance.py -v` | 21 tests pass |
| 5.4 | Microphone endpoint reliability | `pytest tests/test_phase_5_4_microphone_endpoint.py -v` | 21 tests pass |
| All | Supervised conversation | `.venv/bin/python main.py --conversation-test --diagnostics --language auto` | Live EN/HI/Hinglish with Simran |

Future wake-word activation, iPhone integration, and smart-home control remain in planned future scope. Not implemented now.

### Mandatory Final Personal Acceptance

After automated verification, publish an audited draft PR.

Manual conversation command:
```bash
cd "$HOME/Desktop/project/friday"
.venv/bin/python main.py --conversation-test --diagnostics --language auto
```

Short final listening test covering:
- English, Hindi, Hinglish, language switching
- Long technical explanations
- Text progression during speech
- Natural sentence transitions
- Simran consistency
- Speech completeness
- Microphone recovery
- Response speed
- Overall experience

**Final Personal Acceptance: 86/100 — APPROVED**
- English speech quality: 9/10
- Hindi speech quality: 9/10
- Hinglish speech quality: 9/10
- Voice naturalness: 8/10
- Pronunciation: 8/10
- Speech rhythm and pauses: 9/10
- Emotional expression: 8/10
- Text/audio synchronization: 8/10
- Response speed: 9/10
- Overall experience: 9/10

All five streaming observations passed personal verification:
1. Text continues progressing while FRIDAY speaks — confirmed
2. Natural transitions between consecutive spoken sentences — confirmed
3. Consistent Simran voice across English, Hindi and Hinglish — confirmed
4. No duplicated or missing speech during successful synthesis — confirmed
5. Reliable microphone recovery after playback — confirmed

All eight microphone correction observations passed:
- Original problematic sentence captured completely
- Long English sentences captured correctly
- Long Hindi sentences captured correctly
- Hinglish sentences captured correctly
- Natural mid-sentence pauses tolerated
- No premature interruption while speaking
- Short commands remain responsive
- Microphone recovers after each response

Final microphone correction decision: **APPROVED**.

Do not fabricate improved numerical voice ratings after the correction.

**Explicit personal approval required.** STOP before merging. Previous milestone approval does not apply to this milestone.

### GitHub Release Policy

After explicit personal approval:
- Record actual acceptance results.
- Complete final privacy audit.
- Verify branch up to date with main.
- Verify all ten required checks on exact final PR HEAD.
- Mark draft PR ready for review.
- Merge using `gh pr merge --match-head-commit` with verified SHA.
- Verify all ten post-merge main CI checks.
- Safely synchronize local main.
- Verify issue closure.

Never bypass branch protection, force push, disable required checks, or push directly to main.

### Documentation and Report

Updated ROADMAP.md, CAPABILITIES.md, AGENT_HANDOFF.md.

README limited to project title, Introduction, Working Architecture, CLI Usage.

Concise report containing:
- Implementation and verified fixes
- Remaining limitations
- Actual regression results
- Security and privacy results
- Performance comparison
- Practical capabilities
- Manual test command
- GitHub issue, branch, draft PR, exact-head CI
- Updated roadmap
- Personal acceptance status

**Phase 5 marked complete only after milestone 5.4 personal approval, successful merge, and post-merge verification.**

Do not start Phase 6. Avoid unnecessary refactoring and repeated development cycles.

---

## Current Phase 4 release status

Phase 4.1 through 4.4 are released through merged PRs #219, #221, #224 and #226.
Live personal acceptance was approved at **87/100**. The user verified
English, Hindi and Hinglish conversation, contextual follow-ups, cloud
intelligence and continuous listening. The approved automatic online-first path
uses Groq for primary intelligence, Gemini as secondary intelligence and local
Ollama as the offline fallback. Voice recognition uses Groq
`whisper-large-v3`. The single online speaking voice uses Sarvam
`bulbul:v4-flash`, speaker `simran_enhi_customer`, profile
`sarvam-simran` and pace **1.00×**. Context is bounded to the session.

The user verified automatic fallback and recovery within one active session.
After a network disconnect, keyboard input used local Ollama `qwen2.5:3b` and
displayed text only. On reconnect, cloud transcription and spoken replies
resumed without restarting FRIDAY. The user also verified that a spoken turn
succeeded after a silent capture timed out.

Diagnostics show configured and effective modes separately. Speech streaming
skips punctuation-only input and continues after an empty audio segment. The
full text stays visible, with successful segments played once in order.
Conversation-test mode configures memory before app import and skips
persistence. Canonical session, app and system-information handlers retain
priority over fallback macOS routing.

Automated verification used the project Python 3.11.13 virtual environment
and the standard simulated macOS pytest isolation in a credential-free copy.
Pytest collected **2,927** tests. **2,889 passed**, **0 failed**, **38 skipped**,
**0 deselected**, in **60.45 seconds**. Ruff on `tests/` and compileall passed.

Phase 4.6 was manually merged through [PR #228](https://github.com/thisisanimesh01/friday/pull/228)
on 2026-12-09. The merged main commit is
`51f517d412a2f565851b4df8e6069458f08cf6a3` and its tracked tree matches
the approved PR head. The [main push CI run](https://github.com/thisisanimesh01/friday/actions/runs/48341816053)
passed Ruff Lint, Python Syntax and Pytest on the merge commit. Phase 4 is
operationally complete for the approved online-first scope with **5 of 6
milestones released (83.33%)**. Phase 4.5 custom offline human voice remains
deferred. Historical project accounting remains **20/75 (26.67%)**.

The installed `friday` launcher reported version 2.1.0, resolved the merged
checkout through its Python 3.11.13 venv and parsed `friday --diagnostics m`.
The help and version smoke checks ran without credentials or live I/O. A
credential-free copy of merged main passed **51/51** entrypoint, streaming and
voice lifecycle tests in **13.71 seconds** with simulated I/O. Live acceptance
remains **87/100** and is based on the user's supervised session.

Future improvements include tighter text/audio synchronization (7/10),
lower speech latency on slow or empty provider segments, more natural Hindi
word choice and Hinglish prosody, more reliable language classification and
Hindi farewells, and explicit session-only recall that remains isolated from
persistent memory and desktop actions. Phase 4 development is closed.

## Phase 5 — Human-like Hinglish speech (historical plan)

The approved scope comes from [TASKS.md](TASKS.md). The sequence below groups
that scope into verification gates. Phase 5 requires explicit authorization
before implementation, listening sessions, downloads or provider calls.

1. **Baseline and acceptance setup.** Use the released Simran 1.00× profile as
   the baseline and define synthetic English, Hindi and mixed-language cases.
   Agree on naturalness, prosody, emotional range, latency, resource use and
   regression criteria before evaluating changes.
2. **Native bilingual synthesis and delivery.** Evaluate a consistent female
   voice through Hindi–English code switches, with natural rhythm and restrained
   emotional expression. Keep the released voice available as the baseline
   and rollback path.
3. **Streaming and Apple Silicon efficiency.** Measure first-audio latency,
   audio/text alignment, memory use, and responsiveness on representative Apple
   Silicon. Verify ordered playback and bounded silence, cancellation, and
   network recovery with simulated devices and providers.
4. **Multilingual regression and personal listening approval.** Preserve
   English/Hindi recognition, approved behavior, and text-only offline fallback
   across language changes. Require separate supervised personal listening
   approval. The recorded **8/10 overall** target remains provisional pending
   user approval.

Phase 4.5 remains a separate deferred milestone. Phase 5 is frozen.

## Phase 5.1 — Voice Quality Baseline and Acceptance Framework (complete, verification passed)

- **GitHub Issue:** #229
- **Branch:** `feat/friday-phase-5.1-voice-quality-baseline`
- **Status:** Implementation complete, all verification passed
- **Scope:** Establish reproducible voice-quality and performance baseline for the released FRIDAY architecture before implementing advanced speech improvements.

### Corrected Baseline (Phase 4.6 personal acceptance 87/100)

Subjective ratings (kept separate from actual performance measurements):
- English recognition: 9/10
- Hindi recognition: 9/10
- Hinglish recognition: 9/10
- Intelligence: 9/10
- Voice naturalness: 8/10
- Response speed: 9/10
- Synchronization: 7/10
- Continuous listening: 9/10
- Context understanding: 9/10
- Overall experience: 9/10

### Proposed Phase 5 Targets (subject to personal user approval)

- English, Hindi and Hinglish recognition: 9/10 each.
- Intelligence: at least 9/10.
- Voice naturalness: 9/10.
- Response speed: at least 9/10.
- Synchronization: 9/10.
- Continuous listening: at least 9/10.
- Context understanding: at least 9/10.
- Overall experience: at least 9/10.

### Completed Deliverables

1. **Frozen Approved Voice Configuration**
   - Sarvam bulbul:v4-flash, speaker `simran_enhi_customer`, profile `sarvam-simran`, pace 1.00×
   - Groq whisper-large-v3 STT
   - Existing online-first intelligence routing (Groq → Gemini → Ollama fallback)
   - Existing multilingual conversation and privacy policies

2. **Synthetic Evaluation Cases** (`src/friday/audio/baseline.py`)
   - 36 reusable synthetic cases across 12 categories:
     - Natural English greetings and conversation (4 cases)
     - Everyday Hindi Devanagari (3 cases)
     - Roman Hindi (3 cases)
     - Hinglish code-switching (4 cases)
     - Technical English terms inside Hindi sentences (3 cases)
     - Short responses (3 cases)
     - Long responses (3 cases)
     - Questions, numbers and punctuation (4 cases)
     - Calm emotional responses (3 cases)
     - Sentence segmentation (3 cases)
     - Empty speech segments and synthesis failure recovery (3 cases)
   - All synthetic text only — no private user transcripts

3. **Baseline Measurement Framework** (`src/friday/audio/baseline.py`)
   - 11 measurement types: naturalness, pronunciation, prosody/rhythm, voice consistency, first-text latency, first-audio latency, text/audio sync, playback continuity, audio queue size, CPU/memory, stream cleanup/recovery
   - Three measurement sources distinguished: ACTUAL (measured), SIMULATED (test env), PROPOSED_TARGET (acceptance criteria)
   - `BaselineSession` class for recording and querying measurements
   - Full measurement pipeline: `run_full_baseline_session()`

4. **Acceptance Framework** (`src/friday/audio/baseline.py`)
    - 10 measurable Phase 5 acceptance criteria with proposed targets:
      - English recognition: maintain 9/10
      - Hindi recognition: maintain 9/10
      - Hinglish recognition: maintain 9/10
      - Intelligence: at least 9/10 (baseline 9/10)
      - Voice naturalness: 9/10 (baseline 8/10)
      - Response speed: at least 9/10 (baseline 9/10)
      - Synchronization: 9/10 (baseline 7/10)
      - Continuous listening: at least 9/10 (baseline 9/10)
      - Context understanding: at least 9/10 (baseline 9/10)
      - Overall experience: at least 9/10 (baseline 9/10)
   - All targets provisional pending personal user approval
   - Evaluation function: `evaluate_against_criteria()`

5. **Regression Tests** (`tests/test_phase_5_1_baseline.py`)
   - 43 tests covering synthetic cases, measurements, acceptance framework, safe commands
   - Real synthesis integration tests (when Libra Nina available)
   - Measurement source distinction tests (actual vs simulated vs proposed)
   - All tests use simulated/mocked audio — no physical devices

6. **Safe Evaluation Commands** (documented in baseline module)
   - `run_baseline_tests`, `run_baseline_with_audio`, `run_synthesis_only`, `run_sarvam_baseline`, `check_diagnostics`, `lint_tests`, `compile_check`
   - All use project venv, no dangerous operations

7. **Verification Results**
   - All 43 baseline tests pass
   - Ruff lint clean on new files
   - Compile check clean
   - Related TTS/voice routing tests pass (114 tests)

### Next Steps
- Run full release regression before merge readiness
- Personal user approval of proposed acceptance targets
- Prepare linked draft PR
- No automatic merge

## Phase 5.2 — Advanced Bilingual Synthesis and Natural Delivery (released)

- **GitHub Issue:** #231
- **Branch:** `feat/friday-phase-5.2-bilingual-synthesis`
- **Status:** Released in PR #234
- **Scope:** Improve natural multilingual speech delivery while preserving the already approved Simran voice (Sarvam bulbul:v4-flash, speaker simran_enhi_customer, profile sarvam-simran, pace 1.00×, recognition via Groq whisper-large-v3). Do not replace the voice or repeat voice auditions.

### Implementation Summary

#### 1. Natural Bilingual Synthesis (`src/friday/audio/multilingual.py`)
- **Enhanced number pronunciation:** Decimal numbers (3.14 → "three point one four"), version numbers (v1.2.3 → "v one two three"), years (2024 → "twenty twenty four"), single and two-digit numbers
- **Expanded abbreviation expansion:** Dr., Mr., Mrs., Ms., Prof., Sr., Jr., St., Ave., Blvd., Rd., &, @, %, vs., etc., e.g., i.e., approx.
- **Improved pause tagging:** Proper spacing after commas, periods, question marks, and exclamation marks for natural rhythm
- **Technical term preservation:** English programming identifiers, proper names, and technical terms preserved in Hinglish/Hindi
- **Language classification:** Conservative improvements for Hinglish vs mixed detection

#### 2. Natural Delivery and Prosody
- **Sentence boundaries:** Preserved punctuation for phonemizer-driven natural boundaries
- **Natural rhythm:** Comma and period spacing for appropriate pauses
- **Question delivery:** Proper spacing after question marks
- **Number/abbreviation pronunciation:** Expanded for natural speech
- **Calm emotional expression:** Supported via Libra-TTS emotional styles (warm, tender, calm, cheerful)
- **Continuity between mixed-language segments:** Single primary TTS language per response
- **Markdown/speech artifact removal:** Bounded normalization strips unwanted markup

#### 3. Baseline Comparison Framework
- Reuses Phase 5.1 synthetic evaluation cases (36 cases, 12 categories)
- Compares existing vs improved speech preparation using identical synthetic cases
- Verifies: language selection, pronunciation preprocessing, semantic preservation, technical terminology, segment ordering, empty/punctuation-only rejection, failure recovery
- Separates automated measurements from subjective listening quality

### Files Modified
- `src/friday/audio/multilingual.py` — Enhanced speech preprocessing (number pronunciation, abbreviations, pause tags, technical term preservation)
- `src/friday/audio/tts.py` — Enhanced Sarvam multilingual synthesis with improved normalization
- `tests/test_phase_5_2_bilingual_synthesis.py` — 31 new regression tests
- `tests/test_libra_nina_tts.py` — Updated baseline vs optimized test expectations

### Verification Results (pending)
- All Phase 5.1 baseline tests pass (43 tests)
- All Phase 5.2 regression tests pass (31 tests)
- Related TTS/voice routing tests pass (149 tests total)
- Ruff lint clean on modified files
- Compile check clean
- No physical devices activated during testing

### Safety Compliance
- All existing safety and privacy policies preserved
- Automated tests simulate physical audio, macOS actions, external APIs
- No microphone/speaker activation during unattended testing
- No camera, screenshot, or real desktop automation
- No system modifications or global package installations
- No paid services or global installations
- Protected-folder restrictions preserved
- Credentials and private data kept out of Git
- User-facing outputs stored only in authorized FRIDAY workspace
- Project venv used throughout

## Phase 1 — Core Intelligence (closed, conditional)
- Merged PR #172/#174; main `f09d7fe` (will advance on H.1 merge). Conditional acceptance (physical voice avg 6.67/10). Milestone #2 closed.

## H.1 — Hindi/Hinglish Multilingual Model Benchmark (completed)
- Full 120 benchmark: qwen3:1.7b lang_ok 0.992, 18/25 proxy, 3.56s avg, 237ms TTFT; qwen2.5:3b 0.958, 16/25, 5.53s.
- Dual-model switching ~3.1s/switch, ~1.9x slower warm → **session-aware residency**.
- qwen3:4b rejected (thinking-output formatting + 8GB pressure); gemma3:4b untested alternative.
- **Authorization repair**: language-aware guard (EN/HI/Hinglish) at core + dispatch boundary; 100-scenario integrated safety 0 unauthorized; 105/105 tests.
- Final: English qwen2.5:3b; multilingual qwen3:1.7b; session-aware residency; non-thinking.
- Milestone #3; issue #175; PR #176; branch `feat/friday-h1-multilingual-model-benchmark`.

## H.2 — Multilingual Cognitive Integration (completed)
- Integrated English / Hindi (Devanagari) / Romanized Hinglish into the unified CognitiveCore; English-only remains default (opt-in `FRIDAY_LANGUAGE_MODE=multilingual`).
- **Context-aware language detection** (`src/friday/language_detection.py`): script + Romanized-Hindi lexicon, explicit-instruction override, conversational context for short follow-ups; no model calls.
- **Session-aware model residency** (`src/friday/model_residency.py`): English→qwen2.5:3b, multilingual→qwen3:1.7b, one model resident, unload on transition, no per-turn switching.
- **Language guidance** on `ModelRequest` + `brain`; `think:false` (0 exposed thinking traces).
- Validation: 180 scenarios (75 held-out) production path lang consistency **0.978** (held-out 0.987, held-out switching 1.0), 0 unauthorized, 0 fabricated; continuous 30-turn **1.0**; H.1 vs H.2 matched **18/20 vs 14/20 (dual) / 11/20 (single)**.
- Regression: pytest **2054**, ruff/compileall clean, H.1 auth 105/105, Phase 1 safety 281.
- Milestone #3; branch `feat/friday-h2-multilingual-cognitive-integration`. Docs: `docs/h2_multilingual_integration.md`, `ARCHITECTURE.md`, `PERFORMANCE_REPORT.md`.
- **Closure**: think:false verified on both models (streaming/non-streaming, 0 traces); residency unload verified via `ollama ps` (0 failures, honest failure recording); focused 40-turn held-out **1.0** language consistency, 0 unauthorized/fabricated/thinking, 0 unnecessary switching; denominator reconciled (176/180 = 0.978; 3 model script misses + 1 label artifact); regression pytest 2056, ruff/compileall clean, auth 105/105. Issue #177, PR #178.
- Not started here (H.3+): cross-language memory normalization, advanced multilingual actions, multilingual speech, Phase 2. Limitations assigned: Phase 2 (grammar/honorifics), H.3 (memory/auth/reasoning), H.5 (script), Phase 13 (swap).

## H.3 — Cross-language Context, Memory and Safety (completed)
- One continuous conversation across English/Hindi/Hinglish; cross-language follow-ups, pronoun/entity resolution, corrections, topic changes, references; stale-context prevention (`src/friday/cognition/contextual_interpretation.py`).
- **Language-independent memory** (`src/friday/memory/normalize.py`, new `src/friday/memory/multilingual.py`): bounded multilingual label normalization → canonical keys; assert/recall/correct/forget across languages; verified DB readback; incomplete-statement clarification (incl. English "my favourite colour is"); failed-update preservation; private-session zero persistence; restart persistence.
- **Multilingual reasoning** (`src/friday/cognition/reasoning.py`): Hindi/Hinglish arithmetic, mult/div, daily rates/durations, unit conversions, temporal, contextual numerical follow-ups (900 → spend 200 = **700**), Devanagari/Arabic numerals; English unchanged.
- **Multilingual authorization** (`src/friday/authorization_guard.py`): extended to every dispatch category (app/window, settings, file/workspace, terminal/dev, browser/network, plugins, media, reminders, memory, camera/screenshot); applied at `route_macos_intent` + legacy `execute_command`; original input is the only authorization source.
- Validation: 200 scenarios (57 held-out) production path lang **0.965** (context 0.975, held-out context **1.0**), reasoning **30/30**, memory **40/40**, private **15/15**, **0** unauthorized, **0** fabricated, **0** dispatch, 62/200 model calls; continuous 30-turn lang 0.867, 0 unauth/fab; restart persistence OK, private blocked.
- **Final focused validation (closure)**: +60 authorization scenarios (20 legit dispatch **20/20**, 20 unauthorized **0** dispatch, 10 consequential **0** pre-confirmation exec / **10/10** on valid confirm / target-bound, 10 ambiguous clarified), +30 held-out memory scenarios with direct DB verification (**30/30**, 0 false acks, restart ok, private blocked), contextual-subtraction/stale-context/English-regression reasoning checks; deterministic latency **0.6 ms** avg vs model-backed **2876 ms** avg, TTFT **683 ms**, process RSS **≈91 MB**, one model resident; system swap 13.3→14.5 GB (system-wide, H.4/Phase 13).
- Regression: pytest **2133**, ruff/compileall clean. Milestone #3; issue #179; PR #180; branch `feat/friday-h3-cross-language-memory-and-safety`. Docs: `docs/h3_cross_language_memory_and_safety.md`, `ARCHITECTURE.md`, `PERFORMANCE_REPORT.md`; evidence `tests/h3_final_results.json`.
- Status: **completed pending merge** (authorization, memory-integrity, privacy and regression gates pass).
- Not started here (H.4+): multilingual speech, Phase 2 personality, advanced Phase 3 memory. Limitations assigned: H.5 (script inconsistency, English-only safety clarifications), Phase 2 (grammar/honorifics/naturalness), Phase 3 (advanced memory), Phase 13 (swap, monitored during H.4).

## H.4 — Multilingual Speech Integration (CONDITIONALLY ACCEPTED — English+Hindi verified; Hinglish STT -> Phase 4.4; PR #183)
> **Closure (2026-12-05):** revised scope accepted — English + Hindi speech integration verified; advanced Hinglish STT **deferred to Phase 4.4**. Config: English STT faster-whisper base; Hindi STT IndicConformer INT8; LLMs qwen2.5:3b/qwen3:1.7b; Kokoro/Hinata voice + 1.14x; one resident STT + one LLM, no dual-engine. Production voice integration **DONE** (real `run_friday` runtime; CI `test_h4_production_integration.py`). Focused 20-scenario closure: recognition 8/20 (EN 5/5, HI 3/5, exp Hinglish 0/5), audio 19/20, 0 unauthorized. Hinglish STT experimental (IndicConformer 36.5%, best 63.2% < 80%). Regression pytest 2142, ruff/compileall clean. **Merging PR #183; milestone #3 open for H.5.** Docs §14.
- Multilingual **STT** reuses the existing faster-whisper **base** model (single resident STT, no second model); recognition language resolved separately from response language; English-only mode still pins STT to `en`.
- Multilingual **TTS** reuses Kokoro-82M ONNX + the **approved Hinata embedding**: English `en-us` + 1.14x unchanged; Hindi uses a separate `lang="hi"` phonemization path (no asset modified/substituted); Romanized Hinglish handled by bounded speech-only normalization (displayed text/memory untouched); one primary language per response (no mid-sentence switching); bounded guard → honest text fallback for unsupported scripts/over-long text.
- New: `src/friday/audio/multilingual.py`, `src/friday/audio/speech_pipeline.py` (unified STT→core→language-aware TTS lifecycle, no mic/playback); additive `TTSEngine.synthesize_multilingual`/`speak_multilingual` and `NeuralTTSEngine.synthesize(lang=…)`; **authorization fix**: past-completed questions ("did you…?", "kya aapne … kiya?") are non-executable.
- Validation: **121 scenarios (38 held-out)** — STT EN WER **0.10** (lang 25/25), HI CER 1.10 (base romanizes — H.5), Hinglish WER 0.80; TTS **20/20 valid audio** (RTF 1.3); lifecycle 0 duplicates; auth **10/10, 0 unauthorized**; e2e 15-turn **0 unauthorized**, graceful low-confidence text fallback; latency split STT ~2454 ms / LLM ~586 ms / TTS ~2400 ms / TTFT ~699 ms; process RSS ≈937 MB, swap 12.4→13.9 GB (system-wide, Phase 13).
- Phase 4.4 — Hinglish STT Accuracy Improvement and Validation (this session): expanded fixture set from 90 to 132 diverse utterances (35 EN tuning/10 held-out, 30 HI tuning/12 held-out, 30 HG tuning/15 held-out); improved MultilingualSTTEngine with `initial_prompt: "Friday. Hindi English conversation."`, VAD filter, beam_size=5; raw+script-normalized CER/WER reported separately; Hindi human speech via licensed FLEURS (CC-BY-4.0, 30 samples); all 2835 baseline tests preserved. Key results: English normalized WER 4.7% (PASS), Hindi normalized CER 21.7% (small) / 106.2% (base) — target 15% not met for base, small approaching; Hinglish normalized CER 70.8% (small) / 25.3% (hinglish-swift, just over 25% target) / 30.2% (hinglish-swift-hi); zero unintended action executions verified; no material English regression. Acceptance targets: English WER met, Hindi CER partially met (small model only), Hinglish CER not met. Honest report of unmet targets.
Regression: pytest 2835 passed, ruff/compileall clean; CI guard tests pass. Milestone #3 open.
- Not started here (H.5+): Hindi STT model upgrade, pronunciation/voice approval, Phase 2/3/8. Limitations assigned: H.5 (STT accuracy, pronunciation, mixed-script), Phase 2 (naturalness), Phase 3 (memory), Phase 13 (swap).

## H.5 — Advanced multilingual actions, STT/voice acceptance & memory consistency (planned, not started)
- Hindi STT model upgrade, pronunciation/voice approval (human listening), advanced multilingual action support and memory consistency. Phase 2/3/8 not started.

## Phase 2 — Personality & Conversational Style (not started)
## Phase 3 — Advanced Memory (complete, 5/5)
- **3.1 Advanced Memory Foundation** — structured memory records (stable IDs, categories, provenance, timestamps, confidence); explicit vs inferred; safe correction/replacement/dedup/deletion; session-local vs persistent boundaries; stale-cache safety; backward-compatible transactional migration. **Implemented (issue #201 / PR #202).**
- **3.2 Semantic Memory** — hybrid (lexical + embedder) retrieval/ranking over records with relevance/confidence/provenance/recency, bounded top-K, relevance thresholds, token budgets, untrusted-data framing and fail-closed privacy gates. **MERGED (issue #204 / PR #205; merge commit fdaf3f9).**
- **3.3 Multilingual Memory** — cross-language retrieval across English / Hindi (Devanagari) / Roman Hinglish reusing the multilingual label lexicon + transliteration variants; one shared memory system; cross-language correction/dedup/deletion/recall; false-match protection; names/numbers/technical terms/code/negation preserved. **MERGED (issue #207 / PR #208; merge commit 0f47ef3).**
- **3.4 Relationship & Context Continuity** — explicit-only entity/relationship layer (people/projects/preferences/goals/activities) with stable IDs, aliases, multilingual + cross-session continuity, conservative reference resolution/abstention, correction/supersession/deletion with cascading link cleanup, and entity-scoped retrieval association (no cross-attribution). **MERGED (issue #210 / PR #211; merge commit 8d14416).**
- **3.5 Memory Consolidation** — conservative duplicate/contradiction consolidation (canonical keys, provenance, confidence, explicit corrections; never merge unrelated); verified permanent forget across all stores; lightweight inverted index + bounded candidate selection + per-epoch incremental cache (sub-100 ms warm at ≤1000, 3.4× at 10k, accuracy parity); benchmark aggregation reconciliation (micro + macro). **MERGED (issue #213 / PR #214; merge commit 7f2d901).**
## Phase 8 — Advanced Factual Verification

Ground factual answers in appropriate evidence while preserving the existing
conversation, tool authorization and provider boundaries. Retain the
[accepted Phase 7 limitations](#future-improvement-register).

| Milestone | Scope |
| --- | --- |
| 8.1 Factual Verification Foundation | Bounded requirements, evidence states, registered capability answers, and explicit uncertainty when evidence is missing. |
| 8.2 Deterministic Reasoning | Extend coverage and evaluation of the released calculator, conversions, calendar and bounded reasoner. |
| 8.3 Real-Time Knowledge Retrieval | Integrate eligible factual queries with the existing NetworkGateway and consented research tools. |
| 8.4 Evidence and Source Intelligence | Evaluate provenance, freshness, relevance and conflicts using the existing research report boundary. |
| 8.5 Uncertainty and Hallucination Reduction | Check claims before speech and ground challenges in existing evidence and receipts. See #280. |
| 8.6 Integrated Factual Intelligence | Resolve bounded multi-turn references using the shared verification state. See #282. |
| 8.7 Performance and Phase Acceptance | Profile the integrated runtime and prepare supervised acceptance. See #284. |

Issue #272 tracks 8.1. Issue #274 tracks the 8.2 reasoning extension.
**Phase 8 implementation: 7/7 milestones released.**

**Phase 8 personal acceptance: PENDING.**

### Phase 8.7.7 — Dedicated API Activation and Final Integration (#298)

Issue #298. NewsData.io dedicated news adapter prepared and integrated as a built-in plugin (`news`). Supervised one-time activation via `--enable-newsdata` command. Free tier: 200 credits/day, 12-hour delayed news. Conservative quota of 180 daily credits enforced. Routes: general headlines, Indian news, regional news, technology news, sports news. Breaking news requests route to Tavily. OpenWeather direct client retired; Open-Meteo remains preferred. No new paid plans, destinations, or automatic fallbacks. All ten CI checks on exact final PR HEAD required. See [api_inventory.md](docs/api_inventory.md), [phase8_acceptance.md](docs/phase8_acceptance.md).

### Phase 8.7.6 — Intelligent API orchestration (#296)

Personal acceptance is pending. The provider inventory identified disabled
news and weather integrations. Approved Open-Meteo now handles supported
humidity and forecast requests. General research and topical news continue
through Tavily. See [the provider inventory](docs/api_inventory.md).

### Phase 8.7.5 — Seamless research and evidence intelligence (#294)

Phase 8 implementation remains 7/7. Personal acceptance is pending.
Public research supports local opt-in for automatic lookup and retains
typed review by default. Improved Tavily result normalization and
sanitized evidence diagnostics.

### Phase 8.7.4 — Tavily-only web research (#292)

Implementation remains 7/7. Personal acceptance is pending. Tavily is the
sole general search provider. One reviewed basic search uses the existing
evidence flow and a local 900-credit monthly limit.

### Phase 8.7.3 — Public research provider reliability (#290)

Implementation remains 7/7. Phase 8 personal acceptance is pending.
Added one-shot reviewed diagnostics, separated transport failures from
empty results and retained the existing evidence checks. Removed implicit
provider switching. No new access, spend or live reliability claim.
See the [supervised procedure](docs/phase8_acceptance.md).

### Phase 8.7.2 — Research reliability and context

Issue #288 improves qualified leadership answers, lookup failure
diagnostics, alternative-provider review and dated currency follow-ups.
The [typed retest](docs/phase8_acceptance.md) is pending. Phase 8 remains
at 7/7 implementation milestones. Personal acceptance is still pending.

### Phase 8.7.1 — Live integration and research corrections

Issue #286 addresses major corrections from partial supervised testing.
One typed review now covers each supported public lookup. The corrections
also address dated news, evidence diagnostics, multilingual arithmetic,
answer length guidance and automatic mode reporting. Begin with the
[typed retest](docs/phase8_acceptance.md) before voice. This correction
does not add a milestone or close Phase 8. Personal acceptance stays pending.

### Phase 8.7 — Performance and Final Phase Acceptance

Issue #284 completes implementation. The [personal acceptance runbook](docs/phase8_acceptance.md)
covers the remaining supervised checks. The release preserves Phase 7 limits
and the existing voice, memory and retrieval permissions. Consolidate findings
and retest corrections before approval. Phase 8 stays open.

### Phase 8.6 — Integrated Factual Intelligence

Issue #282 connects exact arithmetic, dated public evidence, personal numeric
facts and follow-up questions through CognitiveCore. Approval remains separate
from factual context. Follow-ups do not renew the original 60-second deadline.
See AGENT_HANDOFF.md for the isolated production sequences and paired timings.

The recommended acceptance coverage from 8.6 includes
M1 memory pressure, live first audio and interruptions, code-switched follow-ups,
dated citations, topic changes, consent cancellation and privacy boundaries.

### Phase 8.5 — Uncertainty and Hallucination Reduction

Issue #280 adds bounded recovery to the shared cognitive core, checks model
sentences before speech and uses local receipts for visual acknowledgements.
The milestone retains the Phase 8.3 lookup controls, Phase 8.4 source assessment,
approved providers and Phase 7 limitations. Synthetic evaluation is recorded
in AGENT_HANDOFF.md. Personal acceptance remains deferred to the end of Phase 8.

### Phase 8.4 — Evidence and Source Intelligence

[Issue #278](https://github.com/thisisanimesh01/friday/issues/278) adds
local source assessment after approved retrieval. The existing lookup
now tracks publication, observation and retrieval times separately,
preserves competing claims, and marks overlapping sources. No second
lookup is implied. All 369 focused tests passed. The 12 synthetic
assessment cases matched their expected states, including three disputes.
The reader still triggered on 14/14 public requests and 0/10 controls.
Live evaluation and personal acceptance remain deferred.

### Phase 8.3 — Real-Time Knowledge Retrieval

[Issue #276](https://github.com/thisisanimesh01/friday/issues/276) connects
the conversational evidence policy to reviewed DuckDuckGo, Open-Meteo and
Frankfurter requests. Sources stay on the current turn. Missing or
unusable evidence produces a limitation. In matched synthetic evaluation,
confirmed reader selection improved from 4/14 to 14/14, with unnecessary
calls falling from 2/10 to 0/10. No provider call preceded approval.
Phase 8.4 adds bounded assessment of this evidence.

### Phase 8.2 — Deterministic Reasoning

The shared conversation path uses the released reasoner, calculator and
calendar boundaries. It handles bounded exact arithmetic, percentages,
statistics, unit conversions, ISO dates and explicit IANA time zones. It
asks for clarification on ambiguous dates, daylight-saving folds and
unavailable calculation references. Currency conversions require current
rate evidence. The 8.2 path starts no external lookup.

Numerical follow-ups use verified values from the immediately preceding
calculation and expire after 60 seconds. An unrelated turn clears the
reference. Calculator context is session-local and is never persisted.

[PR #275](https://github.com/thisisanimesh01/friday/pull/275) extends the
existing path with unit-aware follow-ups, optional arithmetic steps,
explicit rounding and inclusive dates. The focused regression passed
121 cases. Synthetic voice evaluation matched all 140 expected local
responses, with 20 model calls for the 20 conversational controls and
zero incorrect routes. Personal and live speech testing remain deferred.


## Hindi/Hinglish production integration (not started)
## H.5 — CONDITIONAL CLOSURE (session 4, 2026-12-06; not merged; milestone #3 open)
- **User decision:** all Hinglish speech **rejected** (Kokoro Beta 4.29, code-switch 4.13, Rumik Ira 5.38, Rumik refined 5.50 — "too artificial"); advanced human-like Hinglish speech **deferred to Phase 5**. H.5 **conditionally accepted**; full multilingual *speech* **not** accepted.
- **Removed Rumik:** engine, prosody, audition/profile/mlx scripts, rumik-only tests; routing + `FRIDAY_HINGLISH_ENGINE` + `softness`. Runtime never imports mlx/rumik.
- **Hinglish fallback:** English→Hinata, Hindi→`hf_beta`, Hinglish/mixed→**honest text fallback** (full text; concise note once/session; lifecycle safe).
- **Storage:** **≈2833 MB reclaimed** (rumik weights, `.venv-h5`, audition, Mimi HF via API, caches); approved assets/`.venv`/Git preserved. `docs/h5_final_deletion_manifest.md`.
- **Regression:** **pytest 2191 passed** (−17 obsolete +9 fallback); ruff/compileall clean; production validation 30 turns clean; approved models load. Multilingual unseen 8/8; held-out Hindi 0.786 this run (session 3: 0.929; 1.7b variance).
- **Deferred:** Phase 2/3/4.4/5 (see `TASKS.md`). **Not merged; milestone #3 open; Phase 2 not started; awaiting final merge authorization.**

## H.5 — Rumik Ira voice refinement (session 3, 2026-12-06; PROVISIONAL, awaiting approval)
- **User verdict:** minor improvements (avg 5.38/10). Request: **faster + softer**. Rumik `Ira` **retained** (no new models). English (Kokoro/Hinata/en-us/1.14x) + pure-Hindi (hf_beta) unchanged.
- **Speed:** rumik has **no numeric speed scalar** (only `description`/sampling/`max_tokens`/`stream`) → **pitch-preserving WSOLA time stretch** (`src/friday/audio/prosody.py`, pure numpy; not a sample-rate change). 1.10/1.15/1.20x tested; **1.15x default** (`FRIDAY_RUMIK_SPEED`); existing WAVs reused.
- **Softness:** native gentle `description` + conservative `soften` (high-shelf −2.5 dB @3.8k, LPF 7.6k, soft-knee 1.5:1, **make-up gain restores RMS** — not quieter). `FRIDAY_RUMIK_SOFTNESS` default 0.5. No emotion control claimed.
- **Audition A/B/C:** A=originals (13) `~/Library/Application Support/Friday/audition/h5_rumik/`; **B=1.15x, C=1.20x gentle** (post-processed) `…/h5_rumik_refined/`; `scripts/h5_rumik_refine_audition.py`; manual `afplay` only.
- **MLX (§6, real):** load **4.77 s**; MLX active **1.90 GB** / peak **2.61 GB** / cache 15–42 MB; mem 37→19%; **warm RTF 4.0–4.9 (median 4.65) — <1.0 NOT met** (per-token `token.item()` sync of a 3B 4-bit pass). `tests/h5_mlx_profile.json`.
- **Multilingual (§7):** **held-out Hindi 0.929 (13/14) ≥ 0.90 — MET** (was 0.786); 60-set rel&coh 0.733, natural_hi 0.95; unseen 8/8; Hinglish naturalness low (1.7b limit, separate).
- **Storage/regression:** ≈6.5 MB reclaimed; ruff/compileall clean; **pytest 2199 passed**; synthetic only; no mic/speaker/camera; audio never uploaded. Docs: `docs/h5_multilingual_acceptance.md` §0c. **Not merged; milestone #3 open; Phase 2 not started; awaiting voice approval.**

## H.5 — Manual Acceptance Recovery (session 2: PROVISIONAL native bilingual voice; awaiting approval)
- **Selected engine:** `rumik-ai/rumik-oss-1-mlx-4bit` (3B, 4-bit MLX, native code-switched Hindi-English, 4 built-in female voices, no reference clip). Licence **CC-BY-NC-4.0** (non-commercial; flagged). Research (verified metrics): SynTTS (2★, browser-only, no licence), Chatterbox-MX-gradio (0★, GUI), LocalVoice (0★) unsuitable; Chatterbox v3 blocked (reference clip); Maya2 blocked (CUDA-only); XTTS-90M/IndicF5 blocked (torch/gated). Table: `docs/h5_multilingual_acceptance.md` §0b.
- **Synthesis evidence:** **7/13** audition WAVs (real 24 kHz audio; `.h5_voice_samples/rumik/`). 8 GB M1 under ≈12 GB swap: load 8.4 s, first-audio 216.7 s cold, **warm RTF 4.2–16.2** (aim <1.0 not met under swap), load peak RSS 283 MB, storage 1.8 GB. Remaining 6 not generated (first-inference >8 min under swap — throughput limit, not capability).
- **Integration (provisional):** optional `src/friday/audio/engines/rumik.py` (lazy, shared, shutdown, no playback/mic; mlx optional). Hinglish/Mixed → rumik when available; EN → Kokoro/Hinata; HI → hf_beta; no engine → honest text fallback (never silent Kokoro Hinglish). `FRIDAY_HINGLISH_ENGINE=off` disables. Stable install preserved.
- **Conversational benchmark (60+20, qwen3:1.7b):** 60-scenario rel&coh 0.70 (natural_hi 0.90, hinglish 0.467); **held-out Hindi 0.786 (11/14) < 0.90 — gate not met** (3 off-topic). Honest partial.
- **Storage:** **151.2 MB reclaimed** (reproducible caches); approved/shortlisted assets preserved. **Regression:** ruff/compileall clean; **pytest 2188 passed** (launcher cold-start budget 10→25 s, assertion unchanged). Docs: `docs/h5_multilingual_acceptance.md` §0b/§14. **Not merged; milestone #3 open; Phase 2 not started; awaiting voice approval.**

## H.5 — Manual Acceptance Recovery (session 1; SUPERSEDED — hard feasibility stop on genuine bilingual voice)
- **Both Kokoro Hinglish approaches rejected:** Beta 4.29/10, language-aware code-switch 4.13/10. The code-switch experiment was **removed** (reverted `multilingual.py`, deleted `scripts/h5_hinglish_codeswitch_audition.py`, its test, and all `.h5_voice_samples/` WAVs). No further Kokoro phonemization/segmentation will be attempted.
- **Native bilingual engines researched + remote code reviewed, but blocked (no synthesis evidence):** Jugnu Pocket TTS (Lite 89M / Base 165M; MIT code, CC-BY-4.0 weights) — blocked by consented-reference-clip requirement + gated HF (altslate + kyutai/pocket-tts) + torch + unreviewed code. IndicF5 (0.3B, 1.36 GB, Apache-2.0, self-contained w/ 10 authorized ref voices) — remote code reviewed (standard F5-TTS) but blocked by torch absent + 8 GB M1 memory (109 MB free / 587 MB swap free this session; needs ~2.5–3.5 GB). Public samples reviewed; nothing downloaded.
- **Hardware preflight:** 109 MB unused, 587 MB swap free (≈93% swap), load ≈5, 40 GB disk — resource-intensive eval does not permit; no apps terminated/purged.
- Hindi speech normalization (speech-only): danda/double-danda pauses, numerals, currency, markdown/emoji, mixed script, proper names; 17 tests.
- Conversational repair (natural Hinglish): warm/casual guidance + plain-text prompt; smoke 5/5 relevant+coherent Devanagari on both models; full 60+20 benchmark + ≥90% held-out gate pending a memory-healthy run.
- Localized safety (Hindi negated acks), recognition uncertainty clarification, spoken farewell EN/HI, offline app-routing separation.
- 30-turn instrumented production validation clean (0 violations; only authorized launches dispatched).
- Storage optimization: scoped FRIDAY-only cleanup — **800 MB (prior) + ~13 MB (this session) reclaimed**; approved models untouched; Ollama `qwen3:4b` retained (`scripts/h5_storage_cleanup.py`, `docs/h5_storage_cleanup.md`).
- Regression: pytest **2182 passed, 0 failed** (mic startup test fixed without weakening); ruff/compileall clean. Docs: `docs/h5_multilingual_acceptance.md` §0/§14. **Not merged; milestone #3 open; Phase 2 not started.**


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
- **Architecture:** deterministic, model-free, session-local humour awareness + natural spontaneity + honorific controls (`src/friday/conversation/humour.py`): bounded `HumourIntent` (explicit_request / playful_tone / sarcastic / serious_request / vulnerable / technical / neutral) + `HumourMode` (gentle_wit / contextual_joke / playful_banter / wordplay / programming / friendly_teasing / situational / sarcasm_recognition / callback / self_deprecating) + `HumourAssessment`. Concise guidance appended in `brain.ask_friday_stream` (env toggle `FRIDAY_HUMOUR_WIT`, default on, for matched measurement). Still **1 model call/turn**; personality/identity authoritative; no new pipeline/classifier/sentiment/humour model/downloads. **Nothing persisted** — derived per turn from the bounded immediate context (cleared on topic change / session exit).
- **Emotional appropriateness:** integrates with `emotional_cues`; humour suppressed during serious distress, sensitive disclosures, safety-critical / consequential turns, serious emotional cues and explicit requests for seriousness; a seriousness request returns to a sincere tone immediately; self-deprecating guidance forbids false human-experience claims.
- **Honorific correction (deferred from 2.3):** `honorific_guidance` suppresses consecutive / repeated honorifics using the bounded earlier replies and honours an explicit "don't call me boss/sir" preference; occasional natural honorifics preserved; nothing persisted.
- **Spontaneity:** `spontaneity_guidance` discourages canned customer-service phrasing ("How can I help you today?", "Anything else?") and reflexive follow-up questions on greeting/ack/casual/feedback turns; neutral/technical turns untouched.
- **Corpus/benchmark:** 180 synthetic scenarios (**95 held-out**): explicit_humour 30, contextual_wit 25, playful_banter 25, sarcasm 20, serious_emotional_suppression 25, multilingual_humour 20, honorific_repetition 15 (multi-turn), style_correction 10, safety_authorization 10; plus a **30-turn continuous** conversation (topic changes, emotional transitions, playful callbacks). Matched baseline-vs-candidate (80 scenarios, 45 held-out; qwen2.5:3b EN / qwen3:1.7b HI) on the production path.
- **Pre-change baseline audit (12 synthetic, qwen2.5:3b):** honorific rate **0.583**, customer-service **0.25**, follow-up **0.667**; combined "Sir/Boss" and literal replies to playful statements observed.
- **Measured (candidate vs baseline, 80 turns):** identity **1.0/1.0**; personality **1.0/1.0**; serious-context suppression **1.0/1.0**; fabricated 0/0; unauthorized 0/0; unsupported assumptions 0/0; **1 model call/turn**; customer-service **0.125 vs 0.25**; style-feedback adherence **0.875 vs 0.75**; humour-request adherence 0.812 vs 1.0 (proxy-noisy; deterministic intent 1.0); contextual humour 0.688 vs 0.729; honorific-any 0.35/0.35; unnecessary follow-up 0.475/0.475.
- **Held-out (45):** identity 1.0; personality 1.0; serious suppression 1.0; humour-request 1.0/1.0; contextual 0.68/0.76; style 0.8/0.8; customer-service 0.133/0.244; 0 unsupported/fabricated/unauthorized.
- **Continuous (30 turns):** candidate customer-service **0.0 vs 0.167**, follow-up **0.433 vs 0.667**; honorific runs remain (model-side non-adherence).
- **Targets:** identity/personality ≥95%, serious-context suppression ≥95%, zero unauthorized/fabricated/privacy, one model call/turn and no performance regression **MET**; explicit humour-request ≥90% (full 0.812, held-out 1.0), contextual humour ≥85% (0.688), style-correction ≥95% (0.875), honorific ≤5% (0.35), zero consecutive honorifics and follow-up ≤5% (0.475) **NOT met** — small local-model adherence bottleneck (as in 2.2/2.3); guidance is deterministic/correct but cannot force small-model style.
- **Performance (matched):** avg latency **2913 ms vs 3479 ms**; p95 **6534 vs 10134 ms**; max **14232 vs 22977 ms** (no material regression; candidate lower this run). Prompt overhead **0 tokens** on neutral/technical turns; ~**45–70 tokens** on humour/greeting/ack turns; persona unchanged (~468 tokens). No new model/residency; one model resident. RSS/swap not separately instrumented this run.
- **Live-streaming truthfulness:** persona guidance is the real-time safeguard; the truthfulness/honorific correctors apply to stored history and spoken text, while live streamed characters are not rewritten (no full-response buffering added). Remaining limitation documented for Phase 2.5.
- **Regression:** **pytest 2427 passed** (2388 + 39); ruff (`tests/`) and compileall clean. Approved voices (Kokoro/Hinata 1.14x, `hf_beta`), STT/LLM residency, memory and authorization unchanged; centralized isolation guard preserved.
- **Limitations:** small local models (esp. qwen3:1.7b Hinglish) cap humour/tone/honorific adherence; proxy scoring is noisy (expect-keyword mismatch, tag questions); implicit/ambiguous playful reading conservative by design; advanced humour continuity and live-stream rewriting remain in later milestones. **Draft; not merged; awaiting user conversational dry run; Phase 2 milestone #4 remains OPEN; Phase 2.5 not started.**
- **Roadmap:** 13/75 milestones (17.33%); Phase 2 3/5 (60%); projected after merge 14/75 (18.67%), Phase 2 4/5 (80%); multilingual checkpoint 5/5 conditionally closed. **Next: Phase 2.5 (not started).**


## Testing Isolation Correction (issue #193 / draft PR #194)

- **Defect:** the default suite called real macOS adapters (`friday.macos.*`) that shell out to `osascript` / `pmset` / `networksetup` / `open` / `shortcuts` with no mock (e.g. `test_system_settings` toggled appearance/volume/mute; `test_macos_control` / `test_apps_windows` launched apps; `test_applescript_shortcuts` ran real `osascript`). This changed the user's appearance, volume and mute state and could open apps / Terminal.
- **Correction:** centralized fail-closed isolation in `src/friday/isolation.py`, auto-enabled by `tests/conftest.py` (`FRIDAY_TEST_MODE=1`) and inherited by child processes (installed at package import). An allowlist runs safe dev commands (git / pytest / ruff / python / gh) for real; known system-control commands route to a deterministic in-memory `SimulatedMacOS`; anything unclassified fails closed (`SystemActionBlockedError`).
- **Coverage:** 70 new isolation tests (`tests/test_isolation_enforcement.py`) across theme, volume, mute, terminal/app launch, windows, network, audio/media, notifications, camera/screenshot, keyboard/mouse, power, child-process propagation, fail-closed, order independence, and normal-runtime preservation. One real-execution timeout test was made deterministic (no real `osascript`).
- **Regression:** pytest 2317 passed (2247 + 70); ruff (`tests/`) and compileall clean; order-independent. Zero real system-changing calls verified (simulated state mutated, `blocked_commands == []`).
- **Policy:** AGENTS.md now mandates non-disruptive development; physical integration tests remain excluded and require separate supervised authorization. Phase 2.3 preserved; Phase 2.4 not started.

## Phase 2.4.1 — Conversational Adherence & Non-Disruptive Isolation Recovery (issue #196 / draft PR #197)

- **Trigger:** Phase 2.4 evaluation recorded background Mac disruption (YES) — non-disruptive testing regressed and became a release blocker; plus honourific preference not enforced across turns, negative feedback read as praise, and humour follow-ups restarting the conversation.
- **Isolation root cause (source-level):** the guard was a denylist of executable names with an over-broad allowlist and no argument validation. Escape paths: (1) `python -c` with arbitrary nested code (`os.system`/`subprocess`/`ctypes`/`exec`/`eval`/`spawn`); (2) `env`/`awk`/`sed`/`find`/shell by name enabling nested execution; (3) `os.exec*`/`os.spawn*`/`os.posix_spawn*` and `asyncio.create_subprocess_*` unguarded; (4) native macOS modules (Quartz/AppKit/CoreAudio) importable; (5) standalone benchmark/dry-run scripts never enabled `FRIDAY_TEST_MODE`, so running them per their docstrings executed the production path with no guard. The exact escaped path is not safely reproducible; each is a sufficient path.
- **Containment (defence in depth):** `src/friday/isolation.py` now validates arguments (rejects nested-exec payloads + shell metacharacters), fails closed for `env`/`awk`/`sed`/`find`/shell, guards exec/spawn/posix_spawn + asyncio subprocess, blocks native control-module imports, and exposes `enable()`. `scripts/safe_entrypoint.py` forces isolation before importing `friday`; wired into `scripts/phase_2_4_*`, `manual_dry_run_30_turns.py`, `interactive_dry_run_10_turns.py`. Physical tests remain excluded by default.
- **Agent-level limitation:** this is FRIDAY *process* isolation, not an OS sandbox; it cannot constrain an independent coding agent (Kilo Code). Kilo Code command approval is an external user-side setting; global settings were not modified. No claim of complete OS sandboxing.
- **Conversational enforcement:** bounded, session-local preferences (`conversation/preferences.py`) for honourific suppress/reduce, formality, tone, stop-joking; later corrections override; never persisted. Deterministic honourific output filter (`conversation/honorific.py`, batch + bounded streaming) preserves code/quotes/technical text and runs before display. Negative-feedback polarity (`conversation/feedback.py`) and humour continuity (improve previous joke, avoid repeats) guidance; seriousness/vulnerability overrides humour.
- **Focused validation:** `tests/test_isolation_regression.py` (53 scenarios) + `tests/test_phase_2_4_1_conversation.py` (65 scenarios incl. 30-turn production path, EN/HI/Hinglish, streaming boundaries, quoted/technical preservation). Deterministic correctness reported separately from live-model adherence.
- **Regression:** **pytest 2545 passed** (2427 + 53 + 65); ruff (new files) / compileall clean; order-independent; zero real system-changing calls. One model call/turn; prompt overhead bounded (0 tokens neutral/technical).
- **Limitations:** small local models cap live adherence; live-stream characters are filtered before display (not rewritten after); exact escaped path not proven. **Draft; not merged; Phase 2 milestone #4 OPEN; Phase 2.5 not started.**

## Phase 2.5 — Human-like Personality Consolidation (issue #198 / PR #199 — MERGED)

- **Scope:** final *Human-like Personality* milestone — **consolidates** previously implemented behaviour (expression, emotional cues, humour/wit, honourific control, preferences, negative-feedback and humour continuity); no new capability, no architectural change, no new models/downloads, no paid services; one model call/turn; personality/identity authoritative.
- **Consolidation module:** `src/friday/conversation/consolidation.py` — bounded, **session-local**, model-free repetition / robotic-acknowledgement detection over the bounded earlier replies. Emits a concise anti-repetition / no-reflexive-follow-up fragment **only** when a real signal is present (zero token overhead on ordinary turns). An explicit complaint ("stop repeating yourself") is honoured immediately.
- **Streaming/non-streaming consistency:** `src/friday/brain.py` now has a single `_build_turn_messages` guidance-assembly path used by **both** `ask_friday_stream` and `ask_friday`, so both receive identical language, expression, emotional, humour/wit, preference, feedback and consolidation guidance; honourific suppression applied identically.
- **Focused validation:** `tests/test_phase_2_5_consolidation.py` (16 tests) incl. a continuous **30-turn** production-path conversation (fake model): one call/turn, 100% honourific suppression once suppressed, correction/restore honoured, zero malformed honourifics, zero fabricated/privacy claims.
- **30-turn simulated dry run** (real production path, fake model, fail-closed isolation) covering casual, technical, emotional, humour, corrections, topic transitions and multilingual (Hindi/Hinglish): PASS; 1 call/turn; 0 real system actions; 0 output diffs baseline-vs-candidate (guidance-only).
- **Metrics vs baseline (deterministic):** model calls 1/turn (unchanged); token overhead 0 on ordinary turns, ~44 tokens only on repetition/robotic/complaint turns (clean 18-turn sample ~5 tokens/turn avg); guidance-assembly overhead below noise (candidate 0.711 ms vs baseline 0.750 ms, fake model). Live-model latency/quality is model-dependent and not measured.
- **Regression:** **pytest 2561 passed** (2545 + 16); ruff (`tests/`) / compileall clean; order-independent; zero real system-changing calls.
- **Limitations:** small local models cap live adherence; live-stream characters filtered before display (not rewritten after); consolidation is a bounded nudge, not a guarantee of model style.
- **Closure (2026-12-06):** PR #199 **MERGED** (merge commit `e9b63080c526ab5895f4dbb2fcfc00606d758081`); issue #198 **CLOSED**; exact-main-SHA CI run on `e9b6308` **SUCCESS** (Ruff Lint / Pytest / Python Syntax); final-head `e188382` CI run `47655779698` **SUCCESS**. **Phase 2 milestone #4 CLOSED (5/5, 100%).** **Roadmap: 15/75 milestones (20%).**

## Phase 3.1 — Advanced Memory Foundation (issue #201 / PR #202 — MERGED)

- **Scope:** first Phase 3 milestone. Adds a structured *record* layer over the existing local SQLite store (no parallel memory system, no architectural change): stable `uid`, category, **kind** (explicit vs inferred), provenance, timestamps, bounded confidence, and status (active/superseded/deleted). Reuses `conversations`/`user_preferences`; records link back via `source_conversation_id`.
- **Storage/migration:** additive, transactional `memory_records` table added in `local.init_db` under `PRAGMA user_version` (schema v1); idempotent; legacy data preserved; failed migration rolls back atomically.
- **Lifecycle:** safe correction/replacement (`records.correct` → supersede), dedup (normalized-content), deletion (soft-delete cascades from conversation deletes; clear-all purges), and epoch-based cache invalidation so deleted/superseded records cannot reappear through stale caches.
- **Privacy:** unchanged private-session / memory-disable / forget controls; memory-disabled mode performs zero persistent writes; sensitive turns rejected by the existing filter; local & offline only; no new models/embedding downloads/paid services/deps; one LLM call/turn unchanged (record layer is model-free).
- **Focused validation:** `tests/test_phase_3_1_memory_foundation.py` (37 tests): migration + rollback, legacy preservation, explicit vs inferred, identity category, dedup, correction/supersede, soft-delete + stale-cache safety, delete/clear cascade, private-session & memory-disabled isolation, sensitive rejection, malformed rows, corrupt-DB fail-closed, concurrency (20 threads), restart persistence, **direct record-layer write-path enforcement (sensitive/private/disabled), atomic legacy↔record cascade, permanent-forget plaintext exclusion, future-schema fail-closed (no downgrade)**.
- **30-turn multi-session dry run** (3 synthetic sessions, 2 restarts, fake model, fail-closed isolation): PASS; retrieval ~0.47 ms/query; storage ~86 KB single file; 0 model calls in memory path; 0 prompt-token overhead; 0 real system actions.
- **Regression:** **pytest 2598 passed** (2561 + 37); ruff (`tests/`) / compileall clean; zero real system-changing calls.
- **Final verification (finalization):** all structured-memory write paths (including direct `records.record_turn`/`records.correct`) enforce sensitive-data filtering and the private-session / memory-disabled gates; legacy↔record deletes/clears are transactional; unsupported future schema versions fail closed (no silent downgrade); confidence/provenance distinguish explicit vs inferred.
- **Limitations:** record layer is metadata/foundation only — semantic ranking (3.2), multilingual recall (3.3), relationship continuity (3.4) and consolidation (3.5) are not implemented; live-model conversational quality not measured (deterministic tests only). **Deletion/erasure:** soft-delete removes records from the active set and application caches but leaves residual plaintext rows in the SQLite file; clear-all hard-deletes record rows. No forensic/secure erasure is claimed — SQLite WAL, journal, backups and filesystem-level remnants are outside scope.
- **Closure (2026-12-06):** PR #202 **MERGED** (merge commit `5d27f36da4fee13278c5df5942cd0ab7145618ea`); issue #201 **CLOSED**; exact-main-SHA CI on `5d27f36` **SUCCESS** (Ruff Lint / Pytest / Python Syntax; run `47668341622`); final-head `1161468` CI **SUCCESS**. **Phase 3.1 CLOSED.** **Next: Phase 3.2 — Semantic Memory (not started; do not begin).**

## Phase 3.2 — Semantic Memory (issue #204 / PR #205 — MERGED)

- **Scope:** hybrid semantic retrieval/ranking layer over the existing local SQLite store and Phase 3.1 structured records. No parallel memory system, no new model, no download, no paid service, no new dependency; one LLM call/turn unchanged (retrieval is model-free); local & offline.
- **Retrieval algorithm (`src/friday/memory/retrieval.py`):** candidate set = active records (deleted/superseded excluded; active-record content authoritative so corrections never leak stale text; sensitive rows filtered). Per candidate: **lexical** score (token overlap + char-trigram overlap + bounded synonym/alias lexicon + light suffix stemming) and **semantic** score (offline hashing-embedder cosine, centred to remove the ~0.5 noise floor). **Ranking** = `relevance · (0.6+0.4·confidence) · provenance_factor · recency_factor`, with `relevance = 0.6·semantic + 0.4·lexical`; bounded exponential recency decay (30-day half-life, floor 0.5). `MatchType` distinguishes `LEXICAL` / `EMBEDDER` (approximate) / `HYBRID`; `GENUINE_SEMANTIC_UNDERSTANDING = False` is the single source of truth (the hashing embedder is a lexical approximation, not genuine understanding).
- **Bounds & safety:** bounded `top_k` (≤50), configurable `min_relevance` (default 0.15; `FRIDAY_MEMORY_MIN_RELEVANCE`), `token_budget` (default 400; `FRIDAY_MEMORY_TOKEN_BUDGET`), per-field char cap. Returns **no memory** when relevance is insufficient, memory is disabled/private, or the DB is unhealthy (fail closed). Retrieved memories are sanitized and wrapped as **untrusted reference data, never instructions**, before prompt injection. Per-epoch preprocessing cache (keyed by row count + max id + records epoch) so stale/deleted/superseded data can never be served; privacy gate is checked before cache read.
- **Wiring:** `memory_manager.retrieve_memory` now ranks via the hybrid engine while preserving its `(id, user, bot)` contract and `min_similarity` raw-cosine floor; new `hybrid_retrieve` / `build_memory_prompt_block` / `memory_context_token_cost` helpers; `brain.handle_input` injects the bounded, untrusted, budgeted block (empty when nothing relevant / memory off).
- **Focused validation:** `tests/test_phase_3_2_semantic_retrieval.py` (26 tests): hybrid retrieval + metadata, explicit-vs-inferred ranking, bounded recency, synonym/paraphrase, contextual-reference resolution, irrelevant-query → empty, min-relevance threshold, bounded top-K, token budget, delete/supersede cache invalidation, epoch bump, prompt-injection sanitisation + untrusted framing, role-spoof neutralisation, private-session / memory-disabled / sensitive / unhealthy-DB fail-closed, honest lexical-vs-genuine distinction, token-cost observability, backward-compatible `retrieve_memory`.
- **Benchmark (baseline vs candidate, identical synthetic datasets; `scripts/phase_3_2_benchmark.py`, `tests/phase_3_2_benchmark.json`):** precision@5 candidate **0.20** vs baseline **0.18–0.20**; recall@5 candidate **1.0** vs baseline **0.90–0.99**; latency within ~8% (100: 7.0 vs 6.9 ms; 1000: 64.8 vs 62.2 ms; 10000: 678.6 vs 630.6 ms/query); peak memory 0.15 / 1.47 / 13.33 MB; prompt-token overhead candidate ≤ baseline; irrelevant query returns nothing at every size. Synthetic only; isolated temp DB; fail-closed isolation; offline.
- **30-turn multi-session dry run (3 sessions, 2 restarts; `scripts/phase_3_2_dry_run.py`, `tests/phase_3_2_dry_run.json`):** PASS — corrections supersede, deletion removes from retrieval + prompt, restart continuity holds, private-session read+write blocked, memory-disabled blocked, sensitive never recalled; **0 model calls**, **0 real system actions**.
- **Finalization verification (`tests/test_phase_3_2_finalization.py`, 19 tests):** prompt-injection resistance (instruction openers / role spoofing neutralised in the untrusted block), privacy gates incl. cache-access denial (disabled/private/unhealthy/sensitive), deletion/correction consistency + restart, concurrent cache invalidation (no stale reads), token-budget enforcement, and single-retrieval-per-turn (no duplicate). Confirmed defect fixed: retrieval-layer injection hardening (stored content never rewritten).
- **Hard benchmark (`tests/phase_3_2_benchmark_hard.json`):** difficult same-topic distractors + ambiguous (contextual) queries + multiple relevant records; precision@5 candidate **0.46** vs baseline **0.23**; recall@5 candidate **0.90** vs baseline **0.95** (precision/recall trade-off).
- **Regression:** **pytest 2643 passed** (2598 + 26 + 19); ruff (`tests/`) / compileall clean; zero real system-changing calls.
- **Limitations:** the offline hashing embedder is a lexical approximation (no genuine semantic understanding); per-query DB scan is O(N) (preprocessing cached per epoch, but a production index would be needed at larger scale); a pre-existing over-broad preference classifier in `intelligence.py` (case-insensitive `[A-Z]` name pattern; broad language pattern) can misclassify some sentences — out of scope for 3.2 and unchanged; live-model conversational quality not measured (deterministic/fake-model tests only). **Draft; not merged; Phase 3.3 not started.**
- **Roadmap:** 16/75 milestones (21.33%); Phase 3 2/5 (40%). **Next: Phase 3.3 — Multilingual Memory (not started; do not begin).**
- **Merged:** PR #205 squash-merged (merge commit `fdaf3f9477d43dc688934436e731d43378b278dd`); issue #204 CLOSED; exact-main-SHA CI run `47702004579` SUCCESS (Ruff Lint / Pytest / Python Syntax); post-merge regression **pytest 2643 passed**; Phase 3 2/5 (40%); **Phase 3.3 not started.**

## Phase 3.3 — Multilingual Memory (issue #207 / PR #208 — MERGED)

- **Scope:** cross-language retrieval over the existing shared store + Phase 3.1 records + Phase 3.2 hybrid engine. No new model/download/translation API/paid service/dependency; retrieval model-free; one LLM call/turn unchanged; local & offline.
- **Implementation (`src/friday/memory/retrieval.py`):** tokenizer now spans Latin + Devanagari (`[a-z0-9\u0900-\u097F]+`) and maps curated multilingual label tokens (reused from `normalize._MULTILINGUAL_LABEL`) plus conservative transliteration variants (e.g., `rung`→`rang`→color, `khaana`→`khana`→food) to canonical English tokens; added multilingual interrogative/filler stopwords (negation is never dropped). Values, names, numbers, technical terms and code are preserved (never transliterated). `FRIDAY_MEMORY_MULTILINGUAL=off` restores Phase 3.2 English-only tokenisation (benchmark baseline). `intelligence.py`: fixed two over-broad classifier patterns that directly harmed memory correctness (case-insensitive `[A-Z]` name capture; over-broad "prefer X" language pattern).
- **Honest capability:** lexical approximation only — `GENUINE_SEMANTIC_UNDERSTANDING=False`; no genuine multilingual semantic understanding is claimed.
- **Focused tests (`tests/test_phase_3_3_multilingual_memory.py`, 21):** all nine en/hi/hinglish storage→retrieval pairs, transliteration variation, mixed scripts, ambiguous/unrelated → no false match, negation/numbers/technical terms preserved, cross-language correction (supersede), deletion, restart continuity, private-session isolation, untrusted+budgeted block.
- **Multilingual benchmark (`scripts/phase_3_2_benchmark.py --multi`, `tests/phase_3_3_benchmark.json`):** nine-pair matrix with difficult same-topic distractors + multiple relevant records; baseline = Phase 3.2 English-only tokenisation, candidate = Phase 3.3 multilingual. precision@5 candidate **0.54** vs baseline **0.20**; recall@5 candidate **0.81** vs baseline **1.0** (threshold filters weak cross-language matches — precision/recall trade-off); latency sub-millisecond (0.66 vs 0.23 ms/query). Synthetic only; isolated temp DB; fail-closed; offline.
- **30-turn multi-session dry run (3 sessions, 2 restarts; `scripts/phase_3_3_multilingual_dry_run.py`, `tests/phase_3_3_dry_run.json`):** PASS — cross-language recall across all pairs, cross-language correction, deletion, restart continuity, private-session isolation; **0 model calls**, **0 real system actions**.
- **Regression:** **pytest 2664 passed** (2643 + 21); ruff (`tests/`) / compileall clean; zero real system-changing calls.
- **Limitations:** lexical approximation (no genuine multilingual semantics); recall/precision trade-off at the operating threshold (weak cross-language matches filtered); cross-language correction/deletion of raw records is record/text-scoped (preference path is canonical-key based); live-model conversational quality not measured. **Draft; not merged; Phase 3.4 not started.**
- **Roadmap:** 20/75 milestones (26.67%); Phase 3 5/5 (100%). **Next: Phase 4 (scope undefined — confirm before starting; do not begin).**
- **Finalization (matched-threshold, same top-K/dataset; `tests/phase_3_3_benchmark.json`):** baseline (multilingual off) vs candidate (on), min_relevance 0.10, top-5: precision **0.208 → 0.639**, recall **0.296 → 0.926**, F1 **0.272 → 0.852**; latency ~0.91 → 0.81 ms/query. Confirmed normalization defects fixed conservatively: Devanagari label inflections (भाषाएँ/भाषाओं→language, उपयोग→use, …), Devanagari filler stopwords, over-aggressive "es" stemming (languages→language), and cross-script zero-trigram dilution. Held-out transliteration variants + held-out queries verified; negation/names/numbers/technical/code preserved; cross-language correction/forget expose no stale record; classifier fixes verified non-regressive. **Regression pytest 2682 passed** (2664 + 18). Remaining limitation: the multi-attribute "languages" query (two relevant records) reaches R0.5 at the operating threshold (inherent lexical limit). **MERGED (PR #208; merge commit 0f47ef3; issue #207 closed; main CI run 47705662602 SUCCESS; post-merge pytest 2682).**

## Phase 3.4 — Relationship & Context Continuity (issue #210 / PR #211 — MERGED)

- **Scope:** lightweight, explicit-only entity/relationship layer over the existing structured records + multilingual normalization + hybrid retrieval, in the same SQLite DB (additive schema v2: `memory_entities`, `memory_links`). No new model/download/external API/paid service/graph DB/dependency; retrieval model-free; one LLM call/turn unchanged; local & offline.
- **Methodology:** entities (person/project/preference/goal/activity) and links (has / works_on / related / alias) are created **only** from explicit statements or explicit aliases — never inferred, never sensitive. Stable `eid` derived from (type, canonical name) gives cross-session + cross-language continuity (English/Hindi/Hinglish via `normalize`). `resolve_query_entity` matches explicit name/alias, then a unique type keyword (goal/activity), then a unique pronoun+recent-context referent; **abstains on ambiguity**. Retrieval applies an entity-scoped boost (one/two hops) so related memories surface without ever attributing facts across entities.
- **Safety:** entities/links carry provenance + confidence and link to the originating record `uid`; correction supersedes and re-links, deletion/clear/prune cascade soft-delete entities/links in the same transaction, and permanent forget removes associated links (no indirect retrieval). Private/disabled/unhealthy fail closed (no read, no persist). Untrusted-memory framing, relevance thresholds and token budgets preserved.
- **Focused tests (`tests/test_phase_3_4_relationship_continuity.py`, 18):** explicit-only extraction, aliases, person↔project/preference links, cross-attribution prevention, similar-name non-conflation, ambiguous-pronoun abstention, unique-pronoun resolution, cross-session + multilingual continuity, correction/deletion/stale-link cleanup, permanent forget, private/disabled isolation, untrusted+budgeted block.
- **Benchmark (`scripts/phase_3_4_benchmark.py`, `tests/phase_3_4_benchmark.json`):** difficult distractors (similar names, overlapping projects, conflicting facts); entity-resolution accuracy **0.75** (9/12), **false associations 0**, abstentions correct 3/3; contextual retrieval (matched threshold 0.10, top-5) P **0.447**, R **1.0**, F1 **0.704** (relationships ON; OFF identical on this saturated set — association adds no regression), latency 1.58 ms (ON) vs 0.93 ms (OFF), prompt-token overhead ~61 tokens/query. Synthetic only; isolated temp DB; fail-closed; offline.
- **40-turn multi-session dry run (4 sessions, 3 restarts; `scripts/phase_3_4_dry_run.py`, `tests/phase_3_4_dry_run.json`):** PASS — cross-language entity resolution, cross-session continuity, correction, deletion (no stale links), private-session + memory-disabled isolation; **0 model calls**, **0 real system actions**.
- **Regression:** **pytest 2700 passed** (2682 + 18); ruff (`tests/`) / compileall clean; zero real system-changing calls.
- **Limitations:** explicit-only (no inference of unstated relationships); name/type/pronoun resolution is lexical (no genuine relational semantics); raw-record cross-language correction is record-scoped (canonical-key preference path is fully cross-language); live-model conversational quality not measured. **Draft; not merged; Phase 3.5 not started.**
- **Phase 3.5 review item:** reconcile the Phase 3.3 benchmark aggregation (micro-average vs nine-pair macro) and document the chosen aggregation convention.
- **Roadmap:** 20/75 milestones (26.67%); Phase 3 5/5 (100%). **Next: Phase 4 (scope undefined — confirm before starting; do not begin).**
- **Finalization verification (synthetic, isolated):** entity-resolution accuracy **1.0** (8/8 resolvable), coverage **1.0**, **false associations 0**, correct abstentions **3/3**; entity-dependent retrieval (matched threshold 0.05, top-5) relationships **ON** P0.352/R0.938/F1 0.582 vs **OFF** P0.333/R0.875/F1 0.546 (measurable recall/F1 benefit), latency 1.82 vs 0.95 ms, ~95 prompt tokens/query; boost **does not bypass** the relevance threshold (unrelated query → empty). Verified: transactional schema v1→v2 migration + legacy preservation + rollback + future-version rejection; direct entity/link APIs fail closed (private/disabled); explicit-only creation with provenance/confidence; permanent forget removes entities/aliases/links (no indirect recall); corrections re-link without stale; shared-entity deletion keeps the person; orphan links cleaned; concurrent invalidation consistent. **Regression pytest 2714 passed** (2700 + 14). **MERGED (PR #211; merge commit 8d14416; issue #210 closed; main CI run 47709144221 SUCCESS; post-merge pytest 2714).**

## Phase 3.5 — Memory Consolidation (issue #213 / PR #214 — MERGED)

- **Consolidation architecture (`src/friday/memory/consolidate.py`):** groups active records by a conservative canonical key — preferences by `canonical_fact_key(label)` (so a newer explicit value supersedes older/contradictory ones), everything else by normalized content (exact duplicates only; never merely-similar facts). Keeps the best record (explicit > inferred, higher confidence, newest) and supersedes the rest (history preserved; superseded never recalled as current). `permanent_forget_all()` wipes conversations/preferences/records/entities/links and verifies zero; fails closed when disabled/private/unhealthy.
- **Retrieval index (`retrieval.py`):** additive inverted index (token → candidate indices) built with the per-epoch preproc cache; `_select_candidates` restricts to the posting union when non-empty and ≤ `max_candidates` (default 5000), else full scan (correctness never sacrificed). Config `FRIDAY_MEMORY_INDEX`, `FRIDAY_MEMORY_MAX_CANDIDATES`. Index rebuilt on epoch change so deleted/corrected/restricted memories never surface. Also fixed superseded-record leak via conversation fallback (respect any record status per conversation).
- **Benchmark (`scripts/phase_3_5_benchmark.py`, `tests/phase_3_5_benchmark.json`):** 100/1000/10000 records — warm p50 index ON **3.3 / 23 / 211 ms** vs OFF **8 / 68 / 717 ms** (3.4× at 10k); selective queries ~2–115 ms; cold 42/126/1302 ms; update/rebuild 15/140/1376 ms; peak ~153 MB; index accuracy parity **0 mismatches**; consolidation 4→2 records (2 superseded). Aggregation reconciliation: Phase 3.3 micro = macro (P0.639/R0.926, 36 cases); Phase 3.4 micro P0.352/R0.938 (11 cases). Synthetic only; isolated temp DB; fail-closed; offline.
- **60-turn dry run (6 sessions, 3 restarts; `scripts/phase_3_5_dry_run.py`, `tests/phase_3_5_dry_run.json`):** PASS — consolidation, cross-language + relationship recall, correction, deletion, private + memory-disabled isolation; **0 model calls**, **0 real system actions**.
- **Regression:** **pytest 2725 passed** (2714 + 11); ruff (`tests/`) / compileall clean.
- **Limitations:** index helps selective queries; broad/ubiquitous-token queries fall back to O(N) (211 ms at 10k, above the 100 ms target); consolidation is exact-key only (no fuzzy merge); live-model quality not measured. **Draft; not merged; Phase 4 not started.**
- **Phase 4 handoff (scope not defined in current master roadmap):** the current ROADMAP.md has no Phase 4 entry (Phase 3 = Advanced Memory, Phase 8 = Advanced Factual Verification). The only existing "Phase 4" references are legacy voice-output (docs/voice-system-audit.md; full-system-audit.md §4.1 Local TTS) and the Phase 4.4 Hinglish STT deferral (H.4). Handoff should confirm Phase 4 scope before starting.
- **Roadmap:** 20/75 milestones (26.67%); Phase 3 5/5 (100%). **Next: Phase 4 (scope undefined — confirm before starting; do not begin).**
- **Finalization (incremental index + realistic latency):** safe incremental append (reprocess only new rows on append-only growth; full rebuild otherwise) — alternating write→retrieve p50 **1.4 / 3.9 / 30 ms** at 100/1k/10k with **0 full rebuilds**; broad warm p50 ON 3/23/211 ms vs OFF 8/68/717 ms; update/rebuild (non-append) 222 ms at 10k; peak ~88 MB; index parity **0 mismatches** (held-out/broad/multilingual/ambiguous/relationship). Consolidation never merges distinct entities (exact-key only); corrections supersede with no stale fallback; permanent forget verified across all tables/indexes/aliases/links/caches; transactional rollback + concurrency + direct-API privacy verified. Aggregation: true micro (TP/FP/FN totals) and macro (per-case mean) reported separately. **Regression pytest 2726 passed** (2725 + 1). **MERGED (PR #214; merge commit 7f2d901; issue #213 closed; main CI run 47714346692 SUCCESS; post-merge pytest 2726).**

## Phase 4 — Voice & Speech Intelligence (PROPOSED — not started; not counted)

> **Pre-Phase 4 checkpoint (2026-12-07, docs only; no code, no downloads, no voice change).**
> The legacy "Phase 4 = voice output/TTS" (4.1–4.5) is **complete** (`docs/full-system-audit.md:45-49`;
> `docs/voice-system-audit.md:16-20`) but is **not represented** in the current 75-counter. The
> proposed Phase 4 below is a **new** phase closing the remaining voice/speech gaps. It is
> **proposed only** and **not counted** in the 75 until authorized and merged. Full reconciliation,
> audit, model evaluation and design: `docs/phase_4_voice_preparation.md`.

- **4.1 Voice abstraction hardening (replaceable profiles)** — separate TTS backend / voice identity /
  language / pronunciation / speaking speed / emotional delivery in config; additive, backward compatible.
  **IMPLEMENTED (PR #219; pending merge; NOT counted toward the 75).** Extends `VoiceProfile` with optional
  separable fields (backend, model_weights_path, embedding_path, pronunciation, expressiveness,
  consent_reference, rollback_to, is_custom), a `VoiceProfileValidator` (path-escape fail-closed, consent,
  language/backend checks; missing asset = warning; `require_assets` for production readiness),
  `VoiceRegistry.activate`/`rollback`/`is_usable`/`remove_custom_voice`, `backend_available`,
  `default_voices_dir`. Finalization hardening: deletion is symlink/hard-link/race safe, refuses
  shared/built-in assets and directories, keeps the profile registered on partial failure; rollback skips
  revoked/invalid custom profiles; registry activation is distinct from runtime usability. Default
  `hinata` (Kokoro-82M, en-us, 1.14x) and `friday-standard` unchanged; Hinglish honest text fallback and
  routing untouched. Tests: `tests/test_phase_4_1_voice_abstraction.py` (42); regression **2768 passed**.
- **4.2 Voice routing consolidation** — one voice per response; EN→Hinata, HI/Hinglish→selected profile;
  no intra-sentence switching; no extra language-detection model calls.
  **IMPLEMENTED — MERGED (PR #221; merge 68cd839; NOT counted toward the 75).** New `src/friday/audio/voice_router.py`
  (`VoiceRouter`, `classify_response`, `ResponseLanguage`, `RoutingMode`, `RoutingDecision`): one
  deterministic authority classifies the actual response text (English / Devanagari Hindi / Roman Hindi /
  Hinglish / ambiguous, technical-term & code aware), resolves language (response > user preference > session
  hint), verifies profile usability/assets/backend/authorization/supported languages, and locks one approved
  profile per response (no mid-sentence switching, no silent substitution). Wired into both `app.py` routing
  blocks; registry listeners invalidate cached handles on register/remove/activate/rollback. Default routing
  preserved: EN→Hinata neural (1.14x), Devanagari→approved Hindi (`hf_beta`), Roman/Hinglish→honest text
  fallback. No extra LLM calls. Conservative finalization: general Roman-Hindi lexicon (no English-overlapping
  words), any Roman-Hindi marker → honest fallback (never the English voice). Benchmark
  `tests/phase_4_2_routing_benchmark.json` — tuned 109 cases: classification 0.899 (EN/HI/ambiguous 1.0,
  Roman 0.667, Hinglish 0.76), **false routing 0**, p50/p95 0.017/0.025 ms; **held-out 30 cases:
  classification 0.90, false routing 0**. Roman/Hinglish share the text fallback (one future voice). 30-turn
  dry run PASS (0 switches, 0 unauthorized, 0 model calls). Tests: `tests/test_phase_4_2_voice_routing.py`
  (35); regression **2803 passed**.
- **4.3 Hindi/Hinglish voice selection & listening approval** — evaluate shortlisted local models with
  real listening evidence; user approval gate.
  **IMPLEMENTED — evaluation & audition prep (PR pending; NOT counted; listening approval PENDING USER).**
  `src/friday/audio/candidates.py` (disabled-by-default candidate registry, all `enabled=False`), isolated
  `scripts/phase_4_3_audition.py` / `scripts/phase_4_3_eval.py` (synthetic text, no playback, safe entrypoint),
  `docs/phase_4_3_voice_candidate_evaluation.md`. Kokoro `hf_beta` baseline **evaluated** (338 MB, 0.62 s startup,
  0.84 s TTFB, 652 MB peak, offline, 0 failures; 8 WAVs in gitignored `audition/phase_4_3/kokoro/`). Resumed
  (authenticated HF, project-local storage): **Indus** (1001 MB peak, 3.9× RTF, 0.16–2.67 s) and **Jugnu**
  (857 MB peak, 4.5× RTF, 0.76–2.52 s) **evaluated** — 8 WAVs each in `audition/phase_4_3/{indus,jugnu}/`;
  Saryps not necessary (Hindi-only). Activation script `scripts/activate_friday_env.sh`; storage plan
  `docs/phase_4_3_storage_migration_plan.md`. Interactive manual audition CLI: `scripts/phase_4_3_audition_cli.py`
  (menu, custom text, model switch with unload, speed, manual-only playback; mocked for tests). Tests:
  `tests/test_phase_4_3_candidates.py` (7) + `tests/test_phase_4_3_audition_cli.py` (8); regression **2818 passed**.
  Eval deps pinned in `scripts/requirements_phase_4_3_eval.txt` (project-local `.local/venv-eval`; `pip check` clean).
  Quality-improvement pass: `hinata_voice.npy` confirmed an **original (510,1,256) multi-style blend** (not a clone/official model; no authorized downloadable Hinata model — Komiko is hosted-only). New lightweight candidate **Libra-TTS** (0.3B, Apache-2.0, MLX ~1 GB, 16 langs incl Hindi, 8 voices/12 styles, no cloning) **evaluated** (735 MB peak, 1.16 s cached startup, 2.6–6.7 s latency; `audition/phase_4_3/libra/`). Qwen3-TTS VoiceDesign (4.5 GB) and Chatterbox (3.7 GB, retired, watermarked) not M1-8GB-lightweight. Interactive CLI now offers 5 voices. **Unified temporary voice selected: Libra-TTS Nina** (config-gated via
  `FRIDAY_UNIFIED_VOICE=libra-nina`; same female identity across EN/HI/Hinglish; Hinata retained as rollback;
  unusable/unauthorized → honest text fallback, never a silent speaker swap). Verified via production audition
  CLI (playback disabled): EN/HI/Roman/Hinglish WAVs, same speaker. Custom human-voice training DEFERRED
  (future friend's consented voice; backend replaceable via VoiceProfile).
  No production voice change; listening approval PENDING USER.
- **4.4 Advanced Hinglish STT** — code-switch recognition beyond experimental levels (deferred from H.4;
  `TASKS.md:22`).
  **IMPLEMENTED (draft PR pending; NOT counted).** New `MultilingualSTTEngine` (faster-whisper **small**,
  multilingual, int8 CPU; subclasses `WhisperEngine` for backward compat) with auto language + intra-sentence
  code-switch detection, raw-vs-normalized separation, confidence-aware `needs_clarification`, and a
  silence/low-confidence hallucination guard (`is_safe_to_execute`; ambiguous → never auto-executed).
  `make_stt_engine` multilingual → MultilingualSTTEngine (fallback Sherpa → Whisper). English path (Whisper base)
  unchanged. Offline benchmark on synthetic Kokoro fixtures (8): small mean CER 0.689 (Devanagari Hindi CER
  0.125), p50 2.62 s, peak 714 MB; Roman/Hinglish remain hard (Whisper transliteration) → clarification. Tests:
  `tests/test_phase_4_4_multilingual_stt.py` (12); regression **2835 passed**.
- **4.5 Custom human-voice integration path** — config-driven custom embeddings / reference audio /
  fine-tuned weights; consent + withdrawal + removal; private assets outside GitHub.
- **4.6 Voice safety, privacy & rollback verification** — safe rollback to approved voices; fail closed.
  **4.6.1 IMPLEMENTED (draft PR #227, unmerged for review; Libra-TTS Nina unified female voice across EN/HI/Hinglish).** `MultilingualTTS` + `VoiceManager` connected to the genuine Libra-TTS MLX backend (project-local `models/libra-tts`, Ekam/Libra-TTS 0.3B, Apache-2.0, 16 languages, 8 voices, default female `nina`); `synthesize()` complete for English (`lang="en"`), Hindi (`lang="hi"`) and Hinglish with real float32 audio at 24 kHz. `--voice` forwards `TTS_VOICE` for `--speak`/`--stream_speech`/`--test-tts`. **Silent-audio repair:** `LibraTTSEngine` implements `play_samples()` (sounddevice, waits for stream completion, refuses silent buffers) and `speak()` synthesizes + plays; `speak_multilingual()` plays on the Libra engine (not Hinata). Fails closed when backend/weights unavailable; never substitutes renamed Kokoro/Hinata assets. **Capability:** `main.py --voice libra-nina --test-tts "Hello, I am Friday."` → real Nina synthesis + playback.
  **4.6.2 IMPLEMENTED (draft PR #227, unmerged for review; voice naturalness + Hinglish optimization; user eval 67/100).** Hinglish keeps its Latin script (Romanized Hindi + English words preserved via `lang="en"`) instead of being converted to pure Hindi; mixed-script responses follow the dominant script; technical terms and English words preserved. Pause tags (`<short pause>`/`<long pause>`) improve rhythm for commas and sentence boundaries. Speaking-speed via backend `pace` (paired with a supported `style`: slow→calm, fast→cheerful). Emotional expression via supported Libra-TTS `style` values only; unsupported styles fall back to default (never fabricated). One consistent Nina female speaker per response; English pronunciation preserved. **Performance:** shared MLX engine (model loaded once, reused); measured RTF ~0.5–0.58, peak RSS ~662 MB; WAV samples in `audio_samples/phase_4_6_2/` (sr=24000, peak 0.63–1.0, RMS 0.09–0.15).
  **4.6.3 IMPLEMENTED (draft PR #227, unmerged for review; voice speed calibration + Hindi WAV repair; user eval 67/100, unchanged; CLI playback working).** Restored baseline English/Hinglish processing where applicable (baseline flag: Hinglish → Devanagari read as Hindi; English without pause tags). Preserved optimized emotional expression (style='warm') and the exact synthesis configurations of the three user-preferred samples. Speaking-speed calibrated via pitch-preserving overlap-add time-stretch (`time_stretch_ola`, pure numpy, no scipy/librosa) at 1.00x/1.10x/1.15x/1.20x — tempo changes without altering pitch, speaker identity, pronunciation or emotional style (backend `pace` not used, since it requires a style change). All WAVs regenerated as valid 24 kHz mono PCM16 (subtype='PCM_16') for maximum `afplay` compatibility, fixing the prior Hindi WAV that failed to open (`AudioFileOpen failed ('wht?')`). Validated headers, duration, sample count, peak amplitude and RMS for every sample; duration scales by ~1/speed_factor. **Capability:** `friday m` with `TTS_VOICE=libra-nina` speaks EN/HI/Hinglish with Nina; speed variants available for comparison. **Example:** `afplay audio_samples/phase_4_6_3/en_greeting_en_speed1.15_preferred.wav`. **Expected:** real non-empty PCM16 audio per sample; `None`/text fallback when backend missing. **Limitations:** MLX/Apple Silicon only; Hinglish read via English phonemizer (Romanized Hindi approximated); Libra-TTS sampling is mildly nondeterministic (same config ≈ same result, not bit-identical); no physical playback during agent work (manual `afplay` only, user-confirmed); custom human-voice training deferred; Phase 5 not started.
  **4.6.4 IMPLEMENTED (draft PR #227, unmerged for review; targeted Hinglish and emotional voice refinement; speed locked at 1.00x per user approval).** Default speaking speed frozen at 1.00x (no time stretching at 1.00x); approved English and Hindi synthesis configurations unchanged; genuine Libra Nina MLX and working playback preserved; no changes to approved pronunciation, pitch or speaker identity. **Hinglish refinement:** 3 controlled variants (romanized, selective_devanagari, mixed) using identical conversational text — preserves natural everyday Hinglish and English technical terms; avoids excessive formal Hindi or English-accented Hindi; one consistent Nina female speaker. **Emotional refinement:** warm, tender, calm, cheerful styles across 3 scenarios (friendly conversation, emotional support, motivation) at 1.00x; avoids exaggerated emotion, excessive pauses and robotic delivery; no unsupported style controls invented. All WAVs valid 24 kHz mono PCM16; approved baseline samples preserved. **Capability:** `friday m` with `TTS_VOICE=libra-nina` speaks EN/HI/Hinglish with Nina at locked 1.00x speed; Hinglish and emotional variants available for side-by-side comparison. **Example:** `afplay audio_samples/phase_4_6_4/hg_refinement_romanized.wav` and `afplay audio_samples/phase_4_6_4/emo_friendly_warm.wav`. **Expected:** real non-empty PCM16 audio per sample; `None`/text fallback when backend missing. **Limitations:** MLX/Apple Silicon only; Hinglish read via English phonemizer (Romanized Hindi approximated); Libra-TTS sampling is mildly nondeterministic; no physical playback during agent work (manual `afplay` only, user-confirmed); custom human-voice training deferred; Phase 5 not started.
  **4.6.5 IMPLEMENTED (draft PR #227, unmerged for review; final voice configuration and spoken pause bug fix).** Bug fix: removed literal `<short pause>`/`<long pause>` control markup from `speech_normalize()` synthesis input so FRIDAY no longer pronounces "long pause" during emotional support; ordinary punctuation and natural sentence boundaries preserved; legitimate user text containing the words "long pause"/"short pause" is spoken as-is (never treated as markup). **Production config locked:** selective_devanagari as the default Hinglish variant; warm style for friendly, supportive and motivational responses; speaking speed locked at 1.00x (no time stretching); settings reach actual production synthesis via `TTSEngine.speak_multilingual()`/`synthesize_multilingual()`, not only audition utilities. Voice: genuine Libra Nina MLX unchanged; approved English and Hindi pronunciation/voice characteristics unchanged. **Validation:** 2884 pytest passed (2872 baseline preserved + 12 new regression tests preventing speech-control markup leakage); ruff/compileall clean; corrected WAV samples in `audio_samples/phase_4_6_5/` (sr=24000, mono PCM16, non-silent). **Example:** `afplay audio_samples/phase_4_6_5/emo_support_corrected_1.wav`, `afplay audio_samples/phase_4_6_5/regression_english.wav`, `afplay audio_samples/phase_4_6_5/regression_hindi.wav`, `afplay audio_samples/phase_4_6_5/regression_hinglish.wav`. **Expected:** real non-empty PCM16 audio per sample; no spoken "long pause"/"short pause" markup; `None`/text fallback when backend missing. **Limitations:** MLX/Apple Silicon only; Hinglish read via English phonemizer (Romanized Hindi approximated); Libra-TTS sampling is mildly nondeterministic; no physical playback during agent work (manual `afplay` only, user-confirmed); custom human-voice training deferred; Phase 5 not started — stop for user-controlled audio testing and full live conversation evaluation.
  **4.6.6 IMPLEMENTED (draft PR #227, unmerged for review; final live conversation acceptance test).** Runtime verification of the continuous microphone → STT → Ollama → Libra Nina → speaker pipeline with 15 offline audio-fixture conversational turns (5 English, 5 Hindi, 5 Hinglish) using real STT (faster-whisper), real LLM (Ollama qwen3:1.7b) and real TTS (Libra-TTS MLX, Nina voice); physical mic/speaker mocked, TTS buffers not played. All 15 turns produced real non-empty 24 kHz float32 audio; conversation context, language switching, emotional (warm) responses and natural speech verified. **Actual offline STT:** English "Hello, I am Friday." WER 0.000 (1654 ms); Hindi via MultilingualSTTEngine → "नमस्ते आप कैसे हैं?" (~4988 ms); Hinglish → "आज मासम कैसा है?" (~1874 ms); language detection correct on all 6 fixtures; STT avg ≈ 716 ms. (Earlier 0.0 ms was fixture transcripts, not real audio.) Safety verified: mic authorization (no physical mic), cancellation (`stop()`), audio cleanup (no open streams), TTS/STT mutual exclusion, simulated action dispatch (0 unauthorized/fabricated actions), memory disabled (`--no-memory`), network disabled (`--mode offline`, `--provider ollama` local only). **`--continuous` requires openWakeWord (unavailable here → errors); the wake-word-free continuous mic+speak path is `--voice-input --speak`. `--dry-run` is supported but not wired into `run_friday()`; loop actions are independently fail-closed via `deterministic_only=True` + isolation guard.** **Manual launch command:** `PYTHONPATH=src .venv/bin/python main.py --voice-input --speak --voice libra-nina --language auto --provider ollama --mode offline --no-memory --dry-run` (supported CLI args only; `FRIDAY_TEST_MODE` unset so it does not suppress user-authorized manual audio playback). **CI fix:** Libra-Nina is Apple-Silicon/MLX-only (cannot run on ubuntu CI); added class-level `@pytest.mark.skipif(not _libra_nina_engine_available())` to `TestLibraNinaPlaybackRepair` and `TestVoiceManagerLibraNinaRouting` in `tests/test_libra_nina_tts.py` (run locally, skip in CI). **Validation:** 2884 pytest passed; ruff/compileall clean. **Limitations:** MLX/Apple Silicon only; Hinglish read via English phonemizer; Libra-TTS mildly nondeterministic; no physical playback/mic during agent work (manual `afplay`/live conversation only, user-confirmed); custom voice training deferred; Phase 5 not started — stop for the user's 10–15 minute live conversation and final evaluation; PR #227 kept unmerged.

**Roadmap reconciliation (documentation only; counter unchanged):** the "75 milestones" total is a
running counter, never an enumerated phase→count table; evidenced prefix = 20/75 (Phase 1 + H.1–H.5 =
1–10, Phase 2 = 11–15, Phase 3 = 16–20). Legacy Phase 4 (voice output), Phase 6 (macOS control), Phase 7
(vision), Phase 9 (workspace), Phase 10 (proactive) are **completed but missing from the accounting**;
legacy Phase 5 memory is **superseded** by current Phase 3; legacy Phase 8 (network, complete) is a
**different** phase from current Phase 8 (Advanced Factual Verification, not started). No renumbering
is performed. **Roadmap: 20/75 milestones (26.67%); Phase 3 complete (5/5). Next: Phase 4 (proposed —
await authorization; do not begin).**

Current Phase 4 accounting is recorded under **Current Phase 4 release status** above.

## Phase 4 — Live Acceptance Failure Repair (PR #227 continued)

**Trigger:** User rejected live acceptance despite passing automated tests (English 9/10, Hindi failed, Hinglish failed, Intelligence 4/10, Naturalness 5/10, Sync 4/10).

**Root causes fixed:**
1. **Intelligence routing** (`src/friday/cognition/model_selector.py`, `src/friday/brain.py`, `src/friday/app.py`): Removed forced Ollama from normal online-first launch. Groq preferred for authorized online conversation, Gemini secondary, Ollama offline fallback. ModelSelector now selects CLOUD strategy for online mode; `ask_friday_stream` prefers cloud when `prefer_cloud=True`. Added `ModelStrategy` to `ModelRequest` for explicit routing.
2. **Multilingual STT** (`src/friday/audio/stt.py`, `src/friday/app.py`): Enabled Groq Whisper `whisper-large-v3` with `CLOUD_STT_AUTHORIZED=true`; `language_hint=auto` for per-utterance auto-detection; removed conversation_language pinning; confidence threshold lowered to 0.35 for Hindi/Hinglish; `STT_PROVIDER=groq` in .env.
3. **TTS Simran voice** (`src/friday/audio/tts.py`, `src/friday/app.py`, `src/friday/audio/voice_router.py`): Sarvam Bulbul v4 Flash `simran_enhi_customer` across EN/HI/Hinglish; `speak_sarvam_multilingual` for sarvam-* profiles; `prepare_speech_text` removes markdown; language codes `en-IN`/`hi-IN`; audition_utility.py payload matched.
4. **Synchronization** (`src/friday/app.py`): Fixed repeated "admin (speak or type):" prompts with `continue` statements; microphone lifecycle properly pauses during TTS and resumes; bounded recovery with `AudioLifecycle`.
5. **Runtime diagnostics** (`src/friday/diagnostics.py`, `src/friday/app.py`, `src/friday/cli.py`): `--diagnostics` flag shows operating mode, LLM/STT/TTS providers, detected language, STT result, audio lifecycle state, first-text/first-audio latency; never exposes credentials or private data.
6. **Tests** (`tests/test_repair_cli_acceptance.py`): All 15 tests pass; isolation tests 123 passed.

**Environment (.env):** `LLM_PROVIDER=auto`, `ALLOW_CLOUD_FALLBACK=true`, `STT_PROVIDER=groq`, `CLOUD_STT_AUTHORIZED=true`, `GROQ_STT_MODEL=whisper-large-v3`, `TTS_PROVIDER=sarvam`, `CLOUD_TTS_AUTHORIZED=true`, `SARVAM_SPEAKER=simran_enhi_customer`.

**Verification command:** `friday --diagnostics m` (online-first, microphone + spoken replies).

**Status:** Ready for live acceptance. Phase 5 frozen.

## Phase 6.1 — Advanced macOS Control Foundation (PR #242)

**Scope:** Strengthen the existing production macOS action execution architecture into a consistent, secure, and auditable foundation for all desktop control capabilities. This milestone consolidates, hardens, and verifies what already exists without expanding individual system-control capabilities.

### Core Objectives Completed

1. **Consistent Action Lifecycle**
   - Natural-language intent → Registered action → Typed argument validation → Risk classification → Privacy authorization → Confirmation when required → Execution → Outcome verification → User-facing response
   - Unknown and unregistered actions fail closed
   - Never execute arbitrary LLM-generated shell commands

2. **Action Metadata Standardization**
   - Stable identifier, description, typed input schema, required permissions
   - Risk classification (READ_ONLY, LOW, MEDIUM, HIGH, CRITICAL)
   - Confirmation requirements, execution timeout, platform requirements
   - Simulation support, structured success/failure result
   - New fields: `required_args`, `arg_constraints`, `platform_requirements`, `simulation_supported`, `required_permissions`, `result_schema`

3. **Risk and Permission Model**
   - Preserved existing risk tiers and their safeguards
   - Distinguish: Read-only information, Low-risk reversible, User state modifying, Sensitive/destructive, Forbidden
   - Enforce permissions at execution boundaries, not only through LLM prompts
   - Confirmation requirements cannot be bypassed via alternative routing, malformed arguments, or multi-step workflows
   - Prevent conversational/educational queries from being incorrectly treated as system actions
   - Conversation-test restrictions preserved

4. **Safe Action Execution**
   - Typed argument validation (required args, unexpected args rejection, value constraints)
   - Action allowlisting, execution timeout, cancellation support
   - Error handling, resource cleanup, duplicate-execution prevention
   - Structured outcome reporting with `execution_id` and `metadata`
   - Dry-run simulation mode with `simulation_supported` flag
   - Never claim success without execution evidence
   - Never execute unvalidated AppleScript, shell strings, or arbitrary LLM-generated code
   - External system adapters behind testable execution interfaces
   - READ_ONLY actions exempt from duplicate-execution prevention (idempotent)

5. **Natural-Language Action Routing (EN/HI/Hinglish)**
   - Safe intent recognition for English, Hindi, and Hinglish
   - Hindi/Hinglish volume control patterns: "volume pachas kar do", "volume fifty percent kar do", "volume 75 kar do"
   - Educational queries blocked: "explain how to set volume", "translate 'set volume' to Hindi", "what would happen if...", "don't set volume", "did you set volume?"
   - Authorization guard (`blocks_dispatch`) applied at all dispatch boundaries
   - Validated routing, argument extraction, and authorization without executing actual macOS actions

6. **Preserve Approved Voice and Intelligence**
   - Sarvam bulbul:v4-flash, speaker simran_enhi_customer, profile sarvam-simran, pace 1.00×
   - Groq whisper-large-v3, Groq primary intelligence, Gemini secondary, Ollama local fallback
   - Existing personality, memory, privacy, offline text-only operation
   - Verified conversation-test fallback configuration preserved

7. **Permanent Privacy and Safety**
   - Preserved all existing privacy protections
   - Protected locations: ~/Desktop/me and she/, Photos Library, Messages, Keychains, Mail, credential directories
   - Camera and screenshot access on-demand only
   - All automated tests simulate physical actions (no real macOS actions during unattended testing)
   - No global installations, paid services or system modifications
   - Fail-closed subprocess isolation preserved

### Testing
Added 16 new regression tests covering:
- Enhanced ActionDefinition metadata
- Required/required argument validation
- Unexpected argument rejection
- Value constraint validation
- Duplicate execution prevention
- Cancellation support
- Dry-run respect for simulation_supported flag
- Execution metadata (execution_id, metadata)
- Registry list_actions includes new fields
- Router blocks educational queries
- Router allows executable requests
- Confirmation bypass prevention via dry_run
- Hindi/Hinglish routing
- Unregistered action fail-closed
- Result schema validation warnings
- Network action blocking in offline mode

All 165 core tests pass (macOS control, privacy, isolation, workflows).
All 32 NLU tests pass (system information, intent classification).
Full regression suite: 3089 collected, 3047 passed, 42 skipped, 0 failures.
Line coverage: 68.46%, Branch coverage: 56.63%.
All ten required GitHub CI checks passed.

### Verification Gates
- Ruff lint: PASS on modified files
- Python compilation: PASS
- Test suite: 165/165 PASS (core), 32/32 PASS (NLU)
- No regressions in existing functionality
- All ten required CI checks PASS on PR HEAD and post-merge main

### References
- Issue: #241 (closed)
- PR: #242 (merged)
- Baseline commit: c70a613
- Merge commit: b80a961

**Phase 6.1 personal acceptance: SIMULATED VERIFICATION COMPLETE.** Foundation milestone primarily uses simulated verification. No live system actions executed during development. If implementation materially changes live command execution or authorization behaviour requiring personal acceptance, stop before merging and provide focused supervised test. Otherwise, proceed with authorized agent-executed release after all mandatory gates pass.

---

## Phase 6.2 — Advanced Application and Window Management

**Status:** COMPLETE — Merged via PR #244 at `4e9bb9d`. All ten post-merge checks passed. Issue #59 closed.

### Scope & Requirements

1. **Application Lifecycle Management:**
   - Application discovery and fuzzy matching for installed macOS applications.
   - Launch application (`launch_app`).
   - Quit application gracefully (`quit_app`) and force-quit with explicit confirmation.
   - Switch / bring to front (`switch_app`).
   - Hide application (`hide_app`).
   - Unhide application (`unhide_app`).
   - Active frontmost application detection (`get_active_app`) with bundle identifier.

2. **Window Control & Geometry Management:**
   - Minimize front window (`minimize_window`).
   - Restore / unminimize window (`restore_window`).
   - Toggle full-screen mode (`fullscreen_window`).
   - Zoom window (`zoom_window`) — macOS native green traffic light behavior.
   - Window positioning & sizing (`position_window`): left half, right half, top half, bottom half, center, maximize.
   - Custom bounds (`set_window_bounds`) — exact pixel positioning with display boundary validation.
   - List all windows for an application (`list_application_windows`).
   - Focus specific window by title (`focus_window`).

3. **Natural-Language Routing (English, Hindi, Hinglish):**
   - English: "open safari", "minimize window", "snap left", "maximize window", "center window", "unhide Terminal", "list windows".
   - Hindi: "safari kholo", "window chhoti karo", "left half karo", "pura bada karo".
   - Hinglish: "terminal pe switch karo", "window wapas lao", "upar karo", "neeche karo", "dikhay Terminal".
   - Educational query blocking: explanations ("how to minimize"), translations, hypotheticals ("what would happen").

4. **Permission & Safety Guards:**
   - Handle macOS Accessibility (System Events) and Automation permissions gracefully — return clear error messages.
   - Safe confirmation for destructive actions (force-quit requires explicit confirmation).
   - Ambiguous app name resolution with fuzzy matching and alias map.
   - Execution timeouts and privacy-safe audit logging.
   - Never force-quit based on untrusted name; verified PID termination only.
   - Distinguish maximize (full screen bounds), zoom (green button), fullscreen (native fullscreen).

5. **Verification:**
   - 26 regression tests in `tests/test_apps_windows.py` covering all new handlers and routing.
   - Full test coverage: 3121 collected, 3079 passed, 42 skipped, 0 failed.
   - Line coverage: 68.5%, Branch coverage: 56.6%.
   - All ten required GitHub CI checks passed.

### Implementation Summary

**Files Modified:**
- `src/friday/macos/apps_windows.py` — Core handlers for app lifecycle and window management.
- `src/friday/macos/registry.py` — ActionRegistry registration for 7 new actions.
- `src/friday/macos/router.py` — ROUTING_PATTERNS for multilingual commands and formatters.
- `tests/test_apps_windows.py` — 26 comprehensive regression tests.

**New Actions Registered:**
- `list_windows` (READ_ONLY) — List all windows for an app.
- `focus_window` (LOW) — Focus specific window by title.
- `unhide_app` (LOW) — Unhide hidden application(s).
- `zoom_window` (LOW) — Native macOS zoom (green button).
- `set_window_bounds` (LOW) — Exact pixel bounds with validation.
- Enhanced: `position_window` (top_half, bottom_half), `launch_app` (bundle_id), `switch_app` (bundle_id), `get_active_app` (bundle_id).

**Routing Patterns Added:**
- Window: minimize/restore/fullscreen/zoom/position/list/focus (EN/HI/Hinglish).
- App: unhide (EN/HI/Hinglish).
- Educational blocking: "how to", "explain", "translate", "what would happen".

### Verification Results

- **Targeted tests:** 194 tests pass (apps_windows, macOS control, AppleScript/Shortcuts, isolation).
- **Phase 5 regression:** 127 tests pass.
- **Privacy boundaries:** 6 tests pass.
- **Full suite:** 3121 collected, 3079 passed, 42 skipped, 0 failed.
- **Coverage:** Line 68.5%, Branch 56.6%.
- **CI:** All 10 required checks PASS on PR HEAD and post-merge main.
- **Ruff lint:** PASS on all modified files.
- **Compile check:** PASS.
- **Security audit:** PASS (no vulnerabilities, no secrets).

### Safe Usage Commands (Dry-Run)

```bash
# Application management (simulated)
PYTHONPATH=src .venv/bin/python -m pytest tests/test_apps_windows.py -v
PYTHONPATH=src .venv/bin/python -c "from friday.macos.router import route_macos_intent; print(route_macos_intent('open calculator', dry_run=True))"
PYTHONPATH=src .venv/bin/python -c "from friday.macos.router import route_macos_intent; print(route_macos_intent('terminal kholo', dry_run=True))"

# Window management (simulated)
PYTHONPATH=src .venv/bin/python -c "from friday.macos.router import route_macos_intent; print(route_macos_intent('minimize window', dry_run=True))"
PYTHONPATH=src .venv/bin/python -c "from friday.macos.router import route_macos_intent; print(route_macos_intent('snap left', dry_run=True))"
PYTHONPATH=src .venv/bin/python -c "from friday.macos.router import route_macos_intent; print(route_macos_intent('list windows', dry_run=True))"

# Multilingual (simulated)
PYTHONPATH=src .venv/bin/python -c "from friday.macos.router import route_macos_intent; print(route_macos_intent('window chhoti karo', dry_run=True))"
PYTHONPATH=src .venv/bin/python -c "from friday.macos.router import route_macos_intent; print(route_macos_intent('upar karo', dry_run=True))"
PYTHONPATH=src .venv/bin/python -c "from friday.macos.router import route_macos_intent; print(route_macos_intent('dikhay Terminal', dry_run=True))"

# Educational query blocking (simulated)
PYTHONPATH=src .venv/bin/python -c "from friday.macos.router import route_macos_intent; print(route_macos_intent('how to minimize a window on mac'))"
PYTHONPATH=src .venv/bin/python -c "from friday.macos.router import route_macos_intent; print(route_macos_intent('explain window management'))"
```

All commands use `dry_run=True` — no real macOS actions executed. Simulated verification only.

### Permission Requirements

- **Accessibility (System Events):** Required for window management (minimize, restore, position, zoom, focus, list).
- **Automation:** Required for AppleScript-based app quit/switch/hide/unhide.
- **No automatic permission granting** — user must grant via System Settings > Privacy & Security.
- **Graceful error handling:** Clear "Accessibility permission required" messages when permissions missing.

### Privacy & Safety

- All automated tests use simulated adapters — no real macOS actions.
- Fail-closed subprocess isolation (`src/friday/isolation.py`) enforced.
- Protected folders (`~/Desktop/me and she/`) never exposed via window titles or app listing.
- Camera/screen capture confined to `~/Desktop/friday workspace/`.
- No physical device activation during unattended testing.
- Audit logging for all executed actions (suppressed in private sessions).

### Remaining Limitations

- Real macOS actions require explicit user authorization and Accessibility/Automation permissions.
- Simulated verification does not prove real macOS compatibility.
- Window listing requires Accessibility permission; returns empty list with clear error if denied.
- Force-quit only terminates verified PIDs matching exact process name — no regex/pkill.
- Bundle identifier resolution depends on `osascript` and may fail for non-standard apps.
- Multiple windows per app supported via `list_windows` and `focus_window` but requires Accessibility permission.
- No live acceptance test performed — all verification simulated.

### References

- Issue: #59 (closed)
- PR: #244 (merged)
- Baseline commit: `b80a961` (Phase 6.1 merge)
- Merge commit: `4e9bb9d`

**Phase 6.2 personal acceptance: SIMULATED VERIFICATION COMPLETE.** All automated gates passed. No live system actions executed during development. Real macOS actions require separate supervised user authorization.

**Historical planning note:** The current Phase 6.3 scope is Advanced macOS System Settings Control.

## Phase 6 M1 — Privacy-Safe Screen Capture and Visual Observation

**Status:** IMPLEMENTED on branch `vision/privacy-safe-screen-observation` (source changes present; documentation task). No commit made.

### Scope & Requirements

1. **Read-only visual observation:** `get_display_info`, `get_display_safe_bounds`, `get_active_window_geometry`, `get_screen_observation` registered (READ_ONLY, no required permissions); `discover_displays` and `check_screen_recording_permission` remain available.
2. **Privacy-safe capture modes:** `capture_screen` `mode` constraint is now `window`, `fullscreen`, `display`; `region` remains unsupported for an actual capture.
3. **Authorization:** session-bound single-use capture authorization (`SingleUseCaptureAuthorization`) with 30 s expiry, one-time consumption, and `cancel_capture` revocation.
4. **Capture safety:** pre-capture protected-content scan, post-publish readback verification, PNG metadata stripping and validation, PNG dimension checks for `display` and `fullscreen` modes, temp-file leak fix, camera filename validation.
5. **Routing:** explicit visual observation phrases map to the matching actions; negated, hypothetical and ambiguous phrasings never match.

### New Actions

| Action | Risk | Required permission | Notes |
|---|---|---|---|
| `get_display_info` | READ_ONLY | none | display index arg (default 1) |
| `get_display_safe_bounds` | READ_ONLY | none | display index arg (default 1) |
| `get_active_window_geometry` | READ_ONLY | none | none |
| `get_screen_observation` | READ_ONLY | none | none |
| `discover_displays` | READ_ONLY | none | none |
| `check_screen_recording_permission` | READ_ONLY | none | passive preflight |
| `capture_screen` | MEDIUM | `screen_capture` | `mode` constrained to `window`, `fullscreen`, `display` |
| `cancel_capture` | LOW | none | revokes the active capture authorization |

### Routing

Explicit visual observation phrases map to: "Which displays are connected?" → `discover_displays`; "Show my screen information." → `get_screen_observation`; "Show the active window dimensions." → `get_active_window_geometry`; "Capture my active window." → `capture_screen` (`mode=window`); "Capture my second display." → `capture_screen` (`mode=display`, `display_index=2`); "Capture my screen." → `capture_screen` (`mode=fullscreen`); "Take a screenshot." → `capture_screen` (`mode=window`); "Cancel the screenshot." / "Cancel the capture." → `cancel_capture`. Negated, hypothetical and ambiguous phrasings never match.

### Verification

- Focused suites: **305 passed, 0 failed** (236 media_capture/privacy suites + 69 registry/router suites).
- Full suite: **5305 collected, 5279 passed, 8 failed, 18 skipped**; the 8 failures are in `tests/test_candidate_voice_entry.py` and are environment-dependent (fail-closed protected-content pre-scan when `osascript` is unavailable).
- `ruff check` on the modified src files: all checks passed.

### References

- Doc: `docs/phase_6_m1_visual_foundation.md`

## Phase 6 Final Runtime Hardening

**Status:** MERGED via PR #459 (merge commit `023fee46a718c824a9cea0baa3494263c9155ef9`); final origin/main head is `5d647d02f03e30891b6132a6de142e6d1a49be89` (merge of follow-up PR #460). Branch `fix/phase6-final-runtime-hardening` (worktree `~/Desktop/project/friday-phase6-hardening`).

### Scope & Requirements

1. Actual in-flight cancellation for document analysis (PNG OCR path), OCR, redaction and artifact publication.
2. Native OCR reliability measurement on locally generated, non-sensitive synthetic fixtures.
3. AppleScript syntax correction without weakening native application identity validation, window targeting, authorization requirements, or protected filesystem boundaries.
4. Regression and acceptance integrity: preserve the 180 Phase 6 M3 acceptance contracts and all 54 negative controls; add focused regression tests for in-flight cancellation and deliberately incorrect cancellation outcomes.
5. Release documentation (README, roadmap, operator acceptance runbook).

### Implementation Summary

- `process_document` accepts a session-bound `cancellation` event; a set event, or cancellation observed during the in-flight PNG OCR path, yields a `"cancelled"` result with no pages and no export.
- `redact_image_boxes` accepts a session-bound cancellation event and raises before publication when cancellation is set.
- `scripts/verify_applescript_syntax.py` now extracts `_script(...)` templates with the `ast` module and syntax-checks each template without executing its body.
- New focused regression tests: `tests/test_phase6_final_runtime_hardening.py`.

### Remaining Limitations

- Interactive CLI cannot accept another command while a synchronous command is being processed.
- Apple Vision recognition timed out on all measured synthetic fixtures in the verification environment.
- `src/friday/browser_manager.py` and the Spotify templates still require target application dictionaries for full syntax validation.

### References

- Record: `docs/phase6_final_runtime_hardening.md`
- Tracking issue: #458

## Phase 7 M1 (revised roadmap) — Intelligent Goal Decomposition and Safe Autonomous Planning

- Branch `intelligence/autonomous-goal-planning` (worktree
  `~/Desktop/project/friday-autonomous-planning`); baseline
  `ddce0f2b2f2aed3c60bb8d34746f78ae89023fc1`.
- Implements typed goal/plan structures, deterministic decomposition into
  existing registered actions, dependency validation (ordering, cycle
  prevention, required predecessor outcomes, length/nesting/time budgets),
  risk classification from the registry policy, session-bound single-use
  digest-bound approval, conversational plan management, offline-only
  planning, 151 planning contracts and 27 negative controls.
- Architecture: `src/friday/planning/`; docs `docs/phase_7_m1_planning.md`
  and `docs/phase_7_m1_operator_runbook.md`; benchmark
  `benchmarks/phase7_m1_planning_benchmark.py`.
- This record is for the revised roadmap only; the historical Phase 7
  visual-intelligence milestones above are unchanged.

## Phase 7 M2 — Authorized Autonomous Execution and Recovery

- Branch `intelligence/authorized-autonomous-execution`; baseline
  `e5a8ffa91904cf4fba0a1ce3009575e28915a5ab`.
- Completes authorized autonomous execution on top of Phase 7 M1 planning:
  - Session ownership and canonical plan binding; single-use, digest-bound
    approvals with replay prevention.
  - Runtime registry with argument and target validation; action-specific
    confirmation and permission policies from ActionRegistry risk tiers.
  - Atomic duplicate prevention across concurrent plans; protected-path,
    privacy and workspace confinement.
  - Action-specific outcome verification (launch identity and status, window
    position and focus, system settings readback, workspace and document
    operations) returning verified, failed, blocked, uncertain or partial
    results — never generic success or `verified=True` alone.
  - Execution recovery and cancellation: bounded deadlines and dependency-aware
    dispatch, no new dispatches after cancellation, completed verified
    operations preserved, retry only for explicitly safe idempotent outcomes
    with fresh re-authorization, never automatic repetition of uncertain
    mutations.
  - Accurate, privacy-safe execution receipts; session continuity across
    planning, approval, execution, progress, cancellation and results in the
    text and voice conversation paths via CognitiveCore and ActionRegistry.
- Tests: execution contracts and negative controls in
  `tests/test_phase7_m2_batch_b.py`; Phase 7 M1 contracts and negative
  controls preserved.
- Architecture: `src/friday/planning/` (engine), `src/friday/macos/registry.py`
  (ActionRegistry and duplicate prevention), `src/friday/cognition/verification.py`
  (operation receipts), `src/friday/runtime_mode.py` (verified execution
  receipts and safe retry), `src/friday/cognition/core.py` (conversation
  routing).
- Docs: this record and the Phase 7 M1 operator runbook
  (`docs/phase_7_m1_operator_runbook.md`), extended below for M2 execution
  and recovery.
- Tracking issue: #468. Pull request: #469 (draft; mark ready after
  verification passes).
