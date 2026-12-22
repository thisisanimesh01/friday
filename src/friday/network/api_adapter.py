"""External API Integration & Adapter Layer for Friday Plugins (M3).

All external plugin API requests are routed strictly through the NetworkGateway,
which enforces HTTPS-only, destination allowlisting, SSRF/private-IP protection,
offline/private-mode denial, outbound payload privacy/redaction, and single-use
authorization grants. Credential lookup remains scoped to the service and its
destination domain.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from friday.logger import get_logger
from friday.network.credentials import CredentialError, get_credential_provider
from friday.network.gateway import (
    NetworkGateway,
    NetworkRequest,
    get_network_gateway,
)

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
        *,
        consent_verified: bool = False,
    ) -> APIResponse:
        """Execute request strictly through Friday NetworkGateway.

        Raises unless explicit consent is verified and the gateway authorizes
        the destination, capability, and payload.
        """
        if not consent_verified:
            raise RuntimeError(
                f"External API request to {self.service_name} requires explicit user consent."
            )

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

        gateway: NetworkGateway = get_network_gateway()
        request = NetworkRequest(
            url=full_url,
            method=method.upper(),
            params=dict(params or {}),
            headers=dict(req_headers),
            body=None,
            capability=f"api_{self.service_name}",
            timeout_seconds=self.timeout_seconds,
        )

        # Mint a single-use grant bound to this exact request scope, then
        # execute through the gateway (destination, offline, SSRF, payload and
        # replay checks are enforced inside execute).
        grant = gateway.authorize_request(request)
        gw_resp = gateway.execute(request, authorization=grant)

        body = gw_resp.untrusted_data.content
        try:
            if isinstance(body, (dict, list)):
                data = body
            elif isinstance(body, str):
                data = json.loads(body)
            elif isinstance(body, bytes):
                data = json.loads(body.decode("utf-8"))
            else:
                data = {}
        except Exception as exc:
            raise ValueError(f"Failed to parse JSON response from {self.service_name}: {exc}") from exc

        return APIResponse(
            status_code=gw_resp.status_code,
            data=data,
            url=gw_resp.url,
            from_cache=gw_resp.dry_run,
            headers=gw_resp.headers,
        )
