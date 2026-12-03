"""Tools Scout can use for lightweight research questions."""

from __future__ import annotations

import httpx
from langchain_core.tools import tool


@tool
def get_weather(city: str) -> str:
    """Look up current weather for a city using the free Open-Meteo API."""
    try:
        location_response = httpx.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1, "language": "en", "format": "json"},
            timeout=10.0,
        )
        location_response.raise_for_status()
        locations = location_response.json().get("results", [])
        if not locations:
            return f"No location found for {city}."

        location = locations[0]
        weather_response = httpx.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": location["latitude"],
                "longitude": location["longitude"],
                "current": "temperature_2m,weather_code",
            },
            timeout=10.0,
        )
        weather_response.raise_for_status()
        current = weather_response.json()["current"]
        return (
            f"{location.get('name', city)}: {current['temperature_2m']} C, "
            f"weather code {current['weather_code']}."
        )
    except httpx.TimeoutException:
        return "The weather service timed out. Please try again."
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        return "The weather service could not return a readable result."


@tool
def word_count(text: str) -> str:
    """Count the whitespace-separated words in the supplied text."""
    return str(len(text.split()))
