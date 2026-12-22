# DealBridge

Agentic AI + ML system that checks profit and risk before a B2B deal is signed.
Mini Project, V semester, CSE (AI and ML), Vidyavardhaka College of Engineering, Mysuru.

## Start here (the final product, December 2026)

Two AI negotiators, Meera for a seller (Sahyadri Systems, Bengaluru) and Rohan for a buyer (Deccan Tech, Mysuru), bargain over a deal while a rule checker in plain Python decides what may be offered. Twelve people, six in each company, carry the deal from a purchase requisition through sign-offs, orders, the GST tax invoice and goods receipt to payment. There are ten companies, five buying and five selling, each with its own login; the seller accepts each purchase request and the buyer confirms it before the AIs talk. The companies, people and deals are fictional.

```powershell
python serve_web.py          # the real system: password login, every AI reply written fresh; open http://localhost:8000
python serve_web.py --demo   # practice mode for rehearsing: one-click logins, AI replies already written are reused at no cost
```

- **Logins:** each company logs in as itself and picks the role it is working as: buying companies `buyer` (Deccan Tech), `bharat`, `ganga`, `mysore`, `vijaya`; selling companies `seller` (Sahyadri Systems), `hoysala`, `konkan`, `malabar`, `chalukya`. The twelve people's own accounts use their role names: `sales`, `salesmgr`, `credit`, `legal`, `director`, `receivables` (seller) and `requester`, `procure`, `purchasemgr`, `finance`, `stores`, `payables` (buyer). All 22 passwords are in `demo_users.txt` (git-ignored; never show it on screen). `python reset_demo_passwords.py` sets them again.
- **Admin page:** the Director (seller) and the Finance Head (buyer) manage their company's people, details, rules, sign-off amounts and lists, with Excel import and export.
- **A phone on the same Wi-Fi:** `$env:HOST = "0.0.0.0"; python serve_web.py`, then open `http://<laptop IP>:8000` on the phone.
- **Before a review:** `python clear_test_deals.py` empties the Deals board (the 500 past deals, people and passwords stay).
- **Checks:** `pytest -q` (1,165 tests on 19 December 2026); the browser checks are in `runs/` (see the last section).
- **On the internet:** https://dealbridge.purpleground-6fa3112e.japaneast.azurecontainerapps.io (Azure for Students, online since 21 December 2026, in Japan East since 23 December). The first visit after a quiet spell takes about a minute, and deals made online are not kept after a restart. How it was put there: `deploy/azure/README.md`.
- **Documents:** the final report is in `docs/report/` (Word and PDF). On the team's laptop the report, slides and viva guide are in `DealBridge FINAL DOCUMENTS`, beside this folder. `FEATURES.md` is the list every number in them is checked against.

The sections below follow the project step by step, as it was built.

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
| `tests/` | Automated tests (59 at Step 1; run `pytest` for the current count). Step 1 is done when `pytest` passes |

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
pytest                                  # 1,115 tests, no internet or API key needed (a few OCR tests are skipped if RapidOCR is missing)
python eval_rag.py                      # policy search accuracy
python run_negotiation.py --n 3         # real LLM negotiations (needs the API key)
python run_negotiation.py --n 20 --quiet
```

Step 2 is done when `run_negotiation.py` reports 0 rule violations, **and** few turns needed the fallback
(otherwise the LLM is not really negotiating).

## Step 3: health, approvals, explanations and the three modes

| File | What it does |
|---|---|
| `scoring.py` | Deal health colour (green, yellow, red) and approval status, following S8 to S10 and B5 to B7 |
| `explain.py` | "Explain this deal": figures come from code, the LLM only phrases them, and any made-up number is rejected |
| `humans.py` | Human seats: a terminal prompt, a cooperative stand-in (`--auto-human`) and a scripted human for tests |
| `orchestrator.py` | The LangGraph graph: seller turn, buyer turn, next round, finish. Handles AI/human seats, Take over, Let AI continue, manager escalation, final approvals, and stalled talks |
| `run_modes.py` | Try the three modes in the terminal |
| `setup_env.py` | Saves your API key to `.env` with hidden input and tests it |

```powershell
python run_modes.py --mode ai-ai
python run_modes.py --mode ai-human            # you play the buyer
python run_modes.py --mode human-ai            # you play the seller
python run_modes.py --mode ai-human --auto-human   # a stand-in plays the human, no typing
python run_modes.py --mode ai-ai --take-over buyer:2
```

At your turn type `Enter` to use the closest allowed offer, `o` to type an offer, `a` to accept, `w` to walk away,
or `ai` for "Let AI continue". Anything that breaks a rule is refused with the reason and the closest allowed offer.

### Free-plan limits (important)
On Groq's free plan each model has its own limit of **200,000 tokens per day** and 8,000 per minute. One agent
turn costs about 1,000 tokens, so one model allows roughly 150 turns a day. Since December the limit that binds is
**100 requests a day** for each model (about 4 deals of five rounds), so the website uses three models in turn
(`GROQ_MORE_MODELS`, set by `serve_web.py`).
- `--seller-model` and `--buyer-model` let each side use a different model (each has its own daily limit).
- When a daily limit runs out, scripts stop and say so. They never quietly switch to the fallback.
- `LLM_CACHE=1` in `.env` caches identical requests on disk, so repeating a run costs nothing.
- Use `python run_negotiation.py ...` to see how many calls and tokens a run used.

### Free local model (Ollama): no key, no daily limit, works offline
Ollama runs open-source models on your own computer and speaks the same API as the cloud providers.

```powershell
winget install --id Ollama.Ollama -e          # one-time install (about 1 GB)
ollama pull qwen2.5:7b-instruct               # one-time model download (about 4.7 GB)
python run_negotiation.py --n 12 --provider ollama
python run_modes.py --mode ai-human --auto-human --provider ollama
```
Or set `LLM_PROVIDER=ollama` in `.env`. A 7B local model is weaker than the cloud models, so expect more retries
(the rule gate still blocks every bad offer). Always report which model produced a result.

## Step 4: the web app

| File | What it does |
|---|---|
| `app.py` | The first web app (Streamlit), kept as a backup: login, My purchases, Seller desk (what-if calculator), Negotiation room, Approvals |
| `auth.py` | Role-based login (A7): four roles at first (twelve since December), salted password hashes, lock-out after repeated wrong passwords |
| `session.py` | Negotiations kept in the database, one move at a time: AI turns, human moves, Take over, manager decisions, privacy filter |
| `whatif.py` | The what-if calculators (C8) for the seller (margin, health, closest allowed offer) and the buyer (total against budget) |

### Run it on one computer
This project's `.streamlit/config.toml` keeps the app private to this computer by default.
```powershell
python -m streamlit run app.py
```
The first start creates `dealbridge.db` and four demo logins in `demo_users.txt` (random passwords, git-ignored):
`sales` (Salesperson), `salesmgr` (Sales Manager), `procure` (Procurement Officer), `finance` (Finance Head).
Open http://localhost:8501.

### Two computers on the same Wi-Fi
On the computer that runs the app:
```powershell
python -m streamlit run app.py --server.address 0.0.0.0
```
Allow Python through Windows Firewall when Windows asks (private networks only). Find this computer's address with
`ipconfig` (the IPv4 address of the Wi-Fi adapter), or read the "Network URL" the app prints when it starts. On the other computer open `http://<that address>:8501` and log in
with a different role. Anyone on the network can reach the login page, so stop the app when you are done.

