"""Phase 0.4 memory spelling normalization + verified-success regressions.

Reproduces the physical failure:
  User: Remember, my favourite colour is black.
  FRIDAY: I'll remember that your favourite colour is black.
  User: What is my favorite color?
  FRIDAY: I don't know your favorite color.

British/American spelling variants must resolve to the same canonical key.
"""

from friday.memory.local import get_all_preferences, init_db
from friday.memory.memory_manager import (
    clear_memory,
    handle_explicit_memory,
    set_memory_enabled,
    set_private_session,
)
from friday.memory.normalize import canonical_fact_key, normalize_spelling


def setup_function():
    init_db()
    set_memory_enabled(True)
    set_private_session(False)
    clear_memory()


def teardown_function():
    clear_memory()


def test_canonical_key_normalizes_british_american():
    assert canonical_fact_key("Favourite Colour") == canonical_fact_key("favorite color")
    assert canonical_fact_key("Favorite  Colour") == "favorite color"
    assert normalize_spelling("the colour of honour") == "the color of honor"


def test_british_store_american_recall():
    ack = handle_explicit_memory("Remember, my favourite colour is black")
    assert ack and "black" in ack
    assert handle_explicit_memory("What is my favorite color?") == "Your favorite color is black."
    assert handle_explicit_memory("What is my favourite colour?") == "Your favorite color is black."


def test_punctuation_and_contraction_recall():
    handle_explicit_memory("Remember, my favourite colour is black")
    assert "black" in handle_explicit_memory("what's my favorite colour?")


def test_update_and_forget_across_spelling():
    handle_explicit_memory("Remember, my favourite colour is black")
    assert "blue" in handle_explicit_memory("Remember, my favourite colour is now blue")
    assert handle_explicit_memory("what is my favorite color") == "Your favorite color is blue."
    assert "forgotten" in handle_explicit_memory("forget my favorite color")
    assert handle_explicit_memory("what is my favorite color") == "I don't know your favorite color."


def test_success_only_claimed_when_persisted():
    # A normal remember path persists and acknowledges; prefs confirm the write.
    ack = handle_explicit_memory("Remember, my name is Sam")
    assert ack and "Sam" in ack
    assert get_all_preferences().get("fact:personal:name") == "Sam"


def test_restart_persistence_roundtrip():
    handle_explicit_memory("Remember, my favourite colour is black")
    # Simulate a fresh process reading persisted preferences.
    prefs = get_all_preferences()
    assert prefs.get("fact:personal:favorite color") == "black"
    assert handle_explicit_memory("What is my favorite color?") == "Your favorite color is black."
    clear_memory()
