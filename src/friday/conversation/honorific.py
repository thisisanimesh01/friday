"""FRIDAY Phase 2.4.1 — Deterministic honorific output consistency.

When the user explicitly suppresses honorifics, FRIDAY must not emit "Sir"/"Boss"
anywhere in the *displayed* output. This module provides:

* :func:`suppress_honorifics` — a batch filter (non-streaming output, stored
  history, authorized speech text);
* :class:`HonorificStreamFilter` — a bounded, incremental filter for streaming
  output that handles phrases split across chunks **without** buffering the whole
  response.

Both preserve fenced code blocks, inline code, quoted spans and technical
terminology (e.g. "bossy", "sirloin", `the boss` inside backticks) — only
standalone honorific address terms are removed. This is postprocessing of the
model text *before* it is displayed; it never claims to alter characters already
shown, because it runs before the text is yielded to the terminal / speaker.
"""

from __future__ import annotations

import re

__all__ = ["suppress_honorifics", "HonorificStreamFilter"]

# Standalone honorific address term, not part of a longer word ("bossy",
# "sirloin"). The optional possessive suffix ("boss's") is removed together
# with the term.
_HONORIFIC = re.compile(
    r"(?<![A-Za-z])(?:sir|boss)(?:['’]s)?(?![A-Za-z])",
    re.IGNORECASE,
)

# Protected spans (never modified): fenced blocks, inline code, straight and
# curly double-quoted spans, and paired curly single-quoted spans. Straight
# single quotes are intentionally NOT protected so contractions ("I'm",
# "don't") are never mistaken for quoting.
_PROTECTED = re.compile(
    r"```.*?```"          # fenced code block
    r"|`[^`]*`"           # inline code
    r"|\"[^\"]*\""        # straight double quotes
    r"|“[^”]*”"      # curly double quotes
    r"|‘[^’]*’",    # curly single quotes (paired)
    re.DOTALL,
)

_PLACEHOLDER = "\x00{}\x00"


def _tidy(text: str) -> str:
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r" +([,.!?;:])", r"\1", text)
    text = re.sub(r"\(\s+", "(", text)
    return text


def _has_meaningful_content(text: str) -> bool:
    """True when ``text`` has any character outside whitespace and punctuation."""
    return any(ch not in " \t,.;:!?" for ch in text)


def _trailing_separator_run(text: str) -> int | None:
    """Index where the trailing separator run starts, or None."""
    i = len(text)
    while i > 0 and text[i - 1] in " \t":
        i -= 1
    j = i
    while j > 0 and text[j - 1] in ",.;:!?":
        j -= 1
    if j < i:
        return j
    return None


def _leading_separator_run(text: str) -> int | None:
    """Index where the leading separator run ends, or None."""
    i = 0
    while i < len(text) and text[i] in " \t":
        i += 1
    j = i
    while j < len(text) and text[j] in ",.;:!?":
        j += 1
    if j > i:
        return j
    return None


def _is_sentence_tail(text: str) -> bool:
    """True when ``text`` holds only sentence punctuation and whitespace."""
    stripped = text.strip(" \t")
    if not stripped:
        return True
    return stripped[0] in "!?." or stripped[0] == "\n"


def _ends_with_list_separator(text: str) -> bool:
    """True when ``text`` ends with a list separator (``",;:"``), not with a
    sentence terminator (``"!.??"``). Only list separators were introduced
    by an address term; a sentence terminator belongs to the sentence."""
    stripped = text.rstrip()
    return bool(stripped) and stripped[-1] in ",;:"


def _strip_segment(segment: str) -> str:
    """Remove standalone honorifics without leaving orphaned separators.

    A removed honorific that was the only thing after a separator (for
    example ``"Sure thing, Sir!"``) also removes the separator that
    introduced it, so the result is ``"Sure thing!"`` rather than the
    broken ``"Sure thing,!"``. Symmetrically, a removed honorific that
    was the only thing before a separator (for example ``"Sir! Hello"``)
    removes the following separator run, so the result is ``"Hello"``.
    """
    if not segment:
        return segment
    if not _HONORIFIC.search(segment):
        return segment
    matches = list(_HONORIFIC.finditer(segment))
    tail = segment[matches[-1].end():] if matches else segment
    pieces: list[str] = []
    pos = 0
    drop_leading = False
    for index, match in enumerate(matches):
        start, end = match.span()
        pre = segment[pos:start]
        post = tail if index == len(matches) - 1 else segment[end:]
        last = index == len(matches) - 1
        if last and _is_sentence_tail(post) and _ends_with_list_separator(pre):
            cut = _trailing_separator_run(pre)
            if cut is not None:
                pre = pre[:cut]
        if index == 0 and not _has_meaningful_content(pre) and _leading_separator_run(post) is not None:
            cut = _leading_separator_run(post)
            tail = tail[cut:]
            drop_leading = True
        pieces.append(pre)
        pos = end
    pieces.append(tail)
    stripped = _tidy("".join(pieces))
    if drop_leading:
        stripped = stripped.lstrip()
        stripped = re.sub(r"^[ \t]*(?:[,.;:!?][ \t]*)+", "", stripped, count=1)
    return _tidy(stripped)


