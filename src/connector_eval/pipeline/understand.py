"""Understand: ask the model for facts JSON and score it against the expected facts (DD-07)."""

from __future__ import annotations

import dataclasses
import json
import re
from typing import Any

from connector_eval.pipeline.prompts import render
from connector_eval.types import ApiConfig, ExpectedFacts

FACT_KEYS = [f.name for f in dataclasses.fields(ExpectedFacts)]
# Facts that only count when the config expects a value (e.g. no auth header for bearer auth).
OPTIONAL_FACTS = ("auth_header", "cursor_field")


def understand_prompt(cfg: ApiConfig, docs_text: str) -> str:
    return render("understand", endpoint=cfg.endpoint, stream_name=cfg.stream_name, docs=docs_text)


def parse_facts(text: str) -> dict[str, Any] | None:
    """Pull the first JSON object out of a model reply (with or without ``` fences)."""
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    candidates = [fenced.group(1)] if fenced else []
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data
    return None


def _normalize(key: str, value: Any) -> Any:
    if value is None:
        return None
    if key == "record_path":
        if isinstance(value, str):  # "data.items" or "data" -> ["data", "items"]
            value = [p for p in re.split(r"[./]", value) if p]
        return [str(p) for p in value]
    text = str(value).strip()
    if key == "base_url":
        return text.rstrip("/").lower()
    if key == "auth_header":
        return text.lower()
    return text


def score_facts(facts: dict[str, Any] | None, expected: ExpectedFacts) -> tuple[float, dict]:
    """Simple per-fact score: fraction of expected facts the model got exactly right.

    Returns (score between 0 and 1, {fact: True/False}).
    """
    per_fact: dict[str, bool] = {}
    for key in FACT_KEYS:
        want = getattr(expected, key)
        if key in OPTIONAL_FACTS and want is None:
            continue
        got = (facts or {}).get(key)
        per_fact[key] = _normalize(key, got) == _normalize(key, want)
    score = sum(per_fact.values()) / len(per_fact) if per_fact else 0.0
    return score, per_fact
