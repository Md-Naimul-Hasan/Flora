import math
import re
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.plugins.base import BasePlugin, PluginError, PluginResult

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
CITY_PATTERN = re.compile(r"^[\w\s,.'-]{1,80}$")

WMO_CODES: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    71: "Slight snow",
    73: "Moderate snow",
    75: "Heavy snow",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


class WeatherInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    city: str = Field(min_length=1, max_length=80)
    unit: Literal["celsius", "fahrenheit"] = "celsius"


class WeatherPlugin(BasePlugin):
    name = "weather"
    description = "Fetch current public weather conditions for a city via Open-Meteo."
    input_model = WeatherInput
    uses_network = True

    def __init__(
        self,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._timeout = timeout_seconds
        self._transport = transport

    async def run(self, params: BaseModel) -> PluginResult:
        assert isinstance(params, WeatherInput)
        city = re.sub(r"\s+", " ", params.city).strip()
        if not city or not CITY_PATTERN.match(city):
            raise PluginError("Invalid city name.", status_code=400)

        try:
            async with httpx.AsyncClient(
                timeout=self._timeout,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                geo_resp = await client.get(
                    GEOCODING_URL,
                    params={"name": city, "count": 1, "language": "en", "format": "json"},
                )
                if geo_resp.status_code >= 400:
                    raise PluginError("Weather geocoding service failed.", status_code=502)
                geo_data = geo_resp.json()
                results = geo_data.get("results") or []
                if not results:
                    raise PluginError(f"City not found: {city}", status_code=404)

                place = results[0]
                lat = float(place["latitude"])
                lon = float(place["longitude"])
                if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
                    raise PluginError("Geocoding returned invalid coordinates.", status_code=502)

                place_name = str(place.get("name", city)).strip()
                country = str(place.get("country", "")).strip()
                location = f"{place_name}, {country}" if country else place_name

                fc_resp = await client.get(
                    FORECAST_URL,
                    params={
                        "latitude": lat,
                        "longitude": lon,
                        "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
                        "temperature_unit": params.unit,
                        "timezone": "auto",
                    },
                )
                if fc_resp.status_code >= 400:
                    raise PluginError("Weather forecast service failed.", status_code=502)
                fc_data = fc_resp.json()
        except PluginError:
            raise
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            raise PluginError("Unable to retrieve weather right now.", status_code=502) from exc

        current = fc_data.get("current") or {}
        units = fc_data.get("current_units") or {}
        temp = current.get("temperature_2m")
        humidity = current.get("relative_humidity_2m")
        wind = current.get("wind_speed_10m")
        code = int(current.get("weather_code", -1))
        condition = WMO_CODES.get(code, "Unknown conditions")
        temp_unit = "F" if params.unit == "fahrenheit" else "C"
        wind_unit = str(units.get("wind_speed_10m", "km/h"))

        return PluginResult(
            summary=f"{location}: {condition}, {temp} {temp_unit}, humidity {humidity}%, wind {wind} {wind_unit}",
            data={
                "location": location,
                "latitude": lat,
                "longitude": lon,
                "temperature": temp,
                "temperature_unit": temp_unit,
                "humidity_percent": humidity,
                "wind_speed": wind,
                "wind_unit": wind_unit,
                "condition": condition,
                "weather_code": code,
            },
        )
