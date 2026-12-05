"""Build static charts and `findings.md` from results.duckdb (DD-24).

    from connector_eval.report import build
    build("results.duckdb", "report/")

Only the **final attempt** of each trial is counted (the one after any repairs). Results are
directional: with ~3 repeats per configuration, small differences are noise (DD-20).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import matplotlib

matplotlib.use("Agg")  # draw to files; no display needed
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from connector_eval.scoring.trust_checks import precision_recall  # noqa: E402

DEFAULT_TABLE = "attempts"
GROUP_ORDER = ["well_known", "long_tail", "mock"]


def _find_table(con: duckdb.DuckDBPyConnection, table: str | None) -> str:
    """The attempts table: `table` if given, else "attempts", else any table with level_reached."""
    if table:
        return table
    rows = con.execute("SELECT table_name FROM information_schema.tables").fetchall()
    names = [r[0] for r in rows]
    if DEFAULT_TABLE in names:
        return DEFAULT_TABLE
    for name in names:
        cols = {r[0] for r in con.execute(f'DESCRIBE "{name}"').fetchall()}
        if "level_reached" in cols and "trial_id" in cols:
            return name
    raise ValueError(f"no attempts table found (tables: {names})")


def _as_list(value: Any) -> list[str]:
    """failure_causes may be stored as a list, a JSON string, or a comma-separated string."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return []
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return [v.strip() for v in value.split(",") if v.strip()]
    return [str(v) for v in value]


