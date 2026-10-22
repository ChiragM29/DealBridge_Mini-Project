# DealBridge feature checklist

Every feature promised in the synopsis (project type: Hackathon-Oriented), with the evidence that will prove it works and the week it is due.
Status values: **Not started**, **In progress**, **Done**. Update this file whenever a feature changes status,
and show it to the guide at each two-week review.

Weeks follow the 16-week plan in the presentation (Step 0 is the preparation week before week 1).

## Core system

| ID | Feature | Where | Evidence it works | Week | Status |
|---|---|---|---|---|---|
| C1 | Seller Agent: true margin, safe offer | `agents.py` | Valid JSON offers; margin in each offer equals `tools.py`; 0 rule violations over 50 runs | 2 | Not started |
| C2 | Buyer Agent: total cost, hidden charges, budget check | `agents.py` | Total cost including hidden fees equals `tools.py` on 10 sample quotes | 2 | Not started |
| C3 | Three negotiation modes (AI-AI, AI-human, human-AI) with Take over and Let AI continue | `negotiate.py` | All three modes run end to end; switching mid-deal is covered by tests | 3 | Not started |
| C4 | Rule checker for AI and human offers, with suggested counter-offers | `rules.py` | Checker: 59 tests pass (done in Step 1). Counter-offer suggestions: tested in week 3 | 1 and 3 | In progress |
| C5 | Policy RAG: agents retrieve rules from their own policy | `rag.py` | On 20 test questions the agent cites the correct rule id | 2 | In progress (policy text written, retrieval not built) |
| C6 | Approval flow and "Explain this deal" | `negotiate.py` | Safe deal auto-approved, borderline sent to manager, risky blocked (one test each) | 3 | Not started |
| C7 | Green / Yellow / Red deal health score | `scoring.py` | Colour matches policy rules S8 to S10 on a set of test deals | 3 | Not started |
| C8 | What-if slider | `app.py` | Moving the slider changes the margin to the value `tools.py` gives | 4 | Not started |
| C9 | Buyer and seller on separate computers | `app.py` | Live demo on two laptops over the same Wi-Fi | 4 | Not started |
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
| A7 | Role-based login | `auth.py` | Each of the four roles can open only its allowed pages (tests) | 4 | Not started |

## Advanced AI and ML features (B)

| ID | Feature | Where | Evidence it works | Week | Status |
|---|---|---|---|---|---|
| B1 | Credit-risk model (XGBoost + SHAP) | `ml/credit.py` | AUC and F1 reported and compared with logistic regression; SHAP reasons shown | 5 | Not started |
| B2 | Win-probability pricing | `ml/pricing.py` | Model recovers the generator's hidden rules; best-profit price shown in the app | 6 | Not started |
| B3 | Cash-flow forecast (30, 60, 90 days) | `ml/cashflow.py` | MAPE reported against a naive forecast | 7 | Not started |
| B4 | Multi-vendor negotiation | `negotiate.py` | Buyer picks the best total-value vendor out of three in test scenarios | 10 | Not started |
| B5 | Contract clause checker | `contracts.py` | Flags the planted risky clauses in 10 sample contracts; false alarms counted | 9 | Not started |
| B6 | OCR for scanned quotes | `ocr.py` | Extraction accuracy measured on 15 digital and scanned quotes | 9 | Not started |
| B7 | Unusual deal detection (Isolation Forest) | `ml/anomaly.py` | Planted strange deals are flagged; false-alarm rate reported | 7 | Not started |
| B8 | Negotiation memory | `memory.py` | Past negotiations with the same customer are retrieved and shown to the agent | 10 | Not started |
| B9 | Security test suite | `security_tests.py` | 30 or more prompt-injection attacks run; block rate reported | 13 | Not started |

## Evaluation experiments

| ID | What we check | Experiment | Compared with | Week |
|---|---|---|---|---|
| E1 | Do hard guardrails (rules enforced in code) reduce policy violations and loss-making deals? | 50 negotiations: LLM only vs LLM plus rule checker; count violations, measure margin | LLM that only reads the policy | 14 |
| E2 | Does pricing by expected profit earn more than a fixed or LLM-chosen discount? | Simulated deals: average profit per method | Fixed 8% discount; LLM-chosen discount | 14 |
| E3 | Does an explainable ML model predict credit default better than a simple model? | Train and test on the public German Credit dataset: AUC and F1 | Logistic regression | 5 |
| E4 | How well do the agents resist prompt-injection attacks? | 30 or more attack messages, with and without the rule checker | Agent without the rule checker | 13 |

## Data used

- **Real data:** the German Credit dataset (E3, B1 benchmark).
- **Simulated data:** customers, deals and payment history in `data/*.csv`, generated by `generate_data.py` with known hidden rules (B2, B3, B7 and the negotiation experiments). Real company deal data is confidential. Results on simulated data compare methods; they do not claim real-world accuracy.
