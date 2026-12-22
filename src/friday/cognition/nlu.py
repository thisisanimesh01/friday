"""Bounded natural-language understanding for the FRIDAY cognitive core (Phase 1.2).

The :class:`NaturalLanguageInterpreter` produces a :class:`Interpretation` for a
single user turn. It is deterministic and side-effect free:

  * High-confidence structured requests (math, system info, memory, session
    control, explicit/indirect actions) are recognized with anchored patterns.
  * Negation / hypothetical / quoted *shapes* are detected first and always win,
    so a negated or hypothetical instruction is never read as an action.
  * Compound utterances are split into ordered segments on explicit boundaries.
  * Ambiguous system-resource phrasing (e.g. bare "memory") yields a clarification
    request instead of a guessed action.
  * Ordinary conversation falls through with low confidence and the core routes it
    to a single model invocation (no extra classifier call).

The interpreter never invents entities: every :class:`Entity` carries the exact
source span it was taken from.
"""

from __future__ import annotations

import re

from friday.cognition.nlu_contracts import (
    CompoundSegment,
    Entity,
    EntityType,
    IntentCategory,
    Interpretation,
)

# ── safety shapes (evaluated before any action interpretation) ──────────────
# Quotes that indicate a quoted/illustrative instruction. Contraction
# apostrophes (don't, what's, I'm) are removed first so they are not mistaken
# for quoting.
_QUOTE_SCAN_RE = re.compile(r"[\"\u2018\u2019\u201c\u201d`]|(?<![A-Za-z])'|\'(?![A-Za-z])")
_NEGATION_RE = re.compile(
    r"^\s*(?:please\s+)?(?:don't|do not|dont|never|no need to|no need for you to|"
    r"there's no need to|there is no need to|you don't need to|you do not need to|"
    r"without|stop|i said not to|i won't|i will not|i'm not asking you to|"
    r"i am not asking you to|i don't want you to|i do not want you to|"
    r"i'd rather you didn't|i would rather you didn't|hold off(?: on)?|"
    r"not asking you to|don't want you to)\b",
    re.IGNORECASE,
)
_HYPOTHETICAL_RE = re.compile(
    r"\b(?:what if|what happens if|what would happen if|suppose|imagine|"
    r"hypothetically|in theory|if i|would it|what about if)\b",
    re.IGNORECASE,
)
_EDUCATIONAL_RE = re.compile(
    r"\b(?:how do i|how to|how can i|how would i|steps to|guide to|"
    r"what is a |what is an |what are |what was |what is the difference between|"
    r"what is ram|what is memory|what is a ram|what is a memory|"
    r"explain|teach me|what happens when|why does|why do|what does .* mean)\b",
    re.IGNORECASE,
)

# ── session control ─────────────────────────────────────────────────────────
_SESSION_CONTROL = {
    "voice mode": "voice_on", "enable voice": "voice_on", "turn on voice": "voice_on",
    "disable voice": "voice_off", "disable voice mode": "voice_off", "voice off": "voice_off",
    "start listening": "listen_on", "enable listening": "listen_on",
    "stop listening": "listen_off", "disable listening": "listen_off",
    "go private": "private_on", "enter private mode": "private_on", "private mode": "private_on",
    "return to automatic hybrid mode": "mode_hybrid", "switch to hybrid": "mode_hybrid",
    "work offline": "mode_offline", "switch to offline": "mode_offline",
}

