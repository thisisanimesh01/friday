"""Audio speech synthesis engines package.

Provides modular backends:
- NativeTTSEngine: macOS `say`CoreAudio synthesis (explicit fallback).
- NeuralTTSEngine: Kokoro-82M ONNX local neural voice synthesis with custom Hinata conditioning.
- OrpheusTTSEngine: pretrained Orpheus TTS (Tara, English-only, 4-bit MLX).
"""

from friday.audio.engines.groq_orpheus import GroqOrpheusTTSEngine
from friday.audio.engines.native import NativeTTSEngine
from friday.audio.engines.neural import NeuralTTSEngine
from friday.audio.engines.orpheus import OrpheusTTSEngine

__all__ = ["NativeTTSEngine", "NeuralTTSEngine", "OrpheusTTSEngine", "GroqOrpheusTTSEngine"]
