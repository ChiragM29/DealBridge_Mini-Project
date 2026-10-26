"""Write the sample quotations and contracts that the app offers for a demo, under data/samples/.

They are the same files the reporting runs of eval_quotes.py and eval_contracts.py used (seeds 300 to 314 for quotes, 300 to 304 and
310 to 314 for contracts), regenerated from their seeds, so what the demo shows is what was measured. Everything here is made up.

Run:  python make_samples.py
"""
from pathlib import Path

from PIL import Image

import generate_contracts as gc
import generate_quotes as gq

QUOTE_SEEDS = range(300, 315)  # the 15 quotes of E6: layouts table, letter, proforma, plain, ledger in turn
SCANNED = {301: "clean", 302: "phone", 303: "clean", 305: "phone", 306: "clean", 307: "phone", 311: "clean", 312: "phone"}  # a few, to keep the folder small
CONTRACT_SEEDS = [(s, 0.0) for s in range(300, 305)] + [(s, 1.0) for s in range(310, 315)]  # seed, share of unfamiliar wording
LAYOUTS = ["table", "letter", "proforma", "plain", "ledger"]


def main(root: str = "data/samples") -> None:
    quotes_dir, contracts_dir = Path(root) / "quotes", Path(root) / "contracts"
    for n, seed in enumerate(QUOTE_SEEDS):
        scans = (SCANNED[seed],) if seed in SCANNED else ()
        gq.write_sample(quotes_dir, seed, LAYOUTS[n % len(LAYOUTS)], scans=scans)
        for level in scans:  # the demo only needs a readable picture: save it smaller
            path = quotes_dir / f"quote_{seed}_{level}.jpg"
            Image.open(path).save(path, quality=75)
    for seed, unseen in CONTRACT_SEEDS:
        gc.write_sample(contracts_dir, seed, unseen_share=unseen)
    print(f"{len(list(quotes_dir.glob('*.pdf')))} quotes and {len(list(contracts_dir.glob('*.txt')))} contracts written under {root}")


if __name__ == "__main__":
    main()
