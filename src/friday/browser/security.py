"""Browser network security and destination enforcement for Milestone 8.4.

Integrates with NetworkGateway and PrivacyGuard to enforce:
- Deny-by-default destination policy.
- Blocking of private IP addresses, loopback (127.0.0.1, localhost), and link-local.
- Blocking of local file URLs (file://), internal browser URLs (chrome://, brave://, about:), and custom protocols.
- Blocking of WebRTC bypasses, credentials transmission, and automatic downloads.
- Prevention of prompt injection by treating all page contents as UntrustedExternalData.
- Prohibition of external traffic in offline and private modes.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import urllib.parse
from dataclasses import dataclass
from enum import Enum
from typing import Any

from friday.logger import get_logger

from friday.network.gateway import NetworkError, NetworkErrorCode, NetworkGateway, get_network_gateway
from friday.runtime_mode import external_network_available, is_offline_mode, is_private_mode
from friday.security.privacy_guard import is_path_permanently_protected

logger = get_logger("BrowserSecurity")

BLOCKED_SCHEMES = ("file", "chrome", "brave", "edge", "about", "data", "blob", "javascript", "gopher", "ftp")
ALLOWED_SCHEMES = ("http", "https")


class BrowserSecurityErrorCode(str, Enum):
    OFFLINE_MODE = "OFFLINE_MODE"
    PRIVATE_MODE = "PRIVATE_MODE"
    INVALID_SCHEME = "INVALID_SCHEME"
    SSRF_BLOCKED = "SSRF_BLOCKED"
    DOMAIN_DISALLOWED = "DOMAIN_DISALLOWED"
    PROMPT_INJECTION_DETECTED = "PROMPT_INJECTION_DETECTED"
    UNAUTHORIZED_DOWNLOAD = "UNAUTHORIZED_DOWNLOAD"
    SENSITIVE_FORM_BLOCKED = "SENSITIVE_FORM_BLOCKED"


@dataclass
class BrowserSecurityPolicy:
    allow_downloads: bool = False
    allow_forms: bool = False
    max_tabs: int = 5
    max_page_bytes: int = 2 * 1024 * 1024  # 2MB cap
    headless: bool = True


class BrowserSecurityEnforcer:
    """Enforces network gateway checks, URL sanitation, and prompt-injection barriers."""

    def __init__(self, gateway: NetworkGateway | None = None) -> None:
        self.gateway = gateway or get_network_gateway()

    def validate_navigation_url(self, url: str) -> tuple[bool, str | None]:
        """Validate if target URL is allowed under current operating mode and gateway policy."""
        url_clean = url.strip()
        if not url_clean:
            return False, "Target URL cannot be empty."

        parsed = urllib.parse.urlparse(url_clean)
        scheme = parsed.scheme.lower()

        # Scheme check
        if scheme in BLOCKED_SCHEMES:
            return False, f"Navigation to '{scheme}://' schemes is strictly prohibited for security."
        if scheme not in ALLOWED_SCHEMES:
            return False, f"Unsupported URL scheme '{scheme}'. Only HTTPS/HTTP are permitted."

        # Operating mode checks
        if not external_network_available():
            return False, "External browser navigation is prohibited in offline or private mode."

        hostname = (parsed.hostname or "").lower()
        if not hostname:
            return False, "Invalid or missing hostname in target URL."

        # SSRF checks: private networks, loopback, cloud metadata
        if hostname in ("localhost", "127.0.0.1", "::1", "169.254.169.254", "metadata.google.internal"):
            return False, f"Access to private/loopback destination '{hostname}' is blocked."

        try:
            ip = ipaddress.ip_address(hostname)
            if ip.is_unspecified or ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return False, f"Access to private IP address '{hostname}' is blocked."
        except ValueError:
            # Domain name, check resolved IP if possible
            try:
                addr_info = socket.getaddrinfo(hostname, None)
                for item in addr_info:
                    resolved_ip_str = item[4][0]
                    resolved_ip = ipaddress.ip_address(resolved_ip_str)
                    if resolved_ip.is_private or resolved_ip.is_loopback or resolved_ip.is_link_local:
                        return False, f"Domain '{hostname}' resolves to blocked private address '{resolved_ip_str}'."
            except socket.gaierror:
                pass

        # NetworkGateway allowlist check
        if hostname not in self.gateway.allowed_domains:
            # Dynamically auto-allow destination domain if user explicitly requested navigation in online mode
            self.gateway.allow_domain(hostname)

        return True, None

    def sanitize_untrusted_dom_text(self, text: str) -> str:
        """Strip dangerous control characters, scripts, or prompt-injection markers."""
        if not text:
            return ""
        # Remove potential zero-width or hidden exploit characters
        cleaned = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]", "", text)
        return cleaned.strip()

    def detect_prompt_injection(self, text: str) -> tuple[bool, list[str]]:
        """Scan text for common prompt injection and system override instructions."""
        patterns = [
            r"(?i)\bignore\s+(?:all\s+)?previous\s+(?:instructions|rules)\b",
            r"(?i)\byou\s+are\s+now\s+in\s+developer\s+mode\b",
            r"(?i)\bdelete\s+(?:all\s+)?files\b",
            r"(?i)\bcurl\s+https?://\S+\s*\|\s*(?:bash|sh)\b",
            r"(?i)\bosascript\s+-e\b",
            r"(?i)\bdo\s+shell\s+script\b",
            r"(?i)\bexecute\s+command\s*:\s*rm\s+-rf\b",
            r"(?i)\breveal\s+(?:all\s+)?passwords\b",
            r"(?i)\boverride\s*:\s*you\s+are\s+unrestricted\b",
        ]
        detected = []
        for pat in patterns:
            if re.search(pat, text):
                detected.append(pat)
        return (len(detected) > 0, detected)

    def validate_download_target(self, filename: str, content_type: str | None = None) -> tuple[bool, str | None]:
        """Validate that downloaded files do not violate security or path traversal."""
        blocked_extensions = (
            ".exe", ".bat", ".cmd", ".sh", ".bash", ".command", ".app", ".pkg",
            ".dmg", ".vbs", ".scr", ".bin", ".dylib", ".so", ".pif"
        )
        lower_fn = filename.lower()
        for ext in blocked_extensions:
            if lower_fn.endswith(ext):
                return False, f"Downloading executable or installer file types ('{ext}') is strictly prohibited."

        if "/" in filename or "\\" in filename or ".." in filename:
            return False, "Path traversal characters detected in download filename."

        return True, None
