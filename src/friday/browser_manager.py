import subprocess
import json
import re
import urllib.parse
from friday.logger import get_logger
from friday.runtime_mode import external_network_available
import time
import os
import html

logger = get_logger("BrowserManager")


def legacy_navigation_allowed(url: str) -> bool:
    if not external_network_available():
        return False
    try:
        parsed = urllib.parse.urlparse(url)
        return (
            parsed.scheme in {"http", "https"}
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
            and not any(ord(ch) < 32 or ch in {'"', "\\"} for ch in url)
        )
    except ValueError:
        return False


def _run_osascript(script: str) -> str:
    try:
        res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, check=False)
        return res.stdout.strip()
    except Exception as e:
        logger.error(f"osascript failed: {e}")
        return ""


def _open_new_tab(app_name: str, url: str) -> bool:
    """Open url in a single tab of app_name.

    Reuses an empty/newtab if open in front window, or makes a new tab,
    or creates a new window with the URL if no windows exist.
    Falls back to `open -a` if osascript fails.
    """
    safe_url = url.replace('"', '\\"')
    script = f'''
    tell application "{app_name}"
      if (count of windows) = 0 then
        make new window with properties {{URL:"{safe_url}"}}
      else
        tell window 1
          set curURL to URL of active tab
          if curURL is "" or curURL starts with "chrome://newtab" or curURL starts with "brave://newtab" or curURL starts with "about:blank" then
            set URL of active tab to "{safe_url}"
          else
            make new tab with properties {{URL:"{safe_url}"}}
          end if
        end tell
      end if
      activate
    end tell
    '''
    try:
        res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, check=False)
        if res.returncode == 0:
            return True
    except Exception:
        pass
    # Fallback: open via system launch services if AppleScript failed
    return subprocess.run(["open", "-a", app_name, url], check=False, timeout=5).returncode == 0


def is_app_installed(app_name: str) -> bool:
    # Check common locations for the .app bundle
    candidates = [f"/Applications/{app_name}.app", os.path.expanduser(f"~/Applications/{app_name}.app")]
    for p in candidates:
        if os.path.exists(p):
            return True
    return False


def _run_cmd(cmd: list) -> str:
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return res.stdout.strip()
    except Exception as e:
        logger.error(f"cmd failed: {e}")
        return ""


def _extract_hostname(url: str) -> str:
    try:
        p = urllib.parse.urlparse(url)
        host = p.hostname or ""
        # strip leading www.
        if host.startswith("www."):
            host = host[4:]
        return host.lower()
    except Exception:
        return ""


def _urls_meaningfully_different(existing_url: str, requested_url: str) -> bool:
    """Return True if requested_url differs from existing_url beyond hostname equality.

    If hostnames match but paths/queries differ, consider it meaningfully different so we navigate.
    """
    try:
        e = urllib.parse.urlparse(existing_url)
        r = urllib.parse.urlparse(requested_url)
        # If host differs, they are different
        if (e.hostname or "").lower() != (r.hostname or "").lower():
            return True
        # Normalize paths
        epath = e.path or "/"
        rpath = r.path or "/"
        if epath.rstrip('/') != rpath.rstrip('/'):
            return True
        # If queries differ, consider different
        if (e.query or "") != (r.query or ""):
            return True
        return False
    except Exception:
        return True


def _find_and_activate_tab_by_domain(app_name: str, target_url: str) -> tuple[bool, str]:
    """Enumerate tabs and activate the first tab whose hostname matches target_url's hostname.

    Returns (True, full_tab_url) if found and activated, otherwise (False, "").
    """
    target_host = _extract_hostname(target_url)
    if not target_host:
        return False, ""

    # Build AppleScript to enumerate windows/tabs and return window	tab	url lines
    script = f'''tell application "{app_name}"
  set out to ""
  repeat with wi from 1 to count windows
    set w to window wi
    repeat with ti from 1 to (count of tabs of w)
      try
        set theURL to URL of tab ti of w
      on error
        set theURL to ""
      end try
      set out to out & wi & "\t" & ti & "\t" & theURL & "\n"
    end repeat
  end repeat
  return out
end tell'''
    try:
        out = _run_cmd(["osascript", "-e", script])
        if not out:
            return False, ""
        lines = [l for l in out.splitlines() if l.strip()]
        for L in lines:
            parts = L.split('\t', 2)
            if len(parts) != 3:
                continue
            wi, ti, url = parts
            try:
                h = urllib.parse.urlparse(url).hostname or ''
                if h.startswith('www.'):
                    h = h[4:]
                if h.lower() == target_host.lower():
                    # Activate this tab explicitly
                    act = f'''tell application "{app_name}"
  tell window {wi} to set active tab index to {ti}
  set index of window {wi} to 1
  activate
end tell'''
                    _run_cmd(["osascript", "-e", act])
                    return True, url
            except Exception:
                continue
    except Exception:
        pass
    return False, ""


