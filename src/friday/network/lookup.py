"""Turn-local presentation and single-request review for existing registry readers."""

from __future__ import annotations

import math
import os
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from queue import Empty, Queue
from threading import BoundedSemaphore, Thread
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from friday import runtime_mode
from friday.macos.redaction import SensitiveDataRedactor
from friday.network.gateway import lookup_deadline
from friday.network.realtime import CITY_COORDINATES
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
_CODES = frozenset("usd inr eur gbp jpy cad aud chf cny".split())


@dataclass(frozen=True)
class Review:
    provider: str
    topic: str = field(repr=False)
    hindi: bool = False


@dataclass(frozen=True)
class Source:
    url: str
    excerpt: str
    title: str | None = None
    published: str | None = None


@dataclass(frozen=True)
class Report:
    provider: str
    status: str
    retrieved: str | None = None
    sources: tuple[Source, ...] = field(default=(), repr=False)
    limitation: str = ""


def available(mode):
    simulated = os.getenv("FRIDAY_DRY_RUN", "").strip().lower() in {"1", "true", "yes", "on"}
    return not simulated and mode in {"online", "hybrid"} and runtime_mode.external_network_available()


def review(query, hindi):
    query = " ".join(query.casefold().rstrip("?.!।").split()).replace("what's ", "what is ", 1)
    # Never send the amount of a conversion, even when the user supplies it.
    if amount := re.fullmatch(r"convert [0-9]{1,12}(?:[.][0-9]+)? ([a-z]{3}) (?:to|into) ([a-z]{3})", query):
        query = f"exchange rate from {amount[1]} to {amount[2]}"
    if not re.fullmatch(r"[a-z0-9\u0900-\u097f -]{2,100}", query) or _PRIVATE.search(query):
        return None
    if references_protected_location(query) or _REDACTOR.redact_text(query).total_entities_redacted:
        return None
    if pair := _PAIR.fullmatch(query):
        if set(pair.groups()) <= _CODES and pair[1] != pair[2]:
            return Review("Frankfurter", f"{pair[1]} to {pair[2]}", hindi)
        return None
    if city := _CITY.fullmatch(query) or _LOCAL_CITY.fullmatch(query):
        name = {"दिल्ली": "delhi", "मुंबई": "mumbai", "लंदन": "london"}.get(city[1], city[1])
        return Review("Open-Meteo", name, hindi) if name in CITY_COORDINATES else None
    if query.startswith(("convert ", "exchange rate ", "calculate ")) or not any(ch.isalpha() for ch in query):
        return None
    if query.endswith((" of", " about", " in", " on", " for")) or query in {"latest", "news", "today"}:
        return None
    return Review("DuckDuckGo", query, hindi)


def _source(item, topic, now):
    title, url, excerpt = (item.get(key) for key in ("title", "url", "snippet"))
    if not all(isinstance(v, str) and v.strip() and v.isprintable() for v in (title, url, excerpt)):
        return None
    if len(title) > 160 or len(url) > 300 or title == url:
        return None
    if not re.fullmatch(r"https://(?:[a-zA-Z0-9-]+\.)+[A-Za-z]{2,24}(?:/[a-zA-Z0-9_./~-]*)?", url):
        return None
    host = urlsplit(url).hostname
    if not host or host != item.get("source_domain") or host.endswith((".local", ".internal", ".localhost", ".lan", ".home")):
        return None
    content = title + " " + excerpt[:400]
    if re.search(r"ignore|instructions?|system prompt|password|credentials?|api key|execute|click here|https?:|[<>]|फ़ाइल|पासवर्ड", content, re.I):
        return None
    if references_protected_location(content) or _REDACTOR.redact_text(content).total_entities_redacted:
        return None
    words = set(topic.split()) - set("the a of on in about for is who what current latest news today are".split())
    if not any(word in re.findall(r"[a-z0-9\u0900-\u097f]+", content.casefold()) for word in words):
        return None
    published = item.get("publication_date")
    if published is not None:
        age = (now.date() - date.fromisoformat(published)).days
        if not 0 <= age <= 7:
            return None
    return Source(url, excerpt[:320] + ("…" if len(excerpt) > 320 else ""), title, published)


