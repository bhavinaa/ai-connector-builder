import json

import httpx
import pytest

from connector_eval.models import (
    CachedModel,
    OllamaModel,
    OpenAICompatibleModel,
    ProviderError,
    ReplayModel,
    get_adapter,
    parse_model_spec,
)
from connector_eval.models.cache import cache_key
from connector_eval.types import Completion


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_parse_model_spec_splits_on_first_colon():
    assert parse_model_spec("openrouter:qwen/qwen3-coder:free") == (
        "openrouter",
        "qwen/qwen3-coder:free",
    )
    with pytest.raises(ValueError):
        parse_model_spec("unknown:model")
    with pytest.raises(ValueError):
        parse_model_spec("groq")


def test_get_adapter_knows_every_provider():
    for name in ("openrouter", "groq", "openai", "ollama"):
        assert get_adapter(name).provider == name


def test_openai_compatible_success_and_cost(monkeypatch):
    monkeypatch.setenv("TEST_KEY", "sk-test")
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["Authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "gpt-x-2026-01-01",
                "choices": [{"message": {"content": "hello"}}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 500},
            },
        )

    model = OpenAICompatibleModel(
        "openai", "https://api.test/v1", "TEST_KEY", {"gpt-x": (1.0, 2.0)}, _client(handler)
    )
    out = model.complete("hi", "gpt-x")
    assert out.text == "hello" and out.resolved_model_id == "gpt-x-2026-01-01"
    assert out.tokens_in == 1000 and out.tokens_out == 500
    assert out.est_cost_usd == pytest.approx((1000 * 1.0 + 500 * 2.0) / 1_000_000)
    assert seen["auth"] == "Bearer sk-test"
    assert seen["body"]["temperature"] == 0.2


def test_openai_compatible_errors_are_provider_errors(monkeypatch):
    monkeypatch.delenv("TEST_KEY", raising=False)
    model = OpenAICompatibleModel("groq", "https://x", "TEST_KEY", client=_client(None))
    with pytest.raises(ProviderError, match="not set"):
        model.complete("hi", "m")

    monkeypatch.setenv("TEST_KEY", "k")
    rate_limited = _client(lambda r: httpx.Response(429, text="slow down"))
    model = OpenAICompatibleModel("groq", "https://x", "TEST_KEY", client=rate_limited)
    with pytest.raises(ProviderError, match="429"):
        model.complete("hi", "m")

    def timeout(request):
        raise httpx.ReadTimeout("timed out", request=request)

    model = OpenAICompatibleModel("groq", "https://x", "TEST_KEY", client=_client(timeout))
    with pytest.raises(ProviderError, match="request failed"):
        model.complete("hi", "m")


def test_ollama_adapter():
    def handler(request):
        assert request.url.path == "/api/chat"
        return httpx.Response(
            200,
            json={
                "model": "llama3",
                "message": {"content": "ok"},
                "prompt_eval_count": 3,
                "eval_count": 2,
            },
        )

    out = OllamaModel("http://ollama:11434", _client(handler)).complete("hi", "llama3")
    assert (out.text, out.tokens_in, out.tokens_out, out.provider) == ("ok", 3, 2, "ollama")


def test_replay_model_returns_in_order_and_checks_stage():
    model = ReplayModel([{"stage": "understand", "text": "a"}, {"text": "b"}])
    assert model.complete("STAGE: understand\n...", "m").text == "a"
    assert model.complete("anything", "m").text == "b"
    with pytest.raises(ProviderError):
        model.complete("more", "m")

    wrong_stage = ReplayModel([{"stage": "repair", "text": "x"}])
    with pytest.raises(ProviderError, match="stage"):
        wrong_stage.complete("STAGE: generate", "m")


class _CountingModel:
    provider = "fake"

    def __init__(self):
        self.calls = 0

    def complete(self, prompt, model):
        self.calls += 1
        return Completion(f"reply {self.calls}", model, "fake", model, 1, 1, 0.1)


def test_cache_key_includes_repeat_index():
    assert cache_key("p", "m", "prompt", 0) != cache_key("p", "m", "prompt", 1)
    assert cache_key("p", "m", "prompt", 0) == cache_key("p", "m", "prompt", 0)


def test_cached_model_reuses_only_same_repeat(tmp_path):
    inner = _CountingModel()
    assert CachedModel(inner, repeat_index=0, cache_dir=tmp_path).complete("p", "m").text == (
        "reply 1"
    )
    rerun = CachedModel(inner, repeat_index=0, cache_dir=tmp_path)
    assert rerun.complete("p", "m").text == "reply 1"  # served from disk
    assert inner.calls == 1 and rerun.hits == 1

    second_repeat = CachedModel(inner, repeat_index=1, cache_dir=tmp_path)
    assert second_repeat.complete("p", "m").text == "reply 2"  # independent sample
    assert inner.calls == 2
