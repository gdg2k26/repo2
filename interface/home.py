"""The welcoming first screen shown when AgentLab starts."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Container, Vertical
from textual.screen import Screen
from textual.widgets import Input, Static

# This compact five-row font keeps the logo under six rows and about 50 columns.
_GLYPHS = {
	"a": ("01110", "10001", "10001", "11111", "10001"),
	"b": ("11110", "10001", "11110", "10001", "11110"),
	"e": ("11111", "10000", "11110", "10000", "11111"),
	"g": ("01111", "10000", "10111", "10001", "01110"),
	"l": ("10000", "10000", "10000", "10000", "11111"),
	"n": ("10001", "11001", "10101", "10011", "10001"),
	"t": ("11111", "00100", "00100", "00100", "00100"),
}


def _block_logo(word: str) -> str:
	"""Turn letters into five rows of chunky Unicode block characters."""
	rows = ["" for _ in range(5)]
	for letter in word:
		glyph = _GLYPHS[letter]
		for row_number, pixels in enumerate(glyph):
			rows[row_number] += "".join("█" if pixel == "1" else " " for pixel in pixels) + "  "
	return "\n".join(row.rstrip() for row in rows)


class HomeScreen(Screen[None]):
	"""Landing page with the prompt box and current agent information."""

	def on_mount(self) -> None:
		"""Put the cursor in the first prompt so typing can start immediately."""
		self.query_one("#home-input", Input).focus()

	def compose(self) -> ComposeResult:
		with Vertical(id="home-column"):
			yield Static(_block_logo("agentlab"), id="logo")
			yield Static("A calm workspace for thoughtful agents.", id="home-subtitle")
			with Container(id="home-prompt-panel", classes="prompt-panel"):
				yield Input(
					placeholder='Ask anything... "What\'s the weather in Delhi?"',
					id="home-input",
				)
			yield Static(
				"[b white]ctrl+q[/] [dim]quit[/]",
				id="home-hints",
			)
		yield Static("AgentLab  v0.1.0", id="version")

	async def on_input_submitted(self, event: Input.Submitted) -> None:
		"""Move into chat and submit the first prompt."""
		message = event.value.strip()
		if not message:
			return

		from interface.chat import ChatScreen

		chat = ChatScreen()
		await self.app.push_screen(chat)
		await chat.submit_message(message)


__all__ = ["HomeScreen"]
