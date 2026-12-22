import json
import os
import re

import requests
from dotenv import load_dotenv

from friday.logger import get_logger
from friday.outbound import authorize_outbound, is_authorized_verdict
from friday.privacy import (
    cloud_processing_permitted,
    is_eligible_verdict,
    provider_dispatch_permitted,
)
from friday.runtime_mode import (
    cloud_fallback_allowed,
    is_offline_mode,
    post_to_local_ollama,
)

# Lazy import Groq to avoid heavy dependencies in offline/CLI contexts
try:
    from groq import Groq
except Exception:
    Groq = None

load_dotenv()
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "auto").lower()
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "15"))
OLLAMA_STRICT_OFFLINE = os.getenv("OLLAMA_STRICT_OFFLINE", "false").lower() in ("1", "true", "yes")
GROQ_API_KEY = os.getenv("GROQ_API")
GEMINI_API_KEY = os.getenv("GEMINI_API")
logger = get_logger("LLMRouter")

client = Groq(api_key=GROQ_API_KEY) if (Groq is not None and GROQ_API_KEY) else None

SYSTEM_PROMPT = """You are an intent classifier for a personal AI assistant called Friday.
Given a user input, classify it into one of the available commands OR "chat" if it doesn't match any command.

IMPORTANT RULES:
- If the user asks about time, date, day, weather, news, location, distance — those ARE commands, NOT chat.
- If the user wants to create, delete, open, read, restore files/folders — those ARE commands.
- If the user wants to play something on youtube, open a website, send a message, set a reminder — those ARE commands.
- If the user types a raw shell/terminal command (e.g. "tail -f log", "ls -la", "ps aux", "ping google.com") — classify as "terminal_command".
- ONLY classify as "chat" if the input is truly conversational (greetings, opinions, questions about life, etc.)

Available commands and their JSON format:
- get_time() → {"intent": "get_time", "args": {}}
- get_date() → {"intent": "get_date", "args": {}}
- get_day() → {"intent": "get_day", "args": {}}
- get_weather(location) → {"intent": "get_weather", "args": {"location": "mumbai"}}
- get_news(query) → {"intent": "get_news", "args": {"query": "tech"}}
- get_location() → {"intent": "get_location", "args": {}}
- get_distance(from_loc, to_loc) → {"intent": "get_distance", "args": {"from_loc": "delhi", "to_loc": "mumbai"}}
- create_file(filename) → {"intent": "create_file", "args": {"filename": "hello.txt"}}
- create_folder(folder_name) → {"intent": "create_folder", "args": {"folder_name": "projects"}}
- delete_file(filename) → {"intent": "delete_file", "args": {"filename": "hello.txt"}}
- delete_folder(folder_name) → {"intent": "delete_folder", "args": {"folder_name": "projects"}}
- open_file(filename) → {"intent": "open_file", "args": {"filename": "hello.txt"}}
- read_file(filename) → {"intent": "read_file", "args": {"filename": "hello.txt"}}
- restore_file(filename) → {"intent": "restore_file", "args": {"filename": "hello.txt"}}
- list_trash() → {"intent": "list_trash", "args": {}}
- empty_trash() → {"intent": "empty_trash", "args": {}}
- list_files() → {"intent": "list_files", "args": {}}
- set_reminder(time, message) → {"intent": "set_reminder", "args": {"time": "18:30", "message": "meeting"}}
- send_telegram(name, message) → {"intent": "send_telegram", "args": {"name": "john", "message": "hello"}}
- open_code() → {"intent": "open_code", "args": {}}
- play_youtube(query) → {"intent": "play_youtube", "args": {"query": "lofi beats"}}
- open_website(website_name) → {"intent": "open_website", "args": {"website_name": "github"}}
- terminal_command (shell/system command the user typed literally) → {"intent": "terminal_command", "args": {"command": "tail -f friday.log"}}
- chat (for general conversation) → {"intent": "chat", "args": {}}

Respond with ONLY a valid JSON object, nothing else. No markdown, no explanation."""

