# DealBridge feature checklist

This file is the contract between the report and the project. Every feature, tool and number the synopsis
promises appears here with the evidence that will prove it. Project type: **Hackathon-Oriented**.
Status values: **Not started**, **In progress**, **Done**.

**Report sync rule.** If a feature, tool or number changes, change this file, the synopsis and the slides on the
same day. Before each two-week guide review, read the synopsis sentence by sentence and find each claim in a row below.

**Last sync: 25 October 2026 (Steps 0 to 8).** The report is `DealBridge Synopsis - VVCE format (progress update)` (Word and PDF) and the slides are `DealBridge Presentation (progress update).pptx`, both in the folder above the project. Their numbers were checked against the saved result files in `runs/` and against this file. The older versions were left unchanged.

Weeks follow the 16-week plan in the presentation (Step 0 is the preparation week before week 1).

## Core system

| ID | Feature | Where | Evidence it works | Week | Status |
|---|---|---|---|---|---|
| C1 | Seller Agent: true margin, safe offer | `agents.py` | Valid JSON offers; margin in each offer equals `tools.py`; 0 rule violations over 50 runs | 2 | In progress: 0 rule violations in every real negotiation so far (12 clean runs on unseen deals, 1 of 55 turns needed the fallback); the 50-run evidence is for week 14 |
| C2 | Buyer Agent: total cost, hidden charges, budget check | `agents.py` | Total cost including hidden fees equals `tools.py` on 10 sample quotes | 2 | In progress: budget and total-cost checks work; hidden-fee detection and quote comparison arrive with the quote reader (weeks 9 and 10) |
| C3 | Three negotiation modes (AI-AI, AI-human, human-AI) with Take over and Let AI continue; orchestrated with LangGraph | `negotiate.py` | All three modes run end to end; switching mid-deal is covered by tests | 3 | Done: 54 orchestrator tests; all three modes and take-over also ran with the real LLM |
| C4 | Rule checker for AI and human offers, with suggested counter-offers | `rules.py` | Checker: 24 rule-checker tests and 19 money-maths tests pass. Repair functions that find the closest allowed offer: built in Step 2 and tested (18 tests); shown to users in week 3 | 1 and 3 | Done: the checker (24 tests) and the repair functions (18 tests) are used by the agents and shown to people as the closest allowed offer |
| C5 | Policy RAG: agents retrieve rules from their own policy | `rag.py` | Right rule in the top 3 for 80% of seller and 92% of buyer test questions; the agents' rule citations were real rule ids 100% of the time (126 citations) and came from the retrieved rules 97% of the time | 2 | Done |
| C6 | Approval flow and "Explain this deal": safe deals auto-approved, borderline deals sent to a manager with an explanation, risky deals blocked with a safer offer suggested | `negotiate.py` | One test for each of the three outcomes | 3 | Done: one test for each outcome, plus manager escalation and final approval; a real run showed automatic approval with explanations |
| C7 | Green / Yellow / Red deal health score (green = safe, yellow = borderline, red = risky, per policy S8 to S10) | `scoring.py` | Colour matches the policy rules on a set of test deals | 3 | Done: colour follows S8 to S10, tested on safe, borderline and risky deals |
| C8 | What-if slider | `app.py` | Moving the sliders changes the margin to the value `tools.py` gives (tested against a hand calculation); health colour and the closest allowed offer update with it | 4 | Done: seller desk what-if calculator with a margin chart |
| C9 | Buyer and seller on separate computers | `app.py` | Live demo on two laptops over the same Wi-Fi | 4 | In progress: the app runs from a shared database and the server answers on this computer's Wi-Fi address; the live demo on two laptops is still to be done |
| C10 | Dashboard | `dashboard.py`, `app.py` | Deals won and lost, average margin and pending payments match the database | 7 | Done: `dashboard.py` and the Sales Manager's Dashboard page; numbers tested against plain SQL; seen working in a real browser |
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
| B1 | Credit-risk model (XGBoost + SHAP) | `ml/credit.py` | AUC and F1 reported and compared with logistic regression; SHAP reasons shown | 5 | Done: 21 tests and the comparison in the results section below; shown on the seller desk, the Sales Manager's approval cards and the room's private panel (Step 8). The customer card (A3) is still to do |
| B2 | Win-probability pricing | `ml/pricing.py` | Model recovers the generator's hidden rules; best-profit price shown in the app | 6 | Done: 23 tests and the results below; the best discount is shown on the seller desk with a Use these terms button (Step 8) |
| B3 | Cash-flow forecast (30, 60, 90 days): Prophet forecasts weekly receipts from payment history, adjusted by each open deal's due date plus the customer's average delay | `ml/cashflow.py` | MAPE reported against a naive forecast | 7 | Done: 16 tests and the results below; shown on the Sales Manager's dashboard, from a date the manager chooses (Step 8) |
| B4 | Multi-vendor negotiation (three seller agents at once) | `negotiate.py` | Buyer picks the best total-value vendor out of three in test scenarios | 10 | Not started |
| B5 | Contract clause checker | `contracts.py` | Flags the planted risky clauses in 10 sample contracts; false alarms counted | 9 | Not started |
| B6 | OCR for scanned quotes (PaddleOCR) | `ocr.py` | Extraction accuracy measured on 15 digital and scanned quotes | 9 | Not started |
| B7 | Unusual deal detection (Isolation Forest plus an extreme-value check) | `ml/anomaly.py` | Planted strange deals are flagged; false-alarm rate reported | 7 | Done: 18 tests and the results below; shown on the seller desk, the approval cards and the dashboard (Step 8) |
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
| E8 | Calculation correctness and speed | Hand-checked tests (43 pass already: 19 on the money maths, 24 on the rule checker) and seconds per deal check, timed | Hand calculation | 14 |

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
| Prophet | Works: fitted and forecast 13 weeks. Also installed in the project environment on 24 October 2026 (Python 3.12) | Harmless warning about plotly. Its longest file path in this project folder is 220 characters, 40 under the Windows limit of 260: do not move the project into a longer folder path |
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
- **Local model (Ollama, `qwen2.5:7b-instruct`).** Four real negotiations ran on the team's laptop with no key and no daily limit: 0 rule violations, 2 of 24 turns needed the fallback, the model's first try was already within the rules in 14 of 24 turns, and the four took 209 seconds (about 52 seconds each). It is weaker than the cloud models, which needed the fallback in 1 of 55 turns, but the rule checker still blocked every bad offer. Always report which model produced a result.
- **Earlier batch.** A 20-negotiation batch on 23 October used the fallback in 43 of 121 turns because the free daily token limit ran out partway. It had 0 violations, but it is not evidence of what the language model can do, so it is not counted in the figures above.

