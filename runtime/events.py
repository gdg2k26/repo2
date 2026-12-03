"""The deliberately small event contract shared by runtimes and the UI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypeAlias


@dataclass(frozen=True, slots=True)
class TokenEvent:
	text: str


@dataclass(frozen=True, slots=True)
class ToolStartEvent:
	call_id: str
	name: str
	args: dict[str, object]


@dataclass(frozen=True, slots=True)
class ToolEndEvent:
	call_id: str
	name: str
	output: str
	ok: bool


@dataclass(frozen=True, slots=True)
class DoneEvent:
	final_text: str


@dataclass(frozen=True, slots=True)
class ErrorEvent:
	message: str


@dataclass(frozen=True, slots=True)
class TokenUsageEvent:
	"""Token counts reported by one completed model response."""

	input_tokens: int
	output_tokens: int


Event: TypeAlias = (
	TokenEvent
	| ToolStartEvent
	| ToolEndEvent
	| TokenUsageEvent
	| DoneEvent
	| ErrorEvent
)


__all__ = [
	"TokenEvent",
	"ToolStartEvent",
	"ToolEndEvent",
	"TokenUsageEvent",
	"DoneEvent",
	"ErrorEvent",
	"Event",
]
