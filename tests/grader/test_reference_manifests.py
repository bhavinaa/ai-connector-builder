"""Test the tester: every mock reference manifest reaches Level 3 (DD-22, architecture §10).

Each manifest is run by the pinned Airbyte CDK against the local mock API, and the record IDs it
returns must equal the committed ground truth as a multiset (so duplicates are caught too).
"""

from __future__ import annotations

import json
import os
from collections import Counter

import pytest
import yaml
from airbyte_cdk.sources.declarative.concurrent_declarative_source import (
    ConcurrentDeclarativeSource,
)

from connector_eval import ground_truth
from connector_eval.runner import run_manifest
from connector_eval.types import ApiConfig, load_all_configs

MOCKS = [c for c in load_all_configs() if c.is_mock]
REAL = [c for c in load_all_configs() if not c.is_mock]


def _load_manifest(cfg: ApiConfig) -> dict:
    return yaml.safe_load(cfg.reference_manifest_path.read_text())


def _record_id(cfg: ApiConfig, record: dict) -> str:
    return str(ground_truth.get_path(record, cfg.expected.primary_key))


@pytest.mark.parametrize("cfg", MOCKS, ids=lambda c: c.name)
def test_mock_reference_manifest_reaches_level_3(mock_api, cfg):
    manifest = mock_api.rebase(_load_manifest(cfg))
    result = run_manifest(manifest, {"api_key": "test-key"})

    assert result.validation_error is None
    assert result.error_messages == []
    truth = json.loads(cfg.ground_truth_path.read_text())
    ids = [_record_id(cfg, r) for r in result.records]
    assert Counter(ids) == Counter(truth["ids"])  # multiset: catches missing and duplicate IDs

    # Level 2 style check: spot-checked values come through unchanged.
    by_id = {_record_id(cfg, r): r for r in result.records}
    for record_id, expected in truth["spot_checks"].items():
        for field, value in expected.items():
            assert by_id[record_id][field] == value


def test_wrong_key_does_not_pass(mock_api):
    cfg = next(c for c in MOCKS if c.name == "mock_billing")
    result = run_manifest(mock_api.rebase(_load_manifest(cfg)), {"api_key": "wrong"})
    assert not result.records
    assert result.error_messages


@pytest.mark.parametrize("cfg", REAL, ids=lambda c: c.name)
def test_real_reference_manifest_is_valid(cfg):
    # Real targets can't be run offline; at least check the CDK accepts the manifest.
    manifest = _load_manifest(cfg)
    config = {"api_key": "x", "__injected_declarative_manifest": manifest}
    ConcurrentDeclarativeSource(source_config=manifest, config=config, catalog=None, state=None)


@pytest.mark.live
@pytest.mark.parametrize("cfg", REAL, ids=lambda c: c.name)
def test_real_reference_manifest_matches_ground_truth(cfg):
    key = os.environ.get(cfg.secret_env or "")
    if not key or not cfg.ground_truth_path.exists():
        pytest.skip(f"needs ${cfg.secret_env} and ground_truth/{cfg.name}.json")
    result = run_manifest(_load_manifest(cfg), {"api_key": key})
    truth = json.loads(cfg.ground_truth_path.read_text())
    assert Counter(_record_id(cfg, r) for r in result.records) == Counter(truth["ids"])
