"""Small reusable widgets used by the home and chat screens."""

from __future__ import annotations

from textual.app import ComposeResult
from rich.text import Text
from textual.containers import Container, Vertical
from textual.widgets import Markdown, Static


def format_agent_identity(
	name: str,
	model: str = "",
	provider: str = "",
	*,
	include_details: bool = True,
) -> Text:
	"""Build a safe, styled Rich label shared by home, chat, and sidebar."""
	missing_name = not name or name == "not given"
	label = Text()
	if missing_name:
		label.append("Name: not given", style="dim")
	else:
		label.append("Name: ")
		label.append(name, style="bold")
	if include_details:
		label.append("  /  ", style="dim")
		label.append(model)
		label.append("  /  ", style="dim")
		label.append(provider)
	return label


class UserMessage(Container):
	"""A user's prompt in a dark panel with a purple edge."""

	DEFAULT_CSS = ""  # Shared styling lives in interface/theme.tcss.

	def __init__(self, content: str) -> None:
		super().__init__(classes="user-message")
		self.content = content

	def compose(self) -> ComposeResult:
		# Prompts are plain text; only the surrounding panel is styled by the theme.
		yield Static(self.content, classes="user-message-text", markup=False)


class AgentMessage(Vertical):
	"""An agent label and Markdown body that accepts streamed text."""

	def __init__(self, agent_name: str, model_name: str, provider_name: str) -> None:
		super().__init__(classes="agent-message")
		self.content = ""
		self.agent_name = agent_name
		self.model_name = model_name
		self.provider_name = provider_name

	def compose(self) -> ComposeResult:
		yield Static(
			format_agent_identity(self.agent_name, self.model_name, self.provider_name),
			classes="agent-message-label",
		)
		yield Markdown("", classes="agent-message-body")
		yield Static("", classes="reply-duration", markup=False)
    
	def on_mount(self) -> None:
		"""Hide the Markdown area until there is text to show."""
		self.query_one(Markdown).display = False

	def append_token(self, text: str) -> None:
		"""Append one streamed token and re-render the accumulated Markdown."""
		self.content += text
		body = self.query_one(Markdown)
		body.update(self.content)
		body.display = True

	def update_content(self, text: str) -> None:
		"""Replace the Markdown content with a final or error message."""
		self.content = text
		body = self.query_one(Markdown)
		body.update(text)
		body.display = True

	def update_duration(self, text: str) -> None:
		"""Update the dim timing/status line under this reply."""
		self.query_one(".reply-duration", Static).update(text)

__all__ = ["UserMessage", "AgentMessage", "format_agent_identity"]
