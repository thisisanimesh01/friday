"""Real-Time Information Adapters for Friday (Milestone 8.3).

Provides public, free, keyless adapters for:
1. Weather: Open-Meteo API (https://api.open-meteo.com) with coordinates for major cities.
2. News: Tavily news/topic search adapter.
3. Academic Papers: Crossref API (https://api.crossref.org) and arXiv API (http://export.arxiv.org).
4. Public Market / Exchange Rates: Frankfurter API (https://api.frankfurter.app) for currency rates.

All requests pass through NetworkGateway with single-use cryptographic authorization.
"""

from __future__ import annotations

import datetime
import json
import re
import urllib.parse
from dataclasses import asdict, dataclass
from typing import Any

from friday.logger import get_logger
from friday.network.gateway import NetworkGateway, NetworkRequest, get_network_gateway

logger = get_logger("RealTimeInformation")

CITY_COORDINATES: dict[str, tuple[float, float, str]] = {
    "delhi": (28.6139, 77.2090, "Asia/Kolkata"),
    "new delhi": (28.6139, 77.2090, "Asia/Kolkata"),
    "chandigarh": (30.7333, 76.7794, "Asia/Kolkata"),
    "panchkula": (30.6942, 76.8606, "Asia/Kolkata"),
    "mumbai": (19.0760, 72.8777, "Asia/Kolkata"),
    "bengaluru": (12.9716, 77.5946, "Asia/Kolkata"),
    "bangalore": (12.9716, 77.5946, "Asia/Kolkata"),
    "kolkata": (22.5726, 88.3639, "Asia/Kolkata"),
    "chennai": (13.0827, 80.2707, "Asia/Kolkata"),
    "hyderabad": (17.3850, 78.4867, "Asia/Kolkata"),
    "london": (51.5074, -0.1278, "Europe/London"),
    "new york": (40.7128, -74.0060, "America/New_York"),
    "san francisco": (37.7749, -122.4194, "America/Los_Angeles"),
    "tokyo": (35.6762, 139.6503, "Asia/Tokyo"),
}


@dataclass(frozen=True)
class WeatherReport:
    city: str
    temperature_celsius: float
    windspeed_kmh: float
    weather_code: int
    condition: str
    timezone: str
    retrieval_timestamp: str
    source_url: str
    observation: str | None = None
    details: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AcademicPaper:
    title: str
    authors: list[str]
    published_date: str | None
    doi_or_url: str
    abstract: str
    source: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ExchangeRateReport:
    base_currency: str
    target_currency: str
    rate: float
    date: str
    source_url: str
    decimal_rate: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def weather_endpoint(city: str, detail: str = "current") -> str:
    lat, lon, tz = CITY_COORDINATES[city]
    url = f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&timezone={urllib.parse.quote(tz)}"
    if detail == "forecast":
        return url + "&daily=temperature_2m_min,temperature_2m_max,precipitation_probability_max&forecast_days=1"
    if detail == "humidity":
        return url + "&current=relative_humidity_2m"
    if detail != "current":
        raise ValueError("Unsupported weather detail.")
    return f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current_weather=true&timezone={urllib.parse.quote(tz)}"


def rate_endpoint(base: str, target: str) -> str:
    return f"https://api.frankfurter.dev/v1/latest?from={base}&to={target}"


