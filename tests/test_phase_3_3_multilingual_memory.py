"""Phase 3.3 — Multilingual Memory retrieval regression tests.

Synthetic and isolated to a temporary database; no real user memory is touched.
Verifies cross-language retrieval across English, Hindi (Devanagari) and
Roman-script Hinglish (all nine storage→retrieval language pairs), plus
transliteration variation, mixed scripts, ambiguous terms, cross-language
corrections, negation preservation, irrelevant-query rejection, deletion,
restart continuity and private-session isolation.

Retrieval is a lexical approximation (no genuine multilingual semantic model);
these tests assert deterministic lexical behaviour only.
"""

from __future__ import annotations

import pytest

from friday.memory import local, records, retrieval
from friday.memory.memory_manager import (
    build_memory_prompt_block,
    clear_memory,
    delete_memory,
    hybrid_retrieve,
    set_memory_enabled,
    set_private_session,
    store_memory,
)

LANGS = ("en", "hi", "hinglish")

# Equivalent "favorite color is black" across the three supported languages.
FACT = {
    "en": "my favorite color is black",
    "hi": "मेरा पसंदीदा रंग काला है",
    "hinglish": "mera pasandida rang kala hai",
}
QUERY = {
    "en": "what is my favorite color",
    "hi": "मेरा पसंदीदा रंग क्या है",
    "hinglish": "mera pasandida rang kya hai",
}


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    db = tmp_path / "phase33_memory.db"
    monkeypatch.setattr(local, "DB", str(db))
    local.init_db()
    records.invalidate()
    set_memory_enabled(True)
    set_private_session(False)
    clear_memory()
    records.invalidate()
    yield str(db)
    set_private_session(False)
    set_memory_enabled(True)
    records.invalidate()


# ── Nine storage→retrieval language pairs ─────────────────────────────────────

@pytest.mark.parametrize("doc_lang", LANGS)
@pytest.mark.parametrize("query_lang", LANGS)
def test_nine_language_pairs(temp_db, doc_lang, query_lang):
    store_memory(FACT[doc_lang], "noted")
    hits = hybrid_retrieve(QUERY[query_lang], top_k=3, min_relevance=0.1)
    assert hits, f"no cross-language hit for {doc_lang}->{query_lang}"
    assert any("black" in h.user or "काला" in h.user or "kala" in h.user for h in hits)


# ── Transliteration variation ─────────────────────────────────────────────────

def test_transliteration_variation_rang_rung(temp_db):
    store_memory("mera pasandida rang kala hai", "noted")
    hits = hybrid_retrieve("mera pasandida rung kya hai", top_k=3, min_relevance=0.1)
    assert hits


def test_transliteration_variation_khana_khaana(temp_db):
    store_memory("mera pasandida khana khana hai", "noted")
    hits = hybrid_retrieve("mera pasandida khaana kya hai", top_k=3, min_relevance=0.1)
    assert hits


# ── Mixed scripts ─────────────────────────────────────────────────────────────

def test_mixed_script_query(temp_db):
    store_memory("my favorite color is black", "noted")
    hits = hybrid_retrieve("mera pasandida color kya hai", top_k=3, min_relevance=0.1)
    assert hits


# ── Ambiguous / unrelated multilingual expressions must not false-match ───────

def test_unrelated_multilingual_query_returns_nothing(temp_db):
    store_memory("the coffee is espresso", "noted")
    assert hybrid_retrieve("mera pasandida rang kya hai", top_k=3) == []


def test_ambiguous_term_does_not_false_match(temp_db):
    # "kal" (yesterday/tomorrow) is ambiguous; must not match an unrelated fact.
    store_memory("the city is Delhi", "noted")
    assert hybrid_retrieve("kal kya hai", top_k=3) == []


# ── Negation / names / numbers / technical terms preserved ────────────────────

def test_negation_preserved_in_tokens():
    assert "not" in retrieval.tokenize("my favorite color is not black")
    assert "nahi" in retrieval.tokenize("mera pasandida rang nahi hai")


def test_numbers_and_technical_terms_preserved():
    toks = retrieval.tokenize("the version is 3.12 and the api is REST")
    assert "3" in toks or "12" in toks
    assert "rest" in toks


# ── Cross-language correction (supersede) ─────────────────────────────────────

def test_cross_language_correction_supersedes(temp_db):
    store_memory("my favorite color is black", "noted")
    rec = [r for r in records.active_records() if "black" in r.content.lower()][0]
    records.correct(rec.uid, "मेरा पसंदीदा रंग लाल है")  # red, in Devanagari
    records.invalidate()
    contents = [h.user for h in hybrid_retrieve("mera pasandida rang", top_k=5, min_relevance=0.1)]
    assert all("black" not in c.lower() for c in contents)
    assert any("लाल" in c for c in contents)


