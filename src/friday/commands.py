import os
import re
import urllib.parse
import webbrowser

import yt_dlp

from friday.browser_manager import (
    legacy_navigation_allowed,
    open_or_reuse_tab,
    search_and_play_spotify,
)
from friday.contacts import get_chat_id
from friday.logger import get_logger
from friday.maps import get_distance, get_location
from friday.news import get_news
from friday.reminder import send_telegram_to, set_reminder
from friday.sandbox.file_manager import (
    create_file,
    create_folder,
    list_files,
    list_trash,
    open_file,
    read_file,
    restore_file,
)
from friday.security.action_guard import is_dangerous
from friday.security.permission_manager import get_browser_for_url, require_confirmation
from friday.time_date import get_date, get_day, get_time
from friday.weather import get_weather

logger = get_logger("Browser")
from friday.llm_router import route_command
from friday.security.path_validator import get_safe_path


def extract_filename(command: str):
    match = re.search(
        r"(?:create|make|read|delete|remove|open|show|restore|empty)\s+(?:file\s+)?([\w\.\-]+)",
        command.lower()
    )
    return match.group(1) if match else None

def open_website(command, is_url=False):
    sites = {
        "mail": "https://mail.google.com",
        "leetcode": "https://leetcode.com/u/animeshyadav/",
        "coursera": "https://www.coursera.org",
        "github": "https://github.com/thisisanimesh01",
        "linkedin": "https://www.linkedin.com/in/animesh-yadav-39460b276/",
        "instagram": "https://www.instagram.com/thisisanimesh.01/",
        "gmail": "https://mail.google.com",
        "outlook": "https://outlook.office.com/mail/",
        "whatsapp": "https://web.whatsapp.com",
        "chess": "https://www.chess.com/home",
        "wikipedia": "https://www.wikipedia.org",
        "google": "https://google.com",
        "youtube": "https://youtube.com",
        "spotify": "https://open.spotify.com",
        "portfolio": "https://thisisanimesh01.github.io/Portfolio/",
    }

    cmd_stripped = command.strip()

    # ── EXPLICIT URL: pass through unchanged ─────────────────────────────────
    # If the input already is a URL (https://... or www....) or is_url flag set,
    # open it directly. Do NOT reduce it to a site name.
    if is_url or cmd_stripped.startswith("http://") or cmd_stripped.startswith("https://") or cmd_stripped.startswith("www."):
        url = cmd_stripped
        if url.startswith("www."):
            url = "https://" + url
        browser = "Chrome" if get_browser_for_url(url) == "chrome" else "Brave"
        open_in_preferred_browser(url)
        try:
            host = urllib.parse.urlparse(url).hostname or url
        except Exception:
            host = url
        return f"Opening {host} in {browser}."

    # ── SITE-NAME LOOKUP ─────────────────────────────────────────────────────
    cmd_lower = cmd_stripped.lower()

    # Exact key match (e.g. command passed as bare "google", "spotify", etc.)
    if cmd_lower in sites:
        url = sites[cmd_lower]
        browser = "Chrome" if get_browser_for_url(url) == "chrome" else "Brave"
        open_in_preferred_browser(url)
        return f"Opening {cmd_lower} in {browser}."

    # Keyword match anywhere in the command (e.g. "open google", "go to youtube")
    for site in sites:
        if site in cmd_lower:
            url = sites[site]
            browser = "Chrome" if get_browser_for_url(url) == "chrome" else "Brave"
            open_in_preferred_browser(url)
            return f"Opening {site} in {browser}."

    return None

def open_in_preferred_browser(url: str) -> bool:
    """Open `url` in the preferred browser, reusing an existing tab if the exact hostname matches."""
    if not legacy_navigation_allowed(url):
        return False
    browser_pref = get_browser_for_url(url)
    try:
        host = urllib.parse.urlparse(url).hostname or url
    except Exception:
        host = url
    logger.info("Browser request detected")
    logger.info(f"Target: {host}")
    logger.info(f"Browser selected: {browser_pref}")

    try:
        parsed = urllib.parse.urlparse(url)
        hostname = parsed.hostname or ""

        # Strip www. for matching purposes (same logic as browser_manager)
        if hostname.startswith("www."):
            hostname = hostname[4:]

        # Use the exact (www-stripped) hostname as the match key.
        # This means google.com only matches google.com tabs,
        # mail.google.com only matches mail.google.com tabs, etc.
        match_sub = hostname if hostname else None

        success = open_or_reuse_tab(url, browser_pref, match_substring=match_sub)
        if success:
            logger.info("Executing browser action")
            logger.info("Browser action successful")
            return True
        else:
            logger.error("Browser manager reported failure")
            return False
    except Exception as e:
        logger.error(f"Browser action failed: {e}")
        try:
            return webbrowser.open(url)
        except Exception:
            return False


