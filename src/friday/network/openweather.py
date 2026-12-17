"""OpenWeather fallback adapter (behind Open-Meteo) with URL secret redaction."""

from __future__ import annotations

import os
from typing import Any

import requests

from friday.core.provider_inventory import classify_env_value


class OpenWeatherAdapter:
    """Bounded fallback weather adapter for api.openweathermap.org/data/2.5/weather."""

    name = "OpenWeather"

    def __init__(self, api_key: str | None = None, session: Any = None) -> None:
        self._api_key = api_key if api_key is not None else os.environ.get("WEATHER_API_KEY")
        self._session = session or requests

    @property
    def configured(self) -> bool:
        return classify_env_value(self._api_key) == "present"

    def fetch_current(
        self,
        latitude: float,
        longitude: float,
        timeout_seconds: float = 3.0,
    ) -> dict[str, Any]:
        if not self.configured:
            return {"ok": False, "error": "missing_credentials"}
        url = "https://api.openweathermap.org/data/2.5/weather"
        params = {"lat": latitude, "lon": longitude, "appid": self._api_key, "units": "metric"}
        try:
            resp = self._session.get(url, params=params, timeout=timeout_seconds, allow_redirects=False)
        except requests.Timeout:
            return {"ok": False, "error": "timeout"}
        except requests.RequestException:
            return {"ok": False, "error": "connection_error"}
        if resp.status_code in (401, 403):
            return {"ok": False, "error": "authentication_failed"}
        if resp.status_code == 429:
            return {"ok": False, "error": "rate_limited"}
        if resp.status_code != 200:
            return {"ok": False, "error": f"http_{resp.status_code}"}
        try:
            data = resp.json()
            main = data["main"]
            temp_c = float(main["temp"])
            humidity = int(main["humidity"])
        except (ValueError, KeyError, TypeError):
            return {"ok": False, "error": "invalid_response"}
        if not (0 <= humidity <= 100):
            return {"ok": False, "error": "invalid_humidity"}
        return {
            "ok": True,
            "provider": self.name,
            "timestamp": data.get("dt"),
            "temperature_c": temp_c,
            "humidity_percent": humidity,
            "source_url": f"https://api.openweathermap.org/data/2.5/weather?lat={latitude}&lon={longitude}",
        }
