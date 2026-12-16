"""Phase 3.5 — Conservative memory consolidation & verified permanent forget.

Consolidates **only** exact canonical duplicates and contradictory preference
values, using canonical keys, provenance, confidence and explicit user
corrections. It never merges unrelated entities or distinct facts that merely
look similar: consolidation is limited to identical canonical keys (and, for
preferences, the same canonical label with a newer explicit value). Superseded
records are kept (status ``superseded``) so history is preserved and can never be
recalled as current.

Also provides a verified *permanent forget* across conversations, preferences,
structured records, entities, aliases, links and caches.

Model-free, local & offline, no new dependencies. All mutations are transactional
via ``local`` and bump the records epoch so retrieval caches/indexes are
invalidated.
"""

from __future__ import annotations

import re
from typing import Optional

from friday.logger import get_logger
from friday.memory import local, records
from friday.memory.normalize import canonical_fact_key

logger = get_logger("MemoryConsolidate")

_PREF_RE = re.compile(
    r"(?i)^my\s+favorite\s+(?P<label>[a-zA-Z0-9_\- ]{1,40}?)\s+is\s+(?P<value>.+?)[.?!]*$"
)


def _enabled() -> bool:
    try:
        from friday.memory.memory_manager import is_memory_enabled

        if not is_memory_enabled():
            return False
    except Exception:
        return False
    try:
        if not records.healthy():
            return False
    except Exception:
        return False
    return True


def _canonical_key(rec: records.MemoryRecord) -> Optional[tuple]:
    """Return a conservative canonical grouping key, or None to skip.

    * preference statements -> ``("pref", <canonical label>)`` so the same label
      with a newer explicit value supersedes older/contradictory values;
    * everything else -> ``("content", <normalized content>)`` so only exact
      normalized duplicates are consolidated (never merely-similar facts).
    """
    content = (rec.content or "").strip()
    if not content:
        return None
    m = _PREF_RE.match(content)
    if m:
        label = canonical_fact_key(m.group("label"))
        if label:
            return ("pref", label)
    return ("content", " ".join(content.casefold().strip(" .?!…").split()))


def consolidate() -> dict:
    """Consolidate exact duplicates / contradictory preferences conservatively.

    Returns ``{"groups", "superseded", "kept"}``. Never merges unrelated facts.
    """
    if not _enabled():
        return {"groups": 0, "superseded": 0, "kept": 0}
    groups: dict[tuple, list[records.MemoryRecord]] = {}
    for rec in records.active_records():
        key = _canonical_key(rec)
        if key is not None:
            groups.setdefault(key, []).append(rec)

    superseded = 0
    multi = 0
    for _key, grp in groups.items():
        if len(grp) <= 1:
            continue
        multi += 1
        # Keep the best: explicit over inferred, then higher confidence, then newest.
        grp.sort(
            key=lambda r: (r.is_explicit, r.confidence, r.source_conversation_id or 0),
            reverse=True,
        )
        keep = grp[0]
        for dup in grp[1:]:
            if dup.uid != keep.uid and records.supersede(dup.uid, keep.uid):
                superseded += 1
    if superseded:
        records.bump()
    return {"groups": multi, "superseded": superseded, "kept": len(groups) - multi}


def permanent_forget_all() -> dict:
    """Permanently forget everything across all stores and verify it is gone.

    Fails closed (does not wipe) when memory is disabled/private/unhealthy.
    """
    if not _enabled():
        return {"ok": False, "reason": "memory disabled/private/unhealthy"}
    counts = verify_counts()
    local.clear_all_memory()  # conversations, preferences, records, entities, links
    try:
        records.clear_all()
    except Exception:
        pass
    records.invalidate()
    remaining = verify_counts()
    return {"before": counts, "remaining": remaining, "ok": all(v == 0 for v in remaining.values())}


def verify_counts() -> dict:
    """Return current counts for every memory store (for verification/audit)."""
    return {
        "conversations": local.count_conversations(),
        "preferences": len(local.get_all_preferences()),
        "records": local.count_memory_records(),
        "entities": len(local.list_entities()),
        "links": len(local.list_links()),
    }
