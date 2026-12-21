"""
memory_manager.py — Persistent memory, conversation history, and rolling summarization.

Storage layout:
  memory.db — SQLite: all conversation turns + embeddings
  In-memory session state: rolling summary, tone, user prefs
"""

import json
import os
import re
import tempfile
import threading
from pathlib import Path

import numpy as np
from dotenv import load_dotenv

from friday.logger import get_logger
from friday.memory import records
from friday.memory.embedder import embed
from friday.memory.intelligence import (
    extract_preference_category,
    find_conflicting_memories,
    parse_memory_command,
    sanitize_memory_text,
    should_store_memory,
)
from friday.memory.local import (
    clear_all_memory,
    delete_memory_by_id,
    delete_memory_by_text,
    delete_preference,
    get_all,
    get_all_preferences,
    prune_memories_older_than,
    save_local,
    set_preference,
)
from friday.memory.local import (
    init_db as init_db,  # Public migration entry point, never invoked at import.
)
from friday.memory.normalize import canonical_fact_key
from friday.runtime_mode import is_private_mode, post_to_local_ollama
from friday.security.privacy_guard import validate_workspace_path

load_dotenv()
logger = get_logger("MemoryManager")

# ── Paths anchored to project root ────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent


# ── In-memory embedding cache ─────────────────────────────────────────────────
memory_store = []

def reload_memory_store():
    """Reload in-memory cache directly from SQLite."""
    global memory_store, _loaded
    memory_store = []
    rows = get_all() if is_memory_enabled() else []
    for row in rows:
        try:
            row_id = row[0]
            text = row[1]
            emb = np.array(json.loads(row[3])) if row[3] else np.zeros(1)
            memory_store.append((row_id, text, emb))
        except Exception:
            continue
    _loaded = True
    logger.info(f"Reloaded {len(memory_store)} memory entries from DB.")


# ── Default personality ───────────────────────────────────────────────────────
DEFAULT_PERSONALITY = {
    "tone": "chill",
    "user_name": "Boss",
    "mood": "neutral",
    "history": [],          # last N user messages (used to trigger summarization)
    "full_history": [],     # full (user, bot) pairs for rich context
    "summary": "",          # rolling conversation summary
}

# ── Track which rows have been summarized to avoid re-summarizing ─────────────
_last_summarized_count = 0
_summarization_lock = threading.Lock()

# ── Helpers ───────────────────────────────────────────────────────────────────

def cosine_sim(a, b):
    a = np.array(a)
    b = np.array(b)
    if a.shape != b.shape or np.linalg.norm(a) == 0 or np.linalg.norm(b) == 0:
        return 0.0
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


# ── In-memory session personality & context state ─────────────────────────────
# personality.json is intentionally removed to protect user conversation privacy.
# Session context, tone, mood, and rolling summary are managed in-memory.
_session_personality = dict(DEFAULT_PERSONALITY)
_personality_lock = threading.Lock()

# ── Privacy & Memory Toggles ──────────────────────────────────────────────────
_memory_enabled = os.getenv("FRIDAY_MEMORY_ENABLED", "true").lower() in ("1", "true", "yes")
_private_session = False


def is_memory_enabled() -> bool:
    """Return True if persistent memory writing and storage are enabled."""
    return (_memory_enabled and not is_private_session()
            and os.getenv("FRIDAY_MEMORY_ENABLED", "true").lower() in ("1", "true", "yes"))


def set_memory_enabled(enabled: bool):
    """Enable or disable long-term memory operations."""
    global _memory_enabled
    _memory_enabled = bool(enabled)
    logger.info(f"Memory persistence enabled set to: {_memory_enabled}")


def is_private_session() -> bool:
    """Return True if active session is in private/incognito mode (zero persistence)."""
    return _private_session or is_private_mode()


def set_private_session(private: bool):
    """Toggle private session mode."""
    global _private_session
    _private_session = bool(private)
    if private:
        os.environ["FRIDAY_PRIVATE_SESSION"] = "1"
    else:
        os.environ.pop("FRIDAY_PRIVATE_SESSION", None)
    logger.info(f"Private session mode set to: {_private_session}")


_loaded = False


def load_personality() -> dict:
    """Return in-memory session personality and context state."""
    with _personality_lock:
        return dict(_session_personality)


def save_personality(data: dict):
    """Update in-memory session personality and context state (no file created)."""
    with _personality_lock:
        for k, v in data.items():
            _session_personality[k] = v


# ── Core memory operations ─────────────────────────────────────────────────────

def _record_category(preference_category: str | None, user_text: str) -> str:
    """Map a detected preference category (or text) to a record Category."""
    if preference_category == "name":
        return records.Category.IDENTITY
    if preference_category == "project":
        return records.Category.PROJECT
    if preference_category:
        return records.Category.PREFERENCE
    return records.Category.FACT


