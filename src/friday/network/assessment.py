"""Local assessment of up to three validated lookup excerpts. No I/O."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date, datetime, timedelta
from itertools import combinations
from urllib.parse import urlsplit

from friday.cognition.reasoning import comparable_quantity
from friday.cognition.verification import EvidenceState as State

# Review windows are upper bounds, never guarantees of currency.
_WINDOWS = {
    "office": timedelta(days=30), "release": timedelta(days=14),
    "news": timedelta(days=3), "market": timedelta(hours=1),
    "general": timedelta(days=7),
}
_STOP = set("a an the what who is are of for in on about current today latest recent news events "
            "version release price stock share ceo president prime minister chief executive "
            "ka ki ke hai kaun abhi के का की है कौन अभी".split())
_ROLES = r"ceo|chief executive|prime minister|president"
_SUBJECT = r"[a-z\u0900-\u097f][a-z0-9\u0900-\u097f -]{0,54}?"
_NUMBER = r"[+-]?\d{1,12}(?:\.\d{1,8})?"
_DATE = r"\d{4}-\d{2}-\d{2}"
_TOKEN = re.compile(r"[a-z0-9\u0900-\u097f]+")
_PRIMARY_RELEASE = {
    "python": ("python.org", "/downloads/release/python-", {"python", "python software foundation"}),
    "node": ("nodejs.org", "/en/blog/release/", {"nodejs", "openjs foundation"}),
}


def category(topic):
    if re.search(r"\b(price|market|stock|share)\b|कीमत", topic):
        return "market"
    if "news" in topic.split() or "headlines" in topic.split():
        return "news"
    if re.search(rf"\b(?:{_ROLES})\b|राष्ट्रपति|प्रधानमंत्री|सीईओ", topic):
        return "office"
    if re.search(r"\b(version|release)\b|संस्करण", topic):
        return "release"
    if re.search(r"\b(news|recent|today|latest|khabar)\b|खबर|आज", topic):
        return "news"
    if re.search(r"\b(history|historical|founded|founding|ancient|birth|born)\b|इतिहास", topic):
        return "history"
    return "general"


def _stamp(value, now):
    if not isinstance(value, str) or len(value) > 35:
        raise ValueError
    if re.fullmatch(_DATE, value):
        return date.fromisoformat(value)
    if not re.fullmatch(_DATE + r"T\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-]\d\d:\d\d)", value):
        raise ValueError
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp > now:
        raise ValueError
    return stamp


def _claim(text):
    """Parse only complete assertions. No inference from isolated names or numbers."""
    text = text.casefold().strip().removesuffix(".")
    if re.search(r"\b(?:unknown|vacant|not|former|interim|acting|unconfirmed|reportedly|alleged|pending)\b", text):
        return None
    text = re.sub(r"\b(?:current )?chief executive officer\b|\bcurrent ceo\b", "ceo", text)
    if m := re.fullmatch(rf"(?:the )?({_ROLES}) of ({_SUBJECT}) is ([a-z-]+(?: [a-z-]+){{0,3}})", text):
        return (m[2], m[1]), m[3]
    if m := re.fullmatch(rf"([a-z-]+(?: [a-z-]+){{0,3}}) is (?:the )?({_ROLES}) of ({_SUBJECT})", text):
        return (m[3], m[2]), m[1]
    if m := re.fullmatch(rf"(?:the )?latest (?:stable )?version of ({_SUBJECT}) is (\d+(?:\.\d+){{1,3}})", text):
        return (m[1], "version"), m[2]
    if m := re.fullmatch(rf"({_SUBJECT}) (was founded|launched|was released) on ({_DATE})", text):
        return (m[1], m[2]), date.fromisoformat(m[3])
    if m := re.fullmatch(rf"({_SUBJECT}) is (open|closed|approved|rejected)", text):
        return (m[1], "access" if m[2] in {"open", "closed"} else "decision"), m[2]
    if m := re.fullmatch(rf"({_SUBJECT}) (?:is|was|measures) ({_NUMBER}) ?([a-z%°]+)?", text):
        quantity = comparable_quantity(m[2], m[3] or "")
        if quantity:
            dimension, value = quantity
            return (m[1], dimension), value
    return None


def relevant(topic, excerpt):
    terms = set(_TOKEN.findall(topic)) - _STOP
    tokens = set(_TOKEN.findall(excerpt.casefold()))
    if not terms or not terms <= tokens:
        return False
    role = re.search(rf"\b({_ROLES})\b", topic)
    if role and role[1] in {"ceo", "chief executive"}:
        return bool(re.search(r"\b(?:ceo|chief executive)\b", excerpt, re.I))
    return not role or role[1] in excerpt.casefold()


def _canonical(url):
    parsed = urlsplit(url)
    return parsed.hostname.removeprefix("www."), parsed.path.rstrip("/")


def _assess(source, topic, kind, now):
    published = _stamp(source.published, now) if source.published else None
    text = source.excerpt
    if not relevant(topic, text):
        return None
    period = None
    if match := re.fullmatch(rf"(.+?) as of ({_DATE})\.?", text, re.I):
        text, period = match.groups()
        if date.fromisoformat(period) > now.date():
            return None
    parsed = _claim(text)
    key, value = parsed or (None, None)
    day = published.date() if isinstance(published, datetime) else published
    if day and day > now.date():
        return None
    if period and day and date.fromisoformat(period) > day:
        return None
    window = _WINDOWS.get(kind)
    stale = False
    if window:
        if isinstance(published, datetime):
            stale = now - published > window
        elif day:
            stale = (now.date() - day) > window
        if period and now.date() - date.fromisoformat(period) > window:
            stale = True
    host, path = _canonical(source.url)
    if kind == "news" and (
        path.lower() in {"", "/index.html", "/home", "/news", "/latest", "/headlines"}
        or path.lower().startswith(("/category/", "/topics/", "/tag/", "/search/"))
    ):
        return None
    primary = False
    if kind == "release" and key and key[1] == "version" and key[0] in _PRIMARY_RELEASE:
        domain, prefix, publishers = _PRIMARY_RELEASE[key[0]]
        expected = value.replace(".", "") if key[0] == "python" else "v" + value
        primary = (
            host == domain and path == prefix + expected and key[0] in _TOKEN.findall(source.title.casefold())
            and re.search(rf"(?<![\d.]){re.escape(value)}(?![\d.])", source.title) is not None
            and (not source.publisher or source.publisher.casefold() in publishers)
            and not source.origin
            and topic in {f"latest version of {key[0]}", f"what is the latest version of {key[0]}"}
        )
    if stale:
        state, reason = State.STALE, "outside review window"
    elif (not published and window) or (kind == "market" and not isinstance(published, datetime)):
        state, reason = State.UNVERIFIED, "freshness unknown"
    elif (kind == "news" and not parsed and text.endswith((".", "।")) and not text.endswith("...")
          and len(text.split()) >= 5 and not re.search(
              r"latest news|breaking news|subscribe|sign up|read more|coverage of|headlines", text, re.I
          ) and re.search(r"\b(?:launched|landed|discovered|reported|released|announced|published|"
                          r"completed|confirmed|detected|opened|began|approved|reached|found|returned|"
                          r"tested|sent|arrived|revealed|deployed|unveiled|won|lost)\b", text, re.I)):
        state, reason = State.UNVERIFIED, "dated article excerpt only"
    elif primary:
        state, reason = State.SUPPORTED, "dated project release excerpt"
    elif key:
        state, reason = State.PARTIAL, "attributed claim only"
    else:
        state, reason = State.UNVERIFIED, "limited context"
    return replace(source, effective=period, claim=text if key else None, assessment=state,
                   limitation=reason, comparison=(key, value) if key else None, primary=primary)


def _related(a, b):
    if _canonical(a.url) == _canonical(b.url):
        return True
    if a.publisher and a.publisher.casefold() == (b.publisher or "").casefold():
        return True
    if a.origin and a.origin.casefold() == (b.origin or "").casefold():
        return True
    left, right = (set(_TOKEN.findall(item.excerpt.casefold())) for item in (a, b))
    if left == right:
        return True
    return min(len(left), len(right)) >= 8 and len(left & right) * 5 >= len(left | right) * 4


def _period(source):
    if source.effective:
        return source.effective
    if source.comparison and source.comparison[0][1] in {"was founded", "launched", "was released"}:
        return "event"
    return source.published


def assess(sources, topic, now):
    if not sources:
        return (), State.INSUFFICIENT, 0
    kind = category(topic)
    items = []
    seen = {}
    for source in sources[:3]:
        if source not in seen:
            try:
                seen[source] = _assess(source, topic, kind, now)
            except (ValueError, OverflowError):
                seen[source] = None
        item = seen[source]
        if item:
            items.append(item)
    if not items:
        return (), State.INSUFFICIENT, 0
    conflict = False
    duplicates = set()
    hidden = set()
    for (_, a), (j, b) in combinations(enumerate(items), 2):
        if a.comparison and b.comparison and a.comparison[0] == b.comparison[0]:
            if _period(a) and _period(a) == _period(b) and a.comparison[1] != b.comparison[1]:
                conflict = True
        if _related(a, b):
            duplicates.add(j)
            if a == b:
                hidden.add(j)
    states = {s.assessment for s in items}
    if conflict:
        state = State.CONTRADICTORY
    elif states == {State.STALE}:
        state = State.STALE
    elif states == {State.SUPPORTED} and len({s.comparison for s in items}) == 1:
        state = State.SUPPORTED
    elif states & {State.PARTIAL, State.SUPPORTED}:
        state = State.PARTIAL
    else:
        state = State.UNVERIFIED
    return tuple(s for i, s in enumerate(items) if i not in hidden), state, len(duplicates)
