"""Textual app shell. Agent folders are accessed only through runtime.loader."""

from __future__ import annotations

import asyncio
from uuid import uuid4

from textual import work
from textual.app import App
from textual.binding import Binding
from textual.message import Message
from textual.worker import Worker

from runtime.events import DoneEvent, ErrorEvent, Event
from runtime.executor import run_agent as stream_agent
from runtime.loader import (
    AgentBundle,
    AgentLoadError,
    preferred_startup_agent,
    discover_agents,
    load_agent,
)

NO_MODEL = "no model provided"


class AgentEventMessage(Message):
    """A Textual message carrying one runtime event to the current screen."""

    def __init__(self, event: Event, thread_id: str) -> None:
        super().__init__()
        self.event = event
        self.thread_id = thread_id


class AgentLabApp(App[None]):
    """Terminal app with one in-memory conversation at a time."""

    TITLE = "AgentLab"
    CSS_PATH = "theme.tcss"
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [Binding("ctrl+q", "quit", "Quit", priority=True)]

    def __init__(self, initial_agent: str | None = None) -> None:
        super().__init__()
        self.initial_agent = initial_agent
        self.active_bundle: AgentBundle | None = None
        self.agent_error: str | None = None
        self.agent_metadata = {"name": "not given", "provider": NO_MODEL, "model": NO_MODEL}
        self.agent_worker: Worker[None] | None = None
        self.run_active = False
        self.thread_id = uuid4().hex

    def on_mount(self) -> None:
        """Pick an available agent without allowing setup issues to crash startup."""
        folders = discover_agents()
        requested = self.initial_agent
        if not folders:
            self.agent_error = "No agents found. Copy agents/_template to agents/<name>."
        else:
            if requested is None:
                requested = preferred_startup_agent(folders)
            elif requested not in folders:
                fallback = preferred_startup_agent(folders)
                self.notify(
                    f"Agent '{requested}' was not found. Starting {fallback} instead.",
                    severity="warning",
                )
                requested = fallback

        if requested is not None:
            try:
                self._set_active_bundle(load_agent(requested))
            except AgentLoadError as error:
                self.agent_error = str(error)
                self.notify(self.agent_error, title="Agent setup", severity="error")

        from interface.home import HomeScreen

        self.push_screen(HomeScreen())
        if self.active_bundle is None and self.agent_error:
            self.notify(self.agent_error, title="Agent setup", severity="warning")
        if self.active_bundle and self.active_bundle.warning:
            self.notify(self.active_bundle.warning, title="Tool warning", severity="warning")

    def _set_active_bundle(self, bundle: AgentBundle) -> None:
        """Set active metadata while showing the same clear state for no model."""
        self.active_bundle = bundle
        if bundle.runnable is None:
            self.agent_metadata = {
                "name": bundle.name or "not given",
                "provider": NO_MODEL,
                "model": NO_MODEL,
            }
            self.agent_error = bundle.configuration_error
        else:
            self.agent_metadata = {
                "name": bundle.name or "not given",
                "provider": bundle.provider,
                "model": bundle.model,
            }
            self.agent_error = None

    def available_agents(self) -> list[str]:
        """Return agent folder names for the /agent command."""
        return discover_agents()

    def next_thread(self) -> None:
        """Abandon the previous in-memory conversation and start a fresh one."""
        self.thread_id = uuid4().hex
        self.run_active = False
        self.agent_worker = None

    def interrupt_agent(self) -> None:
        """Cancel the active worker if there is one."""
        if self.agent_worker is not None and self.agent_worker.is_running:
            self.agent_worker.cancel()

    def switch_agent(self, folder: str) -> bool:
        """Switch cached agents only when no model run is active."""
        if self.run_active or (self.agent_worker is not None and self.agent_worker.is_running):
            self.notify("Wait for the current reply or press esc", severity="warning")
            return False
        try:
            bundle = load_agent(folder)
        except AgentLoadError as error:
            self.notify(str(error), title="Could not switch agent", severity="error")
            return False

        self._set_active_bundle(bundle)
        self.next_thread()
        from interface.chat import ChatScreen

        if isinstance(self.screen, ChatScreen):
            self.screen.on_agent_switched(
                self.agent_metadata,
                bundle.tool_names,
                folder,
            )
        if bundle.warning:
            self.notify(bundle.warning, title="Tool warning", severity="warning")
        self.notify(f"Switched to {folder}")
        return True

    def start_agent(self, message: str) -> None:
        """Start a cancellable async run on the currently configured bundle."""
        bundle = self.active_bundle
        if bundle is None or bundle.runnable is None:
            return
        self.run_active = True
        self.agent_worker = self.run_agent_worker(
            bundle, message, self.thread_id
        )

    @work(exclusive=True, group="agent")
    async def run_agent_worker(
        self, bundle: AgentBundle, message: str, thread_id: str
    ) -> None:
        """Forward runtime events to widgets; never print internal tracebacks."""
        try:
            async for event in stream_agent(bundle.runnable, message, thread_id):
                self.post_message(AgentEventMessage(event, thread_id))
        except asyncio.CancelledError:
            self.post_message(AgentEventMessage(ErrorEvent("Interrupted"), thread_id))
            raise
        except Exception as error:
            text = str(error) or type(error).__name__
            self.post_message(AgentEventMessage(ErrorEvent(text), thread_id))

    async def on_agent_event_message(self, message: AgentEventMessage) -> None:
        """Deliver runtime events to the chat without importing agent code."""
        if message.thread_id != self.thread_id:
            return
        from interface.chat import ChatScreen

        if isinstance(self.screen, ChatScreen):
            await self.screen.handle_agent_event(message.event)
        if isinstance(message.event, (DoneEvent, ErrorEvent)):
            self.run_active = False
            self.agent_worker = None


__all__ = ["AgentLabApp", "AgentEventMessage", "NO_MODEL"]
