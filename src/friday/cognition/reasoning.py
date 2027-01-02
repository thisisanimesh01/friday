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
import statistics
import time
from dataclasses import replace
from decimal import Decimal, localcontext
from fractions import Fraction
from typing import Optional

from friday.cognition.reasoning_contracts import (
    CalculationContext,
    KnownFact,
    ProblemCategory,
    ReasoningResult,
    ResultQuality,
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
        "lb": 453.59237, "lbs": 453.59237, "pounds": 453.59237, "pound": 453.59237,
        "oz": 28.349523125, "ounces": 28.349523125, "ounce": 28.349523125,
    },
    "volume": {
        "l": 1.0, "liters": 1.0, "litres": 1.0, "liter": 1.0, "litre": 1.0,
        "ml": 0.001, "milliliters": 0.001, "millilitres": 0.001,
        "gal": 3.785411784, "gallons": 3.785411784, "gallon": 3.785411784,
        "qt": 0.946352946, "quarts": 0.946352946, "quart": 0.946352946,
        "cup": 0.2365882365, "cups": 0.2365882365,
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


# Exact arithmetic uses the same SafeCalculator AST as the released calculator.
_NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
_ATOM = rf"{_NUMBER}(?:\s*/\s*{_NUMBER})?"
_CALC_REQUEST = re.compile(r"^(?:calculate|compute|evaluate|solve)\s+", re.I)
_CALC_LEAD = re.compile(r"^(?:what is|what's|calculate|compute|evaluate|solve)\s+", re.I)
_MATH_EXPR = re.compile(r"[0-9+*/().^%\s-]+|sqrt\s*\([0-9+*/().^%\s-]+\)")
_AGGREGATE = re.compile(r"(mean|average|median|min(?:imum)?|max(?:imum)?) (?:of )?(.+)")
_COMPARE = re.compile(rf"(?:compare ({_ATOM}) (?:and|with) ({_ATOM})|({_ATOM})\s*(<=|>=|==|<|>)\s*({_ATOM}))")
_PERCENT_EXACT = re.compile(rf"({_NUMBER})\s*(?:%|percent)\s+of\s+({_ATOM})")
_PERCENT_OF_BASE = re.compile(rf"({_ATOM}) (?:ka|का|के) ({_NUMBER})\s*(?:%|percent|प्रतिशत)(?: (?:kitna hai|kitna|कितना है|कितना))?")
_PERCENT_CHANGE = re.compile(rf"percentage change from ({_ATOM}) to ({_ATOM})")
_ADJUST = re.compile(rf"(?:add|increase) ({_ATOM}) by ({_NUMBER})%|(?:add) ({_NUMBER})% to ({_ATOM})")
_REDUCE = re.compile(rf"(?:subtract|decrease) ({_ATOM}) by ({_NUMBER})%|(?:subtract) ({_NUMBER})% from ({_ATOM})")
_TAX = re.compile(rf"({_ATOM}) (including|before) ({_NUMBER})% tax|({_NUMBER})% discount (?:on|off) ({_ATOM})")
_HINDI_ADJUST = re.compile(rf"({_ATOM}) (?:में|mein) ({_NUMBER})\s*(?:%|percent|प्रतिशत) (जो[ड़ड]़?|घटा|jod|ghata)(?: (?:दो|do))?")
_FOLLOW_UP = re.compile(
    rf"(?:(subtract) (that|the result|{_ATOM}) from (the original amount|the result|that)|"
    rf"(divide|multiply) (the result|the original amount|that) by ({_ATOM})|"
    rf"(add) ({_ATOM}) to (the result|the original amount|that)|"
    rf"(?:(?:पिछले (?:जवाब|परिणाम) को)|(?:(?:pichle jawab|result) ko)) ({_ATOM}) (?:से|se) "
    rf"(भाग|गुणा|divide|multiply)(?: करो| दो| karo| do)?)"
)
_FOLLOW_CUE = re.compile(r"^(?:add|subtract|divide|multiply)\b.{0,140}\b(?:the original amount|the result|that)\b|^पिछले (?:जवाब|परिणाम)\b")
_CONVERSION_EXACT = re.compile(
    rf"(?:convert )?({_ATOM})\s*(°?[A-Za-z][A-Za-z0-9²³]*)\s+(?:to|in|into)\s+(°?[A-Za-z][A-Za-z0-9²³]*)",
    re.I,
)
_CONVERSION_HINGLISH = re.compile(rf"({_ATOM})\s*(°?[A-Za-z][A-Za-z0-9²³]*)\s+ko\s+(°?[A-Za-z][A-Za-z0-9²³]*) mein convert karo", re.I)
_CURRENCIES = frozenset("usd eur inr gbp jpy cad aud chf cny dollar dollars rupee rupees euro euros yen sterling".split())
_RATE_ONLY = re.compile(r"(?:convert |(?:what is the )?exchange rate (?:for |from )?)([a-z]{3,8}) (?:to|in) ([a-z]{3,8})", re.I)
_DATA_FACTORS = dict(zip(
    ("B", "KB", "MB", "GB", "TB", "KiB", "MiB", "GiB", "TiB"),
    (1, 1000, 1000**2, 1000**3, 1000**4, 1024, 1024**2, 1024**3, 1024**4),
))
_AREA_FACTORS = {"m2": 1, "km2": 10**6, "cm2": Fraction(1, 10**4), "ft2": Fraction("0.09290304")}
_TEMPERATURES = {"c": "c", "celsius": "c", "f": "f", "fahrenheit": "f", "k": "k", "kelvin": "k"}
_SMALL_WORDS = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), range(20)))
_SMALL_WORDS.update(zip("शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ek do teen char paanch chhe saat aath nau dus".split(),
                        (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10)))
