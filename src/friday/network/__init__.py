"""Centralized Network Foundation & Online Permission Gateway for Friday (Milestone 8.1)."""

from friday.network.credentials import CredentialProvider, get_credential_provider
from friday.network.gateway import (
    NetworkAuthorization,
    NetworkError,
    NetworkErrorCode,
    NetworkGateway,
    NetworkRequest,
    NetworkResponse,
    UntrustedExternalData,
    get_network_gateway,
)
from friday.network.news import (
    get_news,
    get_news_by_category,
    get_news_for_country,
    get_news_via_tavily,
)

__all__ = [
    "CredentialProvider",
    "NetworkAuthorization",
    "NetworkError",
    "NetworkErrorCode",
    "NetworkGateway",
    "NetworkRequest",
    "NetworkResponse",
    "UntrustedExternalData",
    "get_credential_provider",
    "get_network_gateway",
    "get_news",
    "get_news_by_category",
    "get_news_for_country",
    "get_news_via_tavily",
]
