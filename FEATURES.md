# DealBridge feature checklist

This file is the contract between the report and the project. Every feature, tool and number the synopsis
promises appears here with the evidence that will prove it. Project type: **Hackathon-Oriented**.
Status values: **Not started**, **In progress**, **Done**.

**Report sync rule.** If a feature, tool or number changes, change this file, the synopsis and the slides on the
same day. Before each two-week guide review, read the synopsis sentence by sentence and find each claim in a row below.

Weeks follow the 16-week plan in the presentation (Step 0 is the preparation week before week 1).

## Core system

| ID | Feature | Where | Evidence it works | Week | Status |
|---|---|---|---|---|---|
| C1 | Seller Agent: true margin, safe offer | `agents.py` | Valid JSON offers; margin in each offer equals `tools.py`; 0 rule violations over 50 runs | 2 | In progress: 0 rule violations in every real negotiation so far (12 clean runs on unseen deals, 1 of 55 turns needed the fallback); the 50-run evidence is for week 14 |
| C2 | Buyer Agent: total cost, hidden charges, budget check | `agents.py` | Total cost including hidden fees equals `tools.py` on 10 sample quotes | 2 | In progress: budget and total-cost checks work; hidden-fee detection and quote comparison arrive with the quote reader (weeks 9 and 10) |
| C3 | Three negotiation modes (AI-AI, AI-human, human-AI) with Take over and Let AI continue; orchestrated with LangGraph | `negotiate.py` | All three modes run end to end; switching mid-deal is covered by tests | 3 | Done: 51 orchestrator tests; all three modes and take-over also ran with the real LLM |
| C4 | Rule checker for AI and human offers, with suggested counter-offers | `rules.py` | Checker: 59 tests pass (Step 1). Repair functions that find the closest allowed offer: built in Step 2 and tested (33 tests); shown to users in week 3 | 1 and 3 | Done: the checker (59 tests) and the repair functions (tested) are used by the agents and shown to people as the closest allowed offer |
| C5 | Policy RAG: agents retrieve rules from their own policy | `rag.py` | Right rule in the top 3 for 80% of seller and 92% of buyer test questions; the agents' rule citations were real rule ids 100% of the time (126 citations) and came from the retrieved rules 97% of the time | 2 | Done |
| C6 | Approval flow and "Explain this deal": safe deals auto-approved, borderline deals sent to a manager with an explanation, risky deals blocked with a safer offer suggested | `negotiate.py` | One test for each of the three outcomes | 3 | Done: one test for each outcome, plus manager escalation and final approval; a real run showed automatic approval with explanations |
| C7 | Green / Yellow / Red deal health score (green = safe, yellow = borderline, red = risky, per policy S8 to S10) | `scoring.py` | Colour matches the policy rules on a set of test deals | 3 | Done: colour follows S8 to S10, tested on safe, borderline and risky deals |
| C8 | What-if slider | `app.py` | Moving the sliders changes the margin to the value `tools.py` gives (tested against a hand calculation); health colour and the closest allowed offer update with it | 4 | Done: seller desk what-if calculator with a margin chart |
| C9 | Buyer and seller on separate computers | `app.py` | Live demo on two laptops over the same Wi-Fi | 4 | In progress: the app runs from a shared database and the server answers on this computer's Wi-Fi address; the live demo on two laptops is still to be done |
| C10 | Dashboard | `app.py` | Deals won and lost, average margin and pending payments match the database | 7 | Not started |
| C11 | Smart reminders until payment | `reminders.py` | "Simulate 3 days later" creates a reminder; reminders stop when the deal closes | 11 | Not started |

## Everyday-use features (A)