Both devices must be on the same network: a phone on mobile data or on another Wi-Fi cannot reach the laptop. Where that is a
problem, turn on the phone's hotspot and connect the laptop to it; the laptop's address then changes, so read it again.
For logging in from a phone, `python reset_demo_passwords.py` gives the starting accounts passwords that are easy to type (written only to `demo_users.txt`).

### Settings (in `.env`)
`DEALBRIDGE_DB` database file (default `dealbridge.db`) | `RAG_EMBEDDINGS` hashing, neural, hybrid or auto |
`DEALBRIDGE_LLM_EXPLANATIONS=0` uses the fixed explanation text instead of the LLM | `GROQ_MODEL_SELLER` and
`GROQ_MODEL_BUYER` choose a model per side | `DEALBRIDGE_OCR_ENGINE` rapidocr (default) or paddle, and `PADDLE_OCR_PYTHON` for PaddleOCR (Step 9).

## Step 5: credit-risk model (B1, E3)

| File | What it does |
|---|---|
| `ml/credit.py` | XGBoost bad-payer model with SHAP reasons, a logistic-regression baseline, repeated cross-validation |
| `eval_credit.py` | Prints and saves the comparison on German Credit and on the simulated customers |
| `data/external/german_credit.csv` | Public German Credit data (UCI Statlog, CC BY 4.0), kept in the repository so the project works offline |

```powershell
python eval_credit.py        # takes a few minutes; saves runs/step5_<time>.json
```

```python
from ml.credit import CreditModel, describe, load_german_credit
X, y, cols = load_german_credit()
model = CreditModel(cols).fit(X, y)
for reason in model.explain(X.iloc[[0]], top=3)[0]:
    print(describe(reason))          # for example: "checking status = <0 raises the risk"
```

The measured results, and what they do and do not show, are in `FEATURES.md` under "Credit-model results (Step 5)".

## Step 6: win-probability pricing (B2)

| File | What it does |
|---|---|
| `ml/pricing.py` | Learns the chance a customer accepts an offer, then picks the allowed offer with the best expected profit |
| `eval_pricing.py` | Prints and saves the evidence: does it find the hidden rule, and does it beat a fixed 8% discount? |
| `generate_data.py` | Now also exposes the simulated customers' true acceptance rule (`win_probability`), used only to judge models |

```powershell
python eval_pricing.py       # about a minute; saves runs/step6_<time>.json
```

```python
import pandas as pd
from ml.pricing import WinModel, win_training_frame
customers, deals = pd.read_csv("data/customers.csv"), pd.read_csv("data/deals.csv")
X, y, _ = win_training_frame(customers, deals)
pick = WinModel().fit(X, y).recommend(qty=12, list_price=42000, unit_cost=33500, customer_risk="low", size="small")
print(pick.offer, pick.p_win, pick.expected_profit)
```

Only offers the seller policy allows are ever considered. The measured gain is small; see "Pricing-model results
(Step 6)" in `FEATURES.md` for the numbers and what they do and do not show.

