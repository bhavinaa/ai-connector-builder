"""Trust checks (architecture §6, hypothesis H5): flag connectors to review, without ground truth.

A real product can't compare a new connector to an answer key, so every signal here uses only
what the product would have: the manifest, the facts the model extracted, the records read and
the raw API responses. A connector is `flagged` when any signal fires.

`precision_recall` then measures how well "flagged" predicts the ground-truth `silent` label.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable
from typing import Any

import jsonschema

from connector_eval.scoring import manifest_parts as mp
from connector_eval.scoring import pages
from connector_eval.scoring.levels import get_field
from connector_eval.types import ApiConfig, RunResult, TrustResult

SIGNALS = [
    "pagination_expected_but_absent",
    "no_terminal_page",
    "suspicious_count",
    "total_mismatch",
    "duplicates",
    "facts_manifest_disagree",
    "schema_mismatch",
]

# Plain-English explanation of each signal, for the report and the Review Console.
SIGNAL_TEXT = {
    "pagination_expected_but_absent": (
        "The docs describe pagination but the connector has no paginator: it probably reads "
        "only the first page."
    ),
    "no_terminal_page": (
        "Pagination stopped early: the last page fetched did not say it was the last page."
    ),
    "suspicious_count": (
        "The record count is an exact multiple of the page size, which often means the read "
        "stopped on a full page."
    ),
    "total_mismatch": "The API reports a total count that differs from the records read.",
    "duplicates": "The same record appears more than once (pages may be repeating).",
    "facts_manifest_disagree": (
        "The connector's pagination or record path differs from what the model read in the docs."
    ),
    "schema_mismatch": "Records don't match the schema the connector declares.",
}


def _id_field(cfg: ApiConfig, manifest: dict, facts: dict | None) -> str | None:
    """Which field identifies a record: the manifest's primary key, else the facts' one."""
    stream = mp.first_stream(manifest, cfg.stream_name)
    return mp.primary_key(stream) or (facts or {}).get("primary_key")


def check(run: RunResult, cfg: ApiConfig, manifest: dict, facts: dict | None) -> TrustResult:
    """Compute every trust signal for one run.

    `facts` is the model's facts.json (keys like ExpectedFacts), or None if not available.
    Signals that need data the run didn't capture (e.g. raw responses) don't fire; the reason
    is recorded in `details["skipped"]`.
    """
    stream = mp.first_stream(manifest, cfg.stream_name)
    responses = run.responses or []
    details: dict[str, Any] = {"skipped": {}}
    signals = dict.fromkeys(SIGNALS, False)
    first_says_more = pages.says_more(responses[0]) if responses else None

    # 1. Docs/facts say paginated (or the first response says "more"), manifest has no paginator.
    facts_paginated = bool(facts) and facts.get("pagination_style") not in (None, "none")
    if mp.paginator(stream) is None and (facts_paginated or first_says_more):
        signals["pagination_expected_but_absent"] = True

    # 2. The read ended without a last-page signal, or hit a cap.
    terminal = pages.terminal_page_reached(responses, cfg.page_size)
    if run.hit_page_cap or run.hit_time_cap or terminal is False:
        signals["no_terminal_page"] = True
    if terminal is None:
        details["skipped"]["no_terminal_page"] = "no responses captured"

    # 3. Count is an exact multiple of the page size and the last page was full (an empty or
    # short final page means the connector did look one page further and found the end).
    n = len(run.records)
    page_size = pages.observed_page_size(responses, cfg.page_size)
    last_page_full = (
        len(pages.page_records(pages.body_of(responses[-1]))) >= page_size if responses else True
    )
    if n > 0 and n % page_size == 0 and last_page_full:
        signals["suspicious_count"] = True
    details["page_size_used"] = page_size

    # 4. The API's own total disagrees with what we read.
    total = pages.reported_total(responses)
    if total is not None and total != n:
        signals["total_mismatch"] = True
    details["reported_total"] = total

    # 5. Duplicate IDs (or duplicate whole records when no ID field is known).
    id_field = _id_field(cfg, manifest, facts)
    if id_field:
        found = [get_field(r, id_field) for r in run.records]
        keys = [str(value) for ok, value in found if ok and value is not None]
    else:
        keys = [json.dumps(r, sort_keys=True, default=str) for r in run.records]
    dupes = sorted(k for k, c in Counter(keys).items() if c > 1)
    signals["duplicates"] = bool(dupes)
    details["duplicate_keys"] = dupes[:20]

    # 6. The model's own facts disagree with the manifest it wrote.
    if facts:
        disagreements = {}
        style = facts.get("pagination_style")
        manifest_style = mp.pagination_style(stream)
        # The CDK has no separate link-header strategy: links are followed with CursorPagination.
        if style == "link_header":
            style = "cursor"
        if style and style != manifest_style:
            disagreements["pagination_style"] = {"facts": style, "manifest": manifest_style}
        fact_path = facts.get("record_path")
        if fact_path is not None and list(fact_path) != mp.record_path(stream):
            disagreements["record_path"] = {"facts": fact_path, "manifest": mp.record_path(stream)}
        signals["facts_manifest_disagree"] = bool(disagreements)
        details["facts_disagreements"] = disagreements
    else:
        details["skipped"]["facts_manifest_disagree"] = "no facts"

    # 7. Records vs. a response schema: the facts' schema if given, else the manifest's own.
    schema = (facts or {}).get("response_schema") or mp.declared_schema(stream)
    if schema and run.records:
        validator = jsonschema.Draft7Validator(schema)
        bad = [i for i, r in enumerate(run.records) if not validator.is_valid(r)]
        signals["schema_mismatch"] = bool(bad)
        details["schema_mismatch_records"] = len(bad)
    elif not schema:
        details["skipped"]["schema_mismatch"] = "no schema available"

    return TrustResult(signals=signals, flagged=any(signals.values()), details=details)


def precision_recall(rows: Iterable[tuple[dict[str, bool], bool]]) -> dict[str, dict[str, Any]]:
    """Precision and recall of each signal (and of "any signal") at predicting `silent`.

    `rows` is one (trust signals, is_silent) pair per scored attempt. Precision is None when the
    signal never fired, recall is None when there were no silent failures.
    """
    rows = list(rows)
    names = sorted({name for signals, _ in rows for name in signals}) + ["combined"]
    out: dict[str, dict[str, Any]] = {}
    for name in names:
        tp = fp = fn = tn = 0
        for signals, silent in rows:
            fired = any(signals.values()) if name == "combined" else bool(signals.get(name))
            if fired and silent:
                tp += 1
            elif fired:
                fp += 1
            elif silent:
                fn += 1
            else:
                tn += 1
        out[name] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None,
        }
    return out
