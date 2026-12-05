"""Create a synthetic results.duckdb + runs/ folder so the report and console can be shown
before real trials exist.

    python console/seed_demo.py --out .cache/demo

The numbers are made up (seeded, so the same every time). Manifests for the mock targets are
the grader fixtures in tests/fixtures/broken_manifests, so the console shows real YAML.
"""

from __future__ import annotations

import argparse
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

import duckdb
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "broken_manifests"

# Columns of the attempts table (docs/architecture.md §7), with DuckDB types.
ATTEMPT_COLUMNS = {
    "run_id": "VARCHAR", "trial_id": "VARCHAR", "timestamp": "TIMESTAMP",
    "api_name": "VARCHAR", "api_group": "VARCHAR", "category": "VARCHAR",
    "is_mock": "BOOLEAN", "in_airbyte_catalog": "BOOLEAN", "model": "VARCHAR",
    "provider": "VARCHAR", "resolved_model_id": "VARCHAR", "temperature": "DOUBLE",
    "context_mode": "VARCHAR", "few_shot_examples": "VARCHAR", "docs_format": "VARCHAR",
    "spec_tokens": "INTEGER", "repeat_index": "INTEGER", "attempt_number": "INTEGER",
    "prompt_version": "VARCHAR", "cdk_version": "VARCHAR", "manifest_path": "VARCHAR",
    "facts_score": "DOUBLE", "level_reached": "INTEGER", "level_0": "BOOLEAN",
    "level_1": "BOOLEAN", "level_2": "BOOLEAN", "level_3": "BOOLEAN",
    "failure_causes": "VARCHAR[]", "visibility": "VARCHAR", "error_message": "VARCHAR",
    "records_returned": "INTEGER", "records_expected": "INTEGER", "pages_fetched": "INTEGER",
    "hit_page_cap": "BOOLEAN", "trust_signals": "VARCHAR", "flagged": "BOOLEAN",
    "fix_effort_edits": "INTEGER", "tokens_in": "INTEGER", "tokens_out": "INTEGER",
    "est_cost_usd": "DOUBLE", "latency_seconds": "DOUBLE",
}

TARGETS = [  # (name, group, category, in_airbyte_catalog, records)
    ("stripe", "well_known", "payments", True, 30),
    ("hubspot", "well_known", "crm", True, 25),
    ("github", "well_known", "dev_tools", True, 40),
    ("lemon_squeezy", "long_tail", "payments", False, 18),
    ("attio", "long_tail", "crm", False, 22),
    ("mock_billing", "mock", "payments", False, 23),
    ("mock_crm", "mock", "crm", False, 17),
    ("mock_orders", "mock", "ecommerce", False, 26),
    ("mock_tickets", "mock", "support", False, 31),
    ("mock_internal", "mock", "internal", False, 20),
]
MODELS = [("llama-3.3-70b", "groq"), ("qwen-2.5-coder-32b", "openrouter"),
          ("gpt-4o-mini", "openai")]
SIGNALS = ["pagination_expected_but_absent", "no_terminal_page", "suspicious_count",
           "total_mismatch", "duplicates", "facts_manifest_disagree", "schema_mismatch"]

# Outcome templates: (level, causes, visibility, signals that fire, fixture case to show).
OUTCOMES = [
    (3, [], None, [], "control"),
    (2, ["pagination"], "silent", ["pagination_expected_but_absent", "no_terminal_page",
                                   "suspicious_count"], "no_paginator"),
    (2, ["pagination"], "silent", ["duplicates"], "overlapping_cursor"),
    (1, ["value_mapping"], "silent", [], "ms_as_seconds"),
    (1, ["schema", "value_mapping"], "silent", ["schema_mismatch"], "amount_units"),
    (1, ["record_selection"], "silent", ["facts_manifest_disagree"], "wrong_record_path"),
    (0, ["auth"], "loud", [], "wrong_auth_header"),
    (0, ["schema_version_drift"], "loud", [], "invalid_component"),
]


def _weights(group: str, model_idx: int, few_shot: bool) -> list[float]:
    """Make better models, few-shot and mock-vs-well-known differ a little, so charts show shape."""
    pass_w = 3.0 + model_idx + (1.5 if few_shot else 0) + {"well_known": 2, "long_tail": 0,
                                                          "mock": -0.5}[group]
    return [pass_w, 2, 1, 1, 1, 1, 1.2, 0.8]


def _manifest_for(api: str, case: str) -> dict:
    """A fixture manifest for mock targets, else a simple placeholder manifest."""
    for candidate in (FIXTURES / api / f"{case}.yaml", FIXTURES / api / "control.yaml"):
        if candidate.exists():
            return yaml.safe_load(candidate.read_text())
    for path in sorted(FIXTURES.glob(f"*/{case}.yaml")):
        manifest = yaml.safe_load(path.read_text())
        manifest["streams"][0]["name"] = api
        manifest["check"]["stream_names"] = [api]
        manifest["streams"][0]["retriever"]["requester"]["url_base"] = f"https://api.{api}.example"
        return manifest
    return {"version": "6.0.0", "type": "DeclarativeSource", "streams": []}