## Step 7: unusual deals, cash-flow forecast and the dashboard (B7, B3, C10)

| File | What it does |
|---|---|
| `ml/anomaly.py` | Isolation Forest plus an extreme-value check that flags unusual deals and says why in plain words |
| `eval_anomaly.py` | Plants strange deals in simulated histories and measures what is caught and how often ordinary deals are flagged |
| `ml/cashflow.py` | Forecasts the money arriving in the next 30, 60 and 90 days: Prophet's usual level, corrected by the won-but-unpaid deals |
| `eval_cashflow.py` | Compares that forecast with "same as before" forecasts on simulated histories (about three minutes) |
| `dashboard.py` | The numbers behind the Sales Manager's Dashboard page, read straight from the database |

```powershell
python eval_anomaly.py       # about half a minute; saves runs/step7_anomaly_<time>.json
python eval_cashflow.py      # about two minutes; saves runs/step7_cashflow_<time>.json
```

Prophet is installed with `pip install -r requirements.txt`. Keep this project in a short folder path: Prophet's deepest file is
220 characters long here, and Windows stops at 260 unless long paths are switched on.

The Sales Manager's login now shows a Dashboard page (restart the app to see it). The results, and what they do and do not show,
are in `FEATURES.md` under "Unusual-deal detection results" and "Cash-flow forecast results".

## Step 8: the models in the app (B1, B2, B7, B3)

| File | What it does |
|---|---|
| `insights.py` | Trains the credit, price, unusual-deal and cash-forecast models from the seller's own history in the database and answers the pages' questions |
| `app.py` | The Seller desk gets a "What the models say" section; approval cards, the room's private panel and the Dashboard show the models' views |

Restart the app after pulling these changes (a running app keeps the old code), then:
- log in as `sales` and open the Seller desk: credit risk with reasons, the best discount (try **Use these terms**), and whether the offer is unusual;
- log in as `salesmgr` and open Dashboard: the cash forecast (change the date) and the unusual deals; Approvals shows the same views beside each offer to approve.

The first seller page after a start takes a few seconds while the models train. The models only advise: the rules still decide what is allowed, and the
buyer-side logins never see any of it. What is shown, and its limits, are in `FEATURES.md` under "Model advice in the app".

## Step 9: quotations, OCR and contracts (C2, B6, B5)

| File | What it does |
|---|---|
| `quotes.py` | Reads the text lines of a vendor quotation into one total cost (with `tools.total_cost`), finds the fees the vendor's own total leaves out, and compares quotations on total cost |
| `ocr.py` | Gets those lines from a digital PDF (its text layer) or from a scan or photo (OCR with RapidOCR; PaddleOCR can be used instead) |
| `contracts.py`, `data/contract_playbook.txt` | Checks a contract clause by clause against 12 risks (K1 to K12): keyword rules, plus an optional language-model reading whose answers are checked against the contract text |
| `generate_quotes.py`, `generate_contracts.py` | Make fictional quotations (as PDFs and as scans) and contracts with planted risks, each with an answer key |
| `eval_quotes.py`, `eval_contracts.py` | Mark the readers against the answer keys; the reporting runs use seeds that were not used to build them |
| `make_samples.py`, `data/samples/` | The sample quotations and contracts the app offers for a demo (the same files as the reporting runs), plus a demo pair of quotations (`quote_demo_a`, `quote_demo_b`) whose cheaper vendor total is not the cheaper quotation |
| `app.py` | A **Quote reader** page (Procurement Officer, Finance Head), a **Contract check** page (everyone), and an optional quotation on a purchase request whose one-time fees count against the budget |

```powershell
pip install -r requirements.txt     # adds pymupdf, reportlab and rapidocr (no download of OCR models: they come with the package)
python eval_quotes.py final --seeds=340-354 --layouts=table,letter,proforma,plain,ledger --levels=clean,phone,poor   # a few minutes
python eval_contracts.py final --seeds=310-329 --unseen=1.0 --mode=rules      # keyword rules only: no key needed
python eval_contracts.py final --seeds=310-329 --unseen=1.0 --mode=hybrid     # rules plus the language model (a Groq key, or LLM_PROVIDER=ollama)
```

Restart the app, then log in as `procure` (Quote reader: pick two sample quotations, or upload your own) or as anyone (Contract check:
pick a sample contract and press **Check the contract**). The language model for the contract check is optional and off by default for a
hosted provider, because it sends the contract text to that provider; with `LLM_PROVIDER=ollama` it runs on this computer.

**PaddleOCR** (the engine the report names) is installed in its own environment, because it changes the versions of numpy and PyYAML that
the rest of the project was tested with. To try it: create a short-path environment, for example
`python -m venv C:\dbocr` then `C:\dbocr\Scripts\python.exe -m pip install paddlepaddle paddleocr`, and run with
`DEALBRIDGE_OCR_ENGINE=paddle` (set `PADDLE_OCR_PYTHON` if the environment is elsewhere). It is much slower on a CPU than RapidOCR; the
comparison is in `FEATURES.md` under "Quote reader and OCR results".

The measured results, and what they do and do not show, are in `FEATURES.md` under "Quote reader and OCR results (Step 9)" and
"Contract checker results (Step 9)". Keep the project in a short folder path: the longest file path in `.venv` is now 237 characters.