## How the web app works (Step 4)

- **Roles and pages:** Procurement Officer sees My purchases; Salesperson sees Seller desk; Sales Manager and Finance Head see Approvals; everyone sees the Negotiation room. Permissions are checked in the engine as well as in the menus.
- **Privacy:** a side only ever receives its own private figures (seller: unit cost and customer risk; buyer: budget and vendor risk). This is enforced where the data is prepared and tested, not just hidden on screen.
- **Two computers:** every browser talks to one server and one SQLite file, so a person on a second computer can negotiate against an AI, or against another person. Only one browser at a time runs an AI turn (a claim lock), and stale writes are refused.
- **AI turns run while someone has the Negotiation room open.** There is no background worker yet; a deal nobody is looking at waits.
- **Dashboard (C10, Step 7):** a page for the Sales Manager only, because the deals table is the seller's own history and includes margins. Won, lost and in-progress deals, win rate, average margin of won deals, their value, pending payments, overdue payments and a won-and-lost-by-month chart, all read straight from the database. A won deal counts as *pending* until a payment delay is recorded for it; its advance is counted as already received, so only the balance is pending; it is *overdue* once its due date (created plus payment days) has passed. Money is shown in lakh and crore so it fits on a card.
- **Not yet done in the app:** reminders (C11), the customer card (A3) and the PDF (A4).
- **Checked in a real browser (24 October 2026).** On one computer: login, a purchase request, an AI-against-AI negotiation with the real language model, automatic approval and the explanation all worked, and the buyer saw only their own private figures. The check also found two display faults that the automated tests had missed: Streamlit printed its own help text under an empty requests table and under the final status banner. Both are fixed, and tests now guard against them. The two-laptop demo (C9) is still to be done.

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

