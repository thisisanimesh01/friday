"""Native streaming speech pipeline: SpeakableTextBuffer, BoundedAudioQueue, and Lily synthesis."""

from __future__ import annotations

import re
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable

from friday.core.runtime_profile import VoiceProfile, get_voice_profile

_URL_RE = re.compile(r"https?://\S+")
_MARKDOWN_RE = re.compile(r"[`*_#]+")
_SENTENCE_END_RE = re.compile(r"(?<!Dr)(?<!Mr)(?<!Ms)(?<!e\.g)(?<!i\.e)(?<!\d)[.!?](?=\s|$)")


def sanitize_speakable_text(text: str) -> str:
    """Strip URLs, markdown formatting, and emojis for natural speech synthesis."""
    cleaned = re.sub(r"```[\s\S]*?```", " ", text)
    cleaned = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", cleaned)
    cleaned = _URL_RE.sub("", cleaned)
    cleaned = re.sub(r"^#{1,6}\s+|^\s*>\s?|^\s*[-*+]\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = _MARKDOWN_RE.sub("", cleaned)
    cleaned = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]+", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


class SpeakableTextBuffer:
    """Bounded incremental text buffer emitting natural sentence chunks."""

    def __init__(self, max_chars: int = 2048) -> None:
        self._max_chars = max_chars
        self._buf = ""

    def push(self, delta: str) -> list[str]:
        if not delta:
            return []
        self._buf = (self._buf + delta)[-self._max_chars :]
        chunks: list[str] = []
        while True:
            match = _SENTENCE_END_RE.search(self._buf)
            if not match:
                break
            end = match.end()
            raw = self._buf[:end].strip()
            self._buf = self._buf[end:].lstrip()
            clean = sanitize_speakable_text(raw)
            if clean:
                chunks.append(clean)
        return chunks

    def flush(self) -> str:
        clean = sanitize_speakable_text(self._buf)
        self._buf = ""
        return clean


@dataclass(frozen=True)
class AudioChunk:
    """Turn-scoped synthesized audio chunk."""

    turn_id: int
    sequence: int
    audio: bytes
    voice_id: str
    speed: float


class BoundedAudioQueue:
    """Turn-scoped bounded audio queue with backpressure and cancellation."""

    def __init__(self, max_size: int = 16) -> None:
        self._max_size = max_size
        self._queue: deque[AudioChunk] = deque()
        self._active_turn_id = 0
        self._cancelled_turns: set[int] = set()

    @property
    def active_turn_id(self) -> int:
        return self._active_turn_id

    def start_turn(self, turn_id: int) -> None:
        self._active_turn_id = turn_id
        self._queue = deque(c for c in self._queue if c.turn_id == turn_id)

    def cancel_turn(self, turn_id: int) -> None:
        self._cancelled_turns.add(turn_id)
        self._queue = deque(c for c in self._queue if c.turn_id != turn_id)

    def enqueue(self, chunk: AudioChunk) -> bool:
        if chunk.turn_id in self._cancelled_turns or chunk.turn_id != self._active_turn_id:
            return False
        if len(self._queue) >= self._max_size:
            return False
        self._queue.append(chunk)
        return True

    def pop(self) -> AudioChunk | None:
        return self._queue.popleft() if self._queue else None

    def __len__(self) -> int:
        return len(self._queue)


class NativeStreamingSpeechPipeline:
    """Coordinates incremental text chunking, Kokoro bf_lily synthesis, and bounded queuing."""

    def __init__(
        self,
        synthesizer: Callable[[str, VoiceProfile], bytes],
        queue: BoundedAudioQueue | None = None,
    ) -> None:
        self._synthesizer = synthesizer
        self.queue = queue if queue is not None else BoundedAudioQueue()

    def process_stream(self, turn_id: int, deltas: list[str]) -> tuple[int, float]:
        profile = get_voice_profile()
        self.queue.start_turn(turn_id)
        buf = SpeakableTextBuffer()
        seq = 0
        t0 = time.perf_counter()
        first_audio_ms = 0.0
        for delta in deltas:
            for sentence in buf.push(delta):
                audio = self._synthesizer(sentence, profile)
                if not audio:
                    continue
                if seq == 0:
                    first_audio_ms = (time.perf_counter() - t0) * 1000.0
                self.queue.enqueue(AudioChunk(turn_id, seq, audio, profile.voice_id, profile.speed))
                seq += 1
        tail = buf.flush()
        if tail:
            audio = self._synthesizer(tail, profile)
            if audio:
                if seq == 0:
                    first_audio_ms = (time.perf_counter() - t0) * 1000.0
                self.queue.enqueue(AudioChunk(turn_id, seq, audio, profile.voice_id, profile.speed))
                seq += 1
        return seq, first_audio_ms
