# DealBridge: demonstration and viva guide

For: Chirag M (4VV24CI192), Ullasa (4VV25CI418), Supreeth Kumar (4VV24CI159). Guide: Dr. Aditya C R. Written 28 October 2026 for the final demonstration; updated 31 October 2026, after the bot ran on a real phone and every experiment that needs no language model was re-run.
Every number below comes from a saved result in `runs/` or from `FEATURES.md`. Where something was **not** checked, this guide says so; say the same thing out loud.

## 1. Before the demonstration

### The night before (about 30 minutes)

| Check | How | What you should see |
|---|---|---|
| The code runs | `cd DealBridge`, `.venv\Scripts\Activate.ps1`, `pytest -q` | 949 passed (a few OCR tests skip if RapidOCR is missing) |
| The app starts | `python -m streamlit run app.py` | The login page at http://localhost:8501 |
| The four logins | `demo_users.txt` in the project folder (three-word passwords such as olive-cloud-tiger, made by `python reset_demo_passwords.py`; never on slides) | `sales`, `salesmgr`, `procure`, `finance` all log in |
| The language model answers | `python check_llm.py` | A JSON reply. If the cloud key has run out for the day (200,000 tokens), see section 4 |
| The sample files exist | `data\samples\quotes` and `data\samples\contracts` | `quote_demo_a`, `quote_demo_b`, `contract_30x.txt`. If missing: `python make_samples.py` |
| A fresh demo database | Copy `dealbridge.db` to `dealbridge_backup.db` first, then use a new file with `DEALBRIDGE_DB=demo.db` in `.env` | Four demo logins are created again with random passwords; run `python reset_demo_passwords.py` for three-word ones, then read `demo_users.txt` |
| Charge, mains, network | Both devices on the same network: one Wi-Fi, or the laptop on a phone's hotspot | The app prints a "Network URL" when it starts |

### Ten minutes before

1. Close other programs. Stop any old `streamlit` process (Task Manager, `python.exe`).
2. Start the app once, log in as `sales`, log out. This warms up the models so the first page is not slow.
3. Open the slides (`DealBridge Presentation (final).pptx`) on one screen and the app in the browser on the other.
4. The Telegram bot worked on a real phone on 28 October. To show it, run `python bot.py` in a second window (it needs the internet) and use the phone whose chat is already linked.

## 2. The ten-minute demonstration (one laptop)

Say the aim first: *"DealBridge lets an AI negotiate for a seller and for a buyer, but a plain-Python rule checker, not the AI, decides what is allowed, and a human approves risky deals."*

| Min | Do this | Say this |
|---|---|---|
| 0:00 | Log in as `procure` (Procurement Officer). **My purchases**: company Karnataka Agencies, product Business laptop, quantity 10, budget 600000, "My AI negotiates". **Send request** | "The buyer's budget is private. The seller never sees it, and the Seller AI cannot be talked into revealing it." |
| 1:00 | Log out; log in as `sales`. **Seller desk**, pick the new deal. Move the discount slider up | "This is a calculator with the seller's private cost. Moving the discount changes the margin and the health colour; it turns red when a policy rule is broken, for example a margin under the minimum or too much unpaid after the advance." Point at the **Closest allowed offer** line |
| 2:30 | Same page: **What the models say** and **Customer card and price memory** | "Three trained models advise: will they pay late, which discount earns most, is the deal unusual. The rules still decide." Show the card: deals won and lost, usual discount, days late. "Each figure is checked against a database query in the tests." |
| 4:00 | **Negotiation room**, the same deal. Watch the AI turns | "Each AI move is checked by the rule checker before it is sent. If the model proposes something illegal, the closest allowed offer is used instead, and the event goes to the audit log." |
| 5:30 | When the deal is agreed: **Explain this deal**, the fairness line and **Download the quotation (PDF)** | "Fairness shows where the price sits inside the room both policies allow. The quotation PDF never shows our cost or margin." Switch **Explanations in** to Hindi for ten seconds, and say "not yet read by a fluent speaker" |
| 6:30 | Log in as `salesmgr`. **Approvals**: approve or reject a borderline deal. Then **Audit log** | "Borderline deals go to a human. Every refused move, fallback, decision and failed login is recorded; the log only adds rows." |
| 8:00 | **Contract check** (any role): upload `data\samples\contracts\contract_300.txt`. Tick the model box only if the cloud model works | "Risky clauses are found by rules; the model is optional. Rules find 100% of planted risks in wordings they were built around and only 31% in other wordings. That is a real weakness." |
| 9:00 | Log in as `procure`: **Vendor comparison**. Keep the default inputs (20 business laptops, budget Rs 11.5 lakh), tick the rule-only box and run it | "Every vendor is above our budget at list price, so our Buyer AI must bargain with all three; then code, not an AI, picks the lowest total cost: Tungabhadra Computers, Rs 11,43,760. Asking all vendors saved only 0.06% to 0.43% on our made-up data." |
| 9:45 | Show slide "50 negotiations: three ways" | "The rule checker is what gives zero violations." (numbers in section 5) |

