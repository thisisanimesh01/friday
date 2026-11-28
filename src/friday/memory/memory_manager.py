"""
memory_manager.py — Persistent memory, conversation history, and rolling summarization.

Storage layout:
  memory.db — SQLite: all conversation turns + embeddings
  In-memory session state: rolling summary, tone, user prefs
"""

import os
import json
import threading
import requests
import numpy as np
from pathlib import Path
from dotenv import load_dotenv

from friday.memory.local import (
    clear_all_memory,
    delete_memory_by_id,
    delete_memory_by_text,
    delete_preference,
    get_all,
    get_all_preferences,
    init_db,
    prune_memories_older_than,
    save_local,
    set_preference,
)
from friday.memory.embedder import embed
from friday.memory.sync import is_online, sync
from friday.memory.supabase import save_cloud
from friday.memory.intelligence import (
    extract_preference_category,
    find_conflicting_memories,
    sanitize_memory_text,
    should_store_memory,
)
from friday.logger import get_logger

load_dotenv()
logger = get_logger("MemoryManager")

# ── Paths anchored to project root ────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# ── Init DB ───────────────────────────────────────────────────────────────────
init_db()

# ── In-memory embedding cache ─────────────────────────────────────────────────
memory_store = []

def reload_memory_store():
    """Reload in-memory cache directly from SQLite."""
    global memory_store
    memory_store = []
    rows = get_all()
    for row in rows:
        try:
            row_id = row[0]
            text = row[1]
            emb = np.array(json.loads(row[3])) if row[3] else np.zeros(1)
            memory_store.append((row_id, text, emb))
        except Exception:
            continue
    logger.info(f"Reloaded {len(memory_store)} memory entries from DB.")


# ── Initial load ─────────────────────────────────────────────────────────────
reload_memory_store()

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

GEMINI_API_KEY = os.getenv("GEMINI_API")
GROQ_API_KEY = os.getenv("GROQ_API")
try:
    from groq import Groq
    client = Groq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None
except Exception:
    client = None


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
    return _memory_enabled and not _private_session


def set_memory_enabled(enabled: bool):
    """Enable or disable long-term memory operations."""
    global _memory_enabled
    _memory_enabled = bool(enabled)
    logger.info(f"Memory persistence enabled set to: {_memory_enabled}")


def is_private_session() -> bool:
    """Return True if active session is in private/incognito mode (zero persistence)."""
    return _private_session


def set_private_session(private: bool):
    """Toggle private session mode."""
    global _private_session
    _private_session = bool(private)
    logger.info(f"Private session mode set to: {_private_session}")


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
            logger.debug(f"Intelligent filter skipped storing turn: reason='{reason}' text='{user_clean[:40]}'")
            return None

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
        logger.info(f"Updated user preference: {category} -> {pref_val}")

    if intelligent_filter:
        existing_rows = get_all()
        conflicts = find_conflicting_memories(user_clean, existing_rows)
        for conflict in conflicts:
            conflict_id = conflict[0]
            logger.info(f"Superseding contradictory memory #{conflict_id}: '{conflict[1]}'")
            delete_memory_by_id(conflict_id)
        if conflicts:
            reload_memory_store()

    # Deduplication check: check if the exact same turn or near-identical query exists
    if deduplicate and memory_store:
        for _id, prev_user, prev_emb in reversed(memory_store[-25:]):
            if user_clean.lower() == prev_user.lower():
                logger.debug(f"Skipping exact duplicate memory: '{user_clean}'")
                return None
            if emb_arr.shape == prev_emb.shape and cosine_sim(emb_arr, prev_emb) >= sim_threshold:
                logger.debug(f"Skipping semantically redundant memory (>={sim_threshold}): '{user_clean}'")
                return None

    new_id = save_local(user_clean, bot_text, emb_arr.tolist())
    memory_store.append((new_id, user_clean, emb_arr))

    # Cloud sync prevention: strictly block cloud sync if in offline mode or private session
    from friday.runtime_mode import is_offline_mode
    if is_online() and not is_offline_mode() and not is_private_session():
        try:
            save_cloud(user_clean, bot_text, emb_arr.tolist())
        except Exception:
            pass

    if not is_offline_mode() and not is_private_session():
        sync()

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


