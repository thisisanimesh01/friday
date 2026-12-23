"""Synthetic Tara GGUF tests. No inference runtimes, assets or devices."""

from threading import Event, Lock
from types import SimpleNamespace

import numpy as np
import pytest

from friday.audio.engines import orpheus_gguf as gguf


class SyntheticLlama:
    def __init__(self, generated=()):
        self.generated = generated

    def tokenize(self, text, **kwargs):
        if text == b"<|audio|>":
            return [128000, gguf._START_AUDIO]
        assert text.startswith(b"tara: ")
        return list(range(len(text.split())))

    def set_seed(self, seed):
        assert seed == 23

    def generate(self, prompt, **kwargs):
        yield from self.generated


class SyntheticDecoder:
    def get_inputs(self):
        return [SimpleNamespace(name=str(i), type="tensor(int64)") for i in range(3)]

    def run(self, _outputs, inputs):
        assert all(array.dtype == np.int64 for array in inputs.values())
        # Give each codec frame its own observable marker.
        return [np.repeat(inputs["0"], 2048).reshape(1, 1, -1)]


def engine(sequence):
    result = gguf.TaraGGUFAudition.__new__(gguf.TaraGGUFAudition)
    result.context = 1024
    result._llama = SyntheticLlama(sequence)
    result._decoder = SyntheticDecoder()
    result._guard = lambda: None
    result._lock = Lock()
    result._cancelled = Event()
    return result


def phrase(frames=12):
    codes = [gguf._AUDIO_BASE + layer * 4096 + frame
             for frame in range(frames) for layer in range(7)]
    return [*codes, gguf._END_SPEECH]


def test_bounded_context_rejects_unbounded_values(tmp_path):
    with pytest.raises(ValueError, match="1024 or 2048"):
        gguf.TaraGGUFAudition(tmp_path / "fake.gguf", tmp_path / "fake.onnx", context=0)
    with pytest.raises(ValueError, match="1024 or 2048"):
        gguf.TaraGGUFAudition(tmp_path / "fake.gguf", tmp_path / "fake.onnx", context=131072)


def test_critical_memory_checked_before_runtime_load(tmp_path, monkeypatch):
    monkeypatch.setattr(gguf.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="4\n"))
    with pytest.raises(gguf.TaraGGUFError, match="Critical"):
        gguf.TaraGGUFAudition(tmp_path / "fake.gguf", tmp_path / "fake.onnx")


def test_segmentation_preserves_words_and_capacity():
    texts = []

    class RecordingLlama:
        def tokenize(self, text, **kwargs):
            if text == b"<|audio|>":
                return [128000, gguf._START_AUDIO]
            texts.append(text.decode().removeprefix("tara: "))
            return list(range(len(text.split())))

    prompt = " ".join(["First section ends here."] * 12)
    # Capture the finalized segments, which use a second tokenization pass.
    llama = RecordingLlama()
    original = gguf._prompt
    completed = gguf.segment_prompts(llama, prompt, 1024)
    assert len(completed) > 1
    assert all(len(tokens) + 120 + 60 * (len(tokens) - 7) <= 1024 for tokens in completed)
    assert all(tokens[0] == original(SyntheticLlama(), "Hello")[0] for tokens in completed)
    assert any(text.endswith(".") for text in texts)


def test_overlap_preserves_every_frame_and_valid_zero_codes():
    chunks = list(engine(phrase()).stream("Hello."))
    assert len(chunks) > 1
    pcm = np.concatenate(chunks)
    assert pcm.size == 12 * 2048
    assert pcm[::2048].tolist() == list(range(12))


def test_cancel_stops_before_next_chunk():
    audition = engine(phrase())
    chunks = audition.stream("Hello.")
    assert next(chunks).size
    audition.cancel()
    with pytest.raises(gguf.TaraGGUFError, match="cancelled"):
        next(chunks)


@pytest.mark.parametrize("sequence", [phrase()[:-1], [1]])
def test_failed_synthesis_cannot_report_complete_voice(sequence):
    with pytest.raises(gguf.TaraGGUFError):
        list(engine(sequence).stream("The text response remains available."))
    assert engine(sequence).synthesize("The text response remains available.") is None


def test_max_tokens_stops_even_without_eos():
    endless = [
        gguf._AUDIO_BASE + (index % 7) * 4096 for index in range(2000)
    ]
    audition = engine(endless)
    with pytest.raises(gguf.TaraGGUFError, match="exceeded bounded context"):
        list(audition.stream("Hello."))
    assert audition.generated_tokens == 1024 - len(gguf._prompt(audition._llama, "Hello."))