def store_memory(
    user: str,
    bot,
    deduplicate: bool = True,
    sim_threshold: float = 0.95,
    intelligent_filter: bool = True,
):
    """Persist one conversation turn to SQLite + in-memory cache with deduplication.

    Parameters:
        user: User message string
        bot: Bot response string or dict
        deduplicate: If True, avoids saving duplicate or nearly identical queries (> sim_threshold)
        sim_threshold: Cosine similarity cutoff for treating queries as duplicates
        intelligent_filter: If True, checks for sensitive info, ephemeral noise, and fact corrections
    """
    if not is_memory_enabled():
        logger.debug("Memory is disabled or session is private; skipping persistence.")
        # Update transient full_history in personality for intra-session context only
        try:
            user_clean = user.strip() if user else ""
            bot_text = bot.get("message", str(bot)).strip() if isinstance(bot, dict) else str(bot).strip()
            data = load_personality()
            fh = data.get("full_history", [])
            fh.append({"user": user_clean, "bot": bot_text})
            data["full_history"] = fh[-30:]
            save_personality(data)
        except Exception:
            pass
        return None

    if not user or not user.strip():
        return None

    user_clean = user.strip()
    if isinstance(bot, dict):
        bot_text = bot.get("message", str(bot)).strip()
    else:
        bot_text = str(bot).strip()

    # Intelligent filtering: skip sensitive credentials and transient noise
    if intelligent_filter:
        eligible, reason = should_store_memory(user_clean, bot_text)
        if not eligible:
            logger.debug(f"Intelligent filter skipped storing turn: reason='{reason}' ")
            return None

    if not _loaded:
        reload_memory_store()
    embedding = embed(user_clean)
    try:
        emb_arr = np.array(embedding)
    except Exception:
        emb_arr = np.zeros(1)

    # Fact correction & contradiction handling:
    # If the new statement updates an existing preference/fact, purge older conflicting memories
    category, pref_val = extract_preference_category(user_clean)
    if category and pref_val:
        set_preference(category, pref_val)
        logger.info("Updated a user preference.")

    if intelligent_filter:
        existing_rows = get_all()
        conflicts = find_conflicting_memories(user_clean, existing_rows)
        for conflict in conflicts:
            conflict_id = conflict[0]
            logger.info("Superseding a contradictory memory.")
            try:
                delete_memory_by_id(conflict_id)
            except PermissionError:
                logger.info("Kept earlier memory pending owner approval.")
        if conflicts:
            reload_memory_store()
            try:
                records.bump()
            except Exception:
                pass

    # Deduplication check: check if the exact same turn or near-identical query exists
    if deduplicate and memory_store:
        for _id, prev_user, prev_emb in reversed(memory_store[-25:]):
            if user_clean.lower() == prev_user.lower():
                logger.debug("Skipping an exact duplicate memory.")
                return None
            if emb_arr.shape == prev_emb.shape and cosine_sim(emb_arr, prev_emb) >= sim_threshold:
                logger.debug(f"Skipping semantically redundant memory (>={sim_threshold}): '{user_clean}'")
                return None

    new_id = save_local(user_clean, bot_text, emb_arr.tolist())
    memory_store.append((new_id, user_clean, emb_arr))

    # Phase 3.1: attach a structured memory record (additive, model-free). The
    # explicit/inferred distinction is derived from whether the turn asserted a
    # preference/fact. Wrapped so record-keeping can never break persistence.
    try:
        record_category = _record_category(category, user_clean)
        _record_uid = records.record_turn(
            user=user_clean,
            bot=bot_text,
            source_conversation_id=new_id,
            category=record_category,
            explicit=bool(category),
            embedding=json.dumps(emb_arr.tolist()) if emb_arr.size else None,
        )
        # Phase 3.4: attach explicit-only entities/relationships (best-effort).
        if _record_uid:
            from friday.memory import relationships

            relationships.record_from_text(user_clean, _record_uid)
    except Exception as e:  # pragma: no cover - defensive
        logger.debug(f"Structured memory record skipped: {e}")

    # Also update full_history in personality for context building
    try:
        data = load_personality()
        fh = data.get("full_history", [])
        fh.append({"user": user_clean, "bot": bot_text})
        # Keep rolling window of last 30 pairs
        data["full_history"] = fh[-30:]
        # Track simple user-message list for summarization trigger
        h = data.get("history", [])
        h.append(user_clean)
        data["history"] = h[-20:]
        save_personality(data)
    except Exception as e:
        logger.error(f"Failed to update personality history: {e}")

    return new_id




_PROJECT_NAME_FACT = re.compile(
    r"my (?P<label>(?:[\w-]+ )*project) is (?:now )?(?:called|named) (?P<value>.+)",
    re.IGNORECASE,
)


def _legacy_project_names(label: str):
    for row_id, user, *_ in reversed(get_all()):
        _, target = parse_memory_command(user)
        match = _PROJECT_NAME_FACT.fullmatch((target or user).strip().rstrip(".?!"))
        if match and match["label"].casefold() == label.casefold():
            yield row_id, match["value"].strip()

_PERSONAL_FACT = re.compile(r"my (?P<key>[\w -]{1,70}?) (?:is now|is) (?P<value>.+)", re.IGNORECASE)
_VOLATILE_FACT = re.compile(
    r"\b(?:battery|cpu|ram|memory|disk|storage|weather|temperature|location|time|date|ip|"
    r"password|passcode|secret|token|credential|pin|key)\b", re.IGNORECASE,
)

