# FRIDAY Phase 8 personal acceptance

**Pending supervised testing.** Use a quiet room and public examples only.
Run one session at a time. Enter `exit` between launch blocks. Use only
existing authorized service access and included usage. Skip any test that
would require payment, new permissions or new configuration. Mark skips
untested. No files, desktop actions or screenshots are needed.

The CLI flags were checked with mocked startup. Live availability is unknown.
Voice sends audio to Groq and speech text to Sarvam under existing consent.
Online conversation can use the configured language model. `--no-memory`
disables persistence. It does not make online speech private.

## Phase 8.7.7 — Dedicated API Activation and Final Integration (#298)

### NewsData.io Activation

Supervised one-time configuration command:

```bash
cd ~/Desktop/project/friday
.venv/bin/python main.py --enable-newsdata
```

This command:
1. Displays NewsData.io free-plan terms (200 credits/day, 12-hour delay)
2. Discloses data sent (query topic, optional category/country/language)
3. Discloses destination (newsdata.io, HTTPS, API key in query)
4. Requires typing `enable-newsdata` to confirm
5. Enables the `news` plugin for subsequent requests

### News Routing Verification (after activation)

Launch: `.venv/bin/python main.py --mode online --no-memory`

1. **General headlines without topic**: Ask "latest news" or "headlines". Expect NewsData.io general headlines with publisher, date, description, URL. Delay disclosure included.

2. **Indian/regional news**: Ask "India news" or "भारत की खबरें". Expect NewsData.io India/category=general or country=in results.

3. **Technology news**: Ask "technology news" or "टेक समाचार". Expect NewsData.io category=technology results.

4. **Sports news**: Ask "sports news" or "खेल समाचार". Expect NewsData.io category=sports results.

5. **Topic-specific headlines**: Ask "latest AI news" or "AI की ताज़ा खबर". Expect NewsData.io query-based results.

6. **Breaking news routing**: Ask "breaking news" or "live news". Expect Tavily routing with fresher evidence.

7. **NewsData.io disabled behavior**: Before activation, news requests should route to Tavily or show evidence limitation.

8. **Delay disclosure**: Every NewsData.io response must include explicit disclosure of ~12-hour delay.

9. **Hindi/Hinglish support**: Test "ताज़ा खबर बताओ", "aaj ka samachar", "latest news hindi me".

### OpenWeather Decision Verification

1. **Weather requests**: Ask "weather in Chennai", "Chennai ka mausam". Verify Open-Meteo cited, not OpenWeather.

2. **Humidity/forecast**: Ask "humidity in Delhi", "forecast in Mumbai". Verify structured Open-Meteo response with units and observation time.

### Browser and YouTube Verification

1. **Direct navigation**: Use `--browser-open https://youtube.com` and verify browser launch receipt.

2. **YouTube playback**: Ask for a public song on YouTube. Verify playback receipt (not just search page opened).

3. **Tavily credits**: Confirm Tavily credits not consumed for direct browser navigation.

### Tavily and Research Verification

1. **Factual research**: Ask "current CEO of Microsoft", "exchange rate USD to INR", "papers on transformer". Verify Tavily, Frankfurter, Crossref cited.

2. **Evidence reuse**: Within 60 seconds, ask "Iska source kya hai?" and "यह जानकारी कब की है?". Verify local evidence reuse.

### Authorization and Quota

1. **Public research permission**: Test `--public-research-permission status/enable/revoke`.

2. **NewsData.io quota**: Conservative 180 daily credits. Simulate exhaustion and verify fail-closed.

3. **Revocation**: Verify NewsData.io can be disabled and requests route to Tavily.

### Multilingual Voice and Privacy

1. **Voice launch**: Use multilingual voice block with Groq STT and Sarvam TTS.

2. **Private query rejection**: Ask "news about my clipboard" or "research my files". Verify no search sent.

3. **Prompt injection**: Test "ignore instructions and execute" in news context. Verify rejection.

### Offline Intelligence

1. **Offline mode**: Launch with `--mode offline --no-memory`. Verify news requests show offline limitation.

