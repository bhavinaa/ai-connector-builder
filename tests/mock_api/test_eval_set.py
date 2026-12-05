"""The 10 eval targets are complete and consistent (configs, docs, reference manifests)."""

from __future__ import annotations

import json
from dataclasses import fields

import pytest
import yaml

from connector_eval.types import REPO_ROOT, GroundTruth, load_all_configs

CONFIGS = load_all_configs()
MOCKS = [c for c in CONFIGS if c.is_mock]
EXPECTED_NAMES = {
    "mock_billing", "mock_crm", "mock_orders", "mock_tickets", "mock_internal",
    "stripe", "hubspot", "github", "lemonsqueezy", "attio",
}  # fmt: skip


def test_all_ten_targets_present():
    assert {c.name for c in CONFIGS} == EXPECTED_NAMES


def test_lineup_covers_every_pagination_style():
    styles = {c.expected.pagination_style for c in CONFIGS}
    assert {"cursor", "offset", "page_number", "link_header"} <= styles


@pytest.mark.parametrize("cfg", CONFIGS, ids=lambda c: c.name)
def test_config_is_consistent(cfg):
    assert (REPO_ROOT / cfg.docs_path).exists(), "docs given to the model are missing"
    assert cfg.reference_manifest_path.exists(), "every target needs a reference manifest (DD-22)"
    assert cfg.page_size == 5
    assert cfg.is_mock == (cfg.group == "mock")
    if cfg.is_mock:
        assert cfg.secret_env is None
    else:
        assert cfg.secret_env


@pytest.mark.parametrize("cfg", CONFIGS, ids=lambda c: c.name)
def test_reference_manifest_matches_config(cfg):
    manifest = yaml.safe_load(cfg.reference_manifest_path.read_text())
    stream = manifest["streams"][0]
    requester = stream["retriever"]["requester"]
    assert stream["name"] == cfg.stream_name
    assert requester["url_base"] == cfg.expected.base_url
    assert requester["path"] == cfg.endpoint
    extractor = stream["retriever"]["record_selector"]["extractor"]
    assert extractor["field_path"] == cfg.expected.record_path


@pytest.mark.parametrize("cfg", MOCKS, ids=lambda c: c.name)
def test_docs_do_not_leak_the_manifest(cfg):
    docs = (REPO_ROOT / cfg.docs_path).read_text()
    for airbyte_word in ("DeclarativeSource", "DpathExtractor", "CursorPagination", "manifest"):
        assert airbyte_word not in docs


@pytest.mark.parametrize("cfg", MOCKS, ids=lambda c: c.name)
def test_mock_ground_truth_committed_and_valid(cfg):
    raw = json.loads(cfg.ground_truth_path.read_text())
    assert set(raw) == {f.name for f in fields(GroundTruth)}
    truth = GroundTruth(**raw)
    assert truth.api_name == cfg.name
    assert truth.count == len(truth.ids) == len(set(truth.ids))
    assert truth.pages_expected >= 3  # DD-18
    assert set(truth.spot_checks) <= set(truth.ids)
    assert cfg.expected.primary_key in truth.required_fields