def _records(api: str, n: int) -> list[dict]:
    return [{"id": f"{api[:3]}_{i:04d}", "amount": 100 * i, "status": "active"}
            for i in range(1, n + 1)]


def _refuse_if_real_results(db_path: Path) -> None:
    """Only ever replace a DB this script made: never one holding real trial results."""
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        run_ids = {r[0] for r in con.execute("SELECT DISTINCT run_id FROM attempts").fetchall()}
    except duckdb.Error:
        run_ids = {"<no attempts table>"}
    finally:
        con.close()
    if run_ids - {"demo-run"}:
        raise SystemExit(f"{db_path} is not a demo database (runs: {sorted(run_ids)}); "
                         "pick another --out folder.")


def seed(out_dir: str | Path, seed_value: int = 7) -> Path:
    """Write <out_dir>/results.duckdb and <out_dir>/runs/. Returns the DB path."""
    rng = random.Random(seed_value)
    out = Path(out_dir)
    runs = out / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    db_path = out / "results.duckdb"
    if db_path.exists():
        _refuse_if_real_results(db_path)
        db_path.unlink()

    run_id = "demo-run"
    start = datetime(2026, 12, 1, 9, 0, 0)
    rows = []
    for api, group, category, in_catalog, n_records in TARGETS:
        for model_idx, (model, provider) in enumerate(MODELS):
            for mode in ("zero_shot", "few_shot"):
                for repeat in range(3):
                    trial_id = f"{api}__{model}__{mode}__r{repeat}"
                    final = rng.choices(OUTCOMES, _weights(group, model_idx,
                                                           mode == "few_shot"))[0]
                    # Loud first attempts get repaired sometimes: log 1-3 attempts per trial.
                    n_attempts = 1 if final[0] == 3 and rng.random() < 0.6 else rng.randint(1, 3)
                    for attempt in range(1, n_attempts + 1):
                        is_final = attempt == n_attempts
                        level, causes, vis, fired, case = final if is_final else OUTCOMES[7]
                        trial_dir = runs / run_id / trial_id / f"attempt_{attempt}"
                        trial_dir.mkdir(parents=True, exist_ok=True)
                        manifest_file = trial_dir / "manifest.yaml"
                        manifest_file.write_text(yaml.safe_dump(_manifest_for(api, case),
                                                                sort_keys=False))
                        returned = {3: n_records, 2: 5, 1: n_records, 0: 0}[level]
                        recs = _records(api, returned)
                        (trial_dir / "records.jsonl").write_text(
                            "".join(json.dumps(r) + "\n" for r in recs))
                        signals = {s: s in fired for s in SIGNALS}
                        if level == 3 and rng.random() < 0.1:  # an occasional false alarm
                            signals["suspicious_count"] = True
                        rows.append({
                            "run_id": run_id, "trial_id": trial_id,
                            "timestamp": start + timedelta(minutes=len(rows)),
                            "api_name": api, "api_group": group, "category": category,
                            "is_mock": group == "mock", "in_airbyte_catalog": in_catalog,
                            "model": model, "provider": provider,
                            "resolved_model_id": f"{model}-2026-11", "temperature": 0.2,
                            "context_mode": mode,
                            "few_shot_examples": "mock_crm,mock_tickets" if mode == "few_shot"
                            else "", "docs_format": "markdown" if group == "mock" else "openapi",
                            "spec_tokens": rng.randint(1500, 9000), "repeat_index": repeat,
                            "attempt_number": attempt, "prompt_version": "v1",
                            "cdk_version": "7.49.0",
                            "manifest_path": str(manifest_file.relative_to(out)),
                            "facts_score": round(rng.uniform(0.5, 1.0), 2),
                            "level_reached": level, "level_0": level > 0 or causes == ["auth"],
                            "level_1": level >= 1, "level_2": level >= 2, "level_3": level == 3,
                            "failure_causes": causes, "visibility": vis,
                            "error_message": "HTTP 401 Unauthorized" if causes == ["auth"]
                            else None,
                            "records_returned": returned, "records_expected": n_records,
                            "pages_fetched": max(1, -(-returned // 5)),
                            "hit_page_cap": False, "trust_signals": json.dumps(signals),
                            "flagged": any(signals.values()),
                            "fix_effort_edits": 0 if level == 3 else rng.randint(1, 6),
                            "tokens_in": rng.randint(2000, 12000),
                            "tokens_out": rng.randint(300, 1500),
                            "est_cost_usd": round(rng.uniform(0, 0.02), 4),
                            "latency_seconds": round(rng.uniform(2, 30), 1),
                        })

    con = duckdb.connect(str(db_path))
    cols = ", ".join(f"{name} {kind}" for name, kind in ATTEMPT_COLUMNS.items())
    con.execute(f"CREATE TABLE attempts ({cols})")
    placeholders = ", ".join("?" for _ in ATTEMPT_COLUMNS)
    con.executemany(f"INSERT INTO attempts VALUES ({placeholders})",
                    [[row[c] for c in ATTEMPT_COLUMNS] for row in rows])
    con.close()
    return db_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(REPO_ROOT / ".cache" / "demo"))
    args = parser.parse_args()
    print(f"Wrote {seed(args.out)}")


if __name__ == "__main__":
    main()
