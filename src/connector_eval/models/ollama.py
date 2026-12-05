"""Adapter for a local Ollama server: the offline fallback (DD-14)."""

from __future__ import annotations

import os
import time

import httpx

from connector_eval.models.base import REQUEST_TIMEOUT_SECONDS, TEMPERATURE, ProviderError
from connector_eval.types import Completion


class OllamaModel:
    """Calls `POST {OLLAMA_HOST}/api/chat` (default http://127.0.0.1:11434). No key needed."""

    provider = "ollama"

    def __init__(self, host: str | None = None, client: httpx.Client | None = None) -> None:
        self.host = (host or os.environ.get("OLLAMA_HOST") or "http://127.0.0.1:11434").rstrip("/")
        # Local models are slow on a laptop, so allow a longer timeout than hosted ones.
        self._client = client or httpx.Client(timeout=REQUEST_TIMEOUT_SECONDS * 5)

    def complete(self, prompt: str, model: str) -> Completion:
        body = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "options": {"temperature": TEMPERATURE},
        }
        start = time.monotonic()
        try:
            resp = self._client.post(f"{self.host}/api/chat", json=body)
        except httpx.HTTPError as exc:
            raise ProviderError(f"ollama request failed: {exc}") from exc
        latency = time.monotonic() - start
        if resp.status_code != 200:
            raise ProviderError(f"ollama HTTP {resp.status_code}: {resp.text[:500]}")
        try:
            data = resp.json()
            text = data["message"]["content"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ProviderError(f"ollama returned an unexpected body: {exc}") from exc
        return Completion(
            text=text,
            model=model,
            provider=self.provider,
            resolved_model_id=data.get("model") or model,
            tokens_in=int(data.get("prompt_eval_count") or 0),
            tokens_out=int(data.get("eval_count") or 0),
            latency_seconds=latency,
        )