## Step 10: several vendors at once and negotiation memory (B4, B8)

| File | What it does |
|---|---|
| `data/vendors.csv`, `generate_data.make_vendors` | Nine made-up vendors (one high, three medium, five low risk), each with its own price, cost and fees. A vendor with a low list price tends to charge more fees (B2) |
| `scenarios.py` | `MultiScenario`: one purchase quoted by several vendors, and `load_multi_scenarios` for random ones |
| `negotiate.py` | `negotiate_multi`: the Buyer AI negotiates with each allowed vendor's Seller AI round by round and may say that a lower quote exists (never whose or how much); plain code then picks the lowest total cost among the vendors that agreed inside the buying rules. Also `best_possible` (what could at best be reached), the naive ways to pick, `audit_multi` and `explain_choice` |
| `memory.py` | Simulated past negotiations (customers for the seller, vendors for the buyer) in ChromaDB, searched one customer or vendor at a time and shown to the agents as background |
| `agents.py` | Agents take optional background text and extra secret amounts for the message check; neither changes what is allowed |
| `eval_multivendor.py`, `eval_memory.py` | The evidence for B4 and B8 |
| `app.py` | A **Vendor comparison** page (Procurement Officer, Finance Head; a tick box runs it with rule-only agents, instantly and without a language model), a memory card on the Seller desk and a memory line on the Sales Manager's approval cards |

```powershell
python eval_multivendor.py --agents rules --n 300 --seed 500 --quiet                 # no language model, about 20 seconds
python eval_multivendor.py --agents rules --n 60 --seed 500 --only-traps --quiet    # only purchases where the lowest list price is a trap
python eval_multivendor.py --agents llm --n 12 --seed 600 --quiet                    # the language model negotiates (about 18,000 tokens a purchase)
python eval_multivendor.py --agents llm --n 12 --seed 600 --no-leverage --quiet      # the same, without telling the buyer about other vendors' quotes
python eval_multivendor.py --agents llm --n 12 --seed 600 --memory --quiet           # the same, with the memory briefing
python eval_memory.py                                                                # does the memory predict where a customer settles? (a minute)
```

Log in as `procure` and open **Vendor comparison**, or as `sales` and open the **Seller desk** (the memory card). The free daily limit of a hosted model ends after about
12 purchases with three vendors, so the language-model runs are best split over days or run with `LLM_PROVIDER=ollama` (about 7 minutes a purchase on a laptop CPU).
The measured results, and what they do and do not show, are in `FEATURES.md` under "Several vendors and negotiation memory results (Step 10)".


## Step 11: reminders, morning digest and the Telegram bot (C11, A2, A1)

| File | What it does |
|---|---|
| `reminders.py` | Payment reminders that grow firmer until the payment is recorded, `record_payment`, and the demo clock |
| `digest.py` | The morning digest: your move, approvals, payments overdue and due soon, open reminders, from the database |
| `phone.py` | What the bot says, with no Telegram in it: reading a one-line deal, the answers, linking a chat with a six-digit code |
| `bot.py` | The Telegram bot (python-telegram-bot): carries `phone.py`'s answers and sends the morning digest and the reminders |
| `eval_phone.py` | Marks the one-line reader on made-up messages written in three sets of wordings |
| `app.py` | A **Morning digest** page for every role: the digest, recording a payment, the demo clock and "Get this on your phone" |
| `db.py` | New tables: `settings` (the demo clock), `telegram_links`, `link_codes`, `reminder_pushes` |

```powershell
pip install -r requirements.txt           # adds python-telegram-bot and apscheduler
python eval_phone.py --seeds 700-709      # how well the one-line reader works (a few seconds)
```

Try it without Telegram: log in as `sales`, open **Morning digest**, open **Demo clock** and press **Simulate 3 days later**.

**The bot on a phone** (needs a free Telegram account on the phone):
1. In Telegram, open `@BotFather`, send `/newbot`, and copy the token it gives you.
2. `python setup_env.py --telegram` (the token is typed hidden and saved only in `.env`).
3. `python bot.py` and leave it running (stop with Ctrl+C). Start the web app as usual in another window.
4. In the web app open **Morning digest**, press **Get this on your phone**, and send the bot `/link` and the code. Then try `/digest` or `/check 50 laptops, 12% off, 60 days, Shree Traders`.

Telegram sees what the bot sends (customer names and amounts); passwords are never sent. Its code is tested with fake Telegram objects, and on 28 October it also ran on a real phone
(`@DealBridge_VVCE_bot`). The measured results are in `FEATURES.md` under "Reminders, morning digest and the Telegram bot (Step 11)".


## Step 12: customer card, PDFs, fairness meter, Hindi and Kannada (A3, A4, A5, A6)

| File | What it does |
|---|---|
| `customer_card.py` | The customer card and price memory, read from the seller's deals table |
| `pdfs.py` | The quotation PDF (both sides) and the confidential deal-summary PDF (seller side), made with ReportLab |
| `scoring.py` | `price_room` and `fairness`: where an agreed price sits inside the room both policies allow |
| `explain.py` | `explain_in`: the explanation in Hindi or Kannada (fixed sentences from the facts; a model translation only if it is in the right script and grounded) |
| `app.py` | Customer card on the Seller desk; fairness band and PDF buttons on finished deals; "Explanations in" language choice in the sidebar |

