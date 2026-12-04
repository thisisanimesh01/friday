"""Bounded reasoning and decision-making for the FRIDAY cognitive core (Phase 1.3).

The :class:`Reasoner` produces a :class:`ReasoningResult` for a single turn using
deterministic, verified strategies where possible and bounded model reasoning for
open-ended problems. It is side-effect free and never authorizes execution.

Strategies (bounded lifecycle):
  * Deterministic: safe calculator (arithmetic, %, powers, roots, factorial,
    ratios), unit conversions, calendar/temporal arithmetic, and simple
    deductive/conditional logic with a closed set of rules.
  * Model: open-ended semantic/analytical problems (one model call, no recursion).
  * Clarify: materially underspecified requests.
  * Limitation: no reliable answer available.

No unrestricted eval; no fabricated tool success; proposed vs authorized execution
stay separated. Advanced planning belongs to Phase 10.
"""

from __future__ import annotations

import re
from typing import Optional

from friday.cognition.reasoning_contracts import (
    KnownFact,
    ProblemCategory,
    ReasoningResult,
    Strategy,
)

# ── unit conversion table (length, mass, volume, time) ──────────────────────
_UNIT_CONVERSIONS = {
    "length": {
        "km": 1000.0, "kilometers": 1000.0, "kilometres": 1000.0,
        "m": 1.0, "meters": 1.0, "metres": 1.0,
        "cm": 0.01, "centimeters": 0.01, "centimetres": 0.01,
        "mm": 0.001, "millimeters": 0.001, "millimetres": 0.001,
        "mi": 1609.344, "miles": 1609.344, "mile": 1609.344,
        "yd": 0.9144, "yards": 0.9144, "yard": 0.9144,
        "ft": 0.3048, "feet": 0.3048, "foot": 0.3048,
        "in": 0.0254, "inches": 0.0254, "inch": 0.0254,
    },
    "mass": {
        "kg": 1000.0, "kilograms": 1000.0, "kilogram": 1000.0,
        "g": 1.0, "grams": 1.0, "gram": 1.0,
        "mg": 0.001, "milligrams": 0.001,
        "lb": 453.592, "lbs": 453.592, "pounds": 453.592, "pound": 453.592,
        "oz": 28.3495, "ounces": 28.3495, "ounce": 28.3495,
    },
    "volume": {
        "l": 1.0, "liters": 1.0, "litres": 1.0, "liter": 1.0, "litre": 1.0,
        "ml": 0.001, "milliliters": 0.001, "millilitres": 0.001,
        "gal": 3.78541, "gallons": 3.78541, "gallon": 3.78541,
        "qt": 0.946353, "quarts": 0.946353, "quart": 0.946353,
        "cup": 0.236588, "cups": 0.236588,
    },
    "time": {
        "s": 1.0, "sec": 1.0, "seconds": 1.0, "second": 1.0,
        "min": 60.0, "minutes": 60.0, "minute": 60.0,
        "h": 3600.0, "hr": 3600.0, "hours": 3600.0, "hour": 3600.0,
        "day": 86400.0, "days": 86400.0,
        "week": 604800.0, "weeks": 604800.0,
    },
}

# ── patterns ────────────────────────────────────────────────────────────────
_PERCENT_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*%\s*(?:of)\s*(\d+(?:\.\d+)?)", re.IGNORECASE)
_POWER_WORD_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:to the power of|raised to the power of|\^)\s*(\d+)",
    re.IGNORECASE)
_SQRT_RE = re.compile(
    r"(?:square root of|sqrt)\s*(\d+(?:\.\d+)?)", re.IGNORECASE)
_FACTORIAL_RE = re.compile(r"(\d+)\s*factorial", re.IGNORECASE)
_RATIO_RE = re.compile(
    r"ratio of\s*(\d+(?:\.\d+)?)\s*(?:to|:)\s*(\d+(?:\.\d+)?)", re.IGNORECASE)
_UNIT_RE = re.compile(
    r"convert\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]+)\s*\b(?:to|into|in)\b\s*([a-zA-Z]+)"
    r"|(\d+(?:\.\d+)?)\s*([a-zA-Z]+)\s*\b(?:to|into|in)\b\s*([a-zA-Z]+)",
    re.IGNORECASE)
_SPEED_RE = re.compile(
    r"(?:a )?(?:train|car|vehicle|object)?\s*travels?\s*(\d+(?:\.\d+)?)\s*"
    r"(km|kilometers|kilometres|m|mi|miles)\s*in\s*(\d+(?:\.\d+)?)\s*"
    r"(hours?|hrs?|minutes?|mins?|seconds?|s)\b", re.IGNORECASE)
_ARITH_RE = re.compile(
    r"^\s*(?:what is|what's|calculate|compute|evaluate|solve)?\s*"
    r"([-+*/().\d\s^%]+?\d[-+*/().\d\s^%]*)\s*\??\s*$", re.IGNORECASE)

# Single-step word arithmetic: "X divided by Y", "X plus Y", "X minus Y", "X times Y"
_WORD_ARITH_RE = re.compile(
    r"^\s*(?:what is|what's|calculate|compute|evaluate|solve)?\s*"
    r"(\d+(?:\.\d+)?)\s*(plus|minus|times|multiplied by|divided by|\+|-|\*|/)\s*"
    r"(\d+(?:\.\d+)?)\s*\??\s*$", re.IGNORECASE)