def _clean_json_text(text: str) -> dict:
    if "</think>" in text:
        text = text.split("</think>")[-1].strip()
    if text.startswith("```json"):
        text = text[7:]
    if text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    return json.loads(text.strip())

def route_command(user_input, *, deterministic_only=False):
    # First: explicit pattern checks (highest priority) to avoid LLM misclassification
    lower = user_input.lower()

    # Memory commands must never be routed to reminders or file creation
    from friday.memory.intelligence import parse_memory_command

    mem_cmd, _ = parse_memory_command(user_input)
    if mem_cmd:
        return {"intent": "chat", "args": {}}

    # Media playback controls
    cleaned_lower = lower.strip().rstrip(".!?")
    if cleaned_lower in ("pause music", "pause song", "pause the music", "pause playback"):
        return {"intent": "media_pause", "args": {}}
    if cleaned_lower in ("resume music", "resume song", "resume playback", "unpause music"):
        return {"intent": "media_resume", "args": {}}
    if cleaned_lower in ("stop music", "stop song", "stop playback"):
        return {"intent": "media_stop", "args": {}}
    if cleaned_lower in ("what song is playing", "what's playing", "current song", "what song is this"):
        return {"intent": "media_current", "args": {}}

    # ── URL DETECTION: MUST BE FIRST ─────────────────────────────────────────
    # An explicit URL like https://mail.google.com/ must NEVER be matched by the
    # known_sites keyword loop (which would incorrectly reduce it to "google").
    _stripped = user_input.strip()
    if _stripped.startswith("http://") or _stripped.startswith("https://") or _stripped.startswith("www."):
        logger.info(f"Explicit URL detected: {_stripped}")
        # Pass the original (unmodified) URL — preserve case and full path
        return {"intent": "open_website", "args": {"website_name": _stripped, "is_url": True}}

    # Explicit media intent detection (highest priority)
    m_spotify = re.search(r"(?is)^play\s+(.+?)\s+on\s+spotify", user_input)
    if m_spotify:
        query = m_spotify.group(1).strip()
        logger.info(f"Detected explicit Spotify play intent. Query: {query}")
        return {"intent": "play_spotify", "args": {"query": query}}

    m_youtube = re.search(r"(?is)^play\s+(.+?)\s+on\s+youtube", user_input)
    if m_youtube:
        query = m_youtube.group(1).strip()
        logger.info(f"Detected explicit YouTube play intent. Query: {query}")
        return {"intent": "play_youtube", "args": {"query": query}}

    # Coursera explicit triggers (must go to Chrome)
    coursera_triggers = ["coursera", "my coursera", "coursera course", "coursera lecture", "continue coursera", "open coursera"]
    for t in coursera_triggers:
        if (cleaned_lower == t if deterministic_only else t in lower):
            logger.info(f"Browser request detected (deterministic fallback). Input: {user_input}")
            logger.info("Intent: browser_action | Target: Coursera | Browser selected: chrome")
            return {"intent": "open_website", "args": {"website_name": "coursera"}}

    # Known websites routing (Brave)
    known_sites = [
        "spotify", "youtube", "google", "github", "wikipedia",
        "leetcode", "linkedin", "instagram", "gmail", "mail", "outlook",
        "whatsapp", "chess", "portfolio"
    ]
    for s in known_sites:
        query = rf"^(?:(?:open|go to|visit)\s+)?{s}$" if deterministic_only else rf"\b{s}\b"
        if re.search(query, cleaned_lower):
            logger.info(f"Browser request detected (deterministic fallback). Input: {user_input}")
            logger.info(f"Intent: browser_action | Target: {s.title()} | Browser selected: brave")
            return {"intent": "open_website", "args": {"website_name": s}}

    # Catch-all URL fallback (should already be handled above, belt-and-suspenders)
    if lower.startswith("http://") or lower.startswith("https://"):
        return {"intent": "open_website", "args": {"website_name": user_input.strip(), "is_url": True}}

    if re.search(r"^(?:search for|search|browse)\b" if deterministic_only else r"\b(search for|search|browse)\b", lower) and not any(kw in lower for kw in ["file", "files", "folder", "trash", "code"]):
        logger.info(f"Browser request detected (deterministic fallback). Input: {user_input}")
        logger.info("Intent: browser_action | Target: general web | Browser selected: brave")
        return {"intent": "open_website", "args": {"website_name": lower}}

    if deterministic_only:
        return _match_explicit_legacy_command(user_input.strip())

    def _try_ollama():
        url = f"{OLLAMA_BASE_URL}/api/chat"
        payload = {
            "model": OLLAMA_MODEL,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_input}
            ],
            "format": "json",
            "stream": False
        }
        res = post_to_local_ollama(url, json=payload, timeout=OLLAMA_TIMEOUT)
        res.raise_for_status()
        data = res.json()
        text = data["message"]["content"]
        result = _clean_json_text(text)
        logger.info(f"[Ollama Router] '{user_input}' → intent={result.get('intent')}, args={result.get('args')}")
        return result

    # If explicitly configured for Ollama or auto, try Ollama first
    if LLM_PROVIDER in ("ollama", "auto"):
        try:
            return _try_ollama()
        except Exception as e:
            logger.warning(f"[Ollama Router] failed for '{user_input}': {e}.")
            if is_offline_mode() or OLLAMA_STRICT_OFFLINE or not cloud_fallback_allowed():
                logger.info("[Ollama Router] Cloud fallback disabled; skipping cloud providers.")
            else:
                logger.info("Falling back to cloud providers.")

    # Primary: Groq Qwen (skipped in offline mode or when cloud fallback is disabled)
    if (
        client
        and not is_offline_mode()
        and not (LLM_PROVIDER == "ollama" and OLLAMA_STRICT_OFFLINE)
        and cloud_fallback_allowed()
        and is_eligible_verdict(
            cloud_processing_permitted(prompt=user_input, system_prompt=SYSTEM_PROMPT)
        )
        and provider_dispatch_permitted("groq", "inference")
    ):
        _groq_url = "https://api.groq.com/openai/v1/chat/completions"
        _groq_decision = authorize_outbound(
            _groq_url, operation="inference", payload=user_input, provider="groq",
            consent_verified=True, capability="inference",
        )
        if not is_authorized_verdict(_groq_decision.verdict):
            logger.warning(f"[Groq Router] outbound policy denied: {_groq_decision.reason}")
        else:
            try:
                from friday.core.provider_selector import groq_model

                response = client.chat.completions.create(
                    model=groq_model(),
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": user_input}
                    ],
                    response_format={"type": "json_object"}
                )
                text = response.choices[0].message.content
                result = _clean_json_text(text)
                logger.info(f"[Groq Router] '{user_input}' → intent={result.get('intent')}, args={result.get('args')}")
                return result
            except Exception as e:
                logger.warning(f"[Groq Router] failed for '{user_input}': {e}. Falling back to Gemini.")

    # Fallback: Gemini Flash (skipped in offline mode or when cloud fallback is disabled)
    if (
        GEMINI_API_KEY
        and not is_offline_mode()
        and not (LLM_PROVIDER == "ollama" and OLLAMA_STRICT_OFFLINE)
        and cloud_fallback_allowed()
        and is_eligible_verdict(
            cloud_processing_permitted(prompt=user_input, system_prompt=SYSTEM_PROMPT)
        )
        and provider_dispatch_permitted("gemini", "inference")
    ):
        _gemini_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent?key={GEMINI_API_KEY}"
        _gemini_payload = {
            "contents": [{"parts": [{"text": SYSTEM_PROMPT + "\n\nUser input: " + user_input}]}],
            "generationConfig": {"response_mime_type": "application/json"}
        }
        _gemini_decision = authorize_outbound(
            _gemini_url, operation="inference", payload=SYSTEM_PROMPT + user_input,
            provider="gemini", consent_verified=True, capability="inference",
        )
        if not is_authorized_verdict(_gemini_decision.verdict):
            logger.warning(f"[Gemini Router] outbound policy denied: {_gemini_decision.reason}")
        else:
            try:
                res = requests.post(
                    _gemini_url, json=_gemini_payload, timeout=8, allow_redirects=False
                ).json()
                text = res["candidates"][0]["content"]["parts"][0]["text"]
                result = _clean_json_text(text)
                logger.info(f"[Gemini Router] '{user_input}' → intent={result.get('intent')}, args={result.get('args')}")
                return result
            except Exception as e:
                logger.error(f"[Gemini Router] failed for '{user_input}': {e}")

    # Deterministic fallback: give explicit media targets higher priority
    lower = user_input.lower()

    # ── URL DETECTION FIRST (same rule as top of function) ───────────────────
    _stripped2 = user_input.strip()
    if _stripped2.startswith("http://") or _stripped2.startswith("https://") or _stripped2.startswith("www."):
        return {"intent": "open_website", "args": {"website_name": _stripped2, "is_url": True}}

    # Explicit media intent detection (highest priority)
    m_spotify = re.search(r"(?is)play\s+(.+?)\s+on\s+spotify", user_input)
    if m_spotify:
        query = m_spotify.group(1).strip()
        logger.info(f"Detected explicit Spotify play intent. Query: {query}")
        return {"intent": "play_spotify", "args": {"query": query}}

    m_youtube = re.search(r"(?is)play\s+(.+?)\s+on\s+youtube", user_input)
    if m_youtube:
        query = m_youtube.group(1).strip()
        logger.info(f"Detected explicit YouTube play intent. Query: {query}")
        return {"intent": "play_youtube", "args": {"query": query}}

    # Coursera explicit triggers (must go to Chrome)
    coursera_triggers = ["coursera", "my coursera", "coursera course", "coursera lecture", "continue coursera", "open coursera"]
    for t in coursera_triggers:
        if t in lower:
            logger.info(f"Browser request detected (deterministic fallback). Input: {user_input}")
            logger.info("Intent: browser_action | Target: Coursera | Browser selected: chrome")
            return {"intent": "open_website", "args": {"website_name": "coursera"}}

    # Known websites routing (Brave)
    known_sites = [
        "spotify", "youtube", "google", "github", "wikipedia",
        "leetcode", "linkedin", "instagram", "gmail", "mail", "outlook",
        "whatsapp", "chess", "portfolio"
    ]
    for s in known_sites:
        if re.search(rf"\b{s}\b", lower):
            logger.info(f"Browser request detected (deterministic fallback). Input: {user_input}")
            logger.info(f"Intent: browser_action | Target: {s.title()} | Browser selected: brave")
            return {"intent": "open_website", "args": {"website_name": s}}

    if re.search(r"\b(search for|search|browse)\b", lower) and not any(kw in lower for kw in ["file", "files", "folder", "trash", "code"]):
        logger.info(f"Browser request detected (deterministic fallback). Input: {user_input}")
        logger.info("Intent: browser_action | Target: general web | Browser selected: brave")
        return {"intent": "open_website", "args": {"website_name": lower}}

    # Time / Date / Day fallbacks
    if re.search(r"\b(time|what time|current time)\b", lower):
        return {"intent": "get_time", "args": {}}
    if re.search(r"\b(today'?s? date|what is the date|what date)\b", lower):
        return {"intent": "get_date", "args": {}}
    if re.search(r"\b(what day|which day|day today)\b", lower):
        return {"intent": "get_day", "args": {}}

    # Weather fallback
    if "weather" in lower or "temperature" in lower:
        return {"intent": "get_weather", "args": {"location": user_input}}

    # News fallback
    if re.search(r"\b(news|headlines)\b", lower):
        return {"intent": "get_news", "args": {"query": user_input}}

    # Files / Folders fallbacks
    m_create_file = re.search(r"(?:create|make)\s+(?:file\s+)?([\w\.\-]+)", lower)
    if m_create_file and ("file" in lower or "." in m_create_file.group(1)):
        return {"intent": "create_file", "args": {"filename": m_create_file.group(1)}}

    m_create_folder = re.search(r"(?:create|make)\s+folder\s+([\w\.\-]+)", lower)
    if m_create_folder:
        return {"intent": "create_folder", "args": {"folder_name": m_create_folder.group(1)}}

    m_delete_file = re.search(r"(?:delete|remove)\s+(?:file\s+)?([\w\.\-]+)", lower)
    if m_delete_file and ("file" in lower or "." in m_delete_file.group(1)):
        return {"intent": "delete_file", "args": {"filename": m_delete_file.group(1)}}

    m_delete_folder = re.search(r"(?:delete|remove)\s+folder\s+([\w\.\-]+)", lower)
    if m_delete_folder:
        return {"intent": "delete_folder", "args": {"folder_name": m_delete_folder.group(1)}}

    if "empty trash" in lower:
        return {"intent": "empty_trash", "args": {}}
    if "list trash" in lower or "show trash" in lower:
        return {"intent": "list_trash", "args": {}}
    if "list files" in lower or "show files" in lower:
        return {"intent": "list_files", "args": {}}

    return {"intent": "chat", "args": {}}