# ── Deletion / restart / privacy ──────────────────────────────────────────────

def test_cross_language_delete(temp_db):
    store_memory("मेरा पसंदीदा रंग काला है", "noted")
    assert hybrid_retrieve("mera pasandida rang", top_k=3, min_relevance=0.1)
    assert delete_memory("काला") is True
    records.invalidate()
    assert hybrid_retrieve("mera pasandida rang", top_k=3) == []


def test_restart_continuity_multilingual(temp_db):
    store_memory("mera pasandida rang kala hai", "noted")
    records.invalidate()
    local.init_db()  # simulate restart
    assert hybrid_retrieve("what is my favorite color", top_k=3, min_relevance=0.1)


def test_private_session_isolation_multilingual(temp_db, monkeypatch):
    store_memory("mera pasandida rang kala hai", "noted")
    set_private_session(True)
    records.invalidate()

    def _boom(*a, **k):
        raise AssertionError("multilingual retrieval read while private")

    monkeypatch.setattr(local, "get_all", _boom)
    assert hybrid_retrieve("mera pasandida rang", top_k=3) == []
    assert build_memory_prompt_block("mera pasandida rang") == ""
    set_private_session(False)


# ── Prompt block is untrusted + budgeted across languages ─────────────────────

def test_multilingual_prompt_block_untrusted(temp_db):
    store_memory("mera pasandida rang kala hai", "noted")
    block = build_memory_prompt_block("mera pasandida rang kya hai")
    assert block
    assert "Untrusted Memory Context" in block
    assert retrieval.estimate_tokens(block) <= retrieval.RetrievalConfig.from_env().token_budget + 120


# ── Held-out transliteration variants (not in the benchmark) ──────────────────

@pytest.mark.parametrize(
    "variant,canonical",
    [
        ("pasandeeda", "favorite"),
        ("rung", "color"),
        ("khaana", "food"),
        ("bhaasha", "language"),
        ("kitab", "book"),
        ("gana", "song"),
        ("sheher", "city"),
        ("khel", "sport"),
        ("phal", "fruit"),
        ("peene", "drink"),
        ("lekhak", "author"),
    ],
)
def test_unseen_transliteration_variant_maps(variant, canonical):
    assert canonical in retrieval.tokenize(variant)


def test_heldout_query_retrieval(temp_db):
    # Held-out phrasing not used in the benchmark.
    store_memory("mera pasandida rang kala hai", "noted")
    for q in ("rang kya hai", "pasandida rang", "mera rang black"):
        assert hybrid_retrieve(q, top_k=3, min_relevance=0.1), q


# ── Preservation of code / technical terms / names / numbers ──────────────────

def test_code_and_technical_terms_preserved():
    toks = retrieval.tokenize("run `git commit -m msg` on the REST api v2")
    assert "rest" in toks
    assert "api" in toks
    assert "v2" in toks


def test_names_preserved_not_transliterated():
    toks = retrieval.tokenize("mera naam Anvesh hai")
    assert "anvesh" in toks  # name value preserved (not mapped/transliterated)


# ── Cross-language correction / permanent forget expose no stale record ───────

def test_correction_exposes_no_stale_old_value(temp_db):
    store_memory("my favorite color is black", "noted")
    rec = [r for r in records.active_records() if "black" in r.content.lower()][0]
    records.correct(rec.uid, "mera pasandida rang laal hai")
    records.invalidate()
    contents = [h.user.lower() for h in hybrid_retrieve("mera pasandida rang", top_k=5, min_relevance=0.1)]
    assert all("black" not in c for c in contents)
    assert any("laal" in c for c in contents)


def test_permanent_forget_exposes_no_stale_variants(temp_db):
    store_memory("my favorite color is black", "noted")
    store_memory("mera pasandida rang black hai", "noted")
    for variant in ("black",):
        delete_memory(variant)
    records.invalidate()
    assert hybrid_retrieve("mera pasandida rang", top_k=5) == []
    assert build_memory_prompt_block("mera pasandida rang") == ""


# ── Preference-classifier fixes do not regress English/multilingual ───────────

def test_classifier_english_still_works():
    from friday.memory.intelligence import extract_preference_category

    assert extract_preference_category("My favorite programming language is Python") == (
        "programming_language",
        "Python",
    )


def test_classifier_no_longer_over_broad():
    from friday.memory.intelligence import extract_preference_category

    # Lowercase verb after "i am" must not be read as a name.
    assert extract_preference_category("I am learning Rust for systems work")[0] != "name"
    # "prefer dark mode" must not be read as a programming language.
    assert extract_preference_category("I prefer dark mode theme")[0] != "programming_language"
