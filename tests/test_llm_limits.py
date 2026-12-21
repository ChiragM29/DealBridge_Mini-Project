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
    inits: list = []

    def __init__(self, **kwargs):
        FakeOpenAI.inits.append(kwargs)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        FakeOpenAI.requests.append(dict(kwargs))
        outcome = FakeOpenAI.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.fixture(autouse=True)
def fake_provider(monkeypatch, tmp_path):
    FakeOpenAI.outcomes, FakeOpenAI.requests, FakeOpenAI.inits = [], [], []
    monkeypatch.setattr(llm, "OpenAI", FakeOpenAI)
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")
    monkeypatch.setenv("LLM_CACHE", "0")
    monkeypatch.setenv("LLM_CACHE_FILE", str(tmp_path / "cache.jsonl"))
    monkeypatch.setenv("LLM_REASONING_EFFORT", "low")
    for name in ("LLM_REUSE", "LLM_FALLBACK", "LLM_USAGE_FILE", "LLM_TIMEOUT", "LLM_CLIENT_RETRIES", "GROQ_MORE_MODELS"):
        monkeypatch.delenv(name, raising=False)  # the demo settings are off unless a test switches them on
    monkeypatch.setenv("LLM_REUSE_FILE", str(tmp_path / "reuse.jsonl"))
    monkeypatch.setattr(llm, "_PAUSED", {})
    monkeypatch.setattr(llm, "_MODEL_PAUSED", {})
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


# ------------------------------------------------------------------ local model (Ollama)

