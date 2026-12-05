from connector_eval.scoring.fix_effort import count_edits, edit_breakdown

from ._scoring_helpers import make_manifest, retriever


def test_identical_manifest_needs_no_edits():
    assert count_edits(make_manifest(), make_manifest()) == 0


def test_cosmetic_template_differences_are_ignored():
    manifest = make_manifest()
    manifest["definitions"]["auth"]["api_token"] = "{{config.api_key}}"
    retriever(manifest)["requester"]["url_base"] = "http://toy/"
    assert count_edits(manifest, make_manifest()) == 0


def test_wrong_record_path_is_one_edit():
    manifest = make_manifest()
    retriever(manifest)["record_selector"]["extractor"]["field_path"] = ["items"]
    assert edit_breakdown(manifest, make_manifest())["record_path"] == 1
    assert count_edits(manifest, make_manifest()) == 1


def test_wrong_auth_header_is_one_edit():
    reference = make_manifest()
    reference["definitions"]["auth"] = {
        "type": "ApiKeyAuthenticator",
        "api_token": "{{ config['api_key'] }}",
        "inject_into": {"type": "RequestOption", "inject_into": "header", "field_name": "X-Key"},
    }
    manifest = make_manifest()
    manifest["definitions"]["auth"] = dict(reference["definitions"]["auth"])
    manifest["definitions"]["auth"]["inject_into"] = {
        "type": "RequestOption",
        "inject_into": "header",
        "field_name": "X-Api-Key",
    }
    assert count_edits(manifest, reference) == 1


def test_missing_paginator_costs_type_plus_each_param():
    manifest = make_manifest()
    del retriever(manifest)["paginator"]
    # 1 for the type + page_size, page_size_option, page_token_option, cursor_value, stop_condition
    assert edit_breakdown(manifest, make_manifest())["paginator"] == 6


def test_same_paginator_type_counts_differing_params():
    manifest = make_manifest()
    strategy = retriever(manifest)["paginator"]["pagination_strategy"]
    strategy["page_size"] = 100
    strategy["stop_condition"] = "{{ False }}"
    assert edit_breakdown(manifest, make_manifest())["paginator"] == 2


def test_schema_type_change_is_one_edit():
    manifest = make_manifest()
    props = manifest["streams"][0]["schema_loader"]["schema"]["properties"]
    props["amount"] = {"type": "number"}
    props["name"] = {"type": ["null", "integer"]}
    props["extra"] = {"type": "string"}  # extra fields don't count
    assert edit_breakdown(manifest, make_manifest())["schema"] == 1


def test_nullable_type_is_not_an_edit():
    manifest = make_manifest()
    props = manifest["streams"][0]["schema_loader"]["schema"]["properties"]
    props["amount"] = {"type": ["null", "integer"]}
    assert count_edits(manifest, make_manifest()) == 0
