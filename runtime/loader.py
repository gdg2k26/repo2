"""Discover, import, cache, and validate AgentLab agents and their tools."""

from __future__ import annotations

import importlib.util
import inspect
import os
import sys
import traceback
from contextlib import redirect_stdout
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
from types import ModuleType
from typing import Any

import yaml
from langchain_core.tools import BaseTool

from runtime.providers import (
    get_provider_env_key,
    load_environment,
    provider_setup_error,
)


class ToolLoadError(Exception):
    """Readable error raised when an agent's optional tools.py is invalid."""


class AgentLoadError(Exception):
    """Clear error raised when an agent folder cannot be loaded."""


@dataclass(frozen=True, slots=True)
class AgentBundle:
    """Metadata and runtime state for one discovered agent folder."""

    folder: str
    name: str | None
    provider: str
    model: str
    tool_names: list[str]
    runnable: Any | None
    configuration_error: str | None = None
    warning: str | None = None
    missing_env_key: str | None = None


_AGENTS_DIR = Path(__file__).resolve().parents[1] / "agents"
_AGENT_CACHE: dict[str, AgentBundle] = {}
_TOOL_CACHE: dict[Path, tuple[int, int, list[BaseTool]]] = {}
_TOOL_ERROR_CACHE: dict[Path, tuple[int, int, str]] = {}


def discover_agents() -> list[str]:
    """Return usable agent folder names, excluding templates and private dirs."""
    if not _AGENTS_DIR.is_dir():
        return []
    return sorted(
        folder.name
        for folder in _AGENTS_DIR.iterdir()
        if folder.is_dir()
        and not folder.name.startswith("_")
        and (folder / "agent.py").is_file()
    )


def preferred_startup_agent(folders: list[str] | None = None) -> str | None:
    """Prefer an agent marked default in config, otherwise choose the first."""
    available = discover_agents() if folders is None else folders
    for folder in available:
        try:
            if _read_config(_AGENTS_DIR / folder / "config.yaml").get("default") is True:
                return folder
        except AgentLoadError:
            continue
    return available[0] if available else None


def _error_line(error: BaseException, source_path: Path) -> int:
    """Find the line in a config or Python file that caused a load failure."""
    if isinstance(error, SyntaxError):
        return error.lineno or 1
    for frame in reversed(traceback.extract_tb(error.__traceback__)):
        try:
            if Path(frame.filename).resolve() == source_path.resolve():
                return frame.lineno or 1
        except OSError:
            continue
    return 1


