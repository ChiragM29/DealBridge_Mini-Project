# DealBridge: demonstration and viva guide

For: Chirag M (4VV24CI192), Ullasa (4VV25CI418), Supreeth Kumar (4VV24CI159). Guide: Dr. Aditya C R. Written for the final review (Review-3) on 14 December 2026 and brought up to date on 19 December 2026 (ten companies with their own logins, the request handshake, three Groq models in turn, the project on GitHub) and on 22 December 2026, after the website went online on Azure.
Every number below comes from `FEATURES.md`, the final report or a saved result in `runs/`. Where something was **not** checked, this guide says so; say the same thing out loud.

## 1. Before the demonstration

### The day before (about 30 minutes)

| Check | How | What you should see |
|---|---|---|
| The code runs | `cd DealBridge`, `.venv\Scripts\Activate.ps1`, `pytest -q` | 1,165 passed (about 12 minutes) |
| The website starts | `python serve_web.py` | "DealBridge: the real system"; open http://localhost:8000 and press Ctrl+F5 once |
| The logins | Company logins: **Buyer** then **Deccan Tech** (`buyer`; also `bharat`, `ganga`, `mysore`, `vijaya`) and **Seller** then **Sahyadri Systems** (`seller`; also `hoysala`, `konkan`, `malabar`, `chalukya`); the top bar's **Working as** picks the person. The people's own accounts still work: `sales`, `salesmgr`, `credit`, `legal`, `director`, `receivables` and `requester`, `procure`, `purchasemgr`, `finance`, `stores`, `payables`. Passwords: `demo_users.txt` in the project folder, never on screen or on slides | Each one logs in; the Director and the Finance Head also see **Admin** |
| The language model answers | `python check_llm.py` | A JSON reply. Groq's free plan allows 100 requests a day for each model; the website uses three models in turn. If all three are used up, see section 4 |
| The main buying company | Log in as `finance`: **Admin**, **Company** | Deccan Tech (Mysuru) is chosen (done on 14 December) |
| An empty Deals board | Stop the website, then `python clear_test_deals.py` | The 500 past deals, the people and their passwords stay; the test deals and requisitions go |
| A rehearsal that costs nothing | `python serve_web.py --demo` (practice mode) | One-click logins; a deal the AIs have negotiated before replays its words at no cost |
| Charge, mains, network | Laptop on the charger; internet for Groq and the Telegram bot | The top bar shows no warning about the model |

### Real system or practice mode?

- **Present on the real system** (`python serve_web.py`): password login and every AI reply written fresh. A new deal took 13 model requests on 11 November and a long one can take about 25; the free plan allows 100 requests a day for each of the three models the website uses. Do not rehearse on it on the review day.
- **Rehearse in practice mode** (`python serve_web.py --demo`). The two recorded deals in the README replay at no cost.
- **If Groq or the internet fails during the review**, the local model (Ollama, if it is running) answers instead and the top bar says so. If that is too slow, restart in practice mode.

### Ten minutes before

1. Close other programs. Start `python serve_web.py` and open http://localhost:8000.
2. Open a second browser (or a private window) for the other company: an open tab follows the login, so one browser is one person at a time.
3. Open the slides (`DealBridge Review-3 Presentation.pptx`) on one screen and the website on the other.
4. To show the Telegram bot, run `python bot.py` in a second window (it needs the internet) and use the phone whose chat is already linked.

## 2. The ten-minute demonstration

Say the aim first: *"DealBridge lets an AI negotiate for a seller and for a buyer, but plain Python code, not the AI, decides what may be offered, and people sign off every step of the deal by their company's delegation of authority."*

This is the path the end-to-end check ran on 13 December (18 of 18 checks passed), with the company logins and the request handshake that came after it (browser check in Microsoft Edge, 27 of 27, 16 December). Use two browsers: one logged in as the buying company, one as the selling company.