_TENS_WORDS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))
_WORD_NUMBER = re.compile(
    rf"(?<![\w\u0900-\u097f])(?:({'|'.join(_TENS_WORDS)})(?:[- ]({'|'.join(tuple(_SMALL_WORDS)[1:10])}))?"
    rf"|({'|'.join(_SMALL_WORDS)}))(?![\w\u0900-\u097f])"
)
_LOCAL_REFERENCE = re.compile(r"^(?:ab |अब )?(?:isme|ismein|isse|isko|ise|इसमें|इसमे|इससे|इसको|इसे) ")
_LOCAL_OPS = {
    word: operation
    for operation, forms in {
        "add": "add plus jod jodo जोड़ जोड़ो जोड जोडो प्लस एड ऐड एड़ ऐड़ एड़ ऐड़",
        "subtract": "subtract minus ghata ghatao घटा घटाओ माइनस सब्ट्रैक्ट सबट्रैक्ट",
        "multiply": "multiply times guna गुणा गुना मल्टिप्लाई मल्टीप्लाई",
        "divide": "divide bhaag bhag भाग डिवाइड डिवाईड",
    }.items()
    for word in forms.split()
}
_LOCAL_CHANGE = re.compile(
    rf"({_ATOM})(?:\s*(%|percent|प्रतिशत|परसेंट|पर्सेंट))?(?: se| से)? "
    rf"({'|'.join(_LOCAL_OPS)})(?: karo| करो)?"
)
_WORD_OP = re.compile(r"\b(plus|minus|times|multiplied by|divided by|to the power of|negative)\b")
_WORD_SYMBOL = {"plus": "+", "minus": "-", "times": "*", "multiplied by": "*",
                "divided by": "/", "to the power of": "^", "negative": "-"}


def _quantities(text: str) -> str:
    def replace(match):
        tens, units, small = match.groups()
        return str(_TENS_WORDS[tens] + _SMALL_WORDS.get(units, 0) if tens else _SMALL_WORDS[small])

    return _WORD_NUMBER.sub(replace, text)


