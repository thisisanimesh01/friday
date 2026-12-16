"""Spelling and bounded multilingual normalization for canonical memory keys.

A user may store a preference with British spelling ("my favourite colour is
black") and later recall it with American spelling ("what is my favorite
color?"). Both forms must resolve to the same canonical preference key.

The same canonical key must also resolve across languages: an equivalent fact
expressed in English ("my favourite colour is black"), Romanized Hinglish
("mera pasandida rang kaala hai") or Hindi Devanagari ("मेरा पसंदीदा रंग काला
है") must map to one canonical *label* (``favorite color``) so retrieval,
correction and forgetting work language-independently (H.3 §3).

Only the *key/label* is normalized; the stored *value* is preserved verbatim so
the user's actual stated preference, names and meaningful spelling are never
rewritten. Normalization is bounded to a curated label lexicon and never
transliterates values or merges distinct entities.
"""

from __future__ import annotations

import re

# Curated British -> American variants relevant to personal facts/preferences.
# Word-boundary, case-insensitive replacement; longest keys first so that
# multi-suffix forms (e.g. "organisation") map before their shorter stems.
_BRITISH_TO_AMERICAN: dict[str, str] = {
    "favourite": "favorite",
    "favourites": "favorites",
    "favourable": "favorable",
    "colour": "color",
    "colours": "colors",
    "coloured": "colored",
    "honour": "honor",
    "honours": "honors",
    "labour": "labor",
    "neighbour": "neighbor",
    "neighbours": "neighbors",
    "behaviour": "behavior",
    "behaviours": "behaviors",
    "flavour": "flavor",
    "flavours": "flavors",
    "humour": "humor",
    "rumour": "rumor",
    "rumours": "rumors",
    "savour": "savor",
    "vapour": "vapor",
    "harbour": "harbor",
    "endeavour": "endeavor",
    "armour": "armor",
    "clamour": "clamor",
    "centre": "center",
    "centres": "centers",
    "theatre": "theater",
    "theatres": "theaters",
    "metre": "meter",
    "metres": "meters",
    "litre": "liter",
    "litres": "liters",
    "fibre": "fiber",
    "fibres": "fibers",
    "calibre": "caliber",
    "sombre": "somber",
    "spectre": "specter",
    "catalogue": "catalog",
    "catalogues": "catalogs",
    "dialogue": "dialog",
    "dialogues": "dialogs",
    "analogue": "analog",
    "grey": "gray",
    "tyre": "tire",
    "tyres": "tires",
    "kerb": "curb",
    "plough": "plow",
    "draught": "draft",
    "cheque": "check",
    "cheques": "checks",
    "programme": "program",
    "programmes": "programs",
    "aluminium": "aluminum",
    "defence": "defense",
    "offence": "offense",
    "pretence": "pretense",
    "licence": "license",
    "practise": "practice",
    "travelling": "traveling",
    "travelled": "traveled",
    "cancelled": "canceled",
    "cancelling": "canceling",
    "modelling": "modeling",
    "labelled": "labeled",
    "labelling": "labeling",
    "signalling": "signaling",
    "fuelled": "fueled",
    "jewellery": "jewelry",
    "enrol": "enroll",
    "fulfil": "fulfill",
    "instalment": "installment",
    "skilful": "skillful",
    "wilful": "willful",
    "cosy": "cozy",
    "realise": "realize",
    "realised": "realized",
    "organise": "organize",
    "organised": "organized",
    "organisation": "organization",
    "organisations": "organizations",
    "recognise": "recognize",
    "recognised": "recognized",
    "apologise": "apologize",
    "analyse": "analyze",
    "analysed": "analyzed",
    "optimise": "optimize",
    "minimise": "minimize",
    "maximise": "maximize",
    "summarise": "summarize",
    "prioritise": "prioritize",
    "customise": "customize",
    "initialise": "initialize",
    "serialise": "serialize",
    "normalise": "normalize",
    "emphasise": "emphasize",
    "specialise": "specialize",
    "standardise": "standardize",
    "visualise": "visualize",
    "finalise": "finalize",
    "authorise": "authorize",
    "criticise": "criticize",
    "memorise": "memorize",
    "characterise": "characterize",
    "categorise": "categorize",
    "initialised": "initialized",
}

_ALTERNATION = "|".join(
    re.escape(key) for key in sorted(_BRITISH_TO_AMERICAN, key=len, reverse=True)
)
_SPELLING_RE = re.compile(rf"\b({_ALTERNATION})\b", re.IGNORECASE)


