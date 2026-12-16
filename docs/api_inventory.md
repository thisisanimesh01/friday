# FRIDAY API inventory

Phase 8.7.7 reviewed the configuration loader, examples, adapter call sites and
local key presence. A present name means the project has a nonempty setting.
The audit made no live calls and checked no account billing settings. Feature
flags and credential values are outside this inventory.

| Provider | Variable | Configured | Capability | Previous routing | Phase 8.7.7 routing | Free-plan status | Integration |
|---|---|---|---|---|---|---|---|
| Tavily | `TAVILY_API_KEY` | Yes | General current research and topical news | Reviewed general and news search | Same endpoint, better topical routing and evidence. Breaking news fallback. | Researcher 1,000 credits/month, local cap 900 | Active |
| NewsAPI.org | `NEWS_API_KEY` | Yes | Headlines and indexed articles | Retired news adapter | Production disabled | Developer only, 100/day and 24-hour delay | Disconnected |
| NewsData.io | `INDIAN_NEWS_API` | Yes | General, Indian, regional, technology, sports news | Retired news adapter | Dedicated news adapter (plugin:news), 12-hour delayed feed. Supervised activation required via `--enable-newsdata`. Conservative 180 daily credits. | Free 200 credits/day with 12-hour delay, account tier unverified | Prepared, disabled pending approval |
| OpenWeather | `WEATHER_API_KEY` | Yes | Current conditions and forecasts | Unused direct client with default-city inference | Direct client disabled. Open-Meteo preferred. | Free endpoint options exist, account and billing unverified | Retired in FRIDAY |
| Open-Meteo | None | Keyless | Weather | Current weather for supported cities | Current conditions, relative humidity and same-day forecast | Noncommercial free endpoint with limits | Active |
| Frankfurter | None | Keyless | Dated reference rates | Reviewed currency lookup | Same, including direct "exchange rate from" routing | Free public service, usage may be throttled | Active |
| Crossref | None | Keyless | Bibliographic metadata | Reviewed papers lookup | Same | Public access with rate limits | Active |
| Groq | `GROQ_API` | Yes | Conversation and STT | Existing model and voice authorization | Same | Model-specific free limits, account tier unverified | Active route |
| Gemini | `GEMINI_API` | Yes | Model inference | Existing model selection and consent | Same | Free limits vary by model and project | Active route |
| DeepSeek | `DEEPSEEK_API` | Yes | Explicit chat provider | Explicit model selection | Same, no automatic activation | Metered, zero-cost entitlement unverified | Conditional |
| Sarvam | `SARVAM_API_KEY` | Yes | Speech synthesis | Existing voice opt-in | Same | Signup credits and metered usage, balance unverified | Active route |
| GitHub | `GITHUB_TOKEN` | Yes | Scoped repository and account operations | Existing GitHub tools | Same, separate from direct GitHub navigation | Standard REST rate limits and token scopes | Separate integration |
| Telegram | `BOT`, `CHAT_ID` | Yes | Messages and reminders | Separate legacy action | Same, outside public research | Standard bot limits, paid broadcasts separate | Separate integration |
| OpenCage | `MAP` | Yes | Geocoding and distance | Legacy maps action | Same, no personal-location inference for weather | Trial limits, no account confirmation | Separate integration |
| Supabase | `SUPABASE_URL`, `SUPABASE_KEY` | Yes | Cloud persistence | Separate memory sync module | Same, never an evidence provider | Free project quotas, project tier unverified | Separate integration |
| Ollama | `OLLAMA_BASE_URL` optional | Default local | Local inference | Existing model selection | Same | Local inference | Active route |
| Brave Search / DuckDuckGo | Legacy credentials or keyless | Brave key absent | Automated web search | Retired | Retired | Outside scope | Disabled |
| Brave Browser / YouTube | None for these routes | Existing browser/media adapters | Direct navigation and media | Existing desktop authorization | Same, with navigation failure reported | Separate browser and media policies | No search API |

## API surfaces and privacy

- Tavily uses a scoped bearer token at `POST https://api.tavily.com/search`.
  One basic lookup reserves one credit. The query must be an approved public
  topic. Source pages are never visited automatically. [Search API](https://docs.tavily.com/documentation/api-reference/endpoint/search) · [Pricing](https://www.tavily.com/pricing)
- NewsAPI.org historically used `GET /v2/top-headlines` and `GET /v2/everything`
  at `newsapi.org`. A key can be passed through the `X-Api-Key` header.
  Its Developer plan excludes production, including internal production.
  [Authentication](https://newsapi.org/docs/authentication) · [Pricing](https://newsapi.org/pricing)
- NewsData.io uses `GET https://newsdata.io/api/2/news` with `apikey` query parameter.
  The free tier supplies delayed descriptions (12-hour delay) rather than full article text.
  Activation requires supervised account verification and destination approval via `--enable-newsdata`.
  Conservative quota of 180 daily credits enforced via persistent SQLite ledger.
  Routes: general headlines, Indian news, regional news, technology news, sports news.
  Breaking news requests route to Tavily. [News API](https://newsdata.io/documentation/news-api) · [Plan detail](https://newsdata.io/blog/pricing-plan-in-newsdata-io/)
- OpenWeather's legacy endpoint was `GET https://api.openweathermap.org/data/2.5/weather`
  with `appid`. Open-Meteo provides the approved keyless
  `GET https://api.open-meteo.com/v1/forecast` interface. FRIDAY uses public
  city coordinates from its existing list. Forecasts and modeled current
  conditions are different products. Structured fields reduce parsing and
  eliminate browser visits and Tavily calls for supported requests.
  [OpenWeather pricing](https://openweathermap.org/price) · [Open-Meteo API](https://open-meteo.com/en/docs) · [Open-Meteo pricing](https://open-meteo.com/en/pricing)
- Frankfurter uses `GET https://api.frankfurter.dev/v1/latest`.
  Crossref uses `GET https://api.crossref.org/works`. No authentication is
  required here. Reference-rate dates and bibliographic dates retain their
  meanings. FRIDAY sends currency codes or public academic keywords.
  [Frankfurter](https://frankfurter.dev/) · [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/)
- Groq uses bearer auth at `api.groq.com/openai/v1` for chat and audio
  transcriptions. Gemini uses `x-goog-api-key` at
  `generativelanguage.googleapis.com/v1beta`. DeepSeek uses bearer auth at
  `api.deepseek.com/v1/chat/completions`. Sarvam uses an API subscription key
  at `api.sarvam.ai/text-to-speech`. These rules change neither model
  selection nor cloud or voice consent. [Groq limits](https://console.groq.com/docs/rate-limits) · [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) · [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/) · [Sarvam pricing](https://docs.sarvam.ai/api/getting-started/pricing)
- GitHub REST uses a scoped token at `api.github.com`. Telegram Bot API uses
  a bot token scoped to `api.telegram.org`. OpenCage uses a key at
  `api.opencagedata.com/geocode/v1/json`. Supabase uses the configured
  project endpoint with project authentication. None receives public
  research queries through this release. These routes may involve private
  account data, messages, locations or memory and retain separate consent.
  [GitHub limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) · [Telegram Bot API](https://core.telegram.org/bots/api) · [OpenCage pricing](https://opencagedata.com/pricing) · [Supabase pricing](https://supabase.com/pricing)

Provider-side account limits remain the billing authority. No paid plans,
new destinations, credential scopes or automatic fallbacks were added.
