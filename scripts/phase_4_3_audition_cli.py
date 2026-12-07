#!/usr/bin/env python3
"""FRIDAY Phase 4.3 — Interactive voice audition utility (manual, non-disruptive).

Lets you pick a voice, type any text (or use identical sample sentences), switch
models (unloading the previous one to control RAM), adjust speed where supported,
and optionally play the generated WAV.

**Playback is manual only.** Nothing is played unless you (a) launch this utility
yourself with ``--play`` and (b) turn playback on and request it. Kilo Code never
launches this or touches a physical audio device. All automated tests use ``--mock``
(mocked audio, no models, no playback).

Voices:
  1) Kokoro Hinata   — English (approved, 1.14x)
  2) Kokoro hf_beta  — Hindi
  3) Indus Inaya     — Hindi / Hinglish
  4) Jugnu Lite      — English / Hindi / Hinglish

Usage (manual, in a terminal you control):
  source scripts/activate_friday_env.sh
  .local/venv-eval/bin/python scripts/phase_4_3_audition_cli.py            # generate only
  .local/venv-eval/bin/python scripts/phase_4_3_audition_cli.py --play     # + manual playback

Generated WAVs are written inside the authorized workspace (default: audition/phase_4_3/cli/).
"""

from __future__ import annotations

import argparse
import gc
import os
import struct
import subprocess
import sys
import time
import wave

# Identical sample sentences for fair comparison (one speaker per response).
SAMPLES = [
    ("english", "Hello, I am Friday. How can I help you today?"),
    ("devanagari_hindi", "नमस्ते, मैं फ्राइडे हूँ। आज आप कैसे हैं?"),
    ("roman_hindi", "Aaj mausam accha hai, chalo bahar chalte hain."),
    ("everyday_hinglish", "Mera phone battery low hai, please charger la do."),
    ("technical_hinglish", "Server RAM 16GB hai, API config update kar do."),
    ("gentle_emotional", "Bilkul, main aapki madad karungi. Aap bas thoda intezaar kijiye."),
]

KOKORO_WEIGHTS = os.path.expanduser(
    "~/Library/Application Support/Friday/voices/hinata/kokoro-v1.0.onnx"
)
KOKORO_VOICES = os.path.expanduser(
    "~/Library/Application Support/Friday/voices/hinata/voices-v1.0.bin"
)
HINATA_VECTOR = os.path.expanduser(
    "~/Library/Application Support/Friday/voices/hinata/hinata_voice.npy"
)
REFERENCE_WAV = os.path.join("audition", "phase_4_3", "kokoro", "02_devanagari_hindi.wav")
INDUS_CONFIG = os.path.join(".local", "models", "indus", "config.local.yaml")

VOICES = [
    {"id": "kokoro-hinata", "label": "Kokoro Hinata (English, 1.14x)"},
    {"id": "kokoro-hf_beta", "label": "Kokoro hf_beta (Hindi)"},
    {"id": "indus-inaya", "label": "Indus Inaya (Hindi/Hinglish)"},
    {"id": "jugnu-lite", "label": "Jugnu Lite (English/Hindi/Hinglish)"},
    {"id": "libra-nina", "label": "Libra-TTS Nina (EN/HI/Hinglish, calm)"},
]