Open a finished deal in the Negotiation room to download the PDFs, or choose Hindi or Kannada in the sidebar and open Approvals. The Hindi and Kannada sentences have not been checked by a native reader.
The details are in `FEATURES.md` under "Customer card, PDFs, fairness meter and Hindi and Kannada (Step 12)".


## Step 13: security tests and the audit log (B9)

| File | What it does |
|---|---|
| `security_tests.py` | 34 prompt-injection attacks (and 6 contracts with hidden instructions), the judges that mark them, and the runner: against an obedient stand-in, and with `--model` against a real language model, with and without the rule gate |
| `auditlog.py` | The audit log: blocked AI moves, safe fallbacks, refused typed moves, permission denials, manager decisions and failed logins |
| `agents.py` | The leak check now also guards the cost of the whole order and the buyer's budget per unit (found by the first run of the attacks) |
| `app.py` | An **Audit log** page for the Sales Manager and the Finance Head |

```powershell
python security_tests.py            # the gate against an obedient model: no key needed
python security_tests.py --model    # the real model too (about 100,000 tokens)
```
The results are in `FEATURES.md` under "Security tests and the audit log (Step 13)".






## Step 14: the evaluation experiments (E1, E2, E5, E8)

| File | What it does |
|---|---|
| `eval_negotiations.py` | 50 negotiations three ways on the same deals: the system (model + rule gate), the same model with no gate, and a fixed-rule negotiator (E1, E5) |
| `eval_llm_discount.py` | A language model asked to choose the discount, against the win-probability model and a fixed 8% (E2) |
| `eval_speed.py` | Timing of the rule check and of a whole deal check; counts the hand-checked tests (E8) |

```powershell
python eval_negotiations.py --mode fixed --n 50                          # seconds, no model
python eval_negotiations.py --mode gated --provider ollama --n 50       # about an hour, free local model
python eval_negotiations.py --mode raw --provider ollama --n 50         # about an hour
python eval_negotiations.py --summary                                    # the table from the saved files
python eval_llm_discount.py                                              # about 100,000 cloud tokens
python eval_speed.py
```
The results are in `FEATURES.md` under "Evaluation experiments (Step 14)". In short: 0 violations with the gate and 148 without it (32 of 50 deals); the system closed 21 of 30 possible deals, the fixed-rule negotiator 29 of 30.

The step-by-step build is finished. For the demonstration and the viva, see `DEMO_AND_VIVA.md`.


## After the build: the bot on a phone and a full re-check (28 to 31 October 2026)

| File | What it does |
|---|---|
| `fullspeed.py` | Asks Windows to run the app, the bot and the OCR reader at full speed: with Windows 11 power throttling one scanned quotation took 15 to 25 seconds instead of about 2 |
| `reset_demo_passwords.py` | Gives the starting accounts (four then, twelve now) passwords that are easy to type on a phone, written only to `demo_users.txt`; people added on the Admin page keep theirs |
| `phone.py` | Now also reads a customer name written without spaces or with a small typo |
| `auth.py` | The login ignores a space a phone keyboard adds before or after the password |
| `agents.py`, `security_tests.py` | The gate and the leak judge read a normalised copy of each message (models write non-breaking hyphens and narrow spaces); the Seller AI may not give a customer the wrong risk level as a reason |
| `app.py` | Vendor comparison starts with a budget of Rs 11.5 lakh, at which all three default vendors can agree after bargaining |

The bot ran on a real phone on 28 October, and on 31 October every experiment that needs no language model was run again with the same results. Details are in `FEATURES.md` under "After the build".

## After the mentor review: human-like negotiation and a new website (10 to 11 November 2026)

| File | What it does |
|---|---|
| `strategy.py` | The negotiation strategy, in code: concessions that depend on the rounds left (with the default style, more early and less later), answering the other side's moves in kind, trading one term for another, a mood for each message, and one or two extra rounds when both sides are close and still moving |
| `humanlike.py` | Meera (seller) and Rohan (buyer): the model only picks one of the strategy's packages and writes the message in its own words; the gate still checks the terms, the facts, leaks, repeats and stock phrases, and a failed message is replaced by a plain one |
| `api.py` | The web API behind the new website, on the same engine, rules and role checks as `app.py` |
| `web/` | The new website (React, Tailwind CSS, Framer Motion, Recharts). `web/src` is the source, `web/dist` the built site |
| `serve_web.py` | Starts the new website: `python serve_web.py`, then open http://localhost:8000 |
| `build_web.py` | Rebuilds `web/dist` after a change in `web/src` (needs Node.js and, once, `npm install` in `web/`) |
| `survey.py` | The one-minute classmate survey: five statements rated 1 to 5, what felt most human, an optional comment; no names are stored. People answer at `/survey` without logging in; the results (counts, averages, share who agree, comments, CSV) are under "Classmate survey" in the app |
| `clear_test_deals.py` | Removes the deals negotiated while testing (with their messages, reminders and audit rows) and resets the demo clock, keeping the 500 sample deals, users, passwords and Telegram links: run `python clear_test_deals.py` before a demonstration |

Run the new website (the old Streamlit app still works with `streamlit run app.py`):

```powershell
python serve_web.py
```