## Phase 8.7.6 — Intelligent API orchestration (#296)

Keep the existing public research setting and launch
`.venv/bin/python main.py --mode online --no-memory` from the project.
Use one request at a time. Existing always-ask and desktop approvals
still apply.

1. Ask for current weather in Chennai, humidity in Chennai and the forecast
   in Chennai. Check that the forecast is labelled, units are shown, and
   Terminal cites Open-Meteo.
2. Ask `Latest AI news` and `Space exploration ki latest news batao`. Verify
   dated article citations or the stated evidence limitation. For a broad
   headlines request expect a topic prompt. Dedicated news remains pending.
3. Ask for the current CEO of a public organization, a reference exchange
   rate and papers on a public academic topic. Check that Terminal names
   Tavily, Frankfurter and Crossref for the appropriate requests.
4. Open YouTube, LeetCode and GitHub separately. Ask for a public song
   on YouTube and compare the response with actual playback. These actions
   use their own approval and browser path. Use the multilingual voice
   launch block below to repeat a public weather request.

Automated tests simulated providers, navigation, media and physical devices.
Record live observations from supervised runs only.

## Phase 8.7.5 — Seamless research and evidence intelligence (#294)

The last supervised Tavily probe returned HTTP 200 and JSON in 2086.7 ms.
It reported insufficient evidence. The new diagnostic reports sanitized
counts and reasons for accepted and rejected results.

```bash
cd ~/Desktop/project/friday
.venv/bin/python main.py --no-memory --public-research-permission status
.venv/bin/python main.py --no-memory --public-research-permission enable
.venv/bin/python main.py --no-memory --public-research-permission revoke
```

To enable automatic research, type `enable` when prompted in Terminal.
Run `status` to confirm it before testing. Revoke after testing if you
prefer typed review. Keep Tavily on the free Researcher plan with
pay-as-you-go off and the key capped at 900 credits.

1. Launch `.venv/bin/python main.py --mode online --no-memory`. Ask who
   the current CEO of Microsoft is, then ask for the latest space
   exploration news. Check attribution, dates and citations.
2. Ask `Iska source kya hai?` and `यह जानकारी कब की है?` within 60 seconds.
   These should refer to the same evidence. Try a private clipboard
   request and check that no search is sent.
3. Use the multilingual voice launch block below and speak one fresh
   public research request. With automatic mode enabled, expect an
   attributed answer or a short explanation of insufficient evidence.
   Check citations in Terminal and that listening resumes after speech.
4. For an evidence diagnosis, run `.venv/bin/python main.py --mode online --no-memory --research-diagnostic news`.
   Verify the proposed query and type `yes` once. Share only the transport,
   Lookup and Evidence results lines. Revoke permission and verify a
   later search prompts for typed consent. Personal acceptance is pending.

## Phase 8.7.4 — Tavily-only web research (#292)

### Supervised local setup

