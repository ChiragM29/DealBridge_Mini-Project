"""Tiny wrapper so the rest of DealBridge can talk to an LLM in one line.

Groq, Gemini and a local Ollama server all expose an OpenAI-compatible API, so one client works for all three.

Free plans have hard limits (for example 200,000 tokens per day per model on Groq), so this module also:
  - raises QuotaExhausted when a DAILY limit is hit, so an experiment stops instead of quietly degrading;
  - waits and retries when only a per-minute limit is hit;
  - counts tokens in USAGE, so you can see what a run costs;
  - can cache replies on disk (LLM_CACHE=1) so repeating an identical request costs nothing;
  - lets each call choose its own model, because every model has its own daily limit.

For the live demonstration (serve_web.py switches these on):
  - LLM_REUSE=1 reuses the reply the model already gave to exactly the same request, at any temperature (file LLM_REUSE_FILE),
    so a rehearsed negotiation plays again without spending tokens or needing the internet;
  - GROQ_MORE_MODELS lists more Groq models to use, one after another, when the one before has used up its own daily limit
    (on Groq's free plan every model has its own: 100 requests a day each, read from this account's replies in December 2026);
    a call that names its model, such as an experiment's, keeps that model and still stops when its limit is spent;
  - LLM_FALLBACK=ollama moves a call to the local model when the main provider's daily limits are spent or it cannot be reached,
    and keeps using the local model for a while before trying the main provider again;
  - LLM_USAGE_FILE keeps a count of calls and tokens per provider (and per model) for today, which the website shows.
"""
import hashlib
import json
import os
import re
import time
from datetime import date
from pathlib import Path

from dotenv import load_dotenv
from openai import APIConnectionError, APITimeoutError, BadRequestError, OpenAI, RateLimitError

load_dotenv()

TRUE = ("1", "true", "yes")
QUOTA_PAUSE = 30 * 60  # after a spent daily limit, use the fallback for this many seconds before trying the main provider again
OFFLINE_PAUSE = 60  # the same after the main provider could not be reached


class QuotaExhausted(RuntimeError):
    """A daily limit is used up. Waiting a few seconds will not help."""


PROVIDERS = {
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "key_env": "GROQ_API_KEY",
        "model_env": "GROQ_MODEL",
        "default_model": "openai/gpt-oss-120b",
        "more_models_env": "GROQ_MORE_MODELS",
        # The free plan's requests a day for EACH model, from the x-ratelimit-limit-requests header of this account's replies
        # (openai/gpt-oss-120b, openai/gpt-oss-20b and qwen/qwen3.8-27b: 100 each on 17 and 19 December 2026).
        "daily_requests": 100,
    },
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "key_env": "GEMINI_API_KEY",
        "model_env": "GEMINI_MODEL",
        # Google's model list (19 December 2026): gemini-2.0-flash was shut down on 1 June 2026, and the Flash-Lite models are
        # the ones offered on the free tier. Never run against the real service: the team has no Gemini key.
        "default_model": "gemini-3.5-flash-lite",
    },
    # A model running on this computer through Ollama: free, no key, no daily limit, works offline.
    "ollama": {
        "base_url": "http://localhost:11434/v1",
        "base_url_env": "OLLAMA_BASE_URL",
        "key_env": None,
        "model_env": "OLLAMA_MODEL",
        "default_model": "qwen2.5:7b-instruct",
        "timeout": 300,
    },
}

USAGE = {"calls": 0, "cache_hits": 0, "reused": 0, "fallback_calls": 0, "next_model_calls": 0, "prompt_tokens": 0,
         "completion_tokens": 0}
LAST = {"provider": None, "model": None, "reason": None}  # who answered the last call, and why it was not the main provider
_PAUSED: dict[str, tuple[float, str]] = {}  # provider -> (until, reason) after a spent daily limit or a lost connection
_MODEL_PAUSED: dict[tuple[str, str], float] = {}  # (provider, model) -> until, after that model's own daily limit is spent


def reset_usage() -> None:
    for k in USAGE:
        USAGE[k] = 0


