"""The weather, from Open-Meteo (open-meteo.com, CC BY 4.0). It needs no account, and learns nothing but a place."""

import json
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import urlencode

from nexus.domain.language.text import plain
from nexus.infrastructure.web import Web, WebError

_PLACES = "https://geocoding-api.open-meteo.com/v1/search?"
_FORECAST = "https://api.open-meteo.com/v1/forecast?"
_DAILY = "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max"

# The codes of the World Meteorological Organization, in the words people use for them.
_SKY = {
    **dict.fromkeys((0, 1), "clear"),
    2: "partly",
    3: "cloudy",
    **dict.fromkeys((45, 48), "fog"),
    **dict.fromkeys((51, 53, 55, 56, 57), "drizzle"),
    **dict.fromkeys((61, 63, 66), "rain"),
    **dict.fromkeys((65, 67), "heavy_rain"),
    **dict.fromkeys((71, 73, 75, 77, 85, 86), "snow"),
    **dict.fromkeys((80, 81), "showers"),
    82: "heavy_rain",
    **dict.fromkeys((95, 96, 97, 99), "storm"),
}


@dataclass(frozen=True, slots=True)
class Place:
    name: str
    country: str
    latitude: float
    longitude: float


@dataclass(frozen=True, slots=True)
class Now:
    degrees: int
    feels: int
    sky: str


@dataclass(frozen=True, slots=True)
class Forecast:
    day: date
    sky: str
    low: int
    high: int
    # The chance of rain in percent, where it is known.
    rain: int | None
    wind: int


@dataclass(frozen=True, slots=True)
class Report:
    place: str
    now: Now
    # Today, and the six days after it.
    days: tuple[Forecast, ...]


class Weather:
    def __init__(self, web: Web) -> None:
        self._web = web

    async def find(self, name: str, language: str = "en") -> Place | None:
        """The place that is meant by a name: the one with the most people in it."""
        asked = {"name": name.strip()[:80], "count": 10, "language": language, "format": "json"}
        found = [row for row in (await self._ask(_PLACES + urlencode(asked))).get("results") or [] if "latitude" in row]
        if not found:
            return None
        best = max(found, key=lambda row: row.get("population") or 0)
        return Place(
            plain(str(best["name"])), plain(str(best.get("country") or "")), best["latitude"], best["longitude"]
        )

    async def report(self, place: Place) -> Report:
        """The weather of now and of a week, in the time of that place."""
        asked = {
            "latitude": f"{place.latitude:.3f}",
            "longitude": f"{place.longitude:.3f}",
            "current": "temperature_2m,apparent_temperature,weather_code",
            "daily": _DAILY,
            "timezone": "auto",
            "forecast_days": 7,
        }
        found = await self._ask(_FORECAST + urlencode(asked))
        try:
            now, daily = found["current"], found["daily"]
            rows = zip(daily["time"], *(daily[name] for name in _DAILY.split(",")), strict=True)
            days = tuple(
                Forecast(
                    date.fromisoformat(day),
                    _SKY.get(code, "cloudy"),
                    round(low),
                    round(high),
                    None if rain is None else round(rain),
                    round(wind or 0),
                )
                for day, code, high, low, rain, wind in rows
                if high is not None and low is not None
            )
            degrees, feels = round(now["temperature_2m"]), round(now["apparent_temperature"])
            return Report(place.name, Now(degrees, feels, _SKY.get(now["weather_code"], "cloudy")), days)
        except (KeyError, TypeError, ValueError) as error:
            raise WebError("The weather service answered with something NEXUS cannot read.") from error

    async def _ask(self, url: str) -> dict[str, Any]:
        try:
            found = json.loads(await self._web.data(url))
        except ValueError as error:
            raise WebError("The weather service answered with something NEXUS cannot read.") from error
        return found if isinstance(found, dict) else {}