def _numeric(value, *, original=None, category=ProblemCategory.ARITHMETIC, suffix="") -> ReasoningResult:
    if isinstance(value, Fraction) and max(value.numerator.bit_length(), value.denominator.bit_length()) > 3322:
        raise ValueError("Calculation exceeds numeric limits")
    if isinstance(value, float):
        return ReasoningResult(category, Strategy.DETERMINISTIC, f"Approximately {value:.12g}{suffix}.",
                               verified=True, quality=ResultQuality.ROUNDED)
    value = Fraction(value)
    rendered = str(value)
    if value.denominator != 1:
        with localcontext() as ctx:
            ctx.prec = 12
            preview = Decimal(value.numerator) / Decimal(value.denominator)
        if Fraction(preview) == value:
            rendered = format(preview, "f")
        else:
            rendered = f"{value} (approximately {preview:.12g})"
    return ReasoningResult(category, Strategy.DETERMINISTIC, rendered + suffix,
                           verified=True, quality=ResultQuality.EXACT, value=value, original=original, unit=suffix.strip())


def _reply(quality: ResultQuality, answer: str, category=ProblemCategory.ARITHMETIC) -> ReasoningResult:
    exact = quality == ResultQuality.EXACT
    strategy = Strategy.DETERMINISTIC if exact else Strategy.CLARIFY if quality == ResultQuality.AMBIGUOUS else Strategy.LIMITATION
    return ReasoningResult(category, strategy, answer, verified=exact, quality=quality)


def _conversion(raw, value, source, target) -> ReasoningResult | None:
    category = ProblemCategory.UNIT_CONVERSION
    if source.lower() in _CURRENCIES or target.lower() in _CURRENCIES:
        return _reply(ResultQuality.EXTERNAL_EVIDENCE, "A currency conversion needs a current exchange rate.", category)
    if source in _DATA_FACTORS and target in _DATA_FACTORS:
        answer = value * _DATA_FACTORS[source] / _DATA_FACTORS[target]
    elif (src := _TEMPERATURES.get(source.lower().lstrip("°"))) and (dst := _TEMPERATURES.get(target.lower().lstrip("°"))):
        celsius = (value - 32) * Fraction(5, 9) if src == "f" else value - Fraction("273.15") if src == "k" else value
        if celsius < -Fraction("273.15"):
            return _reply(ResultQuality.INVALID, "That temperature is below absolute zero.", category)
        answer = celsius * Fraction(9, 5) + 32 if dst == "f" else celsius + Fraction("273.15") if dst == "k" else celsius
    elif (area_from := _AREA_FACTORS.get(source.lower().replace("²", "2"))) and (area_to := _AREA_FACTORS.get(target.lower().replace("²", "2"))):
        answer = value * area_from / area_to
    else:
        lhs, rhs = _norm_unit(source), _norm_unit(target)
        calendar_units = {"month": 30, "year": 365, "decade": 3650, "century": 36500}
        source_scale = calendar_units.get(source.casefold().rstrip("s"))
        target_scale = calendar_units.get(target.casefold().rstrip("s"))
        if source_scale and target_scale:
            calendar_months = {30: 1, 365: 12, 3650: 120, 36500: 1200}
            return _numeric(value * calendar_months[source_scale] / calendar_months[target_scale],
                            category=category, suffix=f" {target}")
        if (source_scale or target_scale) and (source_scale or lhs and lhs[0] == "time") and (target_scale or rhs and rhs[0] == "time"):
            scale_from = source_scale or Fraction(str(_UNIT_CONVERSIONS["time"][lhs[1]])) / 86400
            scale_to = target_scale or Fraction(str(_UNIT_CONVERSIONS["time"][rhs[1]])) / 86400
            estimate = float(value * Fraction(scale_from) / Fraction(scale_to))
            return _reply(ResultQuality.ESTIMATE, f"About {estimate:.12g} {target}, using 30-day months and 365-day years.", category)
        if not lhs or not rhs:
            if raw.casefold().startswith("convert ") or lhs or rhs or source in _DATA_FACTORS or target in _DATA_FACTORS:
                return _reply(ResultQuality.UNSUPPORTED, "I can’t convert those units. Please check the unit names and dimensions.", category)
            return None
        if lhs[0] != rhs[0]:
            return _reply(ResultQuality.UNSUPPORTED, "Those units measure different quantities.", category)
        # Normalize the released factors to decimals before dividing.
        scales = _UNIT_CONVERSIONS[lhs[0]]
        answer = value * Fraction(str(scales[lhs[1]])) / Fraction(str(scales[rhs[1]]))
    return _numeric(answer, category=category, suffix=f" {target}")


