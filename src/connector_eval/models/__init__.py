"""LLM provider adapters behind one interface: `complete(prompt, model) -> Completion`.

A model is named `provider:model_id`, e.g. `groq:llama-3.3-70b-versatile` or
`openrouter:qwen/qwen3-coder:free`. Only the first colon separates the provider.
"""

from __future__ import annotations

from connector_eval.models.base import TEMPERATURE, ModelAdapter, ProviderError
from connector_eval.models.cache import CachedModel
from connector_eval.models.ollama import OllamaModel
from connector_eval.models.openai_compat import OpenAICompatibleModel, groq, openai, openrouter
from connector_eval.models.replay import ReplayModel

PROVIDERS = ("openrouter", "groq", "openai", "ollama")

__all__ = [
    "TEMPERATURE",
    "CachedModel",
    "ModelAdapter",
    "OllamaModel",
    "OpenAICompatibleModel",
    "ProviderError",
    "ReplayModel",
    "get_adapter",
    "parse_model_spec",
]


def parse_model_spec(spec: str) -> tuple[str, str]:
    """Split `provider:model_id` into its two parts."""
    provider, sep, model = spec.partition(":")
    if not sep or not model or provider not in PROVIDERS:
        raise ValueError(f"model must look like <provider>:<model_id> with provider in {PROVIDERS}")
    return provider, model


def get_adapter(
    provider: str, prices: dict[str, tuple[float, float]] | None = None
) -> ModelAdapter:
    """Build the adapter for a provider name. Keys are read from env vars at call time."""
    if provider == "openrouter":
        return openrouter(prices)
    if provider == "groq":
        return groq(prices)
    if provider == "openai":
        return openai(prices)
    if provider == "ollama":
        return OllamaModel()
    raise ValueError(f"unknown provider {provider!r}")