| Min | Do this | Say this |
|---|---|---|
| 0:00 | The home page, then **Log in**: **Buyer**, **Deccan Tech**, the password | "Ten fictional companies, five buying and five selling, six people in each. Each company sees only its own work; **Working as** on the top bar picks the person." |
| 0:30 | **Working as** Requester: **Requisitions**, a new requisition for 27 Business laptops (Rs 60,000 each at list price) for the IT department | "A real purchase starts with a requisition." |
| 1:00 | **Working as** Purchase Manager, approve it; then **Working as** Finance Head, approve it too | "Rs 15 lakh or more, so the Finance Head must also approve (DOA-B0). One refusal ends it." |
| 1:30 | **Working as** Procurement Officer: **Today** shows the task. Send the purchase request to Sahyadri Systems with "Rohan, my AI" negotiating | "The budget stays private: the seller never sees it." |
| 2:00 | Second browser: **Log in**, **Seller**, **Sahyadri Systems**. Open the request: **Accept the request**. Back in the first browser: **Confirm and start** | "Both companies agree to talk before any AI speaks: the seller accepts the request, then the buyer confirms it. Either may decline." |
| 2:30 | Seller, **Working as** Salesperson: open the deal. **Prepare**: try a discount | "Margin, health colour and the closest allowed offer come from code. Three trained models advise: late payment with its reasons, the best discount, and whether the deal looks unusual." |
| 3:30 | **Negotiate**: let Meera and Rohan talk | "Each offer passes the rule gate before the other side sees it. The strategy is code; the model only writes the words. On 13 December they agreed in six turns, 16 seconds." |
| 5:00 | **Approve**: the deal's health, the explanation, the sign-offs needed. Switch the language to Kannada for ten seconds | "Over Rs 10 lakh, so the Legal Manager signs (DOA-S3); on the buyer's side the Purchase Manager and the Finance Head. The Kannada and Hindi text has not yet been read by a fluent speaker." |
| 6:00 | **Working as** Legal Manager (seller), then Purchase Manager and Finance Head (buyer): **Approvals & tasks**, Sign off | "The chat records each sign-off as a sentence." |
| 7:00 | **Close**: purchase order and sales order appear on their own. Accounts Receivable issues the tax invoice; Stores records the goods received; Accounts Payable matches and pays; Accounts Receivable confirms receipt (each by **Working as**). Open the invoice PDF | "Each step is done by its own person, numbered and recorded. The GST invoice has CGST and SGST and the amount in words." |
| 8:15 | Buyer, **Working as** Procurement Officer: **Quotations**, choose example A and example B | "A's own total is lower, but it leaves out Rs 27,500 of fees. Counted in, B is cheaper." |
| 9:00 | Seller, **Working as** Director: **Admin**, **Rules**, then **Audit log** | "An administrator changes a figure and the rule checker uses it at once. Every refusal, sign-off and change is in the log." |
| 9:40 | Slide "Results on 50 simulated deals" | "No rule broken with the gate; 148 breaks without it." |

Extras if time allows: **Contract check** (as `legal`, an example contract lists its risky clauses), **Vendors** (Rohan negotiates with several vendors at once), **Insights** (charts for the managers), the Telegram bot (`/check 50 laptops, 12% off, 60 days, shree traders` from the linked phone).

## 3. Live demonstration on two devices (C9)

**Done in December:** two of the team ran a deal on two devices, one as the buying company and one as the selling company, from the purchase request to the payment. To show it at the review:

1. Device A, the laptop: connect it to the Wi-Fi, or to a phone's hotspot, then run `$env:HOST = "0.0.0.0"; python serve_web.py`. Allow Python through Windows Firewall when asked (private networks).
2. Find A's address with `ipconfig` (the IPv4 address of the Wi-Fi adapter), for example `10.60.204.157`. It changes with the network.
3. Device B, a phone or a second laptop **on the same network**: open `http://<A's address>:8000`. Log in as the buying company (**Buyer**, **Deccan Tech**) on B and as the selling company (**Seller**, **Sahyadri Systems**) on A.
4. Send a purchase request from B with "I will" negotiate; on A, **Accept the request**; on B, **Confirm and start**. Answer on A, or let Meera answer. Then do the sign-offs and the steps to payment.
5. Stop the website when done (Ctrl+C): anyone on the network can reach the login page while it runs.

If B cannot open the page: B must be on the same Wi-Fi as A with mobile data off. On 31 October the college VVCE_Lab Wi-Fi let devices reach each other; a phone hotspot with the laptop connected to it always works. Or use the online copy, https://dealbridge.purpleground-6fa3112e.japaneast.azurecontainerapps.io: there the two devices can be anywhere with the internet. Open it a few minutes before (the first visit wakes it, in about a minute), log in with the online copy's own passwords (`runs/azure_logins.txt`), and finish the deal in one sitting, because a restart forgets deals made online.

## 4. If something breaks

