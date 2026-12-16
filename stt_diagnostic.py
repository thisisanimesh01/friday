#!/usr/bin/env python3
"""FRIDAY STT Diagnostic Utility.

Standalone utility for testing English, Hindi, and Hinglish speech recognition
independently of LLM and TTS. Uses mocked or real microphone input.

Usage:
    # Test with real microphone (manual)
    source scripts/activate_friday_env.sh
    python stt_diagnostic.py --mic

    # Test with pre-recorded audio file
    python stt_diagnostic.py --file samples/test_hindi.wav

    # Test Groq STT with mocked audio
    python stt_diagnostic.py --mock groq

    # Test local Whisper STT with mocked audio
    python stt_diagnostic.py --mock local

    # Test all providers
    python stt_diagnostic.py --all

Environment:
    Requires .env with:
    - GROQ_API for Groq STT
    - CLOUD_STT_AUTHORIZED=true for online STT
    - STT_PROVIDER=groq to use Groq

Output:
    Redacted failure categories: microphone_error, empty_audio, auth_failure,
    api_error, timeout, empty_transcript, rejected_transcript
"""

import argparse
import os
import sys
import time
from pathlib import Path

# Ensure project root is on path
PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from dotenv import load_dotenv
load_dotenv(PROJECT_ROOT / ".env")

from friday.audio.stt import (
    WhisperEngine,
    GroqSTTEngine,
    SherpaSTTEngine,
    MultilingualSTTEngine,
    make_stt_engine,
    TranscriptionResult,
)
from friday.audio.processing import pcm16_to_wav_bytes


# Mock audio samples (16kHz mono PCM16 silence for testing)
def generate_mock_pcm16(duration_s: float = 2.0, sample_rate: int = 16000) -> bytes:
    """Generate mock PCM16 audio (silence)."""
    num_samples = int(duration_s * sample_rate)
    return b"\x00\x00" * num_samples


def generate_mock_speech_pcm16(duration_s: float = 2.0, sample_rate: int = 16000, freq: int = 440) -> bytes:
    """Generate mock PCM16 audio (sine wave for testing)."""
    import math
    num_samples = int(duration_s * sample_rate)
    samples = []
    for i in range(num_samples):
        # Generate sine wave
        t = i / sample_rate
        value = int(16383 * math.sin(2 * math.pi * freq * t))
        samples.append(value & 0xFF)
        samples.append((value >> 8) & 0xFF)
    return bytes(samples)


def test_stt_engine(engine, name: str, pcm_bytes: bytes, language_hint: str = "auto") -> dict:
    """Test an STT engine and return redacted result."""
    print(f"\n{'='*60}")
    print(f"Testing: {name}")
    print(f"{'='*60}")
    print(f"Engine available: {engine.is_available()}")
    print(f"Audio duration: {len(pcm_bytes) / 32000:.2f}s")
    print(f"Language hint: {language_hint}")

    if not engine.is_available():
        print("Result: ENGINE_UNAVAILABLE")
        return {"category": "engine_unavailable", "text": "", "language": "", "confidence": 0.0}

    start = time.perf_counter()
    try:
        result = engine.transcribe_pcm16(pcm_bytes, language_hint=language_hint)
        elapsed = (time.perf_counter() - start) * 1000
    except Exception as e:
        print(f"Result: EXCEPTION - {type(e).__name__}")
        return {"category": "exception", "text": "", "language": "", "confidence": 0.0, "error": type(e).__name__}

    print(f"Latency: {elapsed:.1f}ms")
    print(f"Text: '{result.text}'")
    print(f"Language: {result.language}")
    print(f"Confidence: {result.confidence:.2f}")
    print(f"Error: {result.error or 'None'}")
    print(f"Needs clarification: {result.needs_clarification}")
    print(f"Code switched: {result.code_switched}")

    # Determine redacted failure category
    if result.error:
        if "timeout" in str(result.error).lower():
            category = "timeout"
        elif "network" in str(result.error).lower() or "unauthorized" in str(result.error).lower():
            category = "auth_failure"
        elif "api" in str(result.error).lower():
            category = "api_error"
        else:
            category = "api_error"
    elif not result.text or not result.text.strip():
        category = "empty_transcript"
    elif result.needs_clarification:
        category = "rejected_transcript"
    elif result.confidence < 0.35:
        category = "rejected_transcript"
    else:
        category = "success"

    print(f"Category: {category.upper()}")
    return {
        "category": category,
        "text": result.text,
        "language": result.language,
        "confidence": result.confidence,
        "error": result.error,
        "needs_clarification": result.needs_clarification,
        "code_switched": result.code_switched,
        "latency_ms": elapsed,
    }


