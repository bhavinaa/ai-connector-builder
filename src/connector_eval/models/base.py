"""The one interface every model provider implements (DD-06)."""

from __future__ import annotations

from typing import Protocol

from connector_eval.types import Completion

# Fixed low temperature for every trial (architecture §4). Not zero, so repeats can differ.
TEMPERATURE = 0.2
REQUEST_TIMEOUT_SECONDS = 120.0


class ProviderError(Exception):
    """The LLM provider failed (rate limit, timeout, bad key, outage).

    Kept separate from connector failures so harness problems are never scored as a bad
    connector (architecture §4).
    """


class ModelAdapter(Protocol):
    """Anything with `complete(prompt, model) -> Completion`."""

    provider: str

    def complete(self, prompt: str, model: str) -> Completion: ...
