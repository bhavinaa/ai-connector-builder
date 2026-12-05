"""Small synthetic inputs shared by the scoring, trust-check and fix-effort unit tests."""

from __future__ import annotations

import copy
from typing import Any

from connector_eval.types import ApiConfig, ExpectedFacts, GroundTruth, RunResult

PAGE = 5
IDS = [f"r{i:02d}" for i in range(1, 13)]  # 12 records -> pages of 5, 5, 2


def make_cfg() -> ApiConfig:
    return ApiConfig(
        name="toy",
        group="mock",
        category="test",
        is_mock=True,
        in_airbyte_catalog=False,
        docs_path="apis/docs/toy.md",
        endpoint="/items",
        stream_name="items",
        page_size=PAGE,
        query_params={},
        expected=ExpectedFacts(
            base_url="http://toy",
            auth_type="bearer",
            pagination_style="cursor",
            record_path=["data"],
            primary_key="id",
            cursor_field="next",
        ),
    )


def make_record(rec_id: str) -> dict[str, Any]:
    return {"id": rec_id, "amount": int(rec_id[1:]) * 100, "name": f"Item {rec_id}"}


def make_gt() -> GroundTruth:
    return GroundTruth(
        api_name="toy",
        ids=list(IDS),
        count=len(IDS),
        pages_expected=3,
        spot_checks={"r01": {"amount": 100}, "r12": {"amount": 1200}},
        required_fields={"id": "string", "amount": "integer", "name": "string"},
        collected_at="2026-01-01T00:00:00Z",
    )


def page_response(ids: list[str], has_more: bool) -> dict[str, Any]:
    return {
        "url": "http://toy/items",
        "status": 200,
        "headers": {},
        "body": {"data": [make_record(i) for i in ids], "has_more": has_more},
    }


def make_run(
    ids: list[str] | None = None,
    pages: list[list[str]] | None = None,
    last_has_more: bool = False,
    **overrides: Any,
) -> RunResult:
    """A successful run returning `ids`, with responses split into pages of 5."""
    ids = IDS if ids is None else ids
    if pages is None:
        pages = [ids[i : i + PAGE] for i in range(0, len(ids), PAGE)] or [[]]
    responses = [page_response(p, has_more=True) for p in pages[:-1]]
    responses.append(page_response(pages[-1], has_more=last_has_more))
    fields = dict(
        records=[make_record(i) for i in ids],
        error_messages=[],
        pages_fetched=len(pages),
        hit_page_cap=False,
        hit_time_cap=False,
        wall_seconds=0.1,
        responses=responses,
    )
    fields.update(overrides)
    return RunResult(**fields)


_MANIFEST = {
    "version": "6.0.0",
    "type": "DeclarativeSource",
    "definitions": {
        "auth": {"type": "BearerAuthenticator", "api_token": "{{ config['api_key'] }}"},
    },
    "streams": [
        {
            "type": "DeclarativeStream",
            "name": "items",
            "primary_key": ["id"],
            "retriever": {
                "type": "SimpleRetriever",
                "requester": {
                    "type": "HttpRequester",
                    "url_base": "http://toy",
                    "path": "/items",
                    "authenticator": {"$ref": "#/definitions/auth"},
                },
                "record_selector": {
                    "type": "RecordSelector",
                    "extractor": {"type": "DpathExtractor", "field_path": ["data"]},
                },
                "paginator": {
                    "type": "DefaultPaginator",
                    "page_size_option": {
                        "type": "RequestOption",
                        "inject_into": "request_parameter",
                        "field_name": "limit",
                    },
                    "page_token_option": {
                        "type": "RequestOption",
                        "inject_into": "request_parameter",
                        "field_name": "after",
                    },
                    "pagination_strategy": {
                        "type": "CursorPagination",
                        "page_size": PAGE,
                        "cursor_value": "{{ last_record['id'] }}",
                        "stop_condition": "{{ not response['has_more'] }}",
                    },
                },
            },
            "schema_loader": {
                "type": "InlineSchemaLoader",
                "schema": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "amount": {"type": "integer"},
                        "name": {"type": "string"},
                    },
                },
            },
        }
    ],
}


def make_manifest() -> dict[str, Any]:
    return copy.deepcopy(_MANIFEST)


def retriever(manifest: dict[str, Any]) -> dict[str, Any]:
    return manifest["streams"][0]["retriever"]
