"""Secure Credential Provider for Friday (Milestone 8.1).

Supports:
- Environment variables (os.getenv).
- macOS Keychain (`security find-generic-password -s <service> -w`) for explicitly
  approved service names only.

Security Guarantees:
- Never enumerates unrelated Keychain entries.
- Never hardcodes API keys.
- Never stores credentials in conversational memory.
- Never prints or logs secret values.
- Scopes credentials strictly to approved services and destination domains.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass

from friday.logger import get_logger

logger = get_logger("CredentialProvider")


@dataclass(frozen=True)
class ApprovedCredentialScope:
    service_name: str
    env_var: str
    allowed_domains: tuple[str, ...]
    keychain_service: str | None = None


DEFAULT_APPROVED_SCOPES: dict[str, ApprovedCredentialScope] = {
    "tavily": ApprovedCredentialScope("tavily", "TAVILY_API_KEY", ("api.tavily.com",)),
    "newsdata": ApprovedCredentialScope(
        service_name="newsdata",
        env_var="INDIAN_NEWS_API",
        allowed_domains=("newsdata.io",),
        keychain_service="friday-newsdata-api",
    ),
    "github": ApprovedCredentialScope(
        service_name="github",
        env_var="GITHUB_TOKEN",
        allowed_domains=("api.github.com", "github.com"),
        keychain_service="friday-github-token",
    ),
    "gemini": ApprovedCredentialScope(
        service_name="gemini",
        env_var="GEMINI_API",
        allowed_domains=("generativelanguage.googleapis.com",),
        keychain_service="friday-gemini-api",
    ),
    "groq": ApprovedCredentialScope(
        service_name="groq",
        env_var="GROQ_API",
        allowed_domains=("api.groq.com",),
        keychain_service="friday-groq-api",
    ),
    "openweather": ApprovedCredentialScope(
        service_name="openweather",
        env_var="WEATHER_API_KEY",
        allowed_domains=("api.openweathermap.org",),
        keychain_service="friday-weather-api",
    ),
}


class CredentialError(PermissionError):
    """Raised when credential access violates scope or authorization rules."""


class CredentialProvider:
    """Scoped, read-only credential provider with zero secret logging."""

    def __init__(self, scopes: dict[str, ApprovedCredentialScope] | None = None) -> None:
        self._scopes: dict[str, ApprovedCredentialScope] = dict(scopes or DEFAULT_APPROVED_SCOPES)

    def list_approved_services(self) -> list[str]:
        """Return names of approved services (never returns secret values)."""
        return sorted(self._scopes.keys())

    def _read_keychain(self, keychain_service: str) -> str | None:
        """Read a single approved generic password from macOS Keychain without enumerating."""
        if not keychain_service:
            return None
        try:
            res = subprocess.run(
                ["/usr/bin/security", "find-generic-password", "-s", keychain_service, "-w"],
                capture_output=True,
                text=True,
                timeout=3.0,
                check=False,
            )
            if res.returncode == 0:
                val = res.stdout.strip()
                return val if val else None
        except Exception:
            pass
        return None

    def configured_for(self, service: str, domain: str) -> bool:
        """Check the existing environment scope without loading a credential into a request."""
        scope = self._scopes.get(service)
        return bool(scope and domain in scope.allowed_domains and self.has_credential(service))

    def has_credential(self, service: str, use_keychain: bool = False) -> bool:
        """Check whether a credential is available without revealing its value."""
        scope = self._scopes.get(service)
        if not scope:
            return False
        if os.getenv(scope.env_var, "").strip():
            return True
        if use_keychain and scope.keychain_service:
            return self._read_keychain(scope.keychain_service) is not None
        return False

    def get_credential(
        self,
        service: str,
        destination_domain: str,
        use_keychain: bool = False,
    ) -> str | None:
        """Retrieve a credential only if service and destination_domain are both approved."""
        scope = self._scopes.get(service)
        if not scope:
            raise CredentialError(f"Service '{service}' is not in approved credential scopes.")

        domain_lower = destination_domain.strip().lower()
        if domain_lower not in scope.allowed_domains:
            raise CredentialError(
                f"Destination '{destination_domain}' is not authorized for service '{service}'."
            )

        val = os.getenv(scope.env_var, "").strip()
        if val:
            return val

        if use_keychain and scope.keychain_service:
            return self._read_keychain(scope.keychain_service)

        return None


_default_provider = CredentialProvider()


def get_credential_provider() -> CredentialProvider:
    """Return the singleton CredentialProvider instance."""
    return _default_provider
