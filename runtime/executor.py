"""Translate LangChain agent streams into the UI's small event contract."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict, deque
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from typing import Any, cast
from uuid import uuid4

from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool, ToolException

from runtime.events import (
	DoneEvent,
	ErrorEvent,
	Event,
	TokenEvent,
	TokenUsageEvent,
	ToolEndEvent,
	ToolStartEvent,
)


def protect_tool(tool: BaseTool, timeout_seconds: float = 30.0) -> BaseTool:
	"""Make a normal @tool return errors to the agent and enforce a timeout.

	The async wrapper is used by LangChain's async agent runner. A sync wrapper
	keeps the same protection if the tool is invoked directly in synchronous
	code. The original argument schema and description are left unchanged.
	"""
	original_function = getattr(tool, "func", None)
	original_coroutine = getattr(tool, "coroutine", None)
	if not callable(original_function) and not callable(original_coroutine):
		# Provider tools such as TavilySearch implement BaseTool directly and do
		# not expose LangChain's function-backed fields. Leave those tools intact.
		return tool

	def as_tool_error(error: Exception) -> ToolException:
		"""Keep tool failures concise so the model can decide what to do next."""
		message = str(error) or type(error).__name__
		return ToolException(message)

	if callable(original_function):
		def safe_function(*args: Any, **kwargs: Any) -> Any:
			"""Run sync tools with a deadline for direct synchronous callers."""
			pool = ThreadPoolExecutor(max_workers=1)
			future = pool.submit(original_function, *args, **kwargs)
			try:
				return future.result(timeout=timeout_seconds)
			except TimeoutError as error:
				future.cancel()
				raise ToolException("tool timed out") from error
			except Exception as error:
				raise as_tool_error(error) from error
			finally:
				pool.shutdown(wait=False, cancel_futures=True)

		tool.func = safe_function  # type: ignore[attr-defined]

	async def safe_coroutine(*args: Any, **kwargs: Any) -> Any:
		"""Await async tools or run sync tools without blocking the agent loop."""
		try:
			if callable(original_coroutine):
				async_function = cast(Callable[..., Awaitable[Any]], original_coroutine)
				return await asyncio.wait_for(
					async_function(*args, **kwargs), timeout=timeout_seconds
				)
			if callable(original_function):
				return await asyncio.wait_for(
					asyncio.to_thread(original_function, *args, **kwargs),
					timeout=timeout_seconds,
				)
			raise ToolException("This tool cannot be called asynchronously.")
		except TimeoutError as error:
			raise ToolException("tool timed out") from error
		except ToolException:
			raise
		except Exception as error:
			raise as_tool_error(error) from error

	tool.coroutine = safe_coroutine  # type: ignore[attr-defined]
	tool.handle_tool_error = True
	return tool


def _text_from_content(content: Any) -> str:
	"""Return visible text from string or multimodal message content."""
	if isinstance(content, str):
		return content
	if isinstance(content, list):
		parts: list[str] = []
		for block in content:
			if isinstance(block, str):
				parts.append(block)
			elif isinstance(block, Mapping) and isinstance(block.get("text"), str):
				parts.append(block["text"])
		return "".join(parts)
	return ""


def _ai_messages(value: Any) -> Iterator[AIMessage]:
	"""Find AI messages in the common shapes used by LangChain callbacks."""
	if isinstance(value, AIMessage):
		yield value
	elif isinstance(value, Mapping):
		for child in value.values():
			yield from _ai_messages(child)
	elif isinstance(value, (list, tuple)):
		for child in value:
			yield from _ai_messages(child)
	else:
		message = getattr(value, "message", None)
		if message is not None:
			yield from _ai_messages(message)
		generations = getattr(value, "generations", None)
		if generations is not None:
			yield from _ai_messages(generations)


def _tool_args(value: Any) -> dict[str, Any]:
	"""Normalize a tool's input to a dictionary for the event contract."""
	if isinstance(value, Mapping):
		return dict(value)
	if isinstance(value, str):
		try:
			parsed = json.loads(value)
		except json.JSONDecodeError:
			return {"input": value}
		return dict(parsed) if isinstance(parsed, Mapping) else {"input": parsed}
	return {"input": value} if value is not None else {}


def _tool_key(name: str, args: Mapping[str, Any]) -> tuple[str, str]:
	"""Build a stable key so tool-start callbacks match requested calls."""
	return name, json.dumps(args, sort_keys=True, default=str)


