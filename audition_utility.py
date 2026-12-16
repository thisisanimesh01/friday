#!/usr/bin/env python3
"""FRIDAY Phase 4.6 — Sarvam TTS Audition Utility.

Generates nine WAV samples (3 speakers × 3 languages) using the Sarvam Bulbul v4 Flash model.
Output directory: ~/Desktop/friday workspace/samples/audition_4612/

Speakers (female, warm, natural):
- ishita_enhi_customer (Hinglish/English-Hindi code-mixed customer care)
- simran_enhi_customer (Hinglish/English-Hindi code-mixed customer care)
- ritu_hi_customer_warm (Hindi customer care warm)

Languages:
- English (en-IN)
- Hindi (hi-IN)
- Hinglish (en-IN with code-mixed text)

Usage:
    source scripts/activate_friday_env.sh
    python audition_utility.py

Requires SARVAM_API_KEY in .env (manual authorization required).
"""

import base64
import os
import sys
import wave
from pathlib import Path
from typing import Optional

import requests
from dotenv import load_dotenv

# Load environment from project root
PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(PROJECT_ROOT / ".env")

SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")
SARVAM_API_URL = "https://api.sarvam.ai/text-to-speech"

# Model and speaker configuration
MODEL = "bulbul:v4-flash"
SPEAKERS = {
    "ishita_enhi_customer": "Ishita (Hinglish customer care)",
    "simran_enhi_customer": "Simran (Hinglish customer care)",
    "ritu_hi_customer_warm": "Ritu (Hindi customer care warm)",
}

# Test sentences for each language
SENTENCES = {
    "en": "Good morning, sir. I hope you're doing well. What shall we work on today?",
    "hi": "सुप्रभात सर। आप कैसे हैं? आज मैं आपकी क्या मदद कर सकती हूँ?",
    "hinglish": "Good morning sir! आज आपका क्या plan है? मैं आपकी help करने के लिए ready हूँ।",
}

# Language codes for each sentence
LANGUAGE_CODES = {
    "en": "en-IN",
    "hi": "hi-IN",
    "hinglish": "en-IN",  # Hinglish uses en-IN with code-mixed text
}

OUTPUT_DIR = Path.home() / "Desktop" / "friday workspace" / "samples" / "audition_4612"


def validate_wav_header(filepath: Path) -> bool:
    """Validate WAV file has proper header and non-silent audio."""
    try:
        with wave.open(str(filepath), "rb") as wf:
            # Check format
            if wf.getnchannels() != 1:
                print(f"  ✗ {filepath.name}: Not mono ({wf.getnchannels()} channels)")
                return False
            if wf.getsampwidth() != 2:
                print(f"  ✗ {filepath.name}: Not 16-bit ({wf.getsampwidth()*8}-bit)")
                return False
            if wf.getframerate() not in (22050, 24000, 44100, 48000):
                print(f"  ✗ {filepath.name}: Unexpected sample rate ({wf.getframerate()} Hz)")
                return False

            # Check for non-silent audio
            frames = wf.readframes(wf.getnframes())
            if not frames:
                print(f"  ✗ {filepath.name}: Empty audio data")
                return False

            # Check RMS > threshold (non-silent)
            import struct
            samples = struct.unpack(f"<{len(frames)//2}h", frames)
            rms = (sum(s*s for s in samples) / len(samples)) ** 0.5
            if rms < 100:  # Very low threshold for silence detection
                print(f"  ✗ {filepath.name}: Audio appears silent (RMS={rms:.1f})")
                return False

            print(f"  ✓ {filepath.name}: Valid WAV ({wf.getframerate()} Hz, mono, 16-bit, {wf.getnframes()} frames, RMS={rms:.1f})")
            return True
    except Exception as e:
        print(f"  ✗ {filepath.name}: Invalid WAV - {e}")
        return False


def synthesize_sarvam(text: str, speaker: str, language_code: str) -> Optional[bytes]:
    """Call Sarvam TTS API and return raw WAV bytes."""
    if not SARVAM_API_KEY:
        print("  ✗ SARVAM_API_KEY not set in .env")
        return None

    headers = {
        "api-subscription-key": SARVAM_API_KEY,
        "Content-Type": "application/json",
    }

    payload = {
        "text": text,
        "language_code": language_code,
        "model": MODEL,
        "speaker": speaker,
        "pace": 1.0,
        "pitch": 0.0,
        "loudness": 1.0,
    }

    try:
        response = requests.post(SARVAM_API_URL, headers=headers, json=payload, timeout=30)
        if response.status_code != 200:
            error_msg = response.text[:500] if response.text else "No error details"
            print(f"  ✗ API Error {response.status_code}: {error_msg}")
            return None

        data = response.json()
        audios = data.get("audios", [])
        if not audios:
            print("  ✗ No audio returned in response")
            return None

        # Decode base64 audio
        audio_b64 = audios[0]
        audio_bytes = base64.b64decode(audio_b64)
        return audio_bytes

    except requests.Timeout:
        print("  ✗ Request timeout")
        return None
    except requests.RequestException as e:
        print(f"  ✗ Network error: {type(e).__name__}")
        return None
    except Exception as e:
        print(f"  ✗ Unexpected error: {type(e).__name__}: {e}")
        return None


def main():
    print("=" * 60)
    print("FRIDAY Sarvam TTS Audition Utility")
    print("=" * 60)
    print(f"Model: {MODEL}")
    print(f"Output: {OUTPUT_DIR}")
    print()

    # Check API key
    if not SARVAM_API_KEY:
        print("ERROR: SARVAM_API_KEY not found in .env")
        print("Please add SARVAM_API_KEY=your_key to .env (permission 600)")
        return 1

    # Mask key for display
    masked_key = SARVAM_API_KEY[:8] + "..." + SARVAM_API_KEY[-4:] if len(SARVAM_API_KEY) > 12 else "***"
    print(f"Using API key: {masked_key}")
    print()

    # Create output directory
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # Generate samples
    total = len(SPEAKERS) * len(SENTENCES)
    success = 0
    failed = []

    for speaker_id, speaker_name in SPEAKERS.items():
        print(f"Speaker: {speaker_name} ({speaker_id})")
        for lang_code, text in SENTENCES.items():
            lang_name = {"en": "English", "hi": "Hindi", "hinglish": "Hinglish"}[lang_code]
            print(f"  Generating {lang_name}...", end=" ")

            language_code = LANGUAGE_CODES[lang_code]
            audio_bytes = synthesize_sarvam(text, speaker_id, language_code)

            if audio_bytes:
                filename = f"{speaker_id}_{lang_code}.wav"
                filepath = OUTPUT_DIR / filename
                try:
                    filepath.write_bytes(audio_bytes)
                    if validate_wav_header(filepath):
                        success += 1
                    else:
                        failed.append(filename)
                        filepath.unlink(missing_ok=True)
                except Exception as e:
                    print(f"  ✗ Write failed: {e}")
                    failed.append(filename)
            else:
                failed.append(f"{speaker_id}_{lang_code}.wav")

    print()
    print("=" * 60)
    print(f"Results: {success}/{total} samples generated successfully")
    if failed:
        print(f"Failed: {', '.join(failed)}")
    print("=" * 60)

    if success == total:
        print("All samples generated successfully!")
        print(f"Output directory: {OUTPUT_DIR}")
        return 0
    else:
        print("Some samples failed. Check errors above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