def _settings(model: str | None = None, provider: str | None = None):
    name = (provider or os.getenv("LLM_PROVIDER", "groq")).lower()
    if name not in PROVIDERS:
        raise ValueError(f"LLM_PROVIDER must be one of {list(PROVIDERS)}, got '{name}'")
    cfg = PROVIDERS[name]
    if cfg["key_env"] is None:  # a local server needs no key
        key = "not-needed"
    else:
        key = os.getenv(cfg["key_env"], "").strip()
        if not key:
            raise RuntimeError(
                f"No API key found. Copy .env.example to .env and set {cfg['key_env']}."
            )
    base_url = os.getenv(cfg.get("base_url_env", ""), "").strip() or cfg["base_url"]
    return base_url, key, model or os.getenv(cfg["model_env"], cfg["default_model"])


def provider_name() -> str:
    return os.getenv("LLM_PROVIDER", "groq").lower()


def provider_timeout(provider: str | None = None) -> int:
    """Seconds to wait for one reply: the local model's own (it is slow), else 60, or LLM_TIMEOUT for the cloud providers."""
    cfg = PROVIDERS.get(provider or provider_name(), {})
    if "timeout" in cfg:
        return cfg["timeout"]
    return int(os.getenv("LLM_TIMEOUT") or 60)


def fallback_name() -> str | None:
    name = os.getenv("LLM_FALLBACK", "").strip().lower()
    return name if name and name != provider_name() else None


def default_model(provider: str | None = None) -> str:
    cfg = PROVIDERS[provider or provider_name()]
    return os.getenv(cfg["model_env"], cfg["default_model"])


def model_chain(provider: str | None = None) -> list[str]:
    """The models a call that names none is tried on, in order: the provider's own model, then the ones its more-models
    setting lists (GROQ_MORE_MODELS; only the website sets it, in serve_web.py)."""
    name = provider or provider_name()
    env = PROVIDERS[name].get("more_models_env")
    more = [m.strip() for m in os.getenv(env, "").split(",") if m.strip()] if env else []
    first = default_model(name)
    return [first] + [m for m in dict.fromkeys(more) if m != first]


def reuse_on() -> bool:
    return os.getenv("LLM_REUSE", "0").lower() in TRUE


# ----------------------------------------------------------------------- cache

def _cache_file() -> Path:
    return Path(os.getenv("LLM_CACHE_FILE", "runs/llm_cache.jsonl"))


def _reuse_file() -> Path:
    return Path(os.getenv("LLM_REUSE_FILE", "runs/reuse_cache.jsonl"))


_INDEX: dict[str, tuple[int, dict]] = {}  # a cache file read once into memory, read again only when it changes


def _cache_get(key: str, path: Path | None = None) -> str | None:
    path = path or _cache_file()
    if not path.exists():
        return None
    stamp = path.stat().st_mtime_ns
    held = _INDEX.get(str(path))
    if held is None or held[0] != stamp:
        rows = {}
        for line in path.read_text(encoding="utf8").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if "key" in row:
                rows[row["key"]] = row["text"]  # the last reply saved for a request wins
        held = _INDEX[str(path)] = (stamp, rows)
    return held[1].get(key)


def _cache_put(key: str, text: str, path: Path | None = None) -> None:
    path = path or _cache_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf8") as f:
        f.write(json.dumps({"key": key, "text": text}) + "\n")


# ----------------------------------------------------------------------- today's usage

def _count_today(provider: str, tokens: int, model: str | None = None) -> None:
    path = os.getenv("LLM_USAGE_FILE")
    if not path:
        return
    p = Path(path)
    try:
        data = json.loads(p.read_text(encoding="utf8")) if p.exists() else {}
    except ValueError:
        data = {}
    if data.get("date") != date.today().isoformat():
        data = {"date": date.today().isoformat()}
    rows = [data.setdefault(provider, {"calls": 0, "tokens": 0})]
    if model:  # each model has its own daily limit, so its own count too
        rows.append(data.setdefault("models", {}).setdefault(f"{provider} {model}", {"calls": 0, "tokens": 0}))
    for row in rows:
        row["calls"] += 1
        row["tokens"] += tokens
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data), encoding="utf8")


def usage_today() -> dict:
    """Calls and tokens per provider made today by this computer's DealBridge (LLM_USAGE_FILE), for example
    {"date": "2026-11-11", "groq": {"calls": 40, "tokens": 61000}}. Other apps using the same key are not counted."""
    path = os.getenv("LLM_USAGE_FILE")
    today = {"date": date.today().isoformat()}
    if not path or not Path(path).exists():
        return today
    try:
        data = json.loads(Path(path).read_text(encoding="utf8"))
    except ValueError:
        return today
    return data if data.get("date") == today["date"] else today


