"""Start the new DealBridge website.

    python serve_web.py                  demo mode (the default), then open http://localhost:8000
    python serve_web.py --live           every reply freshly written by the model, three tries per message
    $env:HOST = "0.0.0.0"; python serve_web.py    to let a phone on the same Wi-Fi open http://<this laptop's IP>:8000

Demo mode is for the live demonstration, so that it does not depend on Groq's free daily limit or the internet:
  - when the AIs meet a situation already negotiated (a rehearsed deal), the words written for it then are used again, at no cost
    (saved in runs/demo_replies.jsonl; delete that file to start fresh);
  - an AI may rewrite a refused message once, not twice, before the safe fallback message is sent (fewer tokens, faster turns);
  - when Groq's daily limit is spent or Groq cannot be reached, the local model (Ollama) speaks instead, if it is running.
The website shows when demo mode is on and how many Groq tokens were used today.

It serves the built React app (web/dist) and the API (api.py) from one place, and works from any folder, because it first moves
into the DealBridge folder (the database, the data and the rule handbooks are found from there). The old Streamlit app still runs
with: streamlit run app.py
"""
import os
import sys
from pathlib import Path

import uvicorn

HERE = Path(__file__).resolve().parent
DEMO_SETTINGS = {
    "DEALBRIDGE_DEMO_MODE": "1",
    "LLM_REUSE": "1",
    "LLM_REUSE_FILE": "runs/demo_replies.jsonl",
    "LLM_FALLBACK": "ollama",
    "LLM_TIMEOUT": "25",  # seconds to wait for Groq before the local model is asked instead
    "LLM_CLIENT_RETRIES": "0",
}

if __name__ == "__main__":
    os.chdir(HERE)
    sys.path.insert(0, str(HERE))
    os.environ.setdefault("LLM_USAGE_FILE", "runs/llm_usage.json")  # today's calls and tokens, shown on the website
    os.environ.setdefault("DEALBRIDGE_WORKFLOW", "1")  # the companies' paperwork: sign-offs by authority, orders, invoice, payment
    if "--live" not in sys.argv:
        for key, value in DEMO_SETTINGS.items():
            os.environ.setdefault(key, value)  # a value already set (for example in the shell) wins
    uvicorn.run("api:app", host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")))