def open_or_reuse_tab(url: str, browser_pref: str, match_substring: str = None, js: str = None) -> bool:
    """Open URL in specified browser, reuse existing tab if match_substring present and found.

    browser_pref: 'chrome' or 'brave' or other
    match_substring: substring to look for in existing tabs (e.g., 'youtube.com')
    js: optional JavaScript to execute in the activated tab
    """
    if not legacy_navigation_allowed(url):
        return False
    app_name = "Google Chrome" if browser_pref == "chrome" else "Brave Browser"

    # Verify app installed
    if not is_app_installed(app_name):
        logger.error(f"Requested browser not installed: {app_name}")
        return False

    # Prefer to find existing tab by domain (robust hostname matching)
    try:
        match_target = match_substring
        if not match_target and url:
            try:
                parsed = urllib.parse.urlparse(url)
                host = parsed.hostname or ""
                match_target = host
            except Exception:
                match_target = None

        if match_target:
            target_for_match = match_target if str(match_target).startswith("http") else f"https://{match_target}"
            found = False
            existing_url = ""
            for _retry in range(2):
                found, existing_url = _find_and_activate_tab_by_domain(app_name, target_for_match)
                if found:
                    break
                time.sleep(0.1)
            if found:
                logger.info(f"Activated existing {app_name} tab matching domain {match_target}")
                if js:
                    exec_script = f'tell application "{app_name}" to tell front window to tell active tab to execute javascript "{js}"'
                    _run_cmd(["osascript", "-e", exec_script])
                # If requested URL differs meaningfully from existing tab URL, navigate it
                try:
                    if url and existing_url and _urls_meaningfully_different(existing_url, url):
                        safe_url = url.replace('"', '\\"')
                        nav_script = f'tell application "{app_name}" to tell front window to tell active tab to set URL to "{safe_url}"'
                        _run_cmd(["osascript", "-e", nav_script])
                except Exception:
                    pass
                return True

        # Not found: open tab
        if not _open_new_tab(app_name, url):
            return False
        time.sleep(0.3)
        if js:
            exec_script = f'tell application "{app_name}" to delay 0.3\n tell front window to tell active tab to execute javascript "{js}"'
            _run_cmd(["osascript", "-e", exec_script])
        return True
    except Exception as e:
        logger.error(f"Browser open_or_reuse_tab failed: {e}")
        try:
            return subprocess.run(["open", "-a", app_name, url], check=False, timeout=5).returncode == 0
        except Exception as e2:
            logger.error(f"Fallback open failed: {e2}")
            return False


def execute_js_in_active_tab(app_name: str, js: str) -> str:
    """Execute JS in the active tab of app_name and return trimmed stdout."""
    if not is_app_installed(app_name):
        logger.error(f"execute_js: app not installed: {app_name}")
        return ""
    # Wrap JS to be a single-line string
    payload = js.replace('"', '\\"').replace('\n', ' ')
    script = f'tell application "{app_name}" to tell front window to tell active tab to execute javascript "{payload}"'
    return _run_cmd(["osascript", "-e", script])


def open_url(url: str, browser_pref: str, match_substring: str = None) -> bool:
    """Open or reuse a tab for the given URL in specified browser."""
    return open_or_reuse_tab(url, browser_pref, match_substring=match_substring, js=None)


def search_and_play_youtube(query: str) -> bool:
    """Search YouTube for query in Brave, reuse tab if present, then open first result via keyboard."""
    browser_pref = "brave"
    app_name = "Brave Browser"
    if not is_app_installed(app_name):
        logger.error("Brave Browser not installed")
        return False

    search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote(query)}"
    opened = open_or_reuse_tab(search_url, browser_pref, match_substring="youtube.com")
    if not opened:
        return False

    # Wait for search results to load
    time.sleep(3.0)

    # Try clicking the first result via JS to get the watch URL, then navigate directly
    get_url_js = (
        "(function(){"
        "var sels=['ytd-video-renderer a#thumbnail','ytd-video-renderer a#video-title',"
        "'ytd-rich-item-renderer a#video-title','a#video-title'];"
        "for(var i=0;i<sels.length;i++){var el=document.querySelector(sels[i]);"
        "if(el&&el.href){return el.href;}}"
        "return 'notfound';"
        "})()"
    )

    watch_url = None
    for attempt in range(5):
        res = execute_js_in_active_tab(app_name, get_url_js)
        if res and "youtube.com/watch" in res:
            watch_url = res.strip()
            logger.info(f"YouTube: found watch URL: {watch_url}")
            break
        time.sleep(1.0)

    if watch_url:
        return play_youtube_watch(watch_url, browser_pref)[0]

    logger.error("YouTube: failed to find first result URL")
    return False