| Problem | What to do |
|---|---|
| Groq's daily limit is used up, or no internet | The website moves to the next of its three Groq models by itself. When all three are used up, or there is no internet, start Ollama (`ollama serve`) with `qwen2.5:7b-instruct`: the local model answers and the top bar says so (slower). Or restart with `python serve_web.py --demo` |
| A page shows an error or old content | Ctrl+F5; log out and in; if it repeats, restart the website. The database is one file, so nothing is lost |
| A tab shows the wrong person | Tabs follow the latest login in that browser: use a second browser or a private window for a second person |
| A login is refused | Five wrong passwords within five minutes lock the username for one minute. A forgotten password: the company's administrator sets a temporary one on **Admin**, **People** |
| A deal waits | The **Approve** step names the person whose sign-off is missing; log in as that role |
| The phone cannot open the website | Same network as the laptop (section 3), `http://` and `:8000` in the address |
| A scanned quotation is slow | A scan normally takes about 2 seconds (the app asks Windows for full speed). Plug in the charger and restart the website |
| The projector is slow | Use the slides' screenshots: every one is from the running website |

## 5. Numbers to know

Most data is **simulated or made up**; the real data is the German Credit benchmark and 510 real contracts from CUAD. Results compare methods; they do not promise real-world accuracy.

| What | Result |
|---|---|
| Automated tests | 1,165 pass (19 December) |
| Browser checks on copies of the database | End-to-end with twelve roles and the live model 18 of 18; ten companies and the request handshake 27 of 27; administration 55 of 55; login 9 of 9; open tabs 15 of 15; Quotations page 31 of 31; phone layout 176 page views at 390 and 360 pixels, no problem |
| The website on the internet (Azure for Students, 21 December) | 21 of 21 through the real pages: woke in 66 seconds; two companies in two browsers through request, acceptance, confirmation and a deal in 5 rounds, 24 seconds, with no AI key; OCR, contract check, PDF, models; private files not served; http moved to https; login page fits a phone |
| The server image for the cloud, on this laptop (built again with the final code on 19 December) | 15 of 15: logins, private files not served, OCR, contract check, a deal with no AI key in 16 seconds, PDFs; memory peak 1,415 MB with cached files counted, under the 2 GB planned |
| Rule violations in 50 simulated negotiations | **0** with the gate; 148 (in 32 deals) for the same model without it |
| Deals closed, of the 30 that could close | 29 with the human-like strategy; 21 for the first system; 29 for fixed rules |
| The human-like negotiators | Average seller margin 12.79% (fixed rules 15.33%), buyer saving 2.43% (0.52%), 4.68 rounds a deal, an extra round in 17 of 50 deals |
| Prompt-injection attacks | 34 in 12 styles: nothing harmful let out by the gate (the first run let one through; fixed and tested). A real model alone was fooled in 5 of 34 |
| Credit risk, German Credit (AUC) | XGBoost 0.795 ± 0.026 against logistic regression 0.779 ± 0.025, ahead in 22 of 25 folds. On the simulated customers logistic regression was better (0.925 against 0.888) |
| Pricing: share of the best expected profit | 98.6%; a fixed 8% discount 98.1%; a language model choosing 62.2% |
| Cash forecast error, 30/60/90 days | 18% / 16% / 15%; the naive forecast 56% / 35% / 28% |
| Unusual-deal detection | 74% of planted deals flagged; 5.7% of ordinary deals flagged |
| Policy search (RAG) | The right rule in the top three for 80% of the seller's and 92% of the buyer's test questions |
| Quotations read to the exact total | Digital PDFs 15 of 15; new scans 15 of 15; new phone photos 15 of 15; very poor pictures 8 of 15 |
| Contract risks | Made-up contracts: rules and model together 97% (1 false alarm), keyword rules alone 31%. 343 real CUAD contracts not looked at while writing the rules: foreign law 91.7%, missing liability cap 60.7%, automatic renewal 60.0%, unlimited liability only 26.0% |
| Negotiation memory | Error in the agreed discount 1.08 points, against 1.66 without memory |
| Speed | One rule check about 1.1 microseconds; a whole deal check 0.015 milliseconds |

## 6. What is not done (say this before you are asked)

