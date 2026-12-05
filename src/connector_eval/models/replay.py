"""A fake model that returns recorded responses, so tests and CI need no network or keys.

A fixture file (YAML) in tests/fixtures/llm_responses/ looks like:

    model: replay-model
    responses:
      - stage: understand        # optional; checked against the prompt's stage, if given
        text: |
          {"base_url": "...", ...}
      - stage: generate
        text: |
          ```yaml
          version: 6.0.0
          ...
          ```

Responses are handed out in order, one per `complete` call.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from connector_eval.models.base import ProviderError
from connector_eval.types import Completion


class ReplayModel:
    provider = "replay"

    def __init__(self, responses: list[dict], resolved_model_id: str = "replay-model") -> None:
        self.responses = list(responses)
        self.resolved_model_id = resolved_model_id
        self.prompts: list[str] = []  # every prompt received, for tests to inspect

    @classmethod
    def from_file(
        cls, path: str | Path, substitutions: dict[str, str] | None = None
    ) -> ReplayModel:
        """Load a fixture. `substitutions` replaces placeholders such as `__BASE_URL__`."""
        text = Path(path).read_text()
        for placeholder, value in (substitutions or {}).items():
            text = text.replace(placeholder, value)
        raw = yaml.safe_load(text)
        return cls(raw["responses"], raw.get("model", "replay-model"))

    def complete(self, prompt: str, model: str) -> Completion:
        index = len(self.prompts)
        self.prompts.append(prompt)
        if index >= len(self.responses):
            raise ProviderError(f"replay fixture has only {len(self.responses)} responses")
        item = self.responses[index]
        stage = item.get("stage")
        if stage and f"STAGE: {stage}" not in prompt:
            raise ProviderError(f"replay response {index} is for stage {stage!r}, prompt is not")
        text = item["text"]
        return Completion(
            text=text,
            model=model,
            provider=self.provider,
            resolved_model_id=self.resolved_model_id,
            tokens_in=len(prompt) // 4,
            tokens_out=len(text) // 4,
            latency_seconds=0.0,
        )