def test_local_model_needs_no_key_and_uses_the_local_address(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    FakeOpenAI.outcomes = [answer("hi")]
    assert llm.ask("hello") == "hi"
    init, request = FakeOpenAI.inits[0], FakeOpenAI.requests[0]
    assert init["base_url"] == "http://localhost:11434/v1" and init["timeout"] == 300
    assert request["model"] == "qwen2.5:7b-instruct" and "extra_body" not in request


def test_local_address_and_model_can_be_changed(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://192.168.1.5:11434/v1")
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.1:8b")
    FakeOpenAI.outcomes = [answer()]
    llm.ask("x")
    assert FakeOpenAI.inits[0]["base_url"] == "http://192.168.1.5:11434/v1"
    assert FakeOpenAI.requests[0]["model"] == "llama3.1:8b"


def test_cloud_providers_still_demand_a_key_and_have_a_normal_timeout(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(RuntimeError):
        llm.ask("x")
    monkeypatch.setenv("GROQ_API_KEY", "k")
    FakeOpenAI.outcomes = [answer()]
    llm.ask("x")
    assert FakeOpenAI.inits[-1]["timeout"] == 60


def test_cached_replies_are_kept_apart_per_provider(monkeypatch):
    monkeypatch.setenv("LLM_CACHE", "1")
    FakeOpenAI.outcomes = [answer("cloud"), answer("local")]
    assert llm.ask("q", temperature=0, model="same-name") == "cloud"
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    assert llm.ask("q", temperature=0, model="same-name") == "local"


def test_unknown_provider_is_rejected(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "skynet")
    with pytest.raises(ValueError):
        llm.ask("x")


# ------------------------------------------------------------------ demo mode: reuse, fallback, today's tokens

def connection_lost():
    from openai import APIConnectionError
    return APIConnectionError(request=httpx.Request("POST", "https://x"))


def test_reuse_gives_the_same_words_for_the_same_request_even_when_creative(monkeypatch):
    monkeypatch.setenv("LLM_REUSE", "1")
    FakeOpenAI.outcomes = [answer("first"), answer("second")]
    assert llm.ask("same", temperature=0.7) == "first"
    assert llm.ask("same", temperature=0.7) == "first"  # a rehearsed situation costs nothing the second time
    assert len(FakeOpenAI.requests) == 1 and llm.USAGE["reused"] == 1
    assert llm.ask("other", temperature=0.7) == "second"


def test_reused_words_play_on_a_server_without_a_key_and_only_new_requests_need_one(monkeypatch):
    monkeypatch.setenv("LLM_REUSE", "1")
    FakeOpenAI.outcomes = [answer("rehearsed words")]
    llm.ask("rehearsed", temperature=0.7)
    monkeypatch.delenv("GROQ_API_KEY")  # for example the website on the internet before its key is added
    assert llm.ask("rehearsed", temperature=0.7) == "rehearsed words" and len(FakeOpenAI.requests) == 1
    with pytest.raises(RuntimeError, match="No API key"):
        llm.ask("never said before", temperature=0.7)


def test_reused_words_still_play_when_the_local_model_stands_in(monkeypatch):
    monkeypatch.setenv("LLM_REUSE", "1")
    FakeOpenAI.outcomes = [answer("written on groq")]
    llm.ask("rehearsed", temperature=0.7)
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    assert llm.ask("rehearsed", temperature=0.7) == "written on groq" and len(FakeOpenAI.requests) == 1


def test_a_spent_daily_limit_moves_the_call_to_the_local_model_and_it_stays_there(monkeypatch):
    monkeypatch.setenv("LLM_FALLBACK", "ollama")
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    FakeOpenAI.outcomes = [rate_limit("tokens per day (TPD): Limit 200000, Used 199990."), answer("local one"), answer("local two")]
    assert llm.ask("a") == "local one"
    assert llm.ask("b") == "local two"  # straight to the local model: no second try on the spent provider
    assert [r["model"] for r in FakeOpenAI.requests] == ["openai/gpt-oss-120b", "qwen2.5:7b-instruct", "qwen2.5:7b-instruct"]
    assert llm.USAGE["fallback_calls"] == 2 and "daily limit" in llm.status()["paused"]["groq"]


def test_a_lost_connection_moves_the_call_to_the_local_model(monkeypatch):
    monkeypatch.setenv("LLM_FALLBACK", "ollama")
    FakeOpenAI.outcomes = [connection_lost(), answer("local")]
    assert llm.ask("a") == "local" and "could not be reached" in llm.status()["paused"]["groq"]


def test_without_a_fallback_a_lost_connection_is_reported(monkeypatch):
    FakeOpenAI.outcomes = [connection_lost()]
    with pytest.raises(Exception, match="Connection"):
        llm.ask("a")


def test_todays_tokens_are_counted_per_provider(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_USAGE_FILE", str(tmp_path / "usage.json"))
    FakeOpenAI.outcomes = [answer(), answer()]
    llm.ask("a")
    llm.ask("b")
    today = llm.usage_today()
    assert today["groq"] == {"calls": 2, "tokens": 30} and llm.status()["daily_requests"] == 100


def test_the_wait_for_a_cloud_reply_can_be_shortened(monkeypatch):
    monkeypatch.setenv("LLM_TIMEOUT", "25")
    monkeypatch.setenv("LLM_CLIENT_RETRIES", "0")
    FakeOpenAI.outcomes = [answer(), answer()]
    llm.ask("a")
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    llm.ask("b")
    assert (FakeOpenAI.inits[0]["timeout"], FakeOpenAI.inits[0]["max_retries"]) == (25, 0)
    assert FakeOpenAI.inits[1]["timeout"] == 300  # the local model is slow and keeps its own wait


# ------------------------------------------------------------------ the website's other Groq models (GROQ_MORE_MODELS)

MORE = "openai/gpt-oss-20b,qwen/qwen3.8-27b"
DAILY = "Rate limit reached for model `x` on requests per day (RPD): Limit 100, Used 100, Requested 1."


def test_the_website_moves_to_the_next_groq_model_when_one_has_used_up_its_day(monkeypatch):
    monkeypatch.setenv("GROQ_MORE_MODELS", MORE)
    FakeOpenAI.outcomes = [rate_limit(DAILY), answer("from 20b"), answer("20b again")]
    assert llm.ask("a") == "from 20b"
    assert llm.ask("b") == "20b again"  # the spent model is not asked again for a while
    assert [r["model"] for r in FakeOpenAI.requests] == ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "openai/gpt-oss-20b"]
    assert llm.USAGE["next_model_calls"] == 2 and llm.status()["spent_models"] == ["openai/gpt-oss-120b"]
    assert llm.status()["paused"] == {} and llm.LAST["model"] == "openai/gpt-oss-20b"  # Groq itself still answers


def test_when_every_groq_model_has_used_up_its_day_the_local_model_speaks(monkeypatch):
    monkeypatch.setenv("GROQ_MORE_MODELS", MORE)
    monkeypatch.setenv("LLM_FALLBACK", "ollama")
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    FakeOpenAI.outcomes = [rate_limit(DAILY), rate_limit(DAILY), rate_limit(DAILY), answer("local"), answer("local again")]
    assert llm.ask("a") == "local"
    assert llm.ask("b") == "local again"  # straight to the local model
    assert [r["model"] for r in FakeOpenAI.requests] == ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b",
                                                          "qwen2.5:7b-instruct", "qwen2.5:7b-instruct"]
    assert "daily limits of its 3 models" in llm.status()["paused"]["groq"]


def test_on_a_server_without_a_local_model_the_spent_limits_are_reported_and_not_asked_again(monkeypatch):
    monkeypatch.setenv("GROQ_MORE_MODELS", MORE)
    FakeOpenAI.outcomes = [rate_limit(DAILY), rate_limit(DAILY), rate_limit(DAILY)]
    with pytest.raises(llm.QuotaExhausted):
        llm.ask("a")
    with pytest.raises(llm.QuotaExhausted):  # the negotiators then say their moves in plain sentences
        llm.ask("b")
    assert len(FakeOpenAI.requests) == 3


def test_a_call_that_names_its_model_keeps_it_even_on_the_website(monkeypatch):
    monkeypatch.setenv("GROQ_MORE_MODELS", MORE)
    FakeOpenAI.outcomes = [rate_limit(DAILY)]
    with pytest.raises(llm.QuotaExhausted):
        llm.ask("a", model="openai/gpt-oss-120b")  # an experiment must stop, not quietly change model
    assert [r["model"] for r in FakeOpenAI.requests] == ["openai/gpt-oss-120b"]


def test_without_the_setting_a_spent_day_still_stops_the_call(monkeypatch):
    FakeOpenAI.outcomes = [rate_limit(DAILY)]
    with pytest.raises(llm.QuotaExhausted):
        llm.ask("a")
    assert len(FakeOpenAI.requests) == 1 and llm.model_chain() == ["openai/gpt-oss-120b"]


def test_a_lost_connection_skips_the_other_groq_models(monkeypatch):
    monkeypatch.setenv("GROQ_MORE_MODELS", MORE)
    monkeypatch.setenv("LLM_FALLBACK", "ollama")
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    FakeOpenAI.outcomes = [connection_lost(), answer("local")]
    assert llm.ask("a") == "local"
    assert [r["model"] for r in FakeOpenAI.requests] == ["openai/gpt-oss-120b", "qwen2.5:7b-instruct"]


def test_todays_requests_are_counted_per_model_and_the_limit_covers_every_model(monkeypatch, tmp_path):
    monkeypatch.setenv("GROQ_MORE_MODELS", MORE)
    monkeypatch.setenv("LLM_USAGE_FILE", str(tmp_path / "usage.json"))
    FakeOpenAI.outcomes = [answer(), rate_limit(DAILY), answer()]
    llm.ask("a")
    llm.ask("b")
    today, s = llm.usage_today(), llm.status()
    assert today["groq"] == {"calls": 2, "tokens": 30}
    assert today["models"] == {"groq openai/gpt-oss-120b": {"calls": 1, "tokens": 15},
                               "groq openai/gpt-oss-20b": {"calls": 1, "tokens": 15}}
    assert s["models"] == ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"] and s["daily_requests"] == 300


def test_a_model_listed_twice_is_asked_once(monkeypatch):
    monkeypatch.setenv("GROQ_MORE_MODELS", "openai/gpt-oss-120b, openai/gpt-oss-20b,openai/gpt-oss-20b")
    assert llm.model_chain() == ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]


def test_the_gemini_default_is_a_model_google_still_serves(monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    assert llm.default_model("gemini") == "gemini-3.5-flash-lite"  # gemini-2.0-flash was shut down on 1 June 2026
