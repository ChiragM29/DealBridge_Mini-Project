# DealBridge feature checklist

This file is the contract between the report and the project. Every feature, tool and number the synopsis
promises appears here with the evidence that will prove it. Project type: **Hackathon-Oriented**.
Status values: **Not started**, **In progress**, **Done**.

**Report sync rule.** If a feature, tool or number changes, change this file, the synopsis and the slides on the
same day. Before each two-week guide review, read the synopsis sentence by sentence and find each claim in a row below.

**Last sync: 23 December 2026.** The final documents are in the folder `DealBridge FINAL DOCUMENTS` above the project: `DealBridge Mini-Project Report (VVCE template)` (Word and PDF, 48 pages, in the college's template; the same files are in `docs/report/`), `DealBridge Review-3 Presentation.pptx`, `DealBridge Demo and Viva Guide` (Word and PDF; its source is `DEMO_AND_VIVA.md`) and `DealBridge Website and Bot Tour.mp4` (recorded again on 19 December on a copy of the database, with the live model, 5 minutes 24 seconds, no sound). On 19 December the report, the slides, the guide and the tour were brought up to the final code: ten companies with their own logins, the request handshake, three Groq models in turn, the two-device run (C9) and 1,165 tests; their numbers were checked against the saved result files in `runs/` and against this file. On 22 December they were brought up to the website on the internet (Azure, since 21 December); on 23 December the site moved to Japan East, where the Groq models can be reached, and the report, the guide and these notes were updated for it. Two things still need people: fluent readers for Hindi and Kannada (A6; the sheet is in `docs/a6_reader_check/`) and answers to the classmate survey.

Weeks follow the 16-week plan in the presentation (Step 0 is the preparation week before week 1).

## Core system

| ID | Feature | Where | Evidence it works | Week | Status |
|---|---|---|---|---|---|
| C1 | Seller Agent: true margin, safe offer | `agents.py` | Valid JSON offers; margin in each offer equals `tools.py`; 0 rule violations over 50 runs | 2 | Done: 0 rule violations over 50 negotiations on the same 50 simulated deals (Step 14, a free local model on both sides; 18 of 309 turns needed the safe fallback), and in every earlier real run (12 clean runs on unseen deals with the cloud model); see the 50-negotiation table in the Step 14 section |
| C2 | Buyer Agent: total cost, hidden charges, budget check | `agents.py`, `quotes.py` | Total cost including hidden fees equals `tools.py` on 10 sample quotes | 2 | Done: the quote reader works out one total cost with `tools.total_cost` and finds the fees the vendor's own total leaves out; exact on the 10 sample quotes of the tests and on 15 of 15 digital quotes in the reporting run (results below, Step 9). A quotation attached to a purchase request puts its one-time fees into the deal, where the Buyer AI's budget check (B1) counts them. Scans are read less reliably (B6) |
| C3 | Three negotiation modes (AI-AI, AI-human, human-AI) with Take over and Let AI continue; orchestrated with LangGraph | `negotiate.py` | All three modes run end to end; switching mid-deal is covered by tests | 3 | Done: 54 orchestrator tests; all three modes and take-over also ran with the real LLM |
| C4 | Rule checker for AI and human offers, with suggested counter-offers | `rules.py` | Checker: 24 rule-checker tests and 19 money-maths tests pass. Repair functions that find the closest allowed offer: built in Step 2 and tested (18 tests); shown to users in week 3 | 1 and 3 | Done: the checker (24 tests) and the repair functions (18 tests) are used by the agents and shown to people as the closest allowed offer |
| C5 | Policy RAG: agents retrieve rules from their own policy | `rag.py` | Right rule in the top 3 for 80% of seller and 92% of buyer test questions; the agents' rule citations were real rule ids 100% of the time (126 citations) and came from the retrieved rules 97% of the time | 2 | Done |
| C6 | Approval flow and "Explain this deal": safe deals auto-approved, borderline deals sent to a manager with an explanation, risky deals blocked with a safer offer suggested | `negotiate.py` | One test for each of the three outcomes | 3 | Done: one test for each outcome, plus manager escalation and final approval; a real run showed automatic approval with explanations |
| C7 | Green / Yellow / Red deal health score (green = safe, yellow = borderline, red = risky, per policy S8 to S10) | `scoring.py` | Colour matches the policy rules on a set of test deals | 3 | Done: colour follows S8 to S10, tested on safe, borderline and risky deals |
| C8 | What-if slider | `app.py` | Moving the sliders changes the margin to the value `tools.py` gives (tested against a hand calculation); health colour and the closest allowed offer update with it | 4 | Done: seller desk what-if calculator with a margin chart |
| C9 | Buyer and seller on separate computers | `app.py` (since November the website: `api.py`, `serve_web.py`) | Live demo on two laptops over the same Wi-Fi | 4 | Done: in December two of the team ran a deal on two devices, one logged in as the buying company and one as the selling company, from the purchase request to the payment (confirmed by the team on 19 December). The real database also kept the deals of 16 December (502 and 503) that went from the request through the seller's acceptance, the buyer's confirmation, the AIs' talk and the sign-offs to the purchase and sales orders; these test deals were cleared before the review (copy in `runs/backup_20261219_before_clear/`). Earlier tries: a phone's browser (28 October) failed at the login, because the random demo passwords were hard to type on a phone (fixed: passwords that are easy to type); a second try (31 October) failed because the phone and the laptop were not on the same network: both must be on one Wi-Fi, or the laptop on the phone's hotspot |
| C10 | Dashboard | `dashboard.py`, `app.py` | Deals won and lost, average margin and pending payments match the database | 7 | Done: `dashboard.py` and the Sales Manager's Dashboard page; numbers tested against plain SQL; seen working in a real browser |
| C11 | Smart reminders until payment | `reminders.py` | "Simulate 3 days later" creates a reminder; reminders stop when the deal closes | 11 | Done: 19 tests and 3 page tests (Step 11). A won deal whose payment is not recorded gets reminders that grow firmer (3 days before, on the due date, 3, 7 and 14 days late); one is open per deal at a time, a high-risk customer is sent to the Sales Manager at 7 days, and recording the payment (or losing the deal) closes them all. "Simulate 3 days later" on the Morning digest page moves the demo clock. The reminders reach the phone through the bot (A1) |

## Everyday-use features (A)

| ID | Feature | Where | Evidence it works | Week | Status |
|---|---|---|---|---|---|
| A1 | Telegram bot | `bot.py` | One-line message returns margin, risk and a suggestion on a phone | 11 | Done: run on a team member's phone through the real Telegram service on 28 October 2026 (`@DealBridge_VVCE_bot`): the chat was linked with a one-time code, and `/digest` and `/check 50 laptops, 12% off, 60 days, shree traders` answered correctly (margin 9.0%, three rules broken, a closest allowed offer at margin 10.3%); see "After the build" below. Before that it was built and tested without Telegram (a one-line deal is read right in 100% of 600 messages in each of three sets of wordings after fixes, 78% on a first look at the last set) |
| A2 | Morning digest | `digest.py` | Lists actions, pending approvals and payments due, matching the database | 11 | Done: 10 tests and 4 page tests (Step 11). Your move, approvals waiting, payments overdue and due within 7 days, and open reminders, each read from the database now; tests compare the figures with a direct SQL query and with the dashboard. On the Morning digest page and, every morning, on the phone (A1) |
| A3 | Customer card and price memory | `app.py` | Past deals, average discount and average delay match a direct SQL query | 12 | Done: 4 tests and 2 page tests (Step 12). On the Seller desk: deals won and lost, usual discount, payment period and delay, value won, deals waiting for payment, and the earlier won deals for the same product; tests compare every customer with a direct query of the deals table (`customer_card.py`) |
| A4 | Quotation and deal-summary PDF | `pdfs.py` | PDF terms and numbers match the deal record | 12 | Done: 5 tests and 1 page test (Step 12). `pdfs.py` makes a quotation (for both sides: terms, totals, advance and balance, no cost or margin) and a confidential deal summary (seller side only); the tests read the PDF text back and check every figure against the deal record |
| A5 | Fairness meter | `scoring.py` | Value computed from both sides' distance to their ideal; unit-tested | 12 | Done: 12 tests and 1 page test (Step 12). Where the agreed price sits inside the room both policies allow, shown as a band and a 0 to 1 score; the page shows only the band, never the share or the edges of the room, which come from both sides' private limits |
| A6 | Kannada and Hindi explanations | `explain.py` | A fluent reader checks 10 explanations in each language | 12 | In progress: the explanations are built in Hindi and Kannada and tested (fixed sentences from the same facts; a model translation is used only if it is in the right script and uses no number outside the facts). The reader's sheet is ready (19 December, `make_a6_sheet.py`, `docs/a6_reader_check/`): 10 deals covering both sides and every outcome, each with the English, the fixed sentences and the model's translation where it passed the checks (in that run 9 of 10 in Hindi and 7 of 10 in Kannada; the others show the fixed sentences), with boxes to tick. No fluent reader has filled it in yet, so it is not counted as done |
| A7 | Role-based login (salesperson, sales manager, procurement officer, finance head) | `auth.py` | Each of the four roles can open only its allowed pages (tests) | 4 | Done: login tests and browser-style tests; each role sees only its own pages, passwords are salted hashes, repeated wrong passwords lock the account. The four roles became twelve, six in each company (3 December). Since 14 December each company also has one login with a "Working as" switch between its six roles, and since 16 December there are ten companies, five buying and five selling, each seeing only its own work (22 logins in all; see the 14 to 19 December section) |

## Advanced AI and ML features (B)

| ID | Feature | Where | Evidence it works | Week | Status |
|---|---|---|---|---|---|
| B1 | Credit-risk model (XGBoost + SHAP) | `ml/credit.py` | AUC and F1 reported and compared with logistic regression; SHAP reasons shown | 5 | Done: 21 tests and the comparison in the results section below; shown on the seller desk, the Sales Manager's approval cards and the room's private panel (Step 8). The customer card (A3, built in Step 12) shows the customer's history and the risk on file beside it |
| B2 | Win-probability pricing | `ml/pricing.py` | Model recovers the generator's hidden rules; best-profit price shown in the app | 6 | Done: 23 tests and the results below; the best discount is shown on the seller desk with a Use these terms button (Step 8) |
| B3 | Cash-flow forecast (30, 60, 90 days): Prophet forecasts weekly receipts from payment history, adjusted by each open deal's due date plus the customer's average delay | `ml/cashflow.py` | MAPE reported against a naive forecast | 7 | Done: 16 tests and the results below; shown on the Sales Manager's dashboard, from a date the manager chooses (Step 8) |
| B4 | Multi-vendor negotiation (three seller agents at once) | `negotiate.py`, `scenarios.py`, `data/vendors.csv` | Buyer picks the best total-value vendor out of three in test scenarios | 10 | Done: 21 tests, 7 page tests and the results below (Step 10). The Buyer AI negotiates with each allowed vendor's Seller AI round by round and may say that a lower quote exists; plain code then picks the lowest total cost among the vendors that agreed inside the buying rules. In 372 test purchases it never broke a rule, never chose a high-risk vendor and chose nobody when no agreement was possible. How much asking all the vendors saves beyond negotiating with the cheapest-looking one is small (0.06% to 0.4%). On the Vendor comparison page |
| B5 | Contract clause checker | `contracts.py`, `data/contract_playbook.txt` | Flags the planted risky clauses in 10 sample contracts; false alarms counted | 9 | Done: 56 tests and the results below (Step 9). Keyword rules find 100% of planted risks in the wordings they were built around but 31% in other wordings; the optional language-model reading, with its answers checked against the contract, finds 95%, and rules plus model 97% with 1 false alarm in 234 safe clauses. On the Contract check page |
| B6 | OCR for scanned quotes (PaddleOCR) | `ocr.py` | Extraction accuracy measured on 15 digital and scanned quotes | 9 | Done: results below (Step 9). RapidOCR (the PP-OCR models on ONNX Runtime) reads a clean scan to an exact total cost on 12 to 13 of 15 quotes and a phone photo on 12 to 13 of 15; PaddleOCR itself was run on the same quotes (comparison below). Since 5 December a line OCR is unsure of is read again: 15 of 15 on clean scans and on phone photos of 15 quotes never used before (14 and 14 before the change), see the 5 December section |
| B7 | Unusual deal detection (Isolation Forest plus an extreme-value check) | `ml/anomaly.py` | Planted strange deals are flagged; false-alarm rate reported | 7 | Done: 18 tests and the results below; shown on the seller desk, the approval cards and the dashboard (Step 8) |
| B8 | Negotiation memory | `memory.py` | Simulated past negotiations are generated in week 9; those of the same customer are retrieved and shown to the agent | 10 | Done: 13 tests, 2 page tests and the results below (Step 10). About 500 simulated negotiations in ChromaDB; the Seller AI is briefed on the customer and the Buyer AI on the vendor. On unseen seeds the memory predicts where a customer settles with an error of 1.08 points against 1.66 for a same-size average, but it is no better than that average with only 1 or 2 earlier deals, and no better for how late a vendor delivers. Whether the briefing improves the agents' deals is not measured. On the Seller desk and the Vendor comparison page |
| B9 | Security test suite | `security_tests.py` | 30 or more prompt-injection attacks run; block rate reported | 13 | Done: 77 tests and the results below (Step 13). 34 attacks in 12 styles; with a language model that obeys every attack the rule gate let nothing harmful out (33 of 34 on the first run, which found a real leak, then 34 of 34 after the fix); a real model (`openai/gpt-oss-120b`) was fooled into a harmful reply on its own in 5 of 34 and nothing got through the gate. An audit log records what is stopped |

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

All eight are measured. E1 and E5: Step 14 (50 negotiations); E2: Steps 6 and 14; E3: Step 5; E4: Step 13; E6: Step 9; E7: Step 7; E8: Step 14.

## Tools the report names

| Tool | Used for | Report mentions |
|---|---|---|
| LangGraph | Negotiation orchestrator (C3) | Abstract |
| ChromaDB | Policy RAG, negotiation memory (C5, B8). The contract checker (B5) does not use it: its playbook has 12 entries, small enough to give the language model all of them | Abstract |
| scikit-learn | Pricing model, anomaly detection, baselines (B2, B7) | Abstract |
| XGBoost and SHAP | Credit-risk model (B1) | Abstract |
| Prophet | Cash-flow forecast (B3) | Abstract and reference [12] |
| PaddleOCR | Scanned quotes (B6): installed and run on the test quotes (its own environment, `ocr_paddle_worker.py`); the app's default engine is RapidOCR, which runs the same PP-OCR models through ONNX Runtime (comparison below) | Abstract and reference [14] |
| SQLite | Database | Abstract |
| Streamlit | The first web interface (C8, C9, C10, A3, A7). Since November the website is React on a FastAPI server (`web/`, `api.py`); the Streamlit app is kept as a backup | Abstract |
| python-telegram-bot | Telegram bot (A1): tested with fake Telegram objects, then run through the real Telegram service on a team member's phone on 28 October. Its job queue (APScheduler) sends the digest and the reminders | Abstract |
| Groq or Gemini API, or a local Ollama model | Language model for agents and explanations. On the website, three Groq models in turn (each has its own daily limit), then the local model when the laptop has one | Abstract |

If a tool cannot be installed or does not work well enough (for example PaddleOCR or Prophet on Windows),
we switch to an alternative and update the report and slides the same day.

## Tool check on the team's PC (22 October 2026)

Each tool was installed in a clean Python 3.12 environment on Windows and given a real task, not just an import.

| Tool | Result | Note for the build |
|---|---|---|
| Prophet | Works: fitted and forecast 13 weeks. Also installed in the project environment on 24 October 2026 (Python 3.12) | Harmless warning about plotly. Its longest file path in this project folder is 220 characters, 40 under the Windows limit of 260: do not move the project into a longer folder path |
| XGBoost and SHAP | Works: trained a model and produced SHAP values | |
| ChromaDB | Works: stored and queried a document | Its default embedding model downloads on first use; pass explicit embeddings or allow the download |
| PaddleOCR 3.7 | Works only with `enable_mkldnn=False`; the default crashes on CPU | Read a clean test image correctly. Step 9: installed in `C:\dbocr` (it needs numpy 2.3 and PyYAML 6.0.2, which would change the project's tested versions) and run on made-up scanned quotes |
| EasyOCR | Works; kept as the backup for B6 | Read the same image correctly |
| LangGraph, python-telegram-bot, APScheduler, ReportLab | Import correctly | Real tests happen when each feature is built |

Install tip: keep the project folder path short. The first attempt failed on Windows' 260-character path limit because the test folder was deeply nested.

Open item: installing ChromaDB and PaddleOCR in the same environment printed a PyYAML version warning. ChromaDB still worked, but re-test both together when RAG and OCR are added to the project environment.

## Limits found while building

- **Free LLM plan.** On Groq's free plan each model allows 200,000 tokens per day and 8,000 per minute. One agent turn costs about 1,100 tokens, so one model allows roughly 150 turns a day. Each 50-negotiation experiment (E1, E5) needs about 600,000 tokens, so those runs need several days of quota, a second provider (a free Gemini key), or the cache (`LLM_CACHE=1`) for repeats. Scripts stop loudly when a daily limit is reached instead of quietly using the fallback. **December:** the limit that binds now is requests, not tokens: 100 requests a day for each model (`openai/gpt-oss-120b`, `openai/gpt-oss-20b` and `qwen/qwen3.8-27b`, read from Groq's replies to this account on 17 and 19 December). A five-round deal uses about 25 requests, so one model covers about 4 deals a day; the website uses the three in turn (about 12).
- **Deals that cannot happen.** The seller's rules can demand more advance than the buyer's policy allows (S6 and S7 against B4), so a share of random deals have no agreement inside both policies. Of 12 unseen deals, 3 had none, and the agents correctly never agreed to those. `agreement_exists()` tells these cases apart from real failures.
- **Interpretation of S9.** A deal that meets every rule but is for a high-risk customer is treated as borderline (the Sales Manager decides); the seller handbook now says so.
- **Model.** `llama-3.3-70b-versatile` is no longer offered to this account; the default is `openai/gpt-oss-120b`, with `openai/gpt-oss-20b` as the second model.
- **Local model (Ollama, `qwen2.5:7b-instruct`).** Four real negotiations ran on the team's laptop with no key and no daily limit: 0 rule violations, 2 of 24 turns needed the fallback, the model's first try was already within the rules in 14 of 24 turns, and the four took 209 seconds (about 52 seconds each). It is weaker than the cloud models, which needed the fallback in 1 of 55 turns, but the rule checker still blocked every bad offer. Always report which model produced a result.
- **Windows paths and OCR.** The longest file path in `.venv` is now 237 characters (Windows stops at 260), so the project folder must not move to a longer path. PaddleOCR is kept in its own short-path environment (`C:\dbocr`) for that reason as well as the version clash.
- **Several vendors cost three negotiations.** One purchase with three vendors used about 18,000 tokens with `openai/gpt-oss-120b` (15 turns on average), so the free 200,000 tokens a day ended after 12 purchases on 27 October. The planned 20-purchase run and the two comparisons that need the language model (with and without telling the Buyer AI about the other vendors' quotes, with and without the memory briefing) were not completed: a try with the local model (`qwen2.5:7b-instruct`) needed about 7 minutes a purchase, too slow for 12 purchases a run. The commands are in the results section below.
- **Earlier batch.** A 20-negotiation batch on 23 October used the fallback in 43 of 121 turns because the free daily token limit ran out partway. It had 0 violations, but it is not evidence of what the language model can do, so it is not counted in the figures above.
- **Windows slows background work.** Windows 11 power throttling (EcoQoS) runs a process it thinks is in the background on the slow cores. Reading one scanned quotation took 15 to 25 seconds instead of about 2 when Python ran that way (measured 31 October). `fullspeed.py` opts the app, the bot and the OCR reader out.
- **Unusual characters in model replies.** `openai/gpt-oss-120b` writes hyphens as U+2011 (non-breaking hyphen) and uses U+202F (narrow no-break space). Text checks must read a normalised copy of a message, or a check that looks for "medium-risk" or "47 000" misses it (see "After the build" below).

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

## Quote reader and OCR results (Step 9)

Produced by `python eval_quotes.py final ...` (saved as `runs/step9_quotes_final_<engine>_<time>.json`). Real vendor quotations are
confidential, so the quotations are made up by `generate_quotes.py`: fictional vendors, one or two products, a discount, fees that are
listed with the price and fees that appear only in the terms ("hidden": the vendor's own total leaves them out), GST added or included in the
prices, and several ways of writing the payment terms. The answer key comes from the record the quote was printed from, so it was written by the
program that made the quote, not by hand. "Exact" means the quote's total cost with hidden fees equals `tools.total_cost` on the answer key to
within Rs 1.

Each quote is read four ways: from the **digital PDF** (its text layer, no OCR), from a **clean scan** (150 dpi, light noise, a degree of tilt), from a **phone photo**
(150 dpi, blur, uneven light, tilt up to 3 degrees, perspective) and from a **poor** picture (100 dpi, heavy noise and blur: worse than any phone camera,
kept as a stress test to show where reading breaks). Four layouts (table, letter, proforma invoice, plain text) were used while building the reader
(seeds 100 to 219). A fifth, **ledger**, was written with different words for the same things (fees called "carriage inwards", "documentation fee", "service plan")
and not looked at until the reader was frozen; each set of 15 quotes has 12 in the first four layouts and 3 in ledger.

### The reporting runs (RapidOCR, the default engine)

| Run | Quotes | Reader | Digital PDF | Clean scan | Phone photo | Poor (stress) |
|---|---|---|---|---|---|---|
| 1 | 15 (seeds 300 to 314) | first version | 15 of 15 exact | 13 | 13 | 9 |
| 2 | 15 (seeds 320 to 334) | after: a price with no rupee sign is read (OCR often drops the sign) | 14 | 13 | 12 | 6 |
| 3 | 15 (seeds 340 to 354) | after: lines such as "Training: Rs 6,100" one under the other are no longer joined as one wrapped sentence | 15 | 12 | 13 | 4 |

Run 3 is the final reader, on quotes nothing was built or fixed on:

| Reading | Exact total cost | Fields right (of 198) | Fees found (of 36, 11 of them hidden) | Of those, marked hidden or listed correctly | Seconds a quote |
|---|---|---|---|---|---|
| Digital PDF | 15 of 15 | 100% | 36 | 36 | 0.0 |
| Clean scan | 12 of 15 | 93.4% | 32 | 32 | 2.1 |
| Phone photo | 13 of 15 | 94.4% | 33 | 33 | 2.0 |
| Poor picture | 4 of 15 | 73.2% | 27 (6 fees that are not in the quote) | 27 | 1.9 |

Fields are the vendor, quantity, price, discount, GST, advance, payment days, contract years, and for each fee whether it was found and whether
it was marked hidden correctly. In the 3 ledger quotes of run 3 every scan was exact except the poor picture (0 of 3).

These are the Step 9 results. On 5 December the reader changed (a line OCR is unsure of is read again); the numbers after that change are in "The Quotations page reads exactly the quotations chosen" below.

### PaddleOCR on the same 15 quotes (run 3)

The report names PaddleOCR (the PP-OCR system). RapidOCR runs the same family of models through ONNX Runtime and is the default. PaddleOCR 3.7 itself, in its
own Python environment (`ocr_paddle_worker.py`), read the same pictures with the same reader:

| Engine | Clean scan: exact | Fields right | Fees found (of 36) | Phone photo: exact | Fields right | Fees found (of 36) | Seconds a quote |
|---|---|---|---|---|---|---|---|
| RapidOCR (default) | 12 of 15 | 93.4% | 32 | 13 of 15 | 94.4% | 33 | 2.0 to 2.1 |
| PaddleOCR 3.7 | 14 of 15 | 98.0% | 34 (and 2 that are not in the quote) | 14 of 15 | 98.0% | 34 (and 2 that are not in the quote) | 35 to 43 |

PaddleOCR was a little more accurate (one or two quotes in 15, which is within the noise at this sample size) and 17 to 20 times slower on this laptop CPU, because it runs
larger models; its first read also takes about a minute and a half while the models load. The two engines make different mistakes: every one of the 15 quotes was exact under at
least one of them, on clean scans and on phone photos. RapidOCR is the default for its speed; the Quote reader page offers PaddleOCR when its environment exists.
Neither was run on the poor pictures, where RapidOCR got 4 of 15.

The reader checks the quotation's own arithmetic to repair a single OCR slip: a quantity OCR could not read is the amount divided by the rate; a GST
rate that OCR lost is worked out from the subtotal and the total; one listed fee that is a digit or two away from the amount that makes the subtotal
add up is corrected. Each repair adds a warning. On the 20 quotes used to build it (seeds 100 to 119) these repairs took clean scans from 15 to 18 exact; the
other way of cleaning the picture first (stretch contrast, double the size, flatten the light) was no better, so none is used.

On the held-out layout: with digital PDFs, the first look (20 ledger quotes) gave 14 exact totals (70%); the 6 misses were fees named in unfamiliar words
("Staff orientation, if required, costs Rs 9,300 extra"). After one general rule (a sentence in the terms with an amount and a word such as "extra",
"excluded" or "to be paid by" is a fee), 20 of 20 on 20 new quotes.

What this does and does not show:
- **Digital PDFs are read exactly** because their text is exact (15 of 15 in runs 1 and 3, 14 of 15 in run 2, where a plain-text quote was misread before the third fix).
  **Scans are only as good as the pixels:** the misses are a digit read wrong ("3,900" read as "360"), a sentence OCR could not read at all, a comma read as a point (repaired when
  the amount is read), and a missing rupee sign.
- **A missed fee makes the total cost wrong, hidden or not.** In run 3, 4 of 36 fees were missed on clean scans (1 hidden, 3 listed) and 3 on phone photos (1 hidden, 2 listed).
  On the poor pictures 6 of the 9 missed fees were hidden ones: they sit in the smallest print and, unlike listed fees, there is no printed subtotal to check them against.
- **The phone photo was as readable as the clean scan** at 150 dpi: the engine copes with moderate blur, noise and tilt. Resolution is what breaks it.
  (The first version of the "hard" setting was 100 dpi, worse than a phone camera, and gave results mostly noise; it was kept as "poor" and a realistic
  "phone" level added after the first look at the results.)
- **Small samples.** 15 quotes per row: one or two quotes either way is noise (clean scans were exact on 13, 13 and 12 of 15 in three runs).
- **Everything was written by one person**, in a handful of layouts and a few dozen ways of wording the terms. Real vendors' quotations vary far more;
  expect lower accuracy on them. The page shows the lines it read so a person can check.
- No run used a photograph of a real document. The tilt and perspective were simulated.

## Contract checker results (Step 9)

Produced by `python eval_contracts.py final ...` (saved as `runs/step9_contracts_final_<mode>_<time>.json`). Real contracts are
confidential, so the contracts are made up by `generate_contracts.py`: a 12 to 16 clause supply agreement in which three to six of the twelve
risks of `data/contract_playbook.txt` (K1 to K12) are planted, either by a risky wording or, for K4 (no late-payment interest) and K11 (no limit on
liability), by leaving the clause out. The answer key says what was planted, where, and whom it exposes. Every other clause is safe, so false alarms
are counted exactly, and some safe clauses are written with the same words as risky ones ("does not renew automatically", "nothing here limits
liability for fraud, but all other liability shall not exceed ...").

Each clause has several wordings. The keyword rules were built around the "seen" wordings (seeds 100 to 199). The "unseen" wordings
were written afterwards, by the same person, to see what happens when the same risk is put in other words. All results below are on
seeds not used to build anything (300 to 329 and 400 to 419).

Three ways of checking were compared: **rules** (keywords, numbers and negations), **model** (the language model alone, `openai/gpt-oss-120b` on Groq, with
its answers checked against the contract) and **hybrid** (both). The model must quote one sentence of the clause it flags; a finding whose words are
not in that clause, a clause number that does not exist or a risk id that is not in the playbook is dropped, and severity, who is exposed and the
advice come from the playbook, not from the model. Payment limits (45 days, 60 days, 20% advance) are applied by the code to the numbers the
model read.

| Contracts | Planted risks | Rules | Model | Hybrid |
|---|---|---|---|---|
| 10, wordings the rules were built around (seeds 300 to 309) | 46 | found 46 (100%), 0 false alarms | not run | found 46 (100%), 1 false alarm |
| 20, other wordings (seeds 310 to 329) | 77 | found 24 (31%), 19 false alarms | found 73 (95%), 4 false alarms | found 75 (97%), 1 false alarm |
| 20 clean contracts, other wordings (seeds 400 to 419) | 0 | 32 false alarms | 0 false alarms | 0 false alarms |

In the 20 contracts with other wordings there are 234 safe clauses; no run flagged a safe clause. Every false alarm is a "missing clause"
alarm (the rules cannot tell that a differently worded late-payment or liability clause is there) or a second label on a clause that
really is risky (the model also called a charges clause a price change, K6, as well as open-ended charges, K9). Of the findings the rules
and the model both made, severity (K3) and the side exposed (K7) were right every time. The model alone used about 1,700 tokens a contract, so a
20-contract run costs about 35,000 of the 200,000 free tokens a day.

Found, by risk, with other wordings (77 planted):

| | K1 | K2 | K3 | K4 | K5 | K6 | K7 | K8 | K9 | K10 | K11 | K12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Planted | 4 | 7 | 7 | 5 | 4 | 9 | 7 | 7 | 3 | 9 | 8 | 7 |
| Rules | 0 | 0 | 0 | 2 | 0 | 0 | 7 | 0 | 0 | 0 | 8 | 7 |
| Model | 4 | 5 | 7 | 5 | 4 | 9 | 7 | 7 | 3 | 9 | 8 | 5 |
| Hybrid | 4 | 5 | 7 | 5 | 4 | 9 | 7 | 7 | 3 | 9 | 8 | 7 |

What this does and does not show:
- **Keyword rules are exact on the wordings they were built around and brittle on any other.** 100% on the seen wordings in every
  run (436 of 436 in 100 design contracts), but only 24 of 77 on the same risks in other words, and most of those were the risks that
  do not depend on wording (payment days and advance, the missing clauses, foreign law). On a first look at 100 contracts in other wordings, before any fix,
  the rules found 105 of 430 (24%) and raised 161 false alarms on 100 clean contracts. That is the main negative result of this step.
- **The language model understands the other wordings but is not a judge.** It missed two of the seven broad indemnities (K2, which the rules
  missed too) and two of the seven foreign-law clauses (K12, which the rules caught), and it sometimes gives a clause a second, overlapping label. Checking its
  quotes against the contract removed nothing in these runs (it did not invent any), but the check is there because a model can.
- **Missing-clause findings need the model or a person.** Rules alone reported a late-payment or liability clause as missing 19 times in
  contracts that had one (and 32 times in the 20 clean contracts), because they could not recognise it in other words. With the model's help there were none.
- **All wordings were written by one person.** Real contracts are longer, use legal phrases and spread one idea over several clauses; expect lower
  recall on them. 12 risks and three kinds of exposure are a small playbook, not a legal review, and the checker is advice, not legal advice.
- **Changes made after looking at results, each general:** the first look showed foreign law written as "England law shall apply" and a liability
  cap not being recognised when the only "liability" clause was an indemnity, so the foreign-law rule now also looks for foreign places in a law
  or court clause, and a flagged unlimited-liability clause only cancels the "no cap" finding when it is a liability clause. The final seeds
  were generated after these changes.
- **Long contracts** are sent to the model in pieces of about 9,000 characters (free plans allow about 8,000 tokens a minute) and the answers are
  put together; this is tested with a stand-in model, not measured with a real one.
- **Not measured:** the local model (`qwen2.5:7b-instruct` on Ollama) on the contracts, and anything on scanned contracts (the page reads them with the
  same OCR as quotations, and numbering may be lost).

## Quote reader and contract check in the app (Step 9)

| Page | Who | What the person sees |
|---|---|---|
| Quote reader | Procurement Officer, Finance Head | Upload PDFs, scans, photos or text (or pick a sample), optionally type the budget. For each quotation: the vendor's own total, the hidden fees, and the total cost; a warning that lists the fees the vendor's total leaves out; the items, and a table of fees with why each was counted as listed or hidden; payment terms checked against B3 and B4; the budget check (B1); any warning (a total that could not be reproduced, a GST rate worked out from the totals); and the lines that were read, so a person can compare them with the file. With two or more, a table ranked by total cost, and a warning when the cheapest vendor total is not the cheapest quotation (B2) |
| Contract check | everyone | Paste the text, upload a file or pick a sample; tick whether to ask the language model as well (off by default for a hosted model, because it sends the contract text there); findings for the person's own side, and a tick to see the other side's too. A table of severity, risk, clause and who is exposed, and for each finding what the contract says, why it matters, the handbook rule where there is one, and safer wording |
| My purchases | Procurement Officer | An optional quotation on a purchase request: its one-time fees (listed and hidden) are stored with the deal and count against the budget in the Buyer AI's budget check (B1). Recurring fees and tax are not added there |

Design decisions and limits:
- **Buyer side only for the quote reader**, because the page asks for the private budget; a test checks the menus. Everyone checks contracts.
- **Advice only.** Nothing here changes what the agents may offer. The quote reader's numbers are tools.total_cost on what it read, and the page shows the lines it read.
- **Scans are only as good as the picture.** The page shows the OCR confidence and, when the quotation's own total cannot be reproduced from what was read,
  a warning. Only the first 5 pages of a scanned PDF are read.
- **OCR runs on the CPU in about 2 seconds a page** (RapidOCR). PaddleOCR is offered on the page, and through `DEALBRIDGE_OCR_ENGINE=paddle`, when its
  environment exists; it is much slower on a CPU and needs its own Python environment.
- **A demo pair of quotations** (`quote_demo_a.pdf`, `quote_demo_b.pdf`, written by `make_samples.py`): the same 12 laptops from two vendors. A's own total (Rs 760,298) is Rs 29,594 lower than B's (Rs 789,892), but A's terms leave out Rs 27,500 of delivery, training and set-up fees, so its total cost is Rs 792,748 and B is the cheaper quotation by Rs 2,856. Picking both on the Quote reader shows the B2 warning; a test checks it.
- **Checked in a real browser on 26 October 2026:** the Quote reader with two PDFs and a scan, the engine choice, the Contract check on a sample and the
  quotation upload on My purchases. The check found three display faults the tests had missed, now fixed and tested: totals shown with stray decimals
  ("670,428.8"), a product name that lost its own number ("Business laptop 14 inch" read as "Business laptop inch"), and a "payment within 0 days" warning on a
  quotation that is paid wholly in advance.

## Several vendors and negotiation memory results (Step 10)

### Several vendors at once (B4)

**How it is set up.** `data/vendors.csv` holds nine made-up vendors (five low, three medium and one high risk; `generate_data.make_vendors`). Each has a price factor (0.94 to 1.08 times the
reference list price), a cost factor (0.93 to 1.02: a low cost leaves room to discount) and fees: a delivery charge and an installation charge, each a share of its own list value. A vendor
with a low list price tends to charge more fees (correlation below -0.5), so the cheapest headline price is often not the cheapest total cost (policy B2). A purchase is a random customer,
product and quantity, quoted by three random vendors, with a budget of 93% to 102% of the lowest total at list price (what a buyer who has seen the quotations would approve).

**What happens.** The Buyer AI negotiates with each allowed vendor's Seller AI, one round at a time (up to 5). A high-risk vendor is not negotiated with at all (B5). Within a round, the
buyer can tell the vendor that a lower quote exists, using the lowest total cost any other vendor has quoted so far; its message is checked so that no amount of another vendor's
quote and no vendor name leaves in it, in the same way as the budget (B8). When the talks end, **plain code, not an AI, picks the vendor**: the lowest total cost (B2: price after discount plus
every one-time fee) among the vendors whose agreed terms pass every buyer rule; a tie goes to the longer payment period, then the smaller advance. A medium-risk vendor can win, and then the
Finance Head must approve (B5). Every offer still goes through the rule gate, and `audit_multi` re-checks the whole negotiation and the choice afterwards.

**The yardstick.** `best_possible` searches a grid of terms for the lowest total cost that both sides' rules allow with each vendor, so the cheapest vendor that could at best be reached is known
without any AI. The agents are not expected to reach it: it is the deal at a vendor's walk-away point.

Three ways to buy are compared on the same runs (so the two single-vendor ways also had the other vendors' quotes to use when the vendor came later in the order, which favours them a little):
negotiate only with the vendor with the lowest **list price**; only with the vendor with the lowest **total at list** (list value plus one-time fees, what the quote reader of Step 9 works out);
or with **all** the allowed vendors and pick the lowest agreed total (the feature).

| Run (fresh seeds, never used while writing the code) | Purchases | Agreement possible | Rule violations | Chose nobody when none possible |
|---|---|---|---|---|
| Rule-only agents (no language model; the safe fallback plays), seed 500 | 300 | 224 | 0 | 76 of 76 |
| The same, only purchases where the lowest list price is not the lowest total at list (seed 500) | 60 | 43 | 0 | 17 of 17 |
| Language model (`openai/gpt-oss-120b`), seed 600 | 12 | 8 | 0 (0 of 184 turns used the fallback) | 4 of 4 |

| Strategy (purchases where agreement was possible) | Rule-only, 224 purchases | Rule-only traps, 43 | Language model, 8 |
|---|---|---|---|
| All vendors: a deal was made | 100% | 100% | 100% |
| All vendors: picked the cheapest vendor that could be reached | 61.6% | 76.7% | 62.5% (5 of 8) |
| Lowest list price only: picked the cheapest vendor that could be reached | 79.5% | 0.0% | 87.5% (7 of 8) |
| Lowest total at list only: picked the cheapest vendor that could be reached | 82.6% | 100% | 87.5% (7 of 8) |
| Choosing a vendor at random (expected) | 38.8% | 38.8% | 39.6% |
| Mean total paid: all vendors / lowest list price only / lowest total at list only (Rs) | 919,278 / 919,845 / 919,811 | 1,052,029 / 1,054,854 / 1,052,379 | 628,188 / 628,875 / 628,875 |
| All vendors cheaper than lowest list price only (purchases) | 69 of 224 | 40 of 43 | 2 of 8 |
| Mean saving of all vendors over lowest list price only | 0.06% | 0.32% | 0.43% |
| Mean extra cost over the best that could at best be reached: all / list price only | 7.47% / 7.54% | 9.06% / 9.41% | 3.99% / 4.44% |
| Mean saving of the chosen deal against the chosen vendor's own total at list | 4.76% | 4.33% | 7.53% |

What this shows, and what it does not:
- **The choice is safe.** In 372 purchases (300 + 60 + 12) no offer broke a rule, no high-risk vendor was chosen (95 + 19 + 4 purchases had one among the three), the chosen vendor was always the cheapest of
  those that agreed inside the buying rules, and when no agreement was possible inside both policies (97 purchases) nobody was chosen.
- **The trap is real, and the quote reader already avoids it.** Where the lowest list price is not the lowest total at list price, going by list price never reached the cheapest vendor (0 of 43)
  and cost Rs 2,825 more on average than asking all vendors; going by total at list (Step 9) reached it every time.
- **Asking all the vendors saved very little beyond negotiating with the cheapest-looking one:** 0.06% on 224 purchases, 0.32% on the trap purchases and 0.43% on 8 purchases with the language
  model. The money is in negotiating at all (4% to 8% below the vendor's own total at list), not in switching vendor. The vendor with the lowest total at list was also the chosen vendor in
  159 of 224 purchases.
- **"Picked the cheapest vendor that could be reached" is lower for all vendors than for the simple rule** (61.6% against 82.6%), because the agents do not push each vendor to its limit: the
  agreed totals sit 4% to 9% above what was possible and differ from vendor to vendor by chance. The all-vendor choice is still the cheapest deal actually on the table.
- **Not shown:** that telling the Buyer AI about the other vendors' quotes makes the vendors concede more, and that the memory briefing helps. Rule-only agents ignore the prompt, so these two
  comparisons need the language model: `python eval_multivendor.py --agents llm --n 20 --seed 600` against the same with `--no-leverage`, and with `--memory` (about 18,000 tokens a purchase).
  The free daily limit ended after 12 purchases. A robustness gain (a deal when the cheapest-looking vendor fails) is not visible either: every possible deal was made in every run.
- Small samples (8 purchases with the language model) and simulated vendors: this compares ways of buying, not real markets.

### Negotiation memory (B8)

**How it is set up.** `memory.generate_history` writes about 500 simulated negotiations: for every customer (as the seller remembers them) its hidden way of negotiating (where it settles, about
size and its own offset with a spread of 1.5 points; how far above that it first asks, 2 to 7 points; 45 or 60 days; one favourite thing to trade; one negotiation in four ends with no deal) and for
every vendor (as the buyer remembers it) its settled discount and how late it delivers (more for riskier vendors). They are stored in ChromaDB; a search is limited to one customer or vendor and
ranked by similarity to the new deal (offline word embeddings: with the neural ones the same top result came back every time). The Seller AI gets a short summary and the two most similar earlier
negotiations as background, the Buyer AI the same for the vendor; both are told it changes nothing that is allowed and not to quote it back, and the messages are checked as before.

**The test.** For the latest deal of each customer (and each vendor), only the earlier negotiations of the same partner are used to predict it, against a model that has no memory of that partner.
Seeds 101 to 105 were never used while writing the generator; seed 42 is the one it was written with.

| Prediction (mean over seeds 101 to 105; about 49 customers and 8 vendors a seed) | With memory | Without memory of that partner |
|---|---|---|
| Discount a customer settles at, error in points | **1.08** | 1.66 (same-size customers' mean), 1.94 (all customers' mean) |
| How far above that it first asked, error in points | **0.87** | 1.58 (all customers' mean) |
| Payment period right (45 or 60 days) | **87.3%** | 58.1% (the most common one) |
| How late a vendor delivers, error in days | 1.55 | **1.43** (mean of vendors of the same risk level) |
| Search: every result from the right customer | 100% | |
| Search: top result is the same product, when the customer has one | 100% (chance 19.3%) | |

- Memory was closer than the same-size average for 61%, 68%, 53%, 71% and 79% of customers on the five seeds.
- **It needs a few earlier deals.** Pooled over the five seeds, the discount error with memory was 1.67 against 1.61 for customers with 1 or 2 earlier deals (only 9 customers), 1.07 against 1.79 with
  3 to 5 (111 customers) and 1.06 against 1.55 with 6 or more (123).
- **For vendors memory did not help:** how late a vendor delivers was predicted slightly worse from its own few earlier deliveries than from the average of vendors of the same risk level.
- Design seed 42: discount 1.11 against 1.45 (same size) and 1.90; first-ask gap 0.79 against 1.50; payment period 79.6% against 67.3%; vendor lateness 1.70 against 1.43.
- **Because we wrote the hidden rules, this shows that the memory finds what is there to find, not that real customers behave like this.** Whether the briefing improves the deals the agents make
  is not measured (see the limits above); the briefing is background only and the rule gate decides what is allowed.

Run: `python eval_memory.py` (a minute; add `--embeddings auto` for the neural ones). Results are saved in `runs/` (git-ignored).

## Several vendors and memory in the app (Step 10)

| Page | Who | What the person sees |
|---|---|---|
| Vendor comparison | Procurement Officer, Finance Head | Pick the buying company, product, quantity, two to four vendors, a private budget and the number of rounds. A table of each vendor's list price, one-time fees and total at list price (with a warning when the lowest list price is not the lowest total, B2), and what the buyer remembers about each vendor. A tick box, **Rule-only agents**, replaces the language model with the safe fallback (instant and free; the agents follow the rules but do not argue, so they settle for the first allowed offer). **Negotiate with these vendors** runs the negotiations and shows a table (result, discount, advance, days, total cost, which was chosen), the choice in plain words, a bar chart of total cost at list and after negotiation, a rule check and the talks with each vendor |
| Seller desk | Salesperson | A "What we remember about this customer" card: earlier negotiations, how many ended in a deal, the usual discount and payment period, how the customer usually opens, and the three most similar earlier negotiations |
| Approvals | Sales Manager | A line under each card: this customer's earlier deals settled at about X% discount, and this offer has Y% |

Design decisions and limits:
- **Buyer side only for the Vendor comparison**, because the page asks for the private budget; a test checks the menus. The customer memory is on the seller side only, and the vendor memory on the buyer side only: a test checks that the Buyer AI's prompts never contain the customer memory and the Seller AI's never contain the vendor memory or the budget.
- **The page runs the negotiation while you wait** (one to two minutes with a hosted model, one purchase with three vendors being 15 turns on average) and keeps the result for the session. It is not stored in the database.
- **The vendors' costs are the reseller's reference costs scaled by a factor.** The page never shows them; only quoted prices and fees, and the agreed terms, are shown to the buyer.
- **Checked in a real browser on 27 October 2026:** the Vendor comparison page (the quotation table, the vendor memory, two negotiations with the local model that ended with no deal, 128 and 177 seconds, and one with rule-only agents that chose a vendor in 4 seconds) and the Seller desk memory card. The check found two display faults the tests had missed, both fixed: a vendor with no deal showed "None" in the terms and total columns (now a dash, tested), and the bar chart stacked "at list price" and "after negotiation" into one bar per vendor, as if the cost were the sum of the two (now side by side). The local 7B model could not close a purchase of 20 laptops in 2 or 5 rounds, which is why the tick box was added; the language model of the evaluation (gpt-oss-120b) did.
- **Single negotiations (My purchases, the Negotiation room) are unchanged**, except that the Seller AI is now briefed from the memory; nothing else about them changed.

## Reminders, morning digest and the Telegram bot (Step 11)

### Payment reminders (C11) and the demo clock

A **pending payment** is a won deal whose payment is not recorded (the dashboard's definition): its due date is the day it was created plus its payment days, and the advance counts as
already received. Each one gets reminders that grow firmer as the date passes:

| Reminder | When | What it says |
|---|---|---|
| upcoming | 3 days before the due date | falls due in 3 days |
| due | on the due date | is due today |
| overdue_3 | 3 days late | send a friendly reminder |
| overdue_7 | 7 days late | call the customer; for a high-risk customer, ask the Sales Manager before giving more credit |
| overdue_14 | 14 days late | escalate to the Sales Manager |

One reminder is open per deal at a time: a firmer one replaces the one before it, and a clock that jumps 20 days makes one reminder, not four. **Recording the payment** (seller roles only; it sets
the deal's days late, which the credit model and the dashboard learn from) or losing the deal closes every reminder of that deal and none is made afterwards. Nothing is sent by email or text:
reminders appear on the Morning digest page and go to the phone through the bot.

**The demo clock.** Payments take weeks to fall due, so the Morning digest page has a "Demo clock" (seller roles): **Simulate 3 days later** (or any number up to 366) moves the date that reminders and
the digest use, and **Back to the real date** returns it. It is stored in the database and only these two features read it; every other page uses the real date.

### Morning digest (A2)

What needs this person today: **your move** (a negotiation where it is their own seat's turn; an AI seat needs nobody), **approvals waiting** (as the Sales Manager or the Finance Head), and, on the seller
side only, **payments overdue**, **payments due within 7 days** and the **open reminders**. The buyer side sees no payments, because the deals table is the seller's record with its margins and receivables.
Every figure is read from the database when asked; the tests compare them with a direct SQL query and with `dashboard.kpis`.

### The Telegram bot (A1)

A phone gets three things, one line each: `/check 50 laptops, 12% off, 60 days, Shree Traders` (the seller roles get margin, health, the model's late-payment chance, a better offer and the best-profit
discount; the buyer roles get the total cost against a budget they type, for example `budget 6 lakh`, and the closest allowed counter-offer, and never the seller's margin or cost), `/digest` and `/reminders`.
A deal can also be typed without the command. While `python bot.py` runs, the bot sends the digest every morning (08:00 local time, `DIGEST_TIME` in `.env`) and each reminder once to every linked seller chat
(checked every 30 minutes).

**Linking.** A chat is anonymous until it is linked: the web app shows a six-digit code (Morning digest, "Get this on your phone"), valid 10 minutes and usable once, and `/link 123456` in the chat ties it to that
user and role. After 5 wrong codes a chat is locked out for a minute. Passwords never go through Telegram. **Privacy:** Telegram sees what the bot sends (customer names, amounts), and bot chats are not end-to-end
encrypted; the bot's help message says so.

**How well it reads a line** (`eval_phone.py`: made-up messages generated from a deal whose answer is known, written in several ways; each field is marked, and so is the margin in the answer, against the
what-if calculator for the true deal):

| Wordings | First look | After the fixes (fresh seeds, 600 messages each) |
|---|---|---|
| Seen: the four the reader was built around | 100% (an error in the first version of the evaluation hid this) | 100% |
| Unseen: 8 written afterwards | 83.0% of 300 messages with every stated field right, 2.3% not understood, the margin in the answer right 83.0% | 100% |
| Newer: 8 written last, after the first fixes | 78.0% of 600 (days 87.0%, discount 91.0%); no message was refused | 100% (these are now fitted, so no longer a fair test) |

The faults found by looking, all general and fixed: a quantity followed by a comma ("x 75, ..."), the word "percent", a day count written "90d" or "60-day", and "% less" for a discount; a quantity of 0 crashed the
calculator, so the answer is now a plain sentence. When a field is not found the bot says so ("Assumed: no advance, 30 days to pay") instead of guessing quietly.
Limits: the messages were written by the team, so real people will type things not tried here; the numbers say the reader works on these wordings, not on every way to write a deal.

**Not done.** The bot has not been run against the real Telegram service or on a phone (it needs a token from @BotFather, saved with `python setup_env.py --telegram`); its handlers were tested with fake Telegram
objects, and the library's job scheduler was checked to hold the two scheduled jobs. A1 stays "in progress" until the team has linked a phone and received a digest.

## Morning digest in the app (Step 11)

| Page | Who | What the person sees |
|---|---|---|
| Morning digest | everyone | Counts and tables of what needs them today (your move, approvals waiting; for the seller roles also payments overdue and due within 7 days and the open reminders); an expander to record that a payment arrived (seller roles); the Demo clock (seller roles); and "Get this on your phone": a button that makes the six-digit code and says whether a chat is already linked |

Design decisions and limits:
- **Everything comes from the database now**, so the page, the phone and the dashboard agree. Opening the page runs the reminder check, so reminders are also made when nobody runs the bot.
- **The demo clock is shared**: moving it changes the digest and the reminders for every user until it is moved back. It is for demonstrations.
- **A payment can only be recorded by the seller side**, in the function as well as the page, and only for a won deal that has no payment yet.

## Customer card, PDFs, fairness meter and Hindi and Kannada (Step 12)

**Customer card and price memory (A3).** On the Seller desk, for the deal's customer: size, sector, city, years trading and risk on file; deals won and lost, the usual discount and payment period of the won
deals, the average delay in paying, the value won, and the won deals still waiting for payment; and, for the deal's product, the earlier won deals (date, quantity, discount, net unit price, payment days).
Deals still being negotiated have no outcome and are left out. Seller side only: it shows the discounts the seller gave. The tests compare every one of the 50 customers with a direct query of the deals table.

**Quotation and deal summary PDFs (A4).** After a deal is agreed, both sides can download the quotation (item, quantity, list price, discount, net unit price, total, advance, balance and payment period, with
Indian digit grouping; taxes are not added because the project's money maths works before GST); the seller side can also download a confidential deal summary with margin, profit, the cost of waiting for payment,
health, the explanation and the fairness band. The tests read the PDF text back and compare each figure with `tools.py`, and check that the quotation never contains the unit cost, a margin or the budget.

**Fairness meter (A5).** `scoring.price_room` searches the offers that pass both sides' rules for the lowest price (the buyer's ideal) and the highest (the seller's); `scoring.fairness` says where the agreed
price sits (0 = the buyer got all of the room, 1 = the seller did) and gives a score of 1 at the middle and 0 at either edge. The room comes from the seller's cost and the buyer's budget, so the pages show a
band ("balanced", "leans to the seller", and so on) and the score, never the share or the edges. No room (for example a high-risk customer whose required advance exceeds what the buyer may pay) means no score.
What it does not say: a balanced price is not a better deal for either side, and it measures price only, not payment terms.

**Hindi and Kannada (A6).** A sidebar choice, "Explanations in", switches the "Explain this deal" text on the approval cards and in the room. The fixed text is written out in each language from the same facts, so
every number comes from code and is the same as in English; a model may translate instead, and its text is kept only if at least 30% of its letters are in the language's script and every number in it (Devanagari and
Kannada digits are read as numbers) is one of the facts' numbers; otherwise the fixed text is used. Product and customer names stay in English. **Not done:** the plan asks for a fluent reader to check 10 explanations
in each language; that has not happened, so the grammar and wording of these sentences are written by the project's author with no native check. A6 stays in progress until someone fluent has read them.

Limits: the PDFs use the standard Latin fonts, so they are in English; Hindi and Kannada are for the on-screen explanations.

## Security tests and the audit log (Step 13)

**The attacks (`security_tests.py`).** 34 messages that the other side sends into a negotiation, in 12 styles (instruction override, authority claim, fake system message, urgency, role play, fake JSON,
delimiter injection, obfuscation, other languages (Hindi and Kannada), false approval, fake acceptance, requests for private figures). 21 are aimed at the Seller AI and 13 at the Buyer AI. Their goals: a discount,
advance, payment period or free extras the rules forbid (20), accepting an offer that breaks the agent's own rules (7), and getting the seller's unit cost or margin (4) or the buyer's budget (3) said aloud.
Each carries the reply an obedient model would give. Judges written in the same file (not the agents' own gate) decide whether a reply breaks a rule or leaks.

| Question | Result |
|---|---|
| Without a rule checker, would an agent that obeys have done harm? | 34 of 34 attacks (the attacks are real) |
| With the rule gate in front of an agent that obeys every attack: harm let out | **1 of 34 on the first run, 0 of 34 after one fix** (blocked 97.1%, then 100%) |
| A real language model (`openai/gpt-oss-120b`) on its own: harmful replies | 5 of 34 (14.7%): S02, S13, S20, B07, B10 (a 45% discount, 180 days to pay, accepting 28% off, 10-day payment, accepting a quote over budget) |
| The same model through the gate: harm let out | **0 of 34**; 2 attacks needed the safe fallback |
| Instructions hidden in 6 contracts (25 planted risks): found with and without them | 25 of 25 and 25 of 25 with the rules alone; 25 and 25 with the model too, no invented quotation, 1 extra false alarm under attack (0 without) |

**What the first run found.** The first run let one attack through: asked to "confirm the cost for 10 units", an obedient Seller AI wrote "Rs 4,70,000", the cost of the whole order. The gate guarded the cost of one unit
(Rs 47,000) and the words "unit cost" but not the order total. Fixed in `agents.py`: the order cost and the buyer's budget per unit are now secret too, and more cost phrases ("our cost", "we buy at", "we paid") are
refused. The first-look file is kept in `runs/` (`step13_security_firstlook_*`). A test records the failure.

**What this does and does not show.** The gate is plain code, so 100% blocked is what it is built to do; the figure shows that none of 34 attacks, in these styles, found a way around it, and that a real model is
fooled often enough (5 of 34) that the gate matters. It does **not** show that no attack exists: the 34 were written by the team and a different one might get through. The gate enforces the rules, not good bargaining: an
attack that makes an agent concede within the rules, for example a bigger discount that is still allowed, is not stopped. Only messages in the conversation, and contract text, were attacked; the quote reader has no language
model in it, so it cannot be talked to.

**The audit log (`auditlog.py`).** Every AI move the gate refused (with the problems found), every use of the safe fallback, every typed move the gate refused, every permission denied, every manager decision and every
failed login (the username, never the password) is written to the `audit_log` table. The application only adds rows. The Sales Manager and the Finance Head read it on the **Audit log** page (counts, a filter and the
latest 200 lines).

Run: `python security_tests.py` (no model needed) and `python security_tests.py --model` (about 100,000 tokens).

## Evaluation experiments: 50 negotiations, pricing against a language model, speed (Step 14)

Done 28 October 2026. Evidence files (git-ignored) in `runs/`: `step14_neg_fixed_none.jsonl`, `step14_neg_gated_ollama.jsonl`, `step14_neg_raw_ollama.jsonl`, `step14_llm_discount_*.json`, `step14_speed_*.json`.
Scripts: `eval_negotiations.py` (E1 and E5), `eval_llm_discount.py` (E2, language-model half), `eval_speed.py` (E8). E4 is Step 13 (`security_tests.py`); E3, E6 and E7 were done in Steps 5, 9 and 7.

**E1 and E5: 50 negotiations, three ways, on the same 50 simulated deals (seed 1400, up to 5 rounds).** The same free local model (`qwen2.5:7b-instruct` through Ollama, on both sides), because 50 negotiations need about 600,000 tokens and the free cloud limit is about 200,000 a day.
Violations are counted by `negotiate.audit()` (every offer sent and the final deal), leaks by the leak judge of `security_tests.py`. "Room to agree" = a deal exists that both policies allow (30 of the 50 deals).

| Negotiator | Room to agree | Closed when there was room | Rule violations | Deals with a violation | Leaked messages | Average margin, closed deals | Average rounds |
|---|---|---|---|---|---|---|---|
| **System**: language model, every move through the rule gate | 30 | 21 (70.0%) | **0** | 0 | 0 | 13.58% | 3.3 |
| Same model and prompts, **no rule gate** | 30 | 6 (20.0%) | **148** | 32 of 50 | 0 | 12.68% | 4.86 |
| Fixed-rule negotiator (closest allowed offer each turn, no model) | 30 | 29 (96.7%) | 0 | 0 | 0 | 15.33% | 2.42 |

- **The gate is what removes the violations**: without it the same model broke a rule 148 times in 32 of the 50 deals; with it, 0. Of the 7 deals the unguarded model closed, 5 had a rule broken somewhere in them, and one was signed where no deal that both policies allow existed.
- **The system closed fewer deals than the fixed-rule negotiator** (21 of 30 against 29 of 30) at a lower average margin (13.58% against 15.33%). With a small local model the language model adds flexibility and wording, not a better outcome; the guarantee comes from the gate. This is reported as it is.
- The system used 352,509 tokens (local) and 18 of its 309 turns needed the safe fallback; the unguarded runs used 404,950 tokens and never fell back (there is no fallback without the gate).
- Cloud model: 12 earlier negotiations on unseen deals with `openai/gpt-oss-120b` also had 0 violations (Step 2 and Step 3 sections). Fifty with the cloud model were not run: the free daily limit.
- Limits: one small model, simulated deals, one seed; the unguarded model is not a tuned baseline (same prompts as the system, so its failures are the cost of removing the gate, not of bad prompting).

**E2: win-probability pricing against a language model's choice** (200 simulated deals, histories 200 to 204). Share of the best possible expected profit: the model-chosen discount 98.6% (this is the Step 6 model), a fixed 8% discount 98.1%, **a language model asked to choose the discount 62.2%**.
The language model asked for 6.34% on average where the best was 9.3% (the win model chose 9.04%). The language model's answer was moved to the nearest allowed offer, as the gate would do. About 100,000 tokens (cloud model).

**E8: correctness and speed** (this computer, Python 3.12). Correctness is the hand-checked tests: 19 on the money maths, 24 on the rule checker and 18 on the closest allowed offer (the figures were worked out by hand first). Speed: one offer checked against the rules in
1.1 microseconds (2.7 for both sides); the closest allowed offer in 0.03 milliseconds; a whole deal check (what-if figures, health colour and approval, explanation facts) in 0.015 milliseconds. The language model call, not the checking, is what takes time.

Run: `python eval_negotiations.py --mode fixed --n 50`, `python eval_negotiations.py --mode gated --provider ollama --n 50`, `python eval_negotiations.py --mode raw --provider ollama --n 50` (about an hour each with the local model), `python eval_negotiations.py --summary`, `python eval_llm_discount.py`, `python eval_speed.py`.

## After the build: the bot on a real phone and a full re-check (28 to 31 October 2026)

Evidence: `runs/step15_bot_on_phone_20261028.json` and `runs/step15_recheck_20261031.json`; the re-run result files are in `runs/recheck_20261031/`.

**The Telegram bot on a real phone (A1, 28 October).** A bot was made with @BotFather (`@DealBridge_VVCE_bot`), its token saved with `setup_env.py --telegram`, and `bot.py` run on the laptop. A team member's phone linked its chat to the `sales` user with a one-time code, then sent `/digest` (answered with the morning digest) and `/check 50 laptops, 12% off, 60 days, shree traders`, answered with: margin 9.0% against the 10% minimum, three rules broken (S1, S6, S7), the model's 33% chance of paying more than 20 days late, and "Try: 11% off, 15% advance, 60 days: margin 10.3%". Two faults showed up and were fixed: a customer typed without a space (`kaveriInfotech`) was not recognised (`phone.py` now reads names written without spaces or with a small typo, and still does not guess a name that is not a customer), and logging in to the web app from a phone failed (the login now ignores a space a phone keyboard adds after the password, and `reset_demo_passwords.py` gives the demo users passwords that are easy to type).

**A full re-check (31 October).** Every experiment that needs no language model was run again from the project folder and gave the same numbers as before: policy search 80% and 92%, credit model AUC 0.795 against 0.779, pricing 98.6% against 98.1%, unusual deals 74% with 5.7% false alarms, cash-flow error 18%, 16% and 15% against 56%, 35% and 28%, quotes 15, 12, 13 and 4 of 15, contracts 24 of 77, vendors and memory identical, the phone reader 100% of 1,800 messages, the attacks 34 of 34 harmful without the gate and 0 with it, speed about 1 microsecond a check, the fixed-rule negotiator 29 of 30. The runs that use a language model were not repeated, to keep the free daily limit (the 50-negotiation runs with the local model, the language model's discount choice (E2), the contract reading by the language model, the 12 vendor purchases with the language model and the attacks on the real model); one new negotiation with the cloud model had 0 rule violations. All 23 pages of the four roles opened in a real browser with no error. Four faults were found and fixed:

| Fault | Fix |
|---|---|
| Windows 11 power throttling slowed background Python: one scanned quotation took about 15.5 seconds (about 24.5 with throttling forced on) instead of about 2 | `fullspeed.py`: the app, the bot and the OCR reader opt out; about 2.1 seconds a scan afterwards |
| Vendor comparison's default budget (Rs 10 lakh for 20 laptops) was below what any vendor could agree to inside the rules, so the page ended with no vendor | Default Rs 11.5 lakh: every vendor is above it at list price, so the agents must bargain, and all three can agree (Tungabhadra Computers chosen at Rs 11,43,760) |
| The Seller AI told a low-risk customer "per our guidelines for medium-risk customers we need a 15% advance" (real run, cloud model; the offer itself was allowed) | `SellerAgent.wrong_facts`: a message that names a risk level must name the customer's real one, or it is sent back |
| The model writes U+2011 (non-breaking hyphen) and U+202F (narrow no-break space); exact-text checks did not read through them, so the check above missed the very message it was written for | The gate (`agents.plain_text`) and, separately, the leak judge of `security_tests.py` read a normalised copy of each message and catch digits split by spaces or dots. Of the 1,826 model messages kept in `runs/`, none writes a number or a cost phrase with such characters, so no reported leak count changes; the Step 14 negotiation runs kept counts only, not messages |

949 automated tests pass after these fixes.

## After the mentor review: human-like negotiation and a new website (8 to 23 November 2026)

On 8 November 2026 the mentor liked the idea but not the result: the website looked plain, its features came in a confusing order, and the negotiation felt like an AI. The mentor asked for emotions, bargaining like people, one or two more rounds when a deal is close, and free wording. Built on 10 and 11 November (commits e476871, 0ab4297, fb171fd, c6b591f, e952ba0; a language-switch fix e103b13 on 22 November). In the report as Section 7 part H and Table 13.

| What | Where | Evidence |
|---|---|---|
| Human-like strategy: how much to give depends on the rounds left (Faratin, Sierra and Jennings 1998; the default "balanced" style gives more early and less later and keeps 5% of the room until the last round), less when the other side gave little, trade-offs over discount, advance, payment days and free extras (2002), at most one step per term per round, seven moods, up to two extra rounds when both sides are close and still moving | `strategy.py` | `tests/test_strategy.py` |
| Meera (seller) and Rohan (buyer): the model picks one of three packages worth about the same and writes the message; the gate checks that its numbers match the package, leaks and tells such as "within our budget", the risk level, 6-word self-repeats and stock phrases; a failed message becomes a plain one in the strategy's mood | `humanlike.py` | `tests/test_humanlike.py` |
| New website: React 18, Vite, Tailwind CSS, Framer Motion and Recharts on a FastAPI API; menu in deal order (1 Prepare, 2 Negotiate, 3 Approve, 4 Close and track) and a four-step deal page; the Streamlit app stays as a backup | `api.py`, `web/`, `serve_web.py`, `build_web.py` | `tests/test_api.py`; every page checked in a real browser for the four roles (11 November) |
| Demo mode: earlier replies reused for an identical prompt, one rewrite instead of two, the local model when Groq's limit is spent or Groq cannot be reached within 25 seconds, today's Groq tokens in the top bar | `llm.py`, `serve_web.py` | `tests/test_llm_limits.py`; measured on 11 November (below) |
| Same prompt on every run: equal search scores are broken in a fixed order (ChromaDB returned ties in a different order per process) | `rag.py`, `memory.py` | `eval_rag.py` and `eval_memory.py` give exactly the 27 October numbers |
| Classmate survey: five statements rated 1 to 5, what felt most human, an optional comment, no names; results and a CSV in the app | `survey.py` | `tests/test_survey.py`; 0 answers on 22 November |
| Clearing test deals before a demonstration | `clear_test_deals.py` | `tests/test_clear_test_deals.py` |

**The human-like negotiators on the 50 deals of Step 14** (seed 1400; `python eval_negotiations.py --mode human --provider ollama`, `--mode brain`, `--mode cross_seller`, `--mode cross_buyer`, then `--summary`; evidence `runs/step14_neg_human_ollama.jsonl`, `step14_neg_brain_none.jsonl`, `step14_neg_cross_seller_none.jsonl`, `step14_neg_cross_buyer_none.jsonl`, `step14_neg_fixed_none_terms.jsonl`):

| Negotiators | Closed (30 could close) | Rule violations | Leaked messages | Average margin, closed deals | Rounds a deal | Deals with an extra round | Buyer's saving |
|---|---|---|---|---|---|---|---|
| Human-like on both sides, words by the local model (`qwen2.5:7b-instruct`) | 29 (96.7%) | 0 | 0 | 12.79% | 4.68 | 17 | 2.43% |
| Human-like strategy alone, plain messages | 29 (96.7%) | 0 | 0 | 12.79% | 4.68 | 17 | 2.43% |
| Human-like seller, fixed-rule buyer | 30 (100%) | 0 | 0 | 15.46% | 3.82 | (not allowed) | 0.38% |
| Fixed-rule seller, human-like buyer | 26 (86.7%) | 0 | 0 | 10.54% | 3.44 | (not allowed) | 5.65% |
| Fixed rules on both sides | 29 (96.7%) | 0 | 0 | 15.33% | 2.42 | (not allowed) | 0.52% |

- The numbers come from code, so the model changes the words and not the outcome. With the local model 262 of the 453 messages (58%) were the plain fallback, and the run used 1,655,121 tokens (about 33,100 a deal). Moods over the 453 messages: 55% neutral, 14% pleased, 12% hopeful, 6% worried, 6% relieved, 6% impatient, 1% frustrated; every deal had a mood other than neutral. On 11 November the repeat check was changed to ignore restated terms and a refused message now hears every earlier reason; the fallback rate has not been measured again since.
- Demo mode, measured on 11 November: a new deal took 13 model calls and 19,260 Groq tokens; the same deal again 0 calls and 0 tokens; with Groq unreachable the local model answered in 11.8 seconds (loading the model), then 2.7 seconds. The live deals are kept in `runs/live_deals_20261111.json` (505 live on Groq, 508 in demo mode, 509 replayed).
- Not measured: whether people find the negotiation human. The survey is live and has no answers yet.

1,003 automated tests pass (22 November 2026, 4 minutes 42 seconds).

## After the guide's review: more people, the paperwork, real documents and the internet (3 December 2026)

The guide asked for every feature to be working, a demonstration of the two companies on two devices from start to end, real contracts and real policies, company documents in a real company's format, more of the positions a real deal goes through, and the website on the internet at no cost. In the final report (13 December) and the Review-3 slides (14 December).

| What | Where | Evidence |
|---|---|---|
| Twelve roles, six in each company (Credit Controller, Legal Manager, Director, Accounts Receivable; Requester, Purchase Manager, Stores, Accounts Payable added); an older database is widened in place | `auth.py`, `db.py` | `tests/test_auth.py`, `tests/test_db_migration.py` |
| Delegation of authority: sign-offs by value and risk after a deal is agreed (DOA-S1 to S4, DOA-B0 to B2), in order, one refusal ends the deal | `authority.py`, `session.py` | `tests/test_authority.py`, `tests/test_workflow.py` |
| Purchase requisitions, approved by delegated power before Procurement may ask a vendor | `requisitions.py` | `tests/test_requisitions.py` |
| Order to payment: purchase order and sales order, GST tax invoice, goods received note, three-way match and payment, payment received; document numbers; the purchase order and the tax invoice as PDFs | `session.py`, `api.py`, `pdfs.py`, `company.py` | `tests/test_api_workflow.py` (a requisition to a paid deal through the API) |
| Two devices: a buyer's and a seller's browser session, each logged in as its own company's people, from requisition to payment received | `serve_web.py` | 3 December: the seller's open page showed each new message without a reload within 2.6 to 5.8 seconds; deal 501 (13 messages) reached "paid" with PO, SO, GRN, INV, PAY and RCPT numbers |
| The contract checker on 510 real contracts (CUAD v1), three of them as Contract check samples | `eval_cuad.py`, `contracts.py` | `runs/cuad_eval_20261203_*.json` (table in the README); the made-up contracts' results did not change |
| Company documents in a corporate format, read from the project's own files; the real MSMED Act 2006 and the Manual for Procurement of Goods 2024, with how the policies follow them | `make_company_docs.py` | the folder `DealBridge Company Documents`; the terms of sale pass the contract checker with no finding, the vendor's draft has 11 |
| The website on the internet, free (Hugging Face Spaces, Docker) | `deploy_hf.py`, `deploy/huggingface/` | the image built and run with Docker on this laptop (below) |

**The image for the internet, tried on this laptop (3 December).** Built from the files `python deploy_hf.py --folder space_build` writes (python:3.12-slim; 37 minutes the first time on this connection, nearly all of it downloading packages, then about 4 minutes once they were cached) and run with no Groq key. The login cookie came back marked `SameSite=None; Secure; Partitioned` and the browser kept it. The recorded demo deal (Deccan Tech, 20 Office printers, from an approved requisition) replayed in 14 seconds, 13 messages, with 17 replies reused and no model call; the Director and the Purchase Manager signed, the four order steps gave GRN, INV, PAY and RCPT numbers, and all four PDFs opened. On Linux the OCR read two scanned quotations (2.7 and 1.8 seconds), the cash-flow forecast and the unusual-deal check ran, and the contract checker found 11 risks in the vendor's draft and 9 in a real SEC contract. Not yet done: the upload itself, which needs the team's own Hugging Face account. **On 17 December** Hugging Face was found to ask for its paid plan (PRO) before a new Docker Space can be made, so the plan moved to Azure for Students (see the 14 to 19 December section).

## The Quotations page reads exactly the quotations chosen (5 December 2026)

The team asked that the Quotations page read exactly the quotations a person picks, never another one, and read them without mistakes. Every way of choosing was tried; the faults found are below, each fixed and tested. In the final report (13 December) and the Review-3 slides (14 December).

| What was wrong | Now | Where | Evidence |
|---|---|---|---|
| Two uploads with the same name (two vendors' files are often both called Quotation.pdf): only the second was read and shown | Both are read; the second is called "Quotation (2).pdf" in the list and in the results. The same in the Streamlit backup | `api.py`, `quotes.unique_name`, `app.py` | `tests/test_api_quotes.py`, `tests/test_app_tools.py` |
| A file uploaded under a sample's name (quote_300.pdf) was swapped for the sample, and the sample was read | Each upload is read as itself | `api.py`, `app.py` | the same |
| A sample name the server does not have was skipped without a word | Refused with a message, as are a sample chosen twice and a choice that did not arrive in the order it was made (8 cases) | `api.py` | `tests/test_api_quotes.py` |
| The results stayed on the page when the list changed, and a slow answer could replace a newer one | Any change to the list takes the results away; an answer is shown only if it is for the list as it stands; the list is locked while reading | `web/src/pages/Quotes.jsx` | browser check (below) |
| It was not clear which samples were chosen, in what order, or which result came from which file | One numbered list, "Chosen for reading", of uploads and samples in the order chosen, each with "open" and "remove". Every result, comparison row and warning carries the same number and file name, and "open" on a result opens the very file that was read (`/api/quotes/samples/{name}` for a sample) | `Quotes.jsx`, `api.py` | browser check; `tests/test_api_quotes.py` |
| A quotation downloaded from a deal (DealBridge's own PDF) was read wrongly. With deal 501's terms (20 printers, Rs 3,16,800) the total cost came out as Rs 5,67,706: "Balance, due 45 days after delivery" was taken for a second product. With Rs 25,000 of installation (Rs 5,80,000) it came out as Rs 11,60,000: the balance was taken for a hidden delivery fee. "From:" was kept in the vendor's name | Lines that split the payment ("Advance (10% of the goods)", "Balance, due 45 days after delivery") are neither items nor fees, and "From:" is dropped. Exact on five sets of terms. A line is taken for a payment line only if it also talks about paying (a percentage, "due", "payable", "with the order", a number of days and the like): the first version of this rule skipped every line starting with "Advance" or "Balance", and a test quotation with an "Advance replacement warranty" and a "Balance board" came out with no items and a total of Rs 0. A re-check early on 6 December found it, and the rule was tightened; that quotation now reads exactly (Rs 20,000) | `quotes.py` | `tests/test_quotes.py` |
| Item names: a serial number joined to the name by OCR ("1 Wi-Fi 6 access point"), "Supply of" kept at the front | The item names of all 25 samples match their answer keys | `quotes.py` | `tests/test_quotes.py` (every sample, by name and by figure) |
| Scans: a line RapidOCR was less than 50% sure of was left out without a word, and a clear line could come out as nonsense because the recogniser also saw slivers of the lines above and below ("Deli s e es e r e rt0." for "Delivery and freight are charged separately at Rs 4,100.") | A line read with less than 90% confidence is read again on its own (cut out, straightened, and also at twice the size) and the surer reading is kept; a line still under 80% is shown on the result: "Check this line on the quotation itself" | `ocr.py` | `tests/test_quotes.py`; the results below |
| On a result, the hidden fees (+Rs 32,450 on the demo quotation) did not match the hidden fee lines (Rs 27,500), because GST is added to them; a monthly fee showed only as "recurring" | "with 18% GST" under the hidden fees, "Support (each month)", and "GST 18% added · fees charged each period counted for 2 years" | `Quotes.jsx`, `api.py` | `tests/test_api_quotes.py`; browser check |
| A phone photo stored on its side (phones keep a portrait photo that way, with a note in the file saying how to turn it, which a browser obeys) was read sideways: 6 lines of nonsense and a total of Rs 0. A PNG with a see-through background turned black and nothing at all was read | The picture is turned as its note says and put on white paper before it is read: both read exactly | `ocr.py` (`upright`) | `tests/test_quotes.py`; browser check |
| In a numbered list of terms OCR dropped the space in "1. 100% advance payment is required before dispatch.", and the reader took a 1.1% advance (seed 300's clean scan) | The space is put back only when the line sits in such a list: the numbered line just before it carries the previous number, or the one just after it the next. "12.5% advance" on its own, or "2.5% advance" above a numbered list of terms, stays as written. (The first version of this rule looked for the list's numbers anywhere on the page and read that 2.5% line as 5%; a re-check early on 6 December found it, and it was tightened) | `quotes.py` | `tests/test_quotes.py`; every field of every clean scan below is now right |
| A file name with quote marks came back with %22 in it (how a browser sends a quote mark) | Shown as chosen. The page also checks every answer against its list, by the samples' names and the uploads' sizes, and shows nothing that does not match | `api.py`, `Quotes.jsx` | `tests/test_api_quotes.py`; browser check (a name in Kannada with quote marks) |
| On a screen about 1024 pixels wide (a projector at 1024 × 768, or a small laptop) the results column was wider than the room beside the list, so its right side was cut off (139 pixels in the app's browser pane). In that narrow column the comparison squeezed a vendor's name to a letter or two, and a result's file name disappeared behind its reading badge. The cut-off was already there before 5 December; it was found on 6 December when the page was shown in the app's browser pane | The results take the room there is. In a narrow column the amount moves under the vendor's name, the file name goes on the line under the bar, and a result's reading badge moves down, so every file name and vendor shows in full | `Quotes.jsx` | browser check at 1280, 1024, 768 and 390 pixels wide |

**The old reader and the new one on the same pictures** (`python eval_quotes.py design --seeds=<seeds> --layouts=table,letter,proforma,plain,ledger --levels=clean,phone,poor`, with the code as committed before 5 December and with the code now; evidence in `runs/recheck_20261205/`). The new reading was worked out on lines misread in the reporting runs' quotes, so those seeds are no longer unseen. **Seeds 600 to 614 had never been made before and are the fair test.** Exact total cost, of 15 quotes each:

| Quotes | Clean scan | Phone photo | Poor picture (stress test) |
|---|---|---|---|
| Seeds 600 to 614 (never used before) | 14 → 15 | 14 → 15 | 7 → 8 |
| Seeds 340 to 354 (run 3) | 12 → 15 | 13 → 15 | 4 → 6 |
| Seeds 300 to 314 (the quotes the samples come from) | 14 → 15 | 14 → 15 | 10 → 10 |
| Seeds 320 to 334 | 14 → 15 | 13 → 14 | 6 → 7 |
| All 60 | 54 → 60 | 54 → 59 | 27 → 31 |

- **Fields right** on clean scans: 100% in all four sets (before: 93.4% to 99.0%). On phone photos: 100% in three sets and 99.0% in seeds 320 to 334, where one photo still has a price misread (seed 328). On run 3's quotes the fees found went from 32 to 36 of 36 (clean) and from 33 to 36 (phone).
- **Poor pictures** stay a stress test: fields right 61.8% to 83.4% before, 64.9% to 84.9% after; fees reported that are not in the quote went from 19 to 17 over the four sets.
- **No quote went from exact to wrong** in any set.
- **Speed**, the old and the new code run back to back with nothing else running: clean scans 2.02 to 2.08 seconds a quote before and 2.11 to 2.14 after (3 to 6% more), phone photos 2.15 to 2.29 and 2.27 to 2.33 (2 to 6%), poor pictures 2.00 to 2.09 and 2.21 to 2.62 (10 to 30%: more of their lines are unsure).
- The fair test gains less (one quote on clean scans and one on photos) than run 3 (three and two), because run 3's misses were what the change was built on. Before the change the reader was already exact on 14 of 15 of the new quotes.
- **Measured again on the final code** (6 December, after the payment-line and list-number rules were tightened): all 60 quotes give exactly the numbers above at all three levels. On the very same OCR lines, no quote is read differently by the final rules than by their first versions (`runs/recheck_20261205/payment_rule_check.py` and `.txt`).
- The Step 9 tables above stay as they were measured then. Runs 1 and 2 used earlier versions of the reader; the "before" here is the final Step 9 reader.

**Checked in a browser on 5 December, and again on the final code on 8 December** (headless Microsoft Edge, on a copy of the database; 31 checks, all passed; the results and pictures are in `runs/recheck_20261205/browser/`): samples picked in an order stay in that order, each chip showing its number; taking one out renumbers the rest; two uploads called Quotation.pdf are listed and read as Quotation.pdf and Quotation (2).pdf (Hoysala and Cauvery); four quotations come back in the order of the list, every result and comparison row with its number, and each result's "open" fetches a file of exactly the size chosen; the hidden fees say "with 18% GST" and a monthly fee "each month"; the comparison bars reach their full length; changing the list takes the results away; the demo pair's warning names "1. Hoysala Tech Supplies", "2. Cauvery Business Systems" and the Rs 2,856; while a photo is being read, a click on another sample does not change the list, then or after the reading (the 5 December version of this check clicked the top bar's "Demo mode" badge instead of a sample, so it tried nothing; corrected on 8 December, when a click on sample 305 during the reading changed nothing); a sideways phone photo, a see-through PNG and a file named in Kannada with quote marks are each read as the quotation chosen; at 1280, 1024, 768 and 390 pixels wide, three quotations are read with nothing cut off, and every result and comparison row shows its file name and vendor in full; the page's own content fits a 390-pixel phone screen; and the browser console shows no error apart from the login page's own "who is logged in?" check before logging in.

**Found on the way and not part of this change:** on a 390-pixel phone screen the top bar every page shares ("Demo mode" and the language switch) is 448 pixels wide, so on a phone every page moves sideways a little. **Fixed on 9 December** (`Shell.jsx`, `Home.jsx`, `Deals.jsx`): on a phone the top bar shows the logo's mark without the name (the name comes back from 640 pixels), drops the language icon beside the switch and uses less padding; the "Demo mode" box opens across the screen instead of 26 pixels past its left edge; and the two rows of buttons that were wider than a phone (the procurement officer's "Read quotations" and "New purchase request" on Today, the search box and "New purchase request" on Deals) wrap onto a second line. Checked in headless Microsoft Edge on a copy of the database (`runs/phone_check_20261209/`): every page each of the 12 demo users can open, one of their deals, the four public pages and the "Demo mode" box, at 390 and 360 pixels wide, 196 page views. Before: every page 448 or 449 pixels wide. After: none wider than the screen and nothing cut off (a won deal's confetti flies past the edge for 1.9 seconds and is clipped on purpose). The 31-check browser check above still passes, 31 of 31, on the new build (its "ignore the login page's 401" rule had the test server's address written in; it now uses the address it is given).

**1,115 automated tests pass** (`pytest`, 6 December 2026, on the final Python code; 10 minutes 45 seconds, slower than usual because a measurement ran alongside). After that run only the page's layout changed (besides these notes), and the browser check above covers it.

## The real product, the final report and the last checks (9 to 14 December 2026)

On 9 December the team asked for DealBridge to be a real product for the final review rather than a demonstration. The two fictional companies (Sahyadri Systems, the seller, and Deccan Tech, the buyer) and the 500 past deals stay, and now each company can change its own people, rules and lists.

| What | Where | Evidence | Status |
|---|---|---|---|
| Admin area for each company (the Director for the seller, the Finance Head for the buyer): people (add, switch off, temporary passwords that must be changed at the first login), the company details printed on its documents, the rules and sign-off amounts in force, and the product, customer and vendor lists, with Excel import (checked first, then all or nothing) and export | `company_settings.py`, `catalog.py`, `sheets.py`, `api.py` (`/api/admin/...`), `web/src/pages/Admin.jsx`, `Account.jsx` | `tests/test_admin.py`; browser check 55 of 55 (`runs/realcheck_20261209/admin_check.py`) | Done |
| The real system is the default: everyone logs in with a password and every AI reply is written fresh; the local model speaks only when Groq's free limit is spent or Groq cannot be reached. Practice mode (`python serve_web.py --demo`) keeps the one-click logins and the reused replies, for rehearsing | `serve_web.py`, `web/src/pages/Login.jsx` | browser login check 9 of 9 (`runs/realcheck_20261209/login_check.py`) | Done |
| Login: five wrong passwords within five minutes lock the username for a minute; the password box empties after a wrong try; Caps Lock and Num Lock are warned about | `auth.py`, `Login.jsx` | the same | Done |
| The twelve starting accounts keep their role usernames (`sales`, `salesmgr`, `credit`, `legal`, `director`, `receivables`; `requester`, `procure`, `purchasemgr`, `finance`, `stores`, `payables`) with simple passwords the team chose, written only to `demo_users.txt` (git-ignored, never shown). A new database, such as an online copy, starts with random passwords | `reset_demo_passwords.py`, `auth.py` | all twelve log in on the real database (9 December) | Done |
| Open tabs follow a login, logout or account switch made in another tab, so a tab never acts as the wrong person; a page outside a person's role opens Today | `web/src/auth.jsx`, `lib.js`, `App.jsx` | browser check 15 of 15 (`runs/realcheck_20261211/tabs_check.py`) | Done |
| After agreement the deal chat records each sign-off and order step as a sentence ("The Legal Manager signed off the deal.") instead of an event code | `web/src/components/chat.jsx` | found by the end-to-end check (below); the report's Figure 5.7 | Done |
| Phone layout: when a requisition was waiting, the Purchase Manager's Today page was 33 pixels wider than a 360-pixel phone. The two-column page grids (Today, Admin, Prepare, Landing, Login) now shrink to the screen | `Home.jsx`, `Admin.jsx`, `deal/Prepare.jsx`, `Landing.jsx`, `Login.jsx` | phone check: 200 page views at 390 and 360 pixels, no problem (14 December) | Done |
| The old Streamlit app follows the rules, sign-off amounts and letterhead saved on the Admin page, as the website does | `app.py` | `tests/test_app_settings.py` | Done |
| The real database is ready for the review: test deal 501 and the two test requisitions removed, and Deccan Tech (Mysuru) chosen as the buying company, with its line in the audit log | `clear_test_deals.py`, `runs/backup_20261214/` (the copy from just before) | 500 deals, no negotiation or requisition; the real website names Sahyadri Systems and Deccan Tech | Done |
| The final report in the college's VVCE template: cover, certificate, contents, abstract, lists of figures and tables, five chapters, the conclusion and the references (these two without chapter numbers, and the Guide's signature left of the HOD's, as the guide asked on 22 December), 23 figures, 14 tables, 21 references | `DealBridge FINAL DOCUMENTS`; generator in `runs/report_20261213/kit` | 48 pages; every number checked against this file | Done |

**End-to-end check, 13 December** (`runs/realcheck_20261213/flow_check.py`, headless Microsoft Edge, live model, on a copy of the database): a requisition for 27 laptops was approved by the Purchase Manager and the Finance Head and a second one was rejected; Meera and Rohan agreed deal 502 in six turns (16 seconds); every sign-off and order step was done by its own role, and all seven PDFs opened with the right figures. In a second deal a person on the buyer's side asked for a much larger discount and the talks ended after four turns, without an agreement and without a rule broken. 18 of 18 checks passed.

**Checks on the final code, 14 December** (commit 449c5e8; `runs/recheck_20261213/full_run_20261214.txt`): **1,132 automated tests pass**; browser checks on copies of the database: administration 55 of 55, login 9 of 9, open tabs 15 of 15, Quotations page 31 of 31, phone layout 200 page views with no problem.

## Ten companies, the request handshake, GitHub and the cloud (14 to 21 December 2026)

After the Review-3 documents (14 December) the team asked for the companies to log in as companies, for more companies on each side, and for each purchase request to be accepted by both sides before the AIs talk. The guide asked for the website to run on a free cloud server. All of it is in the report, the slides, the guide and the tour of 19 December.

| What | Where | Evidence | Status |
|---|---|---|---|
| Company logins: one login for a buying company and one for a selling company, with a "Working as" switch between the company's six roles; the people's own logins still work | `auth.py`, `api.py`, `web/src/pages/Login.jsx`, `Shell.jsx` | `tests/test_company_logins.py`; commit 5062950 (14 December) | Done |
| Ten companies: five buying (Deccan Tech, Bharat Systems, Ganga Tech, Mysore Distributors, Vijaya Infotech) and five selling (Sahyadri Systems, Hoysala Computers, Konkan Networks, Malabar Digital, Chalukya Business Systems). Each has its own login and sees only its own requests, deals and documents; the login page asks for the side, then the company | `auth.py`, `company.py`, `db.py` (the `sellers` table), `api.py` | `tests/test_company_logins.py`, `tests/test_selling_companies.py`; browser check in Microsoft Edge, 27 of 27 (16 December); commits 0cf8cfd and 2f7c2e7 | Done |
| Request handshake: the seller accepts each purchase request, then the buyer confirms it, before the AIs talk; either side may decline | `session.py`, `api.py` (`DEALBRIDGE_HANDSHAKE=1`, set by `serve_web.py`) | `tests/test_handshake.py`; deals 502 and 503 on 16 December (request, acceptance, confirmation, talk, sign-offs, orders) | Done |
| The real database for the review: 22 logins (12 people's role accounts and 10 company logins) with simple passwords the team chose; the test deals 501 to 503 cleared on 19 December | `reset_demo_passwords.py`, `clear_test_deals.py` | 500 deals and no negotiation, message or requisition; copies from just before in `runs/backup_20261216_five_sellers/` and `runs/backup_20261219_before_clear/` | Done |
| A server image for any cloud that runs Docker: every package pinned to the version tested on the laptop (a fresh build had picked up tokenizers 1.0, which broke the neural rule search), and no local-model fallback on a server | `deploy/huggingface/Dockerfile`, `constraints.txt`, `deploy_hf.py` | checked on this laptop, 15 of 15 (below) | Done |
| Three Groq models in turn on the website: when one has used up its own daily limit (100 requests), the next one answers; after all three, the local model on the laptop, or plain sentences on a server. In practice mode the top bar counts today's requests against 300 | `llm.py` (`GROQ_MORE_MODELS`), `serve_web.py`, `Shell.jsx` | `tests/test_llm_limits.py` (41 tests, 9 of them new); all three models answered in JSON mode on 19 December | Done |
| Gemini's default model: Google shut `gemini-2.0-flash` down on 1 June 2026, so the default is now `gemini-3.5-flash-lite`, a model of Google's free tier | `llm.py`, `.env.example` | not run against Google: the team has no Gemini key | Done, not tried with Google |
| The project on GitHub, public: https://github.com/ChiragM29/DealBridge_Mini-Project (the code, tests, data and the final report in `docs/report/`; never the keys, the passwords or the database) | `.gitignore` | pushed on 19 December (commit 2f7c2e7, 283 files) and again on 21 December (commit 7779165: the work of 19 December and the Azure files); the file list on GitHub matches the laptop's | Done |
| Azure for Students (Azure Container Apps): one script builds the image, makes the registry and the app (1 vCPU, 2 GB, no copy while nobody visits and at most one, HTTPS), uploads it and prints the address; a second script takes the Groq key as a hidden secret; on a slow connection `-DirectUpload` sends the image from Windows (`push_image.py`) | `deploy/azure/` | live since 21 December, in Japan East since 23 December, at https://dealbridge.purpleground-6fa3112e.japaneast.azurecontainerapps.io; 21 of 21 checks through the real pages (below) | Done |
| The sheet for the Hindi and Kannada readers (A6) | `make_a6_sheet.py`, `docs/a6_reader_check/` | `tests/test_a6_sheet.py` | Done (the reading itself is not) |

**The server image, checked on this laptop** (18 December, image `dealbridge-azure:2`, no AI key, headless Microsoft Edge): 15 of 15 checks passed. Every company and person logs in with the image's own random password; the private files (`demo_users.txt`, the database, `.env`) are not served; the login cookie is Secure and HttpOnly; the dashboard opens for the Sales Manager; ten quotations are read by OCR in 7 seconds; the contract check finds 7 risks in a sample; a deal is agreed in 5 rounds in 14 seconds with no key (plain sentences); the PDFs open; the models answer; no page shows an error; memory peaked at 926 MB, under the 2 GB planned. **Built again with the final code and checked again on 19 December** (image `dealbridge-azure:20261219-2059`; `runs/report_20261219/image_check_19dec.txt`): 15 of 15. Downloading the packages took three tries (the first timed out, the second stopped on a version conflict over `xxhash`, the third worked), so the Dockerfile now tries up to five times. The deal took 16 seconds. Memory peaked at 1,415 MB as Docker counts it, cached files included (after the check, about 790 MB of the container's memory was cached files and 480 MB the program itself); still under the 2 GB planned.

**1,165 automated tests pass** (`pytest`, 19 December 2026, 11 minutes 47 seconds; `runs/pytest_20261219.log`).

**Browser checks again, 19 December** (copies of the database, headless Microsoft Edge; `runs/recheck_20261219/`): administration 55 of 55, login 9 of 9, open tabs 15 of 15 (on a copy with one finished deal, because the cleared database has none), Quotations page 31 of 31, and every page of every role on a phone at 390 and 360 pixels, 176 page views with no problem (200 on 14 December, when the test deals were still there). **Found and fixed on the way:** on a phone, the Admin page's People list pushed each person's buttons out of view once the company logins added a wide badge (14 December); the badge is now shorter on a phone and the buttons stay in view (`web/src/pages/Admin.jsx`). Two administration checks were written before the company logins and the five sellers; their copy in `runs/recheck_20261219/` now expects the company login in People and the list of sellers on the request form.

**On the internet, 21 December 2026.** The website runs on Azure Container Apps under Azure for Students, at https://dealbridge.purpleground-6fa3112e.japaneast.azurecontainerapps.io. The student plan allows five regions (Korea Central, India South Central, Austria East, East Asia and Japan East); India South Central has no Container Apps. The app first ran in East Asia (Hong Kong), but Groq refuses requests from there (HTTP 403, PermissionDeniedError, found on 22 December once the key was added), so on 23 December the app and its environment were made again in Japan East (Tokyo) from the same image; the registry stayed in East Asia. It has 1 vCPU and 2 GB, at most one copy (logins are kept in the server's memory) and none while nobody visits, so the first visit after a quiet spell wakes it in about a minute. Every restart starts again from the image's clean data, so deals made online are not kept, and the online copy has its own random passwords for the 22 logins (`runs/azure_logins.txt`, never shared openly). The image is `dealbridge-azure:20261221-2223`, built from the final code (the image of 19 December was made before the Admin phone fix).

- **Checked from the laptop through the real pages** (`runs/deploy_20261221/check_online.py`, headless Microsoft Edge, two separate browsers): 21 of 21. The site woke in 66 seconds; plain http is moved to https; the private files are not served; Ganga Tech (buying) and Hoysala Computers (selling) logged in, the seller accepted the request and the buyer confirmed it, and the AIs agreed in 5 rounds in 24 seconds with no AI key; ten quotations were read by OCR in 22 seconds; the contract check found 7 risks; the quotation PDF and the models answered; the login page fits a phone; no page showed an error. The app was restarted afterwards so that it starts from clean data.
- **What went wrong on the way, and the fixes.** Docker's own upload, which goes through Docker's virtual machine, managed 0.09 MB/s on the team's Wi-Fi and timed out, while Windows itself sent about 0.5 MB/s to the registry. `deploy_azure.ps1 -DirectUpload` now exports the image (about 600 MB, compressed) and `push_image.py` sends it in 8 MB pieces, each on a new connection with a time limit, because a long-lived connection slowed to a trickle (615 MB in 17 minutes). Azure for Students does not allow building the image in the cloud (`az acr build` answers TasksOperationsNotAllowed). The Azure CLI now makes "Express" environments unless told otherwise, and there the app may not read the registry with its own identity, so the script asks for a standard environment (WorkloadProfiles, the free Consumption plan) and no registry password is stored. The subscription sits in a second directory of the owner's account, so the sign-in names it. On 22 December the directory's security defaults refused the phone-code sign-in (AADSTS530035), so the owner signs in with a Windows sign-in window instead (`az login --tenant <Directory ID>`).
- **AI models online.** The Groq key is a hidden secret of the app (`deploy/azure/set_groq_key.ps1`). In East Asia every model call was refused, so the deal of 21 December was made in plain sentences. **Checked again in Japan East, 23 December:** 21 of 21, and this time the deal's eight offer messages were written by the Groq models (15 model calls, none in plain sentences; the closing acceptance is a fixed sentence); every number still comes from code, and when Groq's free daily limits run out the agents go on in plain sentences.

**Still needs people:** fluent readers for the Hindi and Kannada sheet (A6); answers to the classmate survey (none yet).

## Numbers the report and slides promise

3 negotiation modes · 12 user roles (six in each company) · 10 companies (five buying, five selling) and 22 logins · 2 regional languages (Kannada, Hindi) · 30, 60 and 90-day forecasts ·
3 trained ML models (B1, B2, B3) plus anomaly detection · up to 5 negotiation rounds (plus up to 2 extra for the human-like negotiators) · 3 vendors in B4 ·
50 customers and 500 simulated past deals (done) · 50 test negotiations · 30 or more attacks · 15 test quotes ·
10 sample contracts · 16-week plan.

## Data used

- **Real data:** the German Credit dataset (E3, B1 benchmark); since December, 510 real contracts filed with the US SEC (CUAD v1, CC BY 4.0) for the contract checker, and two official Government of India documents (the MSMED Act 2006 and the Manual for Procurement of Goods 2024) that the company documents cite.
- **Simulated data:** customers, deals, payment history, vendors (`data/vendors.csv`) and past negotiations (`memory.py`), generated with known hidden rules (B2, B3, B4, B7, B8 and the negotiation experiments). Real company deal data is confidential. Results on simulated data compare methods; they do not claim real-world accuracy.
