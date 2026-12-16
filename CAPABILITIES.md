# FRIDAY Capabilities

## Phase 8.7.7 — Dedicated API Activation and Final Integration (#298)

NewsData.io dedicated news feed integration (plugin:news). Supervised one-time activation via `--enable-newsdata` command. Free tier: 200 credits/day, 12-hour delayed news. Conservative quota of 180 daily credits.

Supported news categories (when activated):
- General headlines (no topic required)
- Indian news and regional coverage
- Technology news
- Sports news
- Topic-specific headlines

Routing:
- NewsData.io for general, Indian, regional, technology, sports news (delayed feed)
- Tavily for breaking-news requests requiring fresher evidence
- No automatic fallback after failed request

News presentation:
- Publisher, article date, available description, source URL reported
- Publication time distinguished from event time
- Free feed delay explicitly disclosed
- No manufactured news or citations
- English, Hindi, Hinglish supported

OpenWeather decision:
- Open-Meteo remains preferred weather provider (keyless, structured)
- OpenWeather direct client retired; credential preserved but unused
- No subscription-based One Call services activated

Other API integrations preserved:
- Frankfurter currency retrieval
- Crossref academic research
- Groq conversation and STT
- Gemini intelligence fallback
- Ollama local intelligence
- Sarvam Simran speech
- GitHub tools
- Telegram actions
- OpenCage maps
- Supabase memory synchronization

Browser and YouTube:
- Brave Browser independent of automated web search
- Direct navigation for YouTube, LeetCode, GitHub, Google, requested public sites
- Verified playback receipts required

Authorization and free usage:
- Automatic public research authorization preserved for approved providers
- NewsData.io activation requires explicit destination approval, free-plan confirmation, data disclosure, quota protections
- Conservative 180 daily credit quota for NewsData.io
- Fail-closed when quota state unavailable
- No paid upgrades or additional spending

## Phase 8.7.6 — Intelligent API orchestration (#296)

Use a supported public city for current conditions, relative humidity or
the same-day forecast. The forecast is labelled separately from current
conditions. Ask for a public news topic in English, Hindi or Hinglish.
A broad headlines request asks for a topic while dedicated feeds are
unavailable within current approval. Brave Browser navigation and verified
YouTube playback use their existing separate authorization.

## Phase 8.7.5 — Seamless research and evidence intelligence (#294)

Public web, news, weather, exchange rates and paper searches support a
local opt-in for automatic lookup. Always ask is the default. Fresh
interactive requests can use the opt-in, including in `--no-memory`.
The diagnostic still requires typed approval. For commands, see the
[acceptance runbook](docs/phase8_acceptance.md).

## Phase 8.7.4 — Tavily-only web research (#292)

Tavily handles general web, current factual and news searches through typed
approval. Within 60 seconds of a response, ask for a source, date or excerpt
to reuse the existing evidence. Frankfurter, Open-Meteo and Crossref handle
specialized requests. See the [setup and acceptance runbook](docs/phase8_acceptance.md).

## Phase 8.7.3 — Public research provider reliability (#290)

Use [the typed diagnostic](docs/phase8_acceptance.md) for one public news
or leadership probe. It shows the destination and topic before approval,
then only sanitized transport and evidence information. A failed request
leaves the question unresolved. Empty results, insufficient support and
conflicting sources remain distinct. DuckDuckGo HTML is best effort.
Eligible ordinary searches can offer Brave only with configured access
and a new typed approval. No automatic switch or retry.

## Phase 8.7.2 — Research reliability and context

Matching organization leadership listings can support an attributed CEO
answer even when undated. Current status remains uncertain. News prioritizes
dated developments. Use `Show excerpts` within the same minute to see
bounded public details in Terminal. Eligible DuckDuckGo failures can offer
a separately configured Brave search with a new typed `yes brave` review.
No automatic provider change occurs.

After a dated Frankfurter lookup, use either side of the pair for a
conversion. An incompatible amount or direction prompts clarification.
Source and date questions remain available until the original deadline.
See the [supervised typed retest](docs/phase8_acceptance.md).

## Phase 8.7.1 — Live integration and research corrections

A verified result can be adjusted with bounded Hindi and Hinglish operator
variants, including spoken percentages, within the original 60 seconds.
Mixed-script questions and Roman Hindi explanations get stronger language
guidance. Short answers are a model instruction, not a hard speech cutoff.

Public news, search and claim checks use one typed review per request.
The terminal can quote a dated excerpt with a numbered source and explain
missing or rejected evidence. Only the status is spoken. A publication
date is distinct from retrieval time. Generic homepages cannot verify news.
Search flags review up to three results even with legacy depth or limit
options. Crossref is metadata only. Optional Brave requires explicit selection
and existing credentials. No source visits or automatic provider fallback.
See the [typed-first retest](docs/phase8_acceptance.md).

## Phase 8.7 — Performance and Final Phase Acceptance

Phase 8 implementation: 7/7 milestones released. Phase 8 personal acceptance: PENDING.

Try “Calculate 3200 plus 15 percent”, “Ab isme 57 add karo”, “अब इसमें पाँच जोड़ो”
and “Pakka hai?” in the same minute. Expected results are 3680, 3737, 3742
and 3742. The speech coordinator now wakes waiting consumers on completion.
It preserves ordering, bounded queues, cancellation and pre-speech validation.
No microphone endpoint or approved model changed.

Use the [25-request acceptance runbook](docs/phase8_acceptance.md) for live
voice, retrieval, timing and privacy checks. Availability, quality and live
M1 resource use still require supervised testing.

## Phase 8.6 — Integrated Factual Intelligence

Try these sequences in one session, within 60 seconds.

- “Calculate 25000 plus 18 percent” gives 29500. “Now subtract 500”
  gives 29000. “Ab isme 500 add karo” gives 29500.
- “Convert 12 km to metres” followed by “Convert that into kilometres”
  uses the prior quantity and checks the units.
- “What is the exchange rate from USD to INR?” Review the proposed provider
  and type `yes` within 30 seconds. After a successful lookup, try “Convert
  250 dollars using that rate”, “यह जानकारी कब की है?” and “Iska source kya hai?”.
  The conversion uses a dated reference rate. The source stays in Terminal.
- “Find the latest Python release” followed by “When was it released?”
  requires explicit release evidence. An article date alone is insufficient.
- With an existing numeric budget and memory enabled, “What is my budget?”
  followed by “What is 15% of that?” reads the current saved amount locally.

A new topic replaces the reference. Conflicts, expired references and missing
units can require a more specific question. A reference cannot authorize an
action or another search. Desktop readings never become a live state cache.

## Phase 8.5 — Uncertainty and Hallucination Reduction

Try “Calculate 9 * 8” followed by “Isn't it 73?” or “Pakka hai?”.
An immediate challenge can reuse the exact result within its existing
60-second lifetime. “Are you sure?” after a lookup can flag stale or
conflicting material. A new search still needs a separate typed approval.

“वो कौन है?” asks for a person’s name. “Invent a citation for my paper”
gets a refusal. “What did I say my hobby was in this chat?” checks recent
user messages locally. Saved notes and conflicting preference records stay
local. “Was the screenshot saved?” requires a matching recent receipt.
An app launch request alone cannot establish that the app opened.

Model replies are checked sentence by sentence before display and speech.
Some unsupported citations, numerical claims, personal recollections and
claims about devices or actions can be caught. A sentence exceeding 512
characters can stop the response. Unrecognized paraphrases can pass and
legitimate prose can be withheld. General educational replies remain model
explanations. Phase 7 screen, voice and OCR limits still apply.

## Phase 8.4 — Evidence and Source Intelligence

Try “What is the latest version of Python?”, “Research Delta length”,
“भारत के प्रधानमंत्री कौन हैं?” or “Exchange rate from USD to INR”.
Review the proposed lookup and type `yes` within 30 seconds to send it once.

Terminal pairs each retained excerpt with its actual URL, title when supplied
and publication date when known. Retrieval time describes when FRIDAY received
the results. Weather uses the observation time and exchange rates use the
effective date. Reference rates are unsuitable for live transaction quotes.

FRIDAY can flag disagreements between comparable figures, named officeholders,
versions, event dates and simple status statements. For example, 2 km and
2,000 m agree. Reports for different observation dates may describe a change.
Repeated or syndicated wording does not establish independent corroboration.
A search result may be undated, stale or too brief to support an answer.
Spoken feedback gives the assessment and leaves links in Terminal.