def normalize_spelling(text: str) -> str:
    """Return ``text`` with British spellings replaced by American variants."""
    if not text or not isinstance(text, str):
        return ""
    return _SPELLING_RE.sub(
        lambda match: _BRITISH_TO_AMERICAN[match.group(0).casefold()], text
    )


# ── Bounded multilingual label lexicon (H.3 §3) ─────────────────────────────
# Maps Romanized-Hindi (Hinglish) and Devanagari *label* tokens to a canonical
# English label token. This is intentionally small and high-precision: it only
# covers common personal-fact labels, never values, and never transliterates.
# Keys are matched case-insensitively on whole tokens.
_MULTILINGUAL_LABEL: dict[str, str] = {
    # name
    "naam": "name", "नाम": "name",
    # favourite / favorite (adjective)
    "pasandida": "favorite", "pasandeeda": "favorite", "pasand": "favorite",
    "पसंदीदा": "favorite", "पसंद": "favorite",
    # colour / color
    "rang": "color", "रंग": "color",
    # food / meal
    "khana": "food", "खाना": "food", "khane": "food",
    # city
    "sheher": "city", "shahar": "city", "शहर": "city",
    # country
    "desh": "country", "देश": "country",
    # language
    "bhasha": "language", "भाषा": "language",
    "भाषाएँ": "language", "भाषाओं": "language",
    # use / usage (label-side verb, high precision)
    "उपयोग": "use",
    # editor
    "editor": "editor", "एडिटर": "editor", "sampaadak": "editor",
    # project
    "project": "project", "परियोजना": "project",
    # movie / film
    "film": "movie", "movie": "movie", "फिल्म": "movie",
    # book
    "kitaab": "book", "kitab": "book", "किताब": "book", "पुस्तक": "book",
    # sport / game
    "khel": "sport", "खेल": "sport", "sport": "sport",
    # pet
    "paaltu": "pet", "पालतू": "pet", "pet": "pet",
    # drink
    "peene": "drink", "पीने": "drink", "drink": "drink",
    # fruit
    "phal": "fruit", "फल": "fruit", "fruit": "fruit",
    # subject
    "vishay": "subject", "विषय": "subject", "subject": "subject",
    # song
    "gaana": "song", "gana": "song", "गाना": "song", "song": "song", "गाने": "song",
    # author
    "lekhak": "author", "लेखक": "author", "author": "author", "लेखकों": "author",
    # brand
    "brand": "brand", "ब्रांड": "brand",
    # common inflected / alternate label forms (conservative, high precision)
    "किताबें": "book", "शहरों": "city", "फलों": "fruit", "खाने": "food",
    "पीना": "drink", "रंगों": "color", "खेलों": "sport",
}

# Possessive / copula / postposition filler dropped from a fact *label* only.
_LABEL_FILLERS: frozenset[str] = frozenset({
    "mera", "meri", "mere", "मेरा", "मेरी", "मेरे",
    "is", "hai", "है", "हूँ", "hoon", "ho",
    "ka", "ki", "ke", "का", "की", "के", "kaa", "kiyo",
    "my", "the", "a", "an",
})

_MULTILINGUAL_TOKEN_RE = re.compile(
    r"[A-Za-z\u0900-\u097F]+"
)


def _map_multilingual_tokens(text: str) -> str:
    """Replace multilingual label tokens with canonical English tokens."""

    def repl(match: re.Match[str]) -> str:
        token = match.group(0)
        mapped = _MULTILINGUAL_LABEL.get(token.casefold())
        if mapped is not None:
            return mapped
        # Devanagari tokens not in the lexicon are dropped from the key only when
        # they are pure filler; otherwise preserved (never transliterated).
        return token

    return _MULTILINGUAL_TOKEN_RE.sub(repl, text)


def _strip_label_fillers(text: str) -> str:
    tokens = [t for t in text.split() if t.casefold() not in _LABEL_FILLERS]
    return " ".join(tokens)


def canonical_fact_key(label: str) -> str:
    """Return a canonical, spelling- and language-normalized preference key.

    Lowercased, spelling-normalized, multilingual-label-mapped and
    whitespace-collapsed so that "Favourite Colour", "favorite color",
    "pasandida rang" and "पसंदीदा रंग" all agree. Values are never touched.
    """
    if not label or not isinstance(label, str):
        return ""
    text = normalize_spelling(label)
    text = _map_multilingual_tokens(text)
    text = _strip_label_fillers(text)
    return " ".join(text.casefold().split())
