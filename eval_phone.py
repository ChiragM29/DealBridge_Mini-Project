"""A1 evidence: does the bot read a deal typed on one line?

Made-up messages are generated from a deal whose answer is known (quantity, product, discount, advance, days, customer), written in several ways, and the
reader (phone.parse_check) is marked on each field. Two sets of wordings are used:

  seen    the wordings the reader was built around (written while building it)
  unseen  wordings written afterwards; a first look at them found two general faults (a number followed by a comma, the word "percent", a "d" for days), fixed
  newer   wordings written last, after those fixes: a first look that nothing was fitted to

Each message is then sent through the seller's check and the margin it reports is compared with the what-if calculator's margin for the true deal, so the
answer, and not only the reading, is marked. Messages are made up by the team; real people will type things we did not think of.

    python eval_phone.py --seeds 700-709          # a few seconds
"""
import argparse
import json
import random
import time
from pathlib import Path

import auth
import db
import phone
import whatif
from scenarios import Scenario

ALIASES = {
    "Business laptop": ["laptops", "laptop", "business laptops", "Laptops"],
    "Desktop computer": ["desktops", "desktop computers", "desktop", "Desktops"],
    "Office printer": ["printers", "office printers", "printer"],
    "Network switch": ["switches", "network switches", "switch"],
    "Server rack unit": ["server racks", "server rack units", "server rack"],
    "UPS 2kVA": ["UPS", "UPS units", "ups"],
    "Tablet": ["tablets", "Tablets", "tablet"],
    "Projector": ["projectors", "projector"],
}
SEEN = [
    "{qty} {prod}, {d}% off, {days} days, {cust}",
    "check {qty} x {prod} {d}% off {days} days {cust}",
    "{qty} {prod} {d}% discount {a}% advance net {days}",
    "{qty} {prod}, discount {d}, advance {a}, {days} days",
]
UNSEEN = [  # written after the reader was finished
    "Hi, can you check {qty} {prod} for {cust}? They want {d}% off and {days} days to pay, with {a}% advance",
    "{cust} wants {qty} {prod}. {d}% discount, payment in {days} days, advance {a}%",
    "{days} days credit, {qty} {prod}, {d}% off, {cust}",
    "price check: {cust} / {qty} {prod} / {d}% off / {a}% advance / {days} days",
    "{qty} units of {prod} for {cust}, giving {d}% off, they pay after {days} days",
    "{cust}: {prod} x {qty}, {d} percent off, {days} days",
    "is it ok to give {cust} {d}% off on {qty} {prod} with {days} days to pay?",
    "{qty} {prod} {cust} {d}%off {days}d",
]
NEWER = [  # written last, after the reader had been fixed for the sets above: a first look at wordings it was not shaped by
    "{cust} - {qty} {prod} - {d}% discount - {days} days",
    "Please price {qty} {prod} for {cust}: discount {d}%, pay in {days} days, advance {a}%",
    "{qty} {prod}, {cust}, {d}% less, {days} day credit",
    "can we do {d}% off for {cust} on {qty} {prod}, {days} days payment",
    "{cust} {qty} {prod} {days}days {d}% off",
    "{qty}x {prod} to {cust}, discount of {d}%, advance of {a}%, {days}-day terms",
    "What margin if I sell {qty} {prod} to {cust} at {d}% off, {days} days?",
    "{qty} pcs {prod} {d}% off {a}% advance {days} days {cust}",
]


def make_line(rng, template, products, customers):
    prod = rng.choice(products)
    cust = rng.choice(customers)
    truth = {"qty": rng.choice([2, 5, 8, 10, 12, 20, 25, 40, 50, 75, 100]), "product": prod["name"], "discount": rng.choice([0, 2, 3, 4, 5, 6.5, 8, 10, 12]),
             "advance": rng.choice([0, 0, 10, 15, 20, 30]), "days": rng.choice([15, 30, 45, 60, 90]), "customer": cust["name"]}
    text = template.format(qty=truth["qty"], prod=rng.choice(ALIASES[prod["name"]]), d=f"{truth['discount']:g}", a=f"{truth['advance']:g}", days=truth["days"],
                           cust=rng.choice([cust["name"], cust["name"].lower()]))
    return text, truth


