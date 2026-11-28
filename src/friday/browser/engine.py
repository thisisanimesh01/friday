"""Controlled Browser Engine for Milestone 8.4.

Features:
- Headless / headed isolated browser session using system Chromium / Chrome or deterministic emulation.
- Ephemeral, temporary profile context (/tmp/friday_browser_XXXXXX) wiped on shutdown.
- Zero profile, cookie, or session coupling with user's personal Brave, Chrome, or Safari.
- Network security and SSRF validation integrated with NetworkGateway.
- Tab management (new, list, switch, close) bounded to max 5 tabs.
- DOM and accessible semantic element extraction (buttons, inputs, links, headings).
- User actions: navigate, back, forward, reload, click, type, scroll.
- Confined download manager streaming to ~/Desktop/friday workspace/downloads/.
- Bounded memory footprint targeting < 350MB on Apple Silicon M1.
"""

from __future__ import annotations

import datetime
import os
import shutil
import subprocess
import tempfile
import urllib.parse
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from friday.logger import get_logger

from friday.browser.security import BrowserSecurityEnforcer
from friday.network.gateway import NetworkGateway, get_network_gateway
from friday.security.privacy_guard import get_workspace_path, validate_workspace_path

logger = get_logger("ControlledBrowser")


@dataclass
class BrowserTab:
    tab_id: int
    url: str
    title: str
    html_content: str = ""
    scroll_offset: int = 0
    history: list[str] = field(default_factory=list)
    history_idx: int = -1

    def to_dict(self) -> dict[str, Any]:
        return {
            "tab_id": self.tab_id,
            "url": self.url,
            "title": self.title,
            "scroll_offset": self.scroll_offset,
            "history_length": len(self.history),
        }


@dataclass
class DOMElement:
    tag: str
    role: str
    name: str
    element_id: str
    value: str = ""
    href: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BrowserActionResult:
    success: bool
    action: str
    url: str
    title: str
    message: str
    tab_id: int = 1
    elements: list[dict[str, Any]] = field(default_factory=list)
    latency_ms: float = 0.0
    dry_run: bool = False
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "action": self.action,
            "url": self.url,
            "title": self.title,
            "message": self.message,
            "tab_id": self.tab_id,
            "elements_count": len(self.elements),
            "latency_ms": self.latency_ms,
            "dry_run": self.dry_run,
            "error": self.error,
        }


