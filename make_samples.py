"""Write the sample quotations and contracts that the app offers for a demo, under data/samples/.

They are the same files the reporting runs of eval_quotes.py and eval_contracts.py used (seeds 300 to 314 for quotes, 300 to 304 and
310 to 314 for contracts), regenerated from their seeds, so what the demo shows is what was measured. Everything here is made up.

Two more quotations, quote_demo_a and quote_demo_b, are for showing what the Quote reader is for: the same 12 laptops from two vendors. A's own total
is lower, but its terms leave out Rs 27,500 of fees (delivery, training and set-up), so B is the cheaper quotation once they are counted (policy B2).

Run:  python make_samples.py
"""
import json
from dataclasses import asdict, replace
from pathlib import Path

from PIL import Image

import generate_contracts as gc
import generate_quotes as gq

QUOTE_SEEDS = range(300, 315)  # the 15 quotes of E6: layouts table, letter, proforma, plain, ledger in turn
SCANNED = {301: "clean", 302: "phone", 303: "clean", 305: "phone", 306: "clean", 307: "phone", 311: "clean", 312: "phone"}  # a few, to keep the folder small
CONTRACT_SEEDS = [(s, 0.0) for s in range(300, 305)] + [(s, 1.0) for s in range(310, 315)]  # seed, share of unfamiliar wording
LAYOUTS = ["table", "letter", "proforma", "plain", "ledger"]


def demo_pair(quotes_dir: Path) -> list[dict]:
    """The same 12 laptops from two vendors. A: list price 58,000, Rs 4,000 installation in its total and Rs 27,500 of fees only in its terms. B: list
    price 60,000 and Rs 7,000 of fees, all in its total. Both give 8% off, add 18% GST and want payment in 45 days."""
    base = gq.make_spec(310, "table")
    common = dict(address=base.address, date="12/10/2026", discount_percent=8.0, tax_percent=18.0, tax_included=False, advance_percent=0.0, payment_days=45,
                  years=1, money="indian", currency="Rs", font="arial", variant=3)
    a = replace(base, seed=9001, layout="table", vendor="Hoysala Tech Supplies", number="Q-9001", items=(("Business laptop 14 inch", 12, 58000.0),),
                fees=(gq.FeeSpec("installation", "Installation & commissioning", 4000.0), gq.FeeSpec("delivery", "Delivery and freight", 12000.0, hidden=True),
                      gq.FeeSpec("training", "User training", 9500.0, hidden=True), gq.FeeSpec("setup", "Set-up and configuration", 6000.0, hidden=True)), **common)
    b = replace(base, seed=9002, layout="proforma", vendor="Cauvery Business Systems", number="Q-9002", items=(("Business laptop 14 inch", 12, 60000.0),),
                fees=(gq.FeeSpec("installation", "Installation & commissioning", 4000.0), gq.FeeSpec("delivery", "Delivery and freight", 3000.0)), **common)
    keys = []
    for name, spec in (("a", a), ("b", b)):
        gq.render_pdf(spec, quotes_dir / f"quote_demo_{name}.pdf")
        key = {**gq.answer_key(spec), "spec": asdict(spec)}
        (quotes_dir / f"quote_demo_{name}.json").write_text(json.dumps(key, indent=1, ensure_ascii=False), encoding="utf8")
        keys.append(key)
    return keys


def main(root: str = "data/samples") -> None:
    quotes_dir, contracts_dir = Path(root) / "quotes", Path(root) / "contracts"
    for n, seed in enumerate(QUOTE_SEEDS):
        scans = (SCANNED[seed],) if seed in SCANNED else ()
        gq.write_sample(quotes_dir, seed, LAYOUTS[n % len(LAYOUTS)], scans=scans)
        for level in scans:  # the demo only needs a readable picture: save it smaller
            path = quotes_dir / f"quote_{seed}_{level}.jpg"
            Image.open(path).save(path, quality=75)
    quotes_dir.mkdir(parents=True, exist_ok=True)
    demo_pair(quotes_dir)
    for seed, unseen in CONTRACT_SEEDS:
        gc.write_sample(contracts_dir, seed, unseen_share=unseen)
    print(f"{len(list(quotes_dir.glob('quote_3*.pdf')))} evaluation quotes, the demo pair and {len(list(contracts_dir.glob('*.txt')))} contracts written under {root}")


if __name__ == "__main__":
    main()