def _follow_up(match, context: CalculationContext | None, now: float) -> ReasoningResult:
    sub, amount, base, op, ref, operand, add, summand, dest, hindi_operand, hindi_op = match.groups()
    if not context or now >= context.expires_at:
        return _reply(ResultQuality.AMBIGUOUS, "Which number should I use? Give it explicitly or repeat the calculation.")
    original = context.original
    ref = base or ref or dest
    current = original if ref == "the original amount" else context.value
    if current is None:
        return _reply(ResultQuality.AMBIGUOUS, "Which original amount do you mean?")
    if context.unit and (sub or add):
        return _reply(ResultQuality.AMBIGUOUS, "Which unit should I use?")
    if sub:
        result = current - (context.value if amount in {"that", "the result"} else _fraction(amount))
    elif add:
        result = current + _fraction(summand)
    else:
        factor = _fraction(operand or hindi_operand)
        result = current * factor if op == "multiply" or hindi_op in {"गुणा", "multiply"} else current / factor
    answer = _numeric(result, original=original, suffix=" " + context.unit if context.unit else "")
    return replace(answer, context_deadline=context.expires_at)


def _fraction(text: str) -> Fraction:
    left, sep, right = text.partition("/")
    return Fraction(left.strip()) / Fraction(right.strip()) if sep else Fraction(left.strip())


def _is_exact_request(text: str) -> bool:
    return bool(_CALC_REQUEST.match(text) or _FOLLOW_CUE.search(text))


_RECALL_REFERENCES = {"that", "the result", "it", "the answer", "the value"}


def _recall_previous_result(text: str, context: CalculationContext) -> Optional[str]:
    """Return the remembered result when ``text`` asks for it.

    General recall of a previous calculation: "that", "the result",
    "it", or a whole-turn request such as "what is 4?" (when the
    remembered result is 4) all resolve to the remembered value.
    Any other request is left to the existing bounded reasoning rules.
    """
    if time.monotonic() > context.expires_at:
        return None
    lower = " ".join(text.strip().rstrip("!?").split()).casefold()
    if lower in _RECALL_REFERENCES:
        return str(context.value)
    whole = re.fullmatch(r"(?:what is|what's|calculate|compute)\s+([0-9]+(?:\.[0-9]+)?)", lower)
    if whole is None:
        whole = re.fullmatch(r"and what about\s+([0-9]+(?:\.[0-9]+)?)", lower)
    if whole is None:
        return None
    try:
        if Fraction(whole.group(1)) == context.value:
            return str(context.value)
    except (ValueError, ZeroDivisionError):
        return None
    return None


