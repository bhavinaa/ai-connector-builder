"""The ground-truth collector reproduces the committed answer keys from the mock API."""

from __future__ import annotations

import json
import os
from dataclasses import asdict

import pytest

from connector_eval import ground_truth
from connector_eval.types import load_all_configs

MOCKS = [c for c in load_all_configs() if c.is_mock]
REAL = [c for c in load_all_configs() if not c.is_mock]


@pytest.mark.parametrize("cfg", MOCKS, ids=lambda c: c.name)
def test_collector_matches_committed_ground_truth(mock_api, cfg):
    fresh = asdict(ground_truth.collect(cfg, base_url=mock_api.base_url))
    committed = json.loads(cfg.ground_truth_path.read_text())
    fresh.pop("collected_at")
    committed.pop("collected_at")
    assert fresh == committed


def test_get_path_reads_nested_fields():
    record = {"id": {"record_id": "abc"}, "n": 1}
    assert ground_truth.get_path(record, "id.record_id") == "abc"
    assert ground_truth.get_path(record, "n") == 1


def test_json_type_names():
    assert ground_truth.json_type(True) == "boolean"
    assert ground_truth.json_type(3) == "integer"
    assert ground_truth.json_type(3.5) == "number"
    assert ground_truth.json_type("x") == "string"
    assert ground_truth.json_type({}) == "object"
    assert ground_truth.json_type([]) == "array"
    assert ground_truth.json_type(None) == "null"


def test_field_type_skips_nulls():
    records = [{"email": None}, {"email": "a@example.com"}]
    assert ground_truth._field_type(records, "email") == "string"
    assert ground_truth._field_type([{"email": None}], "email") == "null"


def test_real_target_without_key_fails_clearly(monkeypatch):
    stripe = next(c for c in REAL if c.name == "stripe")
    monkeypatch.delenv(stripe.secret_env, raising=False)
    with pytest.raises(RuntimeError, match=stripe.secret_env):
        ground_truth.collect(stripe)


@pytest.mark.live
@pytest.mark.parametrize("cfg", REAL, ids=lambda c: c.name)
def test_collect_real_target(cfg):
    if cfg.name != "github" and not os.environ.get(cfg.secret_env or ""):
        pytest.skip(f"${cfg.secret_env} not set")
    truth = ground_truth.collect(cfg)
    assert truth.count == len(truth.ids)
    assert truth.pages_expected >= 3
