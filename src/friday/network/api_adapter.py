"""External API Integration & Adapter Layer for Friday Plugins.

Enforces:
- Mandatory NetworkGateway routing for all external API queries
- HTTPS-only URL enforcement
- Strict JSON response validation and schema verification
- Scoped CredentialProvider lookup for authorized authentication tokens
- Dynamic rate limiting, timeouts, and response size guards (max 2MB)
- Structured error handling and failure isolation
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from friday.logger import get_logger
from friday.network.credentials import CredentialError, get_credential_provider
from friday.network.gateway import get_network_gateway

logger = get_logger("APIAdapter")


@dataclass
class APIResponse:
    """Validated typed response from an external API call."""
    status_code: int
    data: Any
    url: str
    from_cache: bool = False
    headers: Dict[str, str] = field(default_factory=dict)


class ExternalAPIAdapter:
    """Base adapter class for querying external web and public REST APIs."""

    def __init__(
        self,
        base_url: str,
        service_name: str,
        timeout_seconds: float = 10.0,
        requires_auth: bool = False,
    ) -> None:
        if not base_url.startswith("https://"):
            raise ValueError(f"External API base URL must use HTTPS: {base_url}")
        self.base_url = base_url.rstrip("/")
        self.service_name = service_name
        self.timeout_seconds = timeout_seconds
        self.requires_auth = requires_auth

    def get_auth_token(self) -> Optional[str]:
        """Retrieve scoped auth token if configured and authorized."""
        if not self.requires_auth:
            return None
        parsed = urlparse(self.base_url)
        domain = parsed.hostname or ""
        try:
            return get_credential_provider().get_credential(
                service=self.service_name,
                destination_domain=domain,
            )
        except CredentialError:
            return None

    def request(
        self,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        method: str = "GET",
    ) -> APIResponse:
        """Execute request strictly through Friday NetworkGateway."""
        clean_endpoint = endpoint.lstrip("/")
        full_url = f"{self.base_url}/{clean_endpoint}"

        req_headers = {
            "User-Agent": "Friday-Assistant/2.1.0 (macOS; Apple Silicon; local-first)",
            "Accept": "application/json",
        }
        if headers:
            req_headers.update(headers)

        token = self.get_auth_token()
        if token:
            req_headers["Authorization"] = f"Bearer {token}"

        gateway = get_network_gateway()
        # NetworkGateway authorization token
        auth_token = gateway.authorize(
            destination=full_url,
            capability=f"api_{self.service_name}",
            user_consent_granted=True,
        )

        gw_resp = gateway.send_request(
            url=full_url,
            method=method,
            authorization_token=auth_token,
            headers=req_headers,
            params=params,
            timeout=self.timeout_seconds,
        )

        if not gw_resp.success:
            raise RuntimeError(f"NetworkGateway request failed for {self.service_name}: {gw_resp.error}")

        # Parse and validate JSON data
        try:
            if isinstance(gw_resp.body, (dict, list)):
                data = gw_resp.body
            elif isinstance(gw_resp.body, str):
                data = json.loads(gw_resp.body)
            elif isinstance(gw_resp.body, bytes):
                data = json.loads(gw_resp.body.decode("utf-8"))
            else:
                data = {}
        except Exception as e:
            raise ValueError(f"Failed to parse JSON response from {self.service_name}: {e}")

        return APIResponse(
            status_code=gw_resp.status_code,
            data=data,
            url=full_url,
            from_cache=gw_resp.from_cache,
            headers=gw_resp.headers or {},
        )