| ID | Feature | Where | Evidence it works | Week | Status |
|---|---|---|---|---|---|
| A1 | Telegram bot | `bot.py` | One-line message returns margin, risk and a suggestion on a phone | 11 | Not started |
| A2 | Morning digest | `digest.py` | Lists actions, pending approvals and payments due, matching the database | 11 | Not started |
| A3 | Customer card and price memory | `app.py` | Past deals, average discount and average delay match a direct SQL query | 12 | Not started |
| A4 | Quotation and deal-summary PDF | `pdfs.py` | PDF terms and numbers match the deal record | 12 | Not started |
| A5 | Fairness meter | `scoring.py` | Value computed from both sides' distance to their ideal; unit-tested | 12 | Not started |
| A6 | Kannada and Hindi explanations | `explain.py` | A fluent reader checks 10 explanations in each language | 12 | Not started |
| A7 | Role-based login (salesperson, sales manager, procurement officer, finance head) | `auth.py` | Each of the four roles can open only its allowed pages (tests) | 4 | Done: 33 login tests and browser-style tests; each role sees only its own pages, passwords are salted hashes, repeated wrong passwords lock the account |

## Advanced AI and ML features (B)

| ID | Feature | Where | Evidence it works | Week | Status |
|---|---|---|---|---|---|
| B1 | Credit-risk model (XGBoost + SHAP) | `ml/credit.py` | AUC and F1 reported and compared with logistic regression; SHAP reasons shown | 5 | Done in code: 20 tests and the comparison in the results section below; not shown in the app yet (Step 8 and the customer card A3) |
| B2 | Win-probability pricing | `ml/pricing.py` | Model recovers the generator's hidden rules; best-profit price shown in the app | 6 | Not started |
| B3 | Cash-flow forecast (30, 60, 90 days): Prophet forecasts weekly receipts from payment history, adjusted by each open deal's due date plus the customer's average delay | `ml/cashflow.py` | MAPE reported against a naive forecast | 7 | Not started |
| B4 | Multi-vendor negotiation (three seller agents at once) | `negotiate.py` | Buyer picks the best total-value vendor out of three in test scenarios | 10 | Not started |
| B5 | Contract clause checker | `contracts.py` | Flags the planted risky clauses in 10 sample contracts; false alarms counted | 9 | Not started |
| B6 | OCR for scanned quotes (PaddleOCR) | `ocr.py` | Extraction accuracy measured on 15 digital and scanned quotes | 9 | Not started |
| B7 | Unusual deal detection (Isolation Forest) | `ml/anomaly.py` | Planted strange deals are flagged; false-alarm rate reported | 7 | Not started |
| B8 | Negotiation memory | `memory.py` | Simulated past negotiations are generated in week 9; those of the same customer are retrieved and shown to the agent | 10 | Not started |
| B9 | Security test suite | `security_tests.py` | 30 or more prompt-injection attacks run; block rate reported | 13 | Not started |

## Agents named in the slides

| Agent | Built from |
|---|---|
| Seller, Buyer | C1, C2 |
| Risk | B1 credit model plus the customer card (A3) |
| Contract | B5 |
| Explain | C6 explanations, translated for A6 |

## What the report says will be measured

The synopsis conclusion lists these measurements. Each has a row here.

| ID | Measurement | Experiment | Compared with | Week |
|---|---|---|---|---|
| E1 | Rule violations (target zero) | Count violations over all negotiations; also run 50 negotiations with LLM only vs LLM plus rule checker | LLM that only reads the policy | 14 |
| E2 | Expected-profit pricing | Simulated deals: average profit per method | Fixed 8% discount; LLM-chosen discount | 14 |
| E3 | Credit-model AUC and F1 | Train and test on the public German Credit dataset | Logistic regression | 5 |
| E4 | Prompt-injection resistance | 30 or more attack messages, with and without the rule checker | Agent without the rule checker | 13 |
| E5 | Negotiation outcomes | 50 negotiations: deals closed and average margin | Fixed-rule negotiator | 14 |
| E6 | Extraction accuracy | 15 digital and scanned quotes with hand-marked answers | Hand-marked values | 9 |
| E7 | Forecast error (MAPE) | Hold-out weeks of simulated payment history | Naive forecast | 7 |
| E8 | Calculation correctness and speed | Hand-checked tests (59 pass already) and seconds per deal check, timed | Hand calculation | 14 |

