"""Right-hand session summary panel."""

from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Static

from interface.widgets import format_agent_identity


class SessionSidebar(Vertical):
	"""Agent identity and live usage details for the current conversation."""

	def __init__(self, **kwargs: Any) -> None:
		super().__init__(**kwargs)
		self._tool_counts: dict[str, int] = {}
		self._latest_call_ids: dict[str, str] = {}
		self._tool_rows: dict[str, tuple[Static, Static, Horizontal]] = {}

	def compose(self) -> ComposeResult:
		yield Static("Agent", classes="sidebar-section-title")
		yield Static("", id="sidebar-agent", classes="sidebar-agent-value")

		yield Static("Model", classes="sidebar-section-title")
		yield Static("", id="sidebar-model", classes="sidebar-value", markup=False)

		yield Static("Provider", classes="sidebar-section-title")
		yield Static("", id="sidebar-provider", classes="sidebar-value", markup=False)

		yield Static("Tokens", classes="sidebar-section-title")
		yield Static("n/a", id="token-total", classes="sidebar-value", markup=False)

		yield Static("Tools used", classes="sidebar-section-title")
		yield Static("", id="available-tools", classes="sidebar-muted", markup=False)
		with Vertical(id="used-tools"):
			yield Static("none yet", id="tools-none", classes="sidebar-muted", markup=False)

		yield Static("Tool calls", classes="sidebar-section-title")
		yield Static("0", id="tool-call-total", classes="sidebar-value", markup=False)

	def set_metadata(self, metadata: dict[str, str]) -> None:
		"""Display metadata chosen in code, never from an interface setting."""
		name = metadata.get("name", "not given").strip() or "not given"
		self.query_one("#sidebar-agent", Static).update(
			format_agent_identity(name, include_details=False)
		)
		model = metadata.get("model", "")
		provider = metadata.get("provider", "")
		model_widget = self.query_one("#sidebar-model", Static)
		provider_widget = self.query_one("#sidebar-provider", Static)
		model_widget.update(model)
		provider_widget.update(provider)
		model_widget.set_class(model == "no model provided", "sidebar-muted")
		provider_widget.set_class(provider == "no model provided", "sidebar-muted")

	def set_available_tools(self, tool_names: list[str]) -> None:
		"""Show which tools belong to the active agent before they are called."""
		text = ", ".join(tool_names) if tool_names else "No tools configured"
		self.query_one("#available-tools", Static).update(text)

	def update_tokens(self, total: int | None) -> None:
		"""Show a session total, or n/a if the provider reports no usage."""
		value = "n/a" if total is None else str(total)
		self.query_one("#token-total", Static).update(value)

	async def record_tool_call(self, call_id: str, name: str, total: int) -> None:
		"""Increment counts and mark this tool's newest call as running."""
		self._tool_counts[name] = self._tool_counts.get(name, 0) + 1
		self._latest_call_ids[name] = call_id
		self.query_one("#tool-call-total", Static).update(str(total))
		self.query_one("#tools-none", Static).display = False
		row = self._tool_rows.get(name)
		if row is None:
			row_name = Static("", classes="used-tool-name", markup=False)
			row_status = Static("", classes="used-tool-status", markup=False)
			row_container = Horizontal(classes="used-tool")
			self._tool_rows[name] = (row_name, row_status, row_container)
			await self.query_one("#used-tools", Vertical).mount(row_container)
			await row_container.mount(row_name, row_status)
		else:
			row_name, row_status = row[0], row[1]
		row_name.update(f"{name}  x{self._tool_counts[name]}")
		row_status.update("running")
		row_status.remove_class("status-done")
		row_status.remove_class("status-failed")
		row_status.add_class("status-running")

	def finish_tool_call(self, call_id: str, name: str, ok: bool) -> None:
		"""Show a completion state only if this is the tool's latest call."""
		if self._latest_call_ids.get(name) != call_id:
			return
		row = self._tool_rows.get(name)
		if row is None:
			return
		status = row[1]
		status.update("done" if ok else "failed")
		status.remove_class("status-running")
		status.add_class("status-done" if ok else "status-failed")

	def reset_tools(self) -> None:
		"""Reset tool usage when the conversation is cleared."""
		for row in self._tool_rows.values():
			row[2].remove()
		self._tool_rows.clear()
		self._tool_counts.clear()
		self._latest_call_ids.clear()
		self.query_one("#tools-none", Static).display = True
		self.query_one("#tool-call-total", Static).update("0")


__all__ = ["SessionSidebar"]
