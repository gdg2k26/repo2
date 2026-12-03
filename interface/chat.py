"""Conversation screen with in-memory session timing and tool status."""

from __future__ import annotations

import time
from typing import cast

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container, Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import Input, Static

from interface.app import AgentLabApp
from interface.sidebar import SessionSidebar
from interface.widgets import AgentMessage, UserMessage
from runtime.events import (
    DoneEvent,
    ErrorEvent,
    Event,
    TokenEvent,
    TokenUsageEvent,
    ToolEndEvent,
    ToolStartEvent,
)


class ChatScreen(Screen[None]):
    """The active conversation and one agent's session-only usage details."""

    BINDINGS = [Binding("escape", "interrupt", "Interrupt", priority=True)]

    def __init__(self) -> None:
        super().__init__()
        self.tool_call_count = 0
        self.token_total: int | None = None
        self.agent_running = False
        self._run_started_at: float | None = None
        self._footer_frame = 0
        self._current_agent_message: AgentMessage | None = None

    def compose(self) -> ComposeResult:
        with Container(id="chat-layout"):
            with Vertical(id="conversation"):
                with Container(id="message-track"):
                    with Container(id="message-column"):
                        yield VerticalScroll(id="messages")
                with Container(id="prompt-track"):
                    with Container(id="chat-prompt-panel", classes="prompt-panel"):
                        yield Input(placeholder="Ask anything...", id="chat-input")
                with Container(id="footer-track"):
                    with Container(id="chat-footer"):
                        yield Static("[b white]esc[/] [dim]interrupt[/]", id="run-state")
                        yield Static("[b white]ctrl+q[/] [dim]quit[/]", id="chat-hints")
            yield SessionSidebar(id="sidebar")

    def on_mount(self) -> None:
        """Show metadata and focus the prompt when the screen opens."""
        app = cast(AgentLabApp, self.app)
        sidebar = self.query_one("#sidebar", SessionSidebar)
        sidebar.set_metadata(app.agent_metadata)
        sidebar.set_available_tools(app.active_bundle.tool_names if app.active_bundle else [])
        sidebar.update_tokens(None)
        self.query_one("#chat-input", Input).focus()
        self.set_interval(0.1, self.refresh_reply_timer)
        self.set_interval(0.35, self.refresh_run_indicator)

    async def submit_message(self, message: str) -> None:
        """Append the user prompt, then run or explain missing model setup."""
        cleaned = message.strip()
        if not cleaned:
            return
        if cleaned.startswith("/"):
            self.handle_slash_command(cleaned)
            return

        messages = self.query_one("#messages", VerticalScroll)
        await messages.mount(UserMessage(cleaned))
        self._scroll_to_bottom()
        app = cast(AgentLabApp, self.app)
        bundle = app.active_bundle
        if bundle is None or bundle.runnable is None:
            await self._show_setup_message(bundle)
            return

        self._current_agent_message = self._new_agent_message()
        await self.query_one("#messages", VerticalScroll).mount(self._current_agent_message)
        self._run_started_at = time.perf_counter()
        self.agent_running = True
        input_widget = self.query_one("#chat-input", Input)
        input_widget.disabled = True
        input_widget.placeholder = "Working... (esc to interrupt)"
        self.refresh_run_indicator()
        self.refresh_reply_timer()
        self._scroll_to_bottom()
        app.start_agent(cleaned)

    async def _show_setup_message(self, bundle: object | None) -> None:
        """Show a friendly setup card instead of attempting an invalid run."""
        app = cast(AgentLabApp, self.app)
        if bundle is None:
            detail = app.agent_error or "No agents found. Copy agents/_template to agents/<name>."
            instruction = detail
        else:
            folder = getattr(bundle, "folder", "<folder>")
            detail = getattr(bundle, "configuration_error", None) or app.agent_error or ""
            missing_key = getattr(bundle, "missing_env_key", None)
            model = getattr(bundle, "model", "")
            if not str(model).strip():
                instruction = (
                    f"No model is configured for agents/{folder}. Set PROVIDER and MODEL "
                    "in agent.py, add the matching API key to .env, then restart."
                )
            elif missing_key:
                instruction = (
                    f"Could not initialize agents/{folder}: missing API key {missing_key}. "
                    "Add it to .env, then restart."
                )
            elif detail:
                instruction = f"Could not initialize agents/{folder}: {detail}"
            else:
                instruction = f"Agent agents/{folder} is not ready to run."

        self._current_agent_message = self._new_agent_message()
        await self.query_one("#messages", VerticalScroll).mount(self._current_agent_message)
        self._current_agent_message.update_content(instruction)
        self._current_agent_message.update_duration("Failed after 0.0s")
        self._scroll_to_bottom()

    def handle_slash_command(self, command: str) -> None:
        """Handle local chat commands without involving the model."""
        parts = command.split(maxsplit=1)
        name = parts[0]
        if name == "/help":
            self.app.notify("/clear\n/tools\n/agent\nctrl+q\nesc")
        elif name == "/clear":
            self.clear_chat()
        elif name == "/tools":
            bundle = cast(AgentLabApp, self.app).active_bundle
            tool_names = bundle.tool_names if bundle else []
            self.app.notify("Available tools: " + (", ".join(tool_names) or "none"))
        elif name == "/agent":
            app = cast(AgentLabApp, self.app)
            if len(parts) == 1:
                self.app.notify("Available agents: " + (", ".join(app.available_agents()) or "none found"))
            else:
                app.switch_agent(parts[1].strip())
        else:
            self.app.notify(f"Unknown command: {name}. Try /help.", severity="warning")

    def on_agent_switched(
        self,
        metadata: dict[str, str],
        tool_names: list[str],
        folder: str,
    ) -> None:
        """Reset per-agent counters and leave prior visible messages intact."""
        self._current_agent_message = None
        self._run_started_at = None
        self.agent_running = False
        self.tool_call_count = 0
        self.token_total = None
        self._set_input_ready()
        sidebar = self.query_one("#sidebar", SessionSidebar)
        sidebar.reset_tools()
        sidebar.update_tokens(None)
        sidebar.set_metadata(metadata)
        sidebar.set_available_tools(tool_names)
        self.query_one("#messages", VerticalScroll).mount(
            Static(f"switched to {folder}", classes="switch-divider", markup=False)
        )
        self._scroll_to_bottom()

    async def handle_agent_event(self, event: Event) -> None:
        """Update the chat and sidebar from the runtime event contract."""
        if isinstance(event, ToolStartEvent):
            self.tool_call_count += 1
            await self.query_one("#sidebar", SessionSidebar).record_tool_call(
                event.call_id, event.name, self.tool_call_count
            )
        elif isinstance(event, ToolEndEvent):
            self.query_one("#sidebar", SessionSidebar).finish_tool_call(
                event.call_id, event.name, event.ok
            )
        elif isinstance(event, TokenEvent):
            await self._mount_agent_message()
            if self._current_agent_message is not None:
                self._current_agent_message.append_token(event.text)
        elif isinstance(event, TokenUsageEvent):
            if self.token_total is None:
                self.token_total = 0
            self.token_total += event.input_tokens + event.output_tokens
            self.query_one("#sidebar", SessionSidebar).update_tokens(self.token_total)
        elif isinstance(event, DoneEvent):
            await self._mount_agent_message()
            if self._current_agent_message is not None:
                if not self._current_agent_message.content:
                    self._current_agent_message.update_content(event.final_text)
                self._current_agent_message.update_duration(
                    f"Took {self._format_elapsed(self._elapsed())}"
                )
            self._finish_run()
        elif isinstance(event, ErrorEvent):
            await self._mount_agent_message()
            if self._current_agent_message is not None:
                if event.message == "Interrupted":
                    if not self._current_agent_message.content:
                        self._current_agent_message.update_content("Interrupted")
                    status = "Interrupted after"
                else:
                    self._current_agent_message.update_content(
                        f"Unable to finish: {event.message}"
                    )
                    status = "Failed after"
                self._current_agent_message.update_duration(
                    f"{status} {self._format_elapsed(self._elapsed())}"
                )
            self._finish_run()
        self._scroll_to_bottom()

    async def _mount_agent_message(self) -> None:
        """Create a reply panel only when a response or error needs displaying."""
        if self._current_agent_message is None:
            self._current_agent_message = self._new_agent_message()
            await self.query_one("#messages", VerticalScroll).mount(self._current_agent_message)

    def _new_agent_message(self) -> AgentMessage:
        metadata = cast(AgentLabApp, self.app).agent_metadata
        return AgentMessage(metadata["name"], metadata["model"], metadata["provider"])

    def refresh_reply_timer(self) -> None:
        """Show a live elapsed-time line under the current reply."""
        if not self.agent_running or self._current_agent_message is None:
            return
        elapsed = self._elapsed()
        self._current_agent_message.update_duration(
            f"Working... {elapsed:.1f}s"
        )

    def _elapsed(self) -> float:
        return max(0.0, time.perf_counter() - self._run_started_at) if self._run_started_at else 0.0

    @staticmethod
    def _format_elapsed(seconds: float) -> str:
        if seconds < 10:
            return f"{seconds:.1f}s"
        whole_seconds = int(seconds)
        if whole_seconds < 60:
            return f"{whole_seconds}s"
        minutes, remaining = divmod(whole_seconds, 60)
        return f"{minutes}m {remaining}s"

    def _finish_run(self) -> None:
        self.agent_running = False
        self._run_started_at = None
        self._set_input_ready()
        self.refresh_run_indicator()

    def _set_input_ready(self) -> None:
        input_widget = self.query_one("#chat-input", Input)
        input_widget.disabled = False
        input_widget.placeholder = "Ask anything..."

    def clear_chat(self) -> None:
        """Clear the visible conversation and begin a fresh checkpoint thread."""
        app = cast(AgentLabApp, self.app)
        app.interrupt_agent()
        app.next_thread()
        self.query_one("#messages", VerticalScroll).remove_children()
        self.tool_call_count = 0
        self.token_total = None
        self._current_agent_message = None
        self.agent_running = False
        self._run_started_at = None
        self._set_input_ready()
        self.query_one("#sidebar", SessionSidebar).reset_tools()
        self.query_one("#sidebar", SessionSidebar).update_tokens(None)
        self.app.notify("Chat cleared", severity="information")

    def action_interrupt(self) -> None:
        """Cancel the active worker when Escape is pressed."""
        app = cast(AgentLabApp, self.app)
        if self.agent_running:
            app.interrupt_agent()

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        """Clear the input and send its text to the active agent or command."""
        message = event.value.strip()
        event.input.value = ""
        if message:
            await self.submit_message(message)
        if not self.agent_running:
            event.input.focus()

    def refresh_run_indicator(self) -> None:
        """Animate a small dot trail while the agent worker is active."""
        indicator = self.query_one("#run-state", Static)
        if self.agent_running:
            self._footer_frame = (self._footer_frame + 1) % 4
            indicator.update(f"[b white]esc[/] [dim]interrupt{'.' * self._footer_frame}[/]")
            indicator.add_class("is-running")
        else:
            indicator.update("[b white]esc[/] [dim]interrupt[/]")
            indicator.remove_class("is-running")

    def _scroll_to_bottom(self) -> None:
        """Keep the newest streamed content visible."""
        self.query_one("#messages", VerticalScroll).scroll_end(animate=False)


__all__ = ["ChatScreen"]
