"""Make the sheet a fluent reader uses to check the Hindi and Kannada explanations (feature A6).

    python make_a6_sheet.py               the fixed sentences and, if the Groq key works, the model's translation for each case
    python make_a6_sheet.py --no-model    the fixed sentences only (no AI requests)

Ten deals cover both sides and every outcome (approved, a manager's decision, blocked). For each, the sheet shows the English
explanation and, per language, the fixed sentences (always correct in numbers, built in code) and the model's translation as the
website shows it (kept only if it is in the right script and uses no number outside the facts). Part A is Hindi and Part B is
Kannada, so two readers can each take one part. The texts are also saved as JSON, so the reader's marks can be matched to them.

Writes docs/a6_reader_check/A6 reader sheet.html and a6_cases.json. The HTML prints from any browser; the team also made Word
and PDF copies of it with Word.
"""
import argparse
import html
import json
from datetime import date
from pathlib import Path

import explain
import scoring
from scenarios import Scenario
from tools import Offer

OUT = Path(__file__).resolve().parent / "docs" / "a6_reader_check"

# (side, product, list price, unit cost, customer, customer risk, vendor risk, qty, discount %, advance %, days, free extras, budget, fees)
CASES = [
    ("seller", "Business laptop", 60000, 47000, "Nandi Enterprises", "medium", "low", 5, 5, 30, 30, 0, 300000, 0),
    ("seller", "Desktop computer", 42000, 33500, "Karnataka Agencies", "low", "low", 20, 6, 10, 45, 4000, 900000, 0),
    ("seller", "Business laptop", 60000, 47000, "Vijaya Distributors", "high", "low", 5, 5, 30, 30, 0, 300000, 0),
    ("seller", "Tablet", 30000, 23800, "Sai Enterprises", "high", "low", 12, 6, 40, 45, 0, 400000, 0),
    ("seller", "Server rack unit", 150000, 118000, "Bharat Systems", "low", "low", 4, 25, 0, 60, 0, 600000, 0),
    ("seller", "Business laptop", 60000, 47000, "Vijaya Distributors", "high", "low", 5, 5, 0, 30, 0, 300000, 0),
    ("buyer", "Business laptop", 60000, 47000, "Deccan Tech", "low", "low", 10, 5, 0, 45, 0, 600000, 0),
    ("buyer", "Projector", 38000, 29500, "Deccan Tech", "low", "low", 8, 10, 10, 60, 0, 320000, 15000),
    ("buyer", "Business laptop", 60000, 47000, "Deccan Tech", "low", "medium", 5, 5, 0, 90, 0, 330000, 0),
    ("buyer", "Business laptop", 60000, 47000, "Deccan Tech", "low", "high", 5, 5, 0, 30, 0, 255000, 0),
]
OUTCOME = {"auto_approved": "approved automatically", "needs_manager": "needs a manager's decision", "blocked": "blocked by the rules"}
LANG_NAMES = {"hi": "Hindi", "kn": "Kannada"}


def build(use_model: bool) -> list[dict]:
    rows = []
    for i, (side, product, lp, cost, cust, crisk, vrisk, qty, disc, adv, days, free, budget, fees) in enumerate(CASES, 1):
        s = Scenario(customer_name=cust, customer_risk=crisk, product_name=product, qty=qty, list_price=float(lp), unit_cost=float(cost),
                     budget=float(budget), vendor_risk=vrisk, one_time_fees=float(fees))
        o = Offer(qty, float(lp), disc, adv, days, float(free))
        ap = scoring.approval(side, o, s)
        row = {"case": i, "side": side, "outcome": OUTCOME[ap.status], "approver": ap.health.approver,
               "english": explain.template_explanation(side, o, s, ap)}
        for lang in ("hi", "kn"):
            fixed = explain.template_in(lang, side, o, s, ap)
            shown = explain.explain_in(lang, side, o, s, ap, use_llm=True) if use_model else fixed
            row[lang] = {"fixed": fixed, "model": None if shown == fixed else shown}
        rows.append(row)
        print(f"case {i}: {side}, {row['outcome']}" + (f" ({ap.health.approver})" if ap.health.approver else "")
              + "".join(f"; {LANG_NAMES[l]} model text {'kept' if row[l]['model'] else 'not used'}" for l in ("hi", "kn")), flush=True)
    return rows


MARKS = ('<div class="marks">&#9744; Correct and natural &nbsp; &#9744; Understandable, small mistakes &nbsp; '
         '&#9744; Wrong or misleading<br>Note: ______________________________________________</div>')


def block(title: str, text: str, lang: str) -> str:
    lines = "<br>".join(html.escape(line) for line in text.splitlines())
    return f'<div class="item"><div class="label">{title}</div><div class="text" lang="{lang}">{lines}</div>{MARKS}</div>'