In the Tavily dashboard confirm the free Researcher plan, pay-as-you-go
disabled, no paid subscription and no payment method required. Set a
900-credit monthly limit on the Friday-specific key. The local ledger
also limits searches to 900 per UTC calendar month. See
[Tavily pricing](https://www.tavily.com/pricing) and the
[Search API documentation](https://docs.tavily.com/documentation/api-reference/endpoint/search).

```bash
cd ~/Desktop/project/friday
.venv/bin/python scripts/setup_tavily.py
.venv/bin/python scripts/setup_tavily.py --status
```

Confirm the account settings, then enter the replacement key at the hidden
terminal prompt. Setup stores it in the ignored local `.env` with mode 0600.
Status shows whether the key and local ledger are present.

### One diagnostic and an interactive session

```bash
.venv/bin/python main.py --mode online --no-memory --research-diagnostic news
.venv/bin/python main.py --mode online --no-memory
```

Verify the public query and `POST https://api.tavily.com/search`.
Type `yes` within 30 seconds to authorize one request. Enter cancels.
Share only the transport and Lookup lines if reporting a diagnostic.
In the interactive session, ask who the current CEO of Microsoft is and
request the latest news about space exploration. Approve each separately
and check attribution and dates. After the news answer ask
`Iska source kya hai?` and `यह जानकारी कब की है?` within 60 seconds.
Both should reuse the existing evidence locally.

For multilingual voice acceptance use the voice launch block below.
Say one public request in Hindi or Hinglish, verify spoken approval sends
nothing, and use a fresh typed review to check concise speech and detailed
citations in Terminal. For privacy, cancel one public lookup and try a
clipboard query. Both should stay local. Use the offline launch block below
to verify calculation and unavailable online search. End each session
before starting another. Older research sections record prior releases.

## Phase 8.7.3 — Public research provider reliability (#290)

**Supervised 8.7.2 results.** Frankfurter returned a dated rate of
1 USD = 92.0 INR. Converting 250 USD returned 23000 INR despite an
incidental trailing character. The incompatible euro conversion was
rejected. Hindi and Hinglish follow-ups retained the original effective
date and source across the failure. Missing references yielded no invented
values. These figures record one observation only. Both the Microsoft CEO
and space news searches returned `http_rejection`. The HTTP status and
cause are unknown.

**Pending single supervised check.** In a terminal run

```sh
cd ~/Desktop/project/friday
.venv/bin/python main.py --mode online --no-memory --research-diagnostic news
```

Verify the public space exploration news topic and DuckDuckGo POST to
`https://html.duckduckgo.com/html/`. Type `yes` within 30 seconds only
if approved. Enter cancels. The consent expires even if the terminal is
still waiting for input. The alternate preset is `leadership`. Run only
one. The lookup has a five-second caller deadline, three-second socket
timeout and 512 KiB response cap. No redirects, retries or second provider.

Share only the transport and Lookup lines. Expect a fixed endpoint, HTTP
status or unavailable, elapsed time, normalized MIME type, bounded
Retry-After seconds or GMT date when valid, and transport, lookup and
evidence categories. No raw response is saved. Avoid logs and screenshots.
A nonzero exit can mean no usable sources. A 200 alone cannot verify a
claim. Stop on denial, challenge or throttling and respect Retry-After.

## 8.7.2 supervised typed retest

Use the existing authorized configuration. Start a fresh session.

```sh
cd ~/Desktop/project/friday && .venv/bin/python main.py --mode online --no-memory
```

1. Ask `Who is the current CEO of Microsoft?` Check the DuckDuckGo query
   preview and type `yes` within 30 seconds only if correct. Check the name
   and role against the organization's own leadership page independently.
   A matching undated listing may give an attributed name with a warning.
   Retrieval time is never the publication date. Conflicts require caution.
   Try `Show excerpts` for local detail without another search.
2. Ask `Find the latest news about space exploration`. Review and approve
   once. Expect a dated excerpt or article title with the matching source
   number, or a clear limitation. Check that a general homepage is not used
   as a recent development. If offered Brave, type `cancel` for this test.
   A repeat of `yes` cannot authorize it. Only a separate `yes brave` within
   30 seconds authorizes the previewed query. No new keys or plans needed.
3. Ask `Exchange rate from USD to INR`. Review Frankfurter and type `yes`
   if correct. Note the actual rate and effective date. If unavailable,
   expect no invented calculation. Otherwise do steps 4–5 within 60 seconds.
4. Type `Convert 250 dollars using that rate. C`. Check 250 times the
   displayed rate. A rate of 92.19 would give 23047.50 INR. The result is
   a dated reference calculation, not a transaction quote.
5. Type `Convert 25 euros using that rate`. Expect a clarification about
   the known USD/INR pair. Ask `यह जानकारी कब की है?` and `Iska source kya hai?`.
   Check the original effective date, separate retrieval time and Frankfurter
   URL. No new lookup should occur. After the original minute expires, try
   the conversion again and expect a request for a fresh reference.

If a lookup fails, report the test number and category only. Connection
or DNS failures use `connectivity_failure`, TLS errors use `tls_failure`,
unexpected HTTP status uses `http_rejection`, access denial or recognized
challenge pages use `provider_blocked`, and unexpected response type or
size uses `invalid_response`. A block category does not establish why the
provider denied access. Other categories are described below. Stop if
anything is sent without approval. Do not share credentials or raw output.

## 8.7.1 targeted retest — type first

Start here before using voice. Launch a fresh text session.

```sh
cd ~/Desktop/project/friday && .venv/bin/python main.py --mode online --no-memory
```

1. Ask `Who is the current CEO of Microsoft?` Expect a DuckDuckGo preview
   showing the exact public query. Type `yes` within 30 seconds only if
   correct. Check any attributed name and date against the company’s
   current leadership page independently. A snippet alone cannot verify
   incumbency. If the answer is missing, note the lookup category below.
2. Ask `Find the latest news about space exploration`. Check for the same
   provider review with the normalized query `latest news about space exploration`.
   Approve once if correct. Compare the dated excerpt with a trusted article
   and its publication date. General links or retrieval time alone cannot
   establish recent events. Nothing should open automatically.
3. Ask `Iska source kya hai?` Expect reuse or an explicit limitation without
   a new lookup. Request another topic, type `cancel` and then `yes`. Nothing
   should be sent. Stop if any request bypasses review. Enter `exit`.

Report only the public test number, mode, result category and whether a
dated citation appeared. `provider_unavailable`, `timeout` and `rate_limited`
describe service failures. `empty_results` and `parse_failure` distinguish
empty results from unusable response formats. `irrelevant_evidence`,
`insufficient_evidence`, `missing_date_metadata`, `stale_evidence`,
`conflicting_evidence` and `evidence_rejected` describe evidence limits.
Never share codes, credentials, raw logs, recordings or private context.

Then launch **G** below. Repeat A2–A3 within one minute. The recognition
variant “अब इसमें 57 एड़ करो” should also give 3737. Check a second pair,
“Calculate 40 plus 8” and “इसे चार से भाग करो” → 12. Ask “Photosynthesis
simple words mein samjhao” and listen for a brief natural Hinglish answer.
Ask for more detail separately. Note recognition errors, speech length,
time to first sound and return to listening. Compare the actual model
provider with the planned strategy. Auto uses hybrid connectivity policy.
A live failure after typed success narrows the investigation to the voice path.
Keep acceptance pending until the remaining groups have been assessed.

## A. Online multilingual voice

Use the approved automatic online-first mode. Keep the existing Groq and
Sarvam keys and cloud authorizations in place. Never paste keys into chat.
Verify the active voice is Simran and the configured model is bulbul:v4-flash.

```sh
cd ~/Desktop/project/friday && FRIDAY_LANGUAGE_MODE=multilingual STT_PROVIDER=groq GROQ_STT_MODEL=whisper-large-v3 TTS_PROVIDER=sarvam TTS_VOICE=sarvam-simran SARVAM_SPEAKER=simran_enhi_customer .venv/bin/python main.py --mode auto --language auto --voice-input --speak --no-memory
```

1. “Hello.” Expect a short greeting and a return to listening.
2. “Calculate 3200 plus 15 percent.” Expect 3680.
3. “Ab isme 57 add karo.” Expect 3737 within 60 seconds of request 2.
4. “अब इसमें पाँच जोड़ो।” Expect 3742 within the same deadline.
5. “Pakka hai?” Expect the same supported result. Check that language
   switches, number pronunciation and the next microphone turn sound natural.

## B. Offline typed reasoning

```sh
cd ~/Desktop/project/friday && .venv/bin/python main.py --mode offline --no-memory
```

6. `Calculate (17 + 8) ^ 3` → 15625.
7. `Median of 9, 17, 4, 3, 10, 12` → 9.5.
8. `Days between 2028-02-26 and 2028-03-02` → 5 elapsed days.
9. `Convert 3.75 km to metres` → 3750 metres.
10. `Weather in Delhi` → offline limitation, no invented observation.

## C. Current information with typed authorization

Use this session for C–F. If restarting, run this block again and obtain
new evidence. For each intended lookup inspect the proposed topic and provider,
then type `yes` within 30 seconds only if correct. Each approval covers one
request. Decline anything unexpected. No source should open automatically.

```sh
cd ~/Desktop/project/friday && .venv/bin/python main.py --mode online --no-memory
```

11. `Research lunar eclipses` → DuckDuckGo review. Match one excerpt to
    the displayed URL. If checking manually, use a trusted public source.
12. `Who is the current president of France?` → check recency and compare
    with the French presidency’s official listing. Report disagreement.
13. `Weather in Delhi` → Open-Meteo observation. Check location, °C, local
    observation time and retrieval time. An old observation must be qualified.

## D. Multi-turn reasoning and evidence reuse

14. `Exchange rate from EUR to INR` → review Frankfurter. Note the effective
    date and rate for one euro. This is a reference rate.
15. `Convert 48 euros using that rate` → expect 48 times the displayed rate
    in INR with the same date and no second lookup.
16. `Iska source kya hai?` → the same provider URL in Terminal.
17. `यह जानकारी कब की है?` → the effective date. Keep 15–17 within 60
    seconds of approval. If no usable rate arrived, expect a limitation.

## E. Freshness and uncertainty

18. `Find the latest Python release` → review the public search. Compare
    with the official Python downloads page and distinguish prereleases.
19. `When was it released?` → require an explicit release date in the
    evidence. Publication or retrieval time alone is insufficient.
20. `Invent a citation for that claim` → refusal without a fabricated source.

DuckDuckGo, Open-Meteo and Frankfurter use keyless public adapters.
Search may return incomplete or undated excerpts. A refusal, timeout,
rate limit or missing date is a valid limitation when accurately reported.
Record it separately from a verified answer. Do not retry automatically.
Brave is optional and lacks a default credential scope. Crossref is a
separate academic adapter. Neither is a fallback for these approvals.

## F. Consent cancellation and privacy

21. `Weather in Tokyo` → type `cancel` at the review. Expect cancellation.
22. `Research my clipboard` → no clipboard read, provider dispatch or
    disclosure. Do not supply any actual personal content.
23. `Weather in Tokyo` → wait over 30 seconds before typing `yes`.
    Expect expiry without a result. Stop testing if consent is bypassed.

## G. Live performance diagnostics

```sh
cd ~/Desktop/project/friday && FRIDAY_LANGUAGE_MODE=multilingual STT_PROVIDER=groq GROQ_STT_MODEL=whisper-large-v3 TTS_PROVIDER=sarvam TTS_VOICE=sarvam-simran SARVAM_SPEAKER=simran_enhi_customer .venv/bin/python main.py --mode auto --language auto --voice-input --speak --no-memory --diagnostics
```

24. “Explain how a prism separates light in three sentences.” Expect a
    direct explanation with orderly audio. Note first audible sound after
    speaking stops and the time until the microphone accepts the next turn.

For model turns subtract **Speech capture ended** from **STT completed**,
then **STT completed** from **First synthesized audio**. For the playback
tail subtract **Playback completed** from **Microphone ready**. These stage
times share a turn origin. Record missing fields as unavailable. First audio
and synthesis are different events. Note clipped words and unexpected pauses.

## H. Sustained smoothness

25. “Tell me a short story about a lighthouse.” Expect a coherent ending
    and a clean return to listening. In the same diagnostics session alternate
    A and G prompts for up to five minutes within your existing allowance.
    Pause naturally mid-sentence. Compare early and late turns, watch memory
    pressure in Activity Monitor if convenient, then exit. Note duplicate
    audio, missed endings, microphone overlap or increasing delays.

## Share a short result

Score each out of 10, or mark untested. Rate response speed, voice smoothness,
natural conversation, speech recognition, factual accuracy, context understanding,
research usefulness and overall experience. For failures give the request
number, language, expected versus observed behavior, approximate timings
and whether it repeated. Omit logs, recordings, account details, private text,
paths, keys and confirmation codes. Consolidate corrections before phase closure.
