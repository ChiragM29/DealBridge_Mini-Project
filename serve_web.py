"""Start the DealBridge website.

    python serve_web.py                  the real system (the default), then open http://localhost:8000
    python serve_web.py --demo           practice mode, for rehearsing a presentation (see below)
    $env:HOST = "0.0.0.0"; python serve_web.py    to let a phone on the same Wi-Fi open http://<this laptop's IP>:8000

The real system: everyone logs in with their own username and password (each company's administrator adds people and sets their
temporary passwords on the Admin page), and every AI reply is written fresh by the model. If Groq's free daily limit is used up or
Groq cannot be reached, the local model (Ollama) speaks instead, when it is running, and the top bar says so.

Practice mode (--demo) is for rehearsing: one-click logins for the twelve starting accounts, and when the AIs meet a situation they
have already negotiated, the words written for it then are used again at no cost (runs/demo_replies.jsonl; delete that file to start
fresh). An AI may rewrite a refused message once, not twice, before the safe fallback message is sent. The top bar shows practice mode
and the Groq tokens used today. (--live is still accepted: it is the default now.)

It serves the built React app (web/dist) and the API (api.py) from one place, and works from any folder, because it first moves
into the DealBridge folder (the database, the data and the rule handbooks are found from there). The old Streamlit app still runs
with: streamlit run app.py
"""
import os
import sys
from pathlib import Path

import uvicorn

HERE = Path(__file__).resolve().parent
REAL_SETTINGS = {
    "DEALBRIDGE_DEMO": "0",  # no one-click logins
    "DEALBRIDGE_DEMO_MODE": "0",
    "GROQ_MORE_MODELS": "openai/gpt-oss-20b,qwen/qwen3.8-27b",  # each Groq model has its own daily limit: the next one speaks
    "LLM_FALLBACK": "ollama",  # only when every Groq model's daily limit is spent or Groq cannot be reached
    "LLM_TIMEOUT": "25",  # seconds to wait for Groq before the local model is asked instead
}
PRACTICE_SETTINGS = {
    "DEALBRIDGE_DEMO": "1",
    "DEALBRIDGE_DEMO_MODE": "1",
    "LLM_REUSE": "1",
    "LLM_REUSE_FILE": "runs/demo_replies.jsonl",
    "GROQ_MORE_MODELS": "openai/gpt-oss-20b,qwen/qwen3.8-27b",
    "LLM_FALLBACK": "ollama",
    "LLM_TIMEOUT": "25",
    "LLM_CLIENT_RETRIES": "0",
}

if __name__ == "__main__":
    os.chdir(HERE)
    sys.path.insert(0, str(HERE))
    os.environ.setdefault("LLM_USAGE_FILE", "runs/llm_usage.json")  # today's calls and tokens
    os.environ.setdefault("DEALBRIDGE_WORKFLOW", "1")  # the companies' paperwork: sign-offs by authority, orders, invoice, payment
    os.environ.setdefault("DEALBRIDGE_HANDSHAKE", "1")  # the seller accepts each purchase request and the buyer confirms it before the AIs talk
    for key, value in (PRACTICE_SETTINGS if "--demo" in sys.argv else REAL_SETTINGS).items():
        os.environ.setdefault(key, value)  # a value already set (for example in the shell) wins
    print("DealBridge:", "practice mode (one-click logins, reused AI replies)" if "--demo" in sys.argv else "the real system")
    uvicorn.run("api:app", host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")))