def status() -> dict:
    """What the website shows about the language model: the providers and models, reuse, pauses and today's requests."""
    now = time.time()
    main = provider_name()
    chain = model_chain(main) if main in PROVIDERS else []
    per_model = PROVIDERS.get(main, {}).get("daily_requests")
    return {"provider": main, "fallback": fallback_name(), "reuse": reuse_on(), "last_provider": LAST["provider"],
            "last_model": LAST["model"], "models": chain,
            "paused": {p: reason for p, (until, reason) in _PAUSED.items() if until > now},
            "spent_models": [m for (p, m), until in _MODEL_PAUSED.items() if p == main and until > now],
            "daily_requests": per_model * len(chain) if per_model else None, "today": usage_today(), "usage": dict(USAGE)}


# ------------------------------------------------------------------- rate limits

def retry_seconds(message: str) -> float | None:
    """Read 'Please try again in 5m21.84s' (or '7.5s', '850ms') from a rate-limit message."""
    m = re.search(r"try again in\s*(?:(\d+)m(?!s))?\s*(?:([\d.]+)s)?\s*(?:([\d.]+)ms)?", message)
    if not m or not any(m.groups()):
        return None
    minutes, seconds, millis = m.groups()
    return int(minutes or 0) * 60 + float(seconds or 0) + float(millis or 0) / 1000


def is_daily_limit(message: str) -> bool:
    return bool(re.search(r"per day|\(TPD\)|\(RPD\)|daily", message, re.IGNORECASE))


def _create(client, kwargs):
    try:
        return client.chat.completions.create(**kwargs)
    except BadRequestError:
        if "response_format" not in kwargs and "extra_body" not in kwargs:
            raise
        kwargs.pop("response_format", None)  # this model may not support these options; ask plainly
        kwargs.pop("extra_body", None)
        return client.chat.completions.create(**kwargs)


def ask(prompt: str, system: str = "You are a helpful assistant.", temperature: float = 0.2,
        json_mode: bool = False, model: str | None = None) -> str:
    """Send one prompt and return the reply text.

    A call that names no model is tried on the main provider's own model and then on each further model its more-models setting
    lists (GROQ_MORE_MODELS, which the website sets), skipping a model whose own daily limit was found spent a moment ago.
    With LLM_FALLBACK set, spent daily limits on all of them or a lost connection move the call to the fallback provider
    (with its own default model), which then answers for a while (QUOTA_PAUSE, OFFLINE_PAUSE) before the main one is tried again."""
    main, fallback = provider_name(), fallback_name()
    if main not in PROVIDERS:
        raise ValueError(f"LLM_PROVIDER must be one of {list(PROVIDERS)}, got '{main}'")
    if fallback is not None and fallback not in PROVIDERS:
        raise ValueError(f"LLM_FALLBACK must be one of {list(PROVIDERS)}, got '{fallback}'")
    now = time.time()
    names = [model] if model else model_chain(main)
    mains = [(main, m) for m in names if len(names) == 1 or _MODEL_PAUSED.get((main, m), 0) <= now]
    chain = mains + ([(fallback, None)] if fallback else [])
    if fallback and _PAUSED.get(main, (0, ""))[0] > now:
        chain = [(fallback, None)]  # the main provider failed a moment ago: go straight to the fallback
    if not chain:  # every model's own daily limit was found spent a moment ago, and there is no fallback
        raise QuotaExhausted(f"the daily limits of {', '.join(names)} are used up")
    unreachable = False  # set when the main provider cannot be reached: its other models are skipped too
    for i, (provider, chosen) in enumerate(chain):
        if unreachable and provider == main:
            continue
        later_main = any(p == main for p, _ in chain[i + 1:])
        try:
            out = _ask_one(provider, prompt, system, temperature, json_mode, chosen)
        except QuotaExhausted:
            if provider != main:
                raise  # the fallback's own limit: nothing is left to ask
            if len(names) > 1:
                _MODEL_PAUSED[(main, chosen)] = time.time() + QUOTA_PAUSE
            if later_main:
                continue  # the next model has a daily limit of its own
            if fallback is None:
                raise
            reason = "its daily limit is used up" if len(names) == 1 else f"the daily limits of its {len(names)} models are used up"
            _PAUSED[main] = (time.time() + QUOTA_PAUSE, reason)
            continue
        except (APIConnectionError, APITimeoutError):
            if provider != main or fallback is None:
                raise
            _PAUSED[main] = (time.time() + OFFLINE_PAUSE, "it could not be reached")
            unreachable = True
            continue
        LAST.update(provider=provider, model=chosen or default_model(provider),
                    reason=None if provider == main else _PAUSED.get(main, (0, None))[1])
        if provider != main:
            USAGE["fallback_calls"] += 1
        elif chosen != names[0]:
            USAGE["next_model_calls"] += 1
        return out
    raise RuntimeError("no provider to ask")  # not reached: every way out of the loop above returns or raises


