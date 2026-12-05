"""One full trial end to end, offline: recorded LLM replies against a local stand-in API.

The first generated manifest uses the wrong auth header (401); the repair loop fixes it.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from connector_eval import cli
from connector_eval.models import ReplayModel
from connector_eval.pipeline import ScoringHooks, TrialSettings, run_trial
from connector_eval.results import ResultsStore
from connector_eval.types import REPO_ROOT, ApiConfig, GroundTruth, ScoreResult, TrustResult

FIXTURES = REPO_ROOT / "tests" / "fixtures" / "llm_responses"


def _config(base_url: str, tmp_path: Path) -> ApiConfig:
    cfg = ApiConfig.load(REPO_ROOT / "apis" / "mock_billing.yaml")
    docs = tmp_path / "mock_billing_docs.md"
    docs.write_text(
        (FIXTURES / "mock_billing_docs.md").read_text().replace("__BASE_URL__", base_url)
    )
    expected = dataclasses.replace(cfg.expected, base_url=base_url)
    return dataclasses.replace(cfg, docs_path=str(docs), expected=expected)


def _ground_truth() -> GroundTruth:
    ids = [f"pat_{i:04d}" for i in range(1, 24)]
    return GroundTruth(
        api_name="mock_billing",
        ids=ids,
        count=23,
        pages_expected=5,
        spot_checks={"pat_0003": {"amount_minor": 1003}},
        required_fields={"patron_ref": "string", "amount_minor": "integer"},
        collected_at="2026-01-01T00:00:00Z",
    )


def _stub_score(run, gt, cfg, manifest) -> ScoreResult:
    """Tiny stand-in for connector_eval.scoring.levels.score (tests only)."""
    ids = sorted(r.get("patron_ref") for r in run.records)
    levels = {
        0: run.validation_error is None,
        1: run.ok and bool(run.records),
        2: run.ok and bool(run.records),
        3: run.ok and ids == sorted(gt.ids) and not run.hit_page_cap,
    }
    reached = max([lvl for lvl, ok in levels.items() if ok], default=-1)
    reached = 0 if reached < 0 else reached
    causes = [] if levels[3] else (["auth"] if run.error_messages else ["other"])
    visibility = None if levels[3] else ("loud" if run.error_messages else "silent")
    return ScoreResult(reached, levels, causes, visibility)


def _stub_trust(run, cfg, manifest, facts) -> TrustResult:
    signals = {"suspicious_count": len(run.records) % cfg.page_size == 0}
    return TrustResult(signals, any(signals.values()))


STUB_HOOKS = ScoringHooks(score=_stub_score, trust=_stub_trust, fix_effort=lambda m, r: 0)


def test_full_trial_repairs_bad_first_attempt(billing_server, tmp_path):
    cfg = _config(billing_server, tmp_path)
    model = ReplayModel.from_file(
        FIXTURES / "mock_billing_repair.yaml", {"__BASE_URL__": billing_server}
    )
    store = ResultsStore(tmp_path / "results.duckdb")
    settings = TrialSettings(run_id="run_test", runs_dir=tmp_path / "runs")

    rows = run_trial(
        cfg, "replay", model, settings, store=store, ground_truth=_ground_truth(), hooks=STUB_HOOKS
    )

    # Attempt 1: wrong auth header -> loud 401 failure. Attempt 2: repaired -> Level 3.
    assert [r.attempt_number for r in rows] == [1, 2]
    first, second = rows
    assert first.level_reached == 0 and first.visibility == "loud"
    assert "401" in first.error_message
    assert second.level_reached == 3 and second.level_3 is True
    assert second.records_returned == 23
    assert second.pages_fetched == 5  # 23 records at page size 5
    assert second.facts_score == 1.0
    assert second.resolved_model_id == "replay-model-2026-01"
    assert second.trust_signals == {"suspicious_count": False} and second.flagged is False

    # The repair prompt carries the runtime error, never ground truth (DD-08).
    repair_prompt = model.prompts[2]
    assert "STAGE: repair" in repair_prompt and "401" in repair_prompt
    assert "pat_0023" not in repair_prompt and "23 records" not in repair_prompt

    # One DuckDB row per attempt.
    stored = store.attempts(trial_id=first.trial_id)
    assert [r["attempt_number"] for r in stored] == [1, 2]
    assert stored[1]["level_3"] is True and stored[0]["failure_causes"] == ["auth"]
    assert len(store.final_attempts()) == 1

    # Artifacts saved per attempt.
    trial_dir = tmp_path / "runs" / "run_test" / first.trial_id
    for name in [
        "docs.txt",
        "trial.json",
        "understand/prompt.md",
        "understand/facts.json",
        "attempt_1/manifest.yaml",
        "attempt_1/run.json",
        "attempt_2/feedback.txt",
        "attempt_2/prompt.md",
        "attempt_2/output.txt",
        "attempt_2/manifest.yaml",
    ]:
        assert (trial_dir / name).exists(), name
    run_json = json.loads((trial_dir / "attempt_2" / "run.json").read_text())
    assert (
        len(run_json["responses"]) == 5
        and run_json["responses"][-1]["body"]["more_available"] is False
    )


def test_trial_without_scoring_hooks_leaves_levels_empty(billing_server, tmp_path):
    cfg = _config(billing_server, tmp_path)
    model = ReplayModel.from_file(
        FIXTURES / "mock_billing_repair.yaml", {"__BASE_URL__": billing_server}
    )
    rows = run_trial(
        cfg, "replay", model, TrialSettings(run_id="r", runs_dir=tmp_path), hooks=ScoringHooks()
    )
    assert rows[-1].records_returned == 23 and rows[-1].level_reached is None


def test_provider_error_is_logged_separately(billing_server, tmp_path):
    cfg = _config(billing_server, tmp_path)
    model = ReplayModel([])  # no recorded replies: the first call raises ProviderError
    store = ResultsStore(tmp_path / "results.duckdb")
    rows = run_trial(
        cfg, "replay", model, TrialSettings(run_id="r", runs_dir=tmp_path), store=store
    )
    assert len(rows) == 1
    assert rows[0].failure_causes == ["provider_error"] and rows[0].level_reached is None


def test_cli_run_end_to_end(billing_server, tmp_path, monkeypatch):
    cfg = _config(billing_server, tmp_path)
    model = ReplayModel.from_file(
        FIXTURES / "mock_billing_repair.yaml", {"__BASE_URL__": billing_server}
    )
    monkeypatch.setattr(cli, "load_api", lambda name: cfg)
    monkeypatch.setattr(cli, "build_adapter", lambda spec, i, cache, prices=None: ("replay", model))
    db = tmp_path / "results.duckdb"
    result = CliRunner().invoke(
        cli.app,
        [
            "run",
            "--api",
            "mock_billing",
            "--model",
            "openai:x",
            "--results",
            str(db),
            "--runs-dir",
            str(tmp_path / "runs"),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "2 attempt(s)" in result.output and "23 records" in result.output
    assert len(ResultsStore(db).attempts()) == 2


@pytest.mark.parametrize("mode", ["few_shot"])
def test_few_shot_never_includes_own_reference(billing_server, tmp_path, monkeypatch, mode):
    refs = tmp_path / "refs"
    refs.mkdir()
    for name in ["mock_billing", "mock_crm", "mock_orders"]:
        (refs / f"{name}.yaml").write_text(f"# reference for {name}\nversion: 6.0.0\n")
    from connector_eval.pipeline import generate, trial

    monkeypatch.setattr(
        trial, "select_few_shot", lambda cfg: generate.select_few_shot(cfg, reference_dir=refs)
    )
    cfg = _config(billing_server, tmp_path)
    model = ReplayModel.from_file(
        FIXTURES / "mock_billing_repair.yaml", {"__BASE_URL__": billing_server}
    )
    rows = run_trial(
        cfg,
        "replay",
        model,
        TrialSettings(run_id="r", context_mode=mode, runs_dir=tmp_path),
        hooks=ScoringHooks(),
    )
    assert rows[0].few_shot_examples == ["mock_crm", "mock_orders"]
    assert "reference for mock_crm" in model.prompts[1]
    assert "reference for mock_billing" not in model.prompts[1]
