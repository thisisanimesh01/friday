"""Phase 0.4 foundation-acceptance guards.

Locks in verified foundation behaviours: memory-disabled honesty, deterministic
repeatability, robustness to invalid/ambiguous input, and sensitive-data blocking.
"""

from friday.app import _conversation_context, is_sensitive
from friday.core.router import get_capability_router
from friday.memory.memory_manager import is_memory_enabled, set_memory_enabled


def test_memory_disabled_is_honest():
    set_memory_enabled(False)
    assert is_memory_enabled() is False
    set_memory_enabled(True)
    assert is_memory_enabled() is True


def test_deterministic_request_is_repeatable():
    router = get_capability_router()
    a = router.route("what is 2 plus 2")
    b = router.route("what is 2 plus 2")
    assert a.intent == b.intent == "calculate"


def test_invalid_and_ambiguous_input_do_not_raise():
    history = [("What is a rainbow?", "Light bent by raindrops.")]
    for weird in ("asdfqwer zzz", "Do the thing", "", "   ", "???"):
        out = _conversation_context(weird, history)
        assert isinstance(out, str)


def test_sensitive_variants_blocked():
    for text in ("my password is x", "show api_key", "the secret token", "read .env"):
        assert is_sensitive(text), text
    assert not is_sensitive("what is the weather today")
