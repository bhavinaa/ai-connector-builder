"""Run one trial: ingest -> understand -> generate -> validate/run -> repair, then log.

A trial is one target x model x context mode x repeat. Every attempt (the first generation
and each repair) becomes one row in the results store, and every prompt, raw reply, manifest
and run summary is saved under runs/<run_id>/<trial_id>/.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

from connector_eval.models.base import TEMPERATURE, ModelAdapter, ProviderError
from connector_eval.pipeline.generate import (
    extract_manifest_text,
    generate_prompt,
    needs_repair,
    parse_manifest,
    repair_feedback,
    repair_prompt,
    select_few_shot,
)
from connector_eval.pipeline.hooks import ScoringHooks
from connector_eval.pipeline.ingest import load_docs
from connector_eval.pipeline.prompts import PROMPT_VERSION
from connector_eval.pipeline.understand import parse_facts, score_facts, understand_prompt
from connector_eval.results.store import AttemptRow, ResultsStore
from connector_eval.runner import DEFAULT_PAGE_CAP, DEFAULT_TIME_CAP_SECONDS, run_manifest
from connector_eval.types import REPO_ROOT, ApiConfig, Completion, GroundTruth, RunResult

MAX_ATTEMPTS = 3  # first generation + up to 2 repairs (DD-08)
MOCK_API_KEY = "test-key"  # mock_api/CONTRACT.md
DEFAULT_RUNS_DIR = REPO_ROOT / "runs"
CDK_VERSION = version("airbyte-cdk")
CONTEXT_MODES = ("zero_shot", "few_shot")


class MissingSecretError(RuntimeError):
    """The target's API key env var isn't set. Raised before any LLM call is made."""


@dataclass
class TrialSettings:
    run_id: str
    context_mode: str = "zero_shot"
    repeat_index: int = 0
    max_attempts: int = MAX_ATTEMPTS
    page_cap: int = DEFAULT_PAGE_CAP
    time_cap_seconds: float = DEFAULT_TIME_CAP_SECONDS
    runs_dir: Path = DEFAULT_RUNS_DIR


def user_config_for(cfg: ApiConfig) -> dict[str, Any]:
    """The connector's user config: `{"api_key": ...}` from the env var, or the mock key."""
    if cfg.is_mock or not cfg.secret_env:
        return {"api_key": MOCK_API_KEY}
    key = os.environ.get(cfg.secret_env)
    if not key:
        raise MissingSecretError(f"{cfg.secret_env} is not set (needed for {cfg.name})")
    return {"api_key": key}


def load_ground_truth(cfg: ApiConfig) -> GroundTruth | None:
    path = cfg.ground_truth_path
    if not path.exists():
        return None
    return GroundTruth(**json.loads(path.read_text()))


def load_reference(cfg: ApiConfig) -> dict | None:
    path = cfg.reference_manifest_path
    return yaml.safe_load(path.read_text()) if path.exists() else None


def make_trial_id(api: str, provider: str, model: str, context_mode: str, repeat_index: int) -> str:
    """Readable and unique: the slug is for people, the short hash keeps ids distinct."""
    model_slug = re.sub(r"[^A-Za-z0-9.-]+", "-", model).strip("-")
    digest = hashlib.sha256(f"{provider}:{model}".encode()).hexdigest()[:6]
    return f"{api}__{provider}-{model_slug}-{digest}__{context_mode}__r{repeat_index}"


class _TrialFiles:
    """Writes artifacts to runs/<run_id>/<trial_id>/."""

    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir(parents=True, exist_ok=True)

    def write(self, relative: str, content: str) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path


def _run_summary(run: RunResult) -> dict[str, Any]:
    """Run details for the artifact folder (records preview, not every record)."""
    return {
        # A capped read was cut short, so it isn't a successful read.
        "ok": run.ok and not run.hit_page_cap and not run.hit_time_cap,
        "validation_error": run.validation_error,
        "error_messages": run.error_messages,
        "records_returned": len(run.records),
        "records_preview": run.records[:10],
        "pages_fetched": run.pages_fetched,
        "hit_page_cap": run.hit_page_cap,
        "hit_time_cap": run.hit_time_cap,
        "wall_seconds": round(run.wall_seconds, 3),
        "responses": run.responses,
    }