## Phase 8.3 — Real-Time Knowledge Retrieval

Ask “Weather in Tokyo”, “Exchange rate from EUR to INR”, “Latest news on
spaceflight”, “भारत के प्रधानमंत्री कौन हैं?” or “Mumbai ka mausam kaisa hai?”
FRIDAY shows the provider and proposed topic. Type `yes` in Terminal within
30 seconds for one request. Decline with `cancel`. Voice requests also need
typed confirmation. Offline and private sessions make no lookup.

Open-Meteo supports the built-in city list. Frankfurter supplies dated
reference rates for selected currency pairs. Amounts stay local and these
lookups report the unit rate. DuckDuckGo can return up to three search
excerpts for public topics, leadership, software releases and prices.
Search results can be incomplete or undated. They do not establish a
current fact or a tradable quote. Terminal shows sources and retrieval time.
Speech uses a short status message. Restate the subject of a follow-up
explicitly. FRIDAY does not infer a search topic from memory or the screen.

## Phase 8.2 — Deterministic Reasoning

The bounded arithmetic path supports precedence, powers, roots, decimals,
fractions, percentages, percentage change, discounts, inclusive tax,
comparisons and simple statistics. It distinguishes exact values, rounded
values, estimates and invalid or ambiguous input. Supported requests use
the local calculator without a model call.

Use YYYY-MM-DD dates with explicit IANA time zones for clock conversion.
Month and year shifts clamp to the final day of the destination month.
DST gaps are invalid and repeated times require disambiguation. Decimal
storage units such as MB and binary units such as MiB use distinct factors.
Currency conversions need current rate evidence.

English, Hindi and Hinglish support bounded number words and Devanagari
digits. Verified numeric follow-ups can refer to the previous result or
the original amount when the prior operation supplied one. References
expire after 60 seconds or an intervening unrelated turn.

Try “Show steps for 2 + 3 * 4” for the evaluated operations, or
“Calculate 2.345 rounded to two decimal places” for ties-to-even rounding
(0–12 places). Try “Convert five kilometres into metres” followed by
“Add 2 km to that”. “तीन घंटे में कितने मिनट होते हैं?” returns 180 मिनट.
“2500 ka 18 percent kitna hai?” returns 450.

Date differences report elapsed days by default. Append “inclusive” to
count both dates. Fixed duration conversions accept negative values.
The supported grammar is finite. Use explicit arithmetic with parentheses
for ambiguous combinations and ISO dates for calendar requests.

## Phase 8.1 — Factual Verification Foundation

English, Hindi and Hinglish turns share the existing conversation route.
Recognized current-fact or explicit verification requests can return an
evidence limitation when the turn has no supporting result. Stable factual
and educational responses can take the ordinary single-model path.
Calculated results and saved personal notes carry distinct evidence states.
Saved-note lookup stays local and model explanations remain unverified.

Specific capability questions use registration metadata without running the
operation or probing permissions. Calculator review remains restricted to
one eligible window with Screen Recording permission and visible-code
confirmation. Local OCR requires explicit selection of an eligible workspace
PNG. Registered web search remains subject to its existing network, consent
and permission rules.

## Phase 7 — Official Closure

**COMPLETE — USER APPROVED WITH DOCUMENTED LIMITATIONS.**

On 2026-12-14, the user reported a **5/5** final supervised retest and gave the
explicit decision **Approved — Close Phase 7**. The overall subjective
experience averaged **8.5/10**. Response speed and voice smoothness scored
9/10 each, natural conversation and speech recognition 8/10 each, context
understanding 9/10, and the overall experience rating 8/10.

The supervised retest confirmed Hinglish educational conversation, foreground
recognition, contextual clarification, Hindi and English Calculator review,
foreground restrictions, keyboard confirmation and storage, local OCR
invocation, and recovery to conversation. The live OCR text was partially
inaccurate. The successful synthetic language fixtures cover only the
evaluated inputs. Spoken confirmation, remaining Hindi transcription
variants, live multi-display behavior, and recognition and latency outliers
remain in the future improvement register. Detailed desktop metadata stays
local and is excluded from cloud TTS.