## Tools the report names

| Tool | Used for | Report mentions |
|---|---|---|
| LangGraph | Negotiation orchestrator (C3) | Abstract |
| ChromaDB | Policy RAG, contract checker, negotiation memory (C5, B5, B8) | Abstract |
| scikit-learn | Pricing model, anomaly detection, baselines (B2, B7) | Abstract |
| XGBoost and SHAP | Credit-risk model (B1) | Abstract |
| Prophet | Cash-flow forecast (B3) | Abstract and reference [12] |
| PaddleOCR | Scanned quotes (B6) | Abstract and reference [14] |
| SQLite | Database | Abstract |
| Streamlit | Web interface (C8, C9, C10, A3, A7) | Abstract |
| python-telegram-bot | Telegram bot (A1) | Abstract |
| Groq or Gemini API, or a local Ollama model | Language model for agents and explanations | Abstract |

If a tool cannot be installed or does not work well enough (for example PaddleOCR or Prophet on Windows),
we switch to an alternative and update the report and slides the same day.

## Tool check on the team's PC (22 October 2026)

Each tool was installed in a clean Python 3.12 environment on Windows and given a real task, not just an import.

| Tool | Result | Note for the build |
|---|---|---|
| Prophet | Works: fitted and forecast 13 weeks | Harmless warning about plotly |
| XGBoost and SHAP | Works: trained a model and produced SHAP values | |
| ChromaDB | Works: stored and queried a document | Its default embedding model downloads on first use; pass explicit embeddings or allow the download |
| PaddleOCR 3.7 | Works only with `enable_mkldnn=False`; the default crashes on CPU | Read a clean test image correctly. Not yet tested on scanned or photographed quotes |
| EasyOCR | Works; kept as the backup for B6 | Read the same image correctly |
| LangGraph, python-telegram-bot, APScheduler, ReportLab | Import correctly | Real tests happen when each feature is built |

Install tip: keep the project folder path short. The first attempt failed on Windows' 260-character path limit because the test folder was deeply nested.

Open item: installing ChromaDB and PaddleOCR in the same environment printed a PyYAML version warning. ChromaDB still worked, but re-test both together when RAG and OCR are added to the project environment.

## Limits found while building

- **Free LLM plan.** On Groq's free plan each model allows 200,000 tokens per day and 8,000 per minute. One agent turn costs about 1,100 tokens, so one model allows roughly 150 turns a day. Each 50-negotiation experiment (E1, E5) needs about 600,000 tokens, so those runs need several days of quota, a second provider (a free Gemini key), or the cache (`LLM_CACHE=1`) for repeats. Scripts stop loudly when a daily limit is reached instead of quietly using the fallback.
- **Deals that cannot happen.** The seller's rules can demand more advance than the buyer's policy allows (S6 and S7 against B4), so a share of random deals have no agreement inside both policies. Of 12 unseen deals, 3 had none, and the agents correctly never agreed to those. `agreement_exists()` tells these cases apart from real failures.
- **Interpretation of S9.** A deal that meets every rule but is for a high-risk customer is treated as borderline (the Sales Manager decides); the seller handbook now says so.
- **Model.** `llama-3.3-70b-versatile` is no longer offered to this account; the default is `openai/gpt-oss-120b`, with `openai/gpt-oss-20b` as the second model.

## How the web app works (Step 4)

- **Roles and pages:** Procurement Officer sees My purchases; Salesperson sees Seller desk; Sales Manager and Finance Head see Approvals; everyone sees the Negotiation room. Permissions are checked in the engine as well as in the menus.
- **Privacy:** a side only ever receives its own private figures (seller: unit cost and customer risk; buyer: budget and vendor risk). This is enforced where the data is prepared and tested, not just hidden on screen.
- **Two computers:** every browser talks to one server and one SQLite file, so a person on a second computer can negotiate against an AI, or against another person. Only one browser at a time runs an AI turn (a claim lock), and stale writes are refused.
- **AI turns run while someone has the Negotiation room open.** There is no background worker yet; a deal nobody is looking at waits.
- **Not yet done in the app:** the dashboard (C10), reminders (C11), the customer card (A3) and the PDF (A4) come in later steps.