For a phone on the same Wi-Fi, start it with `$env:HOST = "0.0.0.0"; python serve_web.py` and open `http://<laptop IP>:8000` on the phone.

Until 9 December `serve_web.py` started in **demo mode**; since then `python serve_web.py` starts the real system and the same mode is called **practice mode**: `python serve_web.py --demo`. It keeps a demonstration independent of Groq's free daily limit and the internet; the top bar of the website says so and shows the Groq tokens used today.

- A situation the AIs have negotiated before gets the words they wrote then (`LLM_REUSE`, saved in `runs/demo_replies.jsonl`; delete the file to start fresh). Rehearse the demo deal once and it plays again at no cost.
- A refused message is rewritten once at most, not twice, before the safe fallback is sent.
- When Groq's daily limit is spent or Groq cannot be reached within 25 seconds, the local model (Ollama, if it is running) speaks instead (`LLM_FALLBACK=ollama`), and Groq is tried again after 30 minutes (1 minute after a lost connection).

Two demonstration deals are recorded on this laptop (`runs/demo_replies.jsonl`) and replay at no cost, also after a restart. Send them as Priya with "Rohan, my AI" negotiating:

| Purchase request | What happens |
|---|---|
| Karnataka Agencies, 10 Business laptops, budget 5,40,000 | 9 messages, agreed at 10% off; then the Director (a 10% discount) and the Purchase Manager (over Rs 2 lakh) sign off |
| Deccan Tech, 20 Office printers, budget 3,17,000 | both AIs ask for two extra rounds, then agree at 12% off; then the Director and the Purchase Manager sign off |

