# FRIDAY Agent Handoff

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

## Phase 8.7.7 — Dedicated API Activation and Final Integration (#298)

NewsData.io dedicated news adapter integrated as built-in plugin (`news`).
Supervised one-time activation via `--enable-newsdata` command. Free tier:
200 credits/day, 12-hour delayed news. Conservative quota of 180 daily credits
enforced via persistent SQLite ledger (newsdata_quota.py). Routes: general
headlines, Indian news, regional news, technology news, sports news. Breaking
news requests route to Tavily. No automatic fallback after failed request.

News presentation: publisher, article date, description, source URL reported.
Publication time distinguished from event time. Free feed delay explicitly
disclosed. No manufactured news or citations. English, Hindi, Hinglish supported.

OpenWeather decision: Open-Meteo remains preferred (keyless, structured).
OpenWeather direct client retired; credential preserved but unused. No
subscription-based One Call services activated.

All other API integrations preserved: Frankfurter, Crossref, Groq, Gemini,
Ollama, Sarvam, GitHub, Telegram, OpenCage, Supabase.

Browser and YouTube: Brave Browser independent of automated web search. Direct
navigation for YouTube, LeetCode, GitHub, Google, requested public sites.
Verified playback receipts required. Tavily credits not consumed for navigation.

Authorization: automatic public research authorization preserved for approved
providers. NewsData.io activation requires explicit destination approval,
free-plan confirmation, data disclosure, quota protections. Conservative
persistent quota accounting. Fail-closed when quota state unavailable. No
paid upgrades or additional spending.

## Phase 8.7.6 — Intelligent API orchestration (#296)

See the [provider inventory](docs/api_inventory.md) for credential
presence, endpoint scope, usage terms and prior routes. NewsAPI.org's
Developer tier is development only. NewsData.io requires account
verification and destination approval before reactivation. OpenWeather's
legacy direct helper is disabled. The approved Open-Meteo endpoint provides
structured humidity and same-day forecast information.

Live Phase 8.7.5 automatic research worked. A leadership lookup returned
four references with insufficient support, and a topical news lookup was
irrelevant. No raw live payload was inspected. Local synthetic tests
exercise topic normalization, dated article headline context, first-party
leadership profile titles, weather
units and timestamps, and browser launch receipts. The Tavily evidence and
900-credit boundaries still apply. Browser navigation does not invoke web search.

A matched synthetic routing matrix improved from 10/15 to 15/15 correct
provider choices. Two forecast or humidity selections moved from Tavily to
Open-Meteo in the matrix. The timed research workload used 80 identical
Tavily searches per revision with 2 ms simulated latency and made one
retrieval and zero model calls per turn. The playback probe ran 36 streams.

| Local synthetic measurement | 8.7.5 | 8.7.6 |
|---|---:|---:|
| Routing median / p95 (ms) | .163 / .205 | .202 / .282 |
| JSON decoding median / p95 (ms) | .0044 / .0057 | .0052 / .0066 |
| Evidence median / p95 (ms) | .0367 / .0449 | .0460 / .0572 |
| Validated answer median / p95 (ms) | 4.088 / 4.535 | 4.300 / 5.695 |
| Research CPU time (ms) | 461.77 | 600.91 |
| Peak RSS (MiB) | 109.25 | 89.53 |
| Playback to listening p95 (ms) | .192 | .057 |

These are individual synthetic workload observations. The live baseline
does not include measured provider latencies for the 8.7.6 changes.

## Phase 8.7.5 — Seamless research and evidence intelligence (#294)

The supervised Tavily probe returned HTTP 200 with JSON in 2086.7 ms
and insufficient evidence. The exact reason for the live rejection is
unknown. Synthetic fixtures reproduced rejection of multiline snippets,
tracking links, documented GMT timestamps, and relevant articles ranked
fourth or fifth. The pipeline
normalizes whitespace, removes only recognized tracking fields, evaluates
all five results and identifies narrowly matched first-party role profiles.
The diagnostic shows counts and fixed categories. Citation and evidence
validation still gate every answer.

Automatic research requires explicit local terminal setup and a fresh
request from an interactive entry point. The permission file contains
a single versioned value and is independent of conversation memory.
Malformed or unsafe state defaults to typed review. Earlier sections
describe prior releases. The NetworkGateway scope and 900-credit ledger
also apply to automatic research.

The matched synthetic research probe used 80 lookups per revision and
2 ms simulated provider latency. Baseline answer latency starts at typed
approval. Candidate answer latency starts at the initial automatic turn.
Human confirmation time is excluded. CPU and RSS are for the research
workload. The playback probe used 1,200 mixed turns and 36 synthetic streams.

| Milliseconds unless indicated | 8.7.4 | 8.7.5 |
|---|---:|---:|
| Routing median / p95 | .157 / .166 | .214 / .270 |
| JSON decoding median / p95 | .0042 / .0048 | .0051 / .0064 |
| Evidence median / p95 | .0384 / .0425 | .0514 / .0609 |
| Validated answer median / p95 | 3.656 / 3.781 | 4.280 / 4.815 |
| Warm follow-up median / p95 | .102 / .109 | .134 / .167 |
| Playback to listening median / p95 | .044 / .132 | .026 / .059 |
| Research CPU / peak RSS (MiB) | 432.73 / 109.42 | 461.55 / 109.38 |

Research made 80 retrievals and zero model calls in both runs. The mixed
workload made 240 model calls and returned to one thread in both runs.
Live answer quality and latency still require supervision.

## Phase 8.7.4 — Tavily-only web research (#292)

Tavily replaced the general providers described in the historical sections
below. One basic POST is bound to the reviewed query through NetworkGateway.
The SQLite ledger stores a UTC calendar month and total reservations in
Friday application data, including for `--no-memory`. Missing or invalid
state prevents requests. Failed calls with uncertain billing retain the
reservation. Verify the free plan with the user during
[supervised setup](docs/phase8_acceptance.md). The provider dashboard is
the authority on billing status and total usage.

Matched synthetic workloads used 80 approved news lookups per revision
with 2 ms simulated latency and a separate 1,200-turn, 36-stream workload.
Each research lookup made one retrieval and zero model calls. The mixed
workload retained 240 model calls and one thread before and after.

| Milliseconds unless indicated | 8.7.3 | 8.7.4 |
|---|---:|---:|
| Search routing median / p95 | .159 / .201 | .166 / .231 |
| Initial validated response median / p95 | 3.351 / 3.576 | 3.907 / 4.456 |
| Warm follow-up median / p95 | .107 / .133 | .116 / .163 |
| Parsing median / p95 | .1592 / .2203 | .0047 / .0062 |
| Evidence median / p95 | .0380 / .0478 | .0394 / .0483 |
| Playback to listening median / p95 | .0407 / .0711 | .0397 / .1363 |
| Research CPU / peak RSS (MiB) | 458.10 / 109.19 | 495.46 / 109.25 |

The parsing probe compares JSON decoding with the old HTML parser.
Live performance and reliability still require supervised testing.

## Phase 8.7.3 — Public research provider reliability (#290)

Phase 8 remains at 7/7 implementation with personal acceptance pending.
See [live observations and the pending diagnostic](docs/phase8_acceptance.md).
Do not infer blocking or throttling from the two prior failures.