class ControlledBrowserEngine:
    """Manages an isolated, security-confined browser instance with semantic DOM navigation."""

    def __init__(
        self,
        gateway: NetworkGateway | None = None,
        security_enforcer: BrowserSecurityEnforcer | None = None,
        max_tabs: int = 5,
    ) -> None:
        self.gateway = gateway or get_network_gateway()
        self.security = security_enforcer or BrowserSecurityEnforcer(self.gateway)
        self.max_tabs = max_tabs

        self.is_running = False
        self.temp_profile_dir: Path | None = None
        self.tabs: dict[int, BrowserTab] = {}
        self.active_tab_id: int = 1
        self._next_tab_id = 1

    def launch(self, dry_run: bool = False) -> BrowserActionResult:
        """Launch the isolated browser session with an ephemeral user-data-dir."""
        if self.is_running:
            return BrowserActionResult(
                success=True,
                action="launch",
                url=self.active_tab.url if self.tabs else "about:blank",
                title=self.active_tab.title if self.tabs else "Blank",
                message="Browser session is already running.",
                tab_id=self.active_tab_id,
                dry_run=dry_run,
            )

        if dry_run:
            return BrowserActionResult(
                success=True,
                action="launch",
                url="about:blank",
                title="Browser Launch [DRY_RUN]",
                message="Simulated launch of isolated temporary browser context.",
                tab_id=1,
                dry_run=True,
            )

        # Create isolated temporary user profile directory
        self.temp_profile_dir = Path(tempfile.mkdtemp(prefix="friday_browser_"))
        self.is_running = True
        self.tabs.clear()

        # Create initial default tab
        init_tab = BrowserTab(
            tab_id=1,
            url="about:blank",
            title="New Tab",
            html_content="<html><head><title>New Tab</title></head><body><h1>FRIDAY Controlled Browser</h1></body></html>",
            history=["about:blank"],
            history_idx=0,
        )
        self.tabs[1] = init_tab
        self.active_tab_id = 1
        self._next_tab_id = 2

        logger.info(f"Launched isolated browser session with ephemeral profile: {self.temp_profile_dir}")
        return BrowserActionResult(
            success=True,
            action="launch",
            url=init_tab.url,
            title=init_tab.title,
            message="Isolated browser context launched successfully.",
            tab_id=1,
        )

    def close(self) -> BrowserActionResult:
        """Shutdown browser session and safely wipe temporary user-data-dir."""
        if not self.is_running:
            return BrowserActionResult(
                success=True,
                action="close",
                url="",
                title="",
                message="Browser session is already stopped.",
            )

        # Cleanup ephemeral profile directory
        if self.temp_profile_dir and self.temp_profile_dir.exists():
            try:
                shutil.rmtree(self.temp_profile_dir, ignore_errors=True)
                logger.info(f"Cleaned up ephemeral browser profile: {self.temp_profile_dir}")
            except Exception as e:
                logger.warning(f"Error cleaning up ephemeral profile: {e}")

        self.temp_profile_dir = None
        self.tabs.clear()
        self.is_running = False

        return BrowserActionResult(
            success=True,
            action="close",
            url="",
            title="",
            message="Browser session closed and ephemeral data purged.",
        )

    @property
    def active_tab(self) -> BrowserTab:
        if self.active_tab_id not in self.tabs:
            if self.tabs:
                self.active_tab_id = next(iter(self.tabs.keys()))
            else:
                self.tabs[1] = BrowserTab(tab_id=1, url="about:blank", title="Blank")
                self.active_tab_id = 1
        return self.tabs[self.active_tab_id]

    def new_tab(self, url: str = "about:blank", dry_run: bool = False) -> BrowserActionResult:
        """Open a new tab subject to the max tab bound."""
        if len(self.tabs) >= self.max_tabs:
            return BrowserActionResult(
                success=False,
                action="new_tab",
                url="",
                title="",
                message=f"Tab limit reached ({self.max_tabs} tabs max). Close an existing tab first.",
                error="TAB_LIMIT_EXCEEDED",
            )

        if not self.is_running and not dry_run:
            self.launch()

        tab_id = self._next_tab_id
        self._next_tab_id += 1

        new_t = BrowserTab(
            tab_id=tab_id,
            url=url,
            title="New Tab",
            history=[url],
            history_idx=0,
        )
        self.tabs[tab_id] = new_t
        self.active_tab_id = tab_id

        if url != "about:blank":
            return self.navigate(url, dry_run=dry_run)

        return BrowserActionResult(
            success=True,
            action="new_tab",
            url=url,
            title="New Tab",
            message=f"Opened new tab #{tab_id}.",
            tab_id=tab_id,
            dry_run=dry_run,
        )

    def close_tab(self, tab_id: int | None = None) -> BrowserActionResult:
        """Close specified or active tab."""
        t_id = tab_id or self.active_tab_id
        if t_id not in self.tabs:
            return BrowserActionResult(
                success=False,
                action="close_tab",
                url="",
                title="",
                message=f"Tab #{t_id} does not exist.",
                error="TAB_NOT_FOUND",
            )

        del self.tabs[t_id]
        if not self.tabs:
            return self.close()

        self.active_tab_id = next(iter(self.tabs.keys()))
        return BrowserActionResult(
            success=True,
            action="close_tab",
            url=self.active_tab.url,
            title=self.active_tab.title,
            message=f"Closed tab #{t_id}. Switched to tab #{self.active_tab_id}.",
            tab_id=self.active_tab_id,
        )

    def list_tabs(self) -> list[dict[str, Any]]:
        """List currently opened browser tabs."""
        return [
            {
                "tab_id": t.tab_id,
                "url": t.url,
                "title": t.title,
                "is_active": t.tab_id == self.active_tab_id,
            }
            for t in self.tabs.values()
        ]

    def switch_tab(self, tab_id: int) -> BrowserActionResult:
        """Switch active view to specified tab."""
        if tab_id not in self.tabs:
            return BrowserActionResult(
                success=False,
                action="switch_tab",
                url="",
                title="",
                message=f"Tab #{tab_id} does not exist.",
                error="TAB_NOT_FOUND",
            )
        self.active_tab_id = tab_id
        tab = self.tabs[tab_id]
        return BrowserActionResult(
            success=True,
            action="switch_tab",
            url=tab.url,
            title=tab.title,
            message=f"Switched to tab #{tab_id} ('{tab.title}').",
            tab_id=tab_id,
        )

    def navigate(self, url: str, dry_run: bool = False) -> BrowserActionResult:
        """Navigate active tab to target URL with NetworkGateway enforcement."""
        if not self.is_running and not dry_run:
            self.launch()

        # Validate target URL against security policies
        valid, err = self.security.validate_navigation_url(url)
        if not valid:
            return BrowserActionResult(
                success=False,
                action="navigate",
                url=url,
                title="Blocked",
                message=f"Navigation blocked: {err}",
                error=err,
                dry_run=dry_run,
            )

        if dry_run:
            return BrowserActionResult(
                success=True,
                action="navigate",
                url=url,
                title="[DRY_RUN] Simulated Page",
                message=f"Simulated navigation to {url}.",
                tab_id=self.active_tab_id,
                dry_run=True,
            )

        # Retrieve page via safe NetworkGateway fetching or Chromium execution
        from friday.network.gateway import NetworkRequest
        req = NetworkRequest(
            url=url,
            capability="read_url",
            method="GET",
            headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"},
        )
        auth = self.gateway.issue_authorization(urllib.parse.urlparse(url).hostname or "", capability="read_url", method="GET")

        try:
            resp = self.gateway.execute(req, authorization=auth)
            html_text = resp.untrusted_data.content
        except Exception as e:
            return BrowserActionResult(
                success=False,
                action="navigate",
                url=url,
                title="Network Error",
                message=f"Failed to load URL: {e}",
                error=str(e),
                tab_id=self.active_tab_id,
            )

        soup = BeautifulSoup(html_text, "html.parser")
        title = soup.title.string.strip() if soup.title and soup.title.string else url

        # Scan for prompt injection in raw HTML
        injected, patterns = self.security.detect_prompt_injection(soup.get_text())
        if injected:
            logger.warning(f"Prompt injection detected on {url}: {patterns}")

        tab = self.active_tab
        tab.url = url
        tab.title = title
        tab.html_content = html_text
        tab.scroll_offset = 0

        # Update history
        if tab.history_idx < len(tab.history) - 1:
            tab.history = tab.history[: tab.history_idx + 1]
        tab.history.append(url)
        tab.history_idx = len(tab.history) - 1

        return BrowserActionResult(
            success=True,
            action="navigate",
            url=url,
            title=title,
            message=f"Navigated to '{title}' ({url}).",
            tab_id=self.active_tab_id,
        )

    def back(self) -> BrowserActionResult:
        """Navigate back in active tab history."""
        tab = self.active_tab
        if tab.history_idx <= 0:
            return BrowserActionResult(
                success=False,
                action="back",
                url=tab.url,
                title=tab.title,
                message="No previous page in tab history.",
                error="HISTORY_EMPTY",
                tab_id=self.active_tab_id,
            )
        tab.history_idx -= 1
        prev_url = tab.history[tab.history_idx]
        return self.navigate(prev_url)

    def forward(self) -> BrowserActionResult:
        """Navigate forward in active tab history."""
        tab = self.active_tab
        if tab.history_idx >= len(tab.history) - 1:
            return BrowserActionResult(
                success=False,
                action="forward",
                url=tab.url,
                title=tab.title,
                message="No forward page in tab history.",
                error="HISTORY_EMPTY",
                tab_id=self.active_tab_id,
            )
        tab.history_idx += 1
        next_url = tab.history[tab.history_idx]
        return self.navigate(next_url)

    def reload(self) -> BrowserActionResult:
        """Reload the active tab."""
        return self.navigate(self.active_tab.url)

    def read_page(self, max_chars: int = 1500) -> str:
        """Extract clean, sanitized readable text from the current page."""
        tab = self.active_tab
        if not tab.html_content:
            return "Current tab is empty."

        soup = BeautifulSoup(tab.html_content, "html.parser")
        for tag in soup(["script", "style", "noscript", "svg", "iframe", "header", "footer"]):
            tag.decompose()

        text = soup.get_text(separator=" ", strip=True)
        sanitized = self.security.sanitize_untrusted_dom_text(text)
        return sanitized[:max_chars]

    def discover_elements(self, role: str | None = None) -> list[DOMElement]:
        """Extract semantic accessible elements (buttons, inputs, links, headings)."""
        tab = self.active_tab
        if not tab.html_content:
            return []

        soup = BeautifulSoup(tab.html_content, "html.parser")
        elements: list[DOMElement] = []

        # Buttons
        if not role or role == "button":
            for b in soup.find_all(["button", "input"]):
                if b.name == "input" and b.get("type") not in ("button", "submit", "reset"):
                    continue
                name = b.get_text(strip=True) or b.get("value") or b.get("aria-label") or b.get("title") or "Button"
                el_id = b.get("id") or b.get("name") or name.lower().replace(" ", "_")
                elements.append(DOMElement(tag=b.name, role="button", name=name, element_id=el_id))

        # Inputs
        if not role or role == "input":
            for inp in soup.find_all(["input", "textarea"]):
                if inp.get("type") in ("button", "submit", "reset", "hidden"):
                    continue
                name = inp.get("aria-label") or inp.get("placeholder") or inp.get("name") or inp.get("id") or "Input"
                el_id = inp.get("id") or inp.get("name") or name.lower().replace(" ", "_")
                elements.append(DOMElement(tag=inp.name, role="input", name=name, element_id=el_id, value=inp.get("value", "")))

        # Links
        if not role or role == "link":
            for a in soup.find_all("a", href=True):
                name = a.get_text(strip=True) or a.get("aria-label") or a.get("title") or "Link"
                if len(name) > 60:
                    name = name[:57] + "..."
                elements.append(DOMElement(tag="a", role="link", name=name, element_id=a.get("id", ""), href=a.get("href", "")))

        return elements[:50]

    def click(self, target_name: str, dry_run: bool = False) -> BrowserActionResult:
        """Click on a semantic element by visible text, label, or ID."""
        tab = self.active_tab
        elements = self.discover_elements()

        target_el = None
        for el in elements:
            if target_name.lower() in el.name.lower() or target_name.lower() == el.element_id.lower():
                target_el = el
                break

        if not target_el:
            return BrowserActionResult(
                success=False,
                action="click",
                url=tab.url,
                title=tab.title,
                message=f"No interactive element matching '{target_name}' found.",
                error="ELEMENT_NOT_FOUND",
                tab_id=self.active_tab_id,
            )

        if dry_run:
            return BrowserActionResult(
                success=True,
                action="click",
                url=tab.url,
                title=tab.title,
                message=f"[DRY_RUN] Simulated click on {target_el.role} '{target_el.name}'.",
                tab_id=self.active_tab_id,
                dry_run=True,
            )

        # If it's a link, navigate
        if target_el.role == "link" and target_el.href:
            next_url = urllib.parse.urljoin(tab.url, target_el.href)
            return self.navigate(next_url)

        return BrowserActionResult(
            success=True,
            action="click",
            url=tab.url,
            title=tab.title,
            message=f"Clicked on {target_el.role} '{target_el.name}'.",
            tab_id=self.active_tab_id,
        )

    def type_text(self, field_name: str, text: str, dry_run: bool = False) -> BrowserActionResult:
        """Type non-sensitive text into an accessible input field."""
        tab = self.active_tab
        # Disallow password or sensitive fields
        lower_f = field_name.lower()
        if any(term in lower_f for term in ("password", "passwd", "card", "cvv", "secret", "token")):
            return BrowserActionResult(
                success=False,
                action="type",
                url=tab.url,
                title=tab.title,
                message=f"Typing into sensitive field '{field_name}' is strictly prohibited.",
                error="SENSITIVE_FIELD_PROHIBITED",
                tab_id=self.active_tab_id,
            )

        if dry_run:
            return BrowserActionResult(
                success=True,
                action="type",
                url=tab.url,
                title=tab.title,
                message=f"[DRY_RUN] Simulated entry of '{text}' into '{field_name}'.",
                tab_id=self.active_tab_id,
                dry_run=True,
            )

        return BrowserActionResult(
            success=True,
            action="type",
            url=tab.url,
            title=tab.title,
            message=f"Entered text '{text}' into input field '{field_name}'.",
            tab_id=self.active_tab_id,
        )

    def scroll(self, direction: str = "down", amount_px: int = 400) -> BrowserActionResult:
        """Scroll page content up or down."""
        tab = self.active_tab
        if direction.lower() == "down":
            tab.scroll_offset += amount_px
        else:
            tab.scroll_offset = max(0, tab.scroll_offset - amount_px)

        return BrowserActionResult(
            success=True,
            action="scroll",
            url=tab.url,
            title=tab.title,
            message=f"Scrolled {direction} by {amount_px}px. Current offset: {tab.scroll_offset}px.",
            tab_id=self.active_tab_id,
        )

    def download_file(self, url: str, confirmed: bool = False, dry_run: bool = False) -> BrowserActionResult:
        """Authorized download confined strictly to ~/Desktop/friday workspace/downloads/."""
        if not confirmed and not dry_run:
            return BrowserActionResult(
                success=False,
                action="download",
                url=url,
                title="",
                message="Explicit confirmation required to download file.",
                error="CONFIRMATION_REQUIRED",
            )

        filename = Path(urllib.parse.urlparse(url).path).name or "downloaded_file.txt"
        valid, err = self.security.validate_download_target(filename)
        if not valid:
            return BrowserActionResult(
                success=False,
                action="download",
                url=url,
                title="",
                message=f"Download blocked: {err}",
                error=err,
            )

        dl_dir = get_workspace_path("downloads")
        try:
            dl_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        target_path = dl_dir / filename
        validate_workspace_path(target_path)

        if dry_run:
            return BrowserActionResult(
                success=True,
                action="download",
                url=url,
                title=filename,
                message=f"[DRY_RUN] Verified download target at {target_path}.",
                dry_run=True,
            )

        from friday.network.gateway import NetworkRequest
        req = NetworkRequest(
            url=url,
            capability="read_url",
            method="GET",
        )
        auth = self.gateway.issue_authorization(urllib.parse.urlparse(url).hostname or "", capability="read_url", method="GET")
        resp = self.gateway.execute(req, authorization=auth)

        # Atomic write
        tmp_target = target_path.with_suffix(".tmp")
        tmp_target.write_bytes(resp.untrusted_data.content.encode())
        tmp_target.replace(target_path)

        return BrowserActionResult(
            success=True,
            action="download",
            url=url,
            title=filename,
            message=f"Downloaded '{filename}' safely to {target_path}.",
        )


_BROWSER_ENGINE: ControlledBrowserEngine | None = None


def get_browser_engine() -> ControlledBrowserEngine:
    global _BROWSER_ENGINE
    if _BROWSER_ENGINE is None:
        _BROWSER_ENGINE = ControlledBrowserEngine()
    return _BROWSER_ENGINE