def run_mock_tests(provider: str = "all"):
    """Exercise the transport using a synthetic response and dummy credentials."""
    from types import SimpleNamespace
    from unittest.mock import patch

    from friday.audio import stt

    mock_audio = generate_mock_speech_pcm16(2.0)
    if provider in ("local", "all"):
        print(f"Generated {len(mock_audio)} bytes of synthetic mono PCM16.")
    if provider in ("groq", "all"):
        response = SimpleNamespace(
            status_code=200,
            json=lambda: {"text": "Synthetic response", "language": "en"},
        )
        with patch.dict(os.environ, {"FRIDAY_MODE": "online", "CLOUD_STT_AUTHORIZED": "true"}):
            with (
                patch("friday.runtime_mode.get_connectivity_status", return_value="connected"),
                patch.object(stt.requests, "post", return_value=response),
            ):
                engine = GroqSTTEngine(api_key="dummy", model="whisper-large-v3")
                test_stt_engine(engine, "GroqSTTEngine (mock transport)", mock_audio)


def run_file_test(filepath: str):
    """Run STT test on an audio file."""
    print(f"\n{'='*60}")
    print("LOCAL FILE TEST")
    print(f"{'='*60}")

    from friday.security.privacy_guard import PrivacyViolationError, validate_workspace_path

    try:
        path = validate_workspace_path(filepath)
    except PrivacyViolationError:
        print("Audio file is outside the authorized workspace or protected.")
        return
    if not path.exists():
        print(f"File not found: {filepath}")
        return

    # Read WAV file and convert to PCM16
    import wave
    with wave.open(str(path), "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        n_frames = wf.getnframes()
        frames = wf.readframes(n_frames)

    print(f"File format: {n_channels}ch, {sampwidth*8}-bit, {framerate}Hz, {n_frames} frames")

    # Convert to mono 16kHz PCM16 if needed
    import numpy as np
    if sampwidth != 2:
        print(f"Unsupported sample width: {sampwidth}")
        return

    samples = np.frombuffer(frames, dtype=np.int16)
    if n_channels == 2:
        samples = samples.reshape(-1, 2).mean(axis=1).astype(np.int16)

    if framerate != 16000:
        # Resample
        ratio = 16000 / framerate
        new_length = int(len(samples) * ratio)
        old_indices = np.arange(len(samples))
        new_indices = np.arange(new_length) / ratio
        samples = np.interp(new_indices, old_indices, samples).astype(np.int16)

    pcm_bytes = samples.tobytes()
    print(f"Converted to: mono, 16-bit, 16kHz, {len(pcm_bytes)/32000:.2f}s")

    # Test with all available engines
    engines = []

    # Local Whisper
    engines.append(("WhisperEngine(base)", WhisperEngine(model_name="base", language="auto")))
    engines.append(("WhisperEngine(small)", WhisperEngine(model_name="small", language="auto")))

    # Multilingual
    try:
        engines.append(("MultilingualSTTEngine(small)", MultilingualSTTEngine(model_name="small")))
    except Exception:
        pass

    for name, engine in engines:
        if engine.is_available():
            test_stt_engine(engine, name, pcm_bytes)
        else:
            print(f"\n{name}: NOT AVAILABLE")


def run_mic_test(duration: float, language: str) -> int:
    """Capture one explicitly requested microphone sample in memory."""
    import math

    if os.getenv("FRIDAY_TEST_MODE", "").lower() in {"1", "true", "yes"}:
        print("Live microphone capture is disabled in test mode.")
        return 1
    if not math.isfinite(duration) or not 1 <= duration <= 20:
        print("Recording duration must be between 1 and 20 seconds.")
        return 1
    from friday.audio.stt import GroqSTTEngine
    from friday.personality import sanitize_terminal_text

    if os.getenv("STT_PROVIDER", "").lower() != "groq":
        print("Set STT_PROVIDER=groq to select the production Groq backend.")
        return 1
    engine = make_stt_engine(language, cloud_only=True)
    if not isinstance(engine, GroqSTTEngine) or not engine.is_available():
        print("Groq STT is unavailable. Check authorization, credential presence and mode.")
        return 1

    try:
        import numpy as np
        import sounddevice as sd

        sample_rate = 16000
        print(f"Speak now ({duration:g}s, request language {language})...", flush=True)
        samples = sd.rec(int(duration * sample_rate), samplerate=sample_rate,
                         channels=1, dtype="int16", blocking=True)
        rms = np.sqrt(np.mean(samples.astype(np.float32) ** 2))
        print(f"Captured {len(samples) / sample_rate:.2f}s at {sample_rate} Hz mono. RMS {rms:.1f}.")
    except (Exception, KeyboardInterrupt) as exc:
        print(f"Microphone capture ended ({type(exc).__name__}).")
        return 1

    if not np.any(samples):
        print("No speech audio captured.")
        return 1
    result = engine.transcribe_pcm16(samples.tobytes(), sample_rate, language_hint=language)
    print(f"Detected language: {sanitize_terminal_text(result.language or 'unknown')}")
    print(f"STT status: {result.error or ('ok' if result.text.strip() else 'empty_transcript')}")
    if result.text.strip():
        print(sanitize_terminal_text(result.text))
    return int(bool(result.error) or not result.text.strip())


def run_all_tests():
    """Run all available tests."""
    print("\n" + "="*60)
    print("COMPREHENSIVE STT DIAGNOSTIC")
    print("="*60)

    # Test engine availability
    print("\n--- Engine Availability ---")
    engines = [
        ("WhisperEngine(base)", WhisperEngine(model_name="base", language="auto")),
        ("WhisperEngine(small)", WhisperEngine(model_name="small", language="auto")),
    ]
    try:
        engines.append(("MultilingualSTTEngine(small)", MultilingualSTTEngine(model_name="small")))
    except Exception:
        pass

    if os.getenv("GROQ_API") and os.getenv("CLOUD_STT_AUTHORIZED", "false").lower() in ("1", "true", "yes"):
        engines.append(("GroqSTTEngine(whisper-large-v3)", GroqSTTEngine(model="whisper-large-v3", language="auto")))
        engines.append(("GroqSTTEngine(whisper-large-v3-turbo)", GroqSTTEngine(model="whisper-large-v3-turbo", language="auto")))

    for name, engine in engines:
        available = engine.is_available()
        print(f"  {name}: {'AVAILABLE' if available else 'NOT AVAILABLE'}")

    # Mock tests
    run_mock_tests()

def main():
    parser = argparse.ArgumentParser(description="FRIDAY STT Diagnostic Utility")
    parser.add_argument("--mock", choices=["groq", "local", "all"], help="Run with mock audio")
    parser.add_argument("--file", type=str, help="Test with audio file")
    parser.add_argument("--mic", action="store_true", help="Live microphone test")
    parser.add_argument("--language", choices=["en", "hi", "auto"], default="auto")
    parser.add_argument("--duration", type=float, default=5.0, help="Mic test duration (seconds)")
    parser.add_argument("--all", action="store_true", help="Run all tests")

    args = parser.parse_args()

    if args.mock:
        run_mock_tests(args.mock)
    elif args.file:
        run_file_test(args.file)
    elif args.mic:
        return run_mic_test(args.duration, args.language)
    elif args.all:
        run_all_tests()
    else:
        parser.print_help()


if __name__ == "__main__":
    raise SystemExit(main())