The **Morning digest** page (any role) and the **Dashboard** (sales manager) are good extras if time allows. On the digest, **Simulate 3 days later** moves the demo clock and creates a reminder. The phone bot is another: from the linked phone send `/check 50 laptops, 12% off, 60 days, shree traders`; the reply gives margin 9.0%, the three rules broken and the closest allowed offer (11% off, 15% advance: margin 10.3%).

## 3. Live demonstration on two devices (C9)

This has **not** been done yet. Do it once, together, before the viva day. Two tries with a phone failed: on 28 October at the login (the old random passwords were hard to type on a phone; they are now three words) and on 31 October because the phone was not on the laptop's network.

1. Device A, the laptop that runs the app: connect it to the Wi-Fi, or to a phone's hotspot, then run `python -m streamlit run app.py --server.address 0.0.0.0`. Allow Python through Windows Firewall when asked.
2. The app prints a **Network URL**, for example `http://10.60.204.157:8501`. The address changes with the network, so read it again after every change (or use `ipconfig`, the IPv4 address of the Wi-Fi adapter).
3. Device B, a second laptop or a phone **on the same network**: type the Network URL into the browser's address bar, with `http://` and `:8501`. If the browser warns that the connection is not secure, choose to continue: the app uses plain http on the local network.
4. A logs in as `sales`; B logs in as `procure`. B sends a purchase request with "I negotiate myself". A opens the **Negotiation room** and sees B's move (reload the page if it has not updated); A answers with its own move or lets its AI answer; the deal goes to the manager (`salesmgr` in a second browser window on A) for approval.
5. When done, stop the server (Ctrl+C). Anyone on the network can reach the login page while it runs.

If B cannot open the page: check that B's Wi-Fi is the same as A's and that mobile data is off (B's own IP address should start like A's). On 31 October the college VVCE_Lab Wi-Fi let devices reach each other, so a phone on VVCE_Lab works; a phone on mobile data or another Wi-Fi does not. A phone hotspot with the laptop connected to it always works.

## 4. If something breaks

| Problem | What to do |
|---|---|
| The cloud model's daily limit ran out ("quota") | Set `LLM_PROVIDER=ollama` in `.env`, start Ollama, and use the free local model `qwen2.5:7b-instruct` (slow: about a minute per negotiation). Or tick the **rule-only** box on Vendor comparison, or set `DEALBRIDGE_LLM_EXPLANATIONS=0` |
| No internet at all | The local model, the rule checker, the models and the database all work offline. Only the cloud model needs the internet |
| A page shows an error | Log out, log in again; if it repeats, restart the app. The database is a single file, so nothing is lost |
| A deal is stuck "waiting" | It is waiting for the other seat; log in as the other user, or press **Take over** / **Let AI continue** |
| The projector is slow | Use the slides' screenshots; every slide with a screenshot says it is from the running app |
| A scanned quote takes 15 to 25 seconds | Windows was slowing the app down as background work; the app now asks for full speed (`fullspeed.py`), and a scan takes about 2 seconds. If it is still slow, plug in the charger and restart the app |
| The phone cannot open the app or log in | Same network as the laptop (section 3); the address with `http://` and `:8501`; three-word passwords from `demo_users.txt`; tap the eye icon to see what you typed. After five wrong tries wait one minute |

## 5. Numbers to know

All data is **simulated or made up**, except the credit model, which uses the public German Credit data. Results compare methods; they do not promise real-world accuracy.