def run_trial(
    cfg: ApiConfig,
    model: str,
    adapter: ModelAdapter,
    settings: TrialSettings,
    store: ResultsStore | None = None,
    ground_truth: GroundTruth | None = None,
    hooks: ScoringHooks | None = None,
    user_config: dict[str, Any] | None = None,
) -> list[AttemptRow]:
    """Run one trial and return its attempt rows (also written to `store` if given).

    `ground_truth`, `hooks` and `user_config` default to the target's files, the real
    scoring functions and `user_config_for(cfg)`; tests pass their own.
    """
    if settings.context_mode not in CONTEXT_MODES:
        raise ValueError(f"context_mode must be one of {CONTEXT_MODES}")
    user_config = user_config if user_config is not None else user_config_for(cfg)
    ground_truth = ground_truth if ground_truth is not None else load_ground_truth(cfg)
    hooks = hooks or ScoringHooks.load()
    reference = load_reference(cfg)

    trial_id = make_trial_id(
        cfg.name, adapter.provider, model, settings.context_mode, settings.repeat_index
    )
    files = _TrialFiles(Path(settings.runs_dir) / settings.run_id / trial_id)
    docs = load_docs(cfg)
    files.write("docs.txt", docs.text)

    examples = select_few_shot(cfg) if settings.context_mode == "few_shot" else []
    example_names = [p.stem for p in examples]
    files.write(
        "trial.json",
        json.dumps(
            {
                "trial_id": trial_id,
                "api": cfg.name,
                "model": model,
                "provider": adapter.provider,
                "context_mode": settings.context_mode,
                "repeat_index": settings.repeat_index,
                "few_shot_examples": example_names,
                "prompt_version": PROMPT_VERSION,
                "cdk_version": CDK_VERSION,
                "docs_format": docs.format,
            },
            indent=2,
        ),
    )

    def new_row(attempt: int, completion: Completion | None) -> AttemptRow:
        return AttemptRow(
            run_id=settings.run_id,
            trial_id=trial_id,
            timestamp=datetime.now(UTC).replace(tzinfo=None),
            api_name=cfg.name,
            api_group=cfg.group,
            category=cfg.category,
            is_mock=cfg.is_mock,
            in_airbyte_catalog=cfg.in_airbyte_catalog,
            model=model,
            provider=adapter.provider,
            resolved_model_id=completion.resolved_model_id if completion else None,
            temperature=TEMPERATURE,
            context_mode=settings.context_mode,
            few_shot_examples=example_names,
            docs_format=docs.format,
            spec_tokens=docs.tokens,
            repeat_index=settings.repeat_index,
            attempt_number=attempt,
            prompt_version=PROMPT_VERSION,
            cdk_version=CDK_VERSION,
            manifest_path=None,
            facts_score=facts_score,
            level_reached=None,
            level_0=None,
            level_1=None,
            level_2=None,
            level_3=None,
            failure_causes=[],
            visibility=None,
            error_message=None,
            records_returned=0,
            records_expected=ground_truth.count if ground_truth else None,
            pages_fetched=0,
            hit_page_cap=False,
            tokens_in=completion.tokens_in if completion else 0,
            tokens_out=completion.tokens_out if completion else 0,
            est_cost_usd=completion.est_cost_usd if completion else 0.0,
            latency_seconds=completion.latency_seconds if completion else 0.0,
        )

    rows: list[AttemptRow] = []

    def provider_failure(attempt: int, exc: ProviderError) -> list[AttemptRow]:
        row = new_row(attempt, None)
        row.failure_causes = ["provider_error"]
        row.error_message = f"provider_error: {exc}"
        files.write(f"attempt_{attempt}/provider_error.txt", str(exc))
        _save(store, row, rows)
        return rows

    # --- Understand -------------------------------------------------------------------
    facts_score: float | None = None
    prompt = understand_prompt(cfg, docs.text)
    files.write("understand/prompt.md", prompt)
    try:
        understand_completion = adapter.complete(prompt, model)
    except ProviderError as exc:
        return provider_failure(1, exc)
    files.write("understand/output.txt", understand_completion.text)
    facts = parse_facts(understand_completion.text)
    facts_score, per_fact = score_facts(facts, cfg.expected)
    files.write(
        "understand/facts.json",
        json.dumps({"facts": facts, "facts_score": facts_score, "per_fact": per_fact}, indent=2),
    )

    # --- Generate, then repair until it works or attempts run out ---------------------
    manifest_text = ""
    run: RunResult | None = None
    for attempt in range(1, settings.max_attempts + 1):
        folder = f"attempt_{attempt}"
        if attempt == 1:
            prompt = generate_prompt(cfg, docs.text, facts, examples)
        else:
            assert run is not None
            feedback = repair_feedback(run, settings.page_cap)
            files.write(f"{folder}/feedback.txt", feedback)
            prompt = repair_prompt(cfg, docs.text, manifest_text, feedback)
        files.write(f"{folder}/prompt.md", prompt)
        try:
            completion = adapter.complete(prompt, model)
        except ProviderError as exc:
            return provider_failure(attempt, exc)
        files.write(f"{folder}/output.txt", completion.text)

        manifest_text = extract_manifest_text(completion.text)
        manifest_path = files.write(f"{folder}/manifest.yaml", manifest_text)
        manifest, parse_error = parse_manifest(manifest_text)
        if manifest is None:
            run = RunResult([], [], 0, False, False, 0.0, validation_error=parse_error)
        else:
            run = run_manifest(
                manifest,
                user_config,
                page_cap=settings.page_cap,
                time_cap_seconds=settings.time_cap_seconds,
                allowed_hosts={urlsplit(cfg.expected.base_url).hostname},
            )
        files.write(f"{folder}/run.json", json.dumps(_run_summary(run), indent=2, default=str))

        row = new_row(attempt, completion)
        if attempt == 1:  # the understand call is charged to the first attempt
            row.tokens_in += understand_completion.tokens_in
            row.tokens_out += understand_completion.tokens_out
            row.est_cost_usd += understand_completion.est_cost_usd
            row.latency_seconds += understand_completion.latency_seconds
        row.manifest_path = str(manifest_path)
        row.records_returned = len(run.records)
        row.pages_fetched = run.pages_fetched
        row.hit_page_cap = run.hit_page_cap
        row.error_message = run.validation_error or ("\n".join(run.error_messages) or None)
        _apply_scoring(row, run, cfg, manifest or {}, facts, ground_truth, reference, hooks)
        row_json = json.dumps(dataclasses.asdict(row), default=str, indent=2)
        files.write(f"{folder}/row.json", row_json)
        _save(store, row, rows)

        if not needs_repair(run):
            break
    return rows


def _apply_scoring(
    row: AttemptRow,
    run: RunResult,
    cfg: ApiConfig,
    manifest: dict,
    facts: dict | None,
    ground_truth: GroundTruth | None,
    reference: dict | None,
    hooks: ScoringHooks,
) -> None:
    """Fill the level, trust and fix-effort columns using whichever hooks are available."""
    if hooks.score and ground_truth is not None:
        score = hooks.score(run, ground_truth, cfg, manifest)
        row.level_reached = score.level_reached
        row.level_0, row.level_1, row.level_2, row.level_3 = (score.levels.get(i) for i in range(4))
        row.failure_causes = list(score.failure_causes)
        row.visibility = score.visibility
    if hooks.trust and run.validation_error is None:
        trust = hooks.trust(run, cfg, manifest, facts)
        row.trust_signals = dict(trust.signals)
        row.flagged = trust.flagged
    if hooks.fix_effort and reference is not None and manifest:
        row.fix_effort_edits = hooks.fix_effort(manifest, reference)


def _save(store: ResultsStore | None, row: AttemptRow, rows: list[AttemptRow]) -> None:
    rows.append(row)
    if store is not None:
        store.write(row)