def _ask_one(provider: str, prompt: str, system: str, temperature: float, json_mode: bool, model: str | None) -> str:
    cache_key, cache_path, counter = None, None, None
    if reuse_on():
        # the demo: the same request gets the words already written for it, whatever the temperature and whichever provider
        # wrote them, so a negotiation rehearsed on Groq still plays when Groq's daily limit is spent and the local model stands in.
        # It is looked up before the key is read, so a rehearsed deal also plays on a server that has no key.
        cache_key = hashlib.sha256(json.dumps(["reuse", system, prompt, json_mode, temperature]).encode()).hexdigest()
        cache_path, counter = _reuse_file(), "reused"
        hit = _cache_get(cache_key, cache_path)
        if hit is not None:
            USAGE[counter] += 1
            return hit
    base_url, key, model = _settings(model, provider)
    effort = os.getenv("LLM_REASONING_EFFORT", "low").strip() if model.startswith("openai/gpt-oss") else ""

    if cache_key is None and temperature == 0 and os.getenv("LLM_CACHE", "0").lower() in TRUE:
        request = [provider, model, system, prompt, json_mode, effort]
        cache_key, cache_path, counter = hashlib.sha256(json.dumps(request).encode()).hexdigest(), _cache_file(), "cache_hits"
        hit = _cache_get(cache_key, cache_path)
        if hit is not None:
            USAGE[counter] += 1
            return hit

    client = OpenAI(base_url=base_url, api_key=key, max_retries=int(os.getenv("LLM_CLIENT_RETRIES", "2")),
                    timeout=provider_timeout(provider))
    kwargs = dict(
        model=model,
        temperature=temperature,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
    )
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    if effort:
        kwargs["extra_body"] = {"reasoning_effort": effort}  # short JSON answers do not need long thinking

    for attempt in range(4):
        try:
            reply = _create(client, kwargs)
            break
        except RateLimitError as err:
            text = str(err)
            if is_daily_limit(text):
                raise QuotaExhausted(text[:300]) from err
            wait = retry_seconds(text)
            if wait is None or wait > 90 or attempt == 3:
                raise
            time.sleep(wait + 1)  # a per-minute limit clears soon

    USAGE["calls"] += 1
    tokens = 0
    if getattr(reply, "usage", None):
        USAGE["prompt_tokens"] += reply.usage.prompt_tokens or 0
        USAGE["completion_tokens"] += reply.usage.completion_tokens or 0
        tokens = (reply.usage.prompt_tokens or 0) + (reply.usage.completion_tokens or 0)
    _count_today(provider, tokens, model)
    out = (reply.choices[0].message.content or "").strip()
    if cache_key:
        _cache_put(cache_key, out, cache_path)
    return out


def parse_json_object(text: str) -> dict:
    """Pull the first JSON object out of a reply, even if the model wrapped it in a code fence or added text."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError(f"No JSON object in reply: {text[:120]!r}")
    return json.loads(text[start : end + 1])


def ask_json(prompt: str, system: str = "You are a helpful assistant.", temperature: float = 0.0,
             model: str | None = None) -> dict:
    """Ask for a JSON object and return it as a Python dict.

    This is the pattern the seller and buyer agents use for their offers.
    """
    text = ask(
        prompt + "\n\nReply with a single valid JSON object and nothing else.",
        system=system,
        temperature=temperature,
        json_mode=True,
        model=model,
    )
    return parse_json_object(text)


def json_caller(model: str | None = None, temperature: float = 0.0):
    """An ask_json function pinned to one model, in the (prompt, system) shape the agents expect. The human-like negotiators speak
    at a higher temperature (humanlike.SPEECH_TEMPERATURE) so their wording varies as a person's does; their numbers come from code."""
    return lambda prompt, system: ask_json(prompt, system, temperature=temperature, model=model)


def text_caller(model: str | None = None, temperature: float = 0.2):
    """A plain-text ask function pinned to one model, in the (prompt, system) shape explain_deal expects."""
    return lambda prompt, system: ask(prompt, system=system, temperature=temperature, model=model)
