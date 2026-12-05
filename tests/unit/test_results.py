import re
from datetime import datetime

from connector_eval.results import COLUMNS, AttemptRow, ResultsStore
from connector_eval.types import REPO_ROOT


def _row(**overrides) -> AttemptRow:
    values = dict(
        run_id="run_1",
        trial_id="t1",
        timestamp=datetime(2026, 1, 1),
        api_name="mock_billing",
        api_group="mock",
        category="payments",
        is_mock=True,
        in_airbyte_catalog=False,
        model="m",
        provider="replay",
        resolved_model_id="m-1",
        temperature=0.2,
        context_mode="zero_shot",
        few_shot_examples=[],
        docs_format="markdown",
        spec_tokens=100,
        repeat_index=0,
        attempt_number=1,
        prompt_version="v1",
        cdk_version="7.49.0",
        manifest_path="runs/x.yaml",
        facts_score=1.0,
        level_reached=1,
        level_0=True,
        level_1=True,
        level_2=False,
        level_3=False,
        failure_causes=["value_mapping"],
        visibility="silent",
        error_message=None,
        records_returned=23,
        records_expected=23,
        pages_fetched=5,
        hit_page_cap=False,
        trust_signals={"duplicates": False},
        flagged=False,
        fix_effort_edits=1,
        tokens_in=10,
        tokens_out=20,
        est_cost_usd=0.001,
        latency_seconds=1.5,
    )
    values.update(overrides)
    return AttemptRow(**values)


def test_columns_match_architecture_doc():
    """The table has exactly the columns listed in docs/architecture.md §7."""
    text = (REPO_ROOT / "docs" / "architecture.md").read_text()
    section = text.split("## 7. Results schema")[1].split("## 8.")[0]
    block = section.split("`")[1]
    names = []
    for part in block.replace("\n", " ").split(","):
        part = re.sub(r"\(.*?\)", "", part).strip()
        if part == "level_0..level_3":
            names += ["level_0", "level_1", "level_2", "level_3"]
        elif part:
            names.append(part)
    assert COLUMNS == names


def test_write_and_query_round_trip(tmp_path):
    store = ResultsStore(tmp_path / "r.duckdb")
    store.write(_row())
    store.write(_row(attempt_number=2, level_reached=3, level_3=True, failure_causes=[]))
    store.write(_row(trial_id="t2"))

    rows = store.attempts(trial_id="t1")
    assert [r["attempt_number"] for r in rows] == [1, 2]
    assert rows[0]["failure_causes"] == ["value_mapping"]
    assert rows[0]["trust_signals"] == {"duplicates": False}

    finals = store.final_attempts()
    assert [(r["trial_id"], r["attempt_number"]) for r in finals] == [("t1", 2), ("t2", 1)]
    assert store.query("SELECT count(*) AS n FROM attempts")[0]["n"] == 3