class Reasoner:
    """Deterministic-first, bounded reasoner. Stateless and reused."""

    def reason_explicit(
        self, text: str, *, context: CalculationContext | None = None, now: float = 0.0, clock=None,
    ) -> ReasoningResult | None:
        """Handle whole-turn numerical requests before semantic or model routing."""
        if len(text) > 384:
            if _is_exact_request(text[:160]) or re.fullmatch(r"[0-9+*/().^% -]+", text[:160]):
                return _reply(ResultQuality.INVALID, "That calculation is too long. Please give me a shorter expression.")
            return None
        raw = " ".join(_translate_digits(text).strip().rstrip("!?।").split())
        raw = raw.rstrip(".") if raw.endswith(".") else raw
        if not raw:
            return None
        if context is not None and (recall := _recall_previous_result(raw, context)) is not None:
            return _reply(ResultQuality.EXACT, recall, ProblemCategory.ARITHMETIC)
        lower = raw.casefold()
        if (rate := _RATE_ONLY.fullmatch(lower)) and all(unit in _CURRENCIES for unit in rate.groups()):
            return _reply(ResultQuality.EXTERNAL_EVIDENCE, "A currency conversion needs a current exchange rate.", ProblemCategory.UNIT_CONVERSION)
        # Ordinary turns avoid the numeric grammars and number-word substitutions.
        if not any(char.isdecimal() for char in lower) and not (
            _CALC_LEAD.match(lower) or _FOLLOW_CUE.search(lower)
            or _LOCAL_REFERENCE.match(lower)
            or " में कितने " in lower or " से गुणा " in lower or _WORD_OP.search(lower) or lower.startswith(("convert ", "average of ", "now ", "show steps", "square root ", "mean of ", "median of ", "compare "))
        ):
            return None
        from friday.time_date import calculate_calendar

        if calendar_result := calculate_calendar(raw, clock=clock):
            status, answer = calendar_result
            return _reply(ResultQuality(status), answer, ProblemCategory.TEMPORAL)

        if re.search(r"(?<![0-9])[0-9]{61,}", lower):
            return _reply(ResultQuality.INVALID, "That number is too large for a bounded calculation.") if _is_exact_request(lower) or _MATH_EXPR.fullmatch(lower) else None

        show_steps = lower.startswith("show steps for ") or lower.endswith(" step by step")
        lower = lower.removeprefix("show steps for ").removesuffix(" step by step")
        phrase = _quantities(lower.removeprefix("now "))
        phrase = _CALC_LEAD.sub("", phrase, count=1)
        if re.fullmatch(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{4}", phrase):
            return _reply(ResultQuality.AMBIGUOUS, "Is that a date? Please use YYYY-MM-DD or parentheses for arithmetic.")
        if re.match(r"(?:what is|calculate|compute|what's) ", lower) and re.search(
            r"\b(?:(?:current |live |latest )?(?:stock|share) price|current exchange rate)\b", lower
        ):
            return _reply(ResultQuality.EXTERNAL_EVIDENCE, "I need current market evidence for that calculation.")
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", phrase):
            return _reply(ResultQuality.AMBIGUOUS, "That looks like a date. What date calculation would you like?")
        try:
            if hindi := re.fullmatch(rf"({_ATOM}) को ({_ATOM}) से (गुणा|भाग) करो", phrase):
                a, b = map(_fraction, hindi.groups()[:2])
                return _numeric(a * b if hindi[3] == "गुणा" else a / b)
            if duration := re.fullmatch(rf"({_ATOM}) (घंटे|घंटों|दिन|मिनट) में कितने (मिनट|सेकंड|घंटे)(?: होते हैं)?", phrase):
                scales = {"दिन": 86400, "घंटे": 3600, "घंटों": 3600, "मिनट": 60, "सेकंड": 1}
                return _numeric(_fraction(duration[1]) * scales[duration[2]] / scales[duration[3]],
                                suffix=" " + duration[3], category=ProblemCategory.UNIT_CONVERSION)
            # Normalize bounded continuations into the existing arithmetic grammar.
            if change := re.fullmatch(rf"({_ATOM}) (plus|minus) ({_NUMBER}) ?(?:percent|%)", phrase):
                verb = "increase" if change[2] == "plus" else "decrease"
                phrase = f"{verb} {change[1]} by {change[3]}%"
            if lower.startswith("now ") and (short := re.fullmatch(rf"(add|subtract) ({_ATOM})", phrase)):
                phrase += " to that" if short[1] == "add" else " from that"
            if ref := _LOCAL_REFERENCE.match(lower):
                # Strip the imperative before number normalization ("do" also means two).
                tail = lower[ref.end():]
                tail = re.sub(r" (?:kar do|कर दो|do|दो)$", "", tail)
                normalized = _quantities(tail)
                local = _LOCAL_CHANGE.fullmatch(normalized)
                if local:
                    amount, percent, token = local.groups()
                    op = _LOCAL_OPS[token]
                    if percent:
                        if op not in {"add", "subtract"} or not context or now >= context.expires_at:
                            return _reply(ResultQuality.AMBIGUOUS, "Which base and percentage change should I use?")
                        delta = context.value * _fraction(amount) / 100
                        value = context.value + delta if op == "add" else context.value - delta
                        answer = _numeric(value, original=context.original,
                                          suffix=" " + context.unit if context.unit else "")
                        return replace(answer, context_deadline=context.expires_at)
                    if op in {"multiply", "divide"}:
                        phrase = f"{op} that by {amount}"
                    else:
                        phrase = f"add {amount} to that" if op == "add" else f"subtract {amount} from that"
                elif (set(tail.split()) & _LOCAL_OPS.keys()
                      and (re.search(r"[0-9]", normalized) or tail.split()[0] in _LOCAL_OPS)):
                    return _reply(ResultQuality.AMBIGUOUS, "Which number and operation should I use?")
            if unit := re.fullmatch(r"convert (?:that|it|the result) (?:into|to) ([a-z]+)", phrase):
                if not context or now >= context.expires_at or not context.unit:
                    return _reply(ResultQuality.AMBIGUOUS, "Which value and source unit should I use?")
                result = _conversion(raw, context.value, context.unit, unit[1])
                if result and result.quality != ResultQuality.EXTERNAL_EVIDENCE:
                    return replace(result, context_deadline=context.expires_at)
                return _reply(ResultQuality.UNSUPPORTED, "Please specify compatible units.")
            percent_ref = re.fullmatch(rf"({_NUMBER})\s*(?:%|percent) of (?:that|the result|it)", phrase)
            quantity_ref = re.fullmatch(rf"add ({_ATOM}) ([a-z]+) to (?:that|the result|it)", phrase)
            if percent_ref or quantity_ref:
                if not context or now >= context.expires_at:
                    return _reply(ResultQuality.AMBIGUOUS, "Which number should I use?")
                suffix = " " + context.unit if context.unit else ""
                if percent_ref:
                    result = _numeric(context.value * _fraction(percent_ref[1]) / 100, original=context.value, suffix=suffix)
                    return replace(result, context_deadline=context.expires_at)
                source = _norm_unit(quantity_ref[2])
                target = _norm_unit(context.unit)
                if not source or not target or source[0] != target[0]:
                    return _reply(ResultQuality.UNSUPPORTED, "Please use compatible units.")
                delta = _conversion(raw, _fraction(quantity_ref[1]), quantity_ref[2], context.unit)
                return replace(_numeric(context.value + delta.value, suffix=suffix), context_deadline=context.expires_at)
            if re.match(r"^(?:add|subtract|multiply|divide) ", phrase):
                phrase = re.sub(r"\bit\b", "that", phrase)
            if follow := _FOLLOW_UP.fullmatch(phrase):
                return _follow_up(follow, context, now)
            if _FOLLOW_CUE.search(phrase):
                return _reply(ResultQuality.AMBIGUOUS, "Please specify the operation and the number it should use.")
            if match := _CONVERSION_HINGLISH.fullmatch(raw) or _CONVERSION_EXACT.fullmatch(_quantities(raw) if any(c.isdecimal() for c in raw) else phrase):
                return _conversion(raw, _fraction(match[1]), match[2], match[3])
            if match := _PERCENT_EXACT.fullmatch(phrase):
                percent, original = map(_fraction, match.groups())
                result = _numeric(original * percent / 100, original=original)
                return replace(result, answer=f"{match[1]} * {match[2]} / 100 = {result.answer}")
            if match := _PERCENT_OF_BASE.fullmatch(phrase):
                original, percent = map(_fraction, match.groups())
                return _numeric(original * percent / 100, original=original)
            if _PERCENT_EXACT.match(phrase) or _PERCENT_OF_BASE.match(phrase):
                return _reply(ResultQuality.AMBIGUOUS, "Please give the percentage and its base as a separate calculation.")
            if match := _PERCENT_CHANGE.fullmatch(phrase):
                before, after = map(_fraction, match.groups())
                if before <= 0:
                    return _reply(ResultQuality.INVALID, "Percentage change here needs a positive starting value.")
                return _numeric((after - before) / before * 100, suffix="%")
            for pattern, direction in ((_ADJUST, 1), (_REDUCE, -1)):
                if match := pattern.fullmatch(phrase):
                    a, b, c, d = match.groups()
                    original, percent = (_fraction(a), _fraction(b)) if a else (_fraction(d), _fraction(c))
                    return _numeric(original * (1 + direction * percent / 100), original=original)
            if match := _HINDI_ADJUST.fullmatch(lower):
                original, percent = map(_fraction, match.groups()[:2])
                direction = -1 if match[3] in {"घटा", "ghata"} else 1
                return _numeric(original * (1 + direction * percent / 100), original=original)
            if match := _TAX.fullmatch(phrase):
                a, direction, b, discount, base = match.groups()
                if discount is not None:
                    rate, original = _fraction(discount), _fraction(base)
                    if not 0 <= rate <= 100:
                        return _reply(ResultQuality.INVALID, "Use a discount from 0% to 100%.")
                    return _numeric(original * (1 - rate / 100), original=original)
                original, rate = _fraction(a), _fraction(b)
                if rate < 0:
                    return _reply(ResultQuality.INVALID, "Use a nonnegative tax rate.")
                factor = 1 + rate / 100
                return _numeric(original / factor if direction == "including" else original * factor, original=original)
            if match := _COMPARE.fullmatch(phrase):
                first, second, a, op, b = match.groups()
                lhs, rhs = _fraction(first or a), _fraction(second or b)
                relation = "equals" if lhs == rhs else "is less than" if lhs < rhs else "is greater than"
                if op:
                    valid = {"<": lhs < rhs, ">": lhs > rhs, "<=": lhs <= rhs, ">=": lhs >= rhs, "==": lhs == rhs}[op]
                    return _reply(ResultQuality.EXACT, "Yes." if valid else "No.")
                return _reply(ResultQuality.EXACT, f"{lhs} {relation} {rhs}.")
            if match := _AGGREGATE.fullmatch(phrase):
                if re.search(r"\b[0-9]{1,3},[0-9]{3}\b", match[2]):
                    return _reply(ResultQuality.AMBIGUOUS, "Please separate the numbers with comma and space, and omit digit grouping.")
                items = re.split(r"\s*,\s*|\s+and\s+", match[2])
                if len(items) > 24 or any(not re.fullmatch(_ATOM, item) for item in items):
                    if any(char.isdecimal() for char in match[2]):
                        return _reply(ResultQuality.INVALID, "Please give up to 24 numbers separated by commas.")
                    return None
                numbers = [_fraction(item) for item in items]
                name = match[1]
                operation = min if name.startswith("min") else max if name.startswith("max") else statistics.median if name == "median" else statistics.mean
                return _numeric(operation(numbers))

            rounding = re.fullmatch(r"(.+?) (?:rounded |round )?to (\d{1,2}) decimal places?", phrase)
            if rounding:
                phrase = rounding[1]
            expr = _WORD_OP.sub(lambda item: _WORD_SYMBOL[item[1]], phrase)
            root = re.fullmatch(r"(?:the )?square root of (.+)", expr)
            if root:
                expr = f"sqrt({root[1]})"
            if _MATH_EXPR.fullmatch(expr) and re.search(r"[0-9]", expr) and (
                _CALC_REQUEST.match(lower) or re.search(r"[-+*/%^]|sqrt", expr)
            ):
                from friday.plugins.framework import SafeCalculator

                steps = [] if show_steps else None
                result = _numeric(SafeCalculator.evaluate(expr.replace("^", "**"), exact=True, steps=steps))
                if rounding:
                    places = int(rounding[2])
                    if places > 12 or result.value is None:
                        return _reply(ResultQuality.UNSUPPORTED, "Use an exact expression and up to 12 decimal places.")
                    rounded = round(result.value, places)
                    with localcontext() as ctx:
                        ctx.prec = 1020
                        decimal = Decimal(rounded.numerator) / Decimal(rounded.denominator)
                    return replace(result, answer=f"Rounded to nearest, ties to even: {decimal:.{places}f}",
                                   quality=ResultQuality.ROUNDED, value=None)
                if steps:
                    return replace(result, answer=" → ".join(steps), steps=steps)
                if result.quality == ResultQuality.ROUNDED:
                    return result
                label = re.sub(r"(?<=[0-9)])\s*(\*\*|//|[+*/%^-])\s*", r" \1 ", " ".join(expr.split()))
                if " to the power of " in phrase and (power := re.fullmatch(r"(.+?)\s*\^\s*(.+)", label)):
                    label = f"({power[1]}) ** {power[2]}"
                return replace(result, answer=f"{label} = {result.answer}", expression=label if len(label) <= 100 else None)
        except ZeroDivisionError:
            return _reply(ResultQuality.INVALID, "Division by zero is undefined.")
        except (ValueError, OverflowError):
            return _reply(ResultQuality.INVALID, "I couldn’t calculate that as a bounded real-number expression.")
        if _CALC_REQUEST.match(lower) and (
            phrase.startswith(("__", "import ", "eval(", "exec(")) or phrase.startswith(tuple("0123456789+-(.")) or re.match(r"(?:sqrt|nan|inf(?:inity)?)\b", phrase)
        ):
            return _reply(ResultQuality.INVALID, "Please give a complete numerical expression using supported operations.")
        return None

    def reason(self, text: str, *, model_fn=None, history=None) -> ReasoningResult:
        """Return a bounded ReasoningResult. ``model_fn`` is the single model call.

        ``history`` is the bounded ``(question, answer)`` session history used for
        contextual numerical follow-ups (H.3 §4), e.g. a previously calculated
        amount of 900 followed by "spend 200 from that" -> 700.
        """
        if len(text) > 2048 or re.search(r"\d{61,}", text):
            return self._limit("That request exceeds the bounded reasoning limits.")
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
            try:
                ans = base ** exp
            except OverflowError:
                return self._limit("That exponentiation exceeds safe limits.")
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

        if m := re.fullmatch(
            rf"(?:i )?(?:earn|save) ({_NUMBER}) (?:a|per) (day|week|hour) for ({_NUMBER}) (days?|weeks?|hours?)",
            norm, re.IGNORECASE,
        ):
            return self._rate(float(m[1]), "", m[2], float(m[3]), m[4], norm)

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
            except (ValueError, ArithmeticError):
                return self._limit("I couldn’t compute that expression.")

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
        question, answer = history[-1]
        previous = get_reasoner().reason(question)
        if not previous.is_answerable or previous.category not in {
            ProblemCategory.ARITHMETIC, ProblemCategory.WORD_PROBLEM,
        }:
            return None
        prior = _last_number(previous.answer)
        if prior is None or (
            previous.answer != answer
            and (not re.fullmatch(_NUMBER, answer.strip()) or float(answer) != prior)
        ):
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
            f"{_fmt(ans)} {unit}".strip(),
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
        if any(unit.startswith(("cent", "dec", "mo", "y")) for unit in (fu, tu)):
            return ReasoningResult(
                ProblemCategory.TEMPORAL, Strategy.DETERMINISTIC,
                f"About {_fmt(ans)} {to_u}, using fixed calendar averages.",
                quality=ResultQuality.ESTIMATE,
            )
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


def comparable_quantity(number: str, unit: str):
    """Normalize bounded evidence values without evaluating arbitrary expressions."""
    if not re.fullmatch(_NUMBER, number) or len(number) > 24:
        return None
    value = _fraction(number)
    if unit in {"", "%", "usd", "inr", "eur", "gbp", "jpy", "cad", "aud", "chf", "cny"}:
        return unit or "count", value
    if unit in {"°c", "°f", "celsius", "fahrenheit", "kelvin"}:
        converted = _conversion("", value, unit, "kelvin")
        return ("temperature", converted.value) if converted.value is not None else None
    if normalized := _norm_unit(unit):
        dimension, key = normalized
        return dimension, value * Fraction(str(_UNIT_CONVERSIONS[dimension][key]))
    return None
