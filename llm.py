"""Tiny wrapper so the rest of DealBridge can talk to an LLM in one line.

Groq, Gemini and a local Ollama server all expose an OpenAI-compatible API, so one client works for all three.

Free plans have hard limits (for example 200,000 tokens per day per model on Groq), so this module also:
  - raises QuotaExhausted when a DAILY limit is hit, so an experiment stops instead of quietly degrading;
  - waits and retries when only a per-minute limit is hit;
  - counts tokens in USAGE, so you can see what a run costs;
  - can cache replies on disk (LLM_CACHE=1) so repeating an identical request costs nothing;
  - lets each call choose its own model, because every model has its own daily limit.
"""
import hashlib
import json
import os
import re
import time
from pathlib import Path

from dotenv import load_dotenv
from openai import BadRequestError, OpenAI, RateLimitError

load_dotenv()


class QuotaExhausted(RuntimeError):
    """A daily limit is used up. Waiting a few seconds will not help."""


PROVIDERS = {
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "key_env": "GROQ_API_KEY",
        "model_env": "GROQ_MODEL",
        "default_model": "openai/gpt-oss-120b",
    },
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "key_env": "GEMINI_API_KEY",
        "model_env": "GEMINI_MODEL",
        "default_model": "gemini-2.0-flash",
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

USAGE = {"calls": 0, "cache_hits": 0, "prompt_tokens": 0, "completion_tokens": 0}


def reset_usage() -> None:
    for k in USAGE:
        USAGE[k] = 0


def _settings(model: str | None = None):
    name = os.getenv("LLM_PROVIDER", "groq").lower()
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


def provider_timeout() -> int:
    return PROVIDERS.get(provider_name(), {}).get("timeout", 60)


# ----------------------------------------------------------------------- cache

def _cache_file() -> Path:
    return Path(os.getenv("LLM_CACHE_FILE", "runs/llm_cache.jsonl"))


def _cache_get(key: str) -> str | None:
    path = _cache_file()
    if not path.exists():
        return None
    found = None
    for line in path.read_text(encoding="utf8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("key") == key:
            found = row["text"]
    return found


def _cache_put(key: str, text: str) -> None:
    path = _cache_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf8") as f:
        f.write(json.dumps({"key": key, "text": text}) + "\n")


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
    """Send one prompt and return the reply text."""
    base_url, key, model = _settings(model)
    effort = os.getenv("LLM_REASONING_EFFORT", "low").strip() if model.startswith("openai/gpt-oss") else ""

    cache_key = None
    if temperature == 0 and os.getenv("LLM_CACHE", "0").lower() in ("1", "true", "yes"):
        cache_key = hashlib.sha256(json.dumps([provider_name(), model, system, prompt, json_mode, effort]).encode()).hexdigest()
        hit = _cache_get(cache_key)
        if hit is not None:
            USAGE["cache_hits"] += 1
            return hit

    client = OpenAI(base_url=base_url, api_key=key, max_retries=2, timeout=provider_timeout())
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
    if getattr(reply, "usage", None):
        USAGE["prompt_tokens"] += reply.usage.prompt_tokens or 0
        USAGE["completion_tokens"] += reply.usage.completion_tokens or 0
    out = (reply.choices[0].message.content or "").strip()
    if cache_key:
        _cache_put(cache_key, out)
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
