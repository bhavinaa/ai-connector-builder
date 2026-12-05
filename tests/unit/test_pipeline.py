import dataclasses

import yaml

from connector_eval.pipeline.generate import (
    extract_manifest_text,
    needs_repair,
    parse_manifest,
    repair_feedback,
    select_few_shot,
)
from connector_eval.pipeline.ingest import load_docs, trim_openapi
from connector_eval.pipeline.prompts import render
from connector_eval.pipeline.understand import parse_facts, score_facts
from connector_eval.types import REPO_ROOT, ApiConfig, RunResult

CFG = ApiConfig.load(REPO_ROOT / "apis" / "mock_billing.yaml")


def test_parse_facts_handles_fences_and_prose():
    assert parse_facts('Sure!\n```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_facts('The facts are {"a": 2} as requested') == {"a": 2}
    assert parse_facts("no json here") is None


def test_score_facts_per_fact():
    facts = {
        "base_url": "HTTP://127.0.0.1:8765/",  # normalized: case and trailing slash
        "auth_type": "bearer",
        "pagination_style": "offset",  # wrong
        "record_path": "entries",  # string form accepted
        "primary_key": "patron_ref",
        "cursor_field": "patron_ref",
        "auth_header": "ignored",  # not expected for bearer auth, so not scored
    }
    score, per_fact = score_facts(facts, CFG.expected)
    assert per_fact == {
        "base_url": True,
        "auth_type": True,
        "pagination_style": False,
        "record_path": True,
        "primary_key": True,
        "cursor_field": True,
    }
    assert score == 5 / 6
    assert score_facts(None, CFG.expected)[0] == 0.0


def test_trim_openapi_keeps_only_target_and_refs():
    spec = {
        "openapi": "3.0.0",
        "servers": [{"url": "https://api.x"}],
        "paths": {
            "/v1/customers": {
                "get": {
                    "responses": {
                        "200": {
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/CustomerList"}
                                }
                            }
                        }
                    }
                }
            },
            "/v1/charges": {"get": {"responses": {}}},
        },
        "components": {
            "schemas": {
                "CustomerList": {
                    "properties": {"data": {"items": {"$ref": "#/components/schemas/Customer"}}}
                },
                "Customer": {"properties": {"id": {"type": "string"}}},
                "Charge": {"properties": {}},
            },
            "securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}},
        },
    }
    trimmed = trim_openapi(spec, "/v1/customers")
    assert list(trimmed["paths"]) == ["/v1/customers"]
    assert set(trimmed["components"]["schemas"]) == {"CustomerList", "Customer"}
    assert "securitySchemes" in trimmed["components"]


def test_load_docs_trims_openapi_file(tmp_path):
    spec = {"openapi": "3.0.0", "paths": {"/a": {"get": {}}, "/b": {"get": {}}}}
    path = tmp_path / "spec.yaml"
    path.write_text(yaml.safe_dump(spec))
    docs = load_docs(dataclasses.replace(CFG, docs_path=str(path), endpoint="/a"))
    assert docs.format == "openapi" and "/b" not in docs.text and docs.tokens > 0


def test_prompts_tell_the_model_the_target():
    prompt = render(
        "generate",
        endpoint="/billing/v1/patrons",
        stream_name="patrons",
        page_size=5,
        query_params="none",
        facts="{}",
        examples="",
        docs="DOCS",
    )
    assert prompt.startswith("STAGE: generate")
    for text in ("/billing/v1/patrons", "patrons", "5", "{{ config['api_key'] }}", "DOCS"):
        assert text in prompt


def test_extract_and_parse_manifest():
    text = extract_manifest_text("Here:\n```yaml\nversion: 6.0.0\n```\nthanks")
    assert parse_manifest(text) == ({"version": "6.0.0"}, None)
    assert parse_manifest("a: [unclosed")[0] is None
    assert "mapping" in parse_manifest("- a list\n")[1]


def test_few_shot_excludes_target(tmp_path):
    for name in ["mock_billing", "mock_crm", "stripe"]:
        (tmp_path / f"{name}.yaml").write_text("x: 1\n")
    picked = select_few_shot(CFG, k=5, reference_dir=tmp_path)
    assert [p.stem for p in picked] == ["mock_crm", "stripe"]


def test_repair_feedback_and_retry_rules():
    ok = RunResult([{"id": 1}], [], 1, False, False, 0.1)
    assert not needs_repair(ok)
    empty = RunResult([], [], 1, False, False, 0.1)
    assert needs_repair(empty) and "0 records" in repair_feedback(empty, 50)
    capped = RunResult([{"id": 1}], [], 50, True, False, 0.1)
    assert needs_repair(capped) and "page cap" in repair_feedback(capped, 50)
    invalid = RunResult([], [], 0, False, False, 0.0, validation_error="bad field")
    assert repair_feedback(invalid, 50).endswith("bad field")


def test_trial_ids_differ_across_providers_and_similar_names():
    from connector_eval.pipeline import make_trial_id

    a = make_trial_id("x", "groq", "org/model", "zero_shot", 0)
    b = make_trial_id("x", "openrouter", "org/model", "zero_shot", 0)
    c = make_trial_id("x", "groq", "org-model", "zero_shot", 0)
    assert len({a, b, c}) == 3


def test_trim_openapi_keeps_path_servers_and_resolves_path_refs():
    spec = {
        "openapi": "3.1.0",
        "servers": [{"url": "https://default.x"}],
        "paths": {"/items": {"$ref": "#/components/pathItems/Items"}},
        "components": {
            "pathItems": {
                "Items": {
                    "servers": [{"url": "https://items.x"}],
                    "get": {"responses": {"200": {"$ref": "#/components/responses/Ok"}}},
                }
            },
            "responses": {"Ok": {"description": "ok"}},
        },
    }
    item = trim_openapi(spec, "/items")["paths"]["/items"]
    assert item["servers"] == [{"url": "https://items.x"}] and "get" in item
    assert "Ok" in trim_openapi(spec, "/items")["components"]["responses"]
