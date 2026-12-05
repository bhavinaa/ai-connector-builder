from dataclasses import asdict

from connector_eval.scoring import pages
from connector_eval.scoring.trust_checks import SIGNAL_TEXT, SIGNALS, check, precision_recall

from ._scoring_helpers import IDS, make_cfg, make_manifest, make_record, make_run, retriever


def _facts():
    return asdict(make_cfg().expected)


def _fired(run, manifest=None, facts="default"):
    facts = _facts() if facts == "default" else facts
    result = check(run, make_cfg(), manifest or make_manifest(), facts)
    return sorted(k for k, v in result.signals.items() if v), result


def test_clean_run_is_not_flagged():
    fired, result = _fired(make_run())
    assert fired == []
    assert result.flagged is False
    assert set(result.signals) == set(SIGNALS) == set(SIGNAL_TEXT)


def test_no_paginator_with_more_pages():
    manifest = make_manifest()
    del retriever(manifest)["paginator"]
    run = make_run(ids=IDS[:5], last_has_more=True)
    fired, result = _fired(run, manifest)
    assert result.flagged
    assert {
        "pagination_expected_but_absent",
        "no_terminal_page",
        "suspicious_count",
        "facts_manifest_disagree",
    } <= set(fired)


def test_no_paginator_detected_from_responses_without_facts():
    manifest = make_manifest()
    del retriever(manifest)["paginator"]
    run = make_run(ids=IDS[:5], last_has_more=True)
    fired, _ = _fired(run, manifest, facts=None)
    assert "pagination_expected_but_absent" in fired
    assert "facts_manifest_disagree" not in fired


def test_page_cap_counts_as_no_terminal_page():
    fired, _ = _fired(make_run(hit_page_cap=True))
    assert fired == ["no_terminal_page"]


def test_suspicious_count_needs_a_full_last_page():
    ten = IDS[:10]
    fired, _ = _fired(make_run(ids=ten, last_has_more=False))
    assert fired == ["suspicious_count"]
    # Same 10 records, but the connector fetched an empty page after them: no flag.
    fired, _ = _fired(make_run(ids=ten, pages=[ten[:5], ten[5:], []]))
    assert fired == []


def test_total_mismatch():
    run = make_run()
    run.responses[0]["body"]["total_count"] = 40
    fired, result = _fired(run)
    assert fired == ["total_mismatch"]
    assert result.details["reported_total"] == 40


def test_duplicates():
    fired, result = _fired(make_run(ids=IDS + ["r01"]))
    assert "duplicates" in fired
    assert result.details["duplicate_keys"] == ["r01"]


def test_duplicates_without_id_field_compare_whole_records():
    manifest = make_manifest()
    del manifest["streams"][0]["primary_key"]
    run = make_run(ids=["r01", "r01", "r02"])
    fired, _ = _fired(run, manifest, facts=None)
    assert "duplicates" in fired


def test_facts_disagree_on_record_path():
    manifest = make_manifest()
    retriever(manifest)["record_selector"]["extractor"]["field_path"] = ["items"]
    fired, result = _fired(make_run(), manifest)
    assert fired == ["facts_manifest_disagree"]
    assert result.details["facts_disagreements"]["record_path"]["manifest"] == ["items"]


def test_link_header_facts_match_cursor_paginator():
    facts = _facts() | {"pagination_style": "link_header"}
    fired, _ = _fired(make_run(), facts=facts)
    assert fired == []


def test_schema_mismatch():
    run = make_run()
    run.records[0]["amount"] = "1.00"
    fired, result = _fired(run)
    assert fired == ["schema_mismatch"]
    assert result.details["schema_mismatch_records"] == 1


def test_no_responses_skips_response_signals():
    fired, result = _fired(make_run(responses=[]))
    assert fired == []
    assert "no_terminal_page" in result.details["skipped"]


def test_says_more_variants():
    assert pages.says_more({"body": {"more_available": True}, "headers": {}}) is True
    assert pages.says_more({"body": {"x": []}, "headers": {"Link": '<u>; rel="prev"'}}) is False
    assert pages.says_more({"body": {"x": []}, "headers": {"Link": '<u>; rel="next"'}}) is True
    assert pages.says_more({"meta": {"continuation_token": None}, "rows": []}) is False
    assert pages.says_more({"continuation": {"next": {"resume": "abc"}}, "items": []}) is True
    assert pages.says_more({"items": [make_record("r01")]}) is None


def test_page_records_finds_nested_list():
    body = {"result": {"payload": {"rows": [{"a": 1}, {"a": 2}]}}, "tags": ["x"]}
    assert pages.page_records(body) == [{"a": 1}, {"a": 2}]
    assert pages.page_records('{"data": [{"a": 1}]}') == []  # raw text is parsed by body_of
    assert pages.page_records(pages.body_of({"body": '{"data": [{"a": 1}]}'})) == [{"a": 1}]


def test_precision_recall():
    rows = [
        ({"a": True, "b": False}, True),  # a: TP
        ({"a": True, "b": False}, False),  # a: FP
        ({"a": False, "b": True}, True),  # b: TP
        ({"a": False, "b": False}, True),  # missed by both
        ({"a": False, "b": False}, False),
    ]
    out = precision_recall(rows)
    assert out["a"] == {"tp": 1, "fp": 1, "fn": 2, "tn": 1, "precision": 0.5, "recall": 1 / 3}
    assert out["b"]["precision"] == 1.0
    assert out["combined"]["tp"] == 2 and out["combined"]["fp"] == 1
    assert out["combined"]["recall"] == 2 / 3


def test_precision_is_none_when_signal_never_fires():
    out = precision_recall([({"a": False}, False)])
    assert out["a"]["precision"] is None and out["a"]["recall"] is None


def test_duplicates_with_nested_primary_key():
    manifest = make_manifest()
    manifest["streams"][0]["primary_key"] = [["id", "record_id"]]
    run = make_run(ids=IDS)
    run.records = [{"id": {"record_id": r["id"]}} for r in run.records] + [
        {"id": {"record_id": "r01"}}
    ]
    fired, result = _fired(run, manifest, facts=None)
    assert "duplicates" in fired
    assert result.details["duplicate_keys"] == ["r01"]


def test_terminal_page_when_next_signal_disappears_or_page_size_differs():
    from connector_eval.scoring.pages import terminal_page_reached

    def page(n, **extra):
        return {"headers": {}, "body": {"data": [{"id": i} for i in range(n)], **extra}}

    # Full last page, but the cursor key that earlier pages carried is gone: terminal.
    assert terminal_page_reached([page(5, next_cursor="a"), page(5)], 5) is True
    # Connector asked for 10 per page; a last page of 6 is short even though 6 > 5.
    assert terminal_page_reached([page(10), page(10), page(6)], 5) is True
    assert terminal_page_reached([page(10), page(10)], 5) is False