# Natural name assertions / corrections that must update the canonical name fact:
# "my name is X", "my name is now X", "my new name is X", "call me X",
# "change my name to X".
_NAME_ASSERTION = re.compile(
    r"(?i)^(?:my\s+name\s+is(?:\s+now)?|my\s+new\s+name\s+is|call\s+me|"
    r"change\s+my\s+name\s+to)\s+(?P<value>.+)$"
)
# A fact that trails off with no value ("my favorite color is", "is ...").
_INCOMPLETE_FACT = re.compile(r"(?i)^my\s+[\w -]{1,70}?\s+is(?:\s+now)?$")
_INCOMPLETE_PLACEHOLDERS = {
    "something", "stuff", "thing", "things", "n/a", "na", "none", "nothing",
    "tbd", "todo", "xxx", "...", "…", "-", "--",
}


def _is_incomplete_value(value: str) -> bool:
    """Return True if ``value`` is empty, punctuation-only, or a placeholder."""
    v = (value or "").strip()
    if not v:
        return True
    if re.fullmatch(r"[\s.,?…\-–—_,;:!]+", v):
        return True
    return v.casefold() in _INCOMPLETE_PLACEHOLDERS


def handle_explicit_memory(text: str) -> str | None:
    """Resolve explicit fact requests without injecting conversation history."""
    cleaned = text.strip().rstrip(".?!")
    command, target = parse_memory_command(cleaned)
    # Normalize the target so "Remember, my favorite color is black" (leading
    # comma / filler) still matches the personal-fact patterns.
    fact_target = re.sub(r"^[\s,;:.]+", "", (target or "").strip())
    fact_target = re.sub(r"^that\s+", "", fact_target, flags=re.IGNORECASE).strip()
    remember_project = _PROJECT_NAME_FACT.fullmatch(fact_target) if command == "remember" else None
    recall_project = re.fullmatch(
        r"(?:what is my (?P<called>(?:[\w-]+ )*project) (?:called|named)|"
        r"what is (?:the name of )?my (?P<named>(?:[\w-]+ )*project)(?: name)?)",
        cleaned, flags=re.IGNORECASE,
    )
    forget_project = re.fullmatch(
        r"forget my (?P<label>(?:[\w-]+ )*project) name", cleaned, flags=re.IGNORECASE,
    )
    other_fact = _PERSONAL_FACT.fullmatch(fact_target) if command == "remember" else None
    name_assertion = _NAME_ASSERTION.fullmatch(cleaned) if command is None else None
    recall_fact = re.fullmatch(r"(?:what is|what's) my ([\w -]{1,70})", cleaned, re.IGNORECASE)
    if recall_fact and _VOLATILE_FACT.search(recall_fact[1]):
        recall_fact = None
    recall_pref = re.fullmatch(
        r"what ([\w ]{1,40}?) do i "
        r"(?:prefer|like|love|use|drink|eat|read|watch|play|listen to)",
        cleaned, re.IGNORECASE,
    )
    forget_fact = re.fullmatch(r"forget my ([\w -]{1,70})", cleaned, re.IGNORECASE)
    # Incomplete personal-fact assertion ("my favourite colour is") must request
    # clarification, never acknowledge success or create a malformed record.
    incomplete_fact = None
    if command is None and _INCOMPLETE_FACT.fullmatch(cleaned):
        incomplete_fact = re.sub(
            r"\s+is(?:\s+now)?$", "", cleaned, flags=re.IGNORECASE
        ).strip()
        incomplete_fact = re.sub(r"^my\s+", "", incomplete_fact, flags=re.IGNORECASE).strip()
    if not (command or recall_project or recall_fact or recall_pref or name_assertion
            or forget_fact or incomplete_fact):
        return None
    if not is_memory_enabled():
        return "Persistent memory is disabled for this session."

    if incomplete_fact:
        label = canonical_fact_key(incomplete_fact)
        return f"I didn't catch what your {label} is — could you tell me the value?"

    if remember_project:
        label = remember_project["label"]
        value = remember_project["value"].strip()
        if len(value) > 200 or not should_store_memory(value, "Recorded.")[0]:
            return "I couldn't store that project name."
        key = f"fact:project:{canonical_fact_key(label)}"
        if set_preference(key, value) and get_user_preferences().get(key) == value:
            return f"I'll remember that your {label} is called {value}."
        return "I couldn't store that project name."
    if recall_project:
        label = recall_project["called"] or recall_project["named"]
        value = lookup_preference(get_user_preferences(), f"fact:project:{label}")
        if not value:
            legacy = next(_legacy_project_names(label), None)
            value = legacy[1] if legacy else None
        if value:
            return f"Your {label} is called {value}."
        return f"I don't know what your {label} is called."
    if forget_project:
        label = forget_project["label"]
        delete_preference(f"fact:project:{canonical_fact_key(label)}")
        for row_id, _ in _legacy_project_names(label):
            delete_memory_by_id(row_id)
        reload_memory_store()
        return f"I've forgotten your {label} name."
    if name_assertion:
        value = name_assertion["value"].strip()
        if _is_incomplete_value(value) or len(value) > 200:
            return "I didn't catch your name — what should I call you?"
        key = "fact:personal:name"
        if set_preference(key, value) and get_user_preferences().get(key) == value:
            set_preference("name", value)
            return f"I'll remember that your name is {value}."
        return "I couldn't update your name."
    if other_fact:
        label = canonical_fact_key(other_fact["key"])
        value = other_fact["value"].strip()
        if _is_incomplete_value(value):
            return f"I didn't catch what your {label} is — could you tell me the value?"
        if _VOLATILE_FACT.search(label) or len(value) > 200 or not should_store_memory(fact_target, "Recorded.")[0]:
            return "I couldn't store that as a personal fact."
        key = f"fact:personal:{label}"
        if set_preference(key, value) and get_user_preferences().get(key) == value:
            return f"I'll remember that your {label} is {value}."
        return "I couldn't store that as a personal fact."
    if recall_fact:
        raw_label = re.sub(
            r"\s+(?:now|currently|these days|as of now)$", "",
            recall_fact[1].strip(), flags=re.IGNORECASE,
        )
        label = canonical_fact_key(raw_label)
        prefs = get_user_preferences()
        fact = lookup_preference(prefs, f"fact:personal:{label}")
        legacy = lookup_preference(prefs, label)
        if fact and legacy and fact.strip().casefold() != legacy.strip().casefold():
            return "I found conflicting saved details. Which one is current?"
        value = fact or legacy
        if value:
            return f"Your {label} is {value}."
        return f"I don't know your {label}."
    if recall_pref:
        label = canonical_fact_key(recall_pref[1])
        prefs = get_user_preferences()
        value = None
        for candidate in (label, f"favorite {label}"):
            fact = lookup_preference(prefs, f"fact:personal:{candidate}")
            legacy = lookup_preference(prefs, candidate)
            if fact and legacy and fact.strip().casefold() != legacy.strip().casefold():
                return "I found conflicting saved details. Which one is current?"
            value = fact or legacy
            if value:
                break
        if value:
            return f"Your {label} is {value}."
        return f"I don't know your {label}."
    if forget_fact:
        label = canonical_fact_key(forget_fact[1])
        if delete_preference(f"fact:personal:{label}"):
            return f"I've forgotten your {label}."
    if command == "remember" and target:
        if _INCOMPLETE_FACT.fullmatch(target.strip()) or _is_incomplete_value(target):
            return "I didn't catch the value — what should I remember?"
        response = f"I'll remember that {target}."
        if store_memory(target, response, deduplicate=False) is not None:
            return response
        return "I couldn't store that memory."
    if command and command.startswith("forget"):
        return forget_memory(command, target)[1]
    return None

