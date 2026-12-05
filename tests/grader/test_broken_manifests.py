"""Test the tester (DD-28): known-bad manifests must get the grade we expect.

Each `tests/fixtures/broken_manifests/<target>/<case>.yaml` is run against the mock API and
scored. Its `<case>.expected.yaml` says what the grader must report: level, failure causes,
visibility, whether trust checks flag it, and which signals must fire. `control.yaml` is a
correct manifest and must reach Level 3 without being flagged.
"""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import pytest
import yaml

from connector_eval.scoring.levels import score
from connector_eval.scoring.trust_checks import check

from .conftest import API_KEY, DEFAULT_MOCK_URL, capture_http, load_config, load_ground_truth

CASES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "broken_manifests"
CASES = sorted(
    p for p in CASES_DIR.glob("*/*.yaml") if not p.name.endswith(".expected.yaml")
)


def _run(path: Path, mock_url: str):
    """Run one case manifest and return (manifest, run result)."""
    from connector_eval.runner import run_manifest

    text = path.read_text().replace(DEFAULT_MOCK_URL, mock_url)
    manifest = yaml.safe_load(text)
    with capture_http() as captured:
        run = run_manifest(manifest, {"api_key": API_KEY})
    if not run.responses:  # runner doesn't capture raw pages: use what we recorded
        run.responses = captured
        run.pages_fetched = run.pages_fetched or len(captured)
    return manifest, run


_cache: dict[Path, tuple] = {}


def _scored(path: Path, mock_url: str):
    """Run and grade a case once per test session (both tests below reuse it)."""
    if path not in _cache:
        target = path.parent.name
        cfg = load_config(target)
        gt = load_ground_truth(mock_url, target)
        manifest, run = _run(path, mock_url)
        result = score(run, gt, cfg, manifest)
        trust = check(run, cfg, manifest, asdict(cfg.expected))
        _cache[path] = (run, result, trust)
    return _cache[path]


def _expected(path: Path) -> dict:
    return yaml.safe_load(path.with_name(path.stem + ".expected.yaml").read_text())


def _case_id(path: Path) -> str:
    return f"{path.parent.name}/{path.stem}"


def test_every_case_has_an_expected_file():
    assert CASES, "no grader cases found"
    for path in CASES:
        assert path.with_name(path.stem + ".expected.yaml").exists(), path


def test_every_mock_has_a_control():
    targets = {p.parent.name for p in CASES}
    assert all((CASES_DIR / t / "control.yaml").exists() for t in targets)


@pytest.mark.parametrize("path", CASES, ids=_case_id)
def test_score_matches_expected(path: Path, mock_url: str):
    expected = _expected(path)
    run, result, _ = _scored(path, mock_url)
    context = f"details={result.details} errors={run.error_messages[:2]}"
    assert result.level_reached == expected["level"], context
    assert sorted(result.failure_causes) == sorted(expected["causes"]), context
    assert result.visibility == expected["visibility"], context


@pytest.mark.parametrize("path", CASES, ids=_case_id)
def test_trust_checks_match_expected(path: Path, mock_url: str):
    expected = _expected(path)
    _, _, trust = _scored(path, mock_url)
    fired = sorted(k for k, v in trust.signals.items() if v)
    for signal in expected["signals_must_fire"]:
        assert trust.signals[signal], f"{signal} did not fire; fired={fired}"
    assert trust.flagged == expected["flagged"], f"fired={fired} details={trust.details}"