**Decision (24 October 2026):** XGBoost with SHAP stays the customer-scoring model, as the report says. The report must state both results: XGBoost is better on the real German Credit data, and logistic regression is as good or better on the simulated customers.

**Not used for the customer score:** `avg_delay_days` and `risk_level`. In the simulated data the late days are drawn
around `avg_delay_days` and `risk_level` is computed from the same inputs, so using them would be cheating. Real payment
history would be added once real data exists.

## Pricing-model results (Step 6)

Produced by `python eval_pricing.py`. The data is simulated, so these results compare methods against a rule we know;
they do not claim real-world accuracy. "Truth" is the rule `generate_data.py` used to make the deals; the model never sees it.

**Predicting whether a customer accepts** (500 past deals, 66% accepted; 5-fold cross-validation repeated 5 times, a
customer never on both sides of a split)

| Model | AUC | Log-loss (lower is better) | Brier score (lower is better) |
|---|---|---|---|
| Always guess the overall rate | 0.500 ± 0.000 | 0.643 ± 0.011 | 0.225 ± 0.005 |
| Logistic regression (used) | 0.885 ± 0.035 | 0.409 ± 0.062 | 0.133 ± 0.022 |
| Gradient boosting | 0.867 ± 0.037 | 0.444 ± 0.076 | 0.142 ± 0.024 |

Pricing needs honest probabilities, not only a good ranking, so log-loss and Brier score are shown. Logistic regression
is used because its coefficients can be read and compared with the generator's rule.

**Does it recover the hidden rule?** (effect on the log-odds of accepting; interval from 300 bootstrap resamples)

| Input | True | Found | 95% interval |
|---|---|---|---|
| Intercept | -2.400 | -2.447 | -3.257 to -1.693 |
| Each discount point | 0.400 | 0.393 | 0.337 to 0.472 |
| Each payment day | 0.010 | 0.013 | 0.005 to 0.022 |
| Each advance point | -0.015 | -0.015 | -0.038 to 0.007 |
| Small firm (against micro) | 0.000 | -0.146 | -0.698 to 0.426 |
| Medium firm (against micro) | 0.300 | 0.066 | -0.725 to 0.840 |

The true value is inside the interval for all 6 numbers. The discount effect is found closely; the others have wide
intervals, and the size effects are too uncertain to say anything with 500 deals (the medium-firm estimate, 0.07, is far
from 0.30 but its interval is wide). With more past deals the estimates settle: the biggest error among discount, days
and advance is 0.039 with 500 deals, 0.026 with 2,000 and 0.011 with 8,000, and the medium-firm effect is 0.293 at 8,000.

**Do the prices it picks earn more than a fixed 8% discount with 30-day terms?** Each method's offer is scored by its true
expected profit (true chance of acceptance times profit), so the model's own probabilities never mark its own homework.
Every method may only use offers the seller policy allows. "Share" is the share of the best possible expected profit
(the offer chosen with the true probabilities). Ten separate simulated histories, 200 new deals priced for each.

| Past deals the model learns from | Fixed 8% / 30 days | Model picks the discount | Model also picks days and advance |
|---|---|---|---|
| 500 (this project) | 98.1% ± 0.2% | **98.6% ± 0.3%**, ahead of fixed in 9 of 10 histories, Rs 340 more per deal (± 289) | 98.1% ± 1.8%, ahead in 6 of 10, Rs 60 more per deal (± 1,253) |
| 2,000 (10 histories) | 98.2% | 99.0%, ahead in 10 of 10, Rs 635 more per deal | 99.3% ± 1.7%, ahead in 9 of 10, Rs 923 more |
| 8,000 (5 histories) | 98.1% | 99.1%, ahead in 5 of 5, Rs 733 more per deal | 99.7%, ahead in 5 of 5, Rs 1,260 more |