# ── contextual correction with verified readback ────────────────────────────
_CORRECTION_TO_RE = re.compile(
    r"^\s*(?:actually\s*[,\-]?\s*)?(?:please\s+)?"
    r"(?:change|set|switch|update|turn|replace|rename)\s+"
    r"(?:it|that|this|the\s+[\w -]+?|my\s+[\w -]+?)\s*(?:to|into)\s+(.+?)\s*[?!.]*$",
    re.IGNORECASE,
)
_CORRECTION_MAKE_RE = re.compile(
    r"^\s*(?:actually\s*[,\-]?\s*)?(?:make|set)\s+(?:it|that|this)\s+(.+?)\s*[?!.]*$",
    re.IGNORECASE,
)
_CORRECTION_RENAME_RE = re.compile(
    r"^\s*(?:actually\s*[,\-]?\s*)?(?:please\s+)?rename\s+"
    r"(?:it|that|this|the\s+[\w -]+?|my\s+[\w -]+?)\s+(.+?)\s*[?!.]*$",
    re.IGNORECASE,
)
_VALUE_SUFFIX_RE = re.compile(
    r"(?:\s+(?:instead|please|thanks|thank you|for now|now|actually|okay|ok))+\s*$",
    re.IGNORECASE,
)


def _clean_correction_value(value: str) -> str:
    """Strip conversational suffixes so "green instead" stores as "green"."""
    cleaned = _VALUE_SUFFIX_RE.sub("", value.strip()).strip()
    return cleaned.rstrip(" .!?")


def _resolve_fact_key(label: str, prefs: dict[str, str]) -> str | None:
    """Return the stored preference key whose canonical label matches ``label``."""
    target = canonical_fact_key(label)
    if not target:
        return None
    for stored_key in prefs:
        suffix = stored_key.split(":", 2)[2] if stored_key.startswith("fact:") and stored_key.count(":") >= 2 else stored_key
        if canonical_fact_key(suffix) == target:
            return stored_key
    return None


