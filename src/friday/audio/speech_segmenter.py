"""Incrementally collect complete sentences for local speech synthesis."""

import re


class SpeechSegmenter:
    """Emit speakable segments without reading fenced code aloud."""

    _sentence_ending = re.compile(r"[.!?।\n]+")

    def __init__(self, min_chars: int = 25, max_chars: int = 250, *,
                 first_min_chars: int | None = None):
        self.min_chars = min_chars
        self.first_min_chars = first_min_chars or min_chars
        self.max_chars = max(1, max_chars)
        self.reset()

    def _append_spoken_text(self, chunk: str) -> None:
        """Handle Markdown fences even when the three ticks span token chunks."""
        pending = self._trailing_ticks + chunk
        self._trailing_ticks = ""
        while pending:
            before, fence, after = pending.partition("```")
            if not fence:
                remainder = before.rstrip("`")
                self._trailing_ticks = before[len(remainder):]
                if not self._in_code:
                    self._buffer += remainder
                break
            if not self._in_code:
                self._buffer += before + " [code block omitted] "
            self._in_code = not self._in_code
            pending = after

    def add_chunk(self, chunk: str) -> list[str]:
        """Return newly completed sentences while retaining the unfinished tail."""
        if not chunk:
            return []
        self._append_spoken_text(chunk)
        segments = []
        consumed = 0
        for punctuation in self._sentence_ending.finditer(self._buffer):
            start, end = punctuation.span()
            if punctuation.group() == "." and start > 0 and self._buffer[start - 1].isdigit():
                if end == len(self._buffer) or self._buffer[end].isdigit():
                    continue
            candidate = self._buffer[consumed:end].strip()
            minimum = self.min_chars if self._emitted else self.first_min_chars
            if len(candidate) > self.max_chars:
                break
            if len(candidate) >= minimum:
                self._emitted = True
                segments.append(candidate)
                consumed = end
        self._buffer = self._buffer[consumed:]

        while len(self._buffer) >= self.max_chars:
            clause = max(self._buffer.rfind(mark, self.max_chars // 2, self.max_chars)
                         for mark in (",", ";", ":"))
            split = clause + 1 if clause >= 0 else self._buffer.rfind(" ", 1, self.max_chars + 1)
            if split < 0:
                split = self.max_chars
            segment = self._buffer[:split].strip()
            if segment:
                self._emitted = True
                segments.append(segment)
            self._buffer = self._buffer[split:].lstrip()
        return segments

    def flush(self) -> list[str]:
        """Emit the final sentence and discard any unfinished fenced block."""
        remaining = self._buffer
        if not self._in_code:
            remaining += self._trailing_ticks
        self.reset()
        remaining = remaining.strip()
        return [remaining] if remaining else []

    def reset(self) -> None:
        self._buffer = ""
        self._emitted = False
        self._trailing_ticks = ""
        self._in_code = False
