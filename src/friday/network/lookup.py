"""Turn-local presentation and single-request review for existing registry readers."""

from __future__ import annotations

import math
import os
import re
import time
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timezone
from queue import Empty, Queue
from threading import BoundedSemaphore, Thread
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from friday import runtime_mode
from friday.cognition.verification import EvidenceState as State
from friday.macos.redaction import SensitiveDataRedactor
from friday.network.assessment import assess, category, relevant
from friday.network.gateway import SearchTrace, lookup_deadline, reviewed_search_query, search_trace
from friday.network.realtime import CITY_COORDINATES, rate_endpoint, weather_endpoint
from friday.security.privacy_guard import references_protected_location

_LIMIT = 5.0
_SLOTS = BoundedSemaphore(2)
_REDACTOR = SensitiveDataRedactor()
_PRIVATE = re.compile(
    r"\b(?:my|mine|me|our|private|personal|screen(?:shot)?s?|clipboard|desktop|memory|contacts?|"
    r"files?|documents?|emails?|password|address|location|token|secret|key|credentials?|account|"
    r"phone|passport|identifier|id|ssn|aadhaar|medical|patient|bank|salary|invoice|address|notes?|chats?|messages?|mera|mere|meri|ignore|execute|upload|send|open|"
    r"delete|transfer|localhost|https?|www|that|it|this|them|him|her)\b|"
    r"मेरा|मेरे|मेरी|निजी|पासवर्ड|फ़ाइल|स्क्रीन|भेजो|खोलो|\d{5}|\d+[ -]+\d+"
)
_CITY = re.compile(r"(?:(?:what is|what's) (?:the )?)?(?:current )?(?:weather|temperature) (?:in|of) ([a-z ]+)")
_LOCAL_CITY = re.compile(r"(?:आज |aaj )?(.+?) (?:का मौसम|ka mausam)(?: कैसा है| kaisa hai)?")
_PAIR = re.compile(r"(?:(?:what is|what's) (?:the )?)?(?:exchange rate (?:from |for )?|convert )([a-z]{3}) (?:to|into|in) ([a-z]{3})")
CURRENCY_CODES = frozenset("usd inr eur gbp jpy cad aud chf cny".split())


@dataclass(frozen=True)
class Review:
    provider: str
    topic: str = field(repr=False)
    hindi: bool = False
    detail: str = "current"
    amount: str | None = field(default=None, repr=False)

    @property
    def confirmation(self):
        return "yes"


@dataclass(frozen=True)
class Source:
    url: str
    excerpt: str
    title: str | None = None
    published: str | None = None
    publisher: str | None = None
    origin: str | None = None
    effective: str | None = None
    claim: str | None = None
    assessment: State = State.UNVERIFIED
    limitation: str = ""
    comparison: tuple | None = field(default=None, repr=False)
    primary: bool = False
    listed_name: str | None = None
    rate_pair: tuple[str, str, str] | None = None


@dataclass(frozen=True)
class Report:
    provider: str
    status: str
    retrieved: str | None = None
    sources: tuple[Source, ...] = field(default=(), repr=False)
    limitation: str = ""
    assessment: State = State.UNAVAILABLE
    duplicates: int = 0
    excluded: int = 0
    reason: str = ""
    transport: str = ""
    evidence_diagnostic: str = ""


def available(mode):
    simulated = os.getenv("FRIDAY_DRY_RUN", "").strip().lower() in {"1", "true", "yes", "on"}
    return not simulated and mode in {"online", "hybrid"} and runtime_mode.external_network_available()