def _import_module(module_name: str, source_path: Path) -> ModuleType:
    """Import one Python file using a unique module name."""
    spec = importlib.util.spec_from_file_location(module_name, source_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"{source_path.name} is not importable.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(module_name, None)
        raise
    return module


def validate_tool(tool: BaseTool) -> list[str]:
    """Return startup warnings for missing descriptions or parameter types."""
    warnings: list[str] = []
    name = tool.name or "unnamed tool"
    if not (tool.description or "").strip():
        warnings.append(f"Tool '{name}' has no description.")

    function = getattr(tool, "func", None) or getattr(tool, "coroutine", None)
    if callable(function):
        try:
            parameters = inspect.signature(function).parameters.values()
        except (TypeError, ValueError):
            parameters = ()
        for parameter in parameters:
            if parameter.annotation is inspect.Parameter.empty:
                warnings.append(
                    f"Tool '{name}' parameter '{parameter.name}' has no type hint."
                )
    for warning in warnings:
        print(f"Warning: {warning}")
    return warnings


def load_tools(agent_dir: Path) -> list[BaseTool]:
    """Import and sort every module-level LangChain tool in an agent's tools.py."""
    tools_path = Path(agent_dir) / "tools.py"
    cache_key = tools_path.resolve()
    if not tools_path.is_file():
        _TOOL_CACHE.pop(cache_key, None)
        _TOOL_ERROR_CACHE.pop(cache_key, None)
        return []

    file_stat = tools_path.stat()
    file_version = (file_stat.st_mtime_ns, file_stat.st_size)
    cached = _TOOL_CACHE.get(cache_key)
    if cached and cached[:2] == file_version:
        return cached[2]
    cached_error = _TOOL_ERROR_CACHE.get(cache_key)
    if cached_error and cached_error[:2] == file_version:
        raise ToolLoadError(cached_error[2])

    try:
        if not tools_path.read_text(encoding="utf-8").strip():
            _TOOL_CACHE.pop(cache_key, None)
            _TOOL_ERROR_CACHE.pop(cache_key, None)
            return []
        module = _import_module(
            f"_agentlab_tools_{tools_path.parent.name}_{abs(hash(cache_key))}",
            tools_path,
        )
    except Exception as error:
        line = _error_line(error, tools_path)
        message = getattr(error, "msg", None) or str(error) or type(error).__name__
        readable_error = f"Could not load {tools_path.name} at line {line}: {message}"
        _TOOL_ERROR_CACHE[cache_key] = (*file_version, readable_error)
        raise ToolLoadError(readable_error) from error

    tools = [value for value in vars(module).values() if isinstance(value, BaseTool)]
    tools.sort(key=lambda tool: tool.name)
    names: set[str] = set()
    for tool in tools:
        if tool.name in names:
            raise ToolLoadError(
                f"Duplicate tool name '{tool.name}' in {tools_path.name}."
            )
        names.add(tool.name)
        validate_tool(tool)

    _TOOL_ERROR_CACHE.pop(cache_key, None)
    _TOOL_CACHE[cache_key] = (*file_version, tools)
    return tools


def _read_config(config_path: Path) -> dict[str, Any]:
    """Read and validate the small public config shared by all agents."""
    try:
        with config_path.open(encoding="utf-8") as config_file:
            config = yaml.safe_load(config_file) or {}
    except OSError as error:
        raise AgentLoadError(f"Could not read {config_path}: {error}") from error
    except yaml.YAMLError as error:
        line = getattr(getattr(error, "problem_mark", None), "line", 0) + 1
        message = getattr(error, "problem", None) or str(error)
        raise AgentLoadError(f"Invalid {config_path}: line {line}: {message}") from error
    if not isinstance(config, dict):
        raise AgentLoadError(f"Invalid {config_path}: expected a YAML mapping.")
    if not isinstance(config.get("system_prompt", ""), str):
        raise AgentLoadError(f"Invalid {config_path}: system_prompt must be text.")
    try:
        temperature = float(config.get("temperature", 0))
    except (TypeError, ValueError) as error:
        raise AgentLoadError(f"Invalid {config_path}: temperature must be a number.") from error
    if not 0 <= temperature <= 2:
        raise AgentLoadError(f"Invalid {config_path}: temperature must be between 0 and 2.")
    return config


def load_agent(folder: str) -> AgentBundle:
    """Build and cache an agent lazily; setup failures remain displayable states."""
    valid_folders = discover_agents()
    if folder not in valid_folders:
        valid_text = ", ".join(valid_folders) if valid_folders else "none found"
        raise AgentLoadError(f"Unknown agent '{folder}'. Available agents: {valid_text}.")
    if folder in _AGENT_CACHE:
        return _AGENT_CACHE[folder]

    agent_dir = _AGENTS_DIR / folder
    agent_path = agent_dir / "agent.py"
    config = _read_config(agent_dir / "config.yaml")
    try:
        module = _import_module(f"_agentlab_agent_{folder}", agent_path)
    except Exception as error:
        line = _error_line(error, agent_path)
        message = getattr(error, "msg", None) or str(error) or type(error).__name__
        raise AgentLoadError(
            f"Could not load {folder}/agent.py at line {line}: {message}"
        ) from error

    build_agent = getattr(module, "build_agent", None)
    if not callable(build_agent):
        raise AgentLoadError(f"Agent '{folder}' must define build_agent() in agent.py.")
    provider = getattr(module, "PROVIDER", "")
    model = getattr(module, "MODEL", "")
    if not isinstance(provider, str):
        provider = ""
    if not isinstance(model, str):
        model = ""
    configured_name = config.get("name")
    name = str(configured_name).strip() if configured_name is not None else ""

    warning: str | None = None
    captured_warnings = StringIO()
    with redirect_stdout(captured_warnings):
        try:
            tools = load_tools(agent_dir)
        except ToolLoadError as error:
            tools = []
            warning = str(error)
    printed_warning = captured_warnings.getvalue().strip()
    if printed_warning:
        warning = " ".join(part for part in (warning, printed_warning) if part)

    setup_error = provider_setup_error(provider, model)
    env_key = get_provider_env_key(provider)
    if setup_error:
        runnable = None
        configuration_error = setup_error
    else:
        try:
            runnable = build_agent()
            configuration_error = None
        except Exception as error:
            runnable = None
            configuration_error = str(error) or type(error).__name__

    bundle = AgentBundle(
        folder=folder,
        name=name or None,
        provider=provider,
        model=model,
        tool_names=[tool.name for tool in tools],
        runnable=runnable,
        configuration_error=configuration_error,
        warning=warning,
        missing_env_key=(
            env_key
            if env_key and setup_error and not os.getenv(env_key)
            else None
        ),
    )
    _AGENT_CACHE[folder] = bundle
    return bundle


def clear_agent_cache() -> None:
    """Clear cached bundles and tool imports, mainly for tests and development."""
    _AGENT_CACHE.clear()
    _TOOL_CACHE.clear()
    _TOOL_ERROR_CACHE.clear()


def check_agents() -> list[str]:
    """Return one plain-text configuration and tool summary for each agent."""
    load_environment()
    folders = discover_agents()
    if not folders:
        return ["No agents found. Copy agents/_template to agents/<name>."]

    lines: list[str] = []
    for folder in folders:
        config_path = _AGENTS_DIR / folder / "config.yaml"
        agent_path = _AGENTS_DIR / folder / "agent.py"
        warnings: list[str] = []
        provider = "unknown"
        model = ""
        key_found = "no"
        tool_count = 0
        try:
            _read_config(config_path)
            module = _import_module(f"_agentlab_check_{folder}", agent_path)
            provider = str(getattr(module, "PROVIDER", ""))
            model = str(getattr(module, "MODEL", ""))
            env_key = get_provider_env_key(provider)
            if env_key and os.getenv(env_key):
                key_found = "yes"
            if not env_key:
                warnings.append("unsupported provider")
            if not model.strip():
                warnings.append("MODEL is empty")
            if env_key and not os.getenv(env_key):
                warnings.append(f"missing {env_key}")
            tool_output = StringIO()
            with redirect_stdout(tool_output):
                tool_count = len(load_tools(_AGENTS_DIR / folder))
            warnings.extend(line.removeprefix("Warning: ") for line in tool_output.getvalue().splitlines())
        except Exception as error:
            warnings.append(str(error))
        warning_text = "; ".join(warnings) if warnings else "none"
        lines.append(
            f"{folder}: provider={provider} model={model or 'no model provided'} "
            f"key found={key_found} tools={tool_count} warnings={warning_text}"
        )
    return lines


__all__ = [
    "AgentBundle",
    "AgentLoadError",
    "ToolLoadError",
    "check_agents",
    "clear_agent_cache",
    "discover_agents",
    "preferred_startup_agent",
    "load_agent",
    "load_tools",
    "validate_tool",
]
