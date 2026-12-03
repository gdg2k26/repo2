"""Provider registry for model construction and model-catalog lookup."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable

import httpx
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REQUEST_TIMEOUT = 15.0


def load_environment() -> None:
    """Load local keys while allowing shell environment values to win."""
    load_dotenv(PROJECT_ROOT / ".env")


def _build_gemini(model: str, temperature: float, api_key: str) -> Any:
    """Construct the Gemini chat model."""
    return ChatGoogleGenerativeAI(
        model=model,
        google_api_key=api_key,
        temperature=temperature,
    )


def _build_openrouter(model: str, temperature: float, api_key: str) -> Any:
    """Construct an OpenRouter chat model using the OpenAI-compatible client."""
    return ChatOpenAI(
        model=model,
        api_key=SecretStr(api_key),
        base_url="https://openrouter.ai/api/v1",
        temperature=temperature,
        stream_usage=True,
    )


def _list_gemini_models(api_key: str | None) -> list[str]:
    """Return Gemini models that support text generation."""
    if not api_key:
        raise ValueError("Set GOOGLE_API_KEY in .env or your environment.")
    response = httpx.get(
        "https://generativelanguage.googleapis.com/v1beta/models",
        params={"key": api_key},
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return sorted(
        item["name"].removeprefix("models/")
        for item in response.json().get("models", [])
        if "generateContent" in item.get("supportedGenerationMethods", [])
        and isinstance(item.get("name"), str)
    )


def _list_openrouter_models(api_key: str | None) -> list[str]:
    """Return OpenRouter models that advertise tool support."""
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    response = httpx.get(
        "https://openrouter.ai/api/v1/models",
        headers=headers,
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return sorted(
        item["id"]
        for item in response.json().get("data", [])
        if "tools" in item.get("supported_parameters", [])
        and isinstance(item.get("id"), str)
    )


PROVIDERS: dict[str, dict[str, Any]] = {
    "gemini": {
        "env_key": "GOOGLE_API_KEY",
        "build": _build_gemini,
        "list_models": _list_gemini_models,
        "free_filter": None,
    },
    "openrouter": {
        "env_key": "OPENROUTER_API_KEY",
        "build": _build_openrouter,
        "list_models": _list_openrouter_models,
        "free_filter": lambda models: [model for model in models if model.endswith(":free")],
    },
}


def get_provider_env_key(provider: str) -> str | None:
    """Return the key name for a provider, or None if it is unsupported."""
    details = PROVIDERS.get(provider)
    return str(details["env_key"]) if details else None


def provider_setup_error(provider: str, model: str) -> str | None:
    """Return a readable setup problem, without constructing a model."""
    load_environment()
    details = PROVIDERS.get(provider)
    if details is None:
        supported = ", ".join(PROVIDERS)
        return f"Provider '{provider}' is not supported. Choose one of: {supported}."
    problems: list[str] = []
    if not model.strip():
        problems.append("MODEL is empty. Set MODEL in this agent's agent.py.")
    env_key = str(details["env_key"])
    if not os.getenv(env_key):
        problems.append(f"Missing {env_key}. Set it in .env or your environment.")
    return " ".join(problems) or None


def get_model(provider: str, model: str, temperature: float = 0) -> Any:
    """Build a model from the provider registry and validate its key first."""
    problem = provider_setup_error(provider, model)
    if problem:
        raise ValueError(problem)
    details = PROVIDERS[provider]
    api_key = os.environ[str(details["env_key"])]
    builder: Callable[[str, float, str], Any] = details["build"]
    return builder(model, temperature, api_key)


def _safe_catalog_error(provider: str, error: Exception) -> str:
    """Format a catalog error without accidentally printing a key."""
    message = str(error) or type(error).__name__
    for details in PROVIDERS.values():
        secret = os.getenv(str(details["env_key"]))
        if secret:
            message = message.replace(secret, "[redacted]")
    return f"Error: could not list {provider} models: {message}"


def list_models(provider: str) -> list[str]:
    """Return catalog IDs through the selected provider registry entry."""
    load_environment()
    details = PROVIDERS.get(provider)
    if details is None:
        return [f"Error: unknown provider '{provider}'. Supported providers: {', '.join(PROVIDERS)}."]
    try:
        env_key = str(details["env_key"])
        return details["list_models"](os.getenv(env_key))
    except Exception as error:
        return [_safe_catalog_error(provider, error)]


def list_free_models(provider: str) -> list[str]:
    """Apply the selected provider's optional free-model filter."""
    details = PROVIDERS.get(provider)
    if details is None:
        return [f"Error: unknown provider '{provider}'. Supported providers: {', '.join(PROVIDERS)}."]
    filter_models = details.get("free_filter")
    if filter_models is None:
        return [f"Error: provider '{provider}' does not offer a free-model filter."]
    models = list_models(provider)
    if models and models[0].startswith("Error:"):
        return models
    return filter_models(models)


__all__ = [
    "PROVIDERS",
    "get_model",
    "get_provider_env_key",
    "list_free_models",
    "list_models",
    "load_environment",
    "provider_setup_error",
]