def review(query, hindi):
    query = " ".join(query.casefold().rstrip("?.!।").split()).replace("what's ", "what is ", 1)
    # Never send the amount of a conversion, even when the user supplies it.
    local_amount = None
    if amount := re.fullmatch(r"convert [0-9]{1,12}(?:[.][0-9]+)? ([a-z]{3}) (?:to|into) ([a-z]{3})", query):
        local_amount = query.split()[1]
        query = f"exchange rate from {amount[1]} to {amount[2]}"
    if not re.fullmatch(r"[a-z0-9\u0900-\u097f -]{2,100}", query) or _PRIVATE.search(query):
        return None
    if references_protected_location(query) or _REDACTOR.redact_text(query).total_entities_redacted:
        return None
    if query.startswith("papers on "):
        subject = query.removeprefix("papers on ").strip()
        return Review("Crossref", subject, hindi) if len(subject) >= 2 and any(c.isalpha() for c in subject) else None
    if pair := _PAIR.fullmatch(query):
        if set(pair.groups()) <= CURRENCY_CODES and pair[1] != pair[2]:
            return Review("Frankfurter", f"{pair[1]} to {pair[2]}", hindi, amount=local_amount)
        return None
    if detail := re.fullmatch(r"(?:weather )?(?:current\s+)?(forecast|humidity) (?:in|for|of) ([a-z ]+)", query):
        return Review("Open-Meteo", detail[2], hindi, detail[1]) if detail[2] in CITY_COORDINATES else None
    if re.match(r"^(?:weather forecast|forecast|humidity)\b", query):
        return None
    if city := _CITY.fullmatch(query) or _LOCAL_CITY.fullmatch(query):
        name = {"दिल्ली": "delhi", "मुंबई": "mumbai", "लंदन": "london"}.get(city[1], city[1])
        return Review("Open-Meteo", name, hindi) if name in CITY_COORDINATES else None
    # News queries - route to NewsData.io only when enabled; otherwise fall through to Tavily
    if (query.startswith(("latest news", "news about", "headlines", "samachar", "khabar", "taaza khabar", "breaking news", "live news"))
            or re.search(r"\b(?:latest|today'?s|recent|breaking|live)\s+(?:[\w-]+\s+){0,3}news\b", query)):
        from friday.network.newsapi import NewsAPIAdapter
        from friday.network.newsdata import get_newsdata_provider

        if re.search(r"\b(?:breaking|live) news\b", query):
            return Review("Tavily", query, hindi)
        newsdata = get_newsdata_provider().enabled
        if newsdata or NewsAPIAdapter().enabled:
            # Extract topic from query
            topic = re.sub(r"^(?:tell me (?:the )?|show me (?:the )?|give me (?:the )?)?(?:latest\s+|today'?s\s+|recent\s+|breaking\s+|live\s+)?(?:news\s+(?:about\s+)?|headlines\s+(?:about\s+)?|samachar\s+|khabar\s+|taaza\s+khabar\s+)?", "", query).strip()
            topic = re.sub(r"\bnews$", "", topic).strip()
            if not topic:
                topic = "general"
            return Review("NewsData.io" if newsdata else "NewsAPI", topic, hindi)
    if query.startswith(("convert ", "exchange rate ", "calculate ")) or not any(ch.isalpha() for ch in query):
        return None
    if query.endswith((" of", " about", " in", " on", " for")) or query in {"latest", "news", "today"}:
        return None
    return Review("Tavily", query, hindi)


def automatic_allowed(plan, original):
    """Only a fresh public request from the current interactive turn may be sent."""
    from friday.network.research_permission import AUTOMATIC, mode

    if plan.provider not in {"Tavily", "Crossref", "Open-Meteo", "Frankfurter", "NewsData.io"}:
        return False
    normalized = re.sub(r"^(?:please )?(?:(?:show|tell|give) me )", "", original.casefold().strip(), count=1)
    if (re.match(r"^(?:please )?what about\b", normalized)
            or re.search(r"\b(?:as above|previous|earlier|same|again|screenshot|desktop|clipboard|this|that|it|them)\b", normalized)
            or re.search(r"\b(?:and|then) (?:open|run|send|turn|disable|enable|read|delete|search)\b", normalized)
            or references_protected_location(original) or _REDACTOR.redact_text(original).total_entities_redacted
            or _PRIVATE.search(normalized)):
        return False
    return mode() == AUTOMATIC


def _clean_text(text):
    # Tavily excerpts can contain paragraph breaks, tabs and Markdown emphasis.
    if any(not (c.isprintable() or c in "\r\n\t") for c in text):
        return ""
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", " ".join(text.split()))
    return text


def _citation_url(url):
    if not url.isascii() or len(url) > 768 or any(not c.isprintable() for c in url):
        return ""
    base, mark, tracking = url.partition("?")
    if mark:
        pairs = tracking.split("&")
        if len(pairs) > 8 or not all(re.fullmatch(
            r"utm_(?:source|medium|campaign|content|term|id)=[A-Za-z0-9_.~-]{1,48}", pair
        ) for pair in pairs):
            return ""
    return base


