"""Shared data contracts. Every module talks to the others through these types.

Change a type here only with care: the pipeline, scorer, results store and console all use them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]

PaginationStyle = Literal["none", "offset", "page_number", "cursor", "link_header"]
ApiGroup = Literal["well_known", "long_tail", "mock"]
Visibility = Literal["loud", "silent"]
FailureCause = Literal[
    "auth",
    "pagination",
    "record_selection",
    "schema",
    "value_mapping",
    "invalid_yaml",
    "schema_version_drift",
    "hallucinated_field",
    "docs_mismatch",
    "other",
]


@dataclass
class ExpectedFacts:
    """What a careful engineer would extract from the docs. Used to score the Understand step."""

    base_url: str
    auth_type: Literal["none", "api_key_header", "bearer", "basic"]
    pagination_style: PaginationStyle
    record_path: list[str]  # e.g. ["data"]; [] means the response body is the list
    primary_key: str  # field holding the record ID
    auth_header: str | None = None  # e.g. "X-Api-Key" for api_key_header
    cursor_field: str | None = None  # response field holding the next cursor/token


@dataclass
class ApiConfig:
    """One eval target, loaded from apis/<name>.yaml."""

    name: str
    group: ApiGroup
    category: str  # payments, crm, support, ecommerce, dev_tools, internal, billing
    is_mock: bool
    in_airbyte_catalog: bool
    docs_path: str  # repo-relative path to the trimmed docs given to the model
    endpoint: str  # target endpoint path, e.g. "/v1/customers" (DD-12: given to the model)
    stream_name: str
    page_size: int  # forced small page size (DD-18)
    query_params: dict[str, Any]  # fixed params that bound the query
    expected: ExpectedFacts
    secret_env: str | None = None  # env var holding the API key/token, None for no auth
    notes: str = ""

    @classmethod
    def load(cls, path: str | Path) -> ApiConfig:
        raw = yaml.safe_load(Path(path).read_text())
        raw["expected"] = ExpectedFacts(**raw["expected"])
        return cls(**raw)

    @property
    def reference_manifest_path(self) -> Path:
        return REPO_ROOT / "reference_connectors" / f"{self.name}.yaml"

    @property
    def ground_truth_path(self) -> Path:
        return REPO_ROOT / "ground_truth" / f"{self.name}.json"


def load_all_configs(apis_dir: str | Path = REPO_ROOT / "apis") -> list[ApiConfig]:
    return [ApiConfig.load(p) for p in sorted(Path(apis_dir).glob("*.yaml"))]


@dataclass
class GroundTruth:
    """Independently collected answer key for one target (ground_truth/<name>.json)."""

    api_name: str
    ids: list[str]  # expected record IDs, in any order (compared as a multiset)
    count: int
    pages_expected: int  # must be >= 3 (DD-18)
    spot_checks: dict[str, dict[str, Any]]  # record_id -> {field: expected value}
    required_fields: dict[str, str]  # field -> JSON type ("string", "integer", ...)
    collected_at: str  # ISO timestamp


@dataclass
class RunResult:
    """What happened when a manifest was executed by the pinned Airbyte CDK."""

    records: list[dict[str, Any]]
    error_messages: list[str]  # error-level traces/logs from the Airbyte message stream
    pages_fetched: int  # number of HTTP requests made for the stream
    hit_page_cap: bool
    hit_time_cap: bool
    wall_seconds: float
    responses: list[dict[str, Any]] = field(default_factory=list)  # raw page bodies/headers
    validation_error: str | None = None  # set when the manifest failed static validation

    @property
    def ok(self) -> bool:
        return self.validation_error is None and not self.error_messages


@dataclass
class Completion:
    """One LLM call."""

    text: str
    model: str
    provider: str
    resolved_model_id: str
    tokens_in: int
    tokens_out: int
    latency_seconds: float
    est_cost_usd: float = 0.0


@dataclass
class ScoreResult:
    level_reached: int  # 0..3
    levels: dict[int, bool]  # {0: passed?, 1: ..., 2: ..., 3: ...}
    failure_causes: list[FailureCause]
    visibility: Visibility | None  # None when Level 3 passed
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class TrustResult:
    signals: dict[str, bool]  # signal name -> fired
    flagged: bool
    details: dict[str, Any] = field(default_factory=dict)
