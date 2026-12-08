"""The contract checker (B5) on REAL contracts: CUAD v1 by The Atticus Project (CC BY 4.0), 510 commercial contracts that companies
filed with the US Securities and Exchange Commission, each labelled by lawyers for 41 kinds of clause.

    python eval_cuad.py                 the supply-type contracts (supply, distributor, reseller, manufacturing, maintenance,
                                        outsourcing and service agreements), keyword rules only: free, about a minute
    python eval_cuad.py --all           all 510 contracts
    python eval_cuad.py --others        only the 343 contracts that are not supply-type (a fresh set: the two rule fixes of 3 December
                                        2026 were found by looking at the supply-type contracts, so these show whether they hold)
    python eval_cuad.py --llm --n 10    the language model as well, on the first 10 (uses the provider in .env; tokens)
    --tag NAME                          added to the name of the result file

The data is downloaded once to data/real_documents/cuad (git-ignored): CUAD_v1.zip from zenodo.org/records/4595826, unpacked to
txt/c001.txt ... with index.csv (the original file names) and master_clauses.csv (the lawyers' labels).

Five of the checker's twelve risks have a matching CUAD label, so only these are scored:
  K1  unlimited liability           <- "Uncapped Liability" is Yes
  K11 no limit on liability stated  <- "Cap On Liability" is No
  K3  automatic renewal             <- a "Renewal Term" is given
  K8  exclusivity or a minimum      <- "Exclusivity" or "Minimum Commitment" is Yes
  K12 foreign law or courts         <- a "Governing Law" is given that is not Indian (every CUAD contract is under foreign law)
The other seven (K2 indemnity, K4 late interest, K5 one-sided termination, K6 price changes, K7 payment terms, K9 extra charges,
K10 warranty disclaimed) have no matching label and are not scored. The labels are close to the risks but not identical (CUAD's
"Uncapped Liability" also counts carve-outs from a cap, and its "Renewal Term" also counts renewals by option), so the numbers show
how well the checker transfers to real, lawyer-written US contracts, not an exact accuracy.

Results: printed, and saved to runs/cuad_eval_<date>.json (per risk: experts' count, flagged, agreement, recall, precision).
"""
import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd

import contracts

CUAD = Path("data/real_documents/cuad")
SUPPLY_TYPES = ("SUPPLY", "DISTRIBUTOR", "RESELLER", "MANUFACTURING", "MAINTENANCE", "OUTSOURCING", "SERVICE")
SCORED = ("K1", "K11", "K3", "K8", "K12")
NAMES = {"K1": "Unlimited liability", "K11": "No limit on liability stated", "K3": "Automatic renewal", "K8": "Exclusivity or a minimum",
         "K12": "Foreign law or courts"}


def _key(name: str) -> str:
    """A file name without its extension or punctuation, so the text files and the label rows can be matched."""
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\.(pdf|txt)$", "", str(name).strip(), flags=re.I).lower())


def _given(value) -> bool:
    return isinstance(value, str) and value.strip() not in ("", "[]", "No", "nan")


def truth(row: pd.Series) -> dict:
    """What the lawyers' labels say about the five scored risks."""
    law = str(row.get("Governing Law-Answer", "") or "")
    return {"K1": row["Uncapped Liability-Answer"] == "Yes",
            "K11": row["Cap On Liability-Answer"] == "No",
            "K3": _given(row.get("Renewal Term-Answer")),
            "K8": row["Exclusivity-Answer"] == "Yes" or row["Minimum Commitment-Answer"] == "Yes",
            "K12": _given(law) and not re.search(r"india|karnataka", law, re.I)}


def load(all_types: bool, others: bool = False) -> list[dict]:
    index = pd.read_csv(CUAD / "index.csv")
    labels = pd.read_csv(CUAD / "master_clauses.csv")
    labels["key"] = labels["Filename"].map(_key)
    by_key = {k: r for k, r in labels.set_index("key").iterrows()}
    out = []
    for _, r in index.iterrows():
        row = by_key.get(_key(r.original_name))
        if row is None:
            continue
        kind = next((t for t in SUPPLY_TYPES if t in r.original_name.upper()), None)
        if (kind and not others) or all_types or (others and not kind):
            out.append({"id": r.id, "name": r.original_name, "kind": kind or "OTHER", "truth": truth(row)})
    return out