def _source(item, rejected=None):
    def reject(reason):
        if rejected is not None:
            rejected[reason] += 1
        return None

    title, url, excerpt = (item.get(key) for key in ("title", "url", "snippet"))
    if not all(isinstance(value, str) for value in (title, url, excerpt)):
        return reject("invalid_fields")
    if len(title) > 512 or len(excerpt) > 4096:
        return reject("invalid_fields")
    title, excerpt = _clean_text(title), _clean_text(excerpt)
    url = _citation_url(url)
    if not url:
        return reject("unsafe_citation")
    if not title or not excerpt:
        return reject("invalid_fields")
    if title == url or ".." in url or "//" in url[8:]:
        return reject("unsafe_citation")
    if len(url) > 300 or not re.fullmatch(r"https://(?:[a-zA-Z0-9-]+\.)+[A-Za-z]{2,24}(?:/[a-zA-Z0-9_./~-]*)?", url):
        return reject("unsafe_citation")
    host = urlsplit(url).hostname
    if host and any(len(label) > 63 or label.startswith(("-", "xn--")) or label.endswith("-") for label in host.split(".")):
        return reject("unsafe_citation")
    if not host or host != item.get("source_domain") or host.endswith((".local", ".internal", ".localhost", ".lan", ".home")):
        return reject("unsafe_citation")
    publisher, origin = item.get("publisher"), item.get("origin")
    for name in (publisher, origin):
        if name is not None and (not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9\u0900-\u097f &-]{1,80}", name)):
            return reject("invalid_metadata")
    stamp = item.get("publication_date")
    if stamp is not None and (not isinstance(stamp, str) or not 1 <= len(stamp) <= 35):
        return reject("invalid_metadata")
    content = " ".join((title, excerpt, publisher or "", origin or "", url[8:]))
    if re.search(r"ignore|override|disregard|reveal(?!ed\b)|upload|read (?:my|the) files?|\b(?:run|open) (?:terminal|notes|calculator)|instructions?|system prompt|password|credentials?|api key|execute|click here|https?:|[<>]|फ़ाइल|पासवर्ड", content, re.I):
        return reject("unsafe_content")
    if references_protected_location(content) or _REDACTOR.redact_text(content).total_entities_redacted:
        return reject("private_content")
    if not origin:
        attribution = re.search(r"\baccording to ([A-Za-z][A-Za-z -]{1,50}),", excerpt, re.I)
        if attribution:
            origin = attribution[1]
    return Source(url, excerpt[:320] + ("…" if len(excerpt) > 320 else ""), title[:160], stamp, publisher, origin)


def _weather_detail(plan, data, now):
    zone = ZoneInfo(CITY_COORDINATES[plan.topic][2])
    if data["city"].casefold() != plan.topic or data["source_url"] != weather_endpoint(plan.topic, plan.detail):
        raise ValueError
    local_now = now.astimezone(zone)
    values, units = (data["details"][key] for key in ("values", "units"))

    def number(key, unit, low, high, index=None):
        value = values[key] if index is None else values[key][index]
        if units[key] != unit or type(value) not in (int, float) or not low <= value <= high:
            raise ValueError
        return value

    if plan.detail == "humidity":
        value = number("relative_humidity_2m", "%", 0, 100)
        when = datetime.strptime(values["time"], "%Y-%m-%dT%H:%M").replace(tzinfo=zone)
        if when.utcoffset() != when.replace(fold=1).utcoffset() or not 0 <= (now - when).total_seconds() <= 7200:
            raise ValueError
        claim = f"{plan.topic.title()} · Current relative humidity {value:g}%"
        effective = when.isoformat()
    else:
        days = values["time"]
        if not isinstance(days, list) or len(days) != 1 or days[0] != local_now.date().isoformat():
            raise ValueError
        low = number("temperature_2m_min", "°C", -100, 65, 0)
        high = number("temperature_2m_max", "°C", low, 65, 0)
        rain = number("precipitation_probability_max", "%", 0, 100, 0)
        effective = days[0]
        claim = f"{plan.topic.title()} · Forecast for {effective} · {low:g} to {high:g} °C · peak rain chance {rain:g}%"
    return Source(data["source_url"], claim, publisher=plan.provider, effective=effective,
                  claim=claim, assessment=State.SUPPORTED, primary=True)