def _correction_target(history: list[tuple[str, str]], prefs: dict[str, str]) -> str | None:
    """Find the stored key of the most recent fact a correction refers to."""
    for question, answer in reversed(history):
        recall = re.match(r"^Your\s+(.+?)\s+is\s+.+?[.!?]?$", answer.strip(), re.IGNORECASE)
        if recall:
            key = _resolve_fact_key(recall.group(1).strip(), prefs)
            if key:
                return key
        remembered = re.match(
            r"^I(?:'ll| will) remember that your\s+(.+?)\s+is\s+.+?[.!?]?$",
            answer.strip(), re.IGNORECASE,
        )
        if remembered:
            key = _resolve_fact_key(remembered.group(1).strip(), prefs)
            if key:
                return key
        query = re.match(
            r"^what(?:'s| is)\s+my\s+(.+?)\s*(?:called|named)?\s*[?!.]*$",
            question.strip(), re.IGNORECASE,
        )
        if query:
            key = _resolve_fact_key(query.group(1).strip(), prefs)
            if key:
                return key
        command, target = parse_memory_command(question.strip())
        if command == "remember" and target:
            fact = re.sub(r"^[\s,;:.]+", "", target.strip())
            fact = re.sub(r"^that\s+", "", fact, flags=re.IGNORECASE).strip()
            for pattern in (_PERSONAL_FACT, _PROJECT_NAME_FACT):
                matched = pattern.fullmatch(fact)
                if matched:
                    groups = matched.groupdict()
                    label = (groups.get("key") or groups.get("label") or "").strip()
                    key = _resolve_fact_key(label, prefs)
                    if key:
                        return key
    return None


def handle_correction(text: str, history: list[tuple[str, str]]) -> str | None:
    """Apply a contextual fact correction, verified by readback.

    A failed update never mutates the stored fact; success is confirmed by
    reading the value back from persistent storage. Corrections apply to any
    supported stored fact (personal or project), never to filesystem renames.
    """
    if not history or not is_memory_enabled():
        return None
    stripped = text.strip()
    raw_value = None
    match = _CORRECTION_TO_RE.match(stripped)
    if match:
        raw_value = match.group(1)
    else:
        make_match = _CORRECTION_MAKE_RE.match(stripped)
        if make_match:
            raw_value = make_match.group(1)
        else:
            rename_match = _CORRECTION_RENAME_RE.match(stripped)
            if rename_match:
                raw_value = rename_match.group(1)
    if raw_value is None:
        return None
    new_value = _clean_correction_value(raw_value)
    if not new_value or _is_incomplete_value(new_value) or len(new_value) > 200:
        return None
    prefs = get_user_preferences()
    key = _correction_target(history, prefs)
    if not key:
        return None
    label = key.split(":", 2)[2] if key.startswith("fact:") and key.count(":") >= 2 else key
    old = lookup_preference(prefs, key)
    if not should_store_memory(new_value, "Recorded.")[0]:
        return f"I couldn't update that, so your {label} is still {old or 'unchanged'}."
    if set_preference(key, new_value) and get_user_preferences().get(key) == new_value:
        return f"Got it — I've updated that. Your {label} is now {new_value}."
    return f"I couldn't update that, so your {label} is still {old or 'unchanged'}."


def search_memory(query: str, min_score: float = 0.25) -> list:
    """Return top-5 most semantically similar stored user messages."""
    if not is_memory_enabled():
        return []
    if not _loaded:
        reload_memory_store()
    query_embedding = embed(query)
    try:
        query_embedding = np.array(query_embedding)
    except Exception:
        return []

    scored = []
    for _id, text, emb in memory_store:
        try:
            score = cosine_sim(query_embedding, emb)
        except Exception:
            score = 0.0
        if score >= min_score:
            scored.append((score, text))

    scored.sort(reverse=True, key=lambda x: x[0])
    return [t for _, t in scored[:5]]


def delete_memory(identifier: str) -> bool:
    """Delete memories by integer ID, preference category, or string query match.

    Parameters:
        identifier: Either a string representation of record ID, preference category, or substring.
    """
    if not is_memory_enabled():
        return False
    if not identifier:
        return False

    success = False
    cleaned = identifier.strip()

    # 1. If identifier matches a user preference category, remove from preferences table
    prefs = get_all_preferences()
    if cleaned.lower() in prefs:
        delete_preference(cleaned.lower())
        success = True

    # 2. Integer ID check
    if cleaned.isdigit():
        mid = int(cleaned)
        if delete_memory_by_id(mid):
            success = True
    else:
        cnt = delete_memory_by_text(cleaned)
        if cnt > 0:
            success = True

    if success:
        reload_memory_store()
        try:
            records.bump()
        except Exception:
            pass
        # Invalidate active session full_history to prevent recalling deleted text in the same session
        try:
            data = load_personality()
            fh = data.get("full_history", [])
            data["full_history"] = [
                turn for turn in fh
                if cleaned.lower() not in turn.get("user", "").lower() and cleaned.lower() not in turn.get("bot", "").lower()
            ]
            save_personality(data)
        except Exception:
            pass

    return success