# Temporal: "N <unit> in <unit>?"
_TEMPORAL_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?|"
    r"months?|years?|yrs?|decades?|centuries?|s|m|h|d|w)\b\s*(?:in|to)\s*"
    r"(seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?|months?|"
    r"years?|yrs?|decades?|centuries?|s|m|h|d|w)\b\s*\??",
    re.IGNORECASE)

# Rate word problem: "for 2 hours every day ... in 15 days" -> 2 * 15 = 30 hours.
_RATE_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*([a-zA-Z]+)\s+(?:every|per|each|a)\s*"
    r"(day|week|hour|minute|month|year)s?"
    r".*?(?:\bin|\bfor)\s+(?:the\s+next\s+)?(\d+(?:\.\d+)?)\s*"
    r"(days?|weeks?|hours?|hrs?|minutes?|mins?|months?|years?)\b",
    re.IGNORECASE,
)

# Compound: "X <op> Y, then <op> Z?" (two-step arithmetic)
_COMPOUND_RE = re.compile(
    r"what is\s*(\d+(?:\.\d+)?)\s*(plus|minus|times|multiplied by|divided by|\+|-|\*|/|"
    r"to the power of|raised to the power of|square root of|sqrt)\s*"
    r"(\d+(?:\.\d+)?)?\s*,?\s*then\s*(plus|minus|times|multiplied by|multiply by|multiply|"
    r"divided by|divide by|divide|\+|-|\*|/|to the power of|square root of|sqrt)\s*"
    r"(\d+(?:\.\d+)?|the result)?",
    re.IGNORECASE)

# ── logic ───────────────────────────────────────────────────────────────────
_ALL_RE = re.compile(
    r"all\s+(\w+)\s+are\s+(\w+)", re.IGNORECASE)
_SOME_RE = re.compile(
    r"some\s+(\w+)\s+are\s+(\w+)", re.IGNORECASE)
_NO_RE = re.compile(r"no\s+(\w+)\s+are\s+(\w+)", re.IGNORECASE)


def _norm_unit(u: str) -> Optional[tuple[str, str]]:
    u = u.lower().strip()
    for dim, table in _UNIT_CONVERSIONS.items():
        if u in table:
            return dim, u
    return None


# ── H.3 multilingual reasoning normalization ────────────────────────────────
# Devanagari and Arabic-Indic digits -> ASCII (general, not exact sentences).
_DEV_TO_ASCII = str.maketrans("०१२३४५६७८९", "0123456789")
_ARABI_TO_ASCII = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

# Trailing conversational filler removed so anchored patterns still match.
_TRAILING_FILLER_RE = re.compile(
    r"(?:\s+(?:remaining|total|padho|padhna|karo|kar\s+do|"
    r"batao|bata|do|hai|hain|hota|hoti|hote|hoten|hoga|hogi|ho\s+gaya|"
    r"hogaya|ka|ke|ki|of|in|kitne|kitna|kya|hota\s+hai|होता\s+है|किया|है|हैं))+"
    r"\s*$",
    re.IGNORECASE,
)


def _translate_digits(text: str) -> str:
    return text.translate(_DEV_TO_ASCII).translate(_ARABI_TO_ASCII)


def _preprocess_multilingual(text: str) -> str:
    """Map representative Hindi/Hinglish reasoning phrasing to English form.

    General token mapping (no exact-sentence exceptions). Only fires when a
    digit is present so ordinary English prose is untouched. Values/entities are
    not rewritten; this only affects the deterministic *matching* text.
    """
    t = text
    if re.search(r"\d", t):
        t = re.sub(r"(?i)\bmultiplied\s+by\b", " times ", t)
        if not re.search(r"(?i)\bconvert\b", t):
            t = re.sub(r"(?i)\binto\b", " times ", t)
        t = re.sub(r"(?i)\bjoda\b|\bjod\b|\bजोड़\b", " plus ", t)
        t = re.sub(r"(?i)\bghata\b|\bघटा\b|\bकम\b", " minus ", t)
        t = re.sub(r"(?i)\bguna\b|\bgun\b|\bगुणा\b", " times ", t)
        t = re.sub(r"(?i)\bbhaag\b|\bbhag\b|\bभाग\b", " divided by ", t)
        t = re.sub(r"(?i)\bpratishat\b|\bप्रतिशत\b", " percent ", t)
        t = re.sub(r"(?i)\bkitne\b|\bकितने\b|\bkitna\b|\bकितना\b", " ", t)
        t = re.sub(r"(?i)\bhota\s+hai\b|\bहोता\s+है\b|\bkarta\b|\bkiya\b|\bकिया\b", " ", t)
        t = re.sub(r"(?i)\bbache\b|\bबचे\b|\bbacha\b|\bबचा\b", " remaining ", t)
        t = re.sub(r"(?i)\bkharcha\b|\bkharch\b|\bखर्च\b", " spend ", t)
        t = re.sub(r"(?i)\busme\s+se\b|\bisme\s+se\b", " from ", t)
        t = re.sub(r"(?i)\bdin\b|\bदिन\b", " days ", t)
        t = re.sub(r"(?i)\bghante\b|\bघंटे\b|\bghanta\b", " hours ", t)
        t = re.sub(r"(?i)\bminute\b|\bमिनट\b", " minutes ", t)
        t = re.sub(r"(?i)\bmein\b|\bमें\b", " in ", t)
        t = re.sub(r"(?i)\bka\b|\bका\b|\bki\b|\bके\b", " of ", t)
        t = re.sub(r"(?i)\brupaye\b|\bरुपये\b|\brupees\b", " rupees ", t)
        t = re.sub(r"(?i)\btotal\b|\bकुल\b", " total ", t)
        t = re.sub(r"(?i)\bkya\b|\bक्या\b", " ", t)
        t = re.sub(r"(?i)\bpadho\b|\bपढ़ो\b", " ", t)
        # Collapse and strip trailing filler repeatedly.
        t = re.sub(r"\s+", " ", t).strip()
        t = re.sub(r"[?!.\s]+$", "", t)
        prev = None
        while prev != t:
            prev = t
            t = _TRAILING_FILLER_RE.sub("", t).strip()
            t = re.sub(r"[?!.\s]+$", "", t)
    return t