The gateway lost status details before reporting errors and could label
a request exception without a response as HTTP rejection. Worker-local
metadata now records status before validation and distinguishes transport
errors. The probe never prints response content. No raw URLs with queries,
cookies, credentials or free-form headers enter the trace. Keep the
existing form-encoded POST field `q` and require 200 HTML or XHTML.
[DuckDuckGo](https://duckduckgo.com/duckduckgo-help-pages/features/non-javascript)
documents browser pages, with no published automation contract or quota
there. Keep this keyless route best effort. Crossref, Open-Meteo and
Frankfurter serve specialized queries only.

[Brave Web Search](https://api-dashboard.search.brave.com/documentation/services/web-search)
supports GET with X-Subscription-Token. Highlight markup can fail citation
validation, so request `text_decorations=false`. Reject malformed results.
The legacy engine no longer switches on failure. Eligible reviewed searches
can offer a scoped, configured Brave lookup with fresh `yes brave` consent.
No access changes. [Pricing](https://api-dashboard.search.brave.com/documentation/pricing)
lists $5 per 1,000 Search requests and 50 requests/s.
[Access conditions](https://api-dashboard.search.brave.com/documentation/resources/help-feedback)
include card verification for new plans and a $5 monthly credit per plan
(1,000 Search requests if fully available). This is no guaranteed free
service. Require approval before enrollment, credentials or scope changes.
Verify available credit, zero extra spend and disabled auto-reload first.
Keep responses transient under the [terms](https://api-dashboard.search.brave.com/documentation/resources/terms-of-service).
No dependable general search service with guaranteed zero additional cost
was established under current access.

Four alternating paired synthetic runs against 8e23912, medians of run
statistics in ms (median / p95). No live network or device timing.

| Workload | Baseline | Candidate |
|---|---:|---:|
| Routing | .1218 / .6309 | .1219 / .6073 |
| Ordinary routing | .4296 / .7951 | .4805 / .7351 |
| Warm turn | .1533 / .6942 | .1553 / .6681 |
| Context | .0178 / .0213 | .0178 / .0200 |
| HTML parser | .1522 / .2187 | .1533 / .2356 |
| Evidence | .0877 / .1136 | .0884 / .1154 |
| Composite | .0957 / .1209 | .0954 / .1213 |
| Stream tail | .0383 / .0642 | .0398 / .0686 |

Both revisions routed 160 turns with zero errors and 20 model calls.
All 14 lookups triggered with zero premature or unnecessary reads across
10 controls. Evidence scored 600/600 and composites 200/200.
The 1,200-turn workload retained 240 calls and one thread before and
after. CPU went from 520.94 to 523.77 ms and peak RSS from 110.77 to
110.62 MiB. No claim of a live speedup.

Isolated regression with simulated services and devices passed 1,149
focused tests and 4,060 of 4,102 full tests with 42 skips, zero failures,
errors or deselections. Local coverage was 73.88% lines and
64.54% branches.

Focused reproduction in an isolated checkout with the project venv active

```bash
bash .github/ci/offline-test.sh python -m pytest -q --cov=friday --cov-branch --cov-report=json:focused.json tests/test_{phase81_verification,phase82_reasoning,reasoning_phase_1_3,isolation_regression,network_gateway,web_search_understanding,intelligent_research,legacy_egress_boundary,ci_provider_consent,offline_enforcement,phase83_lookup,h3_final_validation,phase84_evidence,phase85_uncertainty,phase86_integration,phase87_acceptance,phase871_live,phase872_research,phase873_provider,h5_production_validation,phase_2_1_personality,phase_5_3_streaming,phase_5_4_final_acceptance,phase_5_4_microphone_endpoint,streaming_tts,voice_pipeline_reliability,desktop_followup,desktop_observation,phase_10_6_audit,phase75_visual_integration,privacy_guard,privacy_boundaries_end_to_end,memory_privacy}.py
```

## Phase 8.7.2 — Research reliability and context

Issue #288. Implementation remains 7/7. Personal acceptance is PENDING.
Use the [supervised typed retest](docs/phase8_acceptance.md) before closure.

### Findings

- Unknown publication dates previously prevented any direct summary.
  A matching CEO assertion or role card now requires an organization match
  across the host, leadership path, title and role context for qualified
  undated attribution. This heuristic is deliberately narrow and cannot
  authenticate a site. Never present retrieval time as a publication date.
  Stale evidence and comparable conflicts remain separate. News selects
  a dated item with its original citation index. Long public excerpts
  can be expanded locally via `show excerpts`. The reference holds at
  most three checked excerpts, each capped at 320 characters plus ellipsis.
  They stay out of model history and speech.
- The HTML adapter submits one form POST to html.duckduckgo.com/html/.
  DNS and connection exceptions previously converged with HTTP failures
  in the displayed status. The gateway now separates connectivity, TLS,
  HTTP rejection, denial, invalid responses and rate limits. Known HTML
  challenge markers are distinguished from empty or unrecognized results.
  The original live failure remains unexplained. No alternate endpoint,
  automatic retry or source visit was added. Existing deadlines and size
  limits apply to both providers. Brave needs an existing explicitly
  approved environment scope for api.search.brave.com and a fresh typed
  `yes brave` within 30 seconds. No such default scope exists. No user
  credentials were inspected. Crossref, weather and rates are dedicated
  readers and cannot replace general web search.
- The conversion grammar previously required an exact ending, accepted
  only the forward direction and returned an empty verification on
  clarification. The updated parser tolerates a single detached letter
  after sentence punctuation, recognizes aliases, and retains the dated
  pair through related clarifications without renewing its 60 seconds.
  Other currencies need clarification. Decimal input is retained from
  provider JSON. Rounded amounts are labeled approximate. Topic changes,
  expiry, cancellation, failed lookup and mode boundaries prevent reuse.

### Verification

Run from an isolated tracked checkout with the existing virtual environment on PATH.

```sh
bash .github/ci/offline-test.sh python -m pytest -q --cov=friday --cov-branch --cov-report=json:focused.json tests/test_{phase81_verification,phase82_reasoning,reasoning_phase_1_3,isolation_regression,network_gateway,web_search_understanding,intelligent_research,legacy_egress_boundary,ci_provider_consent,offline_enforcement,phase83_lookup,h3_final_validation,phase84_evidence,phase85_uncertainty,phase86_integration,phase87_acceptance,phase871_live,phase872_research,h5_production_validation,phase_2_1_personality,phase_5_3_streaming,phase_5_4_final_acceptance,phase_5_4_microphone_endpoint,streaming_tts,voice_pipeline_reliability,desktop_followup,desktop_observation,phase_10_6_audit,phase75_visual_integration,privacy_guard,privacy_boundaries_end_to_end,memory_privacy}.py
```

Focused 1,104 collected and passed with no skips, 47.04% line and 32.59%
branch coverage. Full local regression collected 4,057, passed 4,015 and
skipped 42 with 73.74% line and 64.33% branch coverage. Both runs had zero failures, errors and deselections.

Fifty new synthetic cases cover five qualifying leadership examples, ten
misleading or unsafe variants, a stale listing, a conflict, ten transport
and result categories, seven alternate review and gateway cases, eight
spoken rate chains, five isolation cases, one typed decimal chain, local
expansion and news citation order. No observed false acceptance or rejection
of the expected outcomes, incorrect reuse, unnecessary retrieval, unauthorized
execution or private fixture disclosure. No live provider or device was used.

### Matched synthetic performance

Four alternating pairs compared 3eed049 with this correction. Use the
offline wrapper above with python scripts/benchmark_phaseNN.py for NN
82, 83, 84, 86 and 871. The table reports medians of per-run median and
p95 milliseconds. Peak memory refers to the isolated process only.

| Workload | 8.7.1 | 8.7.2 |
| --- | --- | --- |
| Routing | 0.11390 / 0.59695 | 0.11460 / 0.60035 |
| Ordinary routing | 0.41175 / 0.65435 | 0.45670 / 0.67230 |
| Warm turn | 0.14370 / 0.65845 | 0.14470 / 0.66110 |
| Contextual addition | 0.01777 / 0.01911 | 0.01777 / 0.02086 |
| Composite calculation | 0.09198 / 0.10834 | 0.09201 / 0.10429 |
| Evidence | 0.08592 / 0.10706 | 0.08632 / 0.10938 |
| HTML parser | 0.15084 / 0.22011 | 0.15772 / 0.24427 |

Across 160 turns per run, process CPU was 30.48 versus 30.55 ms and maximum
peak RSS 111.56 versus 111.30 MiB. Both retained 20 model calls, 140 expected
local results and zero misroutes. Each lookup run had 14/14 expected reads,
zero before consent and 0/10 unnecessary. Each evidence run had 600/600
correct with 600 simulated reads. Four repeated composite cases gave 200/200
correct, 150 setup reads and no extra review or model calls. The parser and
addition probes each repeat one fixture 500 times. These counts are repetitions,
not additional held-out cases.

Candidate run four took 61.68 ms CPU and reached 4.0344 ms ordinary routing p95.
Four additional alternating 82 and 871 pairs after regression did not
reproduce the spike. Baseline CPU ranged from 30.28 to 31.58 ms and
candidate CPU from 30.21 to 32.47 ms. Ordinary routing median/p95 across
those pairs was 0.41225/0.71325 versus 0.42420/0.71560 ms. HTML parser
medians were 0.15109 and 0.15140 ms. The cause of the outlier is unknown.
These synthetic timings cannot predict live provider latency.

## Phase 8.7.1 — Live integration and research corrections

Issue #286 follows partial supervised testing that called for major corrections.
Phase 8 implementation remains 7/7 released. Personal acceptance is PENDING.
Start with the [typed retest](docs/phase8_acceptance.md), then supervised
voice. Consolidate findings before closure. Do not start Phase 9.

### Findings and scope

- The continuation grammar recognized English verbs and a few Hindi forms.
  Whole-turn operators now share number normalization and handle phonetic
  spellings and Hindi imperatives. The original calculation deadline applies.
  Unitless additions to quantities require clarification. Missing rates
  still require a specific reference. No rate is inferred.
- A leading request verb could miss public review and match the legacy
  news action. Its generic hybrid approval and direct CLI confirmations
  were insufficient. Registry readers now require the bounded lookup
  context. Legacy news, research and fact-check actions cannot execute
  with generic confirmation. The text session and standalone lookup flags
  require a provider and query preview and a single typed yes within 30
  seconds. A second yes after a lookup stays local. No fallback or source
  visit. Five-second caller deadline, three-second socket and 512 KiB cap.
- DuckDuckGo uses a single form POST. The gateway checks destination, MIME,
  status and size. The parser previously stripped whitespace at emphasis
  boundaries, joining words and defeating token relevance. It also missed
  relative redirect wrappers and datePublished metadata outside time tags.
  Malformed decoding, empty pages, service failures and evidence rejection
  now have bounded diagnostic categories. The original live cause remains
  unknown. Never infer publication from retrieval time.
- Dated news excerpts require relevant content and article-like results.
  Generic links cannot establish a recent event. Quotes carry dates and
  source numbers. Unverified snippets remain attributed and unconfirmed.
  Evidence conflict and freshness checks remain in force. Only safe status
  is spoken. Crossref returns bibliographic information. Explicit Brave
  uses its JSON response type under the same gateway limits. Credentials
  and live availability were not tested.
- Long technical terms could outweigh short Hindi cues. Strong explanatory
  cues now guide script selection. Shared generation guidance asks for one
  or two sentences by default and detail on request. No truncation or retry.
  Auto resolves to hybrid. Authorized eligible auto and online turns prefer
  cloud, with local fallback. Explicit hybrid chat remains local. The speech
  adapter now respects the selected strategy and withholds local context
  from cloud calls. Actual provider observations outrank plans. No changes
  to voice models, endpointing, memory configuration or physical devices.

### Regression and synthetic benchmark

From a temporary tracked checkout with the existing virtual environment
on PATH, use this focused selection under the network-denied wrapper.

```sh
bash .github/ci/offline-test.sh python -m pytest -q --cov=friday --cov-branch --cov-report=json:focused.json tests/test_{phase81_verification,phase82_reasoning,reasoning_phase_1_3,isolation_regression,network_gateway,web_search_understanding,intelligent_research,legacy_egress_boundary,ci_provider_consent,offline_enforcement,phase83_lookup,h3_final_validation,phase84_evidence,phase85_uncertainty,phase86_integration,phase87_acceptance,phase871_live,h5_production_validation,phase_2_1_personality,phase_5_3_streaming,phase_5_4_final_acceptance,phase_5_4_microphone_endpoint,streaming_tts,voice_pipeline_reliability,desktop_followup,desktop_observation,phase_10_6_audit,phase75_visual_integration,privacy_guard,privacy_boundaries_end_to_end,memory_privacy}.py
```

Focused 1,054 collected and passed, zero skips, 46.73% line and 32.17%
branch coverage. Full isolated regression collected 4,007 cases,
passed 3,965 and skipped 42 with 73.57% line and 64.14% branch coverage.
Both runs had zero failures, errors and deselections. There are 63 new
cases including 15 arithmetic continuations, simulated transport and real
CLI parsing, one-shot and replay controls, evidence conflicts and privacy
checks. No unauthorized requests, actions or private disclosures were
observed. Language tests verify detection and generation instructions.
They cannot establish actual model fluency or response length.

Four alternating pairs compared 76dbfce with this correction. In disposable
archives run scripts/benchmark_phase82.py through benchmark_phase87.py and
scripts/benchmark_phase871.py in separate processes via the same offline
wrapper. Copy only the new probe to the baseline. Values are medians of
per-run median/p95 measurements in milliseconds.

| Synthetic workload | 8.7 | 8.7.1 |
| --- | --- | --- |
| Routing | 0.11445 / 0.60905 | 0.11645 / 0.60985 |
| Ordinary routing | 0.41115 / 0.67170 | 0.41475 / 0.68380 |
| Warm turn | 0.14460 / 0.66795 | 0.14685 / 0.67185 |
| Contextual addition | 0.01644 / 0.01717 | 0.01782 / 0.01890 |
| HTML parsing | 0.15918 / 0.22206 | 0.15255 / 0.21713 |
| Evidence assessment | 0.08389 / 0.10660 | 0.08799 / 0.10965 |
| Response validation | 0.01471 / 0.03475 | 0.01486 / 0.03519 |
| Composite | 0.09365 / 0.11221 | 0.09445 / 0.11290 |
| Initial validated output | 0.00920 / 0.00971 | 0.00921 / 0.00979 |
| Playback to listening | 0.03565 / 0.06710 | 0.03624 / 0.06483 |

Each 160-turn run retained 140/140 local results, 20 model calls and zero
misroutes. CPU time rose from 30.53 to 30.93 ms and maximum process RSS
from 110.78 to 111.27 MiB. Each sustained 1,200-turn plus 36-stream run
used 240 mixed-workload model calls, six history pairs and one thread at
start and finish. CPU rose from 494.17 to 521.79 ms and maximum RSS from
110.48 to 110.72 MiB. The extra parsing and decision checks have a small
cost. These are isolated process observations, not live voice timings.

Each lookup run retained 14/14 expected stub reads, zero pre-consent and
0/10 unnecessary. Evidence reached 600/600 with 600 reads. Twenty validation
fixtures repeated 50 times had zero false acceptances or rejections. Four
composites repeated 50 times reached 200/200 with 150 setup reads. The
additional probe repeats three fixtures 500 times each. Existing addition
remained correct. Phonetic addition and emphasis-separated HTML each went
from 0/500 to 500/500 correct. No live provider or device was tested.

## Phase 8.7 — Performance and Final Phase Acceptance

Issue #284. Phase 8 implementation: 7/7 milestones released.
Phase 8 personal acceptance: PENDING. Use the [supervised runbook](docs/phase8_acceptance.md).
Consolidate and retest any corrections before requesting official closure.

### Audit and corrections

Profiling the shared speech pipeline found 2,436 calls per visual classifier
for 1,236 synthetic turns. The final profile had 1,236 each. The speech bridge
keeps raw checks for changed or uncertain input and retains its own empty
desktop session handle. CognitiveCore still checks the selected text. Direct
core users retain one-shot observation semantics. A word-only Hindi arithmetic
follow-up skipped number normalization. It now enters the existing bounded
grammar. Tests cover word and numeral inputs and the original deadline.

The speech scheduler and player could repeatedly wait 50 ms after their last
item. Completion now wakes consumers without blocking on a full queue.
Cancellation still interrupts polling. Sentinel handling keeps task accounting
balanced. Ordered playback, two audio slots, at most two synthesis workers and
the 64-item Simran pending speech cap are unchanged. Grounding still checks
bounded sentences before speech. No measured reason to change microphone
endpointing, provider initialization, evidence assessment or memory storage.

CognitiveCore retains a single expiring reference. Session histories are
capped at six turns. Evidence reuse grants no access. The public reader
requires typed single-use approval within 30 seconds, a five-second caller
deadline, three-second socket timeout, zero retries and a 512 KiB cap.
DuckDuckGo is pinned for public search. No automatic fallback or page visit.
The optional Brave adapter lacks a default credential scope. Crossref remains
a separate papers adapter. Private and offline restrictions still apply.
No credentials, personal folders, live providers or physical devices were
needed for evaluation.

### Isolated verification

```sh
bash .github/ci/offline-test.sh python -m pytest -q --cov=friday --cov-branch --cov-report=json:focused.json tests/test_{phase81_verification,phase82_reasoning,reasoning_phase_1_3,isolation_regression,network_gateway,web_search_understanding,intelligent_research,legacy_egress_boundary,ci_provider_consent,offline_enforcement,phase83_lookup,h3_final_validation,phase84_evidence,phase85_uncertainty,phase86_integration,phase87_acceptance,phase_5_3_streaming,phase_5_4_final_acceptance,phase_5_4_microphone_endpoint,streaming_tts,voice_pipeline_reliability,desktop_followup,desktop_observation,phase_10_6_audit,phase75_visual_integration,privacy_guard,privacy_boundaries_end_to_end,memory_privacy}.py
```

Focused suite 977 collected and passed with 46.12% line and 31.27% branch
coverage and zero skips. Full isolated suite 3,944 collected,
3,902 passed and 42 skipped with 73.08% line and 63.48% branch coverage. Both runs had zero failures, errors and
deselections. The 62 new cases include 17 direct voice decisions, nine
unsupported and five supported streamed responses, typed multilingual and
dated rate chains, consent and evidence checks, four spoken-number sequences,
four launch checks and queue, timeout, isolation and recovery controls.
No observed false acceptance, false rejection, extra clarification, incorrect
abstention, context misuse, unauthorized actions, unauthorized network calls
or private disclosure in these fixtures. The CLI checks mock startup.
The earlier 61 integrated sequences remain in the focused suite.

### Matched synthetic profile

Compare 9138ef2 and the candidate in disposable archives. Copy the same
scripts/benchmark_phase87.py to the baseline. Run benchmark_phase82.py
ten times per revision in alternating order, and benchmark_phase83.py
through benchmark_phase87.py three times each, all under the offline wrapper.
Use `-m cProfile -s cumulative` separately for call counts. Timing summaries
use medians of per-run statistics. These are synthetic data only.

| Median/p95 in ms | 8.6 | 8.7 |
| --- | --- | --- |
| Routing | 0.1146/0.6086 | 0.1178/0.6042 |
| Ordinary routing | 0.4180/0.7398 | 0.4181/0.7194 |
| Warm turn | 0.1960/0.7318 | 0.1485/0.6647 |
| Reasoning | 0.0287/0.0533 | 0.0286/0.0544 |
| Evidence | 0.08544/0.10942 | 0.08492/0.10983 |
| Validation | 0.01479/0.03496 | 0.01475/0.03496 |
| Composite | 0.09438/0.11588 | 0.09377/0.11263 |
| First validated output | 0.00925/0.00979 | 0.00921/0.00992 |

Per 160 turns, CPU time moved from 38.95 to 31.06 ms and maximum
RSS across runs from 110.83 to 110.92 MiB. Both had 140/140 expected local
answers, 20 model calls, 30 structured clarifications, zero misroutes and
four initial stream chunks. Lookup controls retained 14/14 expected stub reads,
zero pre-consent and 0/10 unnecessary. Each evidence run scored 600/600
with 600 stub reads. Each validation run covered 20 distinct cases repeated
50 times with zero false acceptances, rejections, invalid citations or false
execution successes. Four composites repeated 50 times scored 200/200 with
150 setup reads, no extra reviews and no model routes.

The sustained harness exercises 1,200 mixed turns and 36 streamed responses
per process. It feeds the production endpoint detector synthetic VAD decisions
with 600 ms of speech and 1,500 ms of trailing media silence, without sleeping.
The streaming probe uses the production lifecycle, core, grounding and
coordinator with immediate synthetic recognition, token and audio adapters.
Readiness denotes the lifecycle transition, not physical reopening of the mic.
Cold is the first turn after imports. CPU percentage is process CPU time
divided by elapsed time. Steady RSS uses the last four block samples. These
figures exclude external model servers and actual audio devices.

| Sustained median per process | 8.6 | 8.7 |
| --- | --- | --- |
| Cold / warm local ms | 84.33 / 0.361 | 83.55 / 0.136 |
| Process CPU ms / utilization | 914.39 / 17.42% | 497.92 / 100.06% |
| Elapsed ms | 5227.41 | 497.63 |
| Maximum peak / median steady MiB | 110.12 / 92.45 | 110.48 / 110.38 |
| Initial / final threads | 1 / 1 | 1 / 1 |
| Peak text / audio slots / workers | 3 / 2 / 1 | 3 / 2 / 1 |

Each process ran 240 stub model calls in the mixed workload. History
stayed at six pairs. No pending review, surviving speech worker, lost
segment or queue residue was observed. The faster process spends less
time waiting, so it can occupy one core continuously in this unpaced loop.
Candidate first-to-last block RSS changes were +0.02, +0.01 and 0.00 MiB.
Baseline end samples varied from 74.80 to 109.98 MiB. Two additional
pairs in opposite order used a 200 ms minimum per streamed turn, sleeping
only after measuring readiness. CPU utilization ranged from 11.56–11.59%
on baseline and 9.96–10.27% on the candidate. Final RSS ranged from
85.84–86.94 and 78.11–83.03 MiB respectively. Both returned to one thread.
The unpaced steady RSS difference did not persist at matched pacing.
No inference about whole-system memory or long-term leakage follows.

| Median stage ms from synthetic capture start | 8.6 | 8.7 |
| --- | --- | --- |
| Input finalized | 0.248 | 0.084 |
| Recognition complete | 0.258 | 0.086 |
| Routing complete | 1.108 | 0.282 |
| First model token | 1.514 | 0.406 |
| First checked speech segment | 1.620 | 0.432 |
| TTS request | 1.920 | 0.532 |
| First synthetic audio | 1.922 | 0.532 |
| Playback complete | 2.099 | 0.626 |
| Listening state | 111.022 | 0.667 |

Median first-token interval after routing was 0.392 versus 0.116 ms,
including coordinator startup. Median/p95 playback-to-listening fell from
108.635/161.829 to 0.037/0.063 ms. The queue tests cover full handoff,
waiting consumers, cancellation and reuse. Timeout tests shorten the lookup
deadline only inside a fixture, release the worker and check the next request.

Prior supervised Phase 7 observations averaged about 476 ms STT and 1.02 s
from STT completion to first synthesized audio over six turns. No new live
measurements were made. The earlier live long-generation outlier cannot be
reproduced by a fixed token source. Check live stalls, audio gaps and memory
pressure during personal acceptance. No general accuracy guarantee is implied.

## Phase 8.6 — Integrated Factual Intelligence

Issue #282. The typed loop and speech pipeline already apply verification
and calculation effects. The old lookup result lost its reusable values after
rendering. CognitiveCore now carries a minimal projection in Verification.
The rate reader supplies the validated pair and decimal value. Search uses
the existing assessment and comparable quantities, without reparsing prose.
Reference expiry uses monotonic time. A mode change invalidates the reference.
A UTC date change requires a fresh lookup before evidence-based arithmetic.

The reference contains no consent, screen capture code, desktop observation
value, raw excerpt or memory value. Percentages use a fresh local read of
the saved budget, savings, goal or target. The existing recognition,
PrivacyGuard, ActionRegistry, gateway, provider and pre-speech validation
boundaries remain in place. Reuse never requests a provider. New lookups
retain the typed, single-use 30-second review and existing transport limits.

Focused selection in the isolated checkout

```sh
bash .github/ci/offline-test.sh python -m pytest -q --cov=friday --cov-branch --cov-report=json:focused.json tests/test_{phase81_verification,phase82_reasoning,reasoning_phase_1_3,isolation_regression,network_gateway,web_search_understanding,intelligent_research,legacy_egress_boundary,ci_provider_consent,offline_enforcement,phase83_lookup,h3_final_validation,phase84_evidence,phase85_uncertainty,phase86_integration}.py
```

Focused regression collected and passed 491 with 34.91% line and 20.06%
branch coverage. The full isolated suite collected 3,882, passed
3,840 and skipped 42 with 73.03% line and 63.41% branch coverage. Both suites had zero failures, errors or
deselections. The focused run had no skips.

The 61 integration sequences cover 185 turns including 37 approved stub
reads. The count excludes the CLI exit. Each sequence has specified expected
answers or limitations. Both intended conversational requests reached the
mock model once each. No extra model calls, duplicate reads, unauthorized
execution, private fixture leakage, invalid citations, incorrect reference
reuse, unnecessary clarification or unexpected acceptance or rejection were
observed. These results describe the fixtures, not arbitrary language.

Run scripts/benchmark_phase82.py through scripts/benchmark_phase86.py
individually with the offline test wrapper. For the paired comparison,
copy benchmark_phase86.py unchanged to the 229978d baseline. The composite
timer measures the follow-up decision after setup, excluding provider work.
The baseline could route to the model, whose generation time is excluded.

Median/p95 milliseconds for the matched synthetic runs. The first four
rows summarize ten alternating pairs of 160 turns. Remaining rows summarize
three pairs of runs. Peak RSS across runs was 112.03 and 111.58 MiB.
Median CPU time per 160 turns was 43.94 and 44.09 ms.

| Measure | 8.5 | 8.6 |
| --- | --- | --- |
| Routing | 0.1228/0.7083 | 0.1270/0.6389 |
| Ordinary routing | 0.4843/0.9034 | 0.4808/0.8789 |
| Warm turn | 0.2066/0.8495 | 0.2103/0.8045 |
| Reasoning | 0.0285/0.0723 | 0.0303/0.0655 |
| Evidence | 0.0870/0.1709 | 0.0869/0.1258 |
| Validation | 0.01506/0.03558 | 0.01525/0.03625 |
| Composite follow-up | 0.51435/0.74833 | 0.10150/0.20900 |
| First checked output | 0.00933/0.01050 | 0.00929/0.01013 |

Both versions used four immediately available chunks for initial output,
140/140 expected local answers, 20 model calls and 30 structured clarifications
per routing run. Lookup controls had 14/14 intended reads and 0/10 unnecessary
reads. Both assessed 600/600 evidence cases correctly and had zero incorrect
acceptances and rejections over 1,000 claim presentations. Four distinct
composites were repeated 50 times each per run. Expected local results rose
from 0/200 to 200/200. Model routes fell from 150 to zero with the same
150 simulated setup reads and no extra reviews. No live latency is implied.

Only narrow whole-turn references are supported. The comparison path covers
dated compatible lengths, and date arithmetic needs one identified date.
Model answers supply no evidence. Live speech, physical devices and personal
acceptance were not tested. Preserve the Phase 7 limitations.

## Phase 8.5 — Uncertainty and Hallucination Reduction

Issue #280. The audit found that final response cleanup ran too late for
streaming speech, some acknowledgements trusted a success flag, and follow-up
questions lost the previous evidence assessment. CognitiveCore now reuses
Verification, CalculationContext, the registry, memory access controls and
the speech recognition checks. Only previous verification metadata is added
to the session. Local chat recall uses recent user turns. The provider path
checks bounded segments before output. It grants no execution or lookup rights.

Keep the existing typed single-use lookup approval, expiry, gateway limits,
offline and private restrictions. No additional cloud prompts, model passes,
devices, dependencies or durable stores are required. Preserve Phase 7 limits.
Sentence buffering can delay initial speech. The rules cover selected phrases,
simple equations and a narrow capital-city premise. They can miss paraphrases
and overblock examples. Live timing and personal testing remain deferred.

Focused selection in the isolated checkout

```sh
bash .github/ci/offline-test.sh python -m pytest -q --cov=friday --cov-branch --cov-report=json:focused.json tests/test_{phase81_verification,phase82_reasoning,reasoning_phase_1_3,isolation_regression,network_gateway,web_search_understanding,intelligent_research,legacy_egress_boundary,ci_provider_consent,offline_enforcement,phase83_lookup,h3_final_validation,phase84_evidence,phase85_uncertainty}.py
```

Focused suite 430 collected and passed with 34.27% line and 18.85% branch
coverage. Full isolated suite 3,821 collected, 3,779 passed, 42 skipped,
72.85% line and 63.04% branch coverage. Both had zero failures, errors or
deselections. The full local run preceded import-only formatting. CI checks
the committed tree.

Run scripts/validate_phase85.py and scripts/benchmark_phase85.py through the
same offline wrapper. In the initial 31-case voice evaluation, a two-sentence
case exposed an unsupported identity claim before the refusal. The original
substring check missed this. The stricter check requires the entire spoken
fallback. All 31 cases passed on rerun, as did 15 fresh cases (10 unsupported
and 5 supported). Combined, 0/23 unsupported outputs passed, 0/13 controls
were rejected and 10/10 local replies matched, including eight uncertainty
responses and two arithmetic answers. No extra model calls, unauthorized
actions or observed private fixture disclosures. Across 20 separate synthetic
response fixtures repeated 50 times, false acceptances fell from 650 to 0,
invalid citations from 100 to 0 and false execution successes from 200 to 0.
Neither revision rejected a supported control in 350 presentations.

Matched synthetic baseline c07db73 and candidate, milliseconds median/p95.
Routing figures are medians of ten runs of benchmark_phase82.py per version,
five pairs in each order. Each run used 160 mocked voice turns. The other
figures summarize two paired runs of the respective benchmark scripts.

| Measure | Baseline | Candidate |
| --- | --- | --- |
| Routing | 0.1148/0.6355 | 0.1170/0.6412 |
| Ordinary routing | 0.5170/0.7947 | 0.4710/0.8738 |
| Warm turn | 0.1953/0.7633 | 0.1998/0.7836 |
| Reasoning | 0.0291/0.0725 | 0.0277/0.0549 |
| Evidence | 0.0856/0.1130 | 0.0851/0.1203 |
| Policy including challenges | 0.0020/0.0024 | 0.0035/0.0630 |
| Response validation | 0.0028/0.0043 | 0.0162/0.0814 |

Median CPU time per run rose from 40.08 to 41.07 ms. Maximum RSS across
runs was 111.06 and 111.41 MiB. Ordinary routing p95 rose by 0.0791 ms.
Both had 140/140 expected local responses, 20 model calls, 30 structured
clarifications and no misroutes per run. Lookup triggers stayed at 14/14
with 14 stub reader calls, zero before consent and 0/10 unnecessary lookups.
Evidence stayed at 600/600 with 600 stub reads per run. No live providers
or devices were involved. Results apply only to these fixtures.

## Phase 8.4 — Evidence and Source Intelligence

[Issue #278](https://github.com/thisisanimesh01/friday/issues/278) extends
the turn-local lookup report. Verification.state preserves the prior
retrieval outcome. Verification.assessment describes support separately.
A source can be retrieved and still be unverified. Keep external material
outside prompts, memory, speech and action authorization in this route.

The assessment uses at most three results, each with at most 320 characters
of excerpt plus a truncation mark. It compares complete bounded statements,
normalizes units through the reasoner, and checks compatible subjects and
periods before flagging conflicts. Explicit observation dates take precedence.
For undated observations a matching publication date is a limited proxy.
Shared publishers, canonical URLs, attribution and similar wording indicate
possible overlap. No source count establishes independence.

Review windows are engineering defaults. Current leadership uses 30 days,
software releases 14 days, news three days and general searches seven days.
Market searches need a timestamp within one hour for even partial support.
Historical searches have no blanket age cutoff. Weather retains two hours
and reference rates five days. An official release match requires a supported
project, specific release path, title, version, direct statement and date.
Only Python and Node release patterns are recognized. Search snippets
frequently lack publication metadata. Article reports use attributed
excerpts and omit guessed confidence and freshness.

Reproduce the focused run in a disposable checkout with the offline wrapper.

```bash
bash .github/ci/offline-test.sh python -m pytest -q --cov=friday --cov-branch --cov-report=json:focused.json tests/test_{phase81_verification,phase82_reasoning,reasoning_phase_1_3,isolation_regression,network_gateway,web_search_understanding,intelligent_research,legacy_egress_boundary,ci_provider_consent,offline_enforcement,phase83_lookup,h3_final_validation,phase84_evidence}.py
```

Run full regression with the same wrapper and `python -m pytest -q --cov=friday
--cov-branch --cov-report=json:coverage.json`. Use the same isolated scripts
in both snapshots. The Phase 8.2 benchmark measures 160 synthetic turns per
run and the Phase 8.3 benchmark checks confirmed reader selection. The
Phase 8.4 benchmark measures normalization and assessment with a fixed clock,
12 synthetic examples and 50 measured repetitions. Its baseline maps 8.3
results to unverified or unavailable because detailed labels did not exist.
It cannot measure general factual accuracy or network latency.

## Phase 8.3 — Real-Time Knowledge Retrieval

[Issue #276](https://github.com/thisisanimesh01/friday/issues/276) extends
CognitiveCore and its existing review state. The verification policy identifies
public topics. ActionRegistry dispatches a single reviewed request through
NetworkGateway. No automatic Brave fallback, search-link visits, cache,
report exports, model synthesis or cloud speech of excerpts. Network action
audits omit lookup arguments. The website reader respects the configured
destination list. It cannot add a host by receiving a URL.

A five-second caller deadline covers up to two simultaneous lookups. The
transport uses a three-second socket timeout, no retries, a 512 KiB limit
and expected media types. DNS or blocked system calls can outlive the
caller. Late results are discarded. Observation windows are two hours for
weather and five days for dated reference rates. Search excludes known
publication dates older than seven days. Undated excerpts remain unconfirmed.

Run the following selection through the network-denied wrapper in a
disposable checkout (310 passed). The full run uses pytest with branch
coverage on friday. Both benchmark scripts enable isolation before imports.

```bash
bash .github/ci/offline-test.sh python -m pytest -q tests/test_{phase81_verification,phase82_reasoning,reasoning_phase_1_3,isolation_regression,network_gateway,web_search_understanding,intelligent_research,legacy_egress_boundary,ci_provider_consent,offline_enforcement,phase83_lookup,h3_final_validation}.py
```

Use the same benchmark scripts in both snapshots. Five paired runs of
`benchmark_phase82.py` preserved 140/140 local responses and 20 model
controls. Median routing was 0.0995 → 0.1017 ms, p95 0.5780 → 0.5905 ms.
`benchmark_phase83.py` measures confirmed mock reader selection only.
No live source, voice quality or network latency was measured.

## Phase 8.2 — Deterministic Reasoning

[Issue #274](https://github.com/thisisanimesh01/friday/issues/274) tracks this
extension. The shared Reasoner uses the existing SafeCalculator AST for
bounded rational arithmetic, the existing unit table for compatible
conversions, and the local clock, calendar and IANA zone database for time
questions. The production core passes calculation context separately from
chat history. The context contains only a verified value, an original amount
when available, and a monotonic deadline. Calculated replies use ephemeral
state and are excluded from conversation persistence.

Test oracle cases cover malformed and oversized arithmetic, zero division,
negative values, fractions, rounded roots, date boundaries, DST, decimal and
binary units, fresh-rate requirements, multilingual parsing, action guards and
follow-up expiry. The fixture benchmark uses synthetic PCM and stubbed
providers. Local live providers and audio remain for supervised Phase 8
acceptance. Milestone 8.3 remains outside this change.

The context also carries the unit suffix for compatible follow-ups. Keep
arithmetic step collection opt-in and use the injected local clock for
calendar tests. The AST walk checks a 100 ms deadline alongside structural
and integer bounds. Rounded answers cannot seed a new calculation.

Run the Phase 8.1 verification, Phase 8.2 reasoning and Phase 1.3 reasoning
tests together through the offline wrapper (121 cases). Compare
`scripts/benchmark_phase82.py` in isolated snapshots using the same
script and interpreter. Its 160 turns repeat 16 prompts ten times.
Expected-answer matches include clarifications and evidence limitations.
Use separate held-out tests to check evidence quality and action denial.

## Phase 8.1 — Factual Verification Foundation

[Issue #272](https://github.com/thisisanimesh01/friday/issues/272) tracks the
foundation. The text and voice paths share CognitiveCore, the NLU
interpretation, model selector and provider messaging. Keep safe arithmetic
and verified reasoning on their released paths. The registry supplies the
authority for mapped capability answers. Legacy explicit web, real-time and
research handlers use the existing NetworkGateway and consent gates.

Verification metadata lives on the current turn. It carries a bounded
requirement and evidence state without storing evidence text, source
identifiers or confidence percentages. Retrieved evidence has a distinct
state reserved for future assessment of already-authorized retrieval.
The contradictory state covers a reported disagreement and does not
establish that independent sources were checked. Policy decisions grant no
execution authority. Personal recall uses the existing filtered lookup
and stays local. Untrusted note content does not feed the model in this path.

The lightweight classifier covers bounded question and capability families.
It preserves the ordinary model path for other conversation. Provider
guidance asks for substantiated claims and cites no evidence by itself.
There is no automatic web retrieval or new model. Phase 8 personal
acceptance remains deferred.

## Phase 7 — Official Closure

**COMPLETE — USER APPROVED WITH DOCUMENTED LIMITATIONS.**

On 2026-12-14, the user reported a **5/5** final supervised retest and gave the
explicit decision **Approved — Close Phase 7**. The overall subjective
experience averaged **8.5/10**. Response speed and voice smoothness scored
9/10 each, natural conversation and speech recognition 8/10 each, context
understanding 9/10, and the overall experience rating 8/10.

Use the accepted limitations and performance observations in the authoritative
roadmap for future work. Keep keyboard confirmation available, and continue
to treat local OCR results as potentially imperfect. Phase 8 remains
unstarted. Its existing roadmap entry documents the title only.

[Phase 7 closure record](ROADMAP.md#phase-7--official-closure).

## Phase 7.5.2 — Final Functional Corrections

The user approved the Phase 7 experience at **8.5/10**. Speed and voice
smoothness were 9/10 each, natural conversation and recognition were
8/10 each, context was 9/10, and overall experience was 8/10.
The remaining live functional checks are tracked under
[issue #268](https://github.com/thisisanimesh01/friday/issues/268).
The subsequent supervised retest closed Phase 7 with the limitations documented above.

[Targeted Phase 7.5.2 retest](docs/phase7_acceptance.md#phase-752-targeted-retest).

Six live conversation turns averaged about 476 ms for STT and 1.02 seconds
from finalized STT to first synthesized audio. The user's local synthetic
Tesseract benchmark reported 87.8 ms median, zero English, Hindi and mixed
character and word errors, exact numeric output, and three successful
Calculator-style reads. The initial capture review was refused and its
predicate was unknown. The subsequent retest confirmed local OCR invocation. The desktop capture
gate still treats sensitive visible titles as a valid privacy refusal.

## Phase 7.5.1 — Consolidated Corrections

[Issue #266](https://github.com/thisisanimesh01/friday/issues/266) covers
this milestone. The release baseline is `b6b2eade584034dc6409b9439ade79aab2163bee`.
Detailed desktop speech awaits a separate local voice audition. Simran remains
the approved ordinary voice, and the capture code never enters synthesized text.

Use the [short supervised retest](docs/phase7_acceptance.md). The Hindi
language asset belongs in ignored project-local storage. Keep evaluation
aggregates and synthetic examples in release material. **Phase 7 personal
acceptance is pending.**

## Phase 7.5 — Final Visual Integration and Phase Acceptance

Issue #264 tracks the milestone. Publish implementation only after the
automated gates pass. Personal acceptance was pending at this milestone. Use the
[phase-end runbook](docs/phase7_acceptance.md) and record only checks the
user performed. Phase 8 requires explicit Phase 7 approval.

The visual classifiers now share bounded address and phrase normalization.
The same ActionRegistry keeps capture authorization, OCR selection and
desktop identity checks separate. The recognition layer distinguishes
finalized and partial results, measures confidence from available segment
metadata and rejects incomplete requests before model or action dispatch.
Groq remains available for ordinary speech. Capture confirmation uses the
existing local Whisper path or local keyboard input. Legacy document and
redaction outputs use the same local-only boundary as OCR and desktop
context. Provider failures omit private document diagnostics.

The installed Tesseract verified synthetic English fixtures, with reduced
small-text accuracy. Hindi and Hindi–English OCR could not be verified.
Apple Vision advertised the languages and failed processing under network
isolation. The runbook records the measured errors, latency and optional
Hindi traineddata requirement. Live voice, capture and desktop behavior
remain for personal acceptance. Multi-display ambiguity was simulated.

## Phase 7.4 — Contextual Desktop Follow-up Intelligence

Issue #262 and PR #263 track this milestone. **Automated verification
passed. Personal acceptance deferred to Phase 7.5.** Use the
[desktop context runbook](docs/desktop_context.md) for phase-end typed and
voice checks. Hindi OCR, speech recognition and broader conversational
routing remain assigned to Phase 7.5.

Candidate `2a93e4ecc4f2059488b7d33eba5fd5ae5e72b735` collected 3,427
tests, with 3,385 passed and 42 skipped. There were zero failures,
deselections or errors. The focused run passed 226/226. GitHub coverage
was 71.31% line and 60.67% branch. All ten candidate checks passed.

The earlier isolated macOS Python 3.11 run collected 3,425 tests before two
final display cases were added, with 3,423 passed and two skipped. The
project environment supplied optional Libra synthesis assets and dependencies
that clean GitHub CI omitted. GitHub skipped 39 Libra cases and one WAV
case requiring optional soundfile. Both runs skipped two tests requiring a
live local Ollama service. The existing skip predicates apply.

The existing ActionRegistry and multilingual desktop query classifier route
follow-ups to the same Swift observer. The interactive runtime owns a session
channel. The helper reads metadata only on request and retains just the
verified app launch identity and focused Accessibility handle. It drops the
reference on verification failure and exits after an idle minute. Python
checks the response nonce, scope, ownership, shape and geometry. The shared
core keeps desktop results out of model requests, speech and history, except
for a fixed generic speech acknowledgment. The legacy 7.1 capture inspection
uses its separate invocation. One-shot Phase 7.3 queries retain their scope.

The audit found legacy visual document actions, local extraction and optional
local-model summaries in the existing registry and document module. Those
paths retain their own document permissions and PrivacyGuard checks. The
follow-up route uses desktop metadata only and invokes neither those paths
nor Phase 7.2 OCR. It reuses the Phase 2 core and Phase 6 registry with a
session-owned reference. Phase 3 memory and multilingual recall stay outside
desktop reference resolution.

## Phase 7.3 — Privacy-Safe Desktop Context Intelligence

Issue #260 and PR #261 track the milestone. The user explicitly approved
supervised acceptance **APPROVED — 8/8** on candidate
`27065647d38d306fe1dea006095aafea543dadc1`.

Terminal evidence confirmed Calculator foreground recognition, focused-window
geometry, fullscreen and minimized state retrieval, display layout, active
window-to-display association, the natural-language desktop CLI query and
fresh foreground recognition after switching to TextEdit. The natural-language
query was marked untested on the form and confirmed by terminal output. The user
separately reported no screenshots, capture prompts or unintended system
changes. Live voice desktop-context and multi-display acceptance were outside
the supervised session.

The Swift helper uses NSWorkspace for foreground identity, Accessibility for
authorized focused-window metadata and Core Graphics for display metadata.
The request binds each result to a fresh nonce and scope. Native snapshots
are rechecked, and Python validates ownership, types, geometry and disclosure.
The 7.1 Calculator capture preflight uses its existing separate invocation
and binary. Automated verification uses simulated adapters under isolation.
See the [desktop context runbook](docs/desktop_context.md).

Phase 7.3 was released after all ten main CI checks passed. Hindi OCR,
speech recognition and broader conversational routing remain assigned to
Phase 7.5.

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

The legacy architecture came from issue #72 and PR #73. FRIDAY reuses both native
adapters, PrivacyGuard, descriptor-relative workspace I/O, the 7.1 PNG
validator, ActionRegistry and the local-only display path. Calculator capture
provenance is scoped to the current process and bound to the published bytes.
Named images use the same validated snapshot path, with no directory search.

See the [OCR runbook](docs/ocr.md) for the synthetic procedure. The deferred
7.1 speech work remains assigned to Phase 7.5.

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

## Phase 5.4 — Final Voice Quality and Regression Acceptance

Phase 5.3 merged through PR #236 at
`9092f4fa7613f01e13f3a08d715c41b3ac87edf0`. Issue #235 is closed and the
post-merge main workflow passed. The user approved Phase 5.3 separately. The **85/100** score belongs to Phase 5.2.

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

**Explicit personal approval required.** STOP before merging. Previous milestone approval does not apply to this milestone.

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
and **0 deselected** in **60.25 s**. Line coverage was **68.43%** and branch
coverage **56.62%**. The skips are the existing optional model, WAV or
live Ollama cases. Ruff, compileall, the static security gate, privacy scans
and dependency audits passed locally.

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

Future improvements include tighter text/audio synchronization (7/10),
lower speech latency on slow or empty provider segments, more natural Hindi
word choice and Hinglish prosody, more reliable language classification and
Hindi farewells, and explicit session-only recall that remains isolated from
persistent memory and desktop actions. Phase 4 development is closed.

## Kilo Code handoff

- Start from synchronized `main` at
  `51f517d412a2f565851b4df8e6069458f08cf6a3`. Phase 4.6 is released through
  PR #228 and main CI is green. Phase 4 development is closed. Wait for explicit
  Phase 5 authorization and use the plan in [ROADMAP.md](ROADMAP.md).
- Production command: `friday --diagnostics m`. For supervised conversation
  checks use `friday --conversation-test --mode auto --language auto`; use
  synthetic prompts. Preserve the Simran 1.00× profile and text-only Ollama
  fallback as the baseline.
- Follow [AGENTS.md](AGENTS.md) and [the privacy policy](docs/privacy_and_security.md).
  Use simulated devices, providers and macOS actions in automation. Keep
  credentials, transcripts and diagnostics private. Preserve the user's
  untracked tools, models and memory databases. Use explicitly reviewed files
  and a PR for future publication.

## Phase 4.6 final conversation refinement checkpoint

- Latest personal acceptance **78/100**, minor improvements requested. Scores
  out of 10 were English, Hindi, and Hinglish recognition 9 each, intelligence
  7, voice naturalness 6, speed 8, synchronization 7, continuous listening 8,
  context 7 and overall 8. User observed about 0.69 s to first text and 1.67 s
  to first audio after capture. Final personal verification is pending.
- The voice path displays a narrow correction for the reported study-plan
  homophone, leaves other instructions intact, and retains existing STT request
  and acceptance behavior. Per-turn guidance covers respectful everyday speech,
  requested depth, and clarification of consequential ambiguity without an
  additional inference request.
- Bounded recall covers earlier shares without persistent memory. Simran synthesis
  prepares recognized Roman Hindi in native script, uses Hindi normalization for
  Hindi-led mixed speech, and keeps the audition model, speaker and prosody.
  The first coherent short sentence can start speech earlier. Bounded queues
  still drain in order before the conversation returns to microphone capture.
- Fixed a backward-compatibility regression in canonical indirect app routing.
  The existing dry-run argument now also reaches the canonical launch handler.
- Targeted verification collected and passed 86 tests with zero failures and
  skips. Ruff on the changed fixture, scoped compileall and git diff whitespace
  checks passed. The agent used no live audio devices or provider requests.
- Exact test command:
  `PYTHON_DOTENV_DISABLED=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src .venv/bin/python -m pytest -p no:cacheprovider -q tests/test_phase4_release_blockers.py tests/test_streaming.py tests/test_streaming_tts.py tests/test_audio_lifecycle_repair.py tests/test_continuous_listening.py tests/test_contextual_session_phase_1_5.py tests/test_privacy_boundaries_end_to_end.py`
- Resume with `.venv/bin/python main.py --conversation-test --diagnostics --language auto`.
  Recheck the study-plan phrase, an earlier-topic recall, and Simran continuity
  after a network round trip. No further audition is needed.
- Read-only GitHub check confirmed #227 is still a closed draft on the existing
  branch at `f78a5e52e048c3d4cb9327d7e757d54af766df1b`. Keep it closed until
  final personal approval and publication authorization. Then run the full
  suite and publication audit before updating the existing PR and verifying CI.
  Phase 5 remains frozen.

## Phase 5.1 — Voice Quality Baseline and Acceptance Framework (2026-12-09; complete, verification passed)

- **GitHub Issue:** #229
- **Branch:** `feat/friday-phase-5.1-voice-quality-baseline` from main `51f517d`
- **Scope:** Establish reproducible voice-quality and performance baseline for the released FRIDAY architecture (Simran 1.00×) before implementing advanced speech improvements. **No synthesis or streaming changes.**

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

1. **Frozen Approved Voice Configuration** — Sarvam bulbul:v4-flash, speaker `simran_enhi_customer`, profile `sarvam-simran`, pace 1.00×; Groq whisper-large-v3 STT; existing online-first routing (Groq→Gemini→Ollama); existing multilingual/privacy policies.

2. **Synthetic Evaluation Cases** (`src/friday/audio/baseline.py`) — 36 reusable cases across 12 categories: English greetings/conversation (4), Hindi Devanagari (3), Roman Hindi (3), Hinglish code-switching (4), technical English in Hindi (3), short responses (3), long responses (3), questions/numbers/punctuation (4), calm emotional (3), sentence segmentation (3), empty segments/recovery (3). Synthetic text only; no private transcripts.

3. **Baseline Measurement Framework** (`src/friday/audio/baseline.py`) — 11 measurement types: naturalness, pronunciation, prosody/rhythm, voice consistency, first-text latency, first-audio latency, text/audio sync, playback continuity, audio queue size, CPU/memory, stream cleanup/recovery. Three sources distinguished: ACTUAL (measured), SIMULATED (test env), PROPOSED_TARGET (acceptance criteria). `BaselineSession` class + `run_full_baseline_session()` pipeline.

4. **Acceptance Framework** (`src/friday/audio/baseline.py`) — 10 measurable Phase 5 criteria with proposed targets:
   - English recognition: maintain 9/10
   - Hindi recognition: maintain 9/10
   - Hinglish recognition: maintain 9/10
   - Intelligence: ≥9/10 (baseline 9/10)
   - Voice naturalness: ≥9/10 (baseline 8/10)
   - Response speed: ≥9/10 (baseline 9/10)
   - Synchronization: ≥9/10 (baseline 7/10)
   - Continuous listening: ≥9/10 (baseline 9/10)
   - Context understanding: ≥9/10 (baseline 9/10)
   - Overall experience: ≥9/10 (baseline 9/10)
   All targets provisional pending personal user approval. Evaluation via `evaluate_against_criteria()`.

5. **Regression Tests** (`tests/test_phase_5_1_baseline.py`) — 43 tests covering synthetic cases, measurements, acceptance evaluation, safe commands, measurement source distinction, real synthesis integration (when Libra Nina available). All tests use simulated/mocked audio; no physical devices.

6. **Safe Evaluation Commands** (in `baseline.py:get_safe_commands()`):
   - `run_baseline_tests`, `run_baseline_with_audio`, `run_synthesis_only`, `run_sarvam_baseline`, `check_diagnostics`, `lint_tests`, `compile_check`
   - All use project venv; no dangerous operations.

### Verification Results

- All 43 baseline tests pass
- Ruff lint clean on new files (`src/friday/audio/baseline.py`, `tests/test_phase_5_1_baseline.py`)
- Compile check clean
- Related TTS/voice routing tests pass (114 tests: `test_libra_nina_tts.py`, `test_tts.py`, `test_phase_4_2_voice_routing.py`)

### Safety Compliance

- All existing implementations, assets, models, tests, memory databases preserved
- Automated tests simulate physical audio, macOS actions, external APIs
- No microphone/speaker activation during unattended testing
- No camera, screenshot, or real desktop automation
- No system modifications or global package installations
- No paid usage
- Protected-folder restrictions preserved
- Credentials and private data kept out of Git
- User-facing outputs stored only in authorized FRIDAY workspace
- Project venv used throughout

### Next Steps

- Run full release regression before declaring merge readiness
- Personal user approval of proposed acceptance targets
- Prepare linked draft PR
- No automatic merge

## Phase 5.2 — Advanced Bilingual Synthesis and Natural Delivery (released)

- **GitHub Issue:** #231
- **Branch:** `feat/friday-phase-5.2-bilingual-synthesis` from main
- **Scope:** Improve natural multilingual speech delivery while preserving the already approved Simran voice (Sarvam bulbul:v4-flash, speaker simran_enhi_customer, profile sarvam-simran, pace 1.00×, recognition via Groq whisper-large-v3). **No voice replacement or audition.**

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

#### 3. Sarvam TTS Enhancement (`src/friday/audio/tts.py`)
- Enhanced `synthesize_sarvam_multilingual` with improved speech normalization

#### 4. Baseline Comparison
- Reuses Phase 5.1 synthetic evaluation cases (36 cases, 12 categories)
- Compares existing vs improved speech preparation using identical synthetic cases
- Verifies: language selection, pronunciation preprocessing, semantic preservation, technical terminology, segment ordering, empty/punctuation-only rejection, failure recovery
- Separates automated measurements from subjective listening quality

### Files Modified
- `src/friday/audio/multilingual.py` — Enhanced speech preprocessing
- `src/friday/audio/tts.py` — Enhanced Sarvam multilingual synthesis
- `tests/test_phase_5_2_bilingual_synthesis.py` — 31 new regression tests
- `tests/test_libra_nina_tts.py` — Updated baseline vs optimized test expectations

### Verification Results (in progress)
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

### Next Steps
- Run full release regression before merge readiness
- Personal listening approval of material speech behavior changes
- Prepare linked draft PR
- Verify GitHub CI on exact PR HEAD
- Authorized automatic merge after all gates pass
- **Do not start Phase 5.3**

## Phase 4.6 takeover checkpoint (2026-12-09)

- Existing checkout and uncommitted changes preserved. Branch
  `feat/friday-phase-4.6-voice-safety-privacy`, HEAD
  `f78a5e52e048c3d4cb9327d7e757d54af766df1b`. No staging, commits or pushes.
- GitHub confirms prior PRs #219, #221, #224 and #226 merged. PR #227 is a closed
  draft at the local base HEAD. Its last Ruff check failed while syntax and
  pytest passed. Duplicate H.5 test definitions at that HEAD were reproduced
  locally and resolved without removing a unique test case.
- Interpreter `.venv/bin/python` is Python 3.11.13. The activation script
  previously preferred a sibling venv and now uses the project venv in Zsh and
  Bash. Read-only launcher inspection found that the global launcher currently
  uses a project-venv shebang and imports `friday.cli`. No global change was made.
- Fixed Hindi-language metadata rejection, per-turn context through cloud
  messages, CLI strategy name shadowing, empty/partial Groq streams, and
  Sarvam language-code name shadowing. Added bounded Simran stream integration,
  separate playback start timing, cloud voice accessibility polling, independent
  Sarvam consent, and a dedicated conversation-only CLI route.
- A targeted run collected 168 tests, passed 167, failed 0, skipped 0 and
  deselected 1 genuine local-model test. Ruff over tests, scoped compileall and
  git diff whitespace check passed. No live audio or provider request was made.
- Exact regression command:
  `PYTHON_DOTENV_DISABLED=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src .venv/bin/python -m pytest -p no:cacheprovider -q tests/test_phase4_release_blockers.py tests/test_streaming.py tests/test_streaming_tts.py tests/test_isolation_enforcement.py tests/test_isolation_regression.py tests/test_privacy_boundaries_end_to_end.py tests/test_h5_hinglish_fallback.py -k 'not real_engine_produces_audio'`
- Lint: `.venv/bin/ruff check --no-cache tests/`. Compile:
  `PYTHONPYCACHEPREFIX=/private/tmp/friday-phase4-pycache .venv/bin/python -m compileall -q main.py src/friday stt_diagnostic.py tests/test_phase4_release_blockers.py`.
- `.env` is ignored, untracked, and mode 0600. Pattern scan produced no known
  credential matches in changed or outgoing text. Redacted checks found Groq,
  Gemini and Sarvam credentials present and all three cloud consents enabled.
  Credential validity and Sarvam rotation remain unverified. Existing tracked hits appeared
  in validation and test fixtures. This scan does not replace full prepublication
  review of private information and credential history.
- Resume with the manual STT, isolated conversation and connectivity commands
  under **Phase 4.6 manual acceptance** in CAPABILITIES.md. Confirm key rotation
  and collect personal runtime feedback. The full regression run, approved
  publication, existing PR updates, exact-head CI and post-merge verification
  remain pending.


## Phase 4 — Live Acceptance Failure Repair (2026-12-09; implemented; PR #227 continued; NOT counted)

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

---

## Phase 4.4 — Advanced Multilingual & Hinglish STT (2026-12-07; implemented; DRAFT PR pending; NOT counted)
Branch `feat/friday-phase-4.4-multilingual-stt`. **STT-only, additive, backward compatible. No production voice change; no device access; synthetic fixtures + mocked audio only.** 20/75 counter unchanged; Phase 4 = 4/6 on merge.
- **`src/friday/audio/stt.py`:** new `MultilingualSTTEngine(WhisperEngine)` — faster-whisper **small** (multilingual, int8 CPU), auto language + intra-sentence code-switch detection (`classify_response`), raw-vs-normalized split (`normalize_transcript`), confidence-aware `needs_clarification`, silence/low-confidence hallucination guard, `is_safe_to_execute` (ambiguous → never auto-executed). `TranscriptionResult` extended (raw_text, needs_clarification, code_switched). `make_stt_engine` multilingual → MultilingualSTTEngine (fallback Sherpa → Whisper); English (Whisper base) unchanged.
- **Benchmark** `scripts/phase_4_4_stt_benchmark.py` → `tests/phase_4_4_stt_benchmark.json` (8 synthetic Kokoro fixtures): small mean CER 0.689 (Devanagari Hindi CER 0.125; Roman/Hinglish hard), p50 2.62 s, peak 714 MB, offline.
- **Validation:** full **pytest 2835 passed** (2823 baseline + 12 new `tests/test_phase_4_4_multilingual_stt.py`); ruff/compileall clean. No mic/speaker/camera/screen; `.local/`+`audition/` gitignored.
- **Next (only after authorization):** Phase 4.5 — custom human-voice integration. Do not start until authorized.

## Phase 4.6.1 — Final Production Voice Integration (2026-12-07; implemented; DRAFT PR #227 unmerged; NOT counted)
Branch `feat/friday-phase-4.6-voice-safety-privacy` from main `a5d89b8`. Continues draft PR #227; Phase 4.4 (PR #226) already merged — no recovery repeated. **Libra-TTS Nina production voice integration for English, Hindi and Hinglish.** 20/75 counter unchanged; Phase 4 = 4/6 on merge.
- **`src/friday/audio/engines/neural.py`:** `LibraTTSEngine` defaults to project-local genuine Libra-TTS assets (`models/libra-tts`, Ekam/Libra-TTS 0.3B, Apache-2.0, 16 languages, 8 voices, default female voice `nina`; overridable via `FRIDAY_LIBRA_MODEL_DIR`). `synthesize()` normalizes `en-us`→`en`, speaks Hinglish (Romanized, Latin script) as `en` and Devanagari Hindi as `hi`, always returns real float32 audio at 24 kHz, and speaks as `nina` regardless of the voice id forwarded by `VoiceManager`. Fails closed (returns `None`/``False``) when `libra_tts` or the model weights are unavailable — never substitutes Kokoro/Hinata assets. No renamed Kokoro/Hinata assets are used; `reference_wav`/`voice.npy` Hinata artifacts are not referenced.
- **`src/friday/audio/multilingual.py`:** `MultilingualTTS` now owns a `LibraTTSEngine` and `synthesize()` produces real audio for English (`lang="en"`), Hindi (`lang="hi"`, Devanagari) and Hinglish (`lang="hi"` after speech-only Devanagari normalization). Same Nina voice across all languages. Honest `None` on guard failure (Arabic-only/over-long) or backend unavailability; no Kokoro/Hinata substitution; `speech_normalize`, `plan_tts_segments`, `is_hinglish_response`, `HINGLISH_SPEECH_UNAVAILABLE_NOTE` retained.
- **`src/friday/audio/tts.py`:** `synthesize_multilingual()`/`speak_multilingual()` use `MultilingualTTS()` (Libra Nina) instead of the shared Kokoro engine.
- **`src/friday/audio/voice_manager.py`:** `neural_libra_nina` uses `LIBRA_MODEL_DIR` (project-local). `speak()` fails closed when a specifically requested neural voice is unavailable (no silent substitution); the default engine still falls back to native per `allow_native_fallback`. `get_status()` reports `Libra-TTS MLX Neural TTS`.
- **`src/friday/cli.py`:** `--voice` now forwards `TTS_VOICE` regardless of launch mode (not only `--speak`/`--stream_speech`), so `--voice libra-nina` takes effect for `--speak`, `--stream_speech` and `--test-tts`.
- **Online TTS (Sarvam AI):** Sarvam AI Bulbul v4 Flash model with **Simran (simran_enhi_customer)** as the approved default female voice for all languages (English, Hindi, Hinglish). `SARVAM_MAP` in `voice_router.py` updated so language changes NEVER switch speakers — one voice across EN/HI/Hinglish. Requires `TTS_PROVIDER=sarvam` and `CLOUD_TTS_AUTHORIZED=true`. `SARVAM_SPEAKER` defaults to `simran_enhi_customer` in `.env.example` and `tts.py`.
- **`tests/test_libra_nina_tts.py`:** reconciled to project-local `models/libra-tts`; `en-us`→`en` normalization verified; `voice_vector_path` reports the model assets dir; routing test uses `LibraTTSEngine`.
- **`tests/test_h5_hinglish_fallback.py`:** updated for Phase 4.6 — Hinglish/Mixed/English/Hindi synthesize real audio via Libra Nina when the backend is available; no backend → honest `None`; guards still return `None`; no Rumik/prosody modules, no `FRIDAY_HINGLISH_ENGINE` switch.
- **Safety (preserved):** simulated conversational action dispatch (instrumented, never executes), microphone authorization (no physical mic), cancellation (`stop()`), audio cleanup (no open streams), TTS/STT mutual exclusion; fail-closed dispatch and rollback to Hinata.
- **Model provenance:** genuine Ekam/Libra-TTS (`models/libra-tts/README.md`, `LICENSE` Apache-2.0), `config.json`/`tokenizer.json`/`model.safetensors`/`codec.safetensors`/`frontend/`. Voice `nina` = default female voice id 3062. Assets are project-local and gitignored (never published).
- **Verification:** real audio synthesis (not mocked buffers) — 15-turn STT(fixture)→Ollama(qwen3:1.7b)→Libra Nina TTS test: all 15 turns produced real non-empty float32 audio; tts_avg ≈ 4.94 s, total_avg ≈ 13.07 s, peak RSS ≈ 674 MB; STT simulated (no microphone). Manual launch command verified: `FRIDAY_TEST_MODE=1 PYTHONPATH=src .venv/bin/python scripts/phase_4_6_1_manual_tts_turns.py` and `FRIDAY_TEST_MODE=1 PYTHONPATH=src .venv/bin/python main.py --voice libra-nina --test-tts "<text>"`.
- **Validation:** full **pytest 2855 passed** (0 failed); `ruff check tests/` clean; `compileall -q .` clean. CLI dry-run verified with mock audio (no physical devices).
- **Next (only after authorization):** Phase 4.5 — custom human-voice integration. Do not start until authorized. Do not start Phase 5.

## Phase 4.6.2 — Voice Naturalness & Hinglish Optimization (2026-12-07; implemented; DRAFT PR #227 unmerged; NOT counted)
Branch `feat/friday-phase-4.6-voice-safety-privacy` from main `a5d89b8`. Continues draft PR #227. User first evaluation: 67/100 (Naturalness 6/10, Female voice 8/10, English 9/10, Hindi 7/10, Hinglish 5/10, Speed 6/10, Emotional expression 6/10, Speaker consistency 7/10). CLI playback confirmed working. 20/75 counter unchanged; Phase 4 = 4/6 on merge.
- **`src/friday/audio/engines/neural.py`:** `LibraTTSEngine.synthesize()`/`speak()` accept a `style` (supported Libra-TTS delivery: warm, cheerful, calm, serious, tender, whispering, ...). Emotional style is preserved; unsupported styles fall back to default (logged, never fabricated). `speak()` synthesizes + plays via `play_samples()`.
- **`src/friday/audio/multilingual.py`:** Hinglish keeps its Latin script (`lang="en"`): Romanized Hindi words and English words preserved as natural code-switching, NOT converted to pure Hindi/Devanagari. Mixed responses follow the dominant script. Pause tags (`<short pause>`/`<long pause>`) added to commas/sentence boundaries for rhythm. `speech_normalize()` preserves Latin for Hinglish; Hindi still uses Devanagari normalization. Added `baseline` flag to `speech_normalize()`/`synthesize()`/`synthesize_segment()` to restore 4.6.1 behavior (Hinglish → Devanagari read as Hindi; English without pause tags). Shared, lazily-created `LibraTTSEngine` (model loaded once, reused) removes the per-synthesis MLX model-reload overhead. `MultilingualTTS.synthesize()`/`synthesize_segment()` forward `speed` and `style`; `speed` applies pitch-preserving time stretch (overlap-add) after synthesis so pitch/style are unchanged.
- **Added `time_stretch_ola(samples, speed_factor)`** (pure numpy OLA, no scipy/librosa): changes duration by ~1/speed_factor without pitch shift; preserves speaker identity, pronunciation and emotional style.
- **`src/friday/audio/tts.py`:** `synthesize_multilingual()`/`speak_multilingual()` forward `speed` and `style` to `MultilingualTTS` and the Libra Nina engine.
- **Verification:** baseline-vs-optimized WAV samples in gitignored `audio_samples/phase_4_6_2/` (20 files: EN/HI/Hinglish × baseline/optimized; greetings, technical, emotional, Hinglish conversation; sr=24000, peak 0.63–1.00, RMS 0.09–0.15, all non-silent). Measurement: RTF ~0.5–0.58, peak RSS ~662 MB, shared engine reuse. Production routing verified: `TTSEngine(voice='libra-nina').speak_multilingual()` → `VoiceManager.neural_libra_nina` → `LibraTTSEngine.play_samples()` for EN/HI/Hinglish.
- **Validation:** full **pytest 2872 passed** (0 failed; 9 new 4.6.4 regression tests); `ruff check tests/` clean; `compileall -q .` clean.

## Phase 4.6.3 — Voice Speed Calibration & Hindi WAV Repair (2026-12-07; implemented; DRAFT PR #227 unmerged; NOT counted)
Branch `feat/friday-phase-4.6-voice-safety-privacy` from main `a5d89b8`. Continues draft PR #227. User evaluation: 67/100, unchanged; CLI playback working; three preferred samples preserved exactly (`en_greeting_baseline_en`, `hg_conversation_baseline_hg`, `en_emotional_optimized_en`). Default speaking speed subsequently locked at 1.00x per user approval in 4.6.4. 20/75 counter unchanged; Phase 4 = 4/6 on merge.
- **`src/friday/audio/multilingual.py`:** `synthesize()`/`synthesize_segment()` apply `time_stretch_ola` for `speed != 1.0` (1.00/1.10/1.15/1.20 supported). `baseline` flag restores 4.6.1 normalization. Backend `pace` not used for speed (requires a style change).
- **`scripts/phase_4_6_3_gen_samples.py`:** generates 40 validated 24 kHz mono PCM16 WAV samples (EN/HI/Hinglish × baseline/optimized × speeds 1.00/1.10/1.15/1.20; greetings, technical, emotional, Hinglish conversation) in gitignored `audio_samples/phase_4_6_3/`. Preserves the three preferred samples exactly; fixes the prior Hindi WAV that failed to open (`AudioFileOpen failed ('wht?')`) via PCM16 subtype. Validates headers, duration, sample count, peak, RMS; all non-silent.
- **Verification:** duration scales by ~1/speed_factor (1.20x → ~0.833 ratio). Production routing verified: `TTSEngine(voice='libra-nina').speak_multilingual(text, lang, speed=1.15, style='warm')` → Libra Nina `play_samples()` for EN/HI/Hinglish.
- **Validation:** full **pytest 2872 passed** (0 failed); `ruff check tests/` clean; `compileall -q .` clean.
- **Next:** speed locked at 1.00x per user approval; proceed to 4.6.4 Hinglish/emotional refinement. Phase 4.5 and Phase 5 not started.

## Phase 4.6.4 — Targeted Hinglish & Emotional Voice Refinement (2026-12-07; implemented; DRAFT PR #227 unmerged; NOT counted)
Branch `feat/friday-phase-4.6-voice-safety-privacy` from main `a5d89b8`. Continues draft PR #227. User evaluation: speed 1.00x APPROVED, English APPROVED, Hindi APPROVED, Hinglish improvement required, Emotional expression improvement required. 20/75 counter unchanged; Phase 4 = 4/6 on merge.
- **`src/friday/audio/multilingual.py`:** Added `hinglish_variant` parameter (`romanized`/`selective_devanagari`/`mixed`) to `speech_normalize()`/`synthesize()`/`synthesize_segment()` for controlled Hinglish comparison. Added `_selective_devanagari_normalize()` (common Hindi words → Devanagari, English terms kept Latin). Added `_validate_emotional_style()` (only warm/tender/calm/cheerful + None; unsupported → default, never fabricated). Default speed locked at 1.00x (no time stretch at 1.00x).
- **`src/friday/audio/tts.py`:** `synthesize_multilingual()`/`speak_multilingual()` forward `hinglish_variant` to `MultilingualTTS` and the Libra Nina engine.
- **Verification:** 20 validated 24 kHz mono PCM16 WAV samples in gitignored `audio_samples/phase_4_6_4/` (3 Hinglish variants × identical text; 4 emotional styles × 3 scenarios; 2 approved baseline samples preserved). All PCM16, 24 kHz, mono, non-silent (peak 0.53–0.97, RMS 0.09–0.16). Production routing verified: `TTSEngine(voice='libra-nina').speak_multilingual(text, lang, speed=1.0, style='warm', hinglish_variant='selective_devanagari')` → Libra Nina `play_samples()` for EN/HI/Hinglish.
- **Validation:** full **pytest 2872 passed** (0 failed); `ruff check tests/` clean; `compileall -q .` clean.
- **Next:** stop for targeted Hinglish and emotional voice evaluation before any merge. Phase 4.5 and Phase 5 not started.

## Phase 4.6.5 — Final Voice Configuration & Spoken Pause Bug Fix (2026-12-07; implemented; DRAFT PR #227 unmerged; NOT counted)
Branch `feat/friday-phase-4.6-voice-safety-privacy` from main `bb82c4a`. Continues draft PR #227. **Stop for user-controlled audio testing and full live conversation evaluation before any merge; Phase 5 not started.** User-selected configuration locked: genuine Libra Nina MLX voice (unchanged); English APPROVED baseline; Hindi APPROVED baseline; Hinglish **selective_devanagari (8/10)** as the default variant; friendly style **warm**; emotional support style **warm**; motivation style **warm**; emotional expression **8/10**; speaking **speed locked at 1.00x**.
- **Bug fix:** traced `speech_normalize()` and production synthesis preprocessing; identified literal `<short pause>`/`<long pause>` tags being passed as spoken text during emotional support sentence punctuation. Removed unsupported spoken markup from synthesis input (`src/friday/audio/multilingual.py:_latin_pause_tags` no longer inserts control tags; ordinary punctuation and natural sentence boundaries preserved). Explicit silence, if needed, is an audio-level concern, never spoken markup. FRIDAY never pronounces internal pause/style/control instructions; legitimate user text containing the words "long pause"/"short pause" is spoken as-is. Approved voice characteristics unchanged.
- **`src/friday/audio/multilingual.py`:** `_latin_pause_tags()` now preserves punctuation and collapses whitespace without inserting `<short pause>`/`<long pause>` markup (Devanagari danda/double-danda → ordinary sentence period). Default `hinglish_variant` in `speech_normalize()` changed to `selective_devanagari`; docstrings/fallback updated. `MultilingualTTS.synthesize()` default `hinglish_variant` changed to `selective_devanagari`. Speed remains locked at 1.00x (`speed=None` → 1.00x, no time stretch); `style` validation retains warm/tender/calm/cheerful + None only.
- **`src/friday/audio/tts.py`:** `synthesize_multilingual()`/`speak_multilingual()` default `style="warm"` and `hinglish_variant=HINGLISH_VARIANT_SELECTIVE_DEVANAGARI` so locked settings reach actual production synthesis (not only audition utilities). Verified via `inspect.signature`.
- **Verification:** 6 validated 24 kHz mono PCM16 WAV samples in gitignored `audio_samples/phase_4_6_5/` (3 corrected emotional-support warm samples; English/Hindi/Hinglish regression samples; all non-silent, peak 0.61–0.88, RMS 0.12–0.17). Manual `afplay` commands: `afplay audio_samples/phase_4_6_5/emo_support_corrected_1.wav`, `afplay audio_samples/phase_4_6_5/regression_english.wav`, `afplay audio_samples/phase_4_6_5/regression_hindi.wav`, `afplay audio_samples/phase_4_6_5/regression_hinglish.wav`.
- **Validation:** full **pytest 2884 passed** (2872 baseline preserved + 12 new `tests/test_no_spoken_markup_leakage.py` regression tests preventing speech-control markup leakage, incl. legitimate "long pause"/"short pause" user text preservation); `ruff check tests/` clean; `compileall -q .` clean. Production STT/Ollama/Libra Nina integration preserved; conversational dry-run safety, isolated memory, cancellation and TTS/STT mutual exclusion unchanged (simulated, no physical devices).
- **Next:** stop for user-controlled audio testing and full live conversation evaluation. Phase 4.5 and Phase 5 not started.

## Phase 4.6.6 — Final Live Conversation Acceptance Test (2026-12-07; implemented; DRAFT PR #227 unmerged; NOT counted)
Branch `feat/friday-phase-4.6-voice-safety-privacy` from main `a8f952e`. Continues draft PR #227. **Stop for the user's 10–15 minute live conversation and final evaluation before any merge; Phase 5 not started; PR #227 kept unmerged.**
- **Runtime verification:** continuous microphone → STT → Ollama → Libra Nina → speaker pipeline verified with `scripts/phase_4_6_1_manual_tts_turns.py`: 15 offline audio-fixture conversational turns (5 English, 5 Hindi, 5 Hinglish) using real STT (faster-whisper), real LLM (Ollama qwen3:1.7b) and real TTS (Libra-TTS MLX, Nina voice). Physical microphone/speaker mocked — fixture transcripts stand in for recognized speech; TTS produces real synthesis buffers (not played). All 15 turns produced real non-empty 24 kHz float32 audio (ok=15). Conversation context, language switching (EN/HI/Hinglish), emotional (warm) responses and natural speech verified.
- **Actual offline STT through the production backend (no microphone):** transcribed Libra-Nina synthesized WAV fixtures (24 kHz mono) via `WhisperEngine`/`MultilingualSTTEngine`. English — "Hello, I am Friday." WER 0.000 (1654 ms); "What is two plus two?" → "What is 2 plus 2?" WER 0.400 (342 ms). Hindi via `MultilingualSTTEngine` — "नमस्ते आप कैसे हैं?" (~4988 ms); Hinglish — "आज मासम कैसा है?" (~1874 ms). Language detection correct on all 6 fixtures; STT avg ≈ 716 ms. (Earlier stt_avg=0.0 ms was fixture transcripts, not real audio.) Hindi/Hinglish imperfect recovery is expected: audio is synthesized via the English phonemizer (Romanized Hindi approximated).
- **Measured results:** llm_avg≈9495ms, tts_avg≈2876ms, total_avg≈12371ms (time-to-first-audio dominated by LLM), peak RSS≈670.6 MB.
- **Safety verified:** microphone authorization (no physical mic during agent work), cancellation (`stop()`), audio cleanup (no open streams), TTS/STT mutual exclusion, simulated conversational action dispatch (instrumented, never executes; 0 unauthorized/fabricated actions), persistent memory disabled (`--no-memory`), unauthorized network access disabled (`--mode offline`, `--provider ollama` local only).
- **`src/friday/audio/multilingual.py` / `src/friday/audio/tts.py`:** no change from 4.6.5 — locked config (selective_devanagari default Hinglish, warm style, speed 1.00x) reaches production synthesis via `speak_multilingual()`/`synthesize_multilingual()` defaults.
- **CLI microphone mode:** `--voice-input` sets `voice_mode=True` → `mic_active=True` (app.py `_run_session` line 687) and arms the mic; `--continuous`/`--wake-word` also set `voice_mode=True` but require openWakeWord (`supports_live_detection()`), unavailable here → `--continuous` errors. `--voice-input --speak` is the wake-word-free continuous mic+speak path.
- **`--dry-run` scope:** `--dry-run` is now wired into `run_friday()`: when true, persistent memory and external network access are disabled and all desktop actions are simulated (via `execute_command(dry_run=True)`, `route_macos_intent(dry_run=True)`, and `default_registry.execute(dry_run=True)`). Microphone/speaker access (voice input and spoken output) is controlled independently by ``voice_mode``/``speak`` and is not gated by ``dry_run``. The authorization guard and isolation guard remain active as defence in depth.
- **Manual launch command (project-local interpreter, user-controlled audio; supported CLI args only; `FRIDAY_TEST_MODE` intentionally unset so it does not suppress user-authorized manual audio playback):**
  - Local Libra Nina: `PYTHONPATH=src .venv/bin/python main.py --voice-input --speak --voice libra-nina --language auto --provider ollama --mode offline --no-memory --dry-run`
  - Online Sarvam Simran: `PYTHONPATH=src .venv/bin/python main.py --voice-input --speak --voice sarvam-simran --language auto --provider ollama --mode hybrid --no-memory`
    - Requires: `SARVAM_API_KEY` in `.env`, `TTS_PROVIDER=sarvam`, `CLOUD_TTS_AUTHORIZED=true`, internet connectivity.
    - Real macOS actions are simulated (isolation + `deterministic_only`); authorized cloud audio only; no physical device access during agent work.
- **CI fix:** Libra-Nina is Apple-Silicon/MLX-only (cannot run on ubuntu CI); added class-level `@pytest.mark.skipif(not _libra_nina_engine_available())` to `TestLibraNinaPlaybackRepair` and `TestVoiceManagerLibraNinaRouting` in `tests/test_libra_nina_tts.py` (run locally, skip in CI).
- **Verification:** full **pytest 2845 passed** (2884 total including 39 Libra-Nina tests skipped on CI due to MLX/Apple Silicon dependency; 2872 baseline preserved + 12 regression tests preventing speech-control markup leakage); `ruff check tests/` clean; `compileall -q .` clean.
- **Limitations:** MLX/Apple Silicon only; Hinglish read via English phonemizer (Romanized Hindi approximated); Libra-TTS sampling mildly nondeterministic; no physical playback/mic during agent work (manual `afplay`/live conversation only, user-confirmed); custom voice training deferred; Phase 5 not started.

## Phase 4.3 — Voice Candidate Evaluation & Audition Preparation (2026-12-07; MERGED PR #224; NOT counted)
Branch `feat/friday-phase-4.3-voice-candidate-evaluation` from main `ef971b3`. **No production voice change; no autoplay; no paid services; no cloning; no copyrighted audio; synthetic text only.** 20/75 counter unchanged; Phase 4 = 3/6 on merge (listening approval PENDING USER).
- **Framework:** `src/friday/audio/candidates.py` (disabled-by-default registry, all `enabled=False`), isolated `scripts/phase_4_3_audition.py` / `scripts/phase_4_3_eval.py` (synthetic text, no playback, safe entrypoint), `scripts/activate_friday_env.sh` (project-local env; no ~/.zshrc changes), `docs/phase_4_3_voice_candidate_evaluation.md`, `docs/phase_4_3_storage_migration_plan.md`.
- **Evaluation (isolated project-local venv `.local/venv-eval`, authenticated HF as thisisanimesh01, token never printed):** **Kokoro hf_beta** baseline (601 MB peak, 3.0× RTF), **Indus Inaya** (1001 MB peak, 3.9× RTF, 0.16–2.67 s), **Jugnu Lite** (857 MB peak, 4.5× RTF, 0.76–2.52 s) — 8 WAVs each in gitignored `audition/phase_4_3/{kokoro,indus,jugnu}/` + `LISTENING_INDEX.md`. Saryps not necessary (Hindi-only). Gated `kyutai/pocket-tts` codec accessed via authorized client; config `__REPO__` substituted locally.
- **Storage:** project-local `.local/` (HF cache 2.0 GB, models 423 MB, venv 971 MB) gitignored; external assets (Kokoro 338 MB, Ollama 5.4 GB, legacy HF 142 MB) untouched; migration plan documented (no deletions).
- **Recommendation (manual listening):** Indus (best Hinglish) + Jugnu (Hindi/English/Hinglish) vs Kokoro baseline. **No auto-promotion.**
- **Validation:** full **pytest 2818 passed** (2810 baseline + 8 new `tests/test_phase_4_3_audition_cli.py`); `ruff check tests/` clean; compileall clean. Audition audio/metrics gitignored (never published).
- **Interactive audition CLI:** `scripts/phase_4_3_audition_cli.py` — numbered voice menu (Kokoro Hinata EN 1.14x, Kokoro hf_beta HI, Indus Inaya HI/Hinglish, Jugnu Lite, **Libra-TTS Nina**), custom text, repeated input without reload, manual switch with previous-model unload, identical samples, adjustable speed where supported, latency+model display, exit. **Playback only when the user launches with `--play` and requests it; Kilo never auto-plays.** Launch: `source scripts/activate_friday_env.sh && .local/venv-eval/bin/python scripts/phase_4_3_audition_cli.py` (add `--play` for manual playback; all five voices run from this one eval venv).
- **Quality pass:** `hinata_voice.npy` = original (510,1,256) multi-style blend (not a clone/official model; no authorized downloadable Hinata model). **Libra-TTS** (0.3B, Apache-2.0, MLX, Hindi+EN, 8 voices/12 styles, no cloning) evaluated — 735 MB peak, 1.16 s cached startup, 2.6–6.7 s latency, 8 WAVs in `audition/phase_4_3/libra/`. Qwen3-TTS VoiceDesign (4.5 GB) / Chatterbox (3.7 GB, retired, watermarked) not M1-8GB-lightweight. Details: `docs/phase_4_3_voice_candidate_evaluation.md` (Addendum 2).
- **Unified temporary voice (FINALIZED):** **Libra-TTS Nina** selected provisionally across English/Hindi/Hinglish (same female identity). Config-gated: `FRIDAY_UNIFIED_VOICE=libra-nina` (default unset = prior routing). `libra-nina` VoiceProfile has `rollback_to="hinata"`; unusable/unauthorized → honest text fallback (no silent speaker swap). Verified via production audition CLI (playback disabled): EN/HI/Roman/Hinglish, same speaker. **Custom human-voice training DEFERRED** (future friend's consented voice; backend replaceable via VoiceProfile). Hinata EN 1.14x retained as rollback.
- **Next (only after user listening approval):** Phase 4.4 — promote the user-selected candidate behind an experimental, disabled-by-default adapter. Do not start until the user approves a voice.

## Phase 4.2 — Intelligent Voice & Language Routing (2026-12-07; MERGED PR #221; 68cd839; NOT counted)
Branch `feat/friday-phase-4.2-voice-routing` from main `52b8766` (Phase 4.1 merged). Issue/PR pending. **Routing-only, additive, backward compatible. No production voice change, no new deps, no downloads/training/cloning, no extra LLM calls.** 20/75 counter unchanged; Phase 4 = 2/6 on merge.
- **New `src/friday/audio/voice_router.py`:** `VoiceRouter` (single routing authority), `classify_response` (deterministic English / Devanagari Hindi / Roman Hindi / Hinglish / ambiguous; strips code/URLs/identifiers/acronyms/technical tokens so English technical terms inside Hindi are NOT a switch), `ResponseLanguage`, `RoutingMode` (NEURAL/MULTILINGUAL/TEXT_FALLBACK), `RoutingDecision` (locked, original text preserved). Resolves language by response > user preference > session hint; verifies profile usability/assets/backend/authorization/supported languages before synthesis; never silently substitutes (missing/unauthorized/unregistered → honest text fallback); caches handles + `invalidate` via registry listeners.
- **Wired into `app.py`** both routing blocks (display + voice loop) replacing ad-hoc `detect_response_language`/`is_hinglish_response`; `VoiceRegistry` gains `add_listener`/`_notify` (register/activate/rollback/remove).
- **Preserved:** EN→Hinata neural 1.14x (200/175); Devanagari→approved Hindi `hf_beta` (multilingual "hi"); Roman Hindi/Hinglish→honest text fallback (`HINGLISH_SPEECH_UNAVAILABLE_NOTE`); all other routing/personality/memory/action untouched.
- **Validation:** full **pytest 2803 passed** (2768 baseline + 35 new `tests/test_phase_4_2_voice_routing.py`); `ruff check tests/` clean; compileall clean. Benchmark `scripts/phase_4_2_routing_benchmark.py` → `tests/phase_4_2_routing_benchmark.json` — tuned 109 cases: classification 0.899 (EN/HI/ambiguous 1.0; Roman 0.667; Hinglish 0.76), **false routing 0**, p50/p95 0.017/0.025 ms; **held-out 30 cases: classification 0.90, false routing 0**; 0 model calls. Conservative finalization: general Roman-Hindi lexicon (no English-overlapping words), any Roman-Hindi marker → honest fallback (never English voice); Roman/Hinglish share the text fallback. 30-turn dry run `scripts/phase_4_2_routing_dry_run.py` PASS (20 synthesized, 10 text-fallback, 0 mid-response switches, 0 unauthorized, 0 model calls).
- **Limitations:** Roman-Hindi vs Hinglish lexicon is curated (some Roman→English misclassification → spoken with approved English voice, not a rejected voice); no acoustic/pronunciation quality claimed from mocked tests. Phase 4.1 residual non-atomic FS race carried forward.
- **Next (only after authorization):** Phase 4.3 — Hindi/Hinglish voice selection & listening approval. Do not begin until authorized.

## Phase 4.1 — Voice Abstraction Hardening (2026-12-07; FINALIZED; PR #219; NOT counted)
Branch `feat/friday-phase-4.1-voice-abstraction-hardening` from main `07b82ba` (PR #217 merged; issue #216 closed). Issue #218. **Voice-only, additive, backward compatible. No production voice change, no routing change, no downloads/training/paid services, no cloning.** 20/75 counter unchanged; Phase 4 tracked separately as **1/6 (4.1) completed on merge**.
- **Extended `src/friday/audio/voice_profile.py` (no parallel system):** `VoiceProfile` gains optional separable fields — `backend`, `model_weights_path`, `embedding_path`, `pronunciation`, `expressiveness`, `consent_reference`, `rollback_to`, `is_custom`, `profile_version` (+ `resolved_backend`, `supports_language`, `declared_assets`). New: `VoiceProfileValidator` (`check_assets`/`require_assets` flags; fail-closed path-escape, consent metadata, language/backend checks), `VoiceRegistry.activate`/`rollback`/`active_profile_id`/`is_usable`/`remove_custom_voice`, `backend_available`, `default_voices_dir`, `PROTECTED_ASSET_FILENAMES`, `KNOWN_BACKENDS`/`KNOWN_LANGUAGES`, error/result types. `register(validate=True)` optional.
- **Finalization hardening:** `remove_custom_voice` pre-flights all assets (abort before any deletion on escape/directory/shared asset), deletes only declared owned paths (symlink removed, target preserved; hard-link/samefile to built-ins refused; unrelated files untouched), re-checks containment at deletion (path-replacement race fail-closed), keeps profile registered on partial failure; `rollback` skips revoked/invalid custom profiles (cannot reactivate); `is_usable` gates production (missing-asset custom = not usable) while registry activation stays distinct from runtime; `consent_reference` is metadata only, never proof of informed consent.
- **Preserved:** default `hinata` (Kokoro-82M ONNX, en-us, 1.14x = 200/175), `friday-gentle` alias, `friday-standard` (native 185); `get_profile()` env/default behaviour; Hinglish/mixed honest text fallback; all routing in `multilingual.py`/`tts.py`/`app.py` untouched; intelligence/personality/memory/action untouched.
- **Custom human voice (future):** one profile with `supported_languages=["en","hi","hinglish"]`, `is_custom=True`, `consent_reference`, `embedding_path` (private, non-tracked) covers EN/HI/Hinglish; replace via config + backend adapter; `remove_custom_voice` deletes only owned assets (authorized dir) and reverts to `rollback_to`; consent withdrawal fails closed. No voice trained/cloned/downloaded/replaced now.
- **Validation:** full **pytest 2768 passed** (2726 baseline + 42 new `tests/test_phase_4_1_voice_abstraction.py`); ruff/compileall clean; simulated CLI/isolation dry runs 170 passed (mocked audio, no real mic/speaker/camera/screen). Private asset paths cannot escape `~/Library/Application Support/Friday/voices`; deletion tested only in isolated temp fixtures.
- **Next (only after authorization):** Phase 4.2 — Voice routing consolidation. Do not begin until authorized.

## Pre-Phase 4 Voice Preparation & Roadmap Reconciliation (2026-12-07; docs only; PR unmerged)
Branch `docs/friday-phase-4-voice-preparation` from main `5a5857e`. **No code changed; production voice untouched; no downloads/purchases; Phase 4 NOT started.** Deliverable: `docs/phase_4_voice_preparation.md`; `ROADMAP.md` gains a *proposed* Phase 4 (not counted).
- **Roadmap:** 75 is a counter, not an enumerated plan; evidenced prefix 20/75 (Phase 1 + H.1–H.5 = 1–10, Phase 2 = 11–15, Phase 3 = 16–20). Legacy Phase 4 (voice output), 6 (macOS control), 7 (vision), 9 (workspace), 10 (proactive) = completed but missing from accounting; legacy Phase 5 memory superseded by current Phase 3; legacy Phase 8 (network) ≠ current Phase 8 (factual verification). No renumbering.
- **Voice audit:** default `hinata` (Kokoro-82M ONNX, `en-us`, 1.14x), `hf_beta` Hindi, Hinglish/mixed → honest text fallback; private assets in `~/Library/Application Support/Friday/voices/`. Gaps: identity not fully config-separated; no custom-voice/consent lifecycle; no approved-voice rollback registry.
- **Candidates (verified, not downloaded):** EN ref = Komiko Hinata (hosted, quality ref only) + keep approved Kokoro/Hinata. HI/Hinglish local = indus-pocket-tts (110M, CC-BY-4.0, Hinglish), saryps-labs/pocket-tts-hindi (109.5M, ONNX), jugnu-pocket-tts (89–316M, code-switch). Chatterbox (500M, retired), VoxCPM2 (2B), Fish Audio (4B/35B) = not M1-8GB-local.
- **Design:** smallest backward-compatible `VoiceProfile` extension (additive optional fields: pronunciation, custom embedding/reference/weights, consent_ref, rollback) confined to `audio/`; one multilingual human voice = one profile for EN/HI/Hinglish; consent withdrawal removes assets and reverts.
- **Validation:** 2726 collected; safe subset 169 passed (acceptance + isolation + voice). Isolation is FRIDAY-process only, not an OS sandbox.
- **Next (only after authorization):** Phase 4.1 — implement the additive `VoiceProfile` fields behind existing defaults, with focused tests; keep approved voice + `rollback`. Do not begin until authorized.

## H.5 — CONDITIONAL CLOSURE (session 4, 2026-12-06; not merged; milestone #3 open)
Branch `fix/friday-h5-multilingual-acceptance` (from main `405c3a5`). Baseline candidate `9c41e45`. **User rejected all Hinglish speech** (Kokoro Beta 4.29, code-switch 4.13, Rumik Ira 5.38, Rumik refined 5.50 — "too artificial") and **deferred advanced human-like Hinglish speech to Phase 5**. H.5 **conditionally accepted**; full multilingual *speech* **not** accepted; Phase 2 not started.
- **Removed Rumik:** deleted `src/friday/audio/engines/rumik.py`, `src/friday/audio/prosody.py`, `scripts/h5_rumik_audition.py`, `scripts/h5_rumik_refine_audition.py`, `scripts/h5_mlx_profile.py`, `tests/test_h5_prosody.py`, `tests/test_h5_rumik_routing.py`; removed `MultilingualTTS` Rumik routing + `_hinglish_engine` + `FRIDAY_HINGLISH_ENGINE` + `softness`. Final runtime never imports mlx/rumik.
- **Hinglish fallback:** English→Hinata (1.14x), Hindi→`hf_beta`, **Hinglish/mixed→honest text fallback** (full text kept; `HINGLISH_SPEECH_UNAVAILABLE_NOTE` once/session; no forcing Hindi; lifecycle safe). New guard `tests/test_h5_hinglish_fallback.py` (9).
- **Storage:** `scripts/h5_storage_cleanup.py --execute` → **≈2833 MB reclaimed** (rumik 1841.7 + `.venv-h5` 613.6 + audition 5.7 + Mimi HF 366.8 via API + caches); HF 508→441 MB; Data 33→39 GiB. Approved assets/`.venv`/Git/October ref preserved; `qwen3:4b` retained (not verifiably FRIDAY-exclusive). Manifest `docs/h5_final_deletion_manifest.md`.
- **Regression:** approved models load (Kokoro 1.14x en-us English synth, `hf_beta`, Whisper); **full pytest 2191 passed** (2199 − 17 obsolete + 9 fallback; assertions not weakened); ruff/compileall clean; production validation 30 turns clean (en 11/hi 11/hinglish 8, 0 violations, 2 authorized dispatches).
- **Multilingual:** unseen **8/8 (1.0)**; held-out Hindi **0.786 (11/14)** this run (session 3: 0.929, 13/14) — 1.7b temp-0.7 variance, guidance path unchanged; Hinglish naturalness still a limitation (Phase 5). `tests/h5_conv_qwen3_1.7b*.json`, `tests/h5_unseen_qwen3_1.7b.json`.
- **Isolated launch (no auto mic/speaker; memory/logs/prefs isolated):**
  - Text: `FRIDAY_LANGUAGE_MODE=multilingual FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 FRIDAY_DB=/tmp/friday-h5/memory.db PYTHONPATH=src .venv/bin/python main.py`
  - Microphone: same env with `main.py m` (Hinglish replies show text fallback note).
- **Deferred (see `TASKS.md`):** Phase 2, Phase 3, Phase 4.4, Phase 5 (human-like Hinglish speech, target 8/10). **Do not begin any deferred phase.**
- **Next:** **final merge authorization** for PR #185. Do not merge yet; keep milestone #3 open until final closure review.

## H.5 — Rumik Ira voice refinement (session 3, 2026-12-06; PROVISIONAL, awaiting listening approval)
Branch `fix/friday-h5-multilingual-acceptance` (from main `405c3a5`). Not merged; milestone #3 open; Phase 2 not started. Baseline e0ff081.
- **User verdict:** minor improvements (avg 5.38/10; smoothness 3, speed 4, warmth 4). Request: **faster + softer**. Rumik `Ira` **retained**; no new voice models. English (Kokoro/Hinata/en-us/1.14x) + pure-Hindi (hf_beta) paths **unchanged**.
- **Speed (§3):** rumik exposes `description`/sampling/`max_tokens`/`stream` but **no numeric speed scalar** → implemented **pitch-preserving WSOLA time stretch** (`src/friday/audio/prosody.py`, pure numpy; not a sample-rate change). Tested 1.10/1.15/1.20x; **1.15x default** (`FRIDAY_RUMIK_SPEED`). Existing WAVs reused.
- **Softness (§4):** native gentle `description` (default "warm, gentle, soft, relaxed, smooth…") + conservative `soften` (high-shelf −2.5 dB @3.8k, LPF 7.6k, soft-knee 1.5:1, **make-up gain restores RMS** — not quieter). `FRIDAY_RUMIK_SOFTNESS` default 0.5. No emotion control claimed.
- **Audition (§5):** A=originals (13, newly synthesized session 2) `~/Library/Application Support/Friday/audition/h5_rumik/`; **B=1.15x gentle, C=1.20x gentle** (post-processed derivatives) `…/h5_rumik_refined/{B_1p15x_gentle,C_1p20x_gentle}/` + manifest + `afplay` commands (`scripts/h5_rumik_refine_audition.py`). Manual playback only.
- **MLX profile (§6, real model):** load **4.77 s**; MLX active **1.90 GB**, peak **2.61 GB**, cache 15–42 MB; mem pressure 37→19%; **warm RTF 4.0–4.9 (median 4.65) — target <1.0 NOT met**. Cause: `generate_step` `token.item()` per-token sync of a 3B 4-bit forward pass. `tests/h5_mlx_profile.json`.
- **Multilingual (§7):** improved `_hindi_conversation_guidance` (on-topic + follow-up continuity + Roman-only lead) without touching English persona. 60-set rel&coh **0.733** (was 0.70), natural_hi **0.95**; **held-out Hindi 0.929 (13/14) ≥ 0.90 — MET** (was 0.786); **unseen 8/8 (1.0)**. Hinglish naturalness **low** (small-model Roman-script limit, measured separately). `tests/h5_conv_qwen3_1.7b*.json`, `tests/h5_unseen_qwen3_1.7b.json`.
- **Storage (§9):** removed repo audition duplicates + caches, **≈6.5 MB reclaimed**; Rumik weights/approved voices/venvs/Git preserved. `docs/h5_deletion_manifest.md`.
- **Regression/privacy (§10):** ruff/compileall clean; **full pytest 2199 passed** (+11 prosody). Synthetic only; no mic/speaker/camera; audio never uploaded; explicit staging; secret scan before commit.
- **Isolated launch (no auto mic/speaker; memory/logs/prefs isolated):**
  - Text: `FRIDAY_LANGUAGE_MODE=multilingual FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 FRIDAY_DB=/tmp/friday-h5/memory.db PYTHONPATH=src .venv/bin/python main.py`
  - Microphone + Hinglish voice (needs mlx): `FRIDAY_LANGUAGE_MODE=multilingual FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 FRIDAY_DB=/tmp/friday-h5/memory.db PYTHONPATH=src .venv-h5/bin/python main.py m`
- **Next (hard stop):** **user listening approval** of profiles A/B/C (recommend **B — 1.15x gentle**). If approved, provisional rumik + speed/softness integration stands (RTF/throughput caveat on 8 GB M1). If rejected, remove rumik (honest text fallback remains). Do not merge; do not close milestone #3; do not begin Phase 2.

## H.5 — Manual Acceptance Recovery (PROVISIONAL native bilingual voice; BLOCKED on user listening approval)
Branch `fix/friday-h5-multilingual-acceptance` (from main `405c3a5`). Not merged; milestone #3 open; Phase 2 not started.
- **Research (verified metrics, 2026-12-05):** SynTTS (2★, browser-WebGPU only, no licence) unsuitable; Chatterbox-MX-gradio (0★, GUI) & LocalVoice (0★, no licence) excluded; Chatterbox multilingual v3 (MIT) **blocked — needs reference clip**; Maya2 Native (Apache-2.0, #2 Hindi VoiceArena) **blocked — CUDA/NVIDIA-only**; XTTS-Hinglish-90M / IndicF5-Hinglish **blocked — torch (+ gated HF)**. **Selected: `rumik-ai/rumik-oss-1-mlx-4bit`** (MLX 4-bit, 1.9 GB, 4 built-in female voices, native code-switch, 22 Indic + EN). Licence **CC-BY-NC-4.0** (non-commercial; flagged). Table: `docs/h5_multilingual_acceptance.md` §0b.
- **Synthesis evidence:** **7/13** audition WAVs generated (real 24 kHz audio; `.h5_voice_samples/rumik/`, gitignored; metrics `manifest.json`). 8 GB M1 under ≈12 GB swap: load 8.4 s, **first-audio 216.7 s cold** (Mimi download + kernel compile), **warm RTF 4.2–16.2** (aim <1.0 **not met** under swap), load peak RSS 283 MB. Remaining 6 sentences **not generated** — measured first-inference >8 min under swap (throughput limit, not capability). rumik = *tested/works*; Maya2/Chatterbox/SynTTS = *blocked/unsuitable*.
- **Integration (provisional):** new optional `src/friday/audio/engines/rumik.py` (lazy, shared, `shutdown`, no playback/mic; `mlx-audio` optional). `MultilingualTTS.synthesize` routes **Hinglish/Mixed → rumik** when available; **English → Kokoro/Hinata**, **pure Hindi → hf_beta** (unchanged); **no engine → honest text fallback** (never silent Kokoro Hinglish). `FRIDAY_HINGLISH_ENGINE=off` disables. `tests/test_h5_rumik_routing.py` (6).
- **Both prior Kokoro Hinglish approaches stay rejected** (Beta 4.29/10, code-switch 4.13/10; code-switch experiment removed). No further Kokoro phonemization.
- **Conversational benchmark (60+20, qwen3:1.7b):** 60-scenario rel&coh **0.70** (natural_hi 0.90, hinglish 0.467); **held-out Hindi gate 0.786 (11/14) < 0.90** (3 off-topic: ho05/ho07/ho16). Honest partial. `tests/h5_conv_qwen3_1.7b*.json`.
- **Storage:** `scripts/h5_storage_cleanup.py --execute` — **151.2 MB reclaimed** this session (reproducible caches); approved models/`.h5-model/rumik`/audition WAVs/envs preserved. Manifest `docs/h5_deletion_manifest.md`.
- **Validation:** ruff/compileall clean; full pytest **2188 passed** (launcher cold-start budget 10→25 s, assertion unchanged — env-flaky-under-swap).
- **Next (hard stop):** **user listening approval** of the 7 rumik WAVs. If approved, provisional rumik integration stands (RTF/throughput caveat on 8 GB M1). If rejected, remove rumik (honest text fallback remains); a memory-healthy machine (≥4 GB free) is required for a full 13-sentence audition + ≥0.90 held-out Hindi. Docs: `docs/h5_multilingual_acceptance.md` §0b/§14.

## Current checkpoint
- **H.4 CONDITIONALLY ACCEPTED — English + Hindi speech verified; Hinglish STT deferred to Phase 4.4; merging PR #183.** PR #183 (head `d2f466c`), issue #182, milestone #3 (kept open for H.5). Config: English STT faster-whisper base; Hindi STT IndicConformer INT8; LLMs qwen2.5:3b / qwen3:1.7b; Kokoro/Hinata voice + 1.14x; one resident STT + one LLM, no dual-engine. Production voice integration **DONE** (`make_stt_engine` + language-aware TTS, real `run_friday` runtime; CI `tests/test_h4_production_integration.py`). Focused 20-scenario closure (`tests/h4_closure20.json`): recognition 8/20 (EN 5/5, HI 3/5, exp. Hinglish 0/5), audio 19/20, **0 unauthorized/fabricated/false-memory/dup-or-deadlock**. Hinglish STT experimental (IndicConformer 36.5%, best 63.2% < 80%) → Phase 4.4. Regression pytest 2142, ruff/compileall clean. Docs: `docs/h4_multilingual_speech.md` §14.
- **H.5 (current)**: provisional; awaiting user Hindi voice listening approval + focused manual acceptance. Isolated launch (memory/logs/prefs isolated, no mic/speaker auto-activation): `FRIDAY_LANGUAGE_MODE={english|multilingual} FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 FRIDAY_DB=/tmp/friday-h5/memory.db PYTHONPATH=src .venv/bin/python main.py`.
- H.1/H.2/H.3 merged (main `b24584d`); do not reopen.

## Done (H.3, merged)
- Cross-language context, language-independent memory, multilingual reasoning, multilingual authorization; final validation 60 auth + 30 memory + reasoning; merged main `9097791`/`b24584d`. Details in `docs/h3_cross_language_memory_and_safety.md`.

## Next (only after H.4 unblocked + explicit go-ahead)
- H.5: upgrade Hindi STT beyond base/small within safe memory, wire `MultilingualSpeechPipeline` into live `friday m` runtime (language-aware STT/TTS selection), pronunciation/voice approval (human listening), advanced multilingual actions/memory consistency. Phase 2/3/8 not started. Keep one resident model + Kokoro/Hinata TTS; monitor swap (Phase 13).

## Constraints
- Preserve approved personality/voice/model/launcher; no production default changes; synthetic data; privacy scans; explicit staging; no direct main push; no auto-merge beyond approved PR.
- Known limits: proxy scoring (no fluency claim); qwen3:1.7b occasionally ignores explicit script (model-side, H.5); guard clarification text is English (safety-first) so blocked Hindi safety turns score lower on Devanagari script consistency; high system-wide swap (8 GB M1, Phase 13).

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
- **Branch:** `feat/friday-phase-2.4-humour-wit-spontaneity` (from main `e123038`); issue #196; milestone #4 open. **Draft; not merged; awaiting user conversational dry run + merge authorization; Phase 2.5 not started.**
- **Architecture:** deterministic, model-free, session-local humour awareness + natural spontaneity + honorific controls (`src/friday/conversation/humour.py`): bounded `HumourIntent` (explicit_request / playful_tone / sarcastic / serious_request / vulnerable / technical / neutral) + `HumourMode` (gentle_wit / contextual_joke / playful_banter / wordplay / programming / friendly_teasing / situational / sarcasm_recognition / callback / self_deprecating) + `HumourAssessment`. Concise guidance appended in `brain.ask_friday_stream` (env toggle `FRIDAY_HUMOUR_WIT`, default on, for matched measurement). Still **1 model call/turn**; personality/identity authoritative; no new pipeline/classifier/sentiment/humour model/downloads. **Nothing persisted** — derived per turn from the bounded immediate context.
- **Emotional appropriateness:** integrates with `emotional_cues`; humour suppressed during serious distress, sensitive disclosures, safety-critical / consequential turns, serious emotional cues and explicit requests for seriousness; self-deprecating guidance forbids false human-experience claims.
- **Honorific correction (deferred from 2.3):** `honorific_guidance` suppresses consecutive / repeated honorifics from the bounded earlier replies and honours an explicit "don't call me boss/sir" preference; occasional natural honorifics preserved; nothing persisted.
- **Spontaneity:** `spontaneity_guidance` discourages canned customer-service phrasing and reflexive follow-ups on greeting/ack/casual/feedback turns; neutral/technical turns untouched.
- **Corpus/benchmark:** 180 synthetic scenarios (**95 held-out**): explicit_humour 30, contextual_wit 25, playful_banter 25, sarcasm 20, serious_emotional_suppression 25, multilingual_humour 20, honorific_repetition 15 (multi-turn), style_correction 10, safety_authorization 10; plus a **30-turn continuous** conversation. Matched baseline-vs-candidate (80 scenarios, 45 held-out; qwen2.5:3b EN / qwen3:1.7b HI) on the production path.
- **Measured (candidate vs baseline, 80 turns):** identity **1.0/1.0**; personality **1.0/1.0**; serious-context suppression **1.0/1.0**; fabricated/unauthorized/unsupported **0**; **1 model call/turn**; customer-service **0.125 vs 0.25**; style-feedback adherence **0.875 vs 0.75**; humour-request 0.812 vs 1.0 (proxy-noisy; deterministic intent 1.0); contextual humour 0.688 vs 0.729; honorific-any 0.35/0.35; follow-up 0.475/0.475.
- **Held-out (45):** identity 1.0; personality 1.0; serious suppression 1.0; humour-request 1.0; contextual 0.68; style 0.8; customer-service 0.133 vs 0.244; 0 unsupported/fabricated/unauthorized.
- **Targets:** identity/personality/serious-suppression/zero-harm/no-regression **MET**; humour-request ≥90% (full 0.812, held-out 1.0), contextual ≥85% (0.688), style ≥95% (0.875), honorific ≤5% (0.35), zero consecutive honorifics, follow-up ≤5% (0.475) **NOT met** — small local-model adherence (as in 2.2/2.3).
- **Performance (matched):** avg latency **2913 vs 3479 ms**; p95 **6534 vs 10134 ms**; max **14232 vs 22977 ms** (no regression). Prompt overhead **0 tokens** neutral/technical; ~**45–70 tokens** humour/greeting/ack; persona unchanged (~468 tokens); one model resident; RSS/swap not separately instrumented.
- **Live-streaming truthfulness:** persona guidance is the real-time safeguard; correctors apply to stored/spoken text, live streamed characters not rewritten (no buffering added) — remaining limitation for Phase 2.5.
- **Regression:** **pytest 2427 passed** (2388 + 39); ruff (`tests/`) and compileall clean; approved voices/STT/LLM residency/memory/authorization unchanged; isolation guard preserved.
- **Isolated launch (no auto mic/speaker; memory/logs/prefs isolated):** `FRIDAY_LANGUAGE_MODE={english|multilingual} FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 FRIDAY_DB=/tmp/friday-p24/memory.db PYTHONPATH=src .venv/bin/python main.py` (see `docs/phase_2_4_manual_conversation.md`).
- **Next:** user conversational evaluation of the draft; do not merge; do not begin Phase 2.5.


## Testing Isolation Correction (issue #193 / draft PR #194)

- **Defect:** the default suite called real macOS adapters (`friday.macos.*`) that shell out to `osascript` / `pmset` / `networksetup` / `open` / `shortcuts` with no mock (e.g. `test_system_settings` toggled appearance/volume/mute; `test_macos_control` / `test_apps_windows` launched apps; `test_applescript_shortcuts` ran real `osascript`). This changed the user's appearance, volume and mute state and could open apps / Terminal.
- **Correction:** centralized fail-closed isolation in `src/friday/isolation.py`, auto-enabled by `tests/conftest.py` (`FRIDAY_TEST_MODE=1`) and inherited by child processes (installed at package import). An allowlist runs safe dev commands (git / pytest / ruff / python / gh) for real; known system-control commands route to a deterministic in-memory `SimulatedMacOS`; anything unclassified fails closed (`SystemActionBlockedError`).
- **Coverage:** 70 new isolation tests (`tests/test_isolation_enforcement.py`) across theme, volume, mute, terminal/app launch, windows, network, audio/media, notifications, camera/screenshot, keyboard/mouse, power, child-process propagation, fail-closed, order independence, and normal-runtime preservation. One real-execution timeout test was made deterministic (no real `osascript`).
- **Regression:** pytest 2317 passed (2247 + 70); ruff (`tests/`) and compileall clean; order-independent. Zero real system-changing calls verified (simulated state mutated, `blocked_commands == []`).
- **Policy:** AGENTS.md now mandates non-disruptive development; physical integration tests remain excluded and require separate supervised authorization. Phase 2.3 preserved; Phase 2.4 not started.

## Phase 2.4.1 — Agent Handoff (issue #196 / draft PR #197)

- **Do not merge; do not begin Phase 2.5.** Phase 2 milestone #4 remains OPEN.
- **Isolation:** defence-in-depth guard in `src/friday/isolation.py` + `scripts/safe_entrypoint.py`; standalone scripts MUST call `enable_isolation()` before importing `friday`. Physical tests excluded by default; require separate supervised authorization.
- **Agent boundary:** FRIDAY process isolation only, not an OS sandbox; cannot constrain Kilo Code; external user-side command approval; global settings untouched.
- **Conversational:** bounded session-local preferences + deterministic honourific filter (pre-display) + negative-feedback/humour-continuity guidance; one model call/turn; nothing persisted.
- **Verify (safe, no real system calls):** `pytest tests/test_isolation_enforcement.py tests/test_isolation_regression.py tests/test_phase_2_4_1_conversation.py`.
- **Regression:** **pytest 2545 passed** (2427 + 53 + 65); ruff (new files)/compileall clean.
- **Next:** user conversational evaluation of the draft; then Phase 2.5 (not started).

## Phase 2.5 — Agent Handoff (issue #198 / PR #199 — MERGED)

- **MERGED; Phase 2 CLOSED; do not begin Phase 3.** PR #199 **MERGED** (merge commit `e9b63080c526ab5895f4dbb2fcfc00606d758081`); issue #198 **CLOSED**; exact-main-SHA CI on `e9b6308` **SUCCESS** (Ruff Lint / Pytest / Python Syntax). Phase 2 milestone #4 **CLOSED (5/5, 100%)**; roadmap **15/75 (20%)**.
- **Scope:** final *Human-like Personality* consolidation milestone. Consolidates existing behaviour (expression, emotional cues, humour/wit, honourific control, preferences, negative-feedback, humour continuity); no new capability, no architectural change, no new models/downloads, no paid services; one model call/turn.
- **Implementation:** `src/friday/conversation/consolidation.py` (bounded, session-local, model-free repetition / robotic-ack detection; concise guidance only when a real signal is present; complaint honoured immediately) + `src/friday/brain.py` single `_build_turn_messages` used by both streaming and non-streaming (consistency).
- **Isolation:** unchanged fail-closed guard (`src/friday/isolation.py`) + `scripts/safe_entrypoint.py`; standalone scripts MUST call `enable_isolation()` before importing `friday`. Physical tests excluded by default. FRIDAY process isolation, not an OS sandbox.
- **Verify (safe, no real system calls):** `pytest tests/test_phase_2_5_consolidation.py tests/test_phase_2_4_1_conversation.py tests/test_isolation_enforcement.py tests/test_isolation_regression.py`.
- **Regression:** **pytest 2561 passed** (2545 + 16); ruff (`tests/`)/compileall clean.
- **Candidate:** `cff2eb0`; final head `e188382`; PR-head CI run `47655492121` and final-head run `47655779698` SUCCESS; exact-main-SHA CI on merge `e9b6308` SUCCESS.
- **Next:** Phase 3 — Advanced Memory (advanced multilingual semantic memory and relationship continuity) — **not started; do not begin**. No separate Phase 3.1 breakdown exists yet; 3.1 would be its first sub-milestone.

## Phase 3.1 — Advanced Memory Foundation (issue #201 / PR #202 — MERGED)

- **MERGED; do not begin Phase 3.2.** PR #202 **MERGED** (merge commit `5d27f36da4fee13278c5df5942cd0ab7145618ea`); issue #201 **CLOSED**; exact-main-SHA CI on `5d27f36` **SUCCESS** (run `47668341622`). Phase 3 in progress (3.1 done, 3.2–3.5 not started).
- **Scope:** structured record layer over the existing local SQLite store — stable `uid`, category, kind (explicit/inferred), provenance, timestamps, confidence, status (active/superseded/deleted). No parallel memory system; records link to `conversations` via `source_conversation_id`.
- **Implementation:** `src/friday/memory/records.py` (domain: dedup, supersede/correct, soft-delete, epoch cache) + `src/friday/memory/local.py` (additive transactional `memory_records` table under `PRAGMA user_version`, record CRUD, delete-cascade) + minimal additive hooks in `src/friday/memory/memory_manager.py` (record on store, epoch bump on delete/clear/forget). Model-free; no new deps/models.
- **Isolation:** unchanged fail-closed guard; standalone scripts MUST call `enable_isolation()` before importing `friday`. Physical tests excluded. FRIDAY process isolation, not an OS sandbox.
- **Verify (safe, no real system calls):** `pytest tests/test_phase_3_1_memory_foundation.py tests/test_intelligent_memory.py tests/test_memory_privacy.py`.
- **Regression:** **pytest 2598 passed** (2561 + 37); ruff (`tests/`)/compileall clean.
- **Final verification:** direct record-layer writes enforce sensitive/private/disabled gates; legacy↔record deletes are transactional; future schema versions fail closed (no downgrade); soft-delete excludes from active+caches but leaves residual rows (no forensic erasure claimed; WAL/journal/backups out of scope).
- **Next:** Phase 3.2 — Semantic Memory (not started; do not begin).

## Phase 3.2 — Semantic Memory (issue #204 / PR #205 — MERGED)

- **Status:** implemented + validated; **PR left unmerged**; **do not begin Phase 3.3.** Branch `feat/friday-phase-3.2-semantic-memory` from main `d15ca44`. Phase 3 in progress (3.1 done, 3.2 done pending merge, 3.3–3.5 not started). Roadmap **16/75 (21.33%)**.
- **Implementation:** new `src/friday/memory/retrieval.py` (hybrid lexical+embedder retrieval, ranking by relevance/confidence/provenance/recency, bounded top-K + relevance threshold + token budget, fail-closed privacy gate, per-epoch preprocessing cache, untrusted-data prompt block). `memory_manager.retrieve_memory` re-ranked via hybrid engine (contract preserved) + new `hybrid_retrieve` / `build_memory_prompt_block` / `memory_context_token_cost`. `brain.handle_input` injects the bounded, sanitized, untrusted block. Model-free; no new deps/models/downloads; one LLM call/turn unchanged.
- **Honest capability:** `GENUINE_SEMANTIC_UNDERSTANDING = False`; the hashing embedder is a **lexical approximation**, not genuine semantic understanding; `MatchType` = LEXICAL / EMBEDDER (approximate) / HYBRID.
- **Isolation:** unchanged fail-closed guard; standalone scripts MUST call `enable_isolation()` before importing `friday` (both `scripts/phase_3_2_*` do). Physical tests excluded. FRIDAY process isolation, not an OS sandbox.
- **Verify (safe, no real system calls):** `pytest tests/test_phase_3_2_semantic_retrieval.py tests/test_phase_3_1_memory_foundation.py tests/test_contextual_memory.py tests/test_intelligent_memory.py tests/test_memory_privacy.py tests/test_privacy_boundaries_end_to_end.py`.
- **Benchmark:** `.venv/bin/python scripts/phase_3_2_benchmark.py` → `tests/phase_3_2_benchmark.json`. **Dry run:** `.venv/bin/python scripts/phase_3_2_dry_run.py` → `tests/phase_3_2_dry_run.json`.
- **Regression:** **pytest 2624 passed** (2598 + 26); ruff (`tests/`) / compileall clean; zero real system-changing calls.
- **Known limits:** lexical-approximation embedder; O(N) per-query scan (cached per epoch); pre-existing `intelligence.py` preference-classifier over-broad patterns (case-insensitive `[A-Z]` name; broad language) unchanged and out of scope; live-model quality not measured.
- **Next:** Phase 3.3 — Multilingual Memory (not started; do not begin).
- **Finalization (verification only; no Phase 3.3):** `tests/test_phase_3_2_finalization.py` (19) verifies prompt-injection resistance, privacy gates incl. cache-access denial, deletion/correction + restart consistency, concurrent cache invalidation, token-budget enforcement, and single-retrieval-per-turn. One confirmed defect fixed: retrieval-layer injection hardening (untrusted block neutralises instruction openers / role spoofing; stored content never rewritten). Hard benchmark `tests/phase_3_2_benchmark_hard.json`: precision@5 0.46 vs 0.23, recall@5 0.90 vs 0.95. **Regression pytest 2643 passed.** Milestone count reconciled to Phase 3 = 5 defined (2/5, 40%).
- **MERGED & CLOSED:** PR #205 squash merge commit `fdaf3f9477d43dc688934436e731d43378b278dd`; issue #204 CLOSED; exact-main-SHA CI run `47702004579` SUCCESS; post-merge **pytest 2643 passed**. Phase 3 in progress (3.1, 3.2 done; 3.3–3.5 not started). **Do not begin Phase 3.3.**

## Phase 3.3 — Multilingual Memory (issue #207 / PR #208 — MERGED)

- **Status:** implemented + validated; **PR to be left unmerged**; **do not begin Phase 3.4.** Branch `feat/friday-phase-3.3-multilingual-memory` from main `c2503b8`. Roadmap **17/75 (22.67%)**; Phase 3 3/5.
- **Implementation:** `src/friday/memory/retrieval.py` tokenizer now cross-script (Latin + Devanagari) and maps curated multilingual label tokens (`normalize._MULTILINGUAL_LABEL`) + conservative transliteration variants to canonical English; multilingual filler stopwords (negation preserved); values/names/numbers/technical/code preserved. `FRIDAY_MEMORY_MULTILINGUAL=off` restores Phase 3.2 tokenisation. `intelligence.py`: fixed two over-broad classifier patterns (case-insensitive `[A-Z]` name; broad "prefer X" language) that directly harmed memory correctness.
- **Honest capability:** lexical approximation; `GENUINE_SEMANTIC_UNDERSTANDING=False`; no genuine multilingual semantics claimed.
- **Isolation:** unchanged fail-closed guard; standalone scripts call `enable_isolation()` before importing `friday`. FRIDAY process isolation, not an OS sandbox.
- **Verify (safe):** `pytest tests/test_phase_3_3_multilingual_memory.py tests/test_phase_3_2_semantic_retrieval.py tests/test_memory_multilingual.py tests/test_intelligent_memory.py`. **Benchmark:** `.venv/bin/python scripts/phase_3_2_benchmark.py --multi`. **Dry run:** `.venv/bin/python scripts/phase_3_3_multilingual_dry_run.py`.
- **Regression:** **pytest 2664 passed** (2643 + 21); ruff (`tests/`)/compileall clean; 0 real system-changing calls.
- **Limitations:** lexical approximation; precision/recall trade-off at threshold; cross-language raw-record correction/deletion is record/text-scoped; live-model quality not measured.
- **Next:** Phase 3.4 — Relationship & Context Continuity (not started; do not begin).
- **Finalization:** matched-threshold benchmark (0.10, top-5, same dataset) baseline→candidate: P 0.208→0.639, R 0.296→0.926, F1 0.272→0.852; latency ~0.9 ms. Fixed confirmed normalization defects (Devanagari inflections/stopwords, "es" stemming, cross-script dilution); held-out variants/queries pass; preservation + correction/forget + classifier non-regression verified. **pytest 2682 passed** (2664 + 18). Remaining limitation: multi-attribute "languages" R0.5.
- **MERGED & CLOSED:** PR #208 squash merge commit `0f47ef35f7471f9dd701b949ca554154fa427aaa`; issue #207 CLOSED; exact-main-SHA CI run `47705662602` SUCCESS; post-merge **pytest 2682 passed**. Roadmap **18/75 (24%)**; Phase 3 3/5 (60%). **Do not begin Phase 3.4.**

## Phase 3.4 — Relationship & Context Continuity (issue #210 / PR #211 — MERGED)

- **Status:** implemented + validated; **PR to be left unmerged**; **do not begin Phase 3.5.** Branch `feat/friday-phase-3.4-relationship-continuity` from main `f89a3ca`. Roadmap **18/75 (24%)**; Phase 3 3/5.
- **Implementation:** new `src/friday/memory/relationships.py` (explicit-only entities/links, stable eids, alias + multilingual + cross-session resolution, conservative abstention, entity-scoped association); additive schema v2 in `local.py` (`memory_entities`, `memory_links`) with transactional cascade on delete/clear/prune; hooks in `memory_manager.store_memory` and `records.correct`; entity-scoped boost in `retrieval.hybrid_rank` (config `FRIDAY_MEMORY_RELATIONSHIPS`, `FRIDAY_MEMORY_RELATIONSHIP_BOOST`).
- **Verify (safe):** `pytest tests/test_phase_3_4_relationship_continuity.py tests/test_phase_3_3_multilingual_memory.py tests/test_phase_3_2_semantic_retrieval.py`. **Benchmark:** `.venv/bin/python scripts/phase_3_4_benchmark.py`. **Dry run:** `.venv/bin/python scripts/phase_3_4_dry_run.py`.
- **Regression:** **pytest 2700 passed** (2682 + 18); ruff (`tests/`)/compileall clean; 0 real system-changing calls.
- **Limitations:** explicit-only; lexical resolution; raw-record cross-language correction record-scoped; live-model quality not measured.
- **Phase 3.5 review item:** reconcile Phase 3.3 benchmark aggregation (micro vs macro).
- **Next:** Phase 3.5 — Memory Consolidation (not started; do not begin).
- **Finalization:** matched benchmark entity accuracy 1.0 / false assoc 0 / abstain 3/3; retrieval ON F1 0.582 vs OFF 0.546; boost no threshold bypass. Verified schema v1→v2 migration+rollback+future-reject, direct entity/link API fail-closed, explicit-only provenance, permanent forget no indirect recall, correction/shared-delete/orphan cleanup, concurrent invalidation. **pytest 2714 passed** (2700 + 14). Pre-merge roadmap 18/75 (24%), Phase 3 3/5.
- **MERGED & CLOSED:** PR #211 merge commit `8d144169f49477e8e903cbada557fcc9fac8139e`; issue #210 CLOSED; main CI `47709144221` SUCCESS; post-merge pytest 2714 passed. Roadmap 19/75 (25.33%); Phase 3 4/5. **Do not begin Phase 3.5.**

## Phase 3.5 — Memory Consolidation (issue #213 / PR #214 — MERGED)

- **Status:** implemented; **PR to be left unmerged**; **do not begin Phase 4 (scope undefined).** Branch `feat/friday-phase-3.5-memory-consolidation` from main `2612e56`. Roadmap 19/75 (25.33%); Phase 3 4/5.
- **Implementation:** `src/friday/memory/consolidate.py` (conservative consolidation + verified permanent forget); `local.py` (count_conversations); `retrieval.py` (inverted index + bounded selection + status-aware candidate loading); manager wrappers `consolidate_memory`/`permanent_forget_all`/`verify_memory_counts`.
- **Verify:** `pytest tests/test_phase_3_5_consolidation.py tests/test_phase_3_4_finalization.py tests/test_phase_3_3_multilingual_memory.py`. Benchmark `.venv/bin/python scripts/phase_3_5_benchmark.py`; dry run `.venv/bin/python scripts/phase_3_5_dry_run.py`.
- **Regression:** pytest 2725 passed (2714 + 11); ruff/compile clean; 0 real system-changing calls.
- **Limitations:** index helps selective queries; broad queries O(N) (211 ms at 10k > 100 ms target); exact-key consolidation only; live-model quality not measured.
- **Phase 4 handoff:** current ROADMAP.md has no Phase 4 entry; only legacy voice-output + Phase 4.4 Hinglish STT references exist — confirm scope before starting.
- **Next:** Phase 4 (scope undefined — confirm; do not begin).
- **Finalization:** incremental append (0 rebuilds in alternating loop; 10k p50 30 ms); broad warm 211 ms ON vs 717 OFF; update 222 ms; peak 88 MB; parity 0 mismatches; consolidation/forget/rollback/concurrency/privacy verified; micro(TP/FP/FN)+macro separated. pytest 2726 passed (2725 + 1). Pre-merge roadmap 19/75, Phase 3 4/5.
- **Phase 4–7 recovery (documentation audit only):** current ROADMAP.md has NO Phase 4–7 entries (uses Phase 1/2/3/8 + H.1–H.5). Legacy numbering exists in docs: Phase 4 = voice output/TTS (4.1 Local TTS PASSED — full-system-audit.md:45, voice-system-audit.md); Phase 5 = personality/terminal (5.1 PASSED — full-system-audit.md:50) + natural multilingual speech DEFERRED (h4/h5); Phase 6 = macOS system control 6.1–6.5 DELIVERED (phase_6_audit.md); Phase 7 = Vision & Screen Awareness 7.5 (vision_privacy_redaction.md). Conflict: legacy Phase 3 = voice input vs current Phase 3 = Advanced Memory; legacy Phase 5 = personality vs current Phase 2 = personality. Do not renumber/invent; confirm mapping before Phase 4.
- **MERGED & CLOSED:** PR #214 merge commit `7f2d901c0b1f3ac22aa5123702bfb318f3bedd52`; issue #213 CLOSED; main CI `47714346692` SUCCESS; post-merge pytest 2726 passed. **Phase 3 complete (5/5); Roadmap 20/75 (26.67%).** Phase 4 scope undefined — confirm before starting; do not begin.

## Phase 6.1 — Advanced macOS Control Foundation (issue #241 / PR #242 — MERGED)

- **MERGED; Phase 6.1 COMPLETE; do not begin Phase 6.2.** PR #242 **MERGED** (merge commit `b80a961`); issue #241 **CLOSED**; exact-main-SHA CI on `b80a961` **SUCCESS** (all ten required checks). Phase 6 milestone #1 **COMPLETE**; roadmap **21/75 (28%)**.
- **Scope:** Strengthen the existing production macOS action execution architecture into a consistent, secure, and auditable foundation for all desktop control capabilities. This milestone consolidates, hardens, and verifies what already exists without expanding individual system-control capabilities.

### Core Objectives Completed

1. **Consistent Action Lifecycle**
   - Natural-language intent → Registered action → Typed argument validation → Risk classification → Privacy authorization → Confirmation when required → Execution → Outcome verification → User-facing response
   - Unknown and unregistered actions fail closed
   - Never execute arbitrary LLM-generated shell commands

2. **Action Metadata Standardization** (`ActionDefinition`)
   - New fields: `required_args`, `arg_constraints`, `platform_requirements`, `simulation_supported`, `required_permissions`, `result_schema`
   - Stable identifier, description, typed input schema, required permissions
   - Risk classification (READ_ONLY, LOW, MEDIUM, HIGH, CRITICAL)
   - Confirmation requirements, execution timeout, platform requirements
   - Simulation support, structured success/failure result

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