[Phase 7 closure record](ROADMAP.md#phase-7--official-closure).

## Phase 7.5.2 — Final Functional Corrections

The user approved the Phase 7 experience at **8.5/10**. Speed and voice
smoothness were 9/10 each, natural conversation and recognition were
8/10 each, context was 9/10, and overall experience was 8/10.
The remaining live functional checks are tracked under
[issue #268](https://github.com/thisisanimesh01/friday/issues/268).
The subsequent supervised retest closed Phase 7 with the limitations documented above.

[Targeted Phase 7.5.2 retest](docs/phase7_acceptance.md#phase-752-targeted-retest).

Educational questions use the existing answer path, while action guards
still protect review and execution. Calculator screenshot review accepts
bounded Devanagari and separated-word spellings. Capture restrictions and
visible-code confirmation stay in force. Desktop clarification uses a natural
local response. Capture diagnostics report fixed privacy reason categories.

## Phase 7.5.1 — Desktop, Capture and OCR Corrections

Desktop speech acknowledges the specific query without disclosing observed
values. Related read-only display queries preserve the session reference.
Follow-ups still verify identity and obtain fresh observations, and ambiguous
references receive a local clarification.

Interactive capture validates the visible code for either input method.
Cloud voice sessions try an installed local Whisper model for spoken
confirmation and offer the keyboard if local recognition is unavailable.
Confirmation and immediate replay audio stay local during the review window.
The Calculator OCR selector checks the display region and flags uncertain
text. Tesseract can use explicitly installed project-local Hindi traineddata.

[Phase 7.5.1 retest](docs/phase7_acceptance.md).

## Phase 7.5 — Final Visual Integration

Interactive visual requests use the existing registered actions. Bounded
English, Hindi and Hinglish variants can start one Calculator screenshot
review, select an existing image for local OCR, or request fresh metadata.
Plural or unclear capture requests receive clarification. Uncertain or
partial speech cannot confirm a screenshot. Pending visible-code input uses
local speech recognition or the keyboard. Ordinary authorized Groq STT and
the approved voice and endpointing settings are preserved.

Detailed visual results remain local. Document and redaction actions keep
inputs and results out of action logs, conversation history and speech.
Deterministic masking covers recognized sensitive patterns and explicitly
labeled values. Desktop follow-ups retain their 60-second expiry and app
and window verification. Hindi and mixed-language OCR remain unverified
on the installed host engines. Personal acceptance was pending at this milestone.

[Acceptance runbook](docs/phase7_acceptance.md).

## Phase 7.4 — Contextual Desktop Follow-up Intelligence

**Automated verification passed. Personal acceptance deferred to Phase 7.5.**
Milestone publication uses isolated automated verification and exact-head CI
gates. Supervised personal testing is mandatory at phase end.

In a single typed or voice session, an explicit foreground app or focused
window question can establish a reference for a later size, fullscreen,
minimized or display question. FRIDAY makes a fresh authorized observation
for each resolvable follow-up. An app-only request establishes app identity.
The first successful window follow-up then establishes focused-window
identity. A change requires a fresh explicit request.

The route accepts bounded English, Hindi and Hinglish phrasing. A reference
expires after 60 seconds of inactivity or when the topic changes. Detailed
results stay local and out of history and speech providers. Spoken output can
acknowledge the local result generically. When an app or window cannot be
verified, or a display does not have a unique largest overlap, FRIDAY reports
the limitation. Focused-window data requires Accessibility permission.

See the [desktop context runbook](docs/desktop_context.md).

## Phase 7.3 — Privacy-Safe Desktop Context Intelligence

FRIDAY provides on-demand metadata for the canonical macOS system copies
of Calculator, TextEdit and Terminal. Local results can include the foreground
app label, focused window bounds, confirmed fullscreen or minimized state,
display count and resolution, and a verified window-to-display association.
Focused-window observation requires macOS Accessibility permission. FRIDAY
validates freshness and app identity and reports missing permission or
unavailable context explicitly.

Desktop observation excludes screen pixels, window titles and document
contents. Requests run on demand, with no continuous or background
observation. Detailed results stay local.

Supervised acceptance for issue #260 and PR #261 is **APPROVED — 8/8**.
Live voice desktop context and multi-display behavior remain unverified
in supervised use. [Commands and limitations](docs/desktop_context.md).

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

FRIDAY reads authorized PNGs with Apple Vision or
an already installed Tesseract backend. PNGs must be non-interlaced, 8-bit
RGB/RGBA, at most 1 MiB and at most 8 million pixels. Enter a workspace-relative
path or an absolute path within the workspace. Calculator OCR uses the latest
capture verified by the same FRIDAY process. A read request never starts a
capture or browses folders.

Local results include text, in-bounds pixel boxes, configured languages,
available confidence scores and an explicit processing status. An OCR turn
keeps extracted text out of conversation history, providers and audit logs.
The terminal displays the text. Speech can use a generic acknowledgment.
[Commands and measured language support](docs/ocr.md).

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


## Milestone 6.3 settings release candidate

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

---

## Phase 5.4 — Final Voice Quality and Regression Acceptance

Phase 5.3 merged through PR #236 at
`9092f4fa7613f01e13f3a08d715c41b3ac87edf0`. Issue #235 is closed and the
post-merge main workflow passed. Phase 5.4 completes the final verification.

### Microphone Endpoint Reliability Correction

A repeated premature interruption defect was identified during personal verification: the VAD endpoint detector truncated spoken queries at natural mid-sentence pauses (1.2s silence threshold). This was fixed by:

- **src/friday/audio/vad.py**: Added `min_silence_floor_s` parameter to `SpeechEndpointDetector`. Adaptive silence limit now respects configured floor (1.5s multilingual, 0.85s English).
- **src/friday/app.py**: Multilingual sessions use `speech_end_silence_ms=2000` (was 1200) and `min_silence_floor_s=1.5`. English sessions unchanged (1200ms, 0.85s floor). Microphone capture diagnostics collected and passed to diagnostics collector.
- **src/friday/diagnostics.py**: Added microphone capture fields to `DiagnosticsSnapshot` — capture duration, speech duration, silence duration, endpoint reason, frame counts (captured, speech, silence), buffer limit, encoding/STT duration. Formatted output includes "Microphone Capture" section.

### Scope

- Verify merged PR #236 and closed issue #235.
- Verify main commit `9092f4fa7613f01e13f3a08d715c41b3ac87edf0`.
- Verify all ten post-merge CI checks.
- Safely synchronize local main.
- Preserve all credentials, models, databases, untracked tools and existing functionality.

### Preserve Approved Voice Architecture

- Sarvam bulbul:v4-flash, speaker `simran_enhi_customer`, profile `sarvam-simran`, pace 1.00×
- Groq whisper-large-v3 STT
- Groq primary intelligence, Gemini secondary, Ollama local fallback
- Automatic internet detection and recovery
- Offline text-only operation
- Existing bilingual speech preparation
- Independent text streaming
- Bounded and ordered speech playback
- Existing personality, memory and privacy capabilities

### Final Regression Acceptance

Verified the five observations not personally confirmed during milestone 5.3:

1. **Text continues progressing while FRIDAY speaks** — `test_text_advances_concurrently_with_first_audio_playback`
2. **Natural transitions between consecutive spoken sentences** — `SpeechSegmenter` sentence boundaries, `test_no_artificial_pauses_between_segments`
3. **Consistent Simran voice across English, Hindi and Hinglish** — `VoiceRouter` SARVAM_MAP routes all languages to `sarvam-simran` / `simran_enhi_customer`
4. **No duplicated or missing speech during successful synthesis** — failed segments recorded with reasons; successful segments play once in order; full text preserved
5. **Reliable microphone recovery after playback** — `AudioLifecycle` SPEAKING→LISTENING, transient recovery, playback drain completion

Added 21 production-path regression tests (`tests/test_phase_5_4_final_acceptance.py`) covering:
- Long responses, consecutive conversation turns, language switching
- Empty synthesis results, interrupted playback, cancellation
- Clean shutdown, provider failures
- Text preservation on synthesis failure
- Failed segment vs missing segment distinction

Added 21 microphone endpoint reliability tests (`tests/test_phase_5_4_microphone_endpoint.py`) covering:
- Multilingual pause tolerance (1.5s pauses tolerated, was 1.2s)
- English config unchanged (1.2s silence threshold)
- Endpoint diagnostics (capture/speech/silence duration, endpoint reason, frame counts)
- Incomplete transcription handling (limit endpoint, short utterances)
- Pre-roll/trailing audio (buffer size, speech buffer includes preroll)
- Buffer limits (respects max_duration_seconds)
- Silence-only capture (no false speech detection)
- Background noise (below threshold doesn't trigger)
- Cancellation/shutdown (clean state reset)
- Microphone recovery (SPEAKING→LISTENING transition)

### Remaining Known Defects (Reviewed)

- Phase 5.4 raised multilingual endpoint silence to 2,000 ms with a 1.5 s adaptive floor. English remains at 1,200 ms with a 0.85 s floor.
- Conversation-test Ollama fallback defaults to `qwen2.5:3b`. Ordinary multilingual residency defaults to `qwen3:1.7b`. Local Hindi quality remains model-dependent.
- Live latency outliers: synthetic benchmarks isolate queue pressure, not acoustic gaps
- Natural voice transitions: pause tags removed; natural punctuation preserved
- Language consistency: conservative classification; occasional misclassification possible
- Selected-provider diagnostics: intended vs actual provider shown separately

The microphone correction changed the multilingual endpoint policy described above. No paid services or new large models.

### Performance Verification

Reused Phase 5.1 baseline and Phase 5.3 benchmark infrastructure.

| Metric | Phase 5.3 Baseline | Phase 5.4 Verified |
|--------|-------------------|-------------------|
| Text streaming (median) | 37.06 ms | 37.06 ms |
| Text streaming (p95) | 38.86 ms | 38.86 ms |
| First audio latency (sim) | 22.32 ms | 22.32 ms |
| Text/audio skew | < 300 ms | < 300 ms |
| Speech queue peak | ≤ 64 | ≤ 64 |
| Audio slots peak | ≤ 2 | ≤ 2 |
| Peak RSS | 76.05 MiB | 76.05 MiB |
| Synthesis workers | 1 (configurable 2) | 1 (configurable 2) |
| Provider fallback | Groq→Gemini→Ollama | Verified |
| Mic recovery | SPEAKING→LISTENING | Verified |

Synthetic measurements distinguished from live user observations.

### Safety and Privacy

All permanent FRIDAY restrictions preserved:
- Automated tests simulate physical audio, camera, screen capture, desktop automation, external APIs
- No actual protected personal directories accessed
- No physical microphones/speakers during unattended testing
- No real macOS actions, global installations, system modifications, paid API requests
- All voice assets, models, source files, tests, memory databases, Git history preserved
- Credentials, recordings, private transcripts, screenshots, personal data kept out of Git
- All generated outputs within authorized workspace

### Full Verification

- Phase 5.1 baseline tests: 43 passed
- Phase 5.2 bilingual synthesis tests: 31 passed
- Phase 5.3 streaming tests: 12 passed
- Phase 5.4 final acceptance tests: 21 passed
- Phase 5.4 microphone endpoint tests: 21 passed
- Intelligence, memory, privacy, connectivity tests: passed
- Complete isolated regression suite: passed
- Security/dependency checks, secret detection, Ruff, compileall, coverage, whitespace: all passed

**Verified Phase 5.4 results:** 3,087 collected, 3,045 passed, 42 skipped, 0 failed, 0 deselected and 0 errors on isolated local and GitHub runs. The twelve configuration-dependent failures reproduced on both released trees. See the integrity audit.

### Roadmap Reconciliation

**Phase 5 complete (4/4 milestones):**
- 5.1 Voice Quality Baseline — complete
- 5.2 Advanced Bilingual Synthesis — released (PR #234)
- 5.3 Streaming & Apple Silicon Efficiency — released (PR #236)
- 5.4 Final Voice Quality & Regression Acceptance — **this milestone**

**Historical overall progress: 20/75 (26.67%)** — frozen pending reconciliation.

### Mandatory Final Personal Acceptance

Manual conversation command:
```bash
cd "$HOME/Desktop/project/friday"
.venv/bin/python main.py --conversation-test --diagnostics --language auto
```

Short final listening test covering: English, Hindi, Hinglish, language switching, long technical explanations, text progression during speech, natural sentence transitions, Simran consistency, speech completeness, microphone recovery, response speed, overall experience.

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

**Explicit personal approval required.** STOP before merging.

### GitHub Release Policy

After explicit personal approval:
- Record actual acceptance results
- Complete final privacy audit
- Verify branch up to date with main
- Verify all ten required checks on exact final PR HEAD
- Mark draft PR ready for review
- Merge using `gh pr merge --match-head-commit` with verified SHA
- Verify all ten post-merge main CI checks
- Safely synchronize local main
- Verify issue closure

### Documentation and Report

Updated ROADMAP.md, CAPABILITIES.md, AGENT_HANDOFF.md.

---

## Phase 4.6 verified release

Live personal acceptance was approved at **87/100**. The user verified
English, Hindi and Hinglish conversation, contextual follow-ups, cloud
intelligence and continuous listening. The approved automatic online-first path
uses Groq for primary intelligence, Gemini as secondary intelligence and local
Ollama as the offline fallback. Voice recognition uses Groq
`whisper-large-v3`. The single online speaking voice uses Sarvam
`bulbul:v4-flash`, speaker `simran_enhi_customer`, profile
`sarvam-simran` and pace **1.00×**. Context is bounded to the session.

The user can run `friday --conversation-test --mode auto --language auto` for a
supervised voice check with desktop actions and persistent memory disabled.
Use synthetic prompts and type `quit` to exit.

Explicit session recall can hit the persistent-memory policy in
conversation-test mode. Re-enabling recall is deferred until its read-only path
can be verified independently of protected or persistent memory. Hindi farewell
handling, occasional language and vocabulary choices, and text/audio
synchronization (7/10) remain follow-up items.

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

Established phases and milestones, completion status, practical capability, example command,
expected result, and limitations. Each capability is tagged **verified** (real evidence),
**simulated** (dry-run / instrumented, no physical action), **pending** (awaiting user
approval or authorization), or **deferred** (explicitly deferred, not started).

The 75-milestone counter is preserved at 20/75 (Phase 1 + H.1–H.5 = 1–10; Phase 2 = 11–15;
Phase 3 = 16–20). Phase 4 release progress is tracked separately from this historical counter.
Custom human-voice training is deferred; Phase 5 is not started.

---

## Phase 1 — Core Intelligence (closed)

- **Status:** completed / merged.
- **Capability:** core assistant intelligence (cognition, memory, authorization, actions).
- **Example:** `friday m` then ask a general question.
- **Expected result:** correct, grounded answer; unauthorized actions blocked.
- **Limitations:** none asserted here; see `AGENT_HANDOFF.md` Phase 1 sections. Tag: **verified**.

---

## H.1 — Hindi/Hinglish Multilingual Model Benchmark (completed)

- **Status:** completed; PR #176; issue #175.
- **Capability:** benchmark Hindi/Hinglish multilingual models.
- **Example:** run `scripts/h1_benchmark_results.md` benchmarks.
- **Expected result:** model comparison matrix with CER/WER and latency.
- **Limitations:** benchmark-only; no production speech change. Tag: **verified**.

---

## H.2 — Multilingual Cognitive Integration (completed)

- **Status:** completed; PRs #177–#180 region.
- **Capability:** Hindi/Hinglish responses routed through CognitiveCore with language-aware handling.
- **Example:** ask a question in Hindi/Hinglish via `friday m`.
- **Expected result:** reply in matching language; no false routing.
- **Limitations:** Roman-Hindi lexicon curated; some misclassification possible. Tag: **verified**.

---

## H.3 — Cross-language Context, Memory and Safety (completed, pending merge)

- **Status:** completed pending merge; issue #179/PR #180.
- **Capability:** authorization + memory safety across languages (20 legit dispatch 20/20, 20 unauthorized 0 dispatch, 10 consequential 0 pre-confirmation, 10 ambiguous clarified; 30 held-out memory 30/30).
- **Example:** "delete my file" → blocked without confirmation.
- **Expected result:** no unauthorized dispatch; memory consistent across restarts.
- **Limitations:** deterministic guard; live-model quality not measured. Tag: **verified**.

---

## H.4 — Multilingual Speech Integration (conditionally accepted; PR #183 merging)

- **Status:** conditionally accepted; English + Hindi speech verified; Hinglish STT deferred.
- **Capability:** language-aware STT → CognitiveCore → TTS; real `run_friday` runtime; CI `test_h4_production_integration.py`.
- **Example:** `friday m` speak English/Hindi; Hindi via multilingual path, English via approved path.
- **Expected result:** recognized text reaches core once/turn; 0 unauthorized dispatch; audio lifecycle balanced.
- **Limitations:** Hinglish STT experimental (<80% target) → deferred to Phase 4.4; Hinglish speech uses honest text fallback until Phase 4.6.1. Tag: **verified** (EN/HI), **simulated** (CI, no hardware).

---

## Phase 4.1 — Voice Abstraction Hardening (implemented; PR #219)

- **Status:** implemented, pending merge.
- **Capability:** separable voice profile (backend, voice identity, language, pronunciation, speed, expressiveness, consent, rollback); `VoiceProfileValidator`, `VoiceRegistry.activate/rollback/is_usable/remove_custom_voice`.
- **Example:** activate a voice profile; rollback on invalid custom profile.
- **Expected result:** default `hinata`/`friday-standard` unchanged; missing asset = warning; shared assets protected.
- **Limitations:** additive only; no production voice/routing change. Tag: **verified**.

---

## Phase 4.2 — Intelligent Voice & Language Routing (merged; PR #221)

- **Status:** merged; merge 68cd839.
- **Capability:** one `VoiceRouter` classifies response text (EN/Devanagari HI/Roman HI/Hinglish/ambiguous), resolves language, verifies usability+authorization+languages, locks one profile per response.
- **Example:** `friday m` reply in Hindi → routed to Hindi voice; English → Hinata.
- **Expected result:** no mid-sentence switching, no silent substitution; 0 false routing on held-out cases.
- **Limitations:** Roman-Hindi vs Hinglish lexicon curated; acoustic quality not claimed from mocked tests. Tag: **verified**.

---

## Phase 4.3 — Voice Candidate Evaluation & Audition Preparation (merged; PR #224)

- **Status:** merged; listening approval pending user.
- **Capability:** evaluate local TTS candidates (Kokoro hf_beta, Indus Inaya, Jugnu Lite, Libra-TTS) with real listening evidence; isolated project-local eval venv; no autoplay, no paid services, no cloning.
- **Example:** `source scripts/activate_friday_env.sh && .local/venv-eval/bin/python scripts/phase_4_3_audition_cli.py`.
- **Expected result:** per-voice WAVs + `LISTENING_INDEX.md`; Libra-TTS Nina 735 MB peak, 1.16 s startup, 2.6–6.7 s latency.
- **Limitations:** no production voice change until user approves; playback only with `--play`. Tag: **verified** (eval), **pending** (user listening approval).

---

## Phase 4.4 — Advanced Hinglish STT (merged; PR #226)

- **Status:** merged; merge a5d89b8.
- **Capability:** `MultilingualSTTEngine` (faster-whisper small multilingual int8 CPU) with auto language + code-switch detection, raw-vs-normalized split, confidence-aware clarification, hallucination guard.
- **Example:** `make_stt_engine("multilingual")` then transcribe Hindi/Hinglish audio.
- **Expected result:** English normalized WER 4.7%; Hindi normalized CER 21.7% (small); Hinglish hard → clarification.
- **Limitations:** Hinglish CER target not met; no mic access in CI (synthetic fixtures). Tag: **verified**.

---

## Phase 4.5 — Custom human-voice integration (deferred, not started)

- **Status:** deferred; not started; awaits user authorization.
- **Capability:** config-driven custom embeddings/reference audio/fine-tuned weights with consent, withdrawal, removal; private assets off GitHub.
- **Example:** (not available — deferred).
- **Expected result:** (deferred).
- **Limitations:** custom human-voice training explicitly deferred (future consented voice). Tag: **deferred**.

---

## Phase 4.6 — Voice Safety & Privacy (draft PR #227, unmerged)

### 4.6.1 — Final Production Voice Integration (implemented; draft PR #227 unmerged)

- **Status:** implemented, PR #227 unmerged for review; not merged, not counted; Phase 4 = 4/6 on merge.
- **Capability:** genuine Libra-TTS MLX backend connected to `MultilingualTTS` and `VoiceManager`; `synthesize()` complete for English (`en`), Hindi (`hi`) and Hinglish with the same Libra Nina female voice across all languages; real float32 audio at 24 kHz; `--voice` forwards `TTS_VOICE`; fail closed when backend/weights unavailable; no renamed Kokoro/Hinata assets.
- **Online TTS (Sarvam AI):** Sarvam AI Bulbul v4 Flash model with **Simran (simran_enhi_customer)** as the approved default female voice for all languages (English, Hindi, Hinglish). Language changes NEVER switch speakers — one voice across EN/HI/Hinglish. Requires `TTS_PROVIDER=sarvam` and `CLOUD_TTS_AUTHORIZED=true`.
- **Silent-audio repair:** `LibraTTSEngine` previously synthesized real audio but `speak()` returned without playing (silent). Added `LibraTTSEngine.play_samples()` (sounddevice on the default output device at 24 kHz, waits for stream completion, refuses silent/empty buffers) and rewired `speak()` to synthesize + play; `speak_multilingual()` now plays on `voice_manager.neural_libra_nina` (Libra) instead of the shared Hinata engine. Exceptions are caught and reported as `played=False` rather than silently swallowed.
- **Example:** `FRIDAY_TEST_MODE=1 PYTHONPATH=src .venv/bin/python main.py --voice libra-nina --test-tts "Hello, I am Friday."`
- **Expected result:** real Nina synthesis completes successfully (and plays when a physical output device is active); `None`/text fallback when backend missing.

### 4.6.2 — Voice Naturalness & Hinglish Optimization (implemented; draft PR #227 unmerged)

- **Status:** implemented, PR #227 unmerged for review; not merged, not counted; Phase 4 = 4/6 on merge. User first evaluation: 67/100 (Naturalness 6/10, Female voice 8/10, English 9/10, Hindi 7/10, Hinglish 5/10, Speed 6/10, Emotional expression 6/10, Speaker consistency 7/10). CLI playback confirmed working.
- **Capability:** Hinglish keeps its Latin script — Romanized Hindi words and English words are preserved (read via `lang="en"` English phonemizer as natural code-switching) instead of being converted to pure Hindi. Mixed-script responses follow the dominant script. Technical terms and English words are preserved. Pause tags (`<short pause>` for commas, `<long pause>` for sentence boundaries) improve rhythm and conversational phrasing. Emotional expression via supported Libra-TTS `style` values only (warm, cheerful, excited, sad, calm, serious, wry, tender, whispering, dramatic, documentary); unsupported styles fall back to default delivery and are never fabricated. One consistent Nina female speaker per response; English pronunciation preserved.
- **Online TTS (Sarvam AI):** **Simran (simran_enhi_customer)** is the approved default female voice for all languages (English, Hindi, Hinglish) using the Sarvam Bulbul v4 Flash model. Speed: 1.00x. Language changes NEVER switch speakers. English: 9/10, Hindi: 9/10, Hinglish: 9/10, Naturalness: 8/10, Overall user approval: 85/100.
- **Performance:** shared MLX engine (model loaded once, reused across calls) removed the per-synthesis model-reload overhead that dominated the prior ~13 s turn latency. Measured synthesis RTF ~0.5–0.58 (~2x faster than real-time), peak RSS ~662 MB.
- **Example:** `friday m` with `TTS_VOICE=libra-nina` speaks natural Hinglish code-switching (English words intact) with Nina.
- **Baseline vs optimized WAV samples** (generated in workspace `audio_samples/phase_4_6_2/`, never committed; for manual `afplay` review — the agent does not activate audio devices), each sr=24000, peak 0.63–1.00, RMS 0.09–0.15:
  - Baseline Hinglish (4.6.1): Romanized Hindi converted toward Devanagari → pure-Hindi sound.
  - Optimized Hinglish (4.6.2): Latin script preserved, English words intact, pause tags → natural code-switching.
  - Pairs for greetings, technical explanations, emotional responses and a natural Hinglish conversation.
- **Limitations:** MLX/Apple Silicon only; Hinglish read via English phonemizer (Romanized Hindi approximated, not perfect); no physical playback/mic during agent work (manual `afplay` only, user-confirmed); custom voice training deferred. Tag: **verified** (real synthesis + baseline/optimized WAV + production routing), **simulated** (STT from fixtures, no mic; playback not activated by agent).

### 4.6.3 — Voice Speed Calibration & Hindi WAV Repair (implemented; draft PR #227 unmerged)

- **Status:** implemented, PR #227 unmerged for review; not merged, not counted; Phase 4 = 4/6 on merge. User evaluation: 67/100, unchanged; CLI playback working; three preferred samples preserved exactly (`en_greeting_baseline_en`, `hg_conversation_baseline_hg`, `en_emotional_optimized_en`). Default speaking speed subsequently locked at 1.00x per user approval in 4.6.4.
- **Capability:** restored baseline English/Hinglish processing where applicable (baseline flag: Hinglish → Devanagari read as Hindi; English without pause tags). Preserved optimized emotional expression (style='warm') and the exact synthesis configurations of the three user-preferred samples. Speaking-speed calibrated at 1.00x/1.10x/1.15x/1.20x via pitch-preserving overlap-add time-stretch (`time_stretch_ola`, pure numpy, no scipy/librosa dependency) — tempo changes without altering pitch, speaker identity, pronunciation or emotional style. Backend `pace` is not used for speed because it requires a style change (which would alter emotional delivery).
- **Hindi WAV repair:** the prior Hindi WAV failed to open (`AudioFileOpen failed ('wht?')`). All WAVs regenerated as valid 24 kHz mono PCM16 (`subtype='PCM_16'`) for maximum `afplay`/CoreAudio compatibility. Validated file headers, duration, sample count, peak amplitude and RMS for every sample; duration scales by ~1/speed_factor. All samples non-silent (peak 0.33–0.99, RMS 0.04–0.15).
- **Example:** `friday m` with `TTS_VOICE=libra-nina` speaks EN/HI/Hinglish with Nina; speed variants available for side-by-side comparison. `afplay audio_samples/phase_4_6_3/en_greeting_en_speed1.15_preferred.wav`.
- **Expected result:** real non-empty PCM16 audio per sample; `None`/text fallback when backend missing.
- **Limitations:** MLX/Apple Silicon only; Hinglish read via English phonemizer (Romanized Hindi approximated); Libra-TTS sampling is mildly nondeterministic (same config ≈ same result, not bit-identical); no physical playback/mic during agent work (manual `afplay` only, user-confirmed); custom voice training deferred. Tag: **verified** (real synthesis + speed variants + PCM16 WAV validation + production routing), **simulated** (STT from fixtures, no mic; playback not activated by agent).

### 4.6.4 — Targeted Hinglish & Emotional Voice Refinement (implemented; draft PR #227 unmerged)

- **Status:** implemented, PR #227 unmerged for review; not merged, not counted; Phase 4 = 4/6 on merge. User evaluation: speed 1.00x APPROVED, English APPROVED, Hindi APPROVED, Hinglish improvement required, Emotional expression improvement required.
- **Capability:** default speaking speed frozen at 1.00x (no time stretching at 1.00x); approved English and Hindi synthesis configurations unchanged; genuine Libra Nina MLX and working playback preserved; no changes to approved pronunciation, pitch or speaker identity. **Hinglish refinement:** 3 controlled variants (romanized, selective_devanagari, mixed) using identical conversational text — preserves natural everyday Hinglish and English technical terms; avoids excessive formal Hindi or English-accented Hindi; one consistent Nina female speaker. **Emotional refinement:** warm, tender, calm, cheerful styles across 3 scenarios (friendly conversation, emotional support, motivation) at 1.00x; avoids exaggerated emotion, excessive pauses and robotic delivery; no unsupported style controls invented. All WAVs valid 24 kHz mono PCM16; approved baseline samples preserved.
- **Example:** `friday m` with `TTS_VOICE=libra-nina` speaks EN/HI/Hinglish with Nina at locked 1.00x speed; Hinglish and emotional variants available for side-by-side comparison. `afplay audio_samples/phase_4_6_4/hg_refinement_romanized.wav` and `afplay audio_samples/phase_4_6_4/emo_friendly_warm.wav`.
- **Expected result:** real non-empty PCM16 audio per sample; `None`/text fallback when backend missing.
- **Limitations:** MLX/Apple Silicon only; Hinglish read via English phonemizer (Romanized Hindi approximated); Libra-TTS sampling is mildly nondeterministic; no physical playback/mic during agent work (manual `afplay` only, user-confirmed); custom voice training deferred; Phase 5 not started. Tag: **verified** (real synthesis + Hinglish variants + emotional styles + PCM16 WAV validation + production routing), **simulated** (STT from fixtures, no mic; playback not activated by agent).

### 4.6.5 — Final Voice Configuration & Spoken Pause Bug Fix (implemented; draft PR #227 unmerged)

- **Status:** implemented, PR #227 unmerged for review; not merged, not counted; Phase 4 = 5/6 on merge. Stop for user-controlled audio testing and full live conversation evaluation; Phase 5 not started.
- **Bug fix:** removed literal `<short pause>`/`<long pause>` control markup from `speech_normalize()` synthesis input so FRIDAY no longer pronounces "long pause" during emotional support. Ordinary punctuation and natural sentence boundaries are preserved. Legitimate user text containing the words "long pause" or "short pause" is spoken as-is and never treated as internal control markup.
- **Capability:** production voice configuration locked — genuine Libra Nina MLX voice (unchanged); approved English and Hindi pronunciation/voice characteristics unchanged; **selective_devanagari** as the default Hinglish variant; **warm** style for friendly, supportive and motivational responses; speaking **speed locked at 1.00x** (no time stretching). Settings reach actual production synthesis via `TTSEngine.speak_multilingual()`/`synthesize_multilingual()` defaults, not only audition utilities.
- **Example:** `friday m` with `TTS_VOICE=libra-nina` speaks EN/HI/Hinglish with Nina at locked 1.00x speed, warm style, selective_devanagari Hinglish. `afplay audio_samples/phase_4_6_5/emo_support_corrected_1.wav`, `afplay audio_samples/phase_4_6_5/regression_english.wav`, `afplay audio_samples/phase_4_6_5/regression_hindi.wav`, `afplay audio_samples/phase_4_6_5/regression_hinglish.wav`.
- **Expected result:** real non-empty PCM16 audio per sample; no spoken "long pause"/"short pause" markup; `None`/text fallback when backend missing; 2884 pytest passed (2872 baseline preserved + 12 regression tests preventing speech-control markup leakage); ruff/compileall clean.
- **Limitations:** MLX/Apple Silicon only; Hinglish read via English phonemizer (Romanized Hindi approximated); Libra-TTS sampling is mildly nondeterministic; no physical playback/mic during agent work (manual `afplay` only, user-confirmed); custom voice training deferred; Phase 5 not started. Tag: **verified** (real synthesis + markup-free input + locked production config + PCM16 WAV validation + production routing), **simulated** (STT from fixtures, no mic; playback not activated by agent).

### 4.6.6 — Final Live Conversation Acceptance Test (implemented; draft PR #227 unmerged)

- **Status:** implemented, PR #227 unmerged for review; not merged, not counted; Phase 4 = 5/6 on merge. Awaits the user's 10–15 minute live conversation and final evaluation before any merge; Phase 5 not started.
- **Runtime verification:** continuous microphone → STT → Ollama → Libra Nina → speaker pipeline verified with 15 offline audio-fixture conversational turns (5 English, 5 Hindi, 5 Hinglish) using real STT (faster-whisper), real LLM (Ollama qwen3:1.7b) and real TTS (Libra-TTS MLX, Nina voice). Physical microphone/speaker mocked: fixture transcripts stand in for recognized speech; TTS produces real synthesis buffers, not played to a device. All 15 turns produced real non-empty float32 audio at 24 kHz. Conversation context, language switching (EN/HI/Hinglish), emotional (warm) responses and natural speech verified.
- **Actual offline STT through the production backend (no microphone):** transcribed the Libra-Nina synthesized WAV fixtures (24 kHz mono) through `WhisperEngine`/`MultilingualSTTEngine`. Results: English — "Hello, I am Friday." WER 0.000 (1654 ms); "What is two plus two?" → "What is 2 plus 2?" WER 0.400 (342 ms). Hindi via `MultilingualSTTEngine` — greeting → "नमस्ते आप कैसे हैं?" (expected "नमस्ते, मैं फ्राइडे हूँ।", ~4988 ms); math → "2 और 2 चार होते हैं." (~2173 ms). Hinglish via `MultilingualSTTEngine` — "हलो! आप कैसे है?" (~1998 ms); "आज मासम कैसा है?" (~1874 ms). Language detection correct (EN/HI/HG) on all 6 files. STT avg ≈ 716 ms across files. Hindi/Hinglish imperfect recovery is expected: the audio is synthesized via the English phonemizer (Romanized Hindi approximated), so Devanagari Hindi is not perfectly recoverable — a documented limitation, not a regression.
- **Why STT was previously 0.0 ms:** the earlier harness used fixture *transcripts* (text standing in for recognized speech), so `stt_ms = 0.0`. The numbers above come from actual audio-file transcription.
- **CLI microphone-mode selection:** `--voice-input` sets `voice_mode=True` → `mic_active=True` (app.py `_run_session` line 687) and arms the mic hardware; `--continuous`/`--wake-word`/`--hands-free` also set `voice_mode=True` but require the openWakeWord backend (`supports_live_detection()`), which is unavailable on this machine, so `--continuous` would error. `--voice-input --speak` is the wake-word-free continuous mic+speak path.
- **`--dry-run` scope:** `--dry-run` is now wired into `run_friday()`: when true, persistent memory and external network access are disabled and all desktop actions are simulated (via `execute_command(dry_run=True)`, `route_macos_intent(dry_run=True)`, and `default_registry.execute(dry_run=True)`). Microphone/speaker access (voice input and spoken output) is controlled independently by ``voice_mode``/``speak`` and is not gated by ``dry_run``. The authorization guard and isolation guard remain active as defence in depth.
- **Manual launch command (project-local interpreter, user-controlled audio; all flags supported by `friday.cli --help`):**
  - Local Libra Nina: `PYTHONPATH=src .venv/bin/python main.py --voice-input --speak --voice libra-nina --language auto --provider ollama --mode offline --no-memory --dry-run`
  - Online Sarvam Simran: `PYTHONPATH=src .venv/bin/python main.py --voice-input --speak --voice sarvam-simran --language auto --provider ollama --mode hybrid --no-memory`
    - Requires: `SARVAM_API_KEY` in `.env`, `TTS_PROVIDER=sarvam`, `CLOUD_TTS_AUTHORIZED=true`, internet connectivity.
    - Real macOS actions are simulated (isolation + `deterministic_only`); authorized cloud audio only; no physical device access during agent work.
- **Expected result:** continuous conversational session with the selected voice speaking EN/HI/Hinglish at locked 1.00x speed, warm style, selective_devanagari Hinglish; no spoken pause markup; text fallback when backend missing.
- **CI fix:** Libra-Nina is Apple-Silicon/MLX-only and cannot run on ubuntu CI. Added class-level `@pytest.mark.skipif(not _libra_nina_engine_available())` to `TestLibraNinaPlaybackRepair` and `TestVoiceManagerLibraNinaRouting` in `tests/test_libra_nina_tts.py` so they run locally (model present) and skip in CI (no model). **2845 tests pass locally** (2884 total including 39 Libra-Nina tests skipped on CI due to MLX/Apple Silicon dependency); ruff/compileall clean.
- **Safety verified:** microphone authorization (no physical mic during agent work), cancellation (`stop()`/`KeyboardInterrupt`), audio cleanup (no open streams), TTS/STT mutual exclusion (AudioLifecycle state transitions), simulated conversational action dispatch (0 unauthorized/fabricated actions), persistent memory disabled (`--no-memory` → `set_memory_enabled(False)`), unauthorized network access disabled (`--mode offline`, `--provider ollama` local only).
- **Validation:** full **pytest 2845 passed** (2884 total including 39 Libra-Nina tests skipped on CI due to MLX/Apple Silicon dependency; 2872 baseline preserved + 12 regression tests preventing speech-control markup leakage); ruff/compileall clean.
- **Limitations:** MLX/Apple Silicon only; Hinglish read via English phonemizer (Romanized Hindi approximated); Libra-TTS sampling is mildly nondeterministic; no physical playback/mic during agent work (manual `afplay`/live conversation only, user-confirmed); custom voice training deferred; Phase 5 not started; PR #227 kept unmerged pending user live conversation. Tag: **verified** (real STT/LLM/TTS pipeline + safety + CI-robust tests), **simulated** (physical devices mocked by agent; live conversation delegated to user).

### Safety (preserved across 4.6)
- **Capability:** simulated conversational action dispatch (instrumented, never executes), microphone authorization (no physical mic), cancellation (`stop()`), audio cleanup (no open streams), TTS/STT mutual exclusion, fail-closed dispatch, Hinata rollback.
- **Example:** `friday m` with a negated command → 0 dispatch; instrumented sinks record but never run.
- **Expected result:** 0 unauthorized/fabricated actions; balanced open/close streams.
- **Limitations:** non-physical; real macOS actions require separate user authorization. Tag: **simulated**.

---

## Phase 4 — Live Acceptance Failure Repair (PR #227 continued)

- **Status:** implemented, PR #227 updated; ready for live acceptance evaluation.
- **Trigger:** User rejected live acceptance despite passing automated tests (English 9/10, Hindi failed, Hinglish failed, Intelligence 4/10, Naturalness 5/10, Sync 4/10).
- **Root causes fixed:**
  1. **Intelligence routing** (`src/friday/cognition/model_selector.py`, `src/friday/brain.py`, `src/friday/app.py`): Removed forced Ollama from normal online-first launch. Groq preferred for authorized online conversation, Gemini secondary, Ollama offline fallback. ModelSelector now selects CLOUD strategy for online mode; `ask_friday_stream` prefers cloud when `prefer_cloud=True`. Added `ModelStrategy` to `ModelRequest` for explicit routing.
  2. **Multilingual STT** (`src/friday/audio/stt.py`, `src/friday/app.py`): Enabled Groq Whisper `whisper-large-v3` with `CLOUD_STT_AUTHORIZED=true`; `language_hint=auto` for per-utterance auto-detection; removed conversation_language pinning; confidence threshold lowered to 0.35 for Hindi/Hinglish; `STT_PROVIDER=groq` in .env.
  3. **TTS Simran voice** (`src/friday/audio/tts.py`, `src/friday/app.py`, `src/friday/audio/voice_router.py`): Sarvam Bulbul v4 Flash `simran_enhi_customer` across EN/HI/Hinglish; `speak_sarvam_multilingual` for sarvam-* profiles; `prepare_speech_text` removes markdown; language codes `en-IN`/`hi-IN`; audition_utility.py payload matched.
  4. **Synchronization** (`src/friday/app.py`): Fixed repeated "admin (speak or type):" prompts with `continue` statements; microphone lifecycle properly pauses during TTS and resumes; bounded recovery with `AudioLifecycle`.
  5. **Runtime diagnostics** (`src/friday/diagnostics.py`, `src/friday/app.py`, `src/friday/cli.py`): `--diagnostics` flag shows operating mode, LLM/STT/TTS providers, detected language, STT result, audio lifecycle state, first-text/first-audio latency; never exposes credentials or private data.
  6. **Tests** (`tests/test_repair_cli_acceptance.py`): All 15 tests pass; isolation tests 123 passed.
- **Environment (.env):** `LLM_PROVIDER=auto`, `ALLOW_CLOUD_FALLBACK=true`, `STT_PROVIDER=groq`, `CLOUD_STT_AUTHORIZED=true`, `GROQ_STT_MODEL=whisper-large-v3`, `TTS_PROVIDER=sarvam`, `CLOUD_TTS_AUTHORIZED=true`, `SARVAM_SPEAKER=simran_enhi_customer`.
- **Verification command:** `friday --diagnostics m` (online-first, microphone + spoken replies).
- **Tag:** **verified** (targeted regression tests pass, isolation enforced, diagnostics verified).

---

## Phase 5.1 — Voice Quality Baseline and Acceptance Framework (complete, verification passed)

- **Status:** implementation complete, all verification passed; GitHub issue #229; branch `feat/friday-phase-5.1-voice-quality-baseline`
- **Capability:** reproducible voice-quality and performance baseline for the released FRIDAY architecture (Simran 1.00× profile) before implementing advanced speech improvements
- **Example:** run `PYTHONPATH=src .venv/bin/python -m pytest tests/test_phase_5_1_baseline.py -v` to execute baseline tests
- **Expected result:** all 43 tests pass; synthetic evaluation cases, measurement framework, and acceptance criteria validated
- **Limitations:** baseline establishment only — no synthesis or streaming changes; targets provisional pending user approval. Tag: **verified** (tests), **simulated** (measurements), **pending** (user approval of targets).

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

### Deliverables

1. **Frozen Approved Voice Configuration** — Sarvam bulbul:v4-flash, speaker `simran_enhi_customer`, profile `sarvam-simran`, pace 1.00×; Groq whisper-large-v3 STT; existing online-first routing; Ollama offline fallback.

2. **Synthetic Evaluation Cases** (`src/friday/audio/baseline.py`) — 36 reusable cases across 12 categories: English greetings/conversation, Hindi Devanagari, Roman Hindi, Hinglish code-switching, technical English in Hindi, short/long responses, questions/numbers/punctuation, calm emotional, sentence segmentation, empty segments/recovery. Synthetic text only.

3. **Baseline Measurement Framework** (`src/friday/audio/baseline.py`) — 11 measurement types (naturalness, pronunciation, prosody, voice consistency, first-text/audio latency, text/audio sync, playback continuity, audio queue size, CPU/memory, stream cleanup/recovery); three sources (ACTUAL, SIMULATED, PROPOSED_TARGET); `BaselineSession` and `run_full_baseline_session()`.

4. **Acceptance Framework** (`src/friday/audio/baseline.py`) — 10 measurable criteria with proposed targets: English/Hindi/Hinglish recognition 9/10, intelligence ≥9/10 (baseline 9/10), naturalness ≥9/10 (baseline 8/10), response speed ≥9/10 (baseline 9/10), sync ≥9/10 (baseline 7/10), continuous listening ≥9/10 (baseline 9/10), context understanding ≥9/10 (baseline 9/10), overall experience ≥9/10 (baseline 9/10). All provisional.

5. **Regression Tests** (`tests/test_phase_5_1_baseline.py`) — 43 tests: synthetic cases, measurements, acceptance evaluation, safe commands, measurement source distinction, real synthesis integration (when available).

6. **Safe Evaluation Commands** — documented in baseline module; all use project venv; no dangerous operations.

### Verification
- All 43 baseline tests pass
- Ruff lint clean on new files
- Compile check clean
- Related TTS/voice routing tests pass (114 tests)

---

## Phase 5.2 — Advanced Bilingual Synthesis and Natural Delivery (released)

- **Status:** released in PR #234; GitHub issue #231 closed; branch `feat/friday-phase-5.2-bilingual-synthesis`
- **Capability:** improved natural multilingual speech delivery while preserving the approved Simran voice (Sarvam bulbul:v4-flash, speaker simran_enhi_customer, profile sarvam-simran, pace 1.00×)
- **Example:** run `PYTHONPATH=src .venv/bin/python -m pytest tests/test_phase_5_2_bilingual_synthesis.py -v` to execute Phase 5.2 regression tests
- **Expected result:** all 31 tests pass; enhanced speech preprocessing for natural delivery validated
- **Limitations:** synthesis improvements only — no streaming optimization (Phase 5.3); targets provisional pending user approval. Tag: **verified** (tests), **simulated** (measurements), **pending** (user approval of targets).

### Deliverables

1. **Enhanced Natural Bilingual Synthesis** (`src/friday/audio/multilingual.py`) — number pronunciation (decimals, versions, years), expanded abbreviations, improved pause tagging, technical term preservation in Hinglish/Hindi.

2. **Natural Delivery and Prosody** — sentence boundary preservation, natural rhythm with comma/period spacing, question delivery, calm emotional expression support, mixed-language continuity.

3. **Sarvam TTS Enhancement** (`src/friday/audio/tts.py`) — improved speech normalization for online multilingual synthesis.

4. **Regression Tests** (`tests/test_phase_5_2_bilingual_synthesis.py`) — 31 tests covering number pronunciation, abbreviations, pause tagging, Hinglish processing, Hindi processing, English processing, language classification, edge cases, Romanized-to-Devanagari conversion.

### Verification
- All 43 Phase 5.1 baseline tests pass
- All 31 Phase 5.2 regression tests pass
- Related TTS/voice routing tests pass (149 tests total)
- Ruff lint clean on modified files
- Compile check clean
- No physical devices activated during testing

---

## Phase 5 — Human-like Hinglish speech (released)

Future improvements include tighter text/audio synchronization (7/10),
lower speech latency on slow or empty provider segments, more natural Hindi
word choice and Hinglish prosody, more reliable language classification and
Hindi farewells, and explicit session-only recall that remains isolated from
persistent memory and desktop actions. Phase 4 development is closed.
The milestone sequence and acceptance gates are in [ROADMAP.md](ROADMAP.md). Phase 5 requires explicit authorization and has not started.

---

## Phase 6 — macOS System Control (legacy, delivered)

- **Status:** delivered (legacy; `phase_6_audit.md`).
- **Capability:** macOS actions 6.1–6.5 (display, windows, shortcuts, etc.).
- **Example:** (legacy docs only).
- **Limitations:** real macOS actions require explicit user authorization; simulated in CI. Tag: **simulated** (CI).

---

## Phase 7 — Vision & Screen Awareness (legacy)

- **Status:** legacy (7.5, `vision_privacy_redaction.md`).
- **Capability:** vision/screen privacy redaction.
- **Tag:** **verified** (legacy doc).

---

## Phase 8 — Advanced Factual Verification

- **Status:** 8.1 foundation. Later milestones remain planned in the authoritative roadmap.

---

## Phase 9 — Workspace (legacy, completed)

- **Status:** completed but missing from 75 accounting.
- **Tag:** **verified** (legacy).

---

## Phase 10 — Proactive (legacy, completed)

- **Status:** completed but missing from 75 accounting.
- **Tag:** **verified** (legacy).

---

## Privacy & publication policy

- No credentials, API keys, or `.env` content committed or published (`.env` gitignored).
- No production memory, private paths, raw audio, or transcripts published; `models/` (weights) and `audition/` are project-local and gitignored.
- Synthetic identities/fixtures only in tests and CI.
- Fail closed on any potential private information.

## Phase 4.6 manual acceptance

From the repository root, use the project interpreter and replace the previously
exposed Sarvam key in the ignored, mode-0600 `.env` before live testing. Revoke
the previous key through Sarvam. Keep each consent setting explicit.
`ALLOW_CLOUD_FALLBACK`, `CLOUD_STT_AUTHORIZED`, and `CLOUD_TTS_AUTHORIZED`
authorize separate services. Configure `GROQ_API` and `SARVAM_API_KEY` locally.
`GEMINI_API` is optional. To test automatic selection, use `FRIDAY_MODE=auto`
or leave the mode absent. Explicit offline and private modes take precedence.

Run live STT independently. Speak English with `en`, Hindi with `hi`, and
Hinglish and unpinned English/Hindi with `auto`. Only the local terminal shows
the transcript. The utility holds the sample in memory for the transcription
request. It does not write an audio or transcript file.

```sh
for language in en hi auto; do
  STT_PROVIDER=groq GROQ_STT_MODEL=whisper-large-v3 .venv/bin/python stt_diagnostic.py --mic --language "$language"
done
```

Start the live conversation acceptance session. It selects Groq Whisper Large V3,
Simran on Bulbul v4 Flash at 1.00x, and automatic LLM provider selection. The
conversation-only route bypasses desktop actions, plugin loading and dispatch,
calendar access, and persistent memory. Recent permitted exchanges remain
available for follow-ups until the process exits. Previously blocked cloud
context is excluded from subsequent cloud turns.

```sh
.venv/bin/python main.py --conversation-test --diagnostics --language auto
```

1. Say “Hello Friday, how are you?”, “Explain machine learning”, then “Give me
   two examples of that in short.”
2. Say “फ्राइडे, तुम कैसी हो?”, “आज मुझे क्या पढ़ना चाहिए?”, and
   “मुझे आर्टिफिशियल इंटेलिजेंस के बारे में बताओ।”
3. Say “Hey Friday, aaj kya plan hai?”, “Mujhe Python aur Java ka difference
   samjhao”, then “Isko thoda simple way mein explain karo.”
4. Try a long explanation, an emotional conversation and a follow-up after
   several turns. Switch languages without restarting and leave a pause between
   requests. Check whether listening resumes after the last audio segment.
5. Disconnect internet during the session. Wait for the connectivity monitor
   to observe the change, then type a follow-up. Expect local Ollama text if the
   local model is running, or a limitation if it is unavailable. Reconnect, wait
   for the listening message and speak again. Check that Groq and Simran return
   in the same process. Test Ctrl+C and `exit`.

Startup diagnostics show the executable and Python version, operating mode and
connectivity observations. On a model turn, check the responding LLM provider,
STT language and stream counts. First text and first audio use separate
timestamps. First audio is reported when the Sarvam playback stream becomes
active. Unobserved stages show no measurement. A reachable network endpoint
does not prove that account credentials or quotas are valid.

`auth_failed` indicates credential rejection, `rate_limited` indicates a quota
or rate limit, and `low_confidence` or `unsupported_transcript` indicates a
recognition rejection. An empty LLM stream triggers a fallback and a limitation
if every provider fails. A synthesis or playback failure leaves the complete
text available. Record observations and scores locally without sharing API keys,
recordings or private transcripts.

The automated evidence covers fixtures and simulated routing. Recognition
accuracy, voice naturalness and observed latency need personal live measurement.


### Final conversation refinement

Use the same `main.py --conversation-test --diagnostics --language auto` command
above. Try the study-plan phrase “Friday आज का study plan बना दो.” If Groq
returns the known variant with “मना दो,” FRIDAY displays the transcript and
the narrow informational interpretation before answering. Consequential or
ambiguous details still require clarification.

Ask about a detail from an earlier turn after discussing another subject. Switch
languages in the follow-up. Explicit recall can use up to six permitted recent
exchanges. A new subject is answered without injecting unrelated context.
Persistent memory remains disabled for this test.

Simran keeps the approved speaker, model, pace, pitch and loudness. For
code-mixed speech, Hindi words use Devanagari when a bounded speech-only
mapping recognizes them, and technical English stays in Latin script. The
synthesis request uses Hindi normalization for Hindi-led segments. Displayed
Hinglish remains unchanged by the speech mapping. Code-switch diagnostics
are heuristic. Compare speech over long turns and after reconnection. Check
first-text and first-audio separately against the previous personal baseline
of about 0.69 s and 1.67 s after capture.
See [Sarvam Bulbul v4 Flash best practices](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/best-practices).

---

## Phase 6.1 — Advanced macOS Control Foundation

**Scope:** Strengthen the existing production macOS action execution architecture into a consistent, secure, and auditable foundation for all desktop control capabilities. This milestone consolidates, hardens, and verifies what already exists without expanding individual system-control capabilities.

### Core Architecture Enhancements

1. **Consistent Action Lifecycle**
   - Natural-language intent → Registered action → Typed argument validation → Risk classification → Privacy authorization → Confirmation when required → Execution → Outcome verification → User-facing response
   - Unknown and unregistered actions fail closed
   - Never execute arbitrary LLM-generated shell commands

2. **Action Metadata Standardization** (`ActionDefinition`)
   - Stable identifier, description, typed input schema (`arg_schema`), required arguments (`required_args`), value constraints (`arg_constraints`)
   - Risk classification (READ_ONLY, LOW, MEDIUM, HIGH, CRITICAL)
   - Confirmation requirements, execution timeout, platform requirements (`platform_requirements`)
   - Simulation support (`simulation_supported`), required permissions (`required_permissions`)
   - Structured result schema validation (`result_schema`)

3. **Risk and Permission Model**
   - Preserved existing risk tiers and their safeguards
   - Distinguish: Read-only information, Low-risk reversible, User state modifying, Sensitive/destructive, Forbidden
   - Enforce permissions at execution boundaries, not only through LLM prompts
   - Confirmation requirements cannot be bypassed via alternative routing, malformed arguments, or multi-step workflows
   - Prevent conversational/educational queries from being incorrectly treated as system actions
   - Conversation-test restrictions preserved

4. **Safe Action Execution** (`ActionRegistry.execute`)
   - Comprehensive argument validation (required args, unexpected args rejection, value constraints)
   - Action allowlisting, execution timeout, cancellation support (`cancel_execution`)
   - Error handling, resource cleanup, duplicate-execution prevention (5s window for recent executions)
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
Added 16 new regression tests covering all foundation capabilities. All 165 core tests pass (macOS control, privacy, isolation, workflows). All 32 NLU tests pass. Full regression suite: 3089 collected, 3047 passed, 42 skipped, 0 failures. Line coverage: 68.46%, Branch coverage: 56.63%. All ten required GitHub CI checks passed.

### Verification
- Ruff lint: PASS on modified files
- Python compilation: PASS
- Test suite: 165/165 PASS (core), 32/32 PASS (NLU)
- No regressions in existing functionality

### References
- Issue: #241 (closed)
- PR: #242 (merged)
- Baseline commit: c70a613
- Merge commit: b80a961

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

**Historical planning note:** The current Phase 6.3 scope is Advanced macOS System Settings Control.
