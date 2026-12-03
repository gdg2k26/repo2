"""Examples of tools that are discovered automatically from this module."""

from __future__ import annotations

import random

from langchain_core.tools import tool


# Add one function decorated with @tool for each capability your agent needs.
# The runtime loader scans this module, so there is no separate tools list.


@tool
def reverse_text(text: str) -> str:
	"""Reverse the supplied text and return the characters in reverse order."""
	return text[::-1]


@tool
def roll_dice(sides: int) -> str:
	"""Roll one dice with the requested number of sides and return the result."""
	if sides < 2:
		return "A dice must have at least two sides."
	return str(random.randint(1, sides))


# Rules: clear docstring, type hints, return a string, keep it fast,
# never return secrets.