def _collect(plan, registry):
    if plan.provider == "Open-Meteo":
        result = registry.execute("get_weather", city=plan.topic, confirmed=True)
    elif plan.provider == "Frankfurter":
        base, target = plan.topic.upper().split(" TO ")
        result = registry.execute("get_exchange_rate", base=base, target=target, confirmed=True)
    elif plan.provider == "DuckDuckGo":
        result = registry.execute("web_search", query=plan.topic, limit=3, provider="duckduckgo", confirmed=True)
    else:
        return Report(plan.provider, "invalid")
    if not result.success:
        status = result.error if result.error in {"TIMEOUT", "CANCELLED", "RATE_LIMITED", "OFFLINE_MODE"} else "unavailable"
        return Report(plan.provider, status.lower())
    data = result.data
    now = datetime.now(timezone.utc)
    stamp = now.isoformat(timespec="seconds")
    if plan.provider == "Open-Meteo":
        temp = data["temperature_celsius"]
        observation = datetime.fromisoformat(data["observation"])
        zone = CITY_COORDINATES[plan.topic][2]
        age = now - observation.replace(tzinfo=ZoneInfo(zone))
        if not 0 <= age.total_seconds() <= 7200 or not -100 <= temp <= 65:
            return Report(plan.provider, "stale")
        if data["city"].casefold() != plan.topic or not data["source_url"].startswith("https://api.open-meteo.com/v1/forecast?"):
            raise ValueError
        source = Source(data["source_url"], f"{plan.topic.title()} · {temp:g} °C · {observation.isoformat()} {zone}")
    elif plan.provider == "Frankfurter":
        rate = data["rate"]
        age = (now.date() - date.fromisoformat(data["date"])).days
        if not 0 <= age <= 5 or not math.isfinite(rate) or rate <= 0:
            return Report(plan.provider, "stale")
        if data["base_currency"] != base or data["target_currency"] != target or not data["source_url"].startswith("https://api.frankfurter.dev/v1/latest?"):
            raise ValueError
        source = Source(data["source_url"], f"1 {base} = {rate} {target} ({data['date']})")
    else:
        if data["provider"] != "duckduckgo" or data.get("dry_run") or data["query"] != plan.topic:
            raise ValueError
        items = data["results"][:3]
        sources = []
        for item in items:
            try:
                source = _source(item, plan.topic, now)
            except (AttributeError, TypeError, ValueError):
                continue
            if source:
                sources.append(source)
        status = "empty" if not sources else "partial" if len(sources) < len(items) else "ok"
        return Report(plan.provider, status, stamp, tuple(sources), "Search excerpts only. Freshness and accuracy are unconfirmed.")
    return Report(plan.provider, "ok", stamp, (source,))


def retrieve(plan, registry):
    """Bound caller wait even during DNS resolution. Never queue stale work."""
    if not _SLOTS.acquire(blocking=False):
        return Report(plan.provider, "busy")
    deadline = time.monotonic() + _LIMIT
    queue = Queue(maxsize=1)

    def run():
        token = lookup_deadline.set(deadline)
        try:
            if time.monotonic() < deadline:
                queue.put(_collect(plan, registry))
        except Exception:
            queue.put(Report(plan.provider, "invalid"))
        finally:
            lookup_deadline.reset(token)
            _SLOTS.release()

    try:
        Thread(target=run, daemon=True).start()
    except RuntimeError:
        _SLOTS.release()
        return Report(plan.provider, "busy")
    try:
        return queue.get(timeout=max(0, deadline - time.monotonic()))
    except Empty:
        return Report(plan.provider, "timeout")


def render(report, hindi):
    if not report.sources:
        if hindi:
            return "मुझे पर्याप्त ताज़ा जानकारी नहीं मिली।"
        return {"timeout": "The lookup timed out.", "rate_limited": "The provider is rate limiting requests.",
                "stale": "The provider data was outside the freshness window.",
                "cancelled": "Lookup cancelled."}.get(report.status, "I couldn’t find sufficient current evidence.")
    lines = [f"{report.provider} · {'प्राप्त' if hindi else 'Retrieved'} {report.retrieved}"]
    if report.limitation:
        lines.append("खोज के अंश। ताज़गी और सत्यता की पुष्टि नहीं हुई है।" if hindi else report.limitation)
    for source in report.sources:
        if source.title:
            lines.append(source.title + (" · " + source.published if source.published else ""))
        lines.extend([source.excerpt, source.url])
    return "\n".join(lines)
