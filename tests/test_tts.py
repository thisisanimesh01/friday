from unittest.mock import patch

from friday.audio.playback import PlaybackManager
from friday.audio.session import ContinuousListener, ConversationState
from friday.audio.tts import TTSEngine, prepare_speech_text


def test_prepare_speech_text():
    # 1. Code blocks and inline code
    markdown_text = (
        "# System Status\n"
        "Here is the code:\n"
        "```python\nprint('hello')\n```\n"
        "Use the `ls` command or visit https://example.com for info."
    )
    cleaned = prepare_speech_text(markdown_text)
    assert "[code block omitted]" in cleaned
    assert "print('hello')" not in cleaned
    assert "ls command" in cleaned
    assert "https://example.com" not in cleaned
    assert "link" in cleaned
    assert "#" not in cleaned










def test_playback_manager_microphone_gating():
    tts_engine = TTSEngine()
    manager = PlaybackManager(tts_engine=tts_engine)
    listener = ContinuousListener()
    listener.start()
    assert listener.state == ConversationState.STANDBY

    with patch.object(tts_engine, "speak", return_value=True):
        # speak() should gate microphone listener during speech and restore afterward
        success = manager.speak("Response text", listener=listener)
        assert success is True
        assert listener.state == ConversationState.STANDBY
