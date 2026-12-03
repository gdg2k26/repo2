"""Starter agent module. Copy this folder, then edit config.yaml and tools.py."""

from __future__ import annotations

from pathlib import Path
from typing import Any

# ===== EDIT THESE =====
PROVIDER = "gemini"
MODEL = "gemini-2.5-flash"
# ======================

from runtime.factory import build_agent_for_folder


def build_agent() -> Any:
    """Build and return this folder's runnable agent."""
    return build_agent_for_folder(Path(__file__).parent, PROVIDER, MODEL)
