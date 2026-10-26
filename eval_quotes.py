"""Mark the quote reader (C2) and the OCR step (B6) against the answer keys of generated quotations.

Each quote is read three ways: from the digital PDF's text layer, from a clean scan and from a poor "phone photo" scan,
and the result is compared with the answer key that came with the quote (generate_quotes.py).

  python eval_quotes.py design                 # the seeds used while building the reader (not for reporting)
  python eval_quotes.py final                  # fresh seeds; saves runs/step9_quotes_<time>.json
Options: --seeds=300-314  --layouts=table,letter,proforma,plain  --levels=clean,phone,poor  --no-scans

Reading: --engine=paddle reads the scans with PaddleOCR (in its own environment, see ocr.py) instead of RapidOCR.

Marking: a quote is "exact" when its total cost (with hidden fees) equals tools.total_cost on the answer key to within Rs 1.
"""
import difflib
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import generate_quotes as gq
import ocr
import quotes

DESIGN_SEEDS = range(100, 120)
FINAL_SEEDS = range(300, 315)  # the 15 quotes of E6
MONEY_TOLERANCE = 1.0


def mark(quote: quotes.Quote, key: dict) -> dict:
    """Compare one reading with its answer key. Returns {'fields': {name: bool}, 'exact': bool, ...}."""
    fields = {}
    first = quote.items[0] if quote.items else None
    fields["vendor"] = difflib.SequenceMatcher(None, quote.vendor.lower(), key["vendor"].lower()).ratio() >= 0.9
    fields["qty"] = bool(first) and first.qty == key["qty"]
    fields["list_price"] = bool(first) and abs(first.list_price - key["list_price"]) <= 0.5
    fields["net_subtotal"] = abs(quote.net_subtotal - key["net_subtotal"]) <= MONEY_TOLERANCE
    fields["discount"] = abs(quote.discount_percent - key["discount_percent"]) <= 0.05
    effective = 0.0 if key["tax_included"] else key["tax_percent"]
    fields["tax"] = quote.tax_included == key["tax_included"] and (quote.tax_included or quote.tax_percent == effective)
    fields["advance"] = (quote.advance_percent or 0.0) == key["advance_percent"]  # no advance mentioned means none asked
    fields["payment_days"] = quote.payment_days == key["payment_days"]
    if key["years"] is not None:
        fields["years"] = abs(quote.years - key["years"]) < 0.01
    unmatched = list(quote.fees)
    found = hidden_ok = 0
    for fee in key["fees"]:
        hit = next((f for f in unmatched if f.amount is not None and abs(f.amount - fee["amount"]) <= 0.5 and f.recurring == fee["recurring"]
                    and (not fee["recurring"] or f.billing == fee["billing"])), None)
        fields[f"fee {fee['category']}"] = hit is not None
        found += hit is not None
        if hit is not None:
            unmatched.remove(hit)
            fields[f"hidden {fee['category']}"] = hit.hidden == fee["hidden"]
            hidden_ok += hit.hidden == fee["hidden"]
        else:
            fields[f"hidden {fee['category']}"] = False
    return {"fields": fields, "extra_fees": len(unmatched), "fees_in_key": len(key["fees"]), "fees_found": found,
            "hidden_flags_right": hidden_ok, "hidden_in_key": sum(f["hidden"] for f in key["fees"]),
            "exact": abs(quote.total_cost() - key["true_total"]) <= MONEY_TOLERANCE,
            "headline_ok": abs(quote.headline_total - key["headline_total"]) <= MONEY_TOLERANCE,
            "true_total": quote.total_cost(), "key_total": key["true_total"], "warnings": list(quote.warnings)}


def read_sources(folder: Path, seed: int, levels) -> dict:
    sources = {"digital": folder / f"quote_{seed}.pdf"}
    sources.update({level: folder / f"quote_{seed}_{level}.jpg" for level in levels})
    return sources


