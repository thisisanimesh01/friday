"""Audio speech synthesis engines package.

Provides the production Hannah engine:
- GroqOrpheusTTSEngine: Groq Orpheus TTS (canopylabs/orpheus-v1-english, speaker hannah).
"""

from friday.audio.engines.groq_orpheus import GroqOrpheusTTSEngine

__all__ = ["GroqOrpheusTTSEngine"]