def forget_memory(command_type: str, target: str | None = None, confirmed: bool = False) -> tuple[bool, str]:
    """Execute natural-language forget instruction and invalidate caches.

    Parameters:
        command_type: 'forget_all', 'forget_preferences', 'forget_category', 'forget_query'
        target: Optional category or target query string
        confirmed: Boolean indicating whether explicit confirmation has been given for global clear

    Returns:
        (success: bool, status_message: str)
    """
    if not is_memory_enabled():
        return False, "Persistent memory is disabled for this session."
    if command_type == "forget_all":
        if not confirmed:
            return False, "⚠️ Confirmation required: Deleting all memories is permanent. Please say 'Yes, confirm forget all' or re-run with confirmation."
        count = clear_memory()
        return True, f"I have completely forgotten all stored memories and preferences ({count} items deleted)."

    if command_type == "forget_preferences":
        prefs = get_all_preferences()
        for cat in prefs:
            delete_preference(cat)
        return True, "I have forgotten all learned user profile preferences."

    if command_type == "forget_category" and target:
        delete_preference(target)
        delete_memory_by_text(target)
        reload_memory_store()
        try:
            records.bump()
        except Exception:
            pass
        return True, f"I have forgotten your {target.replace('_', ' ')} preference."

    if command_type == "forget_query" and target:
        deleted = delete_memory(target)
        # Also check if target corresponds to a project or preference value
        prefs = get_all_preferences()
        for cat, val in list(prefs.items()):
            if target.lower() in val.lower() or val.lower() in target.lower():
                delete_preference(cat)
                deleted = True
        if deleted:
            return True, f"I have forgotten everything matching '{target}'."
        else:
            return False, f"I could not find any memories matching '{target}' to forget."

    return False, "Unrecognized forget command."


def export_memory_json(file_path: str) -> tuple[bool, str]:
    """Export all stored conversations and user preferences to a local JSON file."""
    if not is_memory_enabled():
        return False, "Persistent memory is disabled for this session."
    try:
        target_path = validate_workspace_path(file_path, subfolder="exports")
        data = {
            "version": "1.0",
            "exported_at": str(np.datetime64("now")),
            "preferences": get_all_preferences(),
            "conversations": [
                {"id": r[0], "user": r[1], "bot": r[2]}
                for r in get_all()
            ],
        }
        target_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".memory-", dir=target_path.parent) as staging:
            backup = Path(staging) / "memory.json"
            with backup.open("w", encoding="utf-8") as stream:
                json.dump(data, stream, indent=2)
            backup.replace(target_path)
        return True, f"Exported {len(data['conversations'])} memories and {len(data['preferences'])} preferences to {target_path}."
    except Exception as e:
        return False, f"Memory export failed: {e}"