def execute_command(command, *, deterministic_only=False, confirmed=False, dry_run=False):
    import os
    dry_run = dry_run or os.getenv("FRIDAY_DRY_RUN", "").strip().lower() in {"1", "true", "yes", "on"}
    if is_dangerous(command):
        return "Blocked: Dangerous command detected."

    from friday.runtime_mode import external_network_available, is_hybrid_mode

    command_lower = command.lower()
    routed = route_command(command, deterministic_only=True)
    if not deterministic_only and routed.get("intent") == "chat":
        routed = route_command(command)
    intent = routed.get("intent", "chat")
    args = routed.get("args", {})

    # Dry-run simulation: return simulated success without executing real actions
    if dry_run:
        simulated_actions = {
            "create_folder", "create_file", "delete_file", "delete_folder",
            "open_file", "read_file", "restore_file", "list_trash", "empty_trash",
            "list_files", "set_reminder", "send_telegram", "open_code",
            "play_youtube", "get_time", "media_pause", "media_resume",
            "media_stop", "media_current", "get_date", "get_day", "get_news",
            "get_location", "get_weather", "get_distance", "open_website",
            "play_spotify", "terminal_command",
        }
        if intent in simulated_actions:
            return f"[DRY-RUN] Simulated execution of '{intent}' with args {args}"
        return None

    if intent in {
        "get_weather", "get_news", "get_location", "get_distance", "play_youtube",
        "play_spotify", "open_website", "send_telegram",
    }:
        if not external_network_available():
            return "This feature requires internet access and is unavailable in offline mode or the current network state."
        if is_hybrid_mode() and not confirmed:
            return {
                "status": "confirmation_required",
                "action_type": "legacy_network",
                "target": command,
                "message": "Confirm this external request by typing yes.",
            }

    if intent == "create_folder":
        folder_name = args.get("folder_name")
        if folder_name:
            return create_folder(folder_name)
        return "Please specify folder name."

    elif intent == "create_file":
        filename = args.get("filename")
        if not filename: return "Invalid file name."
        try:
            path = get_safe_path(filename)
            if os.path.exists(path):
                return f"File '{filename}' already exists."
        except (ValueError, OSError) as e:
            logger.warning(f"Invalid file name '{filename}': {e}")
            return "Invalid file name."
        return create_file(filename, "Hello sir , its Friday v2")

    elif intent == "delete_file":
        filename = args.get("filename")
        if not filename:
            return "Please specify a file name."
        try:
            path = get_safe_path(filename)
        except (ValueError, OSError) as e:
            logger.warning(f"Invalid file path '{filename}': {e}")
            return "Invalid file path."
        if not os.path.exists(path):
            return f"File '{filename}' does not exist."
        return require_confirmation(f"delete the file '{filename}'", action_type="delete_file", target=filename)

    elif intent == "delete_folder":
        folder_name = args.get("folder_name")
        if not folder_name:
            return "Please specify a folder name."
        path = os.path.join(os.path.expanduser("~/Desktop/friday_workspace"), folder_name)
        if not os.path.exists(path):
            return f"'{folder_name}' does not exist."
        return require_confirmation(f"delete the folder '{folder_name}'", action_type="delete_folder", target=folder_name)

    elif intent == "open_file":
        filename = args.get("filename")
        if not filename:
            return "Please specify a file name."
        return open_file(filename)

    elif intent == "read_file":
        filename = args.get("filename")
        if not filename:
            return "Please specify a file name."
        return read_file(filename)

    elif intent == "restore_file":
        filename = args.get("filename")
        if not filename:
            return "Please specify a file name."
        return restore_file(filename)

    elif intent == "list_trash":
        return list_trash()

    elif intent == "empty_trash":
        return require_confirmation("empty the trash", action_type="empty_trash")

    elif intent == "list_files":
        return list_files()

    elif intent == "set_reminder":
        time_input = args.get("time")
        message = args.get("message")
        if time_input:
            set_reminder(time_input, message)
            return f"Got it. I’ll remind you at {time_input}."
        return "Tell me the time like 18:30."

    elif intent == "send_telegram":
        if not re.match(r"(?i)^send\s+.*\btelegram\b", command.strip()):
            return "Explicitly ask to send the message via Telegram."
        name = args.get("name")
        message = args.get("message")
        if not name or not message:
            return "Put message in quotes."
        try:
            chat_id = get_chat_id(name)
            if chat_id:
                if send_telegram_to(chat_id, message):
                    return f"Message sent to {name}."
                return "Telegram did not confirm delivery. Check online mode and Telegram settings."
            else:
                return f"who is {name} sir?"
        except Exception as e:
            logger.error(f"Couldn't send Telegram message to '{name}': {e}")
            return "Couldn't send message."

    elif intent == "open_code":
        try:
            os.system("code .")
            return "Launching VS Code..."
        except OSError as e:
            logger.error(f"Couldn't launch VS Code: {e}")
            return "Couldn't launch VS Code."

    elif intent == "play_youtube":
        from friday.browser_manager import play_youtube_watch
        from friday.runtime_mode import external_network_available

        if not external_network_available():
            return "YouTube playback is unavailable in the current network state."
        query = args.get("query", "").strip()
        if not query:
            return "Which song would you like to play on YouTube?"
        from friday.media_relevance import select_media

        try:
            with yt_dlp.YoutubeDL({
                "quiet": True, "extract_flat": True, "socket_timeout": 5, "retries": 0,
            }) as ydl:
                results = ydl.extract_info(f"ytsearch10:{query}", download=False)
        except Exception:
            return "I couldn't resolve a matching YouTube video."

        entries = (results or {}).get("entries") or []
        video_id, title, status = select_media(entries, query)
        if status == "ambiguous":
            return f"I found several different matches for '{query}'. Which one did you mean?"
        if status == "none" or not video_id:
            return f"I couldn't find a clear match for '{query}' on YouTube."
        try:
            playing, verified = play_youtube_watch(f"https://www.youtube.com/watch?v={video_id}")
        except Exception:
            return f"I couldn't verify YouTube playback for {title}."
        if playing:
            return f"Playing {title} on YouTube."
        if verified == "playback_unconfirmed":
            return f"I opened {title} on YouTube but couldn't confirm playback."
        return f"I couldn't open {title} for verified playback on YouTube."

    elif intent == "get_time":
        return get_time()

    elif intent in ("media_pause", "media_resume", "media_stop", "media_current"):
        import subprocess
        if intent == "media_pause":
            subprocess.run(["osascript", "-e", 'tell application "Spotify" to if it is running then pause'], capture_output=True, timeout=3)
            return "Music paused."
        if intent == "media_resume":
            subprocess.run(["osascript", "-e", 'tell application "Spotify" to if it is running then play'], capture_output=True, timeout=3)
            return "Music resumed."
        if intent == "media_stop":
            subprocess.run(["osascript", "-e", 'tell application "Spotify" to if it is running then pause'], capture_output=True, timeout=3)
            return "Music stopped."
        res = subprocess.run(
            ["osascript", "-e", 'tell application "Spotify" to if it is running and player state is playing then return (name of current track) & " by " & (artist of current track)'],
            capture_output=True, text=True, timeout=3,
        )
        track = (res.stdout or "").strip()
        return f"Currently playing: {track}" if track else "No music is currently playing on Spotify."

    elif intent == "get_date":
        return get_date()

    elif intent == "get_day":
        return get_day()

    elif intent == "get_news":
        query = args.get("query", "latest")
        if not query:
            query = "latest"
        news = get_news(query)
        return f"Here’s what’s happening right now\n{news}"

    elif intent == "get_location":
        return get_location()

    elif intent == "get_weather":
        location = args.get("location")
        return get_weather(location if location else command)

    elif intent == "get_distance":
        from_loc = args.get("from_loc")
        to_loc = args.get("to_loc")
        if from_loc and to_loc:
            return get_distance(f"{from_loc} to {to_loc}")
        return get_distance(command)

    elif intent == "open_website":
        website_name = args.get("website_name")
        is_url = args.get("is_url", False)
        if website_name:
            web_result = open_website(website_name, is_url=is_url)
            if web_result:
                return web_result
        return open_website(command)

    elif intent == "play_spotify":
        query = args.get("query")
        if not query:
            m = re.search(r"play\s+(.+?)\s+(?:on\s+)?spotify", command, re.IGNORECASE)
            if m:
                query = m.group(1).strip()

        if not query:
            return "Which track would you like to play on Spotify?"
        if search_and_play_spotify(query):
            return f"Playing {query} on Spotify."
        return "I couldn't verify Spotify playback. An authorized, active Spotify session is required."

    elif intent == "terminal_command":
        cmd = args.get("command", command)
        return (
            f"I see you typed a terminal command: `{cmd}`. "
            "Friday doesn't execute raw shell commands directly for safety. "
            "Run it in your terminal, or ask me to do a specific action like creating/deleting files."
        )

    if not deterministic_only and "distance" in command_lower:
        return get_distance(command)

    if command_lower.strip() in ["bye","see you", "goodbye", "exit", "quit"]:
        return "exit"

    return None