def score(rows: list[dict], flagged_key: str) -> dict:
    out = {}
    for k in SCORED:
        tp = sum(r["truth"][k] and k in r[flagged_key] for r in rows)
        fp = sum(not r["truth"][k] and k in r[flagged_key] for r in rows)
        fn = sum(r["truth"][k] and k not in r[flagged_key] for r in rows)
        tn = len(rows) - tp - fp - fn
        out[k] = {"risk": NAMES[k], "experts_marked": tp + fn, "flagged": tp + fp, "agree": tp + tn, "agreement_%": round(100 * (tp + tn) / len(rows), 1),
                  "recall_%": round(100 * tp / (tp + fn), 1) if tp + fn else None, "precision_%": round(100 * tp / (tp + fp), 1) if tp + fp else None}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="all 510 contracts, not only the supply-type ones")
    ap.add_argument("--llm", action="store_true", help="also run the language model reading (tokens)")
    ap.add_argument("--n", type=int, default=0, help="only the first n contracts")
    ap.add_argument("--others", action="store_true", help="only the contracts that are not supply-type")
    ap.add_argument("--tag", default="", help="added to the result file's name")
    args = ap.parse_args()
    if not (CUAD / "master_clauses.csv").exists():
        sys.exit(f"CUAD is not in {CUAD}. See the top of this file for how to get it.")
    rows = load(args.all, args.others)
    if args.n:
        rows = rows[:args.n]
    pb = contracts.load_playbook()
    caller = None
    if args.llm:
        import llm
        caller = llm.json_caller(None)
    for i, r in enumerate(rows, 1):
        text = (CUAD / "txt" / f"{r['id']}.txt").read_text(encoding="utf8", errors="replace")
        report = contracts.check_contract(text, pb)
        r["clauses"] = sum(1 for c in report.clauses if c.number)
        r["rules"] = sorted({f.risk for f in report.findings})
        if caller is not None:
            both = contracts.check_contract(text, pb, llm=caller)
            r["with_llm"] = sorted({f.risk for f in both.findings})
            r["llm_notes"] = list(both.notes)
        if i % 25 == 0:
            print(f"  {i} of {len(rows)} contracts read", flush=True)
    result = {"date": date.today().isoformat(), "contracts": len(rows), "kinds": pd.Series([r["kind"] for r in rows]).value_counts().to_dict(),
              "rules": score(rows, "rules")}
    if args.llm:
        result["with_llm"] = score(rows, "with_llm")
    result["rows"] = [{k: r[k] for k in r if k != "truth"} | {"truth": [k for k, v in r["truth"].items() if v]} for r in rows]
    scope = "_all" if args.all else "_others" if args.others else ""
    out = Path("runs") / f"cuad_eval_{date.today():%Y%m%d}{scope}{'_llm' if args.llm else ''}{'_' + args.tag if args.tag else ''}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, indent=1), encoding="utf8")
    print(f"\n{len(rows)} real contracts ({', '.join(f'{k.lower()} {v}' for k, v in result['kinds'].items())})")
    for mode in ("rules", "with_llm"):
        if mode not in result:
            continue
        print(f"\n{'Keyword rules' if mode == 'rules' else 'Rules and the language model'}:")
        print(f"  {'risk':34} {'experts':>8} {'flagged':>8} {'agree':>7} {'recall':>7} {'precision':>9}")
        for k, s in result[mode].items():
            rec = "-" if s["recall_%"] is None else f"{s['recall_%']}%"
            pre = "-" if s["precision_%"] is None else f"{s['precision_%']}%"
            print(f"  {k + ' ' + s['risk']:34} {s['experts_marked']:>8} {s['flagged']:>8} {s['agreement_%']:>6}% {rec:>7} {pre:>9}")
    print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