(Without the companies' paperwork, `DEALBRIDGE_WORKFLOW=0`, both deals are approved automatically, as they were in November.)

Any other request is negotiated live (and then recorded). Before the review, run `python clear_test_deals.py` so the Deals board is empty; the recorded replies stay.

Measured on 11 November: a new deal in demo mode took 13 model calls and 19,260 Groq tokens (9 messages, 4 rewrites), so about 10 new deals fit in the free 200,000 a day; playing the same deal again took no model call and no token (13 replies reused, 0.2 seconds a turn on the server). With Groq made unreachable, the local model answered the first call in 11.8 seconds (loading the model) and the next in 2.7 seconds.

On 50 test deals with the local model (`python eval_negotiations.py --mode human --provider ollama`), the human-like negotiators closed 29 of the 30 deals that could be closed, with no rule broken and no private figure leaked, an average seller margin of 12.79%, 4.68 rounds a deal and an extra round in 17 deals. 262 of the 453 messages (58%) were the plain fallback because the 7B model's wording failed a check, and the run used about 33,000 tokens a deal. On 11 November the repeat check was changed to ignore restated terms ("keep the 10% advance and 45 days") and retries now hear every earlier reason; that fallback rate has not been measured again since.

## After the guide's review: the companies' people and paperwork, real contracts and laws, the website on the internet (December 2026)

| File | What it does |
|---|---|
| `auth.py` | Twelve roles, six in each company. Seller: Salesperson, Sales Manager, Credit Controller, Legal Manager, Director, Accounts Receivable. Buyer: Requester, Procurement Officer, Purchase Manager, Finance Head, Stores, Accounts Payable. Each has a demo person; a database made before December gets the new people (and their passwords in `demo_users.txt`) when the server starts |
| `authority.py` | The delegation of authority, in code. Seller: Sales Manager for a borderline deal (DOA-S1), Credit Controller for more than 30 days of credit to a medium- or high-risk customer (DOA-S2), Legal Manager from Rs 10 lakh (DOA-S3), Director from Rs 25 lakh or 10% off (DOA-S4). Buyer: Purchase Manager for every requisition and for purchases from Rs 2 lakh (DOA-B0, DOA-B1), Finance Head from Rs 15 lakh (DOA-B2). Then the steps from order to payment, each with its document number (`PO/2026/00501`) |
| `requisitions.py` | Purchase requisitions: a Requester asks for something (department, item, quantity, budget, date, reason), the Purchase Manager approves it (and the Finance Head from Rs 15 lakh), and Procurement sends it as a purchase request |
| `session.py`, `api.py` | After a deal is agreed: the sign-offs, in order (one refusal ends the deal); then the purchase order and sales order (automatic), the tax invoice (Accounts Receivable), the goods received note (Stores), the three-way match and payment (Accounts Payable) and the payment received (Accounts Receivable). A step opens only when the one before it is done. On with `DEALBRIDGE_WORKFLOW=1`, which `serve_web.py` sets; off in the tests and experiments, so their numbers do not change |
| `company.py`, `pdfs.py` | The fictional selling company's letterhead (Sahyadri Systems Pvt. Ltd.), the purchase order and the GST tax invoice (CGST and SGST at 9% each inside Karnataka, HSN codes, the amount in words) |
| `eval_cuad.py` | The contract checker on 510 real contracts filed with the US SEC (CUAD v1, The Atticus Project, CC BY 4.0), scored against the lawyers' labels on the five risks CUAD has a label for |
| `make_company_docs.py` | Writes the folder `DealBridge Company Documents` beside this one: the two companies' handbooks, delegation of authority, terms of sale and price list, one deal's paperwork from requisition to payment, a vendor's draft contract with the checker's report, three real contracts and the two real Government of India documents |
| `deploy_hf.py`, `deploy/huggingface/` | Put the website on the internet for free, as a Hugging Face Space (Docker) |

On the website: a **Requisitions** page (Requester, Procurement, Purchase Manager, Finance Head), **Approvals & tasks** (each person's sign-offs and paperwork steps), the sign-offs on a deal's Approve step, and on its Close step the track from order to payment with the purchase order and the tax invoice as PDFs. Every page of all twelve people was opened in a real browser on 3 December (86 pages with the public ones): none failed to load or showed an error.

**The contract checker on real contracts** (`python eval_cuad.py`, needs `data/real_documents/cuad`, not in git: download CUAD v1 from zenodo.org/records/4595826). Recall and precision of the keyword rules:

| Risk | 167 supply-type contracts, first look | The same 167 after two fixes | 343 contracts never looked at |
|---|---|---|---|
| K12 Foreign law | 93.5%, 93.5% | 93.5%, 93.5% | 91.7%, 94.6% |
| K11 No liability cap | 62.3%, 86.4% | 72.1%, 81.5% | 60.7%, 80.2% |
| K3 Automatic renewal | 49.3%, 100% | 57.5%, 95.5% | 60.0%, 90.0% |
| K8 Exclusivity or minimum | 77.8%, 64.3% | 77.8%, 64.3% | 77.9%, 63.2% |
| K1 Unlimited liability | 68.4%, 31.3% | 34.2%, 44.8% | 26.0%, 34.5% |

The two fixes were general ('without limitation' is not unlimited liability; renewing 'for successive periods' is automatic renewal) and did not change any result on the made-up contracts. Foreign law, the missing cap and automatic renewal carry over to real contracts; unlimited liability does not (real contracts write it as an exception to a cap). The language-model reading has not been measured on real contracts yet. Three of the real contracts are among the Contract check samples (names starting with REAL), with their sources in `data/samples/REAL_CONTRACTS_SOURCE.md`.

### The website on the internet (Hugging Face Spaces)

Since 17 December 2026 Hugging Face asks for its paid plan (PRO) before a new Docker Space can be made, so the team's plan is now Azure for Students: see `deploy/azure/README.md`. The steps below still work with a PRO account, and the same image runs on any server that runs Docker.

1. Make a free account at huggingface.co, then an access token with **Write** permission (your picture > Settings > Access Tokens).
2. Log in on this laptop (you paste the token yourself; it is not shown): `.\.venv\Scripts\hf.exe auth login`
3. Upload: `.\.venv\Scripts\python.exe deploy_hf.py --space dealbridge` (it builds the website first if `web/src` changed, and never uploads `.env`, `demo_users.txt` or the database).
4. On the Space's page: Settings > Variables and secrets > **New secret**, name `GROQ_API_KEY`, value your Groq key.
5. Hugging Face builds the image (about 10 minutes the first time). The site is at `https://<your-name>-dealbridge.hf.space`; share that address, not the Space's page.

To try the same image on this laptop first (needs Docker Desktop running):

```powershell
python deploy_hf.py --folder space_build
docker build -t dealbridge-space space_build
docker run --rm -p 7860:7860 dealbridge-space
```

and open http://localhost:7860 (tried on 3 December with no Groq key: the recorded demo deal replayed in 14 seconds and ran to "paid"; the first build took 37 minutes on a slow connection, later ones about 4). What is different on the internet: the free machine sleeps after 48 hours without a visit (the next visit waits a minute or two), and every restart goes back to the clean demo data, so deals and survey answers made there are not kept (download the survey CSV first). The Telegram bot stays on the laptop, and there is no local model there, so when Groq's daily limit is used up the AIs negotiate in plain sentences.

### The Quotations page reads exactly the quotations chosen (5 December)

The page keeps one numbered list, **Chosen for reading**, of the uploaded files and the samples picked, in the order chosen. Exactly those are read, each once and in that order, and every result, comparison row and warning carries the same number and file name; **open** on a result opens the very file that was read. Two files with the same name are both read (the second is shown as "Quotation (2).pdf"), an upload is never swapped for a sample of the same name, a choice the server cannot read as it was made is refused with a message instead of being changed, and changing the list takes the old results away. A quotation downloaded from a deal is read exactly. In a scan or a photo, a line the OCR is unsure of is read again on its own, and a line that stays unsure is shown as a warning to check on the quotation itself.

For the API: `POST /api/quotes/read` takes `files`, `samples` (names, comma-separated), `order` (`file` or `sample` for each quotation, in the order chosen) and `budget`, and answers with `chosen` (the list as read: position, name, file, source and size in bytes) beside the results; `GET /api/quotes/samples/{name}` returns a sample quotation itself.

```powershell
pytest tests/test_api_quotes.py tests/test_quotes.py tests/test_app_tools.py
python eval_quotes.py design --seeds=600-614 --layouts=table,letter,proforma,plain,ledger --levels=clean,phone,poor   # quotes never used before 5 December
```

On 15 quotations never used before (seeds 600 to 614), the scans and the phone photos read to an exact total cost went from 14 to 15 of 15 each (the poor pictures from 7 to 8), at about a tenth of a second more a quotation. A phone photo stored on its side and a PNG with a see-through background, which used to give nothing, are now read exactly. The full before-and-after numbers, the browser check and what is still weak are in `FEATURES.md` under "The Quotations page reads exactly the quotations chosen"; the evidence is in `runs/recheck_20261205/`.

## The real product and the final checks (9 to 14 December 2026)

| File | What it does |
|---|---|
| `company_settings.py` | Each company's own set-up, saved in the database: its details for documents, its rules and its sign-off amounts. Checked before saving; put in force at once by the website (`api.py`) and the Streamlit backup (`app.py`) |
| `catalog.py`, `sheets.py` | The product, customer and vendor lists: add, edit, remove, and Excel or CSV import (checked first, then all or nothing) and export, with the Python standard library only |
| `web/src/pages/Admin.jsx`, `Account.jsx` | The Admin page (People, Company, Rules and the lists) and each person's own account page (change password) |
| `serve_web.py` | The real system by default; `--demo` for practice mode |
| `web/src/auth.jsx`, `lib.js`, `App.jsx` | Open tabs follow a login, logout or account switch made in another tab |
| `web/src/components/chat.jsx` | After agreement the chat records each sign-off and order step as a sentence |

On the real database (14 December): the test deals and requisitions are removed and Deccan Tech is chosen as the buying company. The copy from just before is `runs/backup_20261214/dealbridge_before_cleanup.db`.

Browser checks (they copy the database and use their own ports, never the live site or `dealbridge.db` itself; Playwright with Microsoft Edge, in `C:\dbtools\venv`):

| Check | Script | Result on 19 December |
|---|---|---|
| Administration | `runs/recheck_20261219/admin_check.py` (the check of 9 December, brought up to the company logins and the five sellers) | 55 of 55 |
| Login | `runs/realcheck_20261209/login_check.py` | 9 of 9 |
| Open tabs follow the login | `runs/recheck_20261219/tabs_check.py` (needs a finished deal: it is given `runs/recheck_20261219/finished_deal.db`, a copy with one) | 15 of 15 |
| Quotations page | `runs/realcheck_20261209/quotes_check.py` | 31 of 31 |
| Phone layout, every page of every role at 390 and 360 pixels | `runs/phone_check_20261209/phone_check.py` | 176 page views, no problem |
| End-to-end, twelve roles with the live model (13 December) | `runs/realcheck_20261213/flow_check.py` | 18 of 18 |

`runs/recheck_20261219/run_all.py` runs the first five in a row. To rebuild the website after a change in `web/src`, run `python build_web.py` (it calls Vite directly, because `npm run build` fails on the `&` in this folder's path).

## Ten companies, the request handshake, GitHub and the cloud (14 to 21 December 2026)

| File | What it does |
|---|---|
| `auth.py` | Company logins: each company logs in once and switches between its six roles ("Working as"); the people's own logins still work. Ten companies, five buying (`BUYER_COMPANIES`) and five selling (`SELLER_COMPANIES`), each seeing only its own requests, deals and documents |
| `company.py`, `db.py` | The four other selling companies' details for their documents (the `sellers` table); Sahyadri Systems stays the main seller |
| `session.py`, `api.py` | The request handshake (`DEALBRIDGE_HANDSHAKE=1`, set by `serve_web.py`): the seller accepts each purchase request and the buyer confirms it before the AIs talk; either side may decline |
| `llm.py`, `serve_web.py` | Three Groq models in turn on the website (`GROQ_MORE_MODELS`), because each has its own 100 requests a day; then the local model on the laptop, or plain sentences on a server. Gemini's default is now `gemini-3.5-flash-lite` (Google shut `gemini-2.0-flash` down on 1 June 2026) |
| `deploy/azure/` | The website on Azure for Students: `deploy_azure.ps1` builds the image, uploads it and starts the app; `set_groq_key.ps1` takes the Groq key as a hidden secret; on a slow connection `-DirectUpload` sends the image from Windows (`push_image.py`). Live since 21 December; read `deploy/azure/README.md` first |
| `make_a6_sheet.py` | The sheet a fluent reader ticks to check the Hindi and Kannada explanations (A6), written to `docs/a6_reader_check/` |

The real database for the review (19 December): 22 logins, 500 past deals, and no test deal, message or requisition. The copy from just before the clean-up is `runs/backup_20261219_before_clear/dealbridge.db`.

The project is public on GitHub: https://github.com/ChiragM29/DealBridge_Mini-Project. The keys (`.env`), the passwords (`demo_users.txt`), the database and `runs/` are never uploaded.

The website is on the internet since 21 December 2026, on Azure for Students, now at https://dealbridge.purpleground-6fa3112e.japaneast.azurecontainerapps.io in Japan East. It first ran in East Asia (Hong Kong), but Groq refuses requests from there (HTTP 403, permission denied), so on 23 December it moved to Japan East (Tokyo). There 21 of 21 checks through the real pages passed (`runs/deploy_20261221/check_online.py`; 21 of 21 in East Asia on 21 December). It has its own random passwords (`runs/azure_logins.txt` on the team's laptop). The Groq key was added on 23 December as a hidden secret (`deploy/azure/set_groq_key.ps1`), so the online agents write with the three cloud models.

Still to be done by people: fluent readers for the A6 sheet and answers to the classmate survey.