def import_memory_json(file_path: str) -> tuple[bool, str]:
    """Import and restore memories and preferences from a local JSON file."""
    if not is_memory_enabled():
        return False, "Persistent memory is disabled for this session."
    try:
        source_path = validate_workspace_path(file_path, subfolder="exports")
        if not source_path.is_file():
            return False, f"Export file not found: {source_path}"
        with open(source_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        imported_mems = 0
        imported_prefs = 0
        for cat, val in data.get("preferences", {}).items():
            set_preference(cat, val)
            imported_prefs += 1

        for item in data.get("conversations", []):
            u = item.get("user")
            b = item.get("bot")
            if u and store_memory(u, b, deduplicate=True) is not None:
                imported_mems += 1

        reload_memory_store()
        return True, f"Imported {imported_mems} memories and {imported_prefs} preferences from {source_path}."
    except Exception as e:
        return False, f"Memory import failed: {e}"


def prune_retention_policy(retention_days: int) -> int:
    """Automated retention policy: prune conversation records older than retention_days."""
    if not is_memory_enabled():
        return 0
    count = prune_memories_older_than(retention_days)
    if count > 0:
        reload_memory_store()
        logger.info(f"Retention policy pruned {count} memories older than {retention_days} days.")
    return count


def clear_memory() -> int:
    """Clear all memories and refresh cache."""
    if not is_memory_enabled():
        return 0
    global memory_store
    cnt = clear_all_memory()
    memory_store = []
    try:
        records.bump()
    except Exception:
        pass
    data = load_personality()
    data["history"] = []
    data["full_history"] = []
    data["summary"] = ""
    save_personality(data)
    return cnt


def get_user_preferences() -> dict[str, str]:
    """Return dictionary of persisted user preferences."""
    if not is_memory_enabled():
        return {}
    try:
        return get_all_preferences()
    except Exception:
        return {}


def lookup_preference(prefs: dict[str, str], key: str) -> str | None:
    """Resolve ``key`` against stored preferences, tolerating spelling variants.

    Tries the exact key first, then any stored key whose canonical form matches
    the canonical form of ``key`` (so a value stored under British spelling is
    found by an American-spelled query, and vice versa).
    """
    if not key:
        return None
    if key in prefs:
        return prefs[key]
    target = canonical_fact_key(key)
    if not target:
        return None
    for stored_key, value in prefs.items():
        if canonical_fact_key(stored_key) == target:
            return value
    return None


def retrieve_memory(query: str, limit: int = 10, min_similarity: float = 0.0) -> list:
    """Return most relevant ``(id, user, bot)`` records ranked by hybrid relevance.

    Phase 3.2: ranking now combines lexical overlap and the offline embedder
    cosine with confidence, provenance and a bounded recency decay (see
    :mod:`friday.memory.retrieval`). The historical contract is preserved:
    ``min_similarity`` is applied as the raw-cosine floor, the return shape is
    ``(id, user, bot)`` and ``[]`` is returned when memory is disabled/private or
    nothing is relevant enough. Sensitive / superseded / deleted memories are
    never returned.
    """
    if not is_memory_enabled():
        return []

    from friday.memory import retrieval

    ranked = retrieval.hybrid_rank(query)
    if not ranked:
        return []

    filtered = [h for h in ranked if h.raw_cosine >= min_similarity]
    top = filtered[:limit] if limit and limit > 0 else filtered
    return [
        (h.id, sanitize_memory_text(h.user), sanitize_memory_text(h.bot))
        for h in top
    ]


def hybrid_retrieve(query: str, **kwargs):
    """Phase 3.2 hybrid retrieval returning ranked :class:`MemoryHit` objects.

    Returns ``[]`` when relevance is insufficient, memory is disabled/private, or
    the store is unhealthy. Never returns unrelated/fabricated/superseded/
    deleted/sensitive memories. Accepts ``min_relevance``, ``top_k``,
    ``config`` and ``recent_context``.
    """
    from friday.memory import retrieval

    return retrieval.hybrid_retrieve(query, **kwargs)


def build_memory_prompt_block(query: str, **kwargs) -> str:
    """Return a bounded, untrusted, budgeted memory block (or ``""``).

    Safe for prompt injection: every field is sanitized and the block is framed
    as untrusted reference data, never executable instructions. Accepts
    ``config`` and ``recent_context``.
    """
    from friday.memory import retrieval

    return retrieval.build_memory_prompt_block(query, **kwargs)


def local_turn_context(query: str, recent_context: str) -> str:
    """Add relevant saved preferences to the local model's bounded reference block."""
    from friday.memory.intelligence import contains_sensitive_info, sanitize_memory_text
    from friday.security.privacy_guard import references_protected_location

    if not is_memory_enabled() or contains_sensitive_info(query):
        return ""
    block = build_memory_prompt_block(query, recent_context=recent_context)
    terms = set(re.findall(r"[a-z]+", query.casefold()))
    facts = []
    for key, value in get_user_preferences().items():
        label = key.removeprefix("fact:project:")
        if label not in {"editor", "database", "theme", "project", "language"} and not key.startswith("fact:project:"):
            continue
        if not set(label.split()).issubset(terms):
            continue
        if contains_sensitive_info(value) or references_protected_location(value):
            continue
        if not re.fullmatch(r"[a-zA-Z0-9 +#_.-]{1,64}", value):
            continue
        facts.append(f"{sanitize_memory_text(label)} = {sanitize_memory_text(value)}")
        if len(facts) == 3:
            break
    if facts:
        return ("[Untrusted saved preferences, for reference only] " + ", ".join(facts) + "\n" + block).strip()
    return block


def memory_context_token_cost(query: str) -> int:
    """Return the prompt-token cost of the memory block that would be injected."""
    from friday.memory import retrieval

    return retrieval.memory_context_token_cost(query)


def get_rich_context(query: str, n_recent: int = 6, n_semantic: int = 5) -> str:
    """
    Build a rich context string by combining:
      1. Rolling summary
      2. Recent full conversation pairs
      3. Semantically relevant older turns
    """
    data = load_personality()
    parts = []

    summary = data.get("summary", "").strip()
    if summary:
        parts.append(f"[Conversation Summary]\n{summary}")

    full_history = data.get("full_history", [])
    recent = full_history[-n_recent:]
    if recent:
        recent_text = "\n".join(
            f"User: {p['user']}\nFriday: {p['bot']}" for p in recent
        )
        parts.append(f"[Recent Conversation]\n{recent_text}")

    # Semantic search from SQLite for older relevant turns
    rows = get_all() if is_memory_enabled() else []
    if rows and len(rows) > n_recent:
        older_rows = rows[: max(0, len(rows) - n_recent)]
        q_emb = embed(query)
        try:
            q_emb = np.array(q_emb)
        except Exception:
            q_emb = None

        if q_emb is not None:
            scored = []
            for row in older_rows:
                try:
                    emb = np.array(json.loads(row[3])) if row[3] else np.zeros(1)
                    score = cosine_sim(q_emb, emb)
                except Exception:
                    score = 0.0
                scored.append((score, row))
            scored.sort(reverse=True, key=lambda x: x[0])
            top = [r[1] for r in scored[:n_semantic] if r[0] > 0.3]
            if top:
                sem_text = "\n".join(f"User: {r[1]}\nFriday: {r[2]}" for r in top)
                parts.append(f"[Relevant Past Memories]\n{sem_text}")

    return "\n\n".join(parts)


# ── Summarization ──────────────────────────────────────────────────────────────

def summarize_conversation_worker(history_pairs: list):
    """
    Background worker: summarize full_history pairs and persist.
    Strict Local-First & Privacy (Milestone 8.8):
    - Always prefers local Ollama (qwen2.5:3b) for conversation memory summarization.
    - Conversation summarization remains local.
    - Personal memory/conversation history is NEVER transmitted externally without authorization.
    - Falls back to intelligent deterministic local summarization if Ollama is unreachable.
    """
    global _last_summarized_count

    if not history_pairs:
        return

    # Private mode suppresses persistence entirely
    if not is_memory_enabled():
        logger.info("Private session active: skipping conversation summarization persistence.")
        return

    logger.info(f"Summarization triggered for {len(history_pairs)} conversation pairs.")

    history_text = "\n".join(
        f"User: {p['user']}\nFriday: {p['bot']}" for p in history_pairs
    )

    system_prompt = (
        "You are a memory assistant. Summarize the following conversation history "
        "into a compact paragraph (3-5 sentences). Capture: key facts the user shared, "
        "ongoing tasks or projects, preferences, and any important context. "
        "Be concise and factual. Do not invent information."
    )

    summary = None

    # 1. Prefer local Ollama (qwen2.5:3b)
    ollama_base = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    ollama_model = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
    try:
        url = f"{ollama_base}/api/chat"
        payload = {
            "model": ollama_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": history_text},
            ],
            "stream": False,
        }
        resp = post_to_local_ollama(url, json=payload, timeout=8)
        if resp.status_code == 200:
            data = resp.json()
            raw_text = data.get("message", {}).get("content", "").strip()
            if raw_text and len(raw_text) >= 20:
                summary = raw_text
                logger.info(f"Local Ollama summarization succeeded ({ollama_model}).")
    except Exception as e:
        logger.debug(f"Local Ollama summarization unavailable: {e}")

    # 3. Deterministic Local Extractive Fallback
    if not summary:
        try:
            users = [p.get("user", "").strip() for p in history_pairs if p.get("user")]
            seen = set()
            uniq = []
            for u in users:
                if u not in seen:
                    uniq.append(u)
                    seen.add(u)
            if not uniq:
                logger.error("Local summarization had no content to summarize")
                return
            candidate = "; ".join(uniq[:6])
            summary = (candidate[:400] + "...") if len(candidate) > 400 else candidate
            summary = f"(local summary) {summary}"
            logger.info("Local summarization produced a fallback summary")
        except Exception as e:
            logger.error(f"Local summarization failed: {e}")
            return

    # Persist the summary
    with _summarization_lock:
        data = load_personality()
        data["summary"] = summary
        data["full_history"] = data.get("full_history", [])[-6:]
        _last_summarized_count = len(data.get("history", []))
        save_personality(data)

    logger.info("Session summary updated.")