def generate_with_provider(
    prompt: str,
    system_instruction: str = "",
    preferred_provider: str | None = None,
) -> tuple[bool, str, str]:
    """Invoke MultiProviderLLMClient through the production llm_router boundary."""
    from friday.core.llm_providers import LLMRequest, MultiProviderLLMClient

    client = MultiProviderLLMClient()
    provider = preferred_provider or (None if LLM_PROVIDER == "auto" else LLM_PROVIDER)
    res = client.generate(LLMRequest(prompt=prompt, system_instruction=system_instruction), preferred_provider=provider)
    return res.ok, res.text, res.provider


def _match_explicit_legacy_command(text):
    """Recognize interactive command forms without calling a model."""
    cleaned = text.rstrip("?!.")
    lower = cleaned.lower()
    fixed = {
        "time": "get_time", "current time": "get_time", "what time is it": "get_time",
        "date": "get_date", "what is the date": "get_date", "what day is it": "get_day",
        "list files": "list_files", "show files": "list_files",
        "list trash": "list_trash", "show trash": "list_trash", "empty trash": "empty_trash",
        "where am i": "get_location", "my location": "get_location", "open code": "open_code",
    }
    if lower in fixed:
        return {"intent": fixed[lower], "args": {}}
    for pattern, intent, argument in (
        (r"(?:create|make)\s+folder\s+(.+)", "create_folder", "folder_name"),
        (r"(?:delete|remove)\s+folder\s+(.+)", "delete_folder", "folder_name"),
        (r"(?:create|make)\s+(?:file\s+)?([^/\s]+\.[^/\s]+|.+)", "create_file", "filename"),
        (r"(?:delete|remove)\s+file\s+(.+)", "delete_file", "filename"),
        (r"(?:read|show)\s+file\s+(.+)", "read_file", "filename"),
        (r"open\s+file\s+(.+)", "open_file", "filename"),
        (r"restore\s+(?:file\s+)?(.+)", "restore_file", "filename"),
        (r"(?:distance (?:from |between )?)(.+)", "get_distance", "query"),
        (r"((?:latest |show me the )?(?:news|headlines)(?:\s+.+)?)", "get_news", "query"),
        (r"((?:weather|temperature)(?:\s+.+)?)", "get_weather", "location"),
    ):
        match = re.fullmatch(pattern, cleaned, re.IGNORECASE)
        if match:
            if intent == "create_file" and not re.match(r"(?i)^(?:create|make)\s+file\s+", cleaned):
                if not re.fullmatch(r"[^/\s]+\.[^/\s]+", match[1]):
                    continue
            return {"intent": intent, "args": {argument: match[1].strip()}}
    return {"intent": "chat", "args": {}}
