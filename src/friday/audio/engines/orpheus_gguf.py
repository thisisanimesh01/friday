"""Experimental local Tara GGUF backend. No device access or production routing."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from threading import Event, Lock
from time import monotonic

import numpy as np

SAMPLE_RATE = 24_000
_FRAME_SAMPLES = 2048
_CODEBOOK = 4096
_AUDIO_BASE = 128266
_START_AUDIO = 156939
_END_HUMAN = 128260
_START_ASSISTANT = 128261
_START_SPEECH = 128257
_END_SPEECH = 128258
_END_TEXT = 128009


class TaraGGUFError(RuntimeError):
    """The audition cannot complete. The caller should keep the text response."""


def check_memory_pressure() -> None:
    """Fail closed when macOS reports critical pressure or cannot be queried."""
    try:
        pressure = subprocess.run(
            ["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
            capture_output=True, text=True, check=True, timeout=1,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        raise TaraGGUFError("Cannot verify macOS memory pressure") from exc
    if pressure not in {"1", "2"}:
        raise TaraGGUFError("Critical or unknown memory pressure")


def _prompt(llama, text: str) -> list[int]:
    # Use the port's GGUF audio prefix and explicitly open the speech span.
    prefix = llama.tokenize(b"<|audio|>", add_bos=True, special=True)
    tokens = llama.tokenize(f"tara: {text}".encode("utf-8"), add_bos=False, special=False)
    return [*prefix, *tokens, _END_TEXT, _END_HUMAN, _START_ASSISTANT, _START_SPEECH]


def segment_prompts(llama, text: str, context: int) -> list[list[int]]:
    """Keep all text, reserve speech capacity, and prefer sentence and clause boundaries."""
    if any(ch.isalpha() and not ch.isascii() for ch in text) or "<" in text or ">" in text:
        raise TaraGGUFError("Tara GGUF accepts plain English text only")
    parts = re.findall(r"\S+", text)
    prompts = []
    start = 0
    while start < len(parts):
        end = start
        natural_end = start
        while end < len(parts):
            words = parts[start:end + 1]
            tokens = _prompt(llama, " ".join(words))
            # Budget conservatively for speech. The renderer enforces the exact
            # token limit and requires EOS, so slow delivery cannot truncate silently.
            if len(tokens) + 120 + 60 * len(words) > context:
                break
            end += 1
            if words[-1].endswith((".", "?", "!", ",", ";", ":")):
                natural_end = end
        if end == start:
            raise TaraGGUFError("A word cannot fit within the bounded speech context")
        stop = natural_end if end < len(parts) and natural_end > start else end
        prompts.append(_prompt(llama, " ".join(parts[start:stop])))
        start = stop
    return prompts


def _decode(session, codes: list[int], first: int, last: int) -> np.ndarray:
    """Decode one overlapping frame window and keep only its requested PCM."""
    left = max(0, first - 2)
    right = min(len(codes) // 7, last + 2)
    frames = np.asarray(codes[7 * left:7 * right], dtype=np.int32).reshape(-1, 7)
    inputs = [frames[:, [0]], frames[:, [1, 4]], frames[:, [2, 3, 5, 6]]]
    specifications = session.get_inputs()
    dtypes = {"tensor(int64)": np.int64, "tensor(int32)": np.int32}
    if len(specifications) != len(inputs) or any(item.type not in dtypes for item in specifications):
        raise TaraGGUFError("Unexpected SNAC input contract")
    feed = {
        item.name: layer.reshape(1, -1).astype(dtypes[item.type], copy=False)
        for item, layer in zip(specifications, inputs)
    }
    try:
        pcm = np.asarray(session.run(None, feed)[0], dtype=np.float32).reshape(-1)
    except Exception as exc:
        raise TaraGGUFError("SNAC could not decode the speech frames") from exc
    if pcm.size != (right - left) * _FRAME_SAMPLES or not np.isfinite(pcm).all():
        raise TaraGGUFError("SNAC returned unexpected audio")
    return pcm[(first - left) * _FRAME_SAMPLES:(last - left) * _FRAME_SAMPLES].copy()


class TaraGGUFAudition:
    """No downloads, device output, fallback speaker or production registration."""

    def __init__(self, model_path: Path, decoder_path: Path, *, context: int = 1024,
                 gpu_layers: int = 0, pressure_check=check_memory_pressure):
        if context not in (1024, 2048):
            raise ValueError("GGUF context must be 1024 or 2048")
        if gpu_layers not in (0, -1):
            raise ValueError("Use CPU or full supported GPU offload")
        if model_path.suffix != ".gguf" or decoder_path.suffix != ".onnx":
            raise TaraGGUFError("Expected local GGUF and ONNX assets")
        self._guard = pressure_check
        self._guard()
        model_path = model_path.resolve(strict=True)
        decoder_path = decoder_path.resolve(strict=True)
        from llama_cpp import Llama, llama_supports_gpu_offload
        from onnxruntime import InferenceSession, SessionOptions

        if gpu_layers and not llama_supports_gpu_offload():
            raise TaraGGUFError("The installed llama.cpp build does not support GPU offload")
        self.context = context
        self._lock = Lock()
        self._cancelled = Event()
        self.generated_tokens = 0
        self._llama = Llama(
            model_path=str(model_path), n_ctx=context, n_batch=128, n_ubatch=128,
            n_gpu_layers=gpu_layers, n_threads=4, use_mmap=True, verbose=True,
        )
        try:
            self._guard()
            if self._llama.n_ctx() != context:
                raise TaraGGUFError("The runtime did not honor the bounded context")
            specials = {
                b"<|audio|>": _START_AUDIO,
                b"<|eot_id|>": _END_TEXT,
                b"<custom_token_1>": _START_SPEECH,
                b"<custom_token_2>": _END_SPEECH,
                b"<custom_token_4>": _END_HUMAN,
                b"<custom_token_5>": _START_ASSISTANT,
            }
            if any(self._llama.tokenize(label, add_bos=False, special=True) != [token]
                   for label, token in specials.items()):
                raise TaraGGUFError("Unexpected Tara tokenizer framing")
            # Verify the tokenizer before consuming any generated token as a codec ID.
            for slot in range(7):
                label = f"<custom_token_{10 + slot * _CODEBOOK}>".encode()
                if self._llama.tokenize(label, add_bos=False, special=True) != [
                    _AUDIO_BASE + slot * _CODEBOOK,
                ]:
                    raise TaraGGUFError("Unexpected Tara tokenizer codec layout")
            options = SessionOptions()
            options.intra_op_num_threads = 2
            self._decoder = InferenceSession(
                str(decoder_path), sess_options=options, providers=["CPUExecutionProvider"],
            )
            self._guard()
        except BaseException:
            self._llama.close()
            raise

    def cancel(self) -> None:
        self._cancelled.set()

    def close(self) -> None:
        self.cancel()
        with self._lock:
            self._decoder = None
            self._llama.close()

    def stream(self, text: str, *, seed: int = 23, chunk_frames: int = 4):
        """Yield PCM with bounded codec windows. Errors and cancellation never imply success."""
        if not 1 <= chunk_frames <= 16:
            raise ValueError("Chunk size must be 1–16 codec frames")
        with self._lock:
            self._cancelled.clear()
            self.generated_tokens = 0
            self._llama.set_seed(seed)
            for prompt in segment_prompts(self._llama, text, self.context):
                yield from self._segment(prompt, chunk_frames)

    def synthesize(self, text: str) -> np.ndarray | None:
        """Return complete PCM or None so the caller can retain its text reply."""
        try:
            chunks = list(self.stream(text))
        except TaraGGUFError:
            return None
        return np.concatenate(chunks) if chunks else None

    def _segment(self, prompt: list[int], chunk_frames: int):
        self._guard()
        codes: list[int] = []
        emitted = 0
        next_check = monotonic() + 0.25
        tokens = self._llama.generate(prompt, temp=0.6, top_p=0.8, repeat_penalty=1.3)
        try:
            for _ in range(self.context - len(prompt)):
                if self._cancelled.is_set():
                    raise TaraGGUFError("Synthesis cancelled")
                if monotonic() >= next_check:
                    self._guard()
                    next_check = monotonic() + 0.25
                token = next(tokens)
                self.generated_tokens += 1
                if self._cancelled.is_set():
                    raise TaraGGUFError("Synthesis cancelled")
                if token == _END_SPEECH:
                    if not codes or len(codes) % 7:
                        raise TaraGGUFError("Tara returned missing or incomplete audio")
                    frames = len(codes) // 7
                    if frames > emitted:
                        yield _decode(self._decoder, codes, emitted, frames)
                    return
                code = token - _AUDIO_BASE - len(codes) % 7 * _CODEBOOK
                if not 0 <= code < _CODEBOOK:
                    raise TaraGGUFError("Invalid Tara speech token")
                codes.append(code)
                ready = len(codes) // 7 - 2
                if ready - emitted >= chunk_frames:
                    yield _decode(self._decoder, codes, emitted, ready)
                    emitted = ready
            raise TaraGGUFError("Speech exceeded bounded context before its end token")
        except StopIteration:
            raise TaraGGUFError("Speech stopped without its end token") from None
        finally:
            tokens.close()
