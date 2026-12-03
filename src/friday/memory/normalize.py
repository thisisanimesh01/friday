"""British/American spelling normalization for canonical memory keys.

A user may store a preference with British spelling ("my favourite colour is
black") and later recall it with American spelling ("what is my favorite
color?"). Both forms must resolve to the same canonical preference key.

Only the *key* is normalized; the stored *value* is preserved verbatim so the
user's actual stated preference is never rewritten.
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


def canonical_fact_key(label: str) -> str:
    """Return a canonical, spelling-normalized preference key for ``label``.

    Lowercased, spelling-normalized, and whitespace-collapsed so that
    "Favourite Colour", "favorite color" and "Favorite  Colour" all agree.
    """
    if not label or not isinstance(label, str):
        return ""
    return " ".join(normalize_spelling(label).casefold().split())