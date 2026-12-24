"""Audio package root for Friday."""

from friday.audio.config import DEFAULT_AUDIO_CONFIG, AudioConfig
from friday.audio.conversation import HandsFreeController
from friday.audio.devices import AudioDevice, get_default_microphone, list_microphones
from friday.audio.expression import (
    EXPRESSION_PROFILES,
    ExpressionTuning,
    SpeechExpression,
    select_expression_for_context,
)
from friday.audio.multilingual import detect_response_language, resolve_stt_language
from friday.audio.native_voice import NativeVoiceSession, is_native_voice_supported
from friday.audio.playback import PlaybackManager
from friday.audio.processing import calculate_rms_and_peak, pcm16_to_wav_bytes
from friday.audio.recorder import AudioRecorder
from friday.audio.session import ContinuousListener, ConversationState
from friday.audio.speech_pipeline import MultilingualSpeechPipeline, SpeechTurnResult
from friday.audio.speech_segmenter import SpeechSegmenter
from friday.audio.streaming_tts import StreamingTTSCoordinator
from friday.audio.stt import TranscriptionResult, WhisperEngine
from friday.audio.tts import PCMPlayer, TTSEngine, prepare_speech_text
from friday.audio.vad import SpeechEndpointDetector, VADDecision, VoiceActivityDetector
from friday.audio.voice_profile import VoiceProfile, VoiceRegistry
from friday.audio.wake_word import ListenerState, WakeWordEngine, WakeWordEvent, WakeWordListener

__all__ = [
    "AudioConfig",
    "AudioDevice",
    "AudioRecorder",
    "ContinuousListener",
    "ConversationState",
    "DEFAULT_AUDIO_CONFIG",
    "EXPRESSION_PROFILES",
    "ExpressionTuning",
    "HandsFreeController",
    "ListenerState",
    "MultilingualSpeechPipeline",
    "NativeVoiceSession",
    "PCMPlayer",
    "PlaybackManager",
    "SpeechEndpointDetector",
    "SpeechExpression",
    "SpeechSegmenter",
    "SpeechTurnResult",
    "StreamingTTSCoordinator",
    "TTSEngine",
    "TranscriptionResult",
    "VADDecision",
    "VoiceActivityDetector",
    "WakeWordEngine",
    "WakeWordEvent",
    "WakeWordListener",
    "WhisperEngine",
    "calculate_rms_and_peak",
    "detect_response_language",
    "get_default_microphone",
    "is_native_voice_supported",
    "list_microphones",
    "pcm16_to_wav_bytes",
    "prepare_speech_text",
    "resolve_stt_language",
    "select_expression_for_context",
    "VoiceProfile",
    "VoiceRegistry",
]