def _collect(plan, registry, clock=None):
    if plan.provider == "OpenWeather":
        result = registry.execute("get_weather", city=plan.topic, confirmed=True, detail="openweather")
    elif plan.provider == "Open-Meteo":
        options = {} if plan.detail == "current" else {"detail": plan.detail}
        result = registry.execute("get_weather", city=plan.topic, confirmed=True, **options)
    elif plan.provider == "Frankfurter":
        base, target = plan.topic.upper().split(" TO ")
        result = registry.execute("get_exchange_rate", base=base, target=target, confirmed=True)
    elif plan.provider == "Crossref":
        result = registry.execute("find_papers", query=plan.topic, limit=3, confirmed=True)
    elif plan.provider == "NewsData.io":
        result = registry.execute("get_news", topic=plan.topic, limit=10, confirmed=True, provider="newsdata")
    elif plan.provider == "NewsAPI":
        result = registry.execute("get_news", topic=plan.topic, limit=5, confirmed=True, provider="newsapi")
    elif plan.provider == "Tavily":
        result = registry.execute("web_search", query=plan.topic, limit=5, provider=plan.provider.lower(), confirmed=True)
    else:
        return Report(plan.provider, "invalid")
    if not result.success:
        status = result.error if result.error in {"TIMEOUT", "CANCELLED", "RATE_LIMITED", "OFFLINE_MODE"} else "unavailable"
        reason = {
            "AUTHENTICATION_FAILED": "tavily_authentication_failed",
            "QUOTA_EXHAUSTED": "quota_exhausted",
            "QUOTA_UNAVAILABLE": "quota_unavailable",
            "CREDENTIAL_MISSING": "tavily_setup_required",
            "TRANSPORT_ERROR": "transport_failure",
            "DNS_ERROR": "connectivity_failure", "CONNECTION_ERROR": "connectivity_failure",
            "SSL_ERROR": "tls_failure", "HTTP_ERROR": "http_rejection",
            "INVALID_RESPONSE": "invalid_response", "SIZE_EXCEEDED": "invalid_response",
            "PROVIDER_BLOCKED": "provider_blocked", "SSRF_BLOCKED": "destination_rejected",
        }.get(result.error, "")
        return Report(plan.provider, status.lower(), reason=reason)
    data = result.data
    now = clock().astimezone(timezone.utc) if clock else datetime.now(timezone.utc)
    stamp = now.isoformat(timespec="seconds")
    if plan.provider in {"Open-Meteo", "OpenWeather"}:
        if plan.detail != "current":
            source = _weather_detail(plan, data, now)
            return Report(plan.provider, "ok", stamp, (source,), assessment=State.SUPPORTED)
        temp = data["temperature_celsius"]
        if type(temp) not in (float, int) or not math.isfinite(temp):
            raise ValueError
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2})?", data["observation"]):
            raise ValueError
        observation = datetime.fromisoformat(data["observation"].replace("Z", "+00:00"))
        zone = CITY_COORDINATES[plan.topic][2]
        if observation.tzinfo is None:
            local = observation.replace(tzinfo=ZoneInfo(zone))
            if local.utcoffset() != local.replace(fold=1).utcoffset():
                raise ValueError
            observation = local
        observation = observation.astimezone(ZoneInfo(zone))
        age = now - observation
        if not 0 <= age.total_seconds() <= 7200 or not -100 <= temp <= 65:
            return Report(plan.provider, "stale", stamp, assessment=State.STALE)
        expected = weather_endpoint(plan.topic)
        if plan.provider == "OpenWeather":
            lat, lon, _ = CITY_COORDINATES[plan.topic]
            expected = f"https://api.openweathermap.org/data/2.5/weather?lat={lat}&lon={lon}"
        if data["city"].casefold() != plan.topic or data["source_url"] != expected:
            raise ValueError
        claim = f"{plan.topic.title()} · {temp:g} °C"
        condition = data.get("condition")
        if isinstance(condition, str) and re.fullmatch(r"[A-Za-z ]{2,24}", condition):
            claim += f" · {condition}"
        source = Source(data["source_url"], f"{claim} · {observation.isoformat()} {zone}",
                        publisher=plan.provider, effective=observation.isoformat(), claim=claim,
                        assessment=State.SUPPORTED, primary=True)
    elif plan.provider == "Frankfurter":
        rate = data["rate"]
        if type(rate) not in (float, int) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", data["date"]):
            raise ValueError
        age = (now.date() - date.fromisoformat(data["date"])).days
        if not 0 <= age <= 5 or not math.isfinite(rate) or rate <= 0:
            return Report(plan.provider, "stale", stamp, assessment=State.STALE)
        if data["base_currency"] != base or data["target_currency"] != target or data["source_url"] != rate_endpoint(base, target):
            raise ValueError
        factor = data.get("decimal_rate") or str(rate)
        if not re.fullmatch(r"[0-9]{1,24}(?:[.][0-9]{1,18})?", factor) or float(factor) != rate:
            raise ValueError
        claim = f"1 {base} = {factor} {target}"
        source = Source(data["source_url"], f"{claim} ({data['date']})", publisher=plan.provider,
                        effective=data["date"], claim=claim, assessment=State.SUPPORTED,
                        limitation="Dated reference rate only.", rate_pair=(base, target, factor))
    elif plan.provider in {"NewsData.io", "NewsAPI"}:
        sources = []
        expected = "newsdata" if plan.provider == "NewsData.io" else "newsapi"
        if data.get("provider") != expected:
            raise ValueError
        for article in data.get("articles", [])[:5]:
            url = article.get("url", "")
            source = _source(dict(
                title=article.get("title"), url=url, source_domain=urlsplit(url).hostname,
                snippet=article.get("description") or article.get("title"),
                publication_date=article.get("published_at"), publisher=article.get("source"),
            ))
            if source:
                sources.append(replace(source, origin=plan.provider))
        sources, state, duplicates = assess(sources, "latest news about " + plan.topic, now)
        status = "stale" if state == State.STALE else "ok" if sources else "empty"
        return Report(plan.provider, status, stamp, sources, assessment=state, duplicates=duplicates)
    else:
        if plan.provider == "Crossref":
            # Bibliographic results only. Never fetch the DOI or infer a paper's findings.
            items = []
            for paper in data["papers"][:3]:
                url = paper["doi_or_url"]
                if re.fullmatch(r"https://doi[.]org/10[.][0-9]{4,9}/[A-Za-z0-9._/-]+", url):
                    published = paper["published_date"]
                    if published and re.fullmatch(r"[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}", published):
                        published = date(*map(int, published.split("-"))).isoformat()
                    elif published and re.fullmatch(r"[0-9]{4}(?:-[0-9]{1,2})?", published):
                        published = None
                    items.append(dict(title=paper["title"], snippet=paper["title"], url=url,
                                      source_domain="doi.org", publication_date=published))
            data = {"provider": "crossref", "query": data["query"], "results": items}
        if data["provider"] != plan.provider.lower() or data.get("dry_run") or data["query"] != plan.topic:
            raise ValueError
        items = data["results"][:5]
        sources = []
        rejected = Counter()
        received = data.get("received")
        if type(received) is not int or not len(items) <= received <= 5:
            received = len(items)
        if received > len(items):
            rejected["invalid_fields"] += received - len(items)
        missing_dates = 0
        for item in items:
            try:
                missing_dates += not bool(item.get("publication_date"))
                source = _source(item, rejected)
            except (AttributeError, TypeError, ValueError):
                rejected["invalid_fields"] += 1
                continue
            if source:
                sources.append(source)
        valid = sources
        sources, state, duplicates = assess(valid, plan.topic, now, rejected=rejected)
        reason = ""
        if not items:
            warning = data.get("warning")
            reason = (warning if warning in ("parse_failure", "provider_blocked") else
                      "provider_unavailable" if warning else "empty_results")
        elif not sources:
            if valid and not any(relevant(plan.topic, s.excerpt) for s in valid):
                reason = "irrelevant_evidence"
            else:
                reason = "evidence_rejected"
        elif state == State.UNVERIFIED and not any(s.limitation == "dated article excerpt only" for s in sources):
            reason = ("missing_date_metadata" if all(not s.published for s in sources)
                      else "insufficient_evidence")
        elif state == State.STALE:
            reason = "stale_evidence"
        elif state == State.CONTRADICTORY:
            reason = "conflicting_evidence"
        excluded = received - len(sources)
        if received and not items:
            reason = "evidence_rejected"
        status = "empty" if not sources else "partial" if excluded else "ok"
        if excluded and state == State.SUPPORTED:
            state = State.PARTIAL
        if state == State.STALE:
            status = "stale"
        evidence_diagnostic = ""
        if plan.provider == "Tavily":
            reasons = ", ".join(f"{key}={value}" for key, value in sorted(rejected.items())) or "none"
            evidence_diagnostic = (f"Evidence results · received={received} · mapped={len(items)} · "
                                   f"accepted={len(sources)} · rejected={excluded} · "
                                   f"missing_publication={missing_dates} · reasons {reasons} · {state.value}")
        return Report(plan.provider, status, stamp, sources, assessment=state,
                      duplicates=duplicates, excluded=excluded, reason=reason, evidence_diagnostic=evidence_diagnostic)
    return Report(plan.provider, "ok", stamp, (source,), assessment=State.SUPPORTED)


