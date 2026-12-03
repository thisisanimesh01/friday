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


def test_name_correction_and_replacement():
    # Physical failure: name stored as "animation" then never updated.
    assert "animation" in handle_explicit_memory("Remember, my name is animation")
    assert "Animesh" in handle_explicit_memory("My name is Animesh")
    assert handle_explicit_memory("What is my name?") == "Your name is Animesh."
    # Explicit correction / replacement forms.
    assert "Ace" in handle_explicit_memory("Change my name to Ace")
    assert handle_explicit_memory("what is my name") == "Your name is Ace."
    assert "Neo" in handle_explicit_memory("Call me Neo")
    assert handle_explicit_memory("what is my name") == "Your name is Neo."
    assert "Trinity" in handle_explicit_memory("My name is now Trinity")
    assert handle_explicit_memory("what is my name") == "Your name is Trinity."


def test_incomplete_fact_rejected_without_success_claim():
    # Trailing-off facts must not be stored or acknowledged as success.
    resp = handle_explicit_memory("Remember, my favorite color is...")
    assert "remember" not in resp.casefold() or "didn't catch" in resp.casefold()
    assert get_all_preferences().get("fact:personal:favorite color") in (None, "")
    resp2 = handle_explicit_memory("Remember, my favorite color is")
    assert "didn't catch" in resp2.casefold()
    # A complete value still stores and recalls.
    assert "black" in handle_explicit_memory("Remember, my favourite colour is black")
    assert handle_explicit_memory("What is my favorite color?") == "Your favorite color is black."


def test_name_update_requires_verified_readback():
    # Acknowledgement implies the canonical name key was actually updated.
    handle_explicit_memory("Remember, my name is animation")
    ack = handle_explicit_memory("Change my name to Animesh")
    assert "Animesh" in ack
    assert get_all_preferences().get("fact:personal:name") == "Animesh"
    clear_memory()