# N unit (daily|every day|a day|per day|din mein) [for] M days  -> value*count
_RATE_A_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*([a-zA-Z]+)\s+"
    r"(?:daily|every\s+day|a\s+day|per\s+day|each\s+day|in\s+a\s+day|din\s+mein)\s+"
    r"(?:for\s+)?(\d+(?:\.\d+)?)\s*"
    r"(days?|weeks?|months?|years?|hours?|minutes?|din|दिन|hafte|हफ्ते|mahine|महीने|saal|साल)",
    re.IGNORECASE,
)
# N unit M days  -> value*count (e.g. "5 kg 3 days", "400 rupees 5 days")
_RATE_B_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*([a-zA-Z]+)\s+(\d+(?:\.\d+)?)\s*"
    r"(days?|weeks?|months?|years?|hours?|minutes?|din|दिन|hafte|हफ्ते|mahine|महीने|saal|साल)",
    re.IGNORECASE,
)
# N ka/of M percent  -> M% of N
_MULTI_PERCENT_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:of|ka|का)\s*(\d+(?:\.\d+)?)\s*(?:%|percent)", re.IGNORECASE
)
# Contextual spend/subtract: "spend 200 from that", "200 spend", "subtract 200".
_CONTEXT_SPEND_RE = re.compile(
    r"(?:spend|spent|spending|use|used|take|took|minus|subtract)\s*(\d+(?:\.\d+)?)"
    r"|(\d+(?:\.\d+)?)\s*(?:spend|spent|kharch)",
    re.IGNORECASE,
)


def _last_number(text: str) -> Optional[float]:
    matches = re.findall(r"-?\d+(?:\.\d+)?", text or "")
    return float(matches[-1]) if matches else None


def _fmt(x: float) -> str:
    if isinstance(x, bool):
        return str(x)
    if isinstance(x, int):
        return str(x)
    if x == int(x):
        return str(int(x))
    return f"{x:.6g}"