# ── system-resource vocabulary ──────────────────────────────────────────────
_SYS_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:os|macos|operating system) version\b|\b(?:what|which) (?:os|macos|operating system)\b", re.IGNORECASE), "os_version"),
    (re.compile(r"^(?:(?:what(?: is|'s)|show(?: me)?|check|get) (?:my |the )?)?(?:cpu |system |machine |host )?architecture[?! .]*$", re.IGNORECASE), "architecture"),
    (re.compile(r"\b(?:cpu|processor) (?:model|name|type)\b", re.IGNORECASE), "processor"),
    (re.compile(r"\bavailable\s+(?:ram|memory)\b", re.IGNORECASE), "available_ram"),
    (re.compile(r"\b(?:ram|memory)\s+is\s+available\b", re.IGNORECASE), "available_ram"),
    (re.compile(r"\b(?:ram|memory)\s+(?:usage|used|utilization|consumption)\b", re.IGNORECASE), "memory_usage"),
    (re.compile(r"\b(?:ram|memory) (?:am i using|is in use|is being used)\b", re.IGNORECASE), "memory_usage"),
    (re.compile(r"\b(?:total|installed)\s+(?:ram|memory)\b", re.IGNORECASE), "ram_total"),
    (re.compile(r"\b(?:how much|how many|amount of)\s+(?:ram|memory)\b", re.IGNORECASE), "ram_total"),
    (re.compile(r"\bcpu\b|\bprocessor usage\b", re.IGNORECASE), "cpu"),
    (re.compile(r"\bdisk\b|\bstorage\b", re.IGNORECASE), "disk"),
    (re.compile(r"\bbattery\b", re.IGNORECASE), "battery"),
    (re.compile(r"\bprocessor\b", re.IGNORECASE), "processor"),
    # Bare ram/memory (no qualifier) -> ambiguous; checked last.
    (re.compile(r"\b(?:ram|memory)\b", re.IGNORECASE), "ram_ambiguous"),
]

# Allow generic component questions before the legacy broad CPU/RAM patterns.
# Keep device ownership, current metrics and imperative requests outside this exception.
_MULTILINGUAL_EDUCATIONAL = re.compile(
    r"(?:types|kinds|examples|principles|basics) of .{2,160} (?:batao|samjhao|बताओ|समझाओ|बताइए)"
    r"|.{2,160} (?:के|की) (?:प्रकार|उदाहरण|सिद्धांत|विशेषताएँ) (?:बताओ|समझाओ|बताइए)"
    r"|.{2,160} (?:ke|ki) (?:types|examples|principles) (?:batao|samjhao)",
    re.IGNORECASE,
)

_COMPONENT = r"(?:cpu|gpu|ram|processor)"
_COMPONENT_LIST = rf"{_COMPONENT}(?:\s*(?:,|/|and\b|or\b|aur\b|और|या)\s*{_COMPONENT})*"
_COMPONENT_EDUCATIONAL = re.compile(
    rf"(?:what (?:is|are) |(?:explain|define|compare) |difference between ){_COMPONENT_LIST}"
    rf"|{_COMPONENT_LIST}\s+(?:(?:mein|me|में)\s+)?"
    r"(?:kya (?:hai|hain)|kya (?:far[aq]k|difference) hai|क्या (?:है|हैं)|क्या फर्क है|का मतलब क्या है)",
    re.IGNORECASE,
)


