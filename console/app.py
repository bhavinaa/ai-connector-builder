"""Connector Review Console (DD-26): review one generated connector at a time.

    streamlit run console/app.py -- --demo                 # synthetic demo data
    streamlit run console/app.py -- --db results.duckdb    # real results

Shows the manifest, the level it reached, trust flags in plain English and a records preview,
and lets a reviewer approve it or send it to a human. Decisions go to a `review_decisions`
table in the same DuckDB file.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "console"))

from connector_eval.report import load_final_attempts  # noqa: E402
from connector_eval.scoring.trust_checks import SIGNAL_TEXT  # noqa: E402

DEMO_DIR = REPO_ROOT / ".cache" / "demo"
LEVEL_TEXT = {
    0: "Level 0: the connector did not run (invalid manifest or the read errored).",
    1: "Level 1: runs and returns records, but fields or values are wrong.",
    2: "Level 2: fields and values look right, but the set of records is wrong.",
    3: "Level 3: exactly the right records across every page.",
}
DECISIONS_DDL = """
CREATE TABLE IF NOT EXISTS review_decisions (
    decided_at TIMESTAMP, run_id VARCHAR, trial_id VARCHAR, attempt_number INTEGER,
    api_name VARCHAR, decision VARCHAR, reviewer VARCHAR, note VARCHAR,
    flagged BOOLEAN, level_reached INTEGER
)
"""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(REPO_ROOT / "results.duckdb"))
    parser.add_argument("--runs", default=None, help="folder that manifest paths are relative to")
    parser.add_argument("--demo", action="store_true", help="use (and create) synthetic demo data")
    args, _ = parser.parse_known_args(sys.argv[1:])
    return args


def resolve(path: str | None, *bases: Path) -> Path | None:
    """Find a file stored as an absolute path or relative to one of `bases`."""
    if not path:
        return None
    p = Path(path)
    for candidate in [p, *(b / p for b in bases)]:
        if candidate.exists():
            return candidate
    return None


@st.cache_data
def load_attempts(db_path: str) -> pd.DataFrame:
    """Every attempt (not only final ones), so the reviewer can step through repairs."""
    con = duckdb.connect(db_path, read_only=True)
    try:
        df = con.execute("SELECT * FROM attempts ORDER BY trial_id, attempt_number").df()
    finally:
        con.close()
    final = load_final_attempts(db_path)[["trial_id", "attempt_number"]]
    df["is_final"] = df.set_index(["trial_id", "attempt_number"]).index.isin(
        final.set_index(["trial_id", "attempt_number"]).index
    )
    return df


def signals_of(row: pd.Series) -> dict[str, bool]:
    raw = row.get("trust_signals")
    if isinstance(raw, str):
        raw = json.loads(raw or "{}")
    return {k: bool(v) for k, v in dict(raw or {}).items()}


def causes_of(row: pd.Series) -> list[str]:
    raw = row.get("failure_causes")
    if isinstance(raw, str):
        raw = json.loads(raw or "[]")
    return [str(c) for c in (raw if raw is not None else [])]


def read_records(manifest_file: Path | None, limit: int = 50) -> pd.DataFrame | None:
    """Records saved next to the manifest (records.jsonl or records.json), if any."""
    if manifest_file is None:
        return None
    for name in ("records.jsonl", "records.json"):
        f = manifest_file.parent / name
        if f.exists():
            if name.endswith(".jsonl"):
                rows = [json.loads(line) for line in f.read_text().splitlines()[:limit] if line]
            else:
                rows = json.loads(f.read_text())[:limit]
            return pd.json_normalize(rows)
    return None


def save_decision(db_path: str, row: pd.Series, decision: str, reviewer: str, note: str) -> None:
    con = duckdb.connect(db_path)
    try:
        con.execute(DECISIONS_DDL)
        con.execute(
            "INSERT INTO review_decisions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [datetime.now(UTC).replace(tzinfo=None), row["run_id"], row["trial_id"],
             int(row["attempt_number"]), row["api_name"], decision, reviewer, note,
             bool(row.get("flagged")), int(row["level_reached"])],
        )
    finally:
        con.close()


def past_decisions(db_path: str, trial_id: str) -> pd.DataFrame:
    con = duckdb.connect(db_path)
    try:
        con.execute(DECISIONS_DDL)
        return con.execute(
            "SELECT decided_at, attempt_number, decision, reviewer, note FROM review_decisions "
            "WHERE trial_id = ? ORDER BY decided_at DESC", [trial_id]
        ).df()
    finally:
        con.close()


def main() -> None:
    args = parse_args()
    st.set_page_config(page_title="Connector Review Console", layout="wide")
    db_path = args.db
    if args.demo:
        db_path = str(DEMO_DIR / "results.duckdb")
        if not Path(db_path).exists():
            from seed_demo import seed

            seed(DEMO_DIR)
    if not Path(db_path).exists():
        st.error(f"No results database at {db_path}. Run trials first, or start with --demo.")
        return
    bases = [Path(args.runs)] if args.runs else []
    bases += [Path(db_path).parent, REPO_ROOT, REPO_ROOT / "runs"]

    df = load_attempts(db_path)
    st.title("Connector Review Console")
    if args.demo:
        st.caption("Demo data: synthetic results from console/seed_demo.py, not real trials.")

    # --- pick a connector ---
    with st.sidebar:
        st.header("Pick a connector")
        api = st.selectbox("Target API", sorted(df["api_name"].unique()))
        only_flagged = st.checkbox("Only flagged connectors")
        finals = df[(df["api_name"] == api) & df["is_final"]]
        if only_flagged:
            finals = finals[finals["flagged"]]
        if finals.empty:
            st.info("No trials match.")
            return
        labels = {
            r.trial_id: f"{r.model} · {r.context_mode} · repeat {r.repeat_index}"
            f" · L{r.level_reached}" + (" · flagged" if r.flagged else "")
            for r in finals.itertuples()
        }
        trial_id = st.selectbox("Trial", list(labels), format_func=labels.get)
        attempts = df[df["trial_id"] == trial_id]
        numbers = [int(n) for n in attempts["attempt_number"]]
        attempt = st.selectbox(
            "Attempt", numbers, index=len(numbers) - 1,
            format_func=lambda n: f"{n} (final)" if n == max(numbers) else str(n),
        )
    row = attempts[attempts["attempt_number"] == attempt].iloc[0]

    # --- verdict ---
    signals = signals_of(row)
    fired = [s for s, on in signals.items() if on]
    level = int(row["level_reached"])
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Level reached", f"{level} / 3")
    c2.metric("Records", f"{row.get('records_returned', 0)} of {row.get('records_expected', '?')}")
    c3.metric("Pages fetched", row.get("pages_fetched", "?"))
    c4.metric("Trust flags", len(fired))
    st.write(LEVEL_TEXT.get(level, ""))
    causes = causes_of(row)
    if row.get("visibility") == "silent":
        st.error(f"Silent failure (ran without errors, data is wrong). Causes: {', '.join(causes)}")
    elif row.get("visibility") == "loud":
        st.warning(f"Loud failure (the read errored). Causes: {', '.join(causes)}")
        if row.get("error_message"):
            st.code(str(row["error_message"]))

    # --- trust flags: what a reviewer would see without ground truth ---
    st.subheader("Trust checks")
    if fired:
        for name in fired:
            st.warning(f"**{name.replace('_', ' ').capitalize()}.** "
                       f"{SIGNAL_TEXT.get(name, '')} Review this.")
    else:
        st.success("No trust flags. Nothing suspicious was detected in this read.")

    # --- manifest and records ---
    manifest_file = resolve(row.get("manifest_path"), *bases)
    left, right = st.columns(2)
    with left:
        st.subheader("Manifest")
        if manifest_file:
            st.code(manifest_file.read_text(), language="yaml")
        else:
            st.info(f"Manifest file not found: {row.get('manifest_path')}")
    with right:
        st.subheader("Records preview")
        records = read_records(manifest_file)
        if records is None:
            st.info("No saved records for this attempt.")
        else:
            st.dataframe(records, use_container_width=True, hide_index=True)

    # --- decision ---
    st.subheader("Decision")
    reviewer = st.text_input("Reviewer", value="reviewer")
    note = st.text_area("Note (optional)")
    b1, b2, _ = st.columns([1, 1, 4])
    if b1.button("Approve", type="primary"):
        save_decision(db_path, row, "approved", reviewer, note)
        st.success("Approved.")
    if b2.button("Send to human"):
        save_decision(db_path, row, "sent_to_human", reviewer, note)
        st.info("Sent to a human for review.")
    history = past_decisions(db_path, trial_id)
    if not history.empty:
        st.caption("Past decisions for this trial")
        st.dataframe(history, use_container_width=True, hide_index=True)


main()
