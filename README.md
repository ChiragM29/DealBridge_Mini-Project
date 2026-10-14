# DealBridge

Agentic AI + ML system that checks profit and risk before a B2B deal is signed.
VII Sem Major Project, CSE (AI and ML).

## Setup (Windows, PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env      # then paste your API key into .env
```

## Step 0 checks

```powershell
pytest                       # libraries import correctly
python check_llm.py           # API key works, JSON reply works
python sklearn_demo.py       # pandas + scikit-learn practice
python sqlite_demo.py        # SQLite practice
streamlit run app.py         # web app with an LLM reply
```

Step 0 is done when `streamlit run app.py` shows an LLM reply and the history list fills up.

