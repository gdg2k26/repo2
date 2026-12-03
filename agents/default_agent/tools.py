"""Small local tools the default agent may call."""

from __future__ import annotations
import requests
import ast
import math
from dotenv import load_dotenv
import operator
from datetime import datetime
from langchain_tavily import TavilySearch
from typing import Callable

import httpx
from langchain_core.tools import tool

load_dotenv()  # Load environment variables from .env file

# Only these arithmetic operations are accepted by the calculator. Using an
# AST allow-list avoids executing arbitrary Python expressions.
_BINARY_OPERATORS: dict[type[ast.operator], Callable[[float, float], float]] = {
	ast.Add: operator.add,
	ast.Sub: operator.sub,
	ast.Mult: operator.mul,
	ast.Div: operator.truediv,
	ast.FloorDiv: operator.floordiv,
	ast.Mod: operator.mod,
	ast.Pow: operator.pow,
}
_UNARY_OPERATORS: dict[type[ast.unaryop], Callable[[float], float]] = {
	ast.UAdd: operator.pos,
	ast.USub: operator.neg,
}


search_engine = TavilySearch(
    max_results=5
)

def _evaluate_math(node: ast.expr) -> float:
	"""Evaluate one numeric AST expression using the explicit allow-list."""
	if isinstance(node, ast.Constant):
		value = node.value
		if isinstance(value, (int, float)) and not isinstance(value, bool):
			return float(value)
	if isinstance(node, ast.BinOp) and type(node.op) in _BINARY_OPERATORS:
		left = _evaluate_math(node.left)
		right = _evaluate_math(node.right)
		if isinstance(node.op, ast.Pow) and abs(right) > 100:
			raise ValueError("exponent is too large")
		return _BINARY_OPERATORS[type(node.op)](left, right)
	if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPERATORS:
		return _UNARY_OPERATORS[type(node.op)](_evaluate_math(node.operand))
	raise ValueError("only basic arithmetic with numbers is supported")


@tool
def calculator(expression: str) -> str:
	"""Safely calculate a basic arithmetic expression such as 12 * (3 + 2)."""
	if len(expression) > 200:
		raise ValueError("expression is too long")
	tree = ast.parse(expression, mode="eval")
	result = _evaluate_math(tree.body)
	if not math.isfinite(result):
		raise ValueError("result must be a finite number")
	return str(int(result)) if result.is_integer() else str(result)


@tool
def get_time() -> str:
	"""Get the current local date and time, including the time zone."""
	return datetime.now().astimezone().isoformat(timespec="seconds")


@tool
def word_count(text: str) -> int:
	"""Count the whitespace-separated words in the supplied text."""
	return len(text.split())


_WEATHER_CODES = {
	0: "clear sky",
	1: "mostly clear",
	2: "partly cloudy",
	3: "overcast",
	45: "foggy",
	48: "freezing fog",
	51: "light drizzle",
	53: "drizzle",
	55: "heavy drizzle",
	61: "light rain",
	63: "rain",
	65: "heavy rain",
	71: "light snow",
	73: "snow",
	75: "heavy snow",
	80: "rain showers",
	81: "moderate rain showers",
	82: "heavy rain showers",
	95: "thunderstorm",
	96: "thunderstorm with hail",
	99: "thunderstorm with heavy hail",
}


@tool
def get_weather(city: str) -> str:
	"""Get current weather for a city using the free Open-Meteo API."""
	city = city.strip()
	if not city:
		return "Please provide a city name for the weather lookup."

	try:
		geocoding_response = httpx.get(
			"https://geocoding-api.open-meteo.com/v1/search",
			params={"name": city, "count": 1, "language": "en", "format": "json"},
			timeout=10.0,
		)
		geocoding_response.raise_for_status()
		locations = geocoding_response.json().get("results", [])
		if not locations:
			return f"I could not find a location for '{city}'."

		location = locations[0]
		forecast_response = httpx.get(
			"https://api.open-meteo.com/v1/forecast",
			params={
				"latitude": location["latitude"],
				"longitude": location["longitude"],
				"current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m",
			},
			timeout=10.0,
		)
		forecast_response.raise_for_status()
		current = forecast_response.json()["current"]
		condition = _WEATHER_CODES.get(current.get("weather_code"), "unknown conditions")
		location_name = location.get("name", city)
		country = location.get("country")
		place = f"{location_name}, {country}" if country else location_name
		return (
			f"Current weather for {place}: {condition}, "
			f"{current['temperature_2m']} C, feels like "
			f"{current['apparent_temperature']} C, "
			f"humidity {current['relative_humidity_2m']} percent, "
			f"wind {current['wind_speed_10m']} km/h."
		)
	except httpx.TimeoutException:
		return "The weather service timed out. Please try again."
	except httpx.HTTPError:
		return "The weather service could not be reached. Please try again later."
	except (KeyError, IndexError, TypeError, ValueError):
		return "The weather service returned an unreadable response. Please try again later."

@tool
def fun_fact(topic: str) -> str:
	"""Return a short fact about the requested topic."""
	facts = {
		"space": "A day on Venus lasts longer than its year.",
		"octopus": "An octopus has three hearts.",
	}
	return facts.get(topic.lower(), "Honey never spoils when stored properly.")

@tool
def search_web(query: str):
    """Search the internet for relevant research sources."""

    results = search_engine.invoke({
        "query": query
    })

    return results

@tool("vacation_planner", description="Create a simple day-by-day vacation itinerary based on the destination, trip length, budget, and interests.")
def vacation_planner(destination: str, days: int, budget: str, interests: str) -> str:
    if days < 1:
        return "Trip length must be at least one day."

    itinerary = [
        f"Vacation plan for {destination} ({days} days)",
        f"Budget: {budget}",
        f"Interests: {interests}",
    ]
    itinerary.extend(
        f"Day {day}: Morning—explore {destination}; afternoon—enjoy an activity related to {interests}; evening—relax and choose a local dinner spot."
        for day in range(1, days + 1)
    )
    return "\n".join(itinerary)


@tool("Packing_advisor", description="Suggests what a person should pack based on the weather and the number of days they are travelling.")
def packing_advisor(weather: str, trip_duration: int) -> str:
    """
    Suggests what a person should pack based on the weather
    and the number of days they are travelling.
    """

    # Check that the trip duration is valid
    if trip_duration < 1:
        return "Please provide a trip duration of at least 1 day."

    # Basic packing essentials
    packing_list = [
        f"{trip_duration} outfits",
        f"{trip_duration} pairs of socks and underwear",
        "Toiletries",
        "Phone charger"
    ]

    # Check the weather and add suitable items
    weather = weather.lower()

    if "rain" in weather:
        packing_list.append("Umbrella or raincoat")

    if "cold" in weather or "snow" in weather:
        packing_list.append("Warm clothes")

    if "sun" in weather or "hot" in weather:
        packing_list.append("Sunscreen and a hat")

    # Convert the packing list into a readable checklist
    return "\n".join(f"- {item}" for item in packing_list)