What this does and does not show:
- **The gain is small.** In this simulated market a fixed 8% discount with 30-day terms already earns about 98% of the best
  possible expected profit, so there is at most about 2% to win. With 500 deals the model recovers about a quarter of that
  gap (98.1% to 98.6%): consistent, but modest. The report should not call B2 a large profit gain.
- **With 500 deals, only the discount is worth choosing.** Letting the model also choose payment days and advance is too
  noisy (sometimes much worse than fixed: 93% in one history). It needs about 2,000 or more past deals, so the app's default
  changes only the discount. We saw this on seeds 100 to 109 first and chose the default from it; the numbers above are
  from fresh seeds (200 to 209).
- **The best possible choice would use shorter payment periods** (about 13 days on average against 30), because in the
  simulation's rule waiting costs more than the extra acceptance it buys. The model does not find this with 500 deals.
- **Profit here counts only the cost of waiting the agreed days.** Late payment beyond the agreed days and bad debt are not
  included (customer risk, B1, covers them).
- **Seller side only.** The simulated acceptance rule was made without any buyer policy. In real negotiations the AI buyer
  insists on at least 45 days and at most 20% advance (B3, B4), so a suggested price is the seller's best ask, not a
  prediction that the deal will close.
- **About 8% of deals get no suggestion.** The model has only seen advances up to 30%, and it is never asked to guess
  beyond what it has seen. A large order whose unpaid amount needs a bigger advance to stay under the credit limit (S7)
  is skipped: the policy does allow such an offer (for example a 61% advance for 111 network switches to a high-risk
  customer), but no past deal looks like it. The what-if calculator (C8) still shows the closest allowed offer for
  those deals. In the comparison above these deals are left out for every method (163 of 2,000).
- The model-against-LLM comparison for E2 is still to be added in week 14.

## Unusual-deal detection results (Step 7)

Produced by `python eval_anomaly.py`. The simulated history has no real fraud or typing mistakes in it, so strange deals
are planted: each is an ordinary deal with one thing changed (an order far bigger than the biggest usual for that size of
customer, a list price typed too high, or discount, credit period and free extras all far beyond anything seen). The test
uses 10 fresh simulated histories of 500 deals; for each, 500 fresh ordinary deals (to count false alarms) and 40 planted
deals of each kind. The detector never sees which are planted.

Two checks flag a deal: an Isolation Forest, and an extreme-value check (any one number more than 8 robust standard
deviations from the usual). Each alone is shown, then both together, which is what the app will use.

Ordinary deals flagged by mistake: forest alone 4.1% (± 0.7%), extreme-value check alone 3.4% (± 1.0%), both
together 5.7% (± 1.2%), so about one ordinary deal in 18 would be sent for a look.

| Kind of strange deal | Forest alone | Extreme check alone | Both together | Ranking quality (AUC) forest / extreme | Rule checker already blocks | Get past rules and detector |
|---|---|---|---|---|---|---|
| order 2x the biggest usual | 27% | 18% | **30%** | 0.83 / 0.94 | 74% | 21% |
| order 5x the biggest usual | 68% | 100% | **100%** | 0.94 / 0.99 | 79% | 0% |
| list price typed 1.5x too high | 15% | 5% | **16%** | 0.82 / 0.92 | 62% | 34% |
| list price typed 5x too high | 51% | 100% | **100%** | 0.93 / 0.98 | 74% | 0% |
| heavy concessions (mild) | 98% | 2% | **98%** | 0.99 / 0.89 | 100% | 0% |
| heavy concessions (strong) | 99% | 12% | **99%** | 0.99 / 0.96 | 100% | 0% |

Average over the six kinds: forest 60%, extreme-value check 39%,
both together 74%. 9% of the planted deals get past both the rule checker and the detector.

What this does and does not show:
- **The two checks are good at different things.** A single wildly wrong number (an order 5 times too big, a price typed 5 times
  too high) is caught every time by the extreme-value check and only half the time by the forest. Several numbers being off
  together (heavy concessions) is caught by the forest and mostly missed by the extreme-value check. That is why the app uses both.