def mark(text, truth, products, customers):
    try:
        got = phone.parse_check(text, products, customers)
    except phone.NotUnderstood:
        return None
    fields = {"qty": got["qty"] == truth["qty"], "product": got["product"]["name"] == truth["product"], "discount": got["discount"] == truth["discount"],
              "advance": got["advance"] == truth["advance"], "days": got["days"] == truth["days"],
              "customer": bool(got["customer"]) and got["customer"]["name"] == truth["customer"]}
    return fields


def run(db_path, seeds, templates, n_per_seed=60):
    con = db.connect(db_path)
    products = [dict(r) for r in con.execute("SELECT product_id, name, list_price, unit_cost FROM products")]
    customers = [dict(r) for r in con.execute("SELECT customer_id, name, risk_level, size FROM customers")]
    user = auth.get_user(con, "sales")
    totals = {k: 0 for k in ("lines", "unread", "all_fields", "margin_right")}
    per_field = {k: [0, 0] for k in ("qty", "product", "discount", "advance", "days", "customer")}
    misses = []
    for seed in seeds:
        rng = random.Random(seed)
        for _ in range(n_per_seed):
            template = rng.choice(templates)
            text, truth = make_line(rng, template, products, customers)
            totals["lines"] += 1
            fields = mark(text, truth, products, customers)
            if fields is None:
                totals["unread"] += 1
                misses.append({"text": text, "why": "not understood"})
                continue
            stated = {"qty", "product", "discount", "days"} | ({"advance"} if "{a}" in template else set()) | ({"customer"} if "{cust}" in template else set())
            for k in stated:
                per_field[k][1] += 1
                per_field[k][0] += fields[k]
            if all(fields[k] for k in stated):
                totals["all_fields"] += 1
            else:
                misses.append({"text": text, "wrong": [k for k in stated if not fields[k]], "truth": truth})
            # the answer, marked against the calculator for the true deal
            prod = next(p for p in products if p["name"] == truth["product"])
            cust = next(c for c in customers if c["name"] == truth["customer"])
            sc = Scenario(cust["name"], cust["risk_level"], prod["name"], truth["qty"], float(prod["list_price"]), float(prod["unit_cost"]), 0.0)
            adv = truth["advance"] if "{a}" in template else 0.0
            expected = whatif.seller_what_if(sc, truth["discount"], adv, truth["days"]).margin_percent
            if f"Margin {expected:.1f}%" in phone.check(con, user, text):
                totals["margin_right"] += 1
    con.close()
    n = totals["lines"]
    return {"lines": n, "read_every_stated_field_right_%": round(100 * totals["all_fields"] / n, 1), "not_understood_%": round(100 * totals["unread"] / n, 1),
            "margin_in_the_answer_right_%": round(100 * totals["margin_right"] / n, 1),
            "per_field_%": {k: round(100 * a / b, 1) if b else None for k, (a, b) in per_field.items()}, "first_misses": misses[:12]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="700-709")
    ap.add_argument("--per-seed", type=int, default=60)
    ap.add_argument("--db", default="dealbridge.db")
    ap.add_argument("--tag", default="")
    args = ap.parse_args()
    lo, hi = (int(x) for x in args.seeds.split("-"))
    seeds = list(range(lo, hi + 1))
    result = {"seeds": [lo, hi], "seen": run(args.db, seeds, SEEN, args.per_seed), "unseen": run(args.db, seeds, UNSEEN, args.per_seed),
              "newer": run(args.db, seeds, NEWER, args.per_seed)}
    for name in ("seen", "unseen", "newer"):
        r = result[name]
        print(f"\n{name} wordings: {r['lines']} messages; every stated field read right in {r['read_every_stated_field_right_%']}%, "
              f"not understood {r['not_understood_%']}%, margin in the answer right {r['margin_in_the_answer_right_%']}%")
        print("  per field:", r["per_field_%"])
        for m in r["first_misses"][:5]:
            print("   miss:", m)
    out = Path("runs")
    out.mkdir(exist_ok=True)
    path = out / f"step11_phone{args.tag}_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps(result, indent=1, default=str), encoding="utf8")
    print("saved", path)


if __name__ == "__main__":
    main()
