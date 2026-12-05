"""report.build on a small synthetic DuckDB (made by console/seed_demo.py)."""

import importlib.util
import json

import duckdb
import pytest

from connector_eval.report import build, load_final_attempts, trust_check_quality
from connector_eval.types import REPO_ROOT


def _seed_module():
    path = REPO_ROOT / "console" / "seed_demo.py"
    spec = importlib.util.spec_from_file_location("seed_demo", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def demo_db(tmp_path_factory):
    return _seed_module().seed(tmp_path_factory.mktemp("demo"))


def test_build_writes_charts_and_findings(demo_db, tmp_path):
    findings = build(demo_db, tmp_path)
    text = findings.read_text()
    for chart in ("level_funnel", "loud_vs_silent", "context_mode", "api_group", "trust_checks"):
        assert (tmp_path / f"{chart}.png").stat().st_size > 0
        assert f"({chart}.png)" in text
    assert "## Per API" in text and "mock_billing" in text
    assert "## Trust checks (H5)" in text


def test_only_final_attempts_are_counted(demo_db):
    df = load_final_attempts(demo_db)
    assert df["trial_id"].is_unique
    con = duckdb.connect(str(demo_db), read_only=True)
    trials = con.execute("SELECT count(DISTINCT trial_id) FROM attempts").fetchone()[0]
    con.close()
    assert len(df) == trials


def test_handles_json_text_causes_and_tiny_db(tmp_path):
    db = tmp_path / "tiny.duckdb"
    con = duckdb.connect(str(db))
    con.execute(
        "CREATE TABLE results (run_id VARCHAR, trial_id VARCHAR, attempt_number INTEGER, "
        "api_name VARCHAR, api_group VARCHAR, model VARCHAR, context_mode VARCHAR, "
        "level_reached INTEGER, level_0 BOOLEAN, failure_causes VARCHAR, visibility VARCHAR, "
        "trust_signals VARCHAR, flagged BOOLEAN, fix_effort_edits INTEGER)"
    )
    sig = json.dumps({"duplicates": True, "no_terminal_page": False})
    clean = json.dumps({"duplicates": False, "no_terminal_page": False})
    con.executemany(
        "INSERT INTO results VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            [
                "r",
                "t1",
                1,
                "a",
                "mock",
                "m1",
                "zero_shot",
                0,
                True,
                '["auth"]',
                "loud",
                clean,
                False,
                2,
            ],
            [
                "r",
                "t1",
                2,
                "a",
                "mock",
                "m1",
                "zero_shot",
                2,
                True,
                '["pagination"]',
                "silent",
                sig,
                True,
                1,
            ],
            [
                "r",
                "t2",
                1,
                "b",
                "well_known",
                "m1",
                "few_shot",
                3,
                True,
                "[]",
                None,
                clean,
                False,
                0,
            ],
        ],
    )
    con.close()
    df = load_final_attempts(db)
    assert sorted(df["level_reached"]) == [2, 3]
    assert df.loc[df["trial_id"] == "t1", "failure_causes"].iloc[0] == ["pagination"]
    tq = trust_check_quality(df).set_index("signal")
    assert tq.loc["duplicates", "precision"] == 1.0
    assert tq.loc["combined", "recall"] == 1.0
    assert build(db, tmp_path / "out").exists()


def test_seed_refuses_to_overwrite_real_results(tmp_path):
    con = duckdb.connect(str(tmp_path / "results.duckdb"))
    con.execute("CREATE TABLE attempts (run_id VARCHAR)")
    con.execute("INSERT INTO attempts VALUES ('real-run-1')")
    con.close()
    with pytest.raises(SystemExit, match="not a demo database"):
        _seed_module().seed(tmp_path)
    assert (tmp_path / "results.duckdb").exists()


def test_reseeding_a_demo_db_works(tmp_path):
    seed = _seed_module().seed
    seed(tmp_path)
    assert seed(tmp_path).exists()