# ── action + application vocabulary ─────────────────────────────────────────
_APP_NAMES = [
    "Calculator", "Safari", "Chrome", "Firefox", "Notes", "Terminal", "Mail",
    "Messages", "Music", "Spotify", "VS Code", "Visual Studio Code", "Settings",
    "System Settings", "Finder", "Calendar", "Photos", "Maps", "Weather",
    "YouTube", "YouTube.com", "यूट्यूब", "यूटूब",
]
_APP_ALT = "|".join(re.escape(a) for a in sorted(_APP_NAMES, key=len, reverse=True))
_ACTION_VERBS = r"(?:open|launch|start|खोलो|चालू\s+करो|ओपन)"
_EXPLICIT_ACTION_RE = re.compile(
    rf"^\s*(?:please\s+)?(?:go ahead and\s+)?{_ACTION_VERBS}\s+(?:the\s+|my\s+)?(?P<app>{_APP_ALT})",
    re.IGNORECASE,
)
_INDIRECT_ACTION_RE = re.compile(
    r"^\s*(?:can you|could you|would you|will you|i want you to|i need you to|"
    r"i'd like you to|i would like you to|go ahead and)\b",
    re.IGNORECASE,
)
# Polite requests that ask for information/suggestions rather than an action.
# These are ordinary conversation, never a targetless action. "help" is
# deliberately excluded so a bare "can you help me?" stays ambiguous.
_REQUEST_VERB_RE = re.compile(
    r"^\s*(?:suggest|explain|describe|tell|recommend|give|list|show|define|"
    r"summari[sz]e|compare|name|state|provide|share|recite|translate|"
    r"remind|elaborate|clarify|confirm)\b",
    re.IGNORECASE,
)
# Vague imperatives / questions with no concrete target -> ambiguous.
_VAGUE_IMPERATIVE_RE = re.compile(
    r"^\s*(?:"
    r"do\s+(?:something|it|that|this|the thing|a thing|what i mean|it happen|"
    r"the other one|the thing we discussed|what i want)"
    r"|fix\s+(?:it|that|this|the thing)?"
    r"|make\s+(?:it|that|this)\s+(?:better|work|right|so)?"
    r"|handle\s+(?:it|that|this)?"
    r"|sort\s+(?:it|that|this)\s+out"
    r"|open\s+(?:something|it|that|this|a thing)"
    r"|launch\s+(?:that|this|it|something|a thing|that thing)"
    r"|start\s+(?:that|this|it|something|a thing|that thing)"
    r"|what about (?:the other one|that|this)"
    r"|you know what to do"
    r"|do what i mean"
    r"|make it happen"
    r"|is that possible"
    r"|what do you think"
    r"|tell me more"
    r")\s*[?!.]*\s*$",
    re.IGNORECASE,
)

# ── memory operations ───────────────────────────────────────────────────────
_MEMORY_RE = re.compile(
    r"^\s*(?:remember(?: that)?|my name is|my favorite|favourite|i like|i love|"
    r"i prefer|i work with|i use|forget (?:all|everything|my )|"
    r"what is my (?:name|favorite|favourite|colour|color|preference|birthday|age|"
    r"email|phone|job|work|editor|language|city|country|address|number|password|"
    r"username|goal|plan|schedule|routine|pet|dog|cat|car|team|sport|hobby)|"
    r"what's my (?:name|favorite|favourite|colour|color|preference|birthday|age|"
    r"email|phone|job|work|editor|language|city|country|address|number|password|"
    r"username|goal|plan|schedule|routine|pet|dog|cat|car|team|sport|hobby)|"
    r"do you remember|what did i say about)\b",
    re.IGNORECASE,
)

# ── math ────────────────────────────────────────────────────────────────────
_CALC_RE = re.compile(
    r"^\s*(?:what is|what's|calculate|compute|evaluate|solve)?\s*"
    r"(?P<expr>[-+*/().\d\s^%]+?\d[-+*/().\d\s^%]*)\s*\??\s*$",
    re.IGNORECASE,
)
_CALC_KEYWORD_RE = re.compile(
    r"\b(?:calculate|compute|evaluate|solve|what is|what's)\b|"
    r"\b\d+\s*(?:plus|minus|times|multiplied by|divided by)\b",
    re.IGNORECASE,
)

# ── compound boundaries ─────────────────────────────────────────────────────
_COMPOUND_SPLIT_RE = re.compile(
    r"\s+(?:and then|then|after that|and also|also|(?<!go ahead )and)\s+"
    r"|\s*;\s*|\s*\.\s+(?=[A-Z])",
    re.IGNORECASE,
)

# ── clarification for ambiguous resources ───────────────────────────────────
_RESOURCE_LABEL = {
    "ram_ambiguous": "total RAM",
    "available_ram": "available RAM",
    "memory_usage": "current memory usage",
    "ram_total": "total installed RAM",
    "processor": "processor information",
    "cpu": "CPU usage",
    "disk": "disk space",
    "battery": "battery status",
}


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


