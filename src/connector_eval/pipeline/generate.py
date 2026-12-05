"""Generate and repair: prompts that produce manifest YAML, and parsing of the reply."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml

from connector_eval.pipeline.prompts import render
from connector_eval.types import REPO_ROOT, ApiConfig, RunResult

REFERENCE_DIR = REPO_ROOT / "reference_connectors"
FEW_SHOT_K = 2
MAX_ERROR_CHARS = 1500  # per error message fed back to the model
MAX_ERRORS = 5


def select_few_shot(
    cfg: ApiConfig, k: int = FEW_SHOT_K, reference_dir: Path = REFERENCE_DIR
) -> list[Path]:
    """Pick up to k reference manifests, never the target's own (DD-21)."""
    paths = sorted(Path(reference_dir).glob("*.yaml"))
    return [p for p in paths if p.stem != cfg.name][:k]


def _examples_block(example_paths: list[Path]) -> str:
    if not example_paths:
        return ""
    parts = ["\nExamples of working manifests for OTHER APIs (adapt, don't copy):\n"]
    for path in example_paths:
        parts.append(f"Example `{path.stem}`:\n```yaml\n{path.read_text().strip()}\n```\n")
    return "\n".join(parts)


def _target_values(cfg: ApiConfig) -> dict[str, Any]:
    """What the model is told about the target (DD-12)."""
    return {
        "endpoint": cfg.endpoint,
        "stream_name": cfg.stream_name,
        "page_size": cfg.page_size,
        "query_params": json.dumps(cfg.query_params) if cfg.query_params else "none",
    }


def generate_prompt(
    cfg: ApiConfig, docs_text: str, facts: dict[str, Any] | None, examples: list[Path]
) -> str:
    return render(
        "generate",
        **_target_values(cfg),
        facts=json.dumps(facts or {}, indent=2),
        examples=_examples_block(examples),
        docs=docs_text,
    )


def repair_feedback(run: RunResult, page_cap: int) -> str:
    """What a real user would see after running the connector. Never ground truth (DD-08)."""
    lines: list[str] = []
    if run.validation_error:
        lines.append("The manifest failed validation:")
        lines.append(run.validation_error[: MAX_ERROR_CHARS * 2])
        return "\n".join(lines)
    for message in run.error_messages[:MAX_ERRORS]:
        lines.append(f"ERROR: {message[:MAX_ERROR_CHARS]}")
    if run.hit_page_cap:
        lines.append(f"The read was stopped after {page_cap} requests (page cap) and never ended.")
    if run.hit_time_cap:
        lines.append("The read was stopped because it ran too long (time cap).")
    if not run.records and not run.error_messages:
        lines.append("The read finished without errors but returned 0 records.")
    lines.append(f"Records read: {len(run.records)}. HTTP requests made: {run.pages_fetched}.")
    return "\n".join(lines)


def repair_prompt(cfg: ApiConfig, docs_text: str, manifest_text: str, feedback: str) -> str:
    return render(
        "repair",
        **_target_values(cfg),
        feedback=feedback,
        manifest=manifest_text.strip(),
        docs=docs_text,
    )


def needs_repair(run: RunResult) -> bool:
    """Retry when the user would see a problem: invalid, errored, empty, or capped."""
    return bool(
        run.validation_error
        or run.error_messages
        or not run.records
        or run.hit_page_cap
        or run.hit_time_cap
    )


def extract_manifest_text(reply: str) -> str:
    """The YAML inside the first ```yaml (or plain ```) block, else the whole reply."""
    match = re.search(r"```(?:ya?ml)?\s*\n(.*?)```", reply, re.DOTALL)
    return (match.group(1) if match else reply).strip() + "\n"


def parse_manifest(text: str) -> tuple[dict[str, Any] | None, str | None]:
    """Returns (manifest, None) or (None, error) when the YAML doesn't parse to a mapping."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return None, f"YAML parse error: {exc}"
    if not isinstance(data, dict):
        kind = type(data).__name__
        return None, f"YAML parse error: expected a mapping at the top level, got {kind}"
    return data, None