def _as_dict(value: Any) -> dict[str, bool]:
    """trust_signals may be stored as a dict/struct or a JSON string."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return {}
    if isinstance(value, str):
        value = json.loads(value) if value.strip() else {}
    return {str(k): bool(v) for k, v in dict(value).items()}


def load_final_attempts(db_path: str | Path, table: str | None = None) -> pd.DataFrame:
    """One row per trial: the attempt with the highest attempt_number."""
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        name = _find_table(con, table)
        df = con.execute(
            f"""
            SELECT * FROM "{name}"
            QUALIFY row_number() OVER (PARTITION BY trial_id ORDER BY attempt_number DESC) = 1
            """
        ).df()
    finally:
        con.close()
    # Unscored trials (provider error, no ground truth) say nothing about connector quality.
    df = df[df["level_reached"].notna()].copy()
    df["level_reached"] = df["level_reached"].astype(int)
    df["failure_causes"] = df["failure_causes"].map(_as_list)
    df["trust_signals"] = df["trust_signals"].map(_as_dict)
    df["visibility"] = df["visibility"].where(df["visibility"].notna(), None)
    return df


# ---------- tables ----------


def level_funnel(df: pd.DataFrame) -> pd.DataFrame:
    """Share of trials per model that pass Level 0 (valid), and reach Level >= 1, 2, 3."""
    rows = []
    for model, g in df.groupby("model"):
        rows.append(
            {
                "model": model,
                "trials": len(g),
                "L0 valid": g["level_0"].mean(),
                "L1+": (g["level_reached"] >= 1).mean(),
                "L2+": (g["level_reached"] >= 2).mean(),
                "L3": (g["level_reached"] >= 3).mean(),
            }
        )
    return pd.DataFrame(rows)


def loud_vs_silent(df: pd.DataFrame) -> pd.DataFrame:
    """Count of passed / loud / silent final attempts per model."""
    outcome = df["visibility"].fillna("passed")
    table = pd.crosstab(df["model"], outcome)
    for col in ("passed", "loud", "silent"):
        if col not in table:
            table[col] = 0
    return table[["passed", "loud", "silent"]].reset_index()


def rate_by(df: pd.DataFrame, column: str) -> pd.DataFrame:
    """Level 3 rate and silent-failure rate grouped by `column` (and model)."""
    out = (
        df.assign(l3=df["level_reached"] == 3, silent=df["visibility"] == "silent")
        .groupby(["model", column])
        .agg(trials=("trial_id", "count"), l3_rate=("l3", "mean"), silent_rate=("silent", "mean"))
        .reset_index()
    )
    return out


def trust_check_quality(df: pd.DataFrame) -> pd.DataFrame:
    """Precision/recall of each trust signal at catching silent failures (H5).

    Measured on final attempts whose read did not error (passed or silent): loud failures
    already announce themselves, so they are not what trust checks are for.
    """
    ran = df[df["visibility"] != "loud"]
    stats = precision_recall(zip(ran["trust_signals"], ran["visibility"] == "silent", strict=True))
    return pd.DataFrame([{"signal": name, **values} for name, values in stats.items()])


def per_api(df: pd.DataFrame) -> pd.DataFrame:
    g = df.assign(l3=df["level_reached"] == 3, silent=df["visibility"] == "silent")
    out = (
        g.groupby(["api_name", "api_group"])
        .agg(
            trials=("trial_id", "count"),
            l3_rate=("l3", "mean"),
            mean_level=("level_reached", "mean"),
            silent=("silent", "sum"),
            flagged=("flagged", "sum"),
            mean_fix_edits=("fix_effort_edits", "mean"),
        )
        .reset_index()
    )
    out["api_group"] = pd.Categorical(
        out["api_group"], GROUP_ORDER + sorted(set(out["api_group"]) - set(GROUP_ORDER))
    )
    return out.sort_values(["api_group", "api_name"]).reset_index(drop=True)


def top_causes(df: pd.DataFrame) -> pd.DataFrame:
    exploded = df[["visibility", "failure_causes"]].explode("failure_causes").dropna()
    return (
        exploded.groupby(["failure_causes", "visibility"])
        .size()
        .unstack(fill_value=0)
        .reset_index()
        .rename(columns={"failure_causes": "cause"})
    )


# ---------- charts ----------


def _save(fig: plt.Figure, path: Path) -> None:
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def _grouped_bars(ax, table: pd.DataFrame, index: str, columns: list[str]) -> None:
    width = 0.8 / max(len(columns), 1)
    xs = range(len(table))
    for i, col in enumerate(columns):
        ax.bar([x + i * width for x in xs], table[col], width, label=col)
    ax.set_xticks([x + width * (len(columns) - 1) / 2 for x in xs])
    ax.set_xticklabels(table[index], rotation=15)
    ax.legend()


def _charts(df: pd.DataFrame, out: Path) -> list[str]:
    files = []

    funnel = level_funnel(df)
    fig, ax = plt.subplots(figsize=(8, 4))
    _grouped_bars(ax, funnel, "model", ["L0 valid", "L1+", "L2+", "L3"])
    ax.set_ylim(0, 1)
    ax.set_ylabel("share of trials")
    ax.set_title("Level funnel per model")
    _save(fig, out / "level_funnel.png")
    files.append("level_funnel.png")

    ls = loud_vs_silent(df)
    fig, ax = plt.subplots(figsize=(8, 4))
    bottom = [0] * len(ls)
    for col, color in (("passed", "#4caf50"), ("loud", "#ff9800"), ("silent", "#e53935")):
        ax.bar(ls["model"], ls[col], bottom=bottom, label=col, color=color)
        bottom = [b + v for b, v in zip(bottom, ls[col], strict=True)]
    ax.set_ylabel("trials")
    ax.set_title("Final outcome per model: passed vs loud vs silent failure")
    ax.legend()
    _save(fig, out / "loud_vs_silent.png")
    files.append("loud_vs_silent.png")

    for column, name, title in (
        ("context_mode", "context_mode.png", "Level 3 rate: zero-shot vs few-shot"),
        ("api_group", "api_group.png", "Level 3 rate: well-known vs long-tail vs mock (H4)"),
    ):
        table = rate_by(df, column).pivot(index="model", columns=column, values="l3_rate")
        table = table.reset_index()  # NaN (no trials in that group) draws no bar, not a 0
        fig, ax = plt.subplots(figsize=(8, 4))
        _grouped_bars(ax, table, "model", [c for c in table.columns if c != "model"])
        ax.set_ylim(0, 1)
        ax.set_ylabel("Level 3 rate")
        ax.set_title(title)
        _save(fig, out / name)
        files.append(name)

    tq = trust_check_quality(df)
    fig, ax = plt.subplots(figsize=(9, 4))
    _grouped_bars(ax, tq.fillna(0), "signal", ["precision", "recall"])
    ax.set_ylim(0, 1)
    ax.set_title("Trust checks: precision / recall at catching silent failures (H5)")
    ax.tick_params(axis="x", labelsize=7)
    _save(fig, out / "trust_checks.png")
    files.append("trust_checks.png")
    return files


# ---------- markdown ----------


def _fmt(value: Any) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "n/a"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def md_table(df: pd.DataFrame) -> str:
    """Render a DataFrame as a Markdown table (no extra dependency needed)."""
    header = "| " + " | ".join(str(c) for c in df.columns) + " |"
    sep = "|" + "|".join("---" for _ in df.columns) + "|"
    body = ["| " + " | ".join(_fmt(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join([header, sep, *body])


def build(db_path: str | Path, out_dir: str | Path = "report", table: str | None = None) -> Path:
    """Write charts and findings.md to `out_dir`. Returns the path of findings.md."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    df = load_final_attempts(db_path, table)
    if df.empty:
        raise ValueError(f"{db_path} has no attempts")
    _charts(df, out)

    silent = int((df["visibility"] == "silent").sum())
    loud = int((df["visibility"] == "loud").sum())
    passed = int((df["level_reached"] == 3).sum())
    tq = trust_check_quality(df)
    combined = tq[tq["signal"] == "combined"].iloc[0]

    sections = [
        "# Findings",
        "",
        f"Generated from `{Path(db_path).name}`: {len(df)} trials (final attempt of each), "
        f"{df['model'].nunique()} models, {df['api_name'].nunique()} APIs.",
        "Results are directional, per API (DD-20): with ~3 repeats per configuration, "
        "small differences are noise.",
        "",
        "## Headline",
        "",
        f"- Level 3 (exactly the right records): {passed} of {len(df)} trials.",
        f"- Failures: {loud} loud (the read errored), {silent} silent (ran fine, wrong data).",
        f"- Trust checks flagged {int(combined['tp'])} of {silent} silent failures "
        f"(recall {_fmt(combined['recall'])}) with precision {_fmt(combined['precision'])}.",
        "",
        "## Level funnel per model",
        "",
        "![level funnel](level_funnel.png)",
        "",
        md_table(level_funnel(df)),
        "",
        "## Loud vs silent failures",
        "",
        "![loud vs silent](loud_vs_silent.png)",
        "",
        md_table(loud_vs_silent(df)),
        "",
        "Failure causes (an attempt can have several):",
        "",
        md_table(top_causes(df)),
        "",
        "## Few-shot vs zero-shot",
        "",
        "![context mode](context_mode.png)",
        "",
        md_table(rate_by(df, "context_mode")),
        "",
        "## Well-known vs long-tail vs mock (H4)",
        "",
        "![api group](api_group.png)",
        "",
        md_table(rate_by(df, "api_group")),
        "",
        "## Trust checks (H5)",
        "",
        "Precision and recall of each signal at predicting the ground-truth `silent` label, on "
        "final attempts whose read did not error. `combined` = any signal fired.",
        "",
        "![trust checks](trust_checks.png)",
        "",
        md_table(tq),
        "",
        "## Per API",
        "",
        md_table(per_api(df)),
        "",
    ]
    findings = out / "findings.md"
    findings.write_text("\n".join(sections))
    return findings
