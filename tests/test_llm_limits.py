from types import SimpleNamespace

import httpx
import pytest
from openai import BadRequestError, RateLimitError

import llm


def rate_limit(message):
    return RateLimitError(message, response=httpx.Response(429, request=httpx.Request("POST", "https://x")), body=None)


def bad_request():
    return BadRequestError("unsupported", response=httpx.Response(400, request=httpx.Request("POST", "https://x")), body=None)


def answer(text="OK", prompt_tokens=10, completion_tokens=5):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
                           usage=SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens))


class FakeOpenAI:
    """Replays scripted outcomes (answers or exceptions) and records every request."""

    outcomes: list = []
    requests: list = []

    def __init__(self, **kwargs):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        FakeOpenAI.requests.append(dict(kwargs))
        outcome = FakeOpenAI.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.fixture(autouse=True)
def fake_provider(monkeypatch, tmp_path):
    FakeOpenAI.outcomes, FakeOpenAI.requests = [], []
    monkeypatch.setattr(llm, "OpenAI", FakeOpenAI)
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")
    monkeypatch.setenv("LLM_CACHE", "0")
    monkeypatch.setenv("LLM_CACHE_FILE", str(tmp_path / "cache.jsonl"))
    monkeypatch.setenv("LLM_REASONING_EFFORT", "low")
    llm.reset_usage()
    sleeps = []
    monkeypatch.setattr(llm.time, "sleep", sleeps.append)
    return sleeps


@pytest.mark.parametrize("message, seconds", [
    ("Please try again in 5m21.84s. Need more tokens?", 321.84),
    ("Please try again in 7.5s.", 7.5),
    ("Please try again in 850ms.", 0.85),
    ("Please try again in 2m0s.", 120),
])
def test_wait_time_is_read_from_the_message(message, seconds):
    assert llm.retry_seconds(message) == pytest.approx(seconds)


def test_message_without_a_wait_time():
    assert llm.retry_seconds("Rate limit reached.") is None


@pytest.mark.parametrize("message, daily", [
    ("... on tokens per day (TPD): Limit 200000, Used 199193 ...", True),
    ("... on requests per day (RPD): Limit 1000 ...", True),
    ("... on tokens per minute (TPM): Limit 8000, Used 7900 ...", False),
])
def test_daily_limits_are_told_apart_from_per_minute_limits(message, daily):
    assert llm.is_daily_limit(message) is daily


def test_per_minute_limit_waits_then_succeeds(fake_provider):
    FakeOpenAI.outcomes = [rate_limit("tokens per minute (TPM). Please try again in 4.2s."), answer("hello")]
    assert llm.ask("hi") == "hello"
    assert fake_provider == [pytest.approx(5.2)] and llm.USAGE["calls"] == 1
    assert llm.USAGE["prompt_tokens"] == 10 and llm.USAGE["completion_tokens"] == 5


def test_daily_limit_stops_immediately_without_waiting(fake_provider):
    FakeOpenAI.outcomes = [rate_limit("tokens per day (TPD): Limit 200000, Used 199193. Please try again in 5m21.84s.")]
    with pytest.raises(llm.QuotaExhausted):
        llm.ask("hi")
    assert fake_provider == [] and len(FakeOpenAI.requests) == 1


def test_a_very_long_per_minute_wait_is_not_slept_through(fake_provider):
    FakeOpenAI.outcomes = [rate_limit("tokens per minute (TPM). Please try again in 10m0s.")]
    with pytest.raises(RateLimitError):
        llm.ask("hi")
    assert fake_provider == []


def test_gives_up_after_several_per_minute_limits(fake_provider):
    FakeOpenAI.outcomes = [rate_limit("tokens per minute (TPM). Please try again in 1s.") for _ in range(4)]
    with pytest.raises(RateLimitError):
        llm.ask("hi")
    assert len(FakeOpenAI.requests) == 4


def test_each_call_can_pick_its_own_model():
    FakeOpenAI.outcomes = [answer(), answer()]
    llm.ask("a")
    llm.ask("b", model="openai/gpt-oss-20b")
    assert [r["model"] for r in FakeOpenAI.requests] == ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]


def test_reasoning_effort_is_only_sent_to_models_that_support_it(monkeypatch):
    FakeOpenAI.outcomes = [answer(), answer()]
    llm.ask("a")
    monkeypatch.setenv("GROQ_MODEL", "other-model")
    llm.ask("b")
    assert FakeOpenAI.requests[0]["extra_body"] == {"reasoning_effort": "low"}
    assert "extra_body" not in FakeOpenAI.requests[1]


def test_unsupported_options_are_dropped_and_the_call_retried():
    FakeOpenAI.outcomes = [bad_request(), answer('{"a": 1}')]
    assert llm.ask_json("give json") == {"a": 1}
    assert "response_format" in FakeOpenAI.requests[0] and "response_format" not in FakeOpenAI.requests[1]


def test_cache_makes_a_repeated_identical_request_free(monkeypatch):
    monkeypatch.setenv("LLM_CACHE", "1")
    FakeOpenAI.outcomes = [answer("first"), answer("other")]
    assert llm.ask("same", temperature=0) == "first"
    assert llm.ask("same", temperature=0) == "first"
    assert len(FakeOpenAI.requests) == 1 and llm.USAGE["cache_hits"] == 1
    assert llm.ask("different", temperature=0) == "other"


def test_cache_is_not_used_for_creative_calls_or_when_switched_off(monkeypatch):
    FakeOpenAI.outcomes = [answer("a"), answer("b"), answer("c")]
    monkeypatch.setenv("LLM_CACHE", "1")
    llm.ask("x", temperature=0.5)
    llm.ask("x", temperature=0.5)
    monkeypatch.setenv("LLM_CACHE", "0")
    llm.ask("y", temperature=0)
    assert len(FakeOpenAI.requests) == 3


def test_a_cached_reply_does_not_leak_between_models(monkeypatch):
    monkeypatch.setenv("LLM_CACHE", "1")
    FakeOpenAI.outcomes = [answer("from-120b"), answer("from-20b")]
    assert llm.ask("q", temperature=0) == "from-120b"
    assert llm.ask("q", temperature=0, model="openai/gpt-oss-20b") == "from-20b"


def test_pinned_callers_use_their_model():
    FakeOpenAI.outcomes = [answer('{"x": 1}'), answer("plain")]
    assert llm.json_caller("openai/gpt-oss-20b")("p", "s") == {"x": 1}
    assert llm.text_caller("openai/gpt-oss-20b")("p", "s") == "plain"
    assert {r["model"] for r in FakeOpenAI.requests} == {"openai/gpt-oss-20b"}
