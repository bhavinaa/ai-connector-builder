"""Level scoring (architecture §5) and rule-based failure tags (DD-04).

Levels build on each other; `level_reached` is the highest level whose check and all lower
checks passed:

- Level 0: the manifest is valid (YAML parses and matches the CDK schema).
- Level 1: the read finished with no errors and returned at least one record.
- Level 2: the harness validates the records itself: required fields have the right JSON
  types and spot-check values match ground truth.
- Level 3: record IDs match ground truth as a multiset, the read ended on a last-page
  signal, and the page cap was not hit.

Failed attempts get one or more `failure_causes` and a `visibility`: `loud` when the read
errored (or never ran), `silent` when it ran without errors but the data is wrong.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from connector_eval.ground_truth import get_path
from connector_eval.scoring import manifest_parts as mp
from connector_eval.scoring.pages import terminal_page_reached
from connector_eval.types import ApiConfig, FailureCause, GroundTruth, RunResult, ScoreResult

# Error text pattern -> cause, checked in order (first match wins for each message).
_ERROR_RULES: list[tuple[re.Pattern[str], FailureCause]] = [
    (re.compile(r"\b(401|403)\b|unauthori[sz]ed|forbidden|authenticat", re.I), "auth"),
    (re.compile(r"\b404\b|not found", re.I), "docs_mismatch"),
    (re.compile(r"paginat|next_page|cursor|page_token", re.I), "pagination"),
    (re.compile(r"field_path|extractor|record_selector|dpath", re.I), "record_selection"),
    (re.compile(r"schema", re.I), "schema"),
]
# Validation errors that mean the text was not even valid YAML. Any other validation error
# means the YAML parsed but uses components/fields the pinned CDK schema doesn't accept.
_YAML_ERROR = re.compile(
    r"ScannerError|ParserError|YAMLError|mapping values|could not find expected|parse yaml", re.I
)


def json_type_ok(value: Any, expected: str) -> bool:
    """Is `value` of JSON type `expected` ("string", "integer", "number", ...)?"""
    # Nulls are allowed for any type: ground truth records a field's first non-null type, and
    # fields that are always null are caught separately (always_null_fields).
    if value is None:
        return True
    checks = {
        "string": lambda v: isinstance(v, str),
        # bool is a subclass of int in Python, so rule it out explicitly
        "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
        "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
        "boolean": lambda v: isinstance(v, bool),
        "object": lambda v: isinstance(v, dict),
        "array": lambda v: isinstance(v, list),
    }
    return checks.get(expected, lambda v: True)(value)


def get_field(record: dict[str, Any], path: str) -> tuple[bool, Any]:
    """Look up a field, allowing dotted paths like "id.record_id". Returns (found, value)."""
    try:
        return True, get_path(record, path)
    except (KeyError, TypeError):
        return False, None


def record_ids(records: list[dict[str, Any]], id_field: str) -> list[str]:
    """IDs as strings (so 7 and "7" compare equal); records without the field are skipped."""
    ids = []
    for record in records:
        found, value = get_field(record, id_field)
        if found and value is not None:
            ids.append(str(value))
    return ids


def _causes_from_errors(messages: list[str]) -> list[FailureCause]:
    causes: list[FailureCause] = []
    for message in messages:
        cause: FailureCause = next((c for p, c in _ERROR_RULES if p.search(message)), "other")
        if cause not in causes:
            causes.append(cause)
    return causes or ["other"]


def _check_level2(
    run: RunResult, gt: GroundTruth, id_field: str, added_fields: list[str]
) -> dict[str, Any]:
    """Field/type checks and spot checks. Returns the problems found."""
    missing: Counter[str] = Counter()
    wrong_type: Counter[str] = Counter()
    for record in run.records:
        for field_name, json_type in gt.required_fields.items():
            found, value = get_field(record, field_name)
            if not found:
                missing[field_name] += 1
            elif not json_type_ok(value, json_type):
                wrong_type[field_name] += 1

    by_id = {}
    for record in run.records:
        found, value = get_field(record, id_field)
        if found:
            by_id.setdefault(str(value), record)
    spot_mismatches: dict[str, dict[str, Any]] = {}
    spot_found = 0
    for rec_id, expected_values in gt.spot_checks.items():
        record = by_id.get(str(rec_id))
        if record is None:
            continue
        spot_found += 1
        for field_name, expected in expected_values.items():
            found, actual = get_field(record, field_name)
            if not found or actual != expected:
                spot_mismatches.setdefault(rec_id, {})[field_name] = {
                    "expected": expected,
                    "actual": actual if found else "<missing>",
                }

    # Fields the manifest adds itself (AddFields) that come out null in every record: usually a
    # mapping from a field name that doesn't exist in the API.
    always_null = sorted(
        name
        for name in added_fields
        if run.records and all(get_field(r, name)[1] is None for r in run.records)
    )

    return {
        "missing_fields": dict(missing),
        "wrong_type_fields": dict(wrong_type),
        "spot_checks_found": spot_found,
        "spot_mismatches": spot_mismatches,
        "always_null_fields": always_null,
    }


def score(run: RunResult, gt: GroundTruth, cfg: ApiConfig, manifest: dict) -> ScoreResult:
    """Score one attempt against ground truth and tag why it failed."""
    stream = mp.first_stream(manifest, cfg.stream_name)
    id_field = cfg.expected.primary_key
    levels = {0: False, 1: False, 2: False, 3: False}
    causes: list[FailureCause] = []
    details: dict[str, Any] = {"records_returned": len(run.records), "records_expected": gt.count}

    def add(cause: FailureCause) -> None:
        if cause not in causes:
            causes.append(cause)

    # Level 0: static validation.
    if run.validation_error is not None:
        details["validation_error"] = run.validation_error
        add("invalid_yaml" if _YAML_ERROR.search(run.validation_error) else "schema_version_drift")
        return ScoreResult(0, levels, causes, "loud", details)
    levels[0] = True

    # Level 1: the read itself.
    if run.error_messages or run.hit_time_cap:
        for cause in _causes_from_errors(run.error_messages):
            add(cause)
        if run.hit_time_cap:
            details["hit_time_cap"] = True
            # A read that runs out of time is almost always a paginator that never stops.
            causes[:] = [c for c in causes if c != "other"]
            add("pagination")
        return ScoreResult(0, levels, causes, "loud", details)
    if not run.records:
        # The read "worked" but found nothing: usually the record path points at nothing.
        add("record_selection")
        return ScoreResult(0, levels, causes, "silent", details)
    levels[1] = True

    # Level 2: fields, types and values.
    l2 = _check_level2(run, gt, id_field, mp.added_fields(stream))
    details.update(l2)
    n_records = len(run.records)
    n_required = len(gt.required_fields) or 1
    mostly_missing = sum(1 for c in l2["missing_fields"].values() if c == n_records)
    if mostly_missing * 2 >= n_required and l2["missing_fields"]:
        # Most expected fields are missing from every record: the wrong thing was selected.
        add("record_selection")
    elif l2["missing_fields"]:
        add("schema")
    if l2["wrong_type_fields"]:
        add("schema")
    if l2["spot_mismatches"]:
        add("value_mapping")
    if gt.spot_checks and l2["spot_checks_found"] == 0 and "record_selection" not in causes:
        add("record_selection")
    if l2["always_null_fields"]:
        add("hallucinated_field")
    levels[2] = not causes

    # Level 3: exactly the right records, and a clean end to pagination.
    got = Counter(record_ids(run.records, id_field))
    want = Counter(str(i) for i in gt.ids)
    missing_ids = sorted((want - got).elements())
    extra_ids = sorted((got - want).elements())
    duplicate_ids = sorted(k for k, v in got.items() if v > 1)
    terminal = terminal_page_reached(run.responses, cfg.page_size)
    details.update(
        # ID lists are cut to the first 50 so a runaway paginator doesn't bloat the results row.
        missing_ids=missing_ids[:50],
        extra_ids=extra_ids[:50],
        duplicate_ids=duplicate_ids[:50],
        n_missing_ids=len(missing_ids),
        n_extra_ids=len(extra_ids),
        last_page_signal="unknown" if terminal is None else terminal,
        pages_fetched=run.pages_fetched,
        pages_expected=gt.pages_expected,
        hit_page_cap=run.hit_page_cap,
    )
    # DD-18: the bounded query must span at least 3 pages, so pagination is really exercised.
    # A read that got every ID in fewer pages ignored the forced small page size.
    pages = run.pages_fetched or len(run.responses)
    too_few_pages = 0 < pages < min(3, gt.pages_expected)
    details["too_few_pages"] = too_few_pages
    l3_causes: list[FailureCause] = []
    if duplicate_ids or run.hit_page_cap or terminal is False or too_few_pages:
        l3_causes.append("pagination")
    if missing_ids and "record_selection" not in causes:
        l3_causes.append("pagination")
    if extra_ids and not duplicate_ids and "record_selection" not in causes:
        l3_causes.append("record_selection")
    if not stream:
        details["note"] = "stream not found in manifest"
    for cause in l3_causes:
        add(cause)
    # Levels are cumulative: Level 3 only counts when Level 2 passed too.
    levels[3] = levels[2] and not (
        missing_ids
        or extra_ids
        or duplicate_ids
        or run.hit_page_cap
        or terminal is False
        or too_few_pages
    )

    level_reached = 1
    if levels[2]:
        level_reached = 3 if levels[3] else 2
    visibility = None if level_reached == 3 else "silent"
    if visibility and not causes:
        add("other")
    return ScoreResult(level_reached, levels, causes, visibility, details)