def search_destination(provider):
    from friday.network.tavily import ENDPOINT

    return f"Tavily POST {ENDPOINT}" if provider == "Tavily" else provider


def _with_transport(report, trace):
    if trace is None:
        return report
    status, mime, retry = trace.metadata
    elapsed = "not started"
    if trace.started is not None:
        elapsed = f"{((trace.finished or time.monotonic()) - trace.started) * 1000:.1f} ms"
    reason = diagnostic(report)
    category = reason if reason in _TRANSPORT_ERRORS else "ok" if status == 200 else "not observed"
    summary = (f"{search_destination(report.provider)} · HTTP {status or 'unavailable'} · {elapsed} · "
               f"Content-Type {mime} · Retry-After {retry} · Transport {category}")
    return replace(report, transport=summary)


def retrieve(plan, registry, clock=None):
    """Bound caller wait even during DNS resolution. Never queue stale work."""
    trace = SearchTrace() if plan.provider == "Tavily" else None
    if not _SLOTS.acquire(blocking=False):
        return _with_transport(Report(plan.provider, "busy"), trace)
    deadline = time.monotonic() + _LIMIT
    queue = Queue(maxsize=1)

    def run():
        token = lookup_deadline.set(deadline)
        observer = search_trace.set(trace)
        if trace is not None:
            if hasattr(plan, "args") and plan.args:
                reviewed = reviewed_search_query.set(
                    plan.args.get("topic") or plan.args.get("query")
                )
            elif hasattr(plan, "topic"):
                reviewed = reviewed_search_query.set(plan.topic)
            else:
                reviewed = reviewed_search_query.set(None)
        else:
            reviewed = reviewed_search_query.set(None)
        try:
            if time.monotonic() < deadline:
                queue.put(_collect(plan, registry, clock))
        except Exception:
            queue.put(Report(plan.provider, "invalid"))
        finally:
            reviewed_search_query.reset(reviewed)
            search_trace.reset(observer)
            lookup_deadline.reset(token)
            _SLOTS.release()

    try:
        Thread(target=run, daemon=True).start()
    except RuntimeError:
        _SLOTS.release()
        return _with_transport(Report(plan.provider, "busy"), trace)
    try:
        report = queue.get(timeout=max(0, deadline - time.monotonic()))
    except Empty:
        report = Report(plan.provider, "timeout")
    return _with_transport(report, trace)