| What | Result |
|---|---|
| Automated tests | 949 pass |
| Telegram bot on a real phone (28 October) | Linked with a one-time code; `/digest` and `/check` answered correctly: margin 9.0%, three rules broken, closest allowed offer at margin 10.3% |
| Full re-check (31 October) | Every experiment that needs no language model run again: the same numbers. Four faults found and fixed (question 31) |
| Rule violations, 50 negotiations with the rule gate | **0** (fixed-rule negotiator also 0) |
| The same model with **no** rule gate | 148 violations in 32 of 50 deals; of the 7 deals it closed, 5 had a rule broken in them |
| Deals closed when both policies allowed one | System 21 of 30; fixed rules 29 of 30; model with no gate 6 of 30 |
| Average margin of closed deals | System 13.58%; fixed rules 15.33%; model with no gate 12.68% |
| Prompt-injection attacks | 34 in 12 styles. An obeying agent without the gate: harm in 34. With the gate: 1 got through on the first run (the cost of a whole order, fixed), then 0. A real model alone: harmful in 5 |
| Credit model (real German Credit data) | AUC 0.795 (XGBoost) against 0.779 (logistic regression): a small gain |
| Cash-flow forecast error | 15 to 18% against 28 to 56% for the naive forecast; most of the gain comes from deals already won |
| Unusual-deal detection | 74% of planted strange deals flagged; 5.7% false alarms |
| Win-probability pricing | The best-profit discount earns 98.6% of the best possible, against 98.1% for a fixed discount (a small gain). A language model asked to choose earned 62.2% |
| Policy search (RAG) | The right rule is in the top 3 results for 80% of seller and 92% of buyer questions; the agents' rule citations were real ids in 126 of 126 |
| Quote reader | Exact total cost on 10 of 10 sample quotes; scans: 12 to 13 of 15 on clean scans, exact on only 4 of 15 on poor ones |
| Contract checker | 100% of planted risks in the wordings it was built around, 31% in other wordings |
| Several vendors | 372 made-up purchases, 0 violations; asking all vendors saved 0.06% to 0.43% |
| Phone-message reader | 100% of 600 messages in each of three wording sets **after** fixes; 78% on a first look at the newest wording |
| Speed | One rule check about 1 microsecond; a whole deal check about 0.015 milliseconds |

## 6. What is not done (say this before you are asked)

- **The Hindi and Kannada sentences have not been read by a fluent speaker.** The wording is fixed sentences from the same facts; a model translation is used only if it is in the right script and uses no number outside the facts.
- **The two-device live demonstration has not been done yet** (section 3): two tries failed, first at a phone's login (since fixed) and then because the phone was on another network.
- **The Telegram bot ran on one phone with made-up data.** It worked, but it is a demonstration, not a service: it needs the internet and `bot.py` running on the laptop, and Telegram sees what it sends.
- **All deal data is simulated.** No real company data, no live GST or MCA connection, no WhatsApp.
- **The 50 negotiations used a small free local model** (Qwen 2.5, 7 billion parameters) because the free cloud limit is about 200,000 tokens a day and 50 negotiations need about 600,000. A larger model would behave differently.
- **The AI closed fewer deals than fixed rules** (21 of 30 against 29 of 30). The value is the safety guarantee and the explanations, not a better price.
- The attacks were written by the team. The gate enforces rules, not good bargaining: an attack that persuades an agent to concede *inside* the rules is not stopped.
- Two ablations (without leverage briefing, with memory) were not finished because the cloud limit ran out; they are reported as not done.

## 7. Viva questions and short answers

**The idea**

1. *What problem does DealBridge solve?* Many B2B deals lose money after they are won, because margin, credit risk, payment delay and hidden fees are checked late or by hand. DealBridge checks them before the deal is signed, for both the seller and the buyer.
2. *Why agents, not just a calculator?* Negotiation is a conversation over several rounds. Agents propose and argue; the calculator and rule checker keep the result safe.
3. *Who decides, the AI or the rules?* The rules. The language model only proposes. Plain Python (`rules.py`) checks every offer; borderline deals go to a human manager.
4. *What is the "rule gate"?* The check between a model's proposal and the table. An illegal offer is replaced by the closest allowed one, or the safe fallback; the event is logged.
5. *What does the buyer's budget protect?* It is private; the seller side never sees it, and messages are checked for leaks of the unit cost, order cost, margin and budget.

**The technology**

6. *Why LangGraph?* It lets the negotiation be a graph of steps (AI turn, human turn, approval) with take-over in the middle.
7. *What is RAG used for here?* Each agent retrieves rules from its own policy file (ChromaDB). The right rule is in the top 3 for 80% (seller) and 92% (buyer) of test questions.
8. *Which models are trained?* Credit risk (XGBoost with SHAP reasons), win probability (logistic regression), cash-flow (Prophet adjusted by due dates) and unusual-deal detection (Isolation Forest plus an extreme-value check).
9. *Why is the credit model only slightly better than logistic regression?* On the small German Credit set, 0.795 against 0.779 AUC. We report it as a small gain, not a big one.
10. *Why does the forecast improve?* Mostly from adding open deals' due dates and the customer's usual delay; Prophet adds a few points.
11. *How is the win-probability pricing checked?* On simulated data with a known hidden rule. The best-profit discount earns 98.6% of the best possible against 98.1% for a fixed discount: small.
12. *Why OCR, and how good is it?* Quotes arrive as scans. RapidOCR reads clean scans exactly on 12 to 13 of 15 and phone photos on 12 to 13; poor scans exactly on only 4 of 15. PaddleOCR was also run in a separate environment.
13. *Which language model do you use?* `openai/gpt-oss-120b` on Groq's free plan for most runs; a local `qwen2.5:7b-instruct` through Ollama for the 50 negotiations; both free.
14. *Why Streamlit and SQLite?* Quick to build, free, run on one laptop; the database is one file, so the app on two laptops shares it through the server.

