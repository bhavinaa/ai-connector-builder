from connector_eval.scoring.levels import get_field, json_type_ok, score

from ._scoring_helpers import IDS, make_cfg, make_gt, make_manifest, make_record, make_run


def _score(run, manifest=None):
    return score(run, make_gt(), make_cfg(), manifest or make_manifest())


def test_perfect_run_reaches_level_3():
    result = _score(make_run())
    assert result.level_reached == 3
    assert result.levels == {0: True, 1: True, 2: True, 3: True}
    assert result.failure_causes == []
    assert result.visibility is None


def test_validation_error_is_level_0_loud():
    run = make_run(ids=[], validation_error="Validation against json schema failed")
    result = _score(run)
    assert result.level_reached == 0
    assert result.levels[0] is False
    assert result.failure_causes == ["schema_version_drift"]
    assert result.visibility == "loud"


def test_yaml_parse_error_is_invalid_yaml():
    run = make_run(ids=[], validation_error="ScannerError: mapping values are not allowed here")
    assert _score(run).failure_causes == ["invalid_yaml"]


def test_auth_error_is_loud_auth():
    run = make_run(ids=[], error_messages=["HTTP 401 Unauthorized for url http://toy/items"])
    result = _score(run)
    assert result.level_reached == 0
    assert result.levels[0] is True  # manifest was valid
    assert result.failure_causes == ["auth"]
    assert result.visibility == "loud"


def test_unknown_error_is_other():
    run = make_run(ids=[], error_messages=["something odd happened"])
    assert _score(run).failure_causes == ["other"]


def test_time_cap_is_loud_pagination():
    run = make_run(hit_time_cap=True)
    result = _score(run)
    assert result.failure_causes == ["pagination"]
    assert result.visibility == "loud"


def test_zero_records_without_errors_is_silent_record_selection():
    result = _score(make_run(ids=[]))
    assert result.level_reached == 0
    assert result.levels[1] is False
    assert result.failure_causes == ["record_selection"]
    assert result.visibility == "silent"


def test_first_page_only_is_silent_pagination_at_level_2():
    run = make_run(ids=IDS[:5], last_has_more=True)
    result = _score(run)
    assert result.level_reached == 2
    assert result.failure_causes == ["pagination"]
    assert result.visibility == "silent"
    assert result.details["last_page_signal"] is False
    assert result.details["n_missing_ids"] == 7


def test_duplicates_fail_level_3_as_multiset():
    run = make_run(ids=IDS + IDS[:5])  # same IDs as a set, but page 1 read twice
    result = _score(run)
    assert result.levels[3] is False
    assert result.details["duplicate_ids"] == IDS[:5]
    assert result.failure_causes == ["pagination"]


def test_page_cap_fails_level_3_even_with_right_ids():
    result = _score(make_run(hit_page_cap=True))
    assert result.level_reached == 2
    assert result.failure_causes == ["pagination"]


def test_unknown_last_page_signal_does_not_fail_level_3():
    result = _score(make_run(responses=[]))
    assert result.level_reached == 3
    assert result.details["last_page_signal"] == "unknown"


def test_wrong_value_is_value_mapping():
    run = make_run()
    for record in run.records:
        record["amount"] = record["amount"] // 100  # cents read as whole units
    result = _score(run)
    assert result.level_reached == 1
    assert result.failure_causes == ["value_mapping"]
    assert result.visibility == "silent"
    assert result.details["spot_mismatches"]["r01"]["amount"] == {"expected": 100, "actual": 1}


def test_wrong_type_and_value_gives_two_causes():
    run = make_run()
    for record in run.records:
        record["amount"] = record["amount"] / 100
    assert sorted(_score(run).failure_causes) == ["schema", "value_mapping"]


def test_one_missing_field_is_schema():
    run = make_run()
    for record in run.records:
        del record["name"]
    result = _score(run)
    assert result.failure_causes == ["schema"]
    assert result.details["missing_fields"] == {"name": 12}


def test_wrong_records_selected_is_record_selection():
    run = make_run()
    run.records = [{"wrapper": True} for _ in run.records]
    result = _score(run)
    assert result.level_reached == 1
    assert result.failure_causes == ["record_selection"]


def test_added_field_that_is_always_null_is_hallucinated():
    manifest = make_manifest()
    manifest["streams"][0]["transformations"] = [
        {
            "type": "AddFields",
            "fields": [{"path": ["currency"], "value": "{{ record['currency_code'] }}"}],
        }
    ]
    run = make_run()
    for record in run.records:
        record["currency"] = None
    assert _score(run, manifest).failure_causes == ["hallucinated_field"]


def test_extra_ids_are_record_selection():
    run = make_run(ids=IDS + ["r99"])  # r99 is not in the ground truth
    result = _score(run)
    assert result.levels[3] is False
    assert "record_selection" in result.failure_causes


def test_integer_ids_match_string_ground_truth():
    run = make_run()
    gt = make_gt()
    gt.ids = [str(i) for i in range(1, 13)]
    gt.spot_checks = {}
    for i, record in enumerate(run.records, start=1):
        record["id"] = i
    gt.required_fields = {"id": "integer"}
    assert score(run, gt, make_cfg(), make_manifest()).level_reached == 3


def test_helpers():
    assert json_type_ok(1, "integer") and not json_type_ok(True, "integer")
    assert json_type_ok(1.5, "number") and not json_type_ok("1", "number")
    assert get_field({"a": {"b": 2}}, "a.b") == (True, 2)
    assert get_field(make_record("r01"), "missing") == (False, None)


def test_nested_primary_key_paths():
    from connector_eval.scoring.levels import record_ids
    from connector_eval.scoring.manifest_parts import primary_key

    assert primary_key({"primary_key": [["id", "record_id"]]}) == "id.record_id"
    assert primary_key({"primary_key": ["id", "org"]}) == "id"
    assert primary_key({"primary_key": "id"}) == "id"
    records = [{"id": {"record_id": "a"}}, {"id": {"record_id": "a"}}, {"id": "flat"}]
    assert record_ids(records, "id.record_id") == ["a", "a"]
    assert get_field({"id": None}, "id.record_id") == (False, None)


def test_null_is_allowed_for_any_type():
    assert json_type_ok(None, "string")
    assert json_type_ok(None, "integer")
    assert not json_type_ok(5, "string")


def test_level_3_flag_is_false_when_level_2_fails():
    run = make_run()
    run.records[0]["amount"] = 999  # r01 spot check fails, IDs still all match
    result = score(run, make_gt(), make_cfg(), make_manifest())
    assert result.level_reached == 1
    assert result.levels[2] is False and result.levels[3] is False


def test_all_ids_on_one_page_is_not_level_3():
    run = make_run(pages=[IDS])  # one big terminal page instead of the forced 3
    result = score(run, make_gt(), make_cfg(), make_manifest())
    assert result.level_reached == 2
    assert result.details["too_few_pages"] is True
    assert "pagination" in result.failure_causes