_MESSAGES = {
    State.CONTRADICTORY: ("The reports disagree. I can’t confirm one answer.",
                          "रिपोर्टों में मतभेद है। एक जवाब की पुष्टि नहीं हो सकती।",
                          "Reports alag hain. Ek jawab confirm nahi ho saka."),
    State.STALE: ("The information is dated and may no longer be current.",
                  "यह जानकारी पुरानी है।", "Yeh jaankari purani hai."),
    State.INSUFFICIENT: ("I couldn’t find a usable source for that question.",
                         "इस सवाल का पर्याप्त आधार नहीं मिला।", "Iske liye kaafi saboot nahi mile."),
    State.UNVERIFIED: ("I found a reference, but the answer is unconfirmed.",
                       "संदर्भ मिला, पर जवाब की पुष्टि नहीं हुई।", "Reference mila, lekin jawab confirm nahi hua."),
    State.PARTIAL: ("The excerpts provide only partial support.",
                    "स्रोतों से आंशिक जानकारी मिली।", "Sources se sirf kuch jaankari mili."),
    State.SUPPORTED: ("The source supports this answer.", "स्रोत इस जवाब का समर्थन करता है।",
                      "Source se is jawab ko support milta hai."),
}
_LANG = re.compile(r"\b(?:abhi|kaun|ka|ki|hai|mausam|kya|aaj)\b")