class RealTimeInfoEngine:
    """Public, keyless real-time data provider integrated with NetworkGateway."""

    def __init__(self, gateway: NetworkGateway | None = None) -> None:
        self.gateway = gateway or get_network_gateway()

    def get_weather(self, city: str, dry_run: bool = False, detail: str = "current") -> WeatherReport:
        norm_city = " ".join(city.strip().casefold().split())
        if norm_city not in CITY_COORDINATES:
            raise ValueError(f"Couldn't resolve weather location {city!r}. Specify a supported city.")
        tz = CITY_COORDINATES[norm_city][2]
        url = weather_endpoint(norm_city, detail)
        req = NetworkRequest(url=url, capability="weather", method="GET", dry_run=dry_run)

        now_str = datetime.datetime.now(datetime.timezone.utc).isoformat()
        if dry_run:
            self.gateway.execute(req)
            return WeatherReport(
                city=city,
                temperature_celsius=0.0,
                windspeed_kmh=0.0,
                weather_code=0,
                condition="[DRY_RUN]",
                timezone=tz,
                retrieval_timestamp=now_str,
                source_url=url,
            )

        auth = self.gateway.authorize_request(req)
        resp = self.gateway.execute(req, authorization=auth)

        data = json.loads(resp.untrusted_data.content)
        if detail != "current":
            details = data.get("daily" if detail == "forecast" else "current")
            units = data.get("daily_units" if detail == "forecast" else "current_units")
            if not isinstance(details, dict) or not isinstance(units, dict) or data.get("timezone") != tz:
                raise ValueError("Invalid weather response.")
            return WeatherReport(city.title(), 0, 0, 0, "", tz, now_str, url,
                                 details={"values": details, "units": units})
        current = data.get("current_weather")
        if not isinstance(current, dict) or not {"weathercode", "temperature", "windspeed"} <= current.keys():
            raise ValueError("The provider did not return current weather observations.")
        code = current["weathercode"]
        temp = current["temperature"]
        wind = current["windspeed"]

        if type(temp) not in (int, float) or type(code) is not int or type(wind) not in (int, float):
            raise ValueError("Invalid observation")
        conditions_map = {
            0: "Clear sky",
            1: "Mainly clear",
            2: "Partly cloudy",
            3: "Overcast",
            45: "Fog",
            51: "Light drizzle",
            61: "Slight rain",
            71: "Slight snow",
            95: "Thunderstorm",
        }
        condition_str = conditions_map.get(code, f"Weather condition code {code}")

        return WeatherReport(
            city=city.title(),
            temperature_celsius=float(temp),
            windspeed_kmh=float(wind),
            weather_code=int(code),
            condition=condition_str,
            observation=current.get("time"),
            timezone=tz,
            retrieval_timestamp=now_str,
            source_url=url,
        )

    def get_news(self, topic: str, limit: int = 5, dry_run: bool = False) -> list[AcademicPaper]:
        """Fetch news articles using Tavily news search query."""
        from friday.network.search import get_web_search_engine
        engine = get_web_search_engine()
        res = engine.search(query=f"news {topic}", limit=limit, dry_run=dry_run)
        articles: list[AcademicPaper] = []
        for r in res.results:
            articles.append(
                AcademicPaper(
                    title=r.title,
                    authors=[r.source_domain],
                    published_date=r.publication_date,
                    doi_or_url=r.url,
                    abstract=r.snippet,
                    source=f"News ({r.source_domain})",
                )
            )
        return articles

    def find_papers(self, query: str, limit: int = 5, dry_run: bool = False) -> list[AcademicPaper]:
        q_enc = urllib.parse.quote_plus(query.strip())
        url = (
            f"https://api.crossref.org/works?query={q_enc}&rows={limit}"
            "&filter=type:journal-article,type:proceedings-article,type:posted-content"
            "&select=title,author,URL,DOI,published-print,published-online,type"
        )
        req = NetworkRequest(url=url, capability="papers", method="GET", dry_run=dry_run)

        if dry_run:
            self.gateway.execute(req)
            return [
                AcademicPaper(
                    title="[DRY_RUN Paper]",
                    authors=["Author A"],
                    published_date="2026",
                    doi_or_url=url,
                    abstract="[DRY_RUN]",
                    source="Crossref",
                )
            ]

        auth = self.gateway.authorize_request(req)
        resp = self.gateway.execute(req, authorization=auth)

        data = json.loads(resp.untrusted_data.content)
        items = data.get("message", {}).get("items", [])
        papers: list[AcademicPaper] = []
        for it in items:
            if it.get("type") in {"component", "dataset", "peer-review"}:
                continue
            title_list = it.get("title", [])
            title = title_list[0] if title_list else "Untitled Publication"
            if re.match(r"^(?:figure|table|supplementary)\s+\d+\b", title.strip(), re.I):
                continue
            authors_data = it.get("author", [])
            authors = [f"{a.get('given', '')} {a.get('family', '')}".strip() for a in authors_data if a.get("family")]
            doi = it.get("URL") or f"https://doi.org/{it.get('DOI', '')}"
            pub = it.get("published-print", {}) or it.get("published-online", {})
            date_parts = pub.get("date-parts", [[]])[0]
            date_str = "-".join(str(p) for p in date_parts) if date_parts else None

            papers.append(
                AcademicPaper(
                    title=title,
                    authors=authors[:4],
                    published_date=date_str,
                    doi_or_url=doi,
                    abstract=it.get("container-title", [""])[0] if it.get("container-title") else "",
                    source="Crossref",
                )
            )

        # Exact-title ranking: prioritize papers whose title exactly matches or begins with query
        q_norm = query.strip().lower()
        def _rank_key(paper: AcademicPaper) -> tuple[int, int]:
            t_norm = paper.title.strip().lower()
            if t_norm == q_norm:
                return (0, 0)
            if t_norm.startswith(q_norm):
                return (1, 0)
            if q_norm in t_norm:
                return (2, 0)
            return (3, 0)

        papers.sort(key=_rank_key)
        return papers[:limit]

    def get_exchange_rate(self, base: str = "USD", target: str = "INR", dry_run: bool = False) -> ExchangeRateReport:
        b = base.upper().strip()
        t = target.upper().strip()
        url = rate_endpoint(b, t)
        req = NetworkRequest(url=url, capability="market", method="GET", dry_run=dry_run)

        if dry_run:
            self.gateway.execute(req)
            return ExchangeRateReport(
                base_currency=b,
                target_currency=t,
                rate=1.0,
                date="2026-11-28",
                source_url=url,
            )

        auth = self.gateway.authorize_request(req)
        resp = self.gateway.execute(req, authorization=auth)

        from decimal import Decimal

        data = json.loads(resp.untrusted_data.content, parse_float=Decimal)
        if data.get("base") != b or type(data.get("rates", {}).get(t)) not in (int, Decimal):
            raise ValueError("Unexpected currency pair")
        exact = Decimal(data["rates"][t])
        if not exact.is_finite() or not -18 <= exact.as_tuple().exponent <= 12 or len(exact.as_tuple().digits) > 24:
            raise ValueError("Invalid reference rate")
        rate = float(exact)
        date_str = str(data.get("date", ""))

        return ExchangeRateReport(
            base_currency=b,
            target_currency=t,
            rate=rate,
            date=date_str,
            decimal_rate=format(exact, "f"),
            source_url=url,
        )


_default_realtime_engine = RealTimeInfoEngine()


def get_realtime_engine() -> RealTimeInfoEngine:
    return _default_realtime_engine