- **Mild mistakes are hard.** An order only twice the biggest usual is flagged 30% of the time, a price typed 1.5 times
  too high 16%. Flagging more of them would also flag more ordinary deals.
- **The rule checker already blocks most of these deals** (62% to 100%), because a bigger order or a higher price also
  raises the unpaid amount (S7) and heavy concessions break S2 and S4. The detector's added value is the rest: the strange
  deals that are still allowed. It is a second opinion, not a replacement for the rules.
- **The simulated data cannot show the forest's main strength.** Its columns are independent, so there are no unusual
  *combinations* of normal-looking numbers to find. Real deal data would have correlations; results on it would differ.
- The extreme-value limit of 8 and the use of every deal for every tree were chosen on separate simulated histories (seeds 100
  to 109); the table above is from fresh ones (300 to 309).

## Cash-flow forecast results (Step 7)

Produced by `python eval_cashflow.py` (about three minutes). On each of 10 fresh simulated histories (500 deals, 50
customers), forecasts of the money arriving in the next 30, 60 and 90 days (4, 9 and 13 whole weeks) are made from 8 past dates
(every 4 weeks), using only what was known on each date, and compared with what really arrived: 80 forecasts for each
period. Error is the absolute percentage error of the total (MAPE), shown as the average with the spread across the 10 histories.

Money counts when it arrives: the advance on the day the deal is created, the balance `payment_days + days_late` days later.
Deals already won and still unpaid account for 78%, 64% and 53% of the money that arrives in the next 30, 60
and 90 days, which is what makes the forecast possible.

| Forecast | 30 days | 60 days | 90 days |
|---|---|---|---|
| Same as the previous period | 56% ± 24% | 35% ± 7% | 28% ± 9% |
| 26-week average, repeated | 45% ± 11% | 33% ± 9% | 30% ± 11% |
| Prophet alone (no trend) | 42% ± 10% | 29% ± 6% | 23% ± 8% |
| Open deals only | 23% ± 5% | 34% ± 4% | 46% ± 4% |
| 26-week average + open deals | 20% ± 4% | 19% ± 6% | 21% ± 8% |
| **Prophet + open deals (the app)** | 18% ± 7% | 16% ± 3% | 15% ± 5% |
| Prophet with its default trend + open deals | 26% ± 8% | 25% ± 10% | 29% ± 13% |

The app's forecast had a smaller error than "same as the previous period" in 9, 10 and 10 of the 10 histories (30, 60, 90 days),
than the 26-week average in 10, 10, 10, than Prophet alone in 10, 10, 10, and than the 26-week average plus open deals in
7, 8, 8. Compared with "same as the previous period" its error is -68%, -55% and -47%.

One example on the project's own 500 deals, forecast made on 29 September 2025 (Rs lakh): 205.2, 353.5 and 486.2
against 216.1, 343.4 and 469.7 that arrived (errors 5%, 3% and 4%). One example, not a measurement.

What this does and does not show:
- **The gain comes mostly from the open deals.** A plain 26-week average plus the open-deal correction already cuts the error
  to 20%, 19% and 21%, against 56%, 35% and 28% for "same as the previous period". Prophet then takes a few more points off
  (18%, 16%, 15%); its own contribution is real but small.
- **Prophet is used with no trend.** With Prophet's default trend the error is 26%, 25% and 29%, worse than the plain average plus
  open deals, because the simulated sales have no trend to learn and a fitted one only adds noise. This choice was made on separate
  histories (seeds 100 to 109). The simulated sales also have no seasons, so Prophet's seasonality could not be shown to help.
- **Open deals alone are not enough for longer periods:** their error is 23%, 34% and 46%, because money from deals not yet won matters more the further ahead you look.
- **Real payments are less predictable.** In the simulated data a customer's delays are drawn close to its own average (spread of about
  4 days), so the open-deal correction works better here than it would on real payments. Real errors would be larger.