def page(rows: list[dict], used_model: bool) -> str:
    parts = [f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>DealBridge A6 reader sheet</title><style>
body {{ font-family: Calibri, 'Nirmala UI', sans-serif; font-size: 11pt; line-height: 1.35; max-width: 46rem; margin: 1.5rem auto; }}
h1 {{ font-size: 17pt; margin-bottom: 0.2rem; }} h2 {{ font-size: 14pt; margin-top: 1.6rem; page-break-before: always; }}
h3 {{ font-size: 12pt; margin: 1.1rem 0 0.3rem; }}
.text {{ font-family: 'Nirmala UI', Calibri, sans-serif; border-left: 3px solid #999; padding: 0.2rem 0.6rem; margin: 0.2rem 0; }}
.english {{ color: #333; font-size: 10pt; }} .label {{ font-weight: bold; font-size: 10pt; }}
.marks {{ font-size: 10pt; margin: 0.3rem 0 0.6rem; }} .item {{ page-break-inside: avoid; }}
table {{ border-collapse: collapse; width: 100%; }} td, th {{ border: 1px solid #888; padding: 0.3rem; text-align: left; font-size: 10pt; }}
</style></head><body>
<h1>DealBridge: checking the Hindi and Kannada explanations (A6)</h1>
<p>Made on {date.today().strftime('%d %B %Y')} by make_a6_sheet.py. VVCE CSE (AI&amp;ML) mini project.</p>
<p>When a deal is agreed, DealBridge explains it to the manager in English, Hindi or Kannada. Please read each explanation below
and tick one box. Check two things: does it say the same as the English, and would a manager who reads the language find it
natural? The numbers come from the program, so please tell us if a number looks out of place.</p>
<p>For each deal there are up to two versions per language. <b>Fixed sentences</b> are written once by the team and filled in by
the program. <b>Model's translation</b> is written by the AI model (Groq) for this deal; the website shows it only when it is in
the right script and has no number that is not in the facts. Otherwise the website shows the fixed sentences.
{'' if used_model else '<b>This copy was made without the model, so only the fixed sentences are shown.</b>'}</p>
<p>Part A is Hindi and Part B is Kannada, so each can go to a different reader.</p>"""]
    for lang, part in (("hi", "A"), ("kn", "B")):
        parts.append(f"<h2>Part {part}: {LANG_NAMES[lang]}</h2>")
        parts.append("<p>Reader's name: ____________________ &nbsp; Reads and writes " + LANG_NAMES[lang]
                     + " fluently: &#9744; yes &nbsp; Date: ____________ &nbsp; Signature: ____________</p>")
        for r in rows:
            who = "the seller's sales team" if r["side"] == "seller" else "the buyer's purchase team"
            parts.append(f"<h3>Deal {r['case']}: for {who}, {r['outcome']}</h3>")
            english = "<br>".join(html.escape(line) for line in r["english"].splitlines())
            parts.append(f'<div class="label">English</div><div class="text english" lang="en">{english}</div>')
            parts.append(block(f"{LANG_NAMES[lang]}: fixed sentences", r[lang]["fixed"], lang))
            if r[lang]["model"]:
                parts.append(block(f"{LANG_NAMES[lang]}: model's translation", r[lang]["model"], lang))
        parts.append(f"""<h3>{LANG_NAMES[lang]}: summary (the team fills this in from the ticks)</h3>
<table><tr><th>Version</th><th>Checked</th><th>Correct and natural</th><th>Small mistakes</th><th>Wrong or misleading</th></tr>
<tr><td>Fixed sentences</td><td>{len(rows)}</td><td></td><td></td><td></td></tr>
<tr><td>Model's translation</td><td>{sum(1 for r in rows if r[lang]['model'])}</td><td></td><td></td><td></td></tr></table>""")
    parts.append("</body></html>")
    return "\n".join(parts)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--no-model", action="store_true", help="fixed sentences only; no AI requests")
    args = ap.parse_args()
    use_model = not args.no_model
    if use_model:
        from dotenv import load_dotenv
        load_dotenv(Path(__file__).resolve().parent / ".env")
    rows = build(use_model)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "a6_cases.json").write_text(json.dumps({"made": date.today().isoformat(), "model_used": use_model, "cases": rows},
                                                  ensure_ascii=False, indent=1), encoding="utf8")
    (OUT / "A6 reader sheet.html").write_text(page(rows, use_model and any(r[l]["model"] for r in rows for l in ("hi", "kn"))), encoding="utf8")
    print(f"written to {OUT}")


if __name__ == "__main__":
    main()
