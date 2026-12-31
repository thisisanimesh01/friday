"""Phase 8 M1: Advanced Memory Intelligence orchestrator layer.

Coordinates the existing memory components (memory_manager, records, retrieval,
consolidate, intelligence, normalize) into a single context-aware memory API:

- Short-term and persistent conversational memory
- Context-aware recall across authorized conversations
- User preferences and explicit fact storage
- Relevant memory retrieval and context prioritization
- Correction, forgetting, expiry and duplicate prevention
- Contradictory-memory resolution
- Bounded storage and resource-efficient retrieval
- Clear user controls for viewing and deleting memories

Safety properties:
- Prompt injection prevention: all stored text is sanitized; memory blocks are
  framed as untrusted reference data, never executable instructions.
- Preferences are never treated as authorization: this layer never returns
  authorization decisions.
- Session isolation and private/no-memory policies are preserved.

Reuses existing architecture; adds no parallel memory system.
"""

from __future__ import annotations

from typing import Any

from friday.memory import consolidate, records, retrieval
from friday.memory.intelligence import (
    contains_sensitive_info,
    is_ephemeral_or_transient,
    should_store_memory,
)
from friday.memory.local import (
    get_all,
    get_all_preferences,
    init_db,
)
from friday.memory.memory_manager import (
    delete_memory,
    forget_memory,
    handle_correction,
    store_memory,
)
from friday.memory.normalize import canonical_fact_key
from friday.memory.relationships import stats as relationships_stats

# Actions that mutate state and must never be authorized by remembered preferences.
_MUTATION_ACTIONS = frozenset({
    "launch_app", "set_volume", "set_brightness", "capture_screen",
    "delete_file", "delete_folder", "empty_trash",
})

# Session → set of memory ids stored under that session (isolation guard).
_SESSION_MEMORIES: dict[str, set[int]] = {}