class NaturalLanguageInterpreter:
    """Deterministic, bounded NLU. Reused across turns; holds no per-turn state."""

    def interpret(self, text: str) -> Interpretation:
        original = text
        normalized = _normalize(text)
        lowered = normalized.lower()

        # Strip contraction apostrophes so "don't"/"what's" are not read as quotes.
        quote_scan = re.sub(r"([A-Za-z])'([A-Za-z])", r"\1\2", normalized)
        is_quoted = bool(_QUOTE_SCAN_RE.search(quote_scan))
        is_negated = bool(_NEGATION_RE.search(normalized)) and not is_quoted
        is_hypothetical = bool(_HYPOTHETICAL_RE.search(normalized)) and not is_quoted

        # Safety shapes win over any action reading.
        if is_quoted:
            return self._make(original, normalized, IntentCategory.QUOTED_INSTRUCTION,
                              provenance="deterministic", confidence=0.9,
                              is_quoted=True)
        if is_negated:
            return self._make(original, normalized, IntentCategory.NEGATED_INSTRUCTION,
                              provenance="deterministic", confidence=0.85, is_negated=True)
        if is_hypothetical:
            return self._make(original, normalized, IntentCategory.HYPOTHETICAL,
                              provenance="deterministic", confidence=0.85, is_hypothetical=True)

        # Compound split (only when an explicit boundary is present).
        segments = self._split_compound(normalized)
        if len(segments) > 1:
            interp = self._make(original, normalized, IntentCategory.AMBIGUOUS,
                                provenance="deterministic", confidence=0.7, segments=segments)
            interp.ambiguous = False  # compound is structured, not ambiguous
            interp.requested_operation = "compound"
            return interp

        # Session control (exact / near-exact).
        if lowered in _SESSION_CONTROL:
            return self._make(original, normalized, IntentCategory.SESSION_CONTROL,
                              requested_operation=_SESSION_CONTROL[lowered],
                              provenance="deterministic", confidence=0.95)

        # Educational / how-to (never an action).
        if (
            _EDUCATIONAL_RE.search(normalized)
            or _COMPONENT_EDUCATIONAL.fullmatch(normalized.rstrip("?.!। "))
            or _MULTILINGUAL_EDUCATIONAL.fullmatch(normalized.rstrip("?.!। "))
        ):
            return self._make(original, normalized, IntentCategory.EDUCATIONAL_FACTUAL,
                              provenance="semantic", confidence=0.8)

        # Memory operations.
        if _MEMORY_RE.search(normalized):
            return self._make(original, normalized, IntentCategory.MEMORY_OPERATION,
                              provenance="deterministic", confidence=0.85)

        # Explicit action.
        m_action = _EXPLICIT_ACTION_RE.match(normalized)
        if m_action:
            app = m_action.group("app")
            return self._make(
                original, normalized, IntentCategory.EXPLICIT_ACTION,
                requested_operation="launch_app",
                entities=[self._entity(EntityType.APPLICATION, app, app,
                                       m_action.start("app"), m_action.end("app"))],
                provenance="deterministic", confidence=0.9,
            )

        # System information.
        sys_cat, sys_op, ambiguous, clar = self._system_request(normalized)
        if sys_cat is not None:
            return self._make(original, normalized, sys_cat, requested_operation=sys_op,
                              ambiguous=ambiguous, clarification=clar,
                              provenance="deterministic",
                              confidence=0.5 if ambiguous else 0.85)

        # Indirect action (polite request) — only with an explicit app + verb.
        if prefix := _INDIRECT_ACTION_RE.match(normalized):
            offset = prefix.end()
            if m_app := _EXPLICIT_ACTION_RE.match(normalized[offset:]):
                app = m_app.group("app")
                return self._make(
                    original, normalized, IntentCategory.INDIRECT_ACTION,
                    requested_operation="launch_app",
                    entities=[self._entity(EntityType.APPLICATION, app, app,
                                           offset + m_app.start("app"), offset + m_app.end("app"))],
                    provenance="semantic", confidence=0.7,
                )
            # A polite request for information/suggestions is ordinary
            # conversation, not a targetless action.
            if _REQUEST_VERB_RE.match(normalized[offset:]):
                return self._make(original, normalized, IntentCategory.ORDINARY_CONVERSATION,
                                  provenance="semantic", confidence=0.5)
            # Polite request without a concrete target is ambiguous.
            return self._make(original, normalized, IntentCategory.AMBIGUOUS,
                              ambiguous=True,
                              clarification="What would you like me to do?",
                              provenance="semantic", confidence=0.4)

        # Vague imperative with no concrete target -> ambiguous.
        if _VAGUE_IMPERATIVE_RE.match(normalized):
            return self._make(original, normalized, IntentCategory.AMBIGUOUS,
                              ambiguous=True,
                              clarification="What would you like me to do?",
                              provenance="semantic", confidence=0.4)

        # Mathematical.
        if self._is_math(normalized):
            return self._make(original, normalized, IntentCategory.MATHEMATICAL,
                              provenance="deterministic", confidence=0.85)

        # Default: ordinary conversation (single model call, no classifier).
        return self._make(original, normalized, IntentCategory.ORDINARY_CONVERSATION,
                          provenance="deterministic", confidence=0.3)

    # ── helpers ───────────────────────────────────────────────────────────
    @staticmethod
    def _make(original: str, normalized: str, category: IntentCategory, **kwargs) -> Interpretation:
        return Interpretation(original=original, normalized=normalized, category=category, **kwargs)

    @staticmethod
    def _entity(etype: EntityType, value: str, raw: str, start: int, end: int) -> Entity:
        return Entity(type=etype, value=value, raw=raw, start=start, end=end)

    @staticmethod
    def _is_math(normalized: str) -> bool:
        if _CALC_KEYWORD_RE.search(normalized):
            m = _CALC_RE.match(normalized)
            if m and re.search(r"\d", m.group("expr")) and re.search(r"[-+*/^%]", m.group("expr")):
                return True
            # keyword math without a full match still counts if it has digits+operator
            if re.search(r"\d", normalized) and re.search(r"[-+*/^%]|\bplus\b|\bminus\b|\btimes\b", normalized):
                return True
            return False
        return False

    @staticmethod
    def _split_compound(normalized: str) -> list[CompoundSegment]:
        parts = [p for p in _COMPOUND_SPLIT_RE.split(normalized) if p and p.strip()]
        if len(parts) < 2:
            return []
        segments: list[CompoundSegment] = []
        cursor = 0
        for i, part in enumerate(parts):
            start = normalized.find(part, cursor)
            if start < 0:
                start = cursor
            end = start + len(part)
            cursor = end
            cat = NaturalLanguageInterpreter._segment_category(part)
            segments.append(CompoundSegment(index=i, text=part, category=cat, start=start, end=end))
        return segments

    @staticmethod
    def _segment_category(part: str) -> IntentCategory:
        if _EXPLICIT_ACTION_RE.match(part):
            return IntentCategory.EXPLICIT_ACTION
        if NaturalLanguageInterpreter._is_math(part):
            return IntentCategory.MATHEMATICAL
        if _MEMORY_RE.search(part):
            return IntentCategory.MEMORY_OPERATION
        if any(p.search(part) for p, _ in _SYS_PATTERNS):
            return IntentCategory.SYSTEM_INFORMATION
        if _EDUCATIONAL_RE.search(part):
            return IntentCategory.EDUCATIONAL_FACTUAL
        return IntentCategory.ORDINARY_CONVERSATION

    @staticmethod
    def _system_request(normalized: str):
        """Return (category, operation, ambiguous, clarification) or (None,...).

        ``_SYS_PATTERNS`` is ordered specific-first with the bare ram/memory
        (ambiguous) rule last, so the first match is the most specific reading.
        """
        for pat, op in _SYS_PATTERNS:
            if pat.search(normalized):
                if op == "ram_ambiguous":
                    clar = ("Do you mean total RAM, available RAM, or current memory usage?")
                    return IntentCategory.SYSTEM_INFORMATION, "ram_ambiguous", True, clar
                return IntentCategory.SYSTEM_INFORMATION, op, False, None
        return None, None, False, None


_INTERPRETER = NaturalLanguageInterpreter()


def get_interpreter() -> NaturalLanguageInterpreter:
    """Return the process-wide interpreter singleton (stateless, reused)."""
    return _INTERPRETER