def evaluate(seeds, layouts=None, levels=gq.SCAN_LEVELS, verbose=True) -> dict:
    results = {"digital": [], **{level: [] for level in levels}}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for n, seed in enumerate(seeds):
            layout = None if layouts is None else layouts[n % len(layouts)]
            key = gq.write_sample(folder, seed, layout, scans=tuple(levels))
            for mode, path in read_sources(folder, seed, levels).items():
                start = time.time()
                reading = ocr.read_lines(path)
                quote = quotes.read_quote(reading.lines)
                marked = mark(quote, key)
                marked.update(seed=seed, layout=key["layout"], seconds=round(time.time() - start, 2), confidence=reading.confidence)
                results[mode].append(marked)
                if verbose:
                    bad = [k for k, ok in marked["fields"].items() if not ok]
                    print(f"  seed {seed} {key['layout']:8} {mode:7} total {'OK ' if marked['exact'] else 'BAD'}"
                          f" {marked['seconds']:5.1f}s  wrong: {', '.join(bad) or '-'}", flush=True)
    return {m: r for m, r in results.items() if r}


def _summary(rows: list[dict]) -> dict:
    fields = [ok for r in rows for ok in r["fields"].values()]
    return {
        "quotes": len(rows), "exact_total": sum(r["exact"] for r in rows), "headline_ok": sum(r["headline_ok"] for r in rows),
        "field_accuracy": round(sum(fields) / len(fields), 4), "fields": len(fields),
        "fees_found": f"{sum(r['fees_found'] for r in rows)}/{sum(r['fees_in_key'] for r in rows)}",
        "false_fees": sum(r["extra_fees"] for r in rows),
        "hidden_flags_right": f"{sum(r['hidden_flags_right'] for r in rows)}/{sum(r['fees_in_key'] for r in rows)}",
        "hidden_fees_in_key": sum(r["hidden_in_key"] for r in rows), "seconds_per_quote": round(sum(r["seconds"] for r in rows) / len(rows), 2),
    }


def summarise(results: dict) -> dict:
    """For each way of reading: all quotes, then the layouts used while building the reader and the held-out layout apart."""
    out = {}
    for mode, rows in results.items():
        out[mode] = _summary(rows)
        for label, subset in (("built_around", [r for r in rows if r["layout"] != gq.HELD_OUT_LAYOUT]), ("held_out", [r for r in rows if r["layout"] == gq.HELD_OUT_LAYOUT])):
            if subset and len(subset) < len(rows):
                out[mode][label] = {k: v for k, v in _summary(subset).items() if k in ("quotes", "exact_total", "field_accuracy")}
    return out


def parse_seeds(text: str) -> range:
    a, _, b = text.partition("-")
    return range(int(a), int(b or a) + 1)


if __name__ == "__main__":
    args = sys.argv[1:]
    mode = args[0] if args and not args[0].startswith("--") else "design"
    opt = {a.split("=")[0]: a.split("=")[1] for a in args if a.startswith("--") and "=" in a}
    seeds = parse_seeds(opt["--seeds"]) if "--seeds" in opt else (DESIGN_SEEDS if mode == "design" else FINAL_SEEDS)
    layouts = opt["--layouts"].split(",") if "--layouts" in opt else None
    if "--engine" in opt:
        os.environ["DEALBRIDGE_OCR_ENGINE"] = opt["--engine"]
    levels = () if "--no-scans" in args else tuple(opt["--levels"].split(",")) if "--levels" in opt else gq.SCAN_LEVELS
    results = evaluate(seeds, layouts, levels)
    summary = summarise(results)
    print(json.dumps(summary, indent=1))
    if mode in ("final", "heldout"):  # the reportable runs are saved; "design" runs are only for debugging
        Path("runs").mkdir(exist_ok=True)
        engine = os.getenv("DEALBRIDGE_OCR_ENGINE", "rapidocr")
        path = Path("runs") / f"step9_quotes_{mode}_{engine}_{time.strftime('%Y%m%d_%H%M%S')}.json"
        path.write_text(json.dumps({"seeds": [seeds.start, seeds.stop - 1], "layouts": layouts, "engine": engine, "levels": list(levels),
                                    "summary": summary, "results": results}, indent=1))
        print("saved", path)
