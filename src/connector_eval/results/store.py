"""DuckDB results store: one row per attempt (architecture §7)."""

from __future__ import annotations

import dataclasses
import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import duckdb

from connector_eval.types import REPO_ROOT

# CONNECTOR_EVAL_RESULTS overrides the location (docker-compose puts it on a volume).
DEFAULT_DB_PATH = Path(os.environ.get("CONNECTOR_EVAL_RESULTS") or REPO_ROOT / "results.duckdb")
TABLE = "attempts"


@dataclass
class AttemptRow:
    """One row of the results table. Field order and names match architecture §7."""

    run_id: str
    trial_id: str
    timestamp: datetime
    api_name: str
    api_group: str
    category: str
    is_mock: bool
    in_airbyte_catalog: bool
    model: str
    provider: str
    resolved_model_id: str | None
    temperature: float
    context_mode: str  # "zero_shot" or "few_shot"
    few_shot_examples: list[str]
    docs_format: str
    spec_tokens: int
    repeat_index: int
    attempt_number: int  # 1 = first generation, 2.. = repairs
    prompt_version: str
    cdk_version: str
    manifest_path: str | None
    facts_score: float | None
    level_reached: int | None  # None when not scored (no ground truth / provider error)
    level_0: bool | None
    level_1: bool | None
    level_2: bool | None
    level_3: bool | None
    failure_causes: list[str]  # may include "provider_error" (kept apart from connector causes)
    visibility: str | None
    error_message: str | None
    records_returned: int
    records_expected: int | None
    pages_fetched: int
    hit_page_cap: bool
    trust_signals: dict[str, bool] = field(default_factory=dict)
    flagged: bool | None = None
    fix_effort_edits: int | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    est_cost_usd: float = 0.0  # list price
    latency_seconds: float = 0.0


# DuckDB column types, in the same order as AttemptRow.
COLUMN_TYPES: dict[str, str] = {
    "run_id": "VARCHAR",
    "trial_id": "VARCHAR",
    "timestamp": "TIMESTAMP",
    "api_name": "VARCHAR",
    "api_group": "VARCHAR",
    "category": "VARCHAR",
    "is_mock": "BOOLEAN",
    "in_airbyte_catalog": "BOOLEAN",
    "model": "VARCHAR",
    "provider": "VARCHAR",
    "resolved_model_id": "VARCHAR",
    "temperature": "DOUBLE",
    "context_mode": "VARCHAR",
    "few_shot_examples": "VARCHAR[]",
    "docs_format": "VARCHAR",
    "spec_tokens": "INTEGER",
    "repeat_index": "INTEGER",
    "attempt_number": "INTEGER",
    "prompt_version": "VARCHAR",
    "cdk_version": "VARCHAR",
    "manifest_path": "VARCHAR",
    "facts_score": "DOUBLE",
    "level_reached": "INTEGER",
    "level_0": "BOOLEAN",
    "level_1": "BOOLEAN",
    "level_2": "BOOLEAN",
    "level_3": "BOOLEAN",
    "failure_causes": "VARCHAR[]",
    "visibility": "VARCHAR",
    "error_message": "VARCHAR",
    "records_returned": "INTEGER",
    "records_expected": "INTEGER",
    "pages_fetched": "INTEGER",
    "hit_page_cap": "BOOLEAN",
    "trust_signals": "JSON",  # {"signal_name": fired, ...}
    "flagged": "BOOLEAN",
    "fix_effort_edits": "INTEGER",
    "tokens_in": "INTEGER",
    "tokens_out": "INTEGER",
    "est_cost_usd": "DOUBLE",
    "latency_seconds": "DOUBLE",
}
COLUMNS = list(COLUMN_TYPES)

assert COLUMNS == [f.name for f in dataclasses.fields(AttemptRow)], "keep columns in sync"


class ResultsStore:
    """Small wrapper around one DuckDB file. Opens a connection per call, so it's safe to
    keep the object around while the Review Console reads the same file."""

    def __init__(self, path: str | Path = DEFAULT_DB_PATH) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            columns = ", ".join(f"{name} {typ}" for name, typ in COLUMN_TYPES.items())
            con.execute(f"CREATE TABLE IF NOT EXISTS {TABLE} ({columns})")

    def _connect(self) -> duckdb.DuckDBPyConnection:
        return duckdb.connect(str(self.path))

    def write(self, row: AttemptRow) -> None:
        values = dataclasses.asdict(row)
        values["trust_signals"] = json.dumps(values["trust_signals"])
        placeholders = ", ".join("?" for _ in COLUMNS)
        with self._connect() as con:
            con.execute(
                f"INSERT INTO {TABLE} ({', '.join(COLUMNS)}) VALUES ({placeholders})",
                [values[c] for c in COLUMNS],
            )

    def query(self, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
        """Run any SQL and return rows as dicts. The table is called `attempts`."""
        with self._connect() as con:
            cursor = con.execute(sql, params or [])
            names = [d[0] for d in cursor.description]
            return [dict(zip(names, r, strict=True)) for r in cursor.fetchall()]

    def attempts(self, **filters: Any) -> list[dict[str, Any]]:
        """All rows, optionally filtered by exact column values, e.g. `attempts(api_name="x")`."""
        unknown = set(filters) - set(COLUMNS)
        if unknown:
            raise ValueError(f"unknown columns: {sorted(unknown)}")
        where = " AND ".join(f"{k} = ?" for k in filters)
        sql = f"SELECT * FROM {TABLE}" + (f" WHERE {where}" if where else "")
        sql += " ORDER BY timestamp, trial_id, attempt_number"
        rows = self.query(sql, list(filters.values()))
        for row in rows:
            if isinstance(row.get("trust_signals"), str):
                row["trust_signals"] = json.loads(row["trust_signals"])
        return rows

    def final_attempts(self) -> list[dict[str, Any]]:
        """The last attempt of every trial: what the headline results are computed from."""
        return self.query(
            f"SELECT * FROM {TABLE} QUALIFY attempt_number = "
            f"max(attempt_number) OVER (PARTITION BY run_id, trial_id) ORDER BY trial_id"
        )
