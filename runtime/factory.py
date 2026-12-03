"""Shared builder used by every agent folder."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from langchain.agents import create_agent

from runtime.executor import protect_tool
from runtime.loader import ToolLoadError, load_tools
from runtime.providers import get_model


def build_agent_for_folder(agent_dir: Path, provider: str, model_name: str) -> Any:
    """Build a configured agent with its own in-memory conversation saver."""
    config_path = Path(agent_dir) / "config.yaml"
    with config_path.open(encoding="utf-8") as config_file:
        config = yaml.safe_load(config_file) or {}
    if not isinstance(config, dict):
        raise ValueError(f"Invalid {config_path.name}: expected a YAML mapping.")

    model = get_model(
        provider,
        model_name,
        float(config.get("temperature", 0)),
    )
    try:
        tools = [protect_tool(item) for item in load_tools(Path(agent_dir))]
    except ToolLoadError as error:
        # A broken optional tools.py should not prevent the agent from chatting.
        print(f"Warning: {error}. Starting this agent without tools.")
        tools = []

    # This is the only explicit LangGraph import. It stores this conversation
    # in RAM only; there is no disk persistence and each agent gets its own saver.
    from langgraph.checkpoint.memory import InMemorySaver

    return create_agent(
        model,
        tools=tools,
        system_prompt=str(config.get("system_prompt", "You are a helpful assistant.")),
        checkpointer=InMemorySaver(),
    )


__all__ = ["build_agent_for_folder"]