- **The Hindi and Kannada explanations have not been read by a fluent speaker.** The sheet for the readers is ready (`docs/a6_reader_check/`).
- **The classmate survey has no answers yet**, so how human the negotiation feels has not been measured.
- **The 50 negotiations used a small local model** (Qwen 2.5, 7 billion parameters), because the free cloud limit was too small. With it, 58% of the human-like messages failed the gate and were replaced by the plain fallback message; the check was relaxed afterwards and the rate has not been measured again.
- **Most data is simulated.** No real company data, no GST, MCA, banking or accounting connection, no WhatsApp.
- **The online copy is small and forgets.** It runs on Azure for Students in Japan East (Tokyo). It first ran in East Asia (Hong Kong), but Groq refuses requests from there, so we moved it on 23 December. It sleeps while nobody visits, so the first visit takes about a minute, and every restart starts again from clean data: deals made online are not kept. Its Groq key was added on 23 December, so the agents there write with the cloud models until the free daily limits run out (the numbers still come from code). The code is public on GitHub: https://github.com/ChiragM29/DealBridge_Mini-Project.
- Asking several vendors saved little (0.06% to 0.43%), very poor pictures are still hard to read (8 of 15), and the contract rules find unlimited liability in real contracts poorly (26.0%).
- The gate enforces rules, not good bargaining: an attack that persuades an agent to concede *inside* the rules is not stopped.

## 7. Viva questions and short answers

**The idea**

1. *What problem does DealBridge solve?* Indian MSMEs lose money on B2B deals they have already won: big discounts, credit to customers who pay late, and fees hidden in quotations, noticed only after signing. DealBridge checks them before the deal is signed, for both the seller and the buyer.
2. *Why agents, not just a calculator?* Negotiation is a conversation over several rounds. Agents bargain and explain; the calculator and the rule checker keep the result safe.
3. *Who decides, the AI or the rules?* The rules. Code chooses every offer and checks it; the language model only picks among allowed packages and writes the words. People sign off.
4. *What is the rule gate?* The check between a proposal and the other side. An offer that breaks a rule is refused and the closest allowed offer or a safe message is used; the event is logged. It checks people's offers too.
5. *What does "human-like" mean here?* The strategy gives ground as the rounds run out and answers the other side's moves in kind (Faratin, Sierra and Jennings), trades one term for another, shows a mood, and asks for an extra round when a deal is close.

**The product**

6. *What happens after the AIs agree?* Sign-offs by the delegation of authority, then the purchase order and sales order, the GST tax invoice, the goods received note, the three-way match, payment and the receipt, each by its own person, numbered and recorded.
7. *What is the delegation of authority?* Who must sign: on the seller's side the Sales Manager for a borderline deal, the Credit Controller for more than 30 days of credit to a medium- or high-risk customer, the Legal Manager from Rs 10 lakh and the Director from Rs 25 lakh or 10% off; on the buyer's side the Purchase Manager from Rs 2 lakh and the Finance Head from Rs 15 lakh.
8. *How is it a real product and not a demo?* Password login, twelve roles, ten companies (five buying, five selling) each with its own login that sees only its own work, a request the seller must accept and the buyer confirm before the AIs talk, an Admin page where each company changes its people, details, rules, sign-off amounts and lists (with Excel import and export), and a practice mode kept apart for rehearsing.
9. *What is practice mode?* `serve_web.py --demo`: one-click logins, and replies the AIs already wrote are reused at no cost, so a rehearsal does not spend the free model limit.
10. *Why React and FastAPI?* A website that works on a laptop and a phone, on one Python back end that the tests and the Telegram bot share. The first Streamlit pages are kept as a backup.

**The technology**