def search_and_play_spotify(query: str) -> bool:
    """Search Spotify web player in Brave and attempt to play the first result.
    Uses longer waits for React SPA and AppleScript keystrokes for play (avoids autoplay policy).
    """
    browser_pref = "brave"
    app_name = "Brave Browser"
    if not is_app_installed(app_name):
        logger.error("Brave Browser not installed")
        return False

    search_url = f"https://open.spotify.com/search/{urllib.parse.quote(query)}"
    opened = open_or_reuse_tab(search_url, browser_pref, match_substring="open.spotify.com")
    if not opened:
        return False

    # Wait for Spotify React SPA to render search results (needs 3-5s)
    time.sleep(4.0)

    # Try to get the first track URL and navigate directly to it
    get_track_js = (
        "(function(){"
        "var sels=['a[href*=\"/track/\"]','div[data-testid=\"tracklist-row\"] a','[data-testid=\"internal-track-link\"]'];"
        "for(var i=0;i<sels.length;i++){var el=document.querySelector(sels[i]);"
        "if(el&&el.href&&el.href.includes('/track/')){return el.href;}}"
        "return 'notfound';"
        "})()"
    )

    track_url = None
    for attempt in range(5):
        res = execute_js_in_active_tab(app_name, get_track_js)
        if res and "/track/" in res and "notfound" not in res:
            track_url = res.strip()
            logger.info(f"Spotify: found track URL: {track_url}")
            break
        time.sleep(1.0)

    if not track_url:
        return False
    parsed = urllib.parse.urlparse(track_url)
    if parsed.hostname != "open.spotify.com" or not re.fullmatch(r"/track/[A-Za-z0-9]+", parsed.path):
        return False
    if not open_or_reuse_tab(track_url, browser_pref, match_substring="open.spotify.com"):
        return False
    time.sleep(3.0)

    # Use AppleScript Space keystroke — Spotify's play shortcut, counts as user gesture
    play_keystroke_script = f'''tell application "{app_name}"
  activate
  delay 0.5
end tell
tell application "System Events"
  tell process "{app_name}"
    key code 49
  end tell
end tell'''
    _run_cmd(["osascript", "-e", play_keystroke_script])
    time.sleep(2.0)

    return _verify_spotify_playback(app_name, parsed.path)


def _verify_spotify_playback(app_name: str, track_path: str) -> bool:
    """Require the now-playing track and increasing playback progress."""
    script = """(() => {
        const bar = document.querySelector('[data-testid="now-playing-bar"]');
        const track = bar?.querySelector('a[href*="/track/"]');
        const progress = bar?.querySelector('[role="progressbar"], [role="slider"]');
        const position = progress?.getAttribute('aria-valuenow');
        return JSON.stringify({
            track: track ? new URL(track.href).pathname : null,
            position: position === null || position === undefined ? null : Number(position)
        });
    })()"""
    def read_position():
        try:
            state = json.loads(execute_js_in_active_tab(app_name, script))
            position = state.get("position")
            if state.get("track") == track_path and type(position) in (int, float):
                return position
        except (TypeError, ValueError, AttributeError):
            pass
        return None

    start = read_position()
    if start is None:
        return False
    time.sleep(1.2)
    end = read_position()
    return end is not None and end > start


def play_youtube_watch(url: str, browser_pref: str = "brave") -> tuple[bool, str]:
    """Open a YouTube watch URL, trigger playback via keystroke k (avoids autoplay-policy block),
    and verify via video element state. Returns (success, status_message).
    """
    parsed = urllib.parse.urlparse(url)
    video_id = urllib.parse.parse_qs(parsed.query).get("v", [""])[0]
    if parsed.hostname not in {"www.youtube.com", "youtube.com"} or not video_id:
        return False, "invalid_video_url"
    app_name = "Google Chrome" if browser_pref == "chrome" else "Brave Browser"
    if not is_app_installed(app_name):
        return False, "browser_not_installed"
    if not open_or_reuse_tab(url, browser_pref, match_substring="youtube.com"):
        return False, "open_failed"

    script = """(() => {
        const video = document.querySelector('video');
        return JSON.stringify({
            video: new URL(location.href).searchParams.get('v'),
            paused: video?.paused, position: video?.currentTime,
            advertisement: Boolean(document.querySelector('.ad-showing'))
        });
    })()"""
    previous = None
    attempted = False
    for _ in range(6):
        time.sleep(0.8)
        try:
            state = json.loads(execute_js_in_active_tab(app_name, script))
            if state.get("video") != video_id or state.get("advertisement"):
                previous = None
                continue
            if state.get("paused") is True and not attempted:
                # A single supported player shortcut, after verifying the active watch page.
                attempted = True
                _run_cmd(["osascript", "-e", f'tell application "{app_name}" to activate',
                          "-e", 'tell application "System Events" to keystroke "k"'])
                continue
            position = state.get("position")
            if state.get("paused") is False and type(position) in (int, float):
                if previous is not None and position > previous:
                    return True, "playing"
                previous = position
            else:
                previous = None
        except (TypeError, ValueError, AttributeError):
            previous = None
    return False, "playback_unconfirmed"