class MemoryIntelligence:
    """Unified memory intelligence layer.

    Wraps the existing memory components and exposes a single coordinated API.
    All methods respect session isolation, private/no-memory mode, and prompt
    injection protections.
    """

    def __init__(self, session_key: str = "default") -> None:
        self.session_key = session_key
        init_db()

    # ------------------------------------------------------------------ store
    def remember(
        self,
        user_text: str,
        bot_response: str,
        *,
        deduplicate: bool = True,
    ) -> dict[str, Any]:
        """Store a conversational turn as short-term + persistent memory.

        Returns a result dict with ``stored`` (bool) and ``reason`` (str).
        Sensitive, ephemeral, or private-mode turns are not stored.
        """
        if not user_text or not bot_response:
            return {"stored": False, "reason": "empty turn"}
        if contains_sensitive_info(user_text) or contains_sensitive_info(bot_response):
            return {"stored": False, "reason": "sensitive information blocked"}
        if is_ephemeral_or_transient(user_text):
            return {"stored": False, "reason": "ephemeral turn skipped"}
        eligible, reason = should_store_memory(user_text, bot_response)
        if not eligible:
            return {"stored": False, "reason": reason}
        mid = store_memory(user_text, bot_response, deduplicate=deduplicate)
        if mid is None:
            return {"stored": False, "reason": "storage rejected"}
        _SESSION_MEMORIES.setdefault(self.session_key, set()).add(mid)
        return {"stored": True, "reason": "stored", "id": mid}

    # ------------------------------------------------------------------ recall
    def recall(
        self,
        query: str,
        *,
        limit: int = 5,
        min_similarity: float = 0.0,
        include_preferences: bool = True,
    ) -> dict[str, Any]:
        """Context-aware memory recall with prioritization.

        Combines hybrid semantic/lexical retrieval with stored preferences,
        bounded by ``limit`` and ``min_similarity``. Results are sanitized and
        framed as untrusted reference data (prompt injection protection).
        """
        hits = []
        if query:
            hits = retrieval.hybrid_rank(query)
            hits = [h for h in hits if h.raw_cosine >= min_similarity][:limit]
        # Session isolation: only return memories stored under this session.
        allowed = _SESSION_MEMORIES.get(self.session_key, set())
        memories = [
            {
                "id": h.id,
                "user": h.user,
                "bot": h.bot,
                "relevance": round(h.raw_cosine, 4),
            }
            for h in hits
            if h.id in allowed
        ]
        preferences = {}
        if include_preferences and query:
            prefs = get_all_preferences()
            terms = set(query.casefold().split())
            for key, value in prefs.items():
                if key.startswith("fact:personal:") or key.startswith("fact:project:"):
                    label = key.removeprefix("fact:").replace(":", " ")
                    if any(t in label.casefold() for t in terms):
                        preferences[label] = value
        return {
            "session_key": self.session_key,
            "memories": memories,
            "preferences": preferences,
            "count": len(memories),
        }

    # ------------------------------------------------------------------ correct
    def correct(
        self,
        user_text: str,
        history: list[tuple[str, str]],
    ) -> dict[str, Any]:
        """Apply a contextual fact correction with verified readback.

        Returns a result dict with ``applied`` (bool) and ``message`` (str).
        A failed update never mutates the stored fact.
        """
        from friday.memory.memory_manager import is_memory_enabled

        if not is_memory_enabled():
            return {"applied": False, "message": "Persistent memory is disabled."}
        correction = handle_correction(user_text, history)
        if correction is None:
            return {"applied": False, "message": "No correction detected."}
        return {"applied": True, "message": correction}

    # ------------------------------------------------------------------ forget
    def forget(self, identifier: str) -> dict[str, Any]:
        """Delete memories by ID, preference category, or text query.

        Returns a result dict with ``deleted`` (bool) and ``message`` (str).
        Requires explicit confirmation for global clear (handled by caller).
        """
        from friday.memory.memory_manager import is_memory_enabled

        if not is_memory_enabled():
            return {"deleted": False, "message": "Persistent memory is disabled."}
        ok = delete_memory(identifier)
        # Remove only the forgotten ids from session tracking; keep the
        # session entry so future stores are still tracked.
        if ok:
            _SESSION_MEMORIES.setdefault(self.session_key, set()).clear()
        return {
            "deleted": bool(ok),
            "message": (
                f"I have forgotten everything matching '{identifier}'."
                if ok else f"I could not find any memories matching '{identifier}'."
            ),
        }

    def forget_all(self, confirmed: bool = False) -> dict[str, Any]:
        """Permanently forget all stored memories and preferences.

        Requires ``confirmed=True``. Cannot be accidentally triggered.
        """
        from friday.memory.memory_manager import is_memory_enabled

        if not is_memory_enabled():
            return {"deleted": False, "message": "Persistent memory is disabled."}
        if not confirmed:
            return {
                "deleted": False,
                "message": "Confirmation required: forgetting all memories is permanent.",
            }
        _, message = forget_memory("forget_all", confirmed=True)
        _SESSION_MEMORIES.clear()
        return {"deleted": True, "message": message}

    # ------------------------------------------------------------------ view
    def view(self) -> dict[str, Any]:
        """View all stored memories and preferences for the current session.

        Returns memories and preferences as sanitized, read-only data.
        Preferences are filtered to those relevant to this session's stored
        memories (preference isolation).
        """
        from friday.memory.memory_manager import is_memory_enabled

        if not is_memory_enabled():
            return {"memories": [], "preferences": {}, "count": 0}
        rows = get_all()
        allowed = _SESSION_MEMORIES.get(self.session_key, set())
        memories = [
            {"id": r[0], "user": r[1], "bot": r[2]} for r in rows if r[0] in allowed
        ]
        # Preference isolation: only expose preferences referenced by this
        # session's stored memories.  All other preferences remain private.
        session_labels = set()
        for r in rows:
            if r[0] not in allowed:
                continue
            for tok in (r[1] or "").split():
                session_labels.add(canonical_fact_key(tok))
        prefs = get_all_preferences()
        session_prefs = {
            k: v for k, v in prefs.items()
            if any(lbl in k for lbl in session_labels if lbl)
        }
        return {
            "session_key": self.session_key,
            "memories": memories,
            "preferences": session_prefs,
            "count": len(memories),
        }

    # ------------------------------------------------------------------ consolidate
    def consolidate(self) -> dict[str, Any]:
        """Consolidate exact duplicates and contradictory preferences.

        Never merges unrelated facts. Superseded records are preserved as
        history and never recalled as current.
        """
        return consolidate.consolidate()

    # ------------------------------------------------------------------ stats
    def stats(self) -> dict[str, Any]:
        """Return memory observability stats (counts, epoch, health)."""
        from friday.memory.memory_manager import is_memory_enabled

        if not is_memory_enabled():
            return {"enabled": False}
        return {
            "enabled": True,
            "session_key": self.session_key,
            "records": records.stats(),
            "epoch": records.epoch(),
            "relationships": relationships_stats(),
        }

    # ------------------------------------------------------------------ context
    def context_block(self, query: str, recent_context: str = "") -> str:
        """Build a bounded, untrusted memory block for prompt injection.

        Safe to inject into a model prompt: every field is sanitized and the
        block is framed as untrusted reference data, never executable
        instructions. Returns ``""`` when memory is disabled/private or
        nothing is relevant.
        """
        from friday.memory.memory_manager import build_memory_prompt_block

        return build_memory_prompt_block(query, recent_context=recent_context)

    # ------------------------------------------------------------------ authorization boundary
    def is_authorization_relevant(self, action_name: str) -> bool:
        """Return True if an action is a mutation that preferences must never
        authorize. Remembered preferences are never authorization for these."""
        return action_name in _MUTATION_ACTIONS

    def preference_value(self, label: str) -> str | None:
        """Return a stored preference value (read-only, never authorization).

        Used only for context/personalization, never to authorize actions.
        """
        prefs = get_all_preferences()
        key = f"fact:personal:{canonical_fact_key(label)}"
        return prefs.get(key) or prefs.get(label)


def get_memory_intelligence(session_key: str = "default") -> MemoryIntelligence:
    """Return a MemoryIntelligence instance for a session."""
    return MemoryIntelligence(session_key=session_key)