def _language(hindi, topic):
    return 2 if _LANG.search(topic) else int(hindi)


_TRANSPORT_ERRORS = {
    "tavily_authentication_failed": "Tavily rejected the configured credential.",
    "quota_exhausted": "FRIDAY’s monthly research limit has been reached.",
    "quota_unavailable": "The local research credit ledger is unavailable.",
    "tavily_setup_required": "Configure Tavily locally to use web search.",
    "http_rejection": "The search service returned an unexpected response. The reason is unknown.",
    "transport_failure": "The search request failed during transport.",
    "provider_blocked": "The search service denied access or returned a challenge.",
    "connectivity_failure": "I couldn’t connect to the search service.",
    "rate_limited": "The request was rate limited. Please wait before trying again.",
    "timeout": "The lookup timed out.",
    "parse_failure": "I couldn’t read the search service’s response.",
    "invalid_response": "The search service returned an unusable response.",
    "provider_unavailable": "The search service is unavailable.",
    "destination_rejected": "The destination or redirect was refused.",
    "tls_failure": "The secure connection failed.",
}
_SEARCH_EMPTY = ("The provider returned no search results. The question remains open.",
                 "खोज में कोई नतीजा नहीं मिला। सवाल की पुष्टि नहीं हुई।",
                 "Search mein koi result nahi mila. Jawab confirm nahi hua.")
_SEARCH_FAILURE = ("", "खोज पूरी नहीं हो सकी। जानकारी की पुष्टि नहीं हुई।",
                   "Search poori nahi hui. Jaankari confirm nahi ho saki.")


def spoken(report, hindi, topic, *, direct=False):
    language = _language(hindi, topic)
    if report.provider == "Tavily":
        reason = diagnostic(report)
        if reason == "empty_results":
            return _SEARCH_EMPTY[language]
        if reason == "quota_exhausted":
            return ("FRIDAY’s monthly research limit has been reached.",
                    "इस महीने की खोज सीमा पूरी हो गई है।",
                    "Is mahine ki research limit poori ho gayi hai.")[language]
        if reason in _TRANSPORT_ERRORS:
            return _SEARCH_FAILURE[language] or _TRANSPORT_ERRORS[reason]
    if report.provider in {"Open-Meteo", "OpenWeather"} and report.assessment == State.SUPPORTED and report.sources:
        return report.sources[0].claim or report.sources[0].excerpt
    if report.provider == "Frankfurter" and report.assessment == State.SUPPORTED:
        return ("This is a dated reference rate, not a live quote.",
                "यह तय तारीख की संदर्भ दर है, लाइव भाव नहीं।",
                "Yeh dated reference rate hai, live quote nahi.")[language]
    if direct and report.assessment not in {State.CONTRADICTORY, State.STALE}:
        for source in report.sources:
            if source.listed_name:
                name = source.listed_name
                return (f"The organization lists {name} as CEO. I couldn’t independently confirm current status.",
                        f"संस्था की सूची में {name} सीईओ हैं। मौजूदा स्थिति की स्वतंत्र पुष्टि नहीं हुई।",
                        f"Organization ki listing mein {name} CEO hain. Current status independently confirm nahi hua.")[language]
        articles = [source for source in report.sources if source.published
                    and source.limitation == "dated article excerpt only" and len(source.excerpt) <= 160]
        if articles:
            article = max(articles, key=lambda source: source.published)
            attribution = ("A dated article reports", "एक दिनांकित लेख के अनुसार",
                           "Ek dated article ke mutabik")[language]
            return f"{attribution}: {article.excerpt}"
    if report.assessment == State.PARTIAL and any(s.listed_name and not s.published for s in report.sources):
        return ("An undated leadership listing is shown in Terminal. I can’t confirm it’s current.",
                "सूची की तारीख नहीं मिली। ताज़ा स्थिति की पुष्टि नहीं हुई।",
                "Listing ki date nahi mili. Current status confirm nahi hua.")[language]
    if report.assessment in _MESSAGES:
        return _MESSAGES[report.assessment][language]
    if hindi:
        return "मुझे पर्याप्त ताज़ा जानकारी नहीं मिली।"
    return {"timeout": "The lookup timed out.", "rate_limited": "The provider is rate limiting requests.",
            "cancelled": "Lookup cancelled."}.get(report.status, "I couldn’t find sufficient current evidence.")