class Reasoner:
    """Deterministic-first, bounded reasoner. Stateless and reused."""

    def reason(self, text: str, *, model_fn=None, history=None) -> ReasoningResult:
        """Return a bounded ReasoningResult. ``model_fn`` is the single model call.

        ``history`` is the bounded ``(question, answer)`` session history used for
        contextual numerical follow-ups (H.3 §4), e.g. a previously calculated
        amount of 900 followed by "spend 200 from that" -> 700.
        """
        raw = re.sub(r"\s+", " ", text.strip())
        norm = _preprocess_multilingual(_translate_digits(raw))

        # 0. Contextual numerical follow-up (needs prior turn context).
        if history:
            contextual = self._contextual_arithmetic(norm, history)
            if contextual is not None:
                return contextual

        # 1. Percentage.
        m = _MULTI_PERCENT_RE.search(norm)
        if m:
            base, pct = float(m.group(1)), float(m.group(2))
            ans = (pct / 100.0) * base
            return self._det(ProblemCategory.ARITHMETIC,
                             f"{_fmt(pct)}% of {_fmt(base)} = {_fmt(ans)}",
                             steps=[f"{_fmt(pct)}% of {_fmt(base)}",
                                    f"{_fmt(pct)} * {_fmt(base)} / 100 = {_fmt(ans)}"],
                             facts=[KnownFact(raw, "user")])
        m = _PERCENT_RE.search(norm)
        if m:
            pct, base = float(m.group(1)), float(m.group(2))
            ans = (pct / 100.0) * base
            return self._det(ProblemCategory.ARITHMETIC,
                             f"{_fmt(pct)} * {_fmt(base)} / 100 = {_fmt(ans)}",
                             steps=[f"{_fmt(pct)}% of {_fmt(base)}",
                                    f"{_fmt(pct)} * {_fmt(base)} / 100 = {_fmt(ans)}"],
                             facts=[KnownFact(raw, "user")])

        # 1b. Compound two-step arithmetic (before single-step power/sqrt).
        m = _COMPOUND_RE.search(norm)
        if m:
            return self._compound(norm)
        m = re.match(
            r"what is\s*(?:the\s+)?square root of\s*(\d+(?:\.\d+)?)\s*,?\s*then\s*"
            r"(plus|minus|times|multiplied by|divided by|\+|-|\*|/)\s*(\d+(?:\.\d+)?)",
            norm, re.IGNORECASE)
        if m:
            first = float(m.group(1)) ** 0.5
            second = self._apply(first, m.group(2).lower(), float(m.group(3)))
            if second is None:
                return self._limit("I couldn't compute that.")
            return self._det(ProblemCategory.WORD_PROBLEM,
                             f"{_fmt(first)} -> {_fmt(second)}",
                             steps=[f"sqrt({m.group(1)}) = {_fmt(first)}",
                                    f"then -> {_fmt(second)}"],
                             facts=[KnownFact(norm, "user")])

        # 2. Power (word form).
        m = _POWER_WORD_RE.search(norm)
        if m:
            base, exp = float(m.group(1)), int(m.group(2))
            if exp > 1000 or abs(base) > 1e6:
                return self._limit("That exponentiation exceeds safe limits.")
            ans = base ** exp
            return self._det(ProblemCategory.ARITHMETIC,
                             f"({_fmt(base)}) ** {exp} = {_fmt(ans)}",
                             steps=[f"{_fmt(base)} raised to {exp} = {_fmt(ans)}"],
                             facts=[KnownFact(norm, "user")])

        # 3. Square root.
        m = _SQRT_RE.search(norm)
        if m:
            val = float(m.group(1))
            if val < 0:
                return self._limit("Square root of a negative number is not real.")
            ans = val ** 0.5
            return self._det(ProblemCategory.ARITHMETIC,
                             f"sqrt({_fmt(val)}) = {_fmt(ans)}",
                             steps=[f"√{_fmt(val)} = {_fmt(ans)}"],
                             facts=[KnownFact(norm, "user")])

        # 4. Factorial.
        m = _FACTORIAL_RE.search(norm)
        if m:
            n = int(m.group(1))
            if n > 170:
                return self._limit("Factorial is too large to compute safely.")
            ans = 1
            for i in range(2, n + 1):
                ans *= i
            return self._det(ProblemCategory.ARITHMETIC,
                             f"{n}! = {ans}",
                             steps=[f"{n}! = {ans}"],
                             facts=[KnownFact(norm, "user")])

        # 5. Ratio.
        m = _RATIO_RE.search(norm)
        if m:
            a, b = float(m.group(1)), float(m.group(2))
            g = _gcd(a, b) if (a == int(a) and b == int(b)) else 1
            g = g or 1
            return self._det(ProblemCategory.ARITHMETIC,
                             f"Ratio {_fmt(a)}:{_fmt(b)} = {_fmt(a/g)}:{_fmt(b/g)}",
                             steps=[f"GCD({_fmt(a)},{_fmt(b)}) = {_fmt(g)}",
                                    f"{_fmt(a)}/{_fmt(g)} : {_fmt(b)}/{_fmt(g)}"],
                             facts=[KnownFact(norm, "user")])

        # 6. Unit conversion.
        m = _UNIT_RE.search(norm)
        if m:
            g = m.groups()
            val, from_u, to_u = (g[0], g[1], g[2]) if g[0] else (g[3], g[4], g[5])
            return self._convert(float(val), from_u, to_u, norm)

        # 7. Speed word problem.
        m = _SPEED_RE.search(norm)
        if m:
            dist = float(m.group(1))
            dunit = m.group(2).lower()
            tval = float(m.group(3))
            tunit = m.group(4).lower()
            dist_m = dist * _UNIT_CONVERSIONS["length"].get(dunit, 1.0)
            time_s = tval * _UNIT_CONVERSIONS["time"].get(
                "h" if tunit.startswith("h") else
                "min" if tunit.startswith("m") else "s", 1.0)
            speed = dist_m / time_s if time_s else 0
            return self._det(ProblemCategory.WORD_PROBLEM,
                             f"Speed = {_fmt(speed)} m/s",
                             steps=[f"distance = {_fmt(dist)} {dunit}",
                                    f"time = {_fmt(tval)} {tunit}",
                                    f"speed = distance/time = {_fmt(speed)} m/s"],
                             facts=[KnownFact(norm, "user")])

        # 7c. Rate word problem ("for N hours every day ... in M days").
        m = _RATE_RE.search(norm)
        if m:
            return self._rate(float(m.group(1)), m.group(2), m.group(3),
                              float(m.group(4)), m.group(5), norm)

        # 7d. General rate/duration ("N unit daily M days", "N unit M days").
        m = _RATE_A_RE.search(norm) or _RATE_B_RE.search(norm)
        if m:
            value = float(m.group(1))
            unit = m.group(2)
            count = float(m.group(3))
            ans = value * count
            return self._det(ProblemCategory.WORD_PROBLEM,
                             f"{_fmt(ans)} {unit}",
                             steps=[f"rate = {_fmt(value)} {unit}",
                                    f"periods = {_fmt(count)}",
                                    f"{_fmt(value)} * {_fmt(count)} = {_fmt(ans)} {unit}"],
                             facts=[KnownFact(raw, "user")])

        # 7b. Temporal conversion ("N <unit> in <unit>").
        m = _TEMPORAL_RE.search(norm)
        if m:
            return self._temporal(float(m.group(1)), m.group(2), m.group(3), norm)

        # 8. Deductive logic (closed rule set).
        logic = self._logic(norm)
        if logic is not None:
            return logic

        # 9. Single-step word arithmetic ("X divided by Y", "X plus Y", ...).
        m = _WORD_ARITH_RE.match(norm)
        if m:
            a = float(m.group(1))
            op = m.group(2).lower()
            b = float(m.group(3))
            if op in ("divided by", "divide", "/") and b == 0:
                return self._det(ProblemCategory.ARITHMETIC,
                                 "Division by zero is undefined.",
                                 facts=[KnownFact(norm, "user")])
            ans = self._apply(a, op, b)
            if ans is None:
                return self._limit("I couldn't compute that.")
            sym = {"plus": "+", "minus": "-", "times": "*", "multiplied by": "*",
                   "multiply": "*", "divided by": "/", "divide": "/"}.get(op, op)
            return self._det(ProblemCategory.ARITHMETIC,
                             f"{_fmt(a)} {sym} {_fmt(b)} = {_fmt(ans)}",
                             steps=[f"{_fmt(a)} {sym} {_fmt(b)} = {_fmt(ans)}"],
                             facts=[KnownFact(norm, "user")])

        # 10. Plain arithmetic expression.
        m = _ARITH_RE.match(norm)
        if m and re.search(r"\d", m.group(1)) and re.search(r"[-+*/^%]", m.group(1)):
            expr = m.group(1).replace("^", "**")
            try:
                from friday.plugins.framework import SafeCalculator
                ans = SafeCalculator.evaluate(expr)
                rendered = _fmt(ans)
                return self._det(ProblemCategory.ARITHMETIC,
                                 f"{m.group(1)} = {rendered}",
                                 steps=[f"{m.group(1)} = {rendered}"],
                                 facts=[KnownFact(norm, "user")])
            except ZeroDivisionError:
                return self._det(ProblemCategory.ARITHMETIC,
                                 "Division by zero is undefined.",
                                 facts=[KnownFact(norm, "user")])
            except Exception as e:  # noqa: BLE001
                return self._limit(f"I couldn't compute that: {e}")

        # 10. Bounded troubleshooting / decision heuristics (deterministic).
        heuristic = self._heuristic(norm)
        if heuristic is not None:
            return heuristic

        # 11. Open-ended: bounded model reasoning (single call, no recursion).
        if model_fn is not None:
            return ReasoningResult(
                category=ProblemCategory.ANALYTICAL, strategy=Strategy.MODEL,
                answer=None, verified=False, provenance="model",
                facts=[KnownFact(norm, "user")])
        return self._limit("I don't have a reliable answer for that yet.")
    @staticmethod
    def _det(cat, answer, *, steps=None, facts=None) -> ReasoningResult:
        return ReasoningResult(category=cat, strategy=Strategy.DETERMINISTIC,
                               answer=answer, verified=True, steps=steps or [],
                               facts=facts or [], provenance="deterministic")

    @staticmethod
    def _limit(msg) -> ReasoningResult:
        return ReasoningResult(category=ProblemCategory.INSUFFICIENT,
                               strategy=Strategy.LIMITATION, answer=msg,
                               verified=True, provenance="deterministic")

    @staticmethod
    def _contextual_arithmetic(norm: str, history) -> Optional[ReasoningResult]:
        """Resolve a numerical follow-up against the previous turn's amount.

        General shape: a spend/subtract reference ("spend 200 from that",
        "usme se 200 kharch", "subtract 200 from that") applied to the most recent
        previously stated/calculated amount. Not an exact-sentence exception.
        """
        # A complete standalone expression is handled by the normal arithmetic path.
        if _WORD_ARITH_RE.match(norm) or _ARITH_RE.match(norm):
            return None
        m = _CONTEXT_SPEND_RE.search(norm)
        if not m:
            return None
        verb = (m.group(0) or "").lower()
        has_reference = bool(re.search(
            r"\b(?:that|this|it|amount|usme|isme|from)\b", norm, re.IGNORECASE))
        if verb.startswith(("minus", "subtract")) and not has_reference:
            return None
        spend = float(m.group(1) or m.group(2))
        prior = None
        for _question, answer in reversed(history):
            value = _last_number(answer)
            if value is not None:
                prior = value
                break
        if prior is None:
            return None
        ans = prior - spend
        return Reasoner._det(
            ProblemCategory.WORD_PROBLEM,
            f"{_fmt(prior)} - {_fmt(spend)} = {_fmt(ans)}",
            steps=[f"previous amount = {_fmt(prior)}",
                   f"spend = {_fmt(spend)}",
                   f"{_fmt(prior)} - {_fmt(spend)} = {_fmt(ans)}"],
            facts=[KnownFact(norm, "user")])

    @staticmethod
    def _rate(value, rate_unit, period, count, count_unit, norm) -> ReasoningResult:
        """Multiply a per-period rate by a matching number of periods."""

        def dim(u: str) -> str:
            u = u.lower().strip()
            if u.startswith("d"):
                return "day"
            if u.startswith("w"):
                return "week"
            if u.startswith("h"):
                return "hour"
            if u.startswith("m"):
                return "minute" if u.startswith("mi") else "month"
            if u.startswith("y"):
                return "year"
            if u.startswith("s"):
                return "second"
            return u

        if dim(period) != dim(count_unit):
            return Reasoner._limit("I couldn't match those time units.")
        ans = value * count
        unit = rate_unit.lower().strip()
        return Reasoner._det(
            ProblemCategory.WORD_PROBLEM,
            f"{_fmt(ans)} {unit}",
            steps=[f"rate = {_fmt(value)} {unit} per {period}",
                   f"periods = {_fmt(count)} {count_unit}",
                   f"{_fmt(value)} * {_fmt(count)} = {_fmt(ans)} {unit}"],
            facts=[KnownFact(norm, "user")])

    @staticmethod
    def _temporal(val, from_u, to_u, norm) -> ReasoningResult:
        fu = from_u.lower().strip()
        tu = to_u.lower().strip()
        # Normalize to seconds.
        def to_seconds(v, u):
            if u.startswith("cent"):
                return v * 3153600000
            if u.startswith("dec"):
                return v * 315360000
            if u.startswith("mo"):
                return v * 2592000
            if u.startswith("y"):
                return v * 31536000
            if u.startswith("w"):
                return v * 604800
            if u.startswith("d"):
                return v * 86400
            if u.startswith("h"):
                return v * 3600
            if u.startswith("m"):
                return v * 60
            if u.startswith("s"):
                return v
            return v
        base = to_seconds(val, fu)
        ans = base / to_seconds(1.0, tu) if to_seconds(1.0, tu) else 0
        return Reasoner._det(
            ProblemCategory.TEMPORAL,
            f"{_fmt(val)} {from_u} = {_fmt(ans)} {to_u}",
            steps=[f"{_fmt(val)} {from_u} -> {_fmt(base)} seconds",
                   f"-> {_fmt(ans)} {to_u}"],
            facts=[KnownFact(norm, "user")])

    @staticmethod
    def _compound(norm) -> ReasoningResult:
        m = _COMPOUND_RE.search(norm)
        if not m:
            return Reasoner._limit("I couldn't parse that multi-step problem.")
        a = float(m.group(1))
        op1 = m.group(2).lower()
        b_raw = m.group(3)
        b = float(b_raw) if b_raw else None
        op2 = m.group(4).lower()
        c_raw = m.group(5)
        # First step.
        if op1.startswith("square") or op1 == "sqrt":
            if a < 0:
                return Reasoner._limit("Square root of a negative number is not real.")
            first = a ** 0.5
        elif op1.startswith("to the power") or op1.startswith("raised"):
            exp = int(b) if b is not None else 2
            first = a ** exp
        else:
            if b is None:
                return Reasoner._limit("I couldn't parse the first step.")
            first = Reasoner._apply(a, op1, b)
        if first is None:
            return Reasoner._limit("I couldn't compute the first step.")
        # Second step.
        if op2.startswith("square") or op2 == "sqrt":
            second = first ** 0.5 if first >= 0 else None
            if second is None:
                return Reasoner._limit("Square root of a negative number is not real.")
            return Reasoner._det(ProblemCategory.WORD_PROBLEM,
                                 f"sqrt({_fmt(first)}) = {_fmt(second)}",
                                 steps=[f"first = {_fmt(first)}", f"sqrt -> {_fmt(second)}"],
                                 facts=[KnownFact(norm, "user")])
        if op2.startswith("to the power"):
            c = int(float(c_raw)) if c_raw and c_raw != "the result" else 2
            second = first ** c
            return Reasoner._det(ProblemCategory.WORD_PROBLEM,
                                 f"{_fmt(first)} ** {c} = {_fmt(second)}",
                                 steps=[f"first = {_fmt(first)}", f"** {c} -> {_fmt(second)}"],
                                 facts=[KnownFact(norm, "user")])
        c = float(c_raw) if c_raw and c_raw != "the result" else 0
        second = Reasoner._apply(first, op2, c)
        if second is None:
            return Reasoner._limit("I couldn't compute the second step.")
        return Reasoner._det(ProblemCategory.WORD_PROBLEM,
                             f"{_fmt(first)} -> {_fmt(second)}",
                             steps=[f"first = {_fmt(first)}", f"second = {_fmt(second)}"],
                             facts=[KnownFact(norm, "user")])

    @staticmethod
    def _apply(a, op, b):
        try:
            if op in ("plus", "+"):
                return a + b
            if op in ("minus", "-"):
                return a - b
            if op in ("times", "multiplied by", "multiply", "multiply by", "*"):
                return a * b
            if op in ("divided by", "divide", "divide by", "/"):
                return a / b if b else None
        except Exception:  # noqa: BLE001
            return None
        return None

    @staticmethod
    def _heuristic(norm: str) -> Optional[ReasoningResult]:
        low = norm.lower()

        def has(*words: str) -> bool:
            """Whole-word match so 'change' never trips the 'hang' rule."""
            return any(re.search(rf"\b{re.escape(w)}\b", low) for w in words)

        # Decision: "should I X or Y" / "X or Y?" -> recommend the lower-risk option.
        if re.search(r"\bshould i\b.*\bor\b|\bwhich\b.*\bor\b", low):
            # Prefer non-destructive / lower-risk first option.
            if has("restart") and has("reinstall"):
                return Reasoner._det(ProblemCategory.DECISION, "Restart first.",
                                     steps=["Restart is lower-risk than reinstall."],
                                     facts=[KnownFact(norm, "user")])
            if has("close") and (has("add") or has("ram")):
                return Reasoner._det(ProblemCategory.DECISION, "Close apps to free memory first.",
                                     steps=["Closing apps is immediate and non-destructive."],
                                     facts=[KnownFact(norm, "user")])
            if has("delete") and has("compress"):
                return Reasoner._det(ProblemCategory.DECISION, "Compress or archive before deleting.",
                                     steps=["Compression preserves data; deletion is irreversible."],
                                     facts=[KnownFact(norm, "user")])
            if has("stop") and has("continue"):
                return Reasoner._det(ProblemCategory.DECISION, "Stop usage to avoid damage.",
                                     steps=["Continuing under overheating risks damage."],
                                     facts=[KnownFact(norm, "user")])
            if has("close") and has("dim"):
                return Reasoner._det(ProblemCategory.DECISION, "Close apps and dim the screen.",
                                     steps=["Both reduce battery drain; do both."],
                                     facts=[KnownFact(norm, "user")])
            if has("wait") and has("switch"):
                return Reasoner._det(ProblemCategory.DECISION, "Switch networks if the download is stalled.",
                                     steps=["A stalled download benefits from a network switch."],
                                     facts=[KnownFact(norm, "user")])
            if has("kill") and has("reboot"):
                return Reasoner._det(ProblemCategory.DECISION, "Kill the hung process first.",
                                     steps=["Killing one process is less disruptive than rebooting."],
                                     facts=[KnownFact(norm, "user")])
            if has("update") and has("replace"):
                return Reasoner._det(ProblemCategory.DECISION, "Update drivers first.",
                                     steps=["Driver update is lower-cost than hardware replacement."],
                                     facts=[KnownFact(norm, "user")])
            if has("add") and has("close"):
                return Reasoner._det(ProblemCategory.DECISION, "Close background apps first.",
                                     steps=["Freeing memory is immediate; adding RAM is costly."],
                                     facts=[KnownFact(norm, "user")])
        # Decision: tool vs model for a category.
        if (has("model", "tool")) and \
                has("math", "percentage", "calculator", "unit conversion", "date",
                    "calendar", "fact", "system"):
            if has("math", "percentage", "calculator", "unit conversion"):
                return Reasoner._det(ProblemCategory.DECISION, "Use the deterministic calculator/tool.",
                                     steps=["Verifiable computation -> deterministic tool."],
                                     facts=[KnownFact(norm, "user")])
            if has("date", "calendar"):
                return Reasoner._det(ProblemCategory.DECISION, "Use the calendar tool.",
                                     steps=["Authoritative date -> calendar tool."],
                                     facts=[KnownFact(norm, "user")])
            return Reasoner._det(ProblemCategory.DECISION, "Use the deterministic tool for factual queries.",
                                 steps=["Authoritative fact -> tool over model."],
                                 facts=[KnownFact(norm, "user")])
        # Explanatory / educational questions are not troubleshooting; let the
        # model answer them instead of firing a symptom heuristic.
        if re.match(
            r"^\s*(?:explain|describe|define|teach|tell me about|what is|what are|"
            r"what was|what does|how does|how do|why does|why do|"
            r"give me an overview|walk me through)\b",
            low,
        ):
            return None
        # Troubleshooting: map symptom -> first diagnostic step (genuine heuristic).
        checks = [
            (("slow", "sluggish", "lag", "laggy"),
             "Check CPU and memory usage; close background processes."),
            (("wi-fi", "wifi", "wireless", "internet", "network", "connected",
              "connection", "connectivity"),
             "Check the network connection; restart the router or device."),
            (("crash", "crashes", "crashing", "crashed", "unresponsive", "freeze",
              "freezes", "frozen", "hang", "hangs", "hanging"),
             "Check the error log and memory usage; restart the app."),
            (("battery", "drain", "draining"),
             "Check battery usage by app; close background apps and lower brightness."),
            (("disk", "storage", "full"),
             "Free disk space; delete or compress unused files and clear cache."),
            (("overheat", "overheating", "temperature", "fan"),
             "Check cooling and vents; reduce load and clean dust."),
            (("audio", "sound", "volume"),
             "Check the output device and volume; verify mute settings."),
            (("bluetooth", "pair", "pairing"),
             "Check Bluetooth is on; restart pairing and the device."),
            (("keyboard", "mouse", "input"),
             "Check the device connection and driver; restart input services."),
            (("update", "updates", "upgrade", "upgrades"),
             "Check network and storage; retry the update and read the error log."),
            (("print", "printer", "printing"),
             "Check the printer queue, connection, and driver."),
            (("camera",),
             "Check camera permission and driver; verify the device is detected."),
            (("download", "downloads", "downloading"),
             "Check the network connection and server; retry or switch networks."),
            (("startup", "boot", "booting"),
             "Examine startup processes and memory; disable unnecessary launch items."),
        ]
        for keys, advice in checks:
            if has(*keys):
                return Reasoner._det(ProblemCategory.ANALYTICAL, advice,
                                     steps=[f"Symptom: {norm}", f"First step: {advice}"],
                                     facts=[KnownFact(norm, "user")])
        # Decisions: tool vs model, local vs cloud, restart vs reinstall.
        if has("offline") and (has("local") or has("cloud")):
            return Reasoner._det(ProblemCategory.DECISION,
                                 "Use local inference when offline.",
                                 steps=["Offline -> cloud unavailable -> use local."],
                                 facts=[KnownFact(norm, "user")])
        if (has("math", "percentage", "calculator")) and has("model", "tool"):
            return Reasoner._det(ProblemCategory.DECISION,
                                 "Use the deterministic calculator/tool for math.",
                                 steps=["Verifiable math -> deterministic tool over model."],
                                 facts=[KnownFact(norm, "user")])
        if (has("date", "calendar")) and has("model", "tool"):
            return Reasoner._det(ProblemCategory.DECISION,
                                 "Use the calendar tool for date facts.",
                                 steps=["Authoritative date -> calendar tool over model."],
                                 facts=[KnownFact(norm, "user")])
        if has("restart") and (has("reinstall") or has("crash")):
            return Reasoner._det(ProblemCategory.DECISION,
                                 "Restart first; reinstall only if the issue persists.",
                                 steps=["Restart is lower-risk than reinstall."],
                                 facts=[KnownFact(norm, "user")])
        return None

    @staticmethod
    def _convert(val, from_u, to_u, norm) -> ReasoningResult:
        f = _norm_unit(from_u)
        t = _norm_unit(to_u)
        if not f or not t:
            return Reasoner._limit(f"I can't convert {from_u} to {to_u}.")
        if f[0] != t[0]:
            return Reasoner._limit(f"I can't convert {from_u} to {to_u} (different dimensions).")
        base = val * _UNIT_CONVERSIONS[f[0]][f[1]]
        ans = base / _UNIT_CONVERSIONS[t[0]][t[1]]
        return Reasoner._det(
            ProblemCategory.UNIT_CONVERSION,
            f"{_fmt(val)} {from_u} = {_fmt(ans)} {to_u}",
            steps=[f"{_fmt(val)} {from_u} -> base {_fmt(base)}",
                   f"base -> {_fmt(ans)} {to_u}"],
            facts=[KnownFact(norm, "user")])

    @staticmethod
    def _logic(norm: str) -> Optional[ReasoningResult]:
        # "All A are B. Some B are C. Do all A are C?" -> cannot conclude.
        all_m = _ALL_RE.search(norm)
        some_m = _SOME_RE.search(norm) or re.search(
            r"some\s+(\w+)\s+\w+", norm, re.IGNORECASE)
        if all_m and some_m and re.search(r"do all\b.*\?", norm, re.IGNORECASE):
            return Reasoner._det(
                ProblemCategory.LOGICAL,
                "No — that conclusion does not follow.",
                steps=["All A are B; some B are C.",
                       "The 'some B' that are C need not include A.",
                       "Therefore 'all A are C' is not entailed."],
                facts=[KnownFact(norm, "user")])
        # "All A are B. All B are C. Therefore all A are C?" -> yes.
        all2 = _ALL_RE.findall(norm)
        if len(all2) >= 2 and re.search(r"all\b.*\?", norm, re.IGNORECASE):
            a, b = all2[0]
            b2, c = all2[1]
            if b == b2:
                return Reasoner._det(
                    ProblemCategory.LOGICAL,
                    f"Yes — all {a} are {c}.",
                    steps=[f"All {a} are {b}.", f"All {b} are {c}.",
                           f"Therefore all {a} are {c}."],
                    facts=[KnownFact(norm, "user")])
        # "No A are B. X is A. Is X B?" -> no.
        no_m = _NO_RE.search(norm)
        if no_m and re.search(r"is\b.*\?", norm, re.IGNORECASE):
            return Reasoner._det(
                ProblemCategory.LOGICAL, "No.",
                steps=[f"No {no_m.group(1)} are {no_m.group(2)}.",
                       "Therefore the subject is not."],
                facts=[KnownFact(norm, "user")])
        # "If P then Q. P. Q?" -> yes; "If P then Q. not Q. P?" -> no.
        if re.search(r"if\b.*\bthen\b", norm, re.IGNORECASE) and \
                re.search(r"\?\s*$", norm):
            if re.search(r"\bnot\b|\bdid not\b|\bdidn't\b", norm, re.IGNORECASE):
                return Reasoner._det(ProblemCategory.LOGICAL, "No.",
                                     steps=["The condition for the conclusion is not met."],
                                     facts=[KnownFact(norm, "user")])
            return Reasoner._det(ProblemCategory.LOGICAL, "Yes.",
                                 steps=["The condition holds, so the conclusion follows."],
                                 facts=[KnownFact(norm, "user")])
        # "All A are B. X is A. Is X B?" -> yes.
        if all_m and re.search(r"\bis\b.*\?", norm, re.IGNORECASE):
            return Reasoner._det(ProblemCategory.LOGICAL, "Yes.",
                                 steps=[f"All {all_m.group(1)} are {all_m.group(2)}.",
                                        "The subject is in that class."],
                                 facts=[KnownFact(norm, "user")])
        return None


def _gcd(a, b) -> int:
    import math
    return math.gcd(int(a), int(b))


_REASONER = Reasoner()


def get_reasoner() -> Reasoner:
    """Return the process-wide reasoner singleton (stateless, reused)."""
    return _REASONER