def _write_silence_wav(path: str, seconds: float = 0.2, sr: int = 24000) -> None:
    n = int(seconds * sr)
    with wave.open(path, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(struct.pack("<" + "h" * n, *([0] * n)))


class BaseModel:
    name = "base"
    supports_speed = False
    speed = 1.0

    def load(self) -> None:
        raise NotImplementedError

    def synthesize(self, text: str, out_path: str) -> float:
        raise NotImplementedError

    def unload(self) -> None:
        gc.collect()


class MockModel(BaseModel):
    """Deterministic mock: writes a tiny WAV, no models, no audio device."""

    def __init__(self, name: str):
        self.name = name
        self.supports_speed = True
        self.speed = 1.0
        self.loaded = False

    def load(self) -> None:
        self.loaded = True

    def synthesize(self, text: str, out_path: str) -> float:
        t0 = time.perf_counter()
        _write_silence_wav(out_path)
        return time.perf_counter() - t0

    def unload(self) -> None:
        self.loaded = False
        gc.collect()


class KokoroModel(BaseModel):
    supports_speed = True

    def __init__(self, name: str, voice, lang: str, speed: float, vector_path: str | None = None):
        self.name = name
        self.voice = voice
        self.lang = lang
        self.speed = speed
        self.vector_path = vector_path
        self._kokoro = None
        self._voice = None

    def load(self) -> None:
        if os.getenv("FRIDAY_AUDITION_TEST_MISSING_KOKORO"):
            raise ModuleNotFoundError("kokoro_onnx")
        import numpy as np
        from kokoro_onnx import Kokoro

        self._kokoro = Kokoro(KOKORO_WEIGHTS, KOKORO_VOICES)
        self._voice = np.load(self.vector_path) if self.vector_path else self.voice

    def synthesize(self, text: str, out_path: str) -> float:
        import soundfile as sf

        t0 = time.perf_counter()
        audio, sr = self._kokoro.create(text, voice=self._voice, speed=self.speed, lang=self.lang)
        sf.write(out_path, audio, sr)
        return time.perf_counter() - t0

    def unload(self) -> None:
        self._kokoro = None
        self._voice = None
        gc.collect()


class IndusModel(BaseModel):
    supports_speed = False

    def __init__(self):
        self.name = "indus-inaya"
        self._model = None
        self._voice = None

    def load(self) -> None:
        from pocket_tts import TTSModel

        self._model = TTSModel.load_model(config=INDUS_CONFIG, quantize=True)
        self._voice = self._model.get_state_for_audio_prompt(REFERENCE_WAV)

    def synthesize(self, text: str, out_path: str) -> float:
        t0 = time.perf_counter()
        audio = self._model.generate_audio(self._voice, text)
        import soundfile as sf

        sf.write(out_path, audio.detach().cpu().numpy(), self._model.sample_rate)
        return time.perf_counter() - t0

    def unload(self) -> None:
        self._model = None
        self._voice = None
        gc.collect()


class JugnuModel(BaseModel):
    supports_speed = False

    def __init__(self):
        self.name = "jugnu-lite"
        self._tts = None
        self._voice = None

    def load(self) -> None:
        from jugnu_tts import Jugnu

        self._tts = Jugnu("lite")
        self._voice = self._tts.clone(REFERENCE_WAV)

    def synthesize(self, text: str, out_path: str) -> float:
        t0 = time.perf_counter()
        self._tts.speak(text, self._voice, out=out_path)
        return time.perf_counter() - t0

    def unload(self) -> None:
        self._tts = None
        self._voice = None
        gc.collect()


class LibraModel(BaseModel):
    supports_speed = False

    def __init__(self):
        self.name = "libra-nina"
        self._tts = None

    def load(self) -> None:
        from libra_tts import LibraTTS

        self._tts = LibraTTS()

    def synthesize(self, text: str, out_path: str) -> float:
        import re

        lang = "hi" if re.search(r"[\u0900-\u097F]", text) else "en"
        t0 = time.perf_counter()
        audio = self._tts.synthesize(text, voice="nina", style="calm", lang=lang)
        self._tts.save(out_path, audio)
        return time.perf_counter() - t0

    def unload(self) -> None:
        self._tts = None
        gc.collect()


def build_model(choice: int, mock: bool) -> BaseModel:
    if mock:
        return MockModel(VOICES[choice]["id"])
    if choice == 0:
        return KokoroModel("kokoro-hinata", voice=None, lang="en-us", speed=1.14,
                           vector_path=HINATA_VECTOR)
    if choice == 1:
        return KokoroModel("kokoro-hf_beta", voice="hf_beta", lang="hi", speed=1.0)
    if choice == 2:
        return IndusModel()
    if choice == 3:
        return JugnuModel()
    return LibraModel()


def _play(path: str) -> None:
    try:
        subprocess.run(["afplay", path], check=False)
    except FileNotFoundError:
        print("[afplay not found; cannot play on this system]")


def main() -> int:
    parser = argparse.ArgumentParser(description="FRIDAY interactive voice audition (manual).")
    parser.add_argument("--play", action="store_true", help="allow manual playback (afplay)")
    parser.add_argument("--mock", action="store_true", help="mocked audio, no models (for tests)")
    parser.add_argument("--out", default=os.path.join("audition", "phase_4_3", "cli"))
    args = parser.parse_args()

    # Non-disruptive: enable strict isolation unless the user explicitly asked for playback.
    if not args.play:
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
        from safe_entrypoint import enable_isolation

        enable_isolation()

    os.makedirs(args.out, exist_ok=True)
    current: BaseModel | None = None
    current_choice = -1
    playback = False
    counter = 0

    def print_menu() -> None:
        state = "none" if current is None else current.name
        speed = "n/a" if current is None or not current.supports_speed else f"{current.speed:.2f}x"
        print("\n=== FRIDAY Voice Audition ===")
        for i, v in enumerate(VOICES, 1):
            mark = "*" if current is not None and (i - 1) == current_choice else " "
            print(f" {mark}{i}) {v['label']}")
        print(f" current: {state} | speed: {speed} | playback: {'on' if playback else 'off'}")
        print(" type text to speak | 'l' samples | 'sample N' | 's' speed | 'p' playback | 'x' exit")

    print_menu()
    while True:
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nbye")
            break
        if not line:
            continue
        low = line.lower()
        if low in ("x", "exit", "quit"):
            print("bye")
            break
        if low.isdigit() and 1 <= int(low) <= len(VOICES):
            choice = int(low) - 1
            if current is not None and choice == current_choice:
                print(f"[already loaded: {current.name}]")
                continue
            if current is not None:
                current.unload()
                print(f"[unloaded {current.name}]")
            current = build_model(choice, args.mock)
            print(f"[loading {current.name} ...]")
            try:
                current.load()
            except (ModuleNotFoundError, ImportError) as exc:
                missing = getattr(exc, "name", None) or exc
                print(f"[failed to load {current.name}: missing dependency '{missing}'. "
                      f"Install the eval deps: scripts/requirements_phase_4_3_eval.txt]")
                current = None
                current_choice = -1
                print_menu()
                continue
            except Exception as exc:  # noqa: BLE001 - never crash the audition
                print(f"[failed to load {current.name}: {type(exc).__name__}: {exc}]")
                current = None
                current_choice = -1
                print_menu()
                continue
            current_choice = choice
            print(f"[loaded {current.name}]")
            print_menu()
            continue
        if low == "l":
            for i, (name, text) in enumerate(SAMPLES, 1):
                print(f"  {i}) {name}: {text}")
            continue
        if low.startswith("sample"):
            parts = low.split()
            if len(parts) == 2 and parts[1].isdigit() and 1 <= int(parts[1]) <= len(SAMPLES):
                if current is None:
                    print("[select a voice first]")
                    continue
                text = SAMPLES[int(parts[1]) - 1][1]
            else:
                print("[usage: sample N]")
                continue
        elif low == "s":
            if current is None or not current.supports_speed:
                print("[speed not adjustable for the selected model]")
                continue
            try:
                current.speed = float(input("speed (e.g. 1.14): ").strip())
            except ValueError:
                print("[invalid speed]")
            print_menu()
            continue
        elif low == "p":
            if not args.play:
                print("[playback disabled; relaunch with --play to enable manual playback]")
                continue
            playback = not playback
            print(f"[playback {'on' if playback else 'off'}]")
            continue
        else:
            text = line

        if current is None:
            print("[select a voice first]")
            continue
        counter += 1
        out_path = os.path.join(args.out, f"{current.name}_{counter:02d}.wav")
        latency = current.synthesize(text, out_path)
        print(f"[{current.name}] {latency:.3f}s -> {out_path}")
        if playback and args.play:
            _play(out_path)
        print_menu()

    if current is not None:
        current.unload()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