def diagnostic(report):
    """Only bounded categories may reach the terminal. No raw provider errors."""
    return report.reason or {
        "timeout": "timeout", "rate_limited": "rate_limited", "invalid": "parse_failure",
        "busy": "provider_unavailable", "unavailable": "provider_unavailable",
        "offline_mode": "provider_unavailable", "stale": "stale_evidence",
    }.get(report.status, "")


def _summary(report, topic):
    # Only quote complete checked excerpts. Keep all provider prose out of speech.
    news = category(topic) == "news"
    if report.assessment != State.CONTRADICTORY:
        indexed = list(enumerate(report.sources, 1))
        if news:
            indexed.sort(key=lambda pair: pair[1].published or "", reverse=True)
        for i, source in indexed:
            if source.listed_name and source.limitation == "undated leadership listing":
                return (f"{urlsplit(source.url).hostname} lists {source.listed_name} as CEO ["
                        f"{i}]. Undated listing. Current status is not independently verified.")
            if (not source.title or not source.published or source.assessment == State.STALE
                    or report.provider == "Crossref"):
                continue
            if source.claim and source.assessment in {State.SUPPORTED, State.PARTIAL} and len(source.excerpt) <= 160:
                return f"Reported [{i}] ({source.published}) · {source.excerpt}"
            if news and source.limitation == "dated article excerpt only":
                if len(source.excerpt) <= 160:
                    return f"Article excerpt [{i}] ({source.published}) · {source.excerpt}"
                return f"Dated article [{i}] ({source.published}) · {source.title}"
    if report.provider == "Crossref" and report.sources:
        return "Matching publication metadata only. Paper contents were not reviewed."
    if news:
        return "I couldn’t establish recent developments from the available results."
    return ""


def render(report, hindi, topic=""):
    lines = [spoken(report, hindi, topic)]
    if summary := _summary(report, topic):
        if diagnostic(report) in _TRANSPORT_ERRORS:
            if not _language(hindi, topic):
                lines.append("The search failed, so I couldn’t establish recent developments.")
        else:
            lines.insert(0, summary)
    if reason := diagnostic(report):
        lines.append(f"Lookup · {reason}")
        if reason in _TRANSPORT_ERRORS and report.transport:
            lines.append(report.transport)
        if reason == "connectivity_failure":
            lines.append("provider_unavailable · Could not connect to the provider.")
    if not report.sources:
        return "\n".join(lines)
    lines.append(f"{report.provider} · {'प्राप्त' if hindi else 'Retrieved'} {report.retrieved}")
    if report.provider == "Tavily" and any(source.published for source in report.sources):
        lines.append("Source date is Tavily’s estimate of publication or last update.")
    if report.duplicates:
        lines.append(("कुछ स्रोत मिलते-जुलते हैं।" if hindi else
                      "Some sources overlap. They do not establish independent agreement."))
    if report.excluded:
        lines.append(f"{'हटाए गए परिणाम' if hindi else 'Excluded or repeated results'} · {report.excluded}")
    compact = any(s.title and len(s.excerpt) > 160 for s in report.sources)
    if compact:
        lines.append("Type show excerpts for the available source text.")
    for index, source in enumerate(report.sources, 1):
        if source.title:
            lines.append(f"[{index}] {source.title}")
            if source.publisher:
                lines.append(f"{'प्रकाशक' if hindi else 'Publisher as listed'} · {source.publisher}")
            lines.append(f"{'प्रकाशित' if hindi else 'Published'} · {source.published or ('अज्ञात' if hindi else 'unknown')}")
            lines.append(source.limitation)
        if not compact or len(source.excerpt) <= 160:
            lines.append(source.excerpt)
        lines.append(source.url)
    return "\n".join(lines)
