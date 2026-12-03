import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from friday.network.realtime import RealTimeInfoEngine
from friday.plugins.builtin.weather_plugin import WeatherPlugin


@pytest.mark.parametrize(("city", "latitude", "longitude"), [
    ("Chandigarh", "30.7333", "76.7794"),
    ("Panchkula", "30.6942", "76.8606"),
])
def test_weather_plugin_surfaces_the_requested_city(city, latitude, longitude):
    gateway = Mock()
    gateway.execute.return_value = SimpleNamespace(
        untrusted_data=SimpleNamespace(content=json.dumps({
            "current_weather": {"temperature": 22, "windspeed": 4, "weathercode": 0},
        })),
    )
    plugin = WeatherPlugin()
    plugin._engine = RealTimeInfoEngine(gateway)
    result = plugin.execute("current_weather", city=city)
    assert result.success
    assert result.data["summary"].startswith(f"{city}: 22.0°C")
    request = gateway.execute.call_args.args[0]
    assert f"latitude={latitude}&longitude={longitude}" in request.url


def test_unresolved_weather_location_never_sends_delhi_coordinates():
    gateway = Mock()
    with pytest.raises(ValueError, match="resolve"):
        RealTimeInfoEngine(gateway).get_weather("Unknown Fixture City")
    gateway.execute.assert_not_called()


def test_missing_weather_payload_is_not_clear_and_zero_degrees():
    gateway = Mock()
    gateway.execute.return_value = SimpleNamespace(untrusted_data=SimpleNamespace(content="{}"))
    with pytest.raises(ValueError, match="current weather"):
        RealTimeInfoEngine(gateway).get_weather("Delhi")