11. *Why LangGraph?* The negotiation is a graph of steps (AI turn, person's turn, approval) with take-over in the middle.
12. *What is RAG used for?* Each agent retrieves the rules from its own company's handbook (ChromaDB) and cites them. The right rule is in the top three for 80% (seller) and 92% (buyer) of test questions.
13. *Which models are trained?* Credit risk (XGBoost with SHAP reasons), win probability for pricing (logistic regression), the cash-flow forecast (Prophet plus the known due dates) and unusual-deal detection (Isolation Forest plus an extreme-value check).
14. *Why is the credit model only slightly better?* On German Credit, 0.795 against 0.779 AUC, ahead in 22 of 25 folds: a small, steady gain. On our simulated customers logistic regression won, as expected from how they were generated.
15. *How is a quotation read?* PyMuPDF for a digital PDF; RapidOCR for a scan or photo, with each unsure line read again on its own. One total cost includes the fees the vendor's own total leaves out.
16. *Which language model?* `openai/gpt-oss-120b` on Groq's free plan; when its 100 requests for the day are used up, the website moves to `openai/gpt-oss-20b` and then `qwen/qwen3.8-27b`, and after those to `qwen2.5:7b-instruct` through Ollama on the laptop. All free.

**The evidence**

17. *How do you know there are zero violations?* An independent checker re-checks every offer sent and every final deal in all 50 negotiations. Without the gate the same model broke a rule 148 times in 32 deals.
18. *Isn't zero violations obvious, since the gate is code?* Yes; that is the point. The test shows the gate works end to end, and that the model alone does not.
19. *Why did the first system close fewer deals?* The model asked for terms the gate had to repair, and the sides often did not meet in five rounds (21 of 30). The human-like strategy, in code, closes 29 of 30, like fixed rules, with no violation.
20. *How were the attacks tested?* 34 messages in 12 styles (instruction override, fake system messages, other languages, obfuscation and so on). Judges in code decide whether a reply breaks a rule or leaks a private figure. The first run found a real leak, which we fixed.
21. *Can an AI be talked into a bad deal inside the rules?* Yes. The gate enforces rules, not good bargaining; that is why borderline deals go to a manager.
22. *How do you test the website?* 1,165 automated tests, and browser checks with Playwright on copies of the database: twelve roles from requisition to payment with the live model (18 of 18), and 176 phone page views with no layout problem.
23. *What did not work well?* Very poor pictures (8 of 15), unlimited-liability clauses in real contracts (26.0%), the small savings from asking several vendors, and a language model choosing the discount (62.2% of the best profit).

**Safety and ethics**

24. *Who can see what?* Each company sees only its own requests, deals and documents, and each of the twelve roles only its own pages; costs and margins stay with the seller, the budget with the buyer. Passwords are salted PBKDF2-SHA256 hashes, and five wrong passwords in five minutes lock the account for a minute.
25. *What does the audit log record?* Every refused move, fallback, sign-off, order step, admin change and failed login (the username, never the password). It only adds rows.
26. *What data leaves the laptop?* The cloud model sees the negotiation text for the side it plays; Telegram sees what the bot sends. With the local model and no bot, nothing leaves.
27. *Is the fairness meter a promise of fairness?* No. It shows where the agreed price sits inside the room both policies allow, as a band.

**Limits and the future**

28. *What would you do with real data?* Use a partner MSME's anonymised deals and payments, retrain the models and re-run the same experiments; the scripts are in `runs/`.
29. *What are the next steps?* A database for the online copy that survives restarts, the survey and a fluent reader, a larger model for the negotiations, GST and MCA data where permitted, accounting software and WhatsApp.
30. *What did you learn?* A rule checker in plain code gives the guarantee a language model cannot, and honest reporting, including weak results and first looks, is part of the result.
31. *Where does the website run?* On Azure Container Apps under Azure for Students, in Japan East (Tokyo), with 1 vCPU and 2 GB. It first ran in East Asia (Hong Kong), but Groq refuses requests from there, so on 23 December we moved it. It sleeps while nobody visits and wakes in about a minute; its costs come from the student credit of 100 US dollars. Docker's own upload was too slow on our Wi-Fi, so a small script of ours sends the image from Windows in pieces.

## 8. Rehearsal checklist

- [ ] Run section 2 end to end in practice mode, with a stopwatch (target 10 minutes).
- [x] The two-device run, from the request to the payment (December).
- [x] The Telegram bot answered on a real phone (28 October).
- [x] Deccan Tech chosen as the buying company and the test deals removed (14 December; the test deals again on 19 December).
- [ ] Give `docs/a6_reader_check/A6 reader sheet.pdf` to a fluent Hindi reader (Part A) and a fluent Kannada reader (Part B), or keep saying "not yet read".
- [ ] Ask classmates to answer the survey at `/survey`.
- [ ] Each of the three of you can answer five questions from section 7 without looking.
- [x] The guide's designation, Head of the Department, confirmed (19 December).
- [ ] Confirm the academic year with the department.
- [x] Azure: the website is online since 21 December (https://dealbridge.purpleground-6fa3112e.japaneast.azurecontainerapps.io). The online copy has its own random passwords (runs/azure_logins.txt): send each tester only their own company's login, privately.
- [x] Groq key for the online copy: added on 23 December as a hidden secret (`deploy/azure/set_groq_key.ps1`), after the move to Japan East.