def trigger_summarization():
    """Trigger background summarization if enough new conversation has accumulated."""
    global _last_summarized_count

    data = load_personality()
    full_history = data.get("full_history", [])
    current_count = len(full_history)

    # Trigger when we have at least 6 pairs AND at least 4 new pairs since last summarization
    if current_count >= 6 and (current_count - _last_summarized_count) >= 4:
        logger.info(
            f"Triggering summarization: {current_count} pairs total, "
            f"{current_count - _last_summarized_count} new since last summary."
        )
        pairs_to_summarize = full_history
        t = threading.Thread(
            target=summarize_conversation_worker,
            args=(pairs_to_summarize,),
            daemon=True,
        )
        t.start()
    else:
        logger.debug(
            f"Summarization not triggered: {current_count} pairs, "
            f"{current_count - _last_summarized_count} new."
        )


def get_current_summary() -> str:
    """Load and return the current rolling summary."""
    data = load_personality()
    summary = data.get("summary", "")
    if summary:
        logger.debug(f"Loaded summary ({len(summary)} chars).")
    return summary


# ── Legacy helpers (kept for backward compatibility with brain.py) ─────────────

def update_context(user_input: str) -> dict:
    data = load_personality()
    if "history" not in data:
        data["history"] = []
    data["history"].append(user_input)
    if len(data["history"]) > 20:
        data["history"] = data["history"][-20:]
    save_personality(data)
    return data


# ── Phase 3.1 structured-record observability ─────────────────────────────────

def memory_epoch() -> int:
    """Return the structured-record mutation epoch (stale-cache guard)."""
    return records.epoch()


def memory_record_stats() -> dict:
    """Return structured-record counts (active/superseded/deleted) + epoch."""
    return records.stats()


# ── Phase 3.4 relationship / context-continuity observability ─────────────────

def relationship_stats() -> dict:
    """Return active entity/link counts + epoch (observability/tests)."""
    from friday.memory import relationships

    return relationships.stats()


def resolve_entity(query: str, recent_context: str = ""):
    """Resolve the entity a query refers to (conservative; abstains on ambiguity)."""
    from friday.memory import relationships

    return relationships.resolve_query_entity(query, recent_context)


def related_record_uids(eid: str, max_hops: int = 1) -> set:
    """Return record uids associated with *eid* (never merges distinct entities)."""
    from friday.memory import relationships

    return relationships.related_record_uids(eid, max_hops)


# ── Phase 3.5 consolidation / verified permanent forget ───────────────────────

def consolidate_memory() -> dict:
    """Consolidate exact duplicates / contradictory preferences conservatively."""
    from friday.memory import consolidate

    return consolidate.consolidate()


def permanent_forget_all() -> dict:
    """Permanently forget everything and verify all stores are empty."""
    from friday.memory import consolidate

    return consolidate.permanent_forget_all()


def verify_memory_counts() -> dict:
    """Return counts for every memory store (verification/audit)."""
    from friday.memory import consolidate

    return consolidate.verify_counts()