def suppress_honorifics(text: str) -> str:
    """Return ``text`` with standalone honorifics removed outside protected spans."""
    if not text or not _HONORIFIC.search(text):
        return text
    stored: list[str] = []

    def _hide(match: re.Match[str]) -> str:
        stored.append(match.group(0))
        return _PLACEHOLDER.format(len(stored) - 1)

    hidden = _PROTECTED.sub(_hide, text)
    stripped = _strip_segment(hidden)
    # Restore protected spans.
    def _restore(match: re.Match[str]) -> str:
        return stored[int(match.group(1))]

    return re.sub(r"\x00(\d+)\x00", _restore, stripped)


# Tokens whose proper prefixes must be held back at a chunk boundary so a phrase
# split across chunks ("bo" | "ss") is still recognised, and so a split fence /
# quote marker is not emitted prematurely.
_MAX_TOKEN = 5
_HOLD_TOKENS = ("```", "`", '"', "boss", "sir")


def _last_word_boundary(buf: str) -> int:
    """Index of the last whitespace in ``buf`` that is followed by more content.

    Emitting ``buf[:idx]`` (never the trailing whitespace) guarantees the emitted
    region ends on a complete word, so honorific removal + tidy never leaves a
    space before punctuation across a chunk boundary. Returns ``-1`` when the
    whole buffer is a single partial word (hold everything).
    """
    n = len(buf)
    j = n - 1
    while j >= 0 and buf[j] in " \t":
        j -= 1
    if j < 0:
        return -1
    for i in range(j, -1, -1):
        if buf[i] in " \t":
            return i
    return -1


class HonorificStreamFilter:
    """Bounded, incremental honorific suppressor for streaming output.

    Usage::

        f = HonorificStreamFilter()
        for chunk in source:
            out = f.feed(chunk)
            if out:
                yield out
        tail = f.flush()
        if tail:
            yield tail

    Only a small, bounded tail (a single partial word, or <= 2 chars of a split
    fence marker) is ever held back, so the whole response is never buffered.
    Protected spans (code / quotes) pass through unchanged.
    """

    def __init__(self) -> None:
        self._buf = ""
        self._mode = "normal"  # normal | fence | inline | dquote

    def feed(self, chunk: str) -> str:
        if not chunk:
            return ""
        self._buf += chunk
        out: list[str] = []
        while self._buf:
            if self._mode == "fence":
                idx = self._buf.find("```")
                if idx == -1:
                    keep = 2 if len(self._buf) > 2 else 0
                    out.append(self._buf[: len(self._buf) - keep] if keep else self._buf)
                    self._buf = self._buf[len(self._buf) - keep:] if keep else ""
                    break
                out.append(self._buf[: idx + 3])
                self._buf = self._buf[idx + 3:]
                self._mode = "normal"
                continue
            if self._mode == "inline":
                idx = self._buf.find("`")
                if idx == -1:
                    out.append(self._buf)
                    self._buf = ""
                    break
                out.append(self._buf[: idx + 1])
                self._buf = self._buf[idx + 1:]
                self._mode = "normal"
                continue
            if self._mode == "dquote":
                idx = self._buf.find('"')
                if idx == -1:
                    out.append(self._buf)
                    self._buf = ""
                    break
                out.append(self._buf[: idx + 1])
                self._buf = self._buf[idx + 1:]
                self._mode = "normal"
                continue
            # normal mode: emit only up to a protected marker or a word boundary.
            fence = self._buf.find("```")
            inline = self._buf.find("`")
            dquote = self._buf.find('"')
            marker = -1
            new_mode = "normal"
            if fence != -1 and (inline == -1 or fence < inline) and (dquote == -1 or fence < dquote):
                marker, new_mode = fence, "fence"
            elif inline != -1 and (dquote == -1 or inline < dquote):
                marker, new_mode = inline, "inline"
            elif dquote != -1:
                marker, new_mode = dquote, "dquote"
            word = _last_word_boundary(self._buf)
            if marker != -1 and (word == -1 or marker <= word):
                out.append(_strip_segment(self._buf[:marker]))
                # Emit the marker itself (raw) and switch mode.
                mlen = 3 if new_mode == "fence" else 1
                out.append(self._buf[marker: marker + mlen])
                self._buf = self._buf[marker + mlen:]
                self._mode = new_mode
                continue
            if word > 0:
                out.append(_strip_segment(self._buf[:word]))
                self._buf = self._buf[word:]
                continue
            # No forward boundary yet: hold the partial word / marker.
            break
        return "".join(out)

    def flush(self) -> str:
        if not self._buf:
            return ""
        rest, self._buf = self._buf, ""
        if self._mode == "normal":
            return _strip_segment(rest)
        return rest
