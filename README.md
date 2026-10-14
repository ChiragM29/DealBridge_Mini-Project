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


## Step 1: data, money maths and rules

| File | What it does |
|---|---|
| `data/seller_policy.txt`, `data/buyer_policy.txt` | The rules in plain English (the agents will read these with RAG in Step 2) |
| `tools.py` | Margin, cost of waiting for payment, buyer total cost. No AI, hand-checkable |
| `rules.py` | Rule checker. Returns the list of rules an offer breaks (empty = allowed) |
| `generate_data.py` | Makes 50 customers, 8 products, 500 past deals in `data/*.csv` (seeded, repeatable) |
| `db.py` | SQLite tables: customers, products, deals, messages, reminders. `python db.py` loads the CSVs |
| `tests/` | 59 tests. Step 1 is done when `pytest` passes |

The fake data follows hidden rules (riskier customers pay later, bigger discounts win more often)
so the ML models in Steps 5-7 have something real to learn.