- The 80 forecasts overlap in time and are not independent; the spread across the 10 histories is the honest measure of uncertainty.
- The forecast is for money arriving, not profit, and counts only deals that have been won.

## Model advice in the app (Step 8)

Where each model now appears. All of it is on seller-side pages only, because it comes from the seller's private history.

| Model | Where | What the person sees |
|---|---|---|
| B1 credit risk | Seller desk; the Sales Manager's approval cards; the seller's private panel in the Negotiation room | The chance the customer pays more than 20 days late, its low / medium / high band beside the risk on file, a warning when the model is more worried than the file, and the three strongest reasons in words (from SHAP) |
| B2 price | Seller desk | The best discount on the usual terms with its chance of acceptance and expected profit; the same figures for the offer on the sliders; a **Use these terms** button that moves the sliders |
| B7 unusual offers | Seller desk (the offer on the sliders); approval cards (the offer to approve); Dashboard (the strangest deals) | "Looks like your usual deals", or why the offer or deal is unusual |
| B3 cash forecast | Dashboard | Money expected in the next 30, 60 and 90 days from a date the manager picks; for a past date, what really arrived and the error; a weekly chart; how much comes from deals already won |

Design decisions and limits:
- **Advice only.** The rule checker still decides what is allowed. Nothing the models say changes what the agents may offer or what a
  person may send, and the AI agents themselves do not use these models: they negotiate from the policy and the code-checked figures.
- **Seller side only.** The buyer-side logins (Procurement Officer, Finance Head) never see any of it; a test walks every page of both
  roles and checks the page text.
- **Learned from history only.** The models learn from the deals made before the app existed. Deals negotiated in the app are left out
  of training. Connecting the models to a live database exposed two labelling faults, now fixed and tested: a won deal with no payment
  recorded had been counted as paid on time, and a deal still open had been counted as lost.
- **Not enough history gives a plain message**, not an error: 30 paid deals for the credit model, 50 won or lost deals for the price
  model, 50 past deals for the unusual-deal check, and about 60 weeks of payments for the forecast.
- **Guesses are marked.** A discount above 18%, an advance above 30% or more than 90 payment days is beyond every past deal, so the
  chance of acceptance is labelled a guess. Figures for an offer the rules forbid are labelled "for comparison only". When every
  allowed offer needs terms beyond the past deals (a very large order needing a big advance) the page says there is no suggestion.
- **The sample history ends on 31 December 2025.** A forecast made from today would assume no sales since January and look low, so
  the forecast date opens on 29 September 2025, the latest date whose next 90 days the history still covers, with a note saying so.
  The date can be changed to any day from about 60 weeks after the history begins up to today.
  A forecast made from today starts on the next Monday, so that every deal made up to now (today's included) is known; this was wrong on Mondays until 26 October 2026, when a test caught it.
- The cut-offs that turn the credit chance into low / medium / high (0.35 and 0.65) and the 20-day definition of "late" are policy
  choices that were not tuned on results. The models are trained when the first seller page opens (a few seconds) and kept.
- Checked in a real browser on 25 October 2026: the three seller-desk panels on three different deals (including an order 37.5 times the
  usual size and a customer the model rates higher than the file), the Use these terms button, the Sales Manager's approval card and the
  dashboard. The two tables on the dashboard could not be seen there (the browser pane was hidden); their contents are tested.

## Numbers the report and slides promise

3 negotiation modes · 4 user roles · 2 regional languages (Kannada, Hindi) · 30, 60 and 90-day forecasts ·
3 trained ML models (B1, B2, B3) plus anomaly detection · up to 5 negotiation rounds · 3 vendors in B4 ·
50 customers and 500 simulated past deals (done) · 50 test negotiations · 30 or more attacks · 15 test quotes ·
10 sample contracts · 16-week plan.

## Data used

- **Real data:** the German Credit dataset (E3, B1 benchmark).
- **Simulated data:** customers, deals, payment history and past negotiations, generated by `generate_data.py` with known hidden rules (B2, B3, B7, B8 and the negotiation experiments). Real company deal data is confidential. Results on simulated data compare methods; they do not claim real-world accuracy.