def search_memory(query: str, min_score: float = 0.25) -> list:
    """Return top-5 most semantically similar stored user messages."""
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
    try:
        data = {
            "version": "1.0",
            "exported_at": str(np.datetime64("now")),
            "preferences": get_all_preferences(),
            "conversations": [
                {"id": r[0], "user": r[1], "bot": r[2]}
                for r in get_all()
            ],
        }
        target_path = Path(file_path).resolve()
        target_path.parent.mkdir(parents=True, exist_ok=True)
        with open(target_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        return True, f"Exported {len(data['conversations'])} memories and {len(data['preferences'])} preferences to {target_path}."
    except Exception as e:
        return False, f"Memory export failed: {e}"


def import_memory_json(file_path: str) -> tuple[bool, str]:
    """Import and restore memories and preferences from a local JSON file."""
    try:
        source_path = Path(file_path).resolve()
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
            if u:
                store_memory(u, b, deduplicate=True)
                imported_mems += 1

        reload_memory_store()
        return True, f"Imported {imported_mems} memories and {imported_prefs} preferences from {source_path}."
    except Exception as e:
        return False, f"Memory import failed: {e}"


def prune_retention_policy(retention_days: int) -> int:
    """Automated retention policy: prune conversation records older than retention_days."""
    count = prune_memories_older_than(retention_days)
    if count > 0:
        reload_memory_store()
        logger.info(f"Retention policy pruned {count} memories older than {retention_days} days.")
    return count


def clear_memory() -> int:
    """Clear all memories and refresh cache."""
    global memory_store
    cnt = clear_all_memory()
    memory_store = []
    data = load_personality()
    data["history"] = []
    data["full_history"] = []
    data["summary"] = ""
    save_personality(data)
    return cnt


def get_user_preferences() -> dict[str, str]:
    """Return dictionary of persisted user preferences."""
    try:
        return get_all_preferences()
    except Exception:
        return {}


def retrieve_memory(query: str, limit: int = 10, min_similarity: float = 0.0) -> list:
    """Return most relevant (id, user, bot, score) records from SQLite ranked by cosine similarity."""
    rows = get_all()
    if not rows:
        return []

    query_embedding = embed(query)
    try:
        query_embedding = np.array(query_embedding)
    except Exception:
        # Fallback to recency order
        return [(r[0], sanitize_memory_text(r[1]), sanitize_memory_text(r[2])) for r in rows[-limit:]]

    scored = []
    for row in rows:
        try:
            emb = np.array(json.loads(row[3])) if row[3] else np.zeros(1)
            score = cosine_sim(query_embedding, emb)
        except Exception:
            score = 0.0

        if score >= min_similarity:
            scored.append((score, row))

    scored.sort(reverse=True, key=lambda x: x[0])
    top_rows = [r[1] for r in scored[:limit]]
    return [(row[0], sanitize_memory_text(row[1]), sanitize_memory_text(row[2])) for row in top_rows]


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
    rows = get_all()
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
    Background worker: summarize full_history pairs via Gemini and persist.
    Only summarizes new pairs since the last summary.
    """
    global _last_summarized_count

    if not GEMINI_API_KEY:
        logger.warning("GEMINI_API not set; will attempt providers if available, otherwise use local fallback.")

    if not history_pairs:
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

    # Try Gemini first, then Groq, then skip but log diagnostics.
    providers = []
    if GEMINI_API_KEY:
        providers.append(("Gemini", f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash-latest:generateContent?key={GEMINI_API_KEY}"))
    if GROQ_API_KEY:
        providers.append(("Groq", "groq_client"))

    summary = None
    res_json = None

    for provider, endpoint in providers:
        try:
            logger.info(f"Summarization attempt with provider: {provider}")
            if provider == "Gemini":
                payload = {"contents": [{"parts": [{"text": system_prompt + "\n\n" + history_text}]}]}
                try:
                    resp = requests.post(endpoint, json=payload, timeout=10)
                except Exception as e:
                    logger.error(f"{provider} request failed: {e}")
                    continue

                # Validate HTTP response code if present
                status = getattr(resp, 'status_code', None)
                if status and status != 200:
                    logger.error(f"{provider} summarization HTTP error: status={status}")
                    try:
                        res_json = resp.json()
                        logger.debug(f"{provider} response keys: {list(res_json.keys()) if isinstance(res_json, dict) else 'non-dict'}")
                    except Exception:
                        pass
                    continue

                try:
                    res_json = resp.json()
                except Exception:
                    logger.error(f"{provider} summarization: invalid JSON or empty response")
                    continue

                def _valid_summary_text(text: str) -> bool:
                    if not text or not isinstance(text, str):
                        return False
                    t = text.strip()
                    if len(t) < 20:
                        return False
                    low = t.lower()
                    bad_indicators = [
                        "error", "not found", "no longer available", "404", "429",
                        "deprecated", "unauthorized", "forbidden", "quota", "rate limit",
                        "invalid model", "not allowed", "exception"
                    ]
                    if any(b in low for b in bad_indicators):
                        return False
                    return True

                # Try structured candidate path
                try:
                    candidates = res_json.get("candidates", [])
                    if candidates and isinstance(candidates, list):
                        txt = candidates[0].get("content", {}).get("parts", [])[0].get("text", "").strip()
                        if _valid_summary_text(txt):
                            summary = txt
                            logger.info(f"Summarization succeeded with {provider}")
                            break
                        else:
                            logger.error("Gemini candidate rejected as invalid/diagnostic text")

                    # Fallback: search for any textual payload and validate it
                    def find_text(obj):
                        if isinstance(obj, str):
                            return obj
                        if isinstance(obj, dict):
                            for v in obj.values():
                                t = find_text(v)
                                if t:
                                    return t
                        if isinstance(obj, list):
                            for item in obj:
                                t = find_text(item)
                                if t:
                                    return t
                        return None

                    s = find_text(res_json)
                    if s and _valid_summary_text(s):
                        summary = s.strip()
                        logger.info(f"Summarization (alternate path) succeeded with {provider}")
                        break
                    else:
                        logger.error("Gemini alternate path returned invalid or diagnostic text; rejecting")
                except Exception as e:
                    logger.error(f"Gemini parsing error: {e}")
                    continue

            elif provider == "Groq" and client:
                try:
                    response = client.chat.completions.create(
                        model="qwen/qwen3.8-27b",
                        messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": history_text}]
                    )
                    text = response.choices[0].message.content
                    if isinstance(text, str) and len(text.strip()) >= 20:
                        low = text.lower()
                        bad_indicators = [
                            "error", "not found", "no longer available", "404", "429",
                            "deprecated", "unauthorized", "forbidden", "quota", "rate limit",
                            "invalid model", "not allowed", "exception"
                        ]
                        if any(b in low for b in bad_indicators):
                            logger.error("Groq returned diagnostic-looking text; rejecting.")
                        else:
                            summary = text.strip()
                            logger.info("Summarization succeeded with Groq")
                            break
                    else:
                        logger.error("Groq returned short or invalid summary; rejecting.")
                except Exception as e:
                    logger.error(f"Groq summarization failed: {e}")
                    continue
        except Exception as e:
            logger.error(f"Summarization provider {provider} call failed: {e}")
            continue

    if not summary:
        # Log sanitized diagnostics
        try:
            diag = {"provider_attempts": [p for p, _ in providers]}
            if res_json and isinstance(res_json, dict):
                diag["response_keys"] = list(res_json.keys())
        except Exception:
            diag = {"provider_attempts": [p for p, _ in providers]}
        logger.error(f"Summarization failed after providers. Diagnostics: {diag}")
        # Fallback: produce a simple local summary based on recent history_pairs
        try:
            logger.info("Attempting local summarization fallback")
            # Extract distinct recent user messages
            users = [p.get("user", "") for p in history_pairs if p.get("user")]
            # Deduplicate while preserving order
            seen = set()
            uniq = []
            for u in users:
                if u not in seen:
                    uniq.append(u)
                    seen.add(u)
            if not uniq:
                logger.error("Local summarization had no content to summarize")
                return
            # Choose up to first 6 unique user messages to build a compact summary
            candidate = "; ".join(uniq[:6])
            # Truncate to reasonable length
            summary = (candidate[:400] + "...") if len(candidate) > 400 else candidate
            # Prepend a marker to indicate this is a local fallback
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

    logger.info(f"Summarization persisted. Summary: {summary[:80]}...")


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
