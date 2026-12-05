"""Adapters for providers that speak the OpenAI chat-completions API.

OpenRouter, Groq and OpenAI itself all accept the same request shape, so one class covers
them; only the base URL, the API-key env var and the prices differ.
"""

from __future__ import annotations

import os
import time

import httpx

from connector_eval.models.base import REQUEST_TIMEOUT_SECONDS, TEMPERATURE, ProviderError
from connector_eval.types import Completion


class OpenAICompatibleModel:
    """Calls `POST {base_url}/chat/completions` with a single user message."""

    def __init__(
        self,
        provider: str,
        base_url: str,
        api_key_env: str,
        prices: dict[str, tuple[float, float]] | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.provider = provider
        self.base_url = base_url.rstrip("/")
        self.api_key_env = api_key_env
        # model -> (USD per 1M input tokens, USD per 1M output tokens), list price
        self.prices = prices or {}
        self._client = client or httpx.Client(timeout=REQUEST_TIMEOUT_SECONDS)

    def complete(self, prompt: str, model: str) -> Completion:
        api_key = os.environ.get(self.api_key_env)
        if not api_key:
            raise ProviderError(f"{self.api_key_env} is not set")

        body = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": TEMPERATURE,
        }
        headers = {"Authorization": f"Bearer {api_key}"}
        start = time.monotonic()
        try:
            resp = self._client.post(
                f"{self.base_url}/chat/completions", json=body, headers=headers
            )
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.provider} request failed: {exc}") from exc
        latency = time.monotonic() - start

        if resp.status_code != 200:
            raise ProviderError(f"{self.provider} HTTP {resp.status_code}: {resp.text[:500]}")
        try:
            data = resp.json()
            text = data["choices"][0]["message"]["content"] or ""
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"{self.provider} returned an unexpected body: {exc}") from exc

        usage = data.get("usage") or {}
        tokens_in = int(usage.get("prompt_tokens") or 0)
        tokens_out = int(usage.get("completion_tokens") or 0)
        return Completion(
            text=text,
            model=model,
            provider=self.provider,
            resolved_model_id=data.get("model") or model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_seconds=latency,
            est_cost_usd=self.estimate_cost(model, tokens_in, tokens_out),
        )

    def estimate_cost(self, model: str, tokens_in: int, tokens_out: int) -> float:
        """List-price cost in USD; 0 for models without a configured price."""
        price_in, price_out = self.prices.get(model, (0.0, 0.0))
        return (tokens_in * price_in + tokens_out * price_out) / 1_000_000


def openrouter(prices: dict[str, tuple[float, float]] | None = None) -> OpenAICompatibleModel:
    return OpenAICompatibleModel(
        "openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", prices
    )


def groq(prices: dict[str, tuple[float, float]] | None = None) -> OpenAICompatibleModel:
    return OpenAICompatibleModel("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", prices)


def openai(prices: dict[str, tuple[float, float]] | None = None) -> OpenAICompatibleModel:
    return OpenAICompatibleModel("openai", "https://api.openai.com/v1", "OPENAI_API_KEY", prices)
