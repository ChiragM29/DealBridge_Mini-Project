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

## Step 2: policy search and the two agents

| File | What it does |
|---|---|
| `data/seller_policy.txt`, `data/buyer_policy.txt` | Full policy handbooks: rules (S1 to S12, B1 to B9) plus guidance notes and worked examples |
| `rag.py` | Splits each handbook into rule chunks and searches them with ChromaDB (neural plus word-match embeddings) |
| `rules.py` | Now also has `repair_seller_offer` and `repair_buyer_offer`: the closest offer that passes every rule |
| `agents.py` | Seller and Buyer agents. The LLM proposes a move as JSON, a rule gate checks it, rejected moves are retried, and a deterministic fallback guarantees an allowed offer |
| `negotiate.py` | The negotiation loop (up to 5 rounds), an independent audit, and a check for whether any deal is possible |
| `scenarios.py` | Builds deals from the seed data, with a private cost for the seller and a private budget for the buyer |
| `run_negotiation.py` | Runs AI vs AI negotiations with the real LLM and prints a summary |
| `eval_rag.py` | Measures how often policy search finds the right rule |

Setup: copy `.env.example` to `.env` and put your API key in it (never share the key or commit `.env`).

```powershell
pytest                                  # 179 tests, no internet or API key needed
python eval_rag.py                      # policy search accuracy
python run_negotiation.py --n 3         # real LLM negotiations (needs the API key)
python run_negotiation.py --n 20 --quiet
```

Step 2 is done when `run_negotiation.py` reports 0 rule violations, **and** few turns needed the fallback
(otherwise the LLM is not really negotiating).
