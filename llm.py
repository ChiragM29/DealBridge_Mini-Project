"""Tiny wrapper so the rest of DealBridge can talk to an LLM in one line.

Groq and Gemini both expose an OpenAI-compatible API, so one client works for both.
"""
import json
import os

from dotenv import load_dotenv
from openai import BadRequestError, OpenAI

load_dotenv()

PROVIDERS = {
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "key_env": "GROQ_API_KEY",
        "model_env": "GROQ_MODEL",
        "default_model": "llama-3.3-70b-versatile",
    },
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "key_env": "GEMINI_API_KEY",
        "model_env": "GEMINI_MODEL",
        "default_model": "gemini-2.0-flash",
    },
}


def _settings():
    name = os.getenv("LLM_PROVIDER", "groq").lower()
    if name not in PROVIDERS:
        raise ValueError(f"LLM_PROVIDER must be one of {list(PROVIDERS)}, got '{name}'")
    cfg = PROVIDERS[name]
    key = os.getenv(cfg["key_env"], "").strip()
    if not key:
        raise RuntimeError(
            f"No API key found. Copy .env.example to .env and set {cfg['key_env']}."
        )
    model = os.getenv(cfg["model_env"], cfg["default_model"])
    return cfg["base_url"], key, model


def ask(prompt: str, system: str = "You are a helpful assistant.", temperature: float = 0.2,
        json_mode: bool = False) -> str:
    """Send one prompt and return the reply text. The client retries rate-limit errors itself."""
    base_url, key, model = _settings()
    client = OpenAI(base_url=base_url, api_key=key, max_retries=6, timeout=60)
    kwargs = dict(
        model=model,
        temperature=temperature,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
    )
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    try:
        reply = client.chat.completions.create(**kwargs)
    except BadRequestError:
        if not json_mode:
            raise
        kwargs.pop("response_format")  # this model does not support JSON mode; ask in plain text
        reply = client.chat.completions.create(**kwargs)
    return (reply.choices[0].message.content or "").strip()


def parse_json_object(text: str) -> dict:
    """Pull the first JSON object out of a reply, even if the model wrapped it in a code fence or added text."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError(f"No JSON object in reply: {text[:120]!r}")
    return json.loads(text[start : end + 1])


def ask_json(prompt: str, system: str = "You are a helpful assistant.", temperature: float = 0.0) -> dict:
    """Ask for a JSON object and return it as a Python dict.

    This is the pattern the seller and buyer agents use for their offers.
    """
    text = ask(
        prompt + "\n\nReply with a single valid JSON object and nothing else.",
        system=system,
        temperature=temperature,
        json_mode=True,
    )
    return parse_json_object(text)