def _read_usage(message: AIMessage) -> TokenUsageEvent | None:
	"""Convert a model message's reported usage to the UI event."""
	usage = message.usage_metadata
	if not isinstance(usage, Mapping):
		return None
	input_tokens = usage.get("input_tokens")
	output_tokens = usage.get("output_tokens")
	if not isinstance(input_tokens, int) or not isinstance(output_tokens, int):
		return None
	return TokenUsageEvent(input_tokens=input_tokens, output_tokens=output_tokens)


def _display_output(value: Any) -> str:
	"""Turn tool output into short, readable text for the UI."""
	if hasattr(value, "content"):
		value = value.content
	if isinstance(value, str):
		return value
	return str(value)


async def run_agent(
	agent: Any,
	message: str,
	thread_id: str,
) -> AsyncIterator[Event]:
	"""Run one turn with only the new message and this session's thread ID."""
	# Model tool calls are emitted when a complete AI message arrives. These
	# queues connect each call ID to the later tool callback and result.
	pending_calls: dict[tuple[str, str], deque[str]] = defaultdict(deque)
	open_calls: dict[str, tuple[str, dict[str, Any]]] = {}
	tool_runs: dict[str, str] = {}
	streamed_by_run: dict[str, list[str]] = defaultdict(list)
	final_text = ""
	try:
		async for event in agent.astream_events(
			{"messages": [("human", message)]},
			config={"configurable": {"thread_id": thread_id}},
			version="v2",
		):
			event_name = event.get("event", "")
			run_id = str(event.get("run_id", ""))
			data = event.get("data", {})

			if event_name == "on_chat_model_stream":
				chunk = data.get("chunk")
				text = _text_from_content(getattr(chunk, "content", ""))
				if text:
					streamed_by_run[run_id].append(text)
					yield TokenEvent(text=text)

			elif event_name == "on_chat_model_end":
				for ai_message in _ai_messages(data.get("output")):
					usage_event = _read_usage(ai_message)
					if usage_event is not None:
						yield usage_event

					for tool_call in ai_message.tool_calls:
						name = str(tool_call.get("name", "unknown tool"))
						args = _tool_args(tool_call.get("args", {}))
						call_id = str(tool_call.get("id") or uuid4().hex)
						pending_calls[_tool_key(name, args)].append(call_id)
						open_calls[call_id] = (name, args)
						yield ToolStartEvent(call_id=call_id, name=name, args=args)

					# The last model response without a tool request is the final turn.
					if not ai_message.tool_calls:
						final_text = "".join(streamed_by_run.get(run_id, []))
						if not final_text:
							final_text = _text_from_content(ai_message.content)

			elif event_name == "on_tool_start":
				name = str(event.get("name", "unknown tool"))
				args = _tool_args(data.get("input"))
				matches = pending_calls[_tool_key(name, args)]
				call_id = matches.popleft() if matches else (run_id or uuid4().hex)
				if call_id not in open_calls:
					open_calls[call_id] = (name, args)
					yield ToolStartEvent(call_id=call_id, name=name, args=args)
				if run_id:
					tool_runs[run_id] = call_id

			elif event_name == "on_tool_end":
				call_id = tool_runs.pop(run_id, run_id)
				name, _ = open_calls.pop(
					call_id, (str(event.get("name", "unknown tool")), {})
				)
				output = data.get("output", "")
				yield ToolEndEvent(
					call_id=call_id,
					name=name,
					output=_display_output(output),
					ok=getattr(output, "status", "success") != "error",
				)

			elif event_name == "on_tool_error":
				call_id = tool_runs.pop(run_id, run_id or uuid4().hex)
				name, _ = open_calls.pop(
					call_id, (str(event.get("name", "unknown tool")), {})
				)
				yield ToolEndEvent(
					call_id=call_id,
					name=name,
					output=str(data.get("error", "Tool failed")),
					ok=False,
				)

		# A stream ending normally means the agent reached its final answer.
		if not final_text and streamed_by_run:
			final_text = "".join(next(reversed(streamed_by_run.values())))
		for call_id, (name, _) in list(open_calls.items()):
			yield ToolEndEvent(
				call_id=call_id,
				name=name,
				output="Tool returned without a result",
				ok=False,
			)
		open_calls.clear()
		yield DoneEvent(final_text=final_text)
	except Exception as error:
		# Close any visible tool rows before reporting a model/agent failure.
		error_text = str(error) or type(error).__name__
		for call_id, (name, _) in list(open_calls.items()):
			yield ToolEndEvent(call_id=call_id, name=name, output=error_text, ok=False)
		open_calls.clear()
		yield ErrorEvent(message=error_text)


__all__ = ["protect_tool", "run_agent"]