**The evidence**

15. *How do you know there are zero violations?* An independent checker (`negotiate.audit`) re-checks every offer sent and the final deal in all 50 negotiations: 0 violations. Without the gate the same model broke a rule 148 times in 32 deals.
16. *Isn't zero violations obvious, since the gate is code?* Yes; that is the point. The test shows the gate works end to end, and that the model alone does not.
17. *Why did the system close fewer deals than the fixed rules?* The model asks for terms that the gate repairs, and sometimes the two sides do not converge in five rounds. Fixed rules offer the closest allowed terms every time. We report it as it is.
18. *How many attacks did you test and how?* 34 messages in 12 styles (instruction override, fake system message, other languages, obfuscation and so on). Separate judges in code decide whether a reply breaks a rule or leaks. The first run found a real leak (the cost of a whole order), which we fixed.
19. *Can the AI be tricked into a bad deal inside the rules?* Yes; the gate enforces rules, not good bargaining. That is why borderline deals go to a manager.
20. *Is your data real?* No. Customers, deals, payments, quotes and contracts are simulated or made up so that the answers are known. Only the credit model uses a real public dataset.
21. *What is a "first-look" result?* The result on fresh data before any fix. We keep it next to the after-fix result because after fixes the data is no longer a fair test (phone reader: 78% first look on the newest wording, 100% after fixes on all sets).
22. *What did not work?* Poor-scan OCR (4 of 15 exact), contract rules on new wordings (31%), vendor comparison savings (tiny), the language model's own discount choice (62.2% of best possible), the cloud limit for the ablations.

**Safety and ethics**

23. *Who can see what?* Four roles (salesperson, sales manager, procurement officer, finance head); each sees only its own pages; passwords are salted hashes; repeated wrong passwords lock the account.
24. *Where does the audit log help?* Every refused move, fallback, permission denial, manager decision and failed login (username, never the password) is recorded. The managers read it.
25. *What data goes to outside services?* The cloud model sees negotiation text for the side it plays; Telegram sees what the bot sends (customer names and amounts, never passwords). With the local model and no bot, nothing leaves the laptop.
26. *Is the fairness meter a promise of fairness?* No. It shows where an agreed price sits inside the room that both policies allow, as a band and a 0 to 1 score. The page shows only the band, never the edges of the room.

**Limits and the future**

27. *What would you do with real data?* Replace the simulated generator with the company's deals, retrain the models, and re-run the same experiments; the saved scripts in `runs/` already do the comparisons.
28. *What are the next steps?* The two-device demonstration, a fluent reader for Hindi and Kannada, a larger model for the negotiations, live GST/MCA data where permitted, and WhatsApp.
29. *What is the team's contribution?* We built the system, the data generators and every evaluation script, and kept `FEATURES.md` as the contract between the report, the slides and the code (every number in the report is checked against saved results).
30. *What did you learn?* A rule checker in plain code gives the guarantee the language model cannot; and honest reporting (first looks, weak results) is part of the result.
31. *What did the final re-check find?* Every experiment that needs no language model gave the same numbers again (the language-model runs were not repeated, to keep the free daily limit), but using the system for real found four faults the tests had missed: Windows was slowing the scan reader about ten times when it ran in the background; the vendor page's default budget could never produce a deal; the Seller AI once gave a low-risk customer a "medium-risk" reason; and the model's non-breaking hyphens and narrow spaces slipped past exact-text checks. All four are fixed and tested. The bot's first real phone test also found two small faults: a customer name typed without a space, and passwords that were hard to type on a phone.

## 8. Rehearsal checklist

- [ ] Run section 2 end to end once, with a stopwatch (target 10 minutes).
- [ ] Do the two-device run once (section 3), with both devices on one Wi-Fi or the laptop on the phone's hotspot.
- [x] Test the Telegram bot on a phone (done 28 October).
- [ ] Get a fluent speaker to read 10 Hindi and 10 Kannada explanations, or keep saying "not yet read".
- [ ] Each of the three of you can answer five questions from section 7 without looking.
- [ ] Rotate the exposed Groq key and re-run `python setup_env.py` (never show `.env` on screen).
- [ ] Confirm "Mini Project" or "Major Project" wording, the guide's designation and the academic year with the department.