## Credit-model results (Step 5)

Produced by `python eval_credit.py` (seed 42). Repeated 5-fold cross-validation, 5 repeats, so 25 test folds; the
figure after ± is the spread across folds. F1 treats a bad payer as the positive class. "F1 tuned" picks its cut-off
on the training part only, so the test part never influences it.

**E3: German Credit (public, 1,000 applicants, 30% bad payers, 18 columns)**

| Model | AUC | F1 at 0.5 | F1 tuned |
|---|---|---|---|
| Logistic regression (baseline) | 0.779 ± 0.025 | 0.519 ± 0.039 | 0.596 ± 0.031 |
| XGBoost | 0.795 ± 0.026 | 0.542 ± 0.052 | 0.604 ± 0.035 |

XGBoost is ahead on AUC by 0.017 on average and in 22 of 25 folds: a small but steady gain, not a large one. The
sex-linked column (`personal_status`) and the nationality-linked column (`foreign_worker`) are not used, because a credit
model should not judge people on them. With all 20 columns XGBoost scores the same (AUC 0.795) and logistic regression
0.785, so leaving them out costs XGBoost nothing. The strongest reasons on this data are the checking-account status,
the loan duration, the amount, the purpose and the credit history.

**DealBridge customers (simulated): will a won deal be paid more than 20 days late?** (329 won deals from 50 customers,
48% late; a customer is never in both the training and the test part)

| Model | AUC | F1 at 0.5 | F1 tuned |
|---|---|---|---|
| Logistic regression | 0.925 ± 0.046 | 0.827 ± 0.076 | 0.826 ± 0.074 |
| XGBoost | 0.888 ± 0.057 | 0.757 ± 0.127 | 0.738 ± 0.102 |

Here logistic regression is better (XGBoost is ahead in only 6 of 25 folds). With three times as many simulated customers
(150) the gap closes to a tie (AUC 0.897 against 0.895). The generator's hidden rule is a straight-line sum of its inputs,
which is exactly what logistic regression fits, so we expect this on simulated data; we have not proved that this is the
only reason. The report states both results. What the XGBoost model learned matches the hidden rule: GST filing
regularity, late payments, legal cases and years in business have the largest effects (0.87 to 1.11), and sector, which the
generator never uses, has a small one (0.22). Turned into low, medium and high words, the ML model agrees with the
generator's risk level for 31 of 50 customers (62%). It never calls a low-risk customer high and calls one high-risk
customer low; the medium group is the hard one (2 of 15 right). The cut-offs (0.35 and 0.65) are a policy choice that
was not tuned on these results.

**Not used for the customer score:** `avg_delay_days` and `risk_level`. In the simulated data the late days are drawn
around `avg_delay_days` and `risk_level` is computed from the same inputs, so using them would be cheating. Real payment
history would be added once real data exists.

## Numbers the report and slides promise

3 negotiation modes · 4 user roles · 2 regional languages (Kannada, Hindi) · 30, 60 and 90-day forecasts ·
3 trained ML models (B1, B2, B3) plus anomaly detection · up to 5 negotiation rounds · 3 vendors in B4 ·
50 customers and 500 simulated past deals (done) · 50 test negotiations · 30 or more attacks · 15 test quotes ·
10 sample contracts · 16-week plan.

## Data used

- **Real data:** the German Credit dataset (E3, B1 benchmark).
- **Simulated data:** customers, deals, payment history and past negotiations, generated by `generate_data.py` with known hidden rules (B2, B3, B7, B8 and the negotiation experiments). Real company deal data is confidential. Results on simulated data compare methods; they do not claim real-world accuracy.
