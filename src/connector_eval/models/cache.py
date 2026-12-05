"""On-disk response cache, so reruns are free but repeats stay independent (DD-19).

The key is (provider, model, prompt, repeat_index). Including `repeat_index` means repeat 0
and repeat 1 of the same prompt are separate LLM calls, so variance is real. If the same prompt
comes up again within one trial (e.g. a repair that changed nothing), the second call gets its
own key too, so the model gets a fresh try instead of a replay of the failed answer.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from collections import Counter
from pathlib import Path

from connector_eval.models.base import ModelAdapter
from connector_eval.types import REPO_ROOT, Completion

DEFAULT_CACHE_DIR = REPO_ROOT / ".cache" / "llm"


def cache_key(
    provider: str, model: str, prompt: str, repeat_index: int, occurrence: int = 0
) -> str:
    parts: list = [provider, model, prompt, repeat_index]
    if occurrence:  # keeps keys of first calls unchanged
        parts.append(occurrence)
    raw = json.dumps(parts)
    return hashlib.sha256(raw.encode()).hexdigest()


class CachedModel:
    """Wraps any adapter; serves a stored Completion when the same call was made before."""

    def __init__(
        self, inner: ModelAdapter, repeat_index: int, cache_dir: str | Path = DEFAULT_CACHE_DIR
    ) -> None:
        self.inner = inner
        self.provider = inner.provider
        self.repeat_index = repeat_index
        self.cache_dir = Path(cache_dir)
        self.hits = 0
        self._seen: Counter[str] = Counter()  # prompt -> times asked so far

    def complete(self, prompt: str, model: str) -> Completion:
        occurrence = self._seen[prompt]
        self._seen[prompt] += 1
        key = cache_key(self.provider, model, prompt, self.repeat_index, occurrence)
        path = self.cache_dir / f"{key}.json"
        if path.exists():
            self.hits += 1
            completion = Completion(**json.loads(path.read_text()))
            # Prices may have been set (or changed) since the reply was cached.
            estimate = getattr(self.inner, "estimate_cost", None)
            if estimate is not None:
                completion.est_cost_usd = estimate(
                    model, completion.tokens_in, completion.tokens_out
                )
            return completion
        completion = self.inner.complete(prompt, model)  # errors are never cached
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(dataclasses.asdict(completion)))
        return completion
