"""Hooks into the scoring package (levels, trust checks, fix effort).

Scoring is built separately; until a function exists, its hook is None and the matching
result columns stay empty. Tests can pass their own hooks.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from connector_eval.types import ApiConfig, GroundTruth, RunResult, ScoreResult, TrustResult

ScoreFn = Callable[[RunResult, GroundTruth, ApiConfig, dict], ScoreResult]
TrustFn = Callable[[RunResult, ApiConfig, dict, "dict | None"], TrustResult]
FixEffortFn = Callable[[dict, dict], int]


def _optional(module: str, name: str) -> Any:
    try:
        return getattr(importlib.import_module(module), name)
    except (ImportError, AttributeError):
        return None


@dataclass
class ScoringHooks:
    score: ScoreFn | None = None
    trust: TrustFn | None = None
    fix_effort: FixEffortFn | None = None

    @classmethod
    def load(cls) -> ScoringHooks:
        """Use the real scoring functions where they exist."""
        return cls(
            score=_optional("connector_eval.scoring.levels", "score"),
            trust=_optional("connector_eval.scoring.trust_checks", "check"),
            fix_effort=_optional("connector_eval.scoring.fix_effort", "count_edits"),
        )
