"""Mark the contract checker (B5) against the answer keys of generated contracts, and count its false alarms.

  python eval_contracts.py design                    # seeds used while building the checker (not for reporting)
  python eval_contracts.py final                     # fresh seeds; saves runs/step9_contracts_final_<time>.json
Options: --seeds=300-309  --unseen=0.5 (share of clauses worded in ways the checker was not built around)  --clean (no planted risks)
         --mode=rules|llm|hybrid   rules: keyword checks only; llm: the language model alone, its answers checked against the contract;
                                   hybrid: both (the model needs a key, or LLM_PROVIDER=ollama for the local model)

A planted risk is *found* when the checker reports the same risk in the same clause (or reports the clause missing, for
the two risks planted by leaving a clause out). A finding that matches no planted risk is a *false alarm*.
"""
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import contracts
import generate_contracts as gc
import llm

DESIGN_SEEDS = range(100, 200)
FINAL_SEEDS = range(300, 310)


def mark(report: contracts.Report, key: dict) -> dict:
    planted = list(key["planted"])
    found, missed, matched = [], [], set()
    for item in planted:
        hit = next((i for i, f in enumerate(report.findings) if f.risk == item["risk"] and f.missing == item["missing"]
                    and (item["missing"] or f.clause == item["clause"])), None)
        if hit is None:
            missed.append(item)
            continue
        f = report.findings[hit]
        matched |= {i for i, g in enumerate(report.findings) if g.risk == f.risk and g.clause == f.clause and g.missing == f.missing}
        found.append({**item, "exposes_right": f.exposes == item["exposes"] or item["risk"] != "K7",
                      "severity_right": item.get("severity") in (None, f.severity)})
    false_alarms = [report.findings[i] for i in range(len(report.findings)) if i not in matched]
    clause_kind = {c["number"]: c for c in key["clauses"]}
    safe_clauses = sum(c["kind"] == "safe" for c in key["clauses"])
    on_safe = sum(1 for f in false_alarms if not f.missing and clause_kind.get(f.clause, {}).get("kind") == "safe")
    return {"planted": planted, "found": found, "missed": missed, "false_alarms": [(f.risk, f.clause, f.missing) for f in false_alarms],
            "safe_clauses": safe_clauses, "false_alarms_on_safe_clauses": on_safe}


def checker_for(mode: str):
    if mode == "rules":
        return lambda text: contracts.check_contract(text)
    caller = llm.json_caller()
    if mode == "llm":
        return lambda text: contracts.check_contract(text, llm=caller, rules=False)
    if mode == "hybrid":
        return lambda text: contracts.check_contract(text, llm=caller)
    raise SystemExit("mode must be rules, llm or hybrid")


def evaluate(seeds, unseen_share: float = 0.0, clean: bool = False, verbose: bool = True, mode: str = "rules") -> list[dict]:
    out = []
    check = checker_for(mode)
    for seed in seeds:
        text, key = gc.make_contract(seed, risks=() if clean else None, unseen_share=unseen_share)
        report = check(text)
        marked = mark(report, key)
        marked["notes"] = list(report.notes)
        marked["seed"] = seed
        marked["unseen_planted"] = sum(p.get("unseen", False) for p in key["planted"])
        out.append(marked)
        if verbose and (marked["missed"] or marked["false_alarms"]):
            print(f"  seed {seed}: missed {[(m['risk'], m['clause']) for m in marked['missed']]}  false alarms {marked['false_alarms']}")
    return out


def summarise(rows: list[dict]) -> dict:
    planted = sum(len(r["planted"]) for r in rows)
    found = sum(len(r["found"]) for r in rows)
    false_alarms = sum(len(r["false_alarms"]) for r in rows)
    flagged = found + false_alarms
    by_risk = defaultdict(lambda: [0, 0])
    for r in rows:
        for p in r["planted"]:
            by_risk[p["risk"]][1] += 1
        for f in r["found"]:
            by_risk[f["risk"]][0] += 1
    unseen = [(f["unseen"], True) for r in rows for f in r["found"]] + [(m["unseen"], False) for r in rows for m in r["missed"]]
    summary = {
        "contracts": len(rows), "planted_risks": planted, "found": found, "recall": round(found / planted, 4) if planted else None,
        "false_alarms": false_alarms, "false_alarms_per_contract": round(false_alarms / len(rows), 3),
        "precision": round(found / flagged, 4) if flagged else None,
        "safe_clauses": sum(r["safe_clauses"] for r in rows), "false_alarms_on_safe_clauses": sum(r["false_alarms_on_safe_clauses"] for r in rows),
        "wrong_side_k7": sum(not f["exposes_right"] for r in rows for f in r["found"]),
        "wrong_severity_k3": sum(not f["severity_right"] for r in rows for f in r["found"]),
        "by_risk": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_risk.items(), key=lambda kv: int(kv[0][1:]))},
        "false_alarm_risks": dict(Counter(f[0] for r in rows for f in r["false_alarms"])),
    }
    seen_rows = [(u, ok) for u, ok in unseen if not u]
    unseen_rows = [(u, ok) for u, ok in unseen if u]
    if unseen_rows:
        summary["recall_seen_wording"] = f"{sum(ok for _, ok in seen_rows)}/{len(seen_rows)}"
        summary["recall_unseen_wording"] = f"{sum(ok for _, ok in unseen_rows)}/{len(unseen_rows)}"
    return summary


def parse_seeds(text: str) -> range:
    a, _, b = text.partition("-")
    return range(int(a), int(b or a) + 1)


if __name__ == "__main__":
    args = sys.argv[1:]
    kind = args[0] if args and not args[0].startswith("--") else "design"
    opt = {a.split("=")[0]: a.split("=")[1] for a in args if a.startswith("--") and "=" in a}
    seeds = parse_seeds(opt["--seeds"]) if "--seeds" in opt else (DESIGN_SEEDS if kind == "design" else FINAL_SEEDS)
    mode = opt.get("--mode", "rules")
    llm.reset_usage()
    rows = evaluate(seeds, float(opt.get("--unseen", 0)), "--clean" in args, mode=mode)
    summary = summarise(rows)
    summary["mode"] = mode
    if mode != "rules":
        summary["model_calls"], summary["cache_hits"] = llm.USAGE["calls"], llm.USAGE["cache_hits"]
        summary["tokens"] = llm.USAGE["prompt_tokens"] + llm.USAGE["completion_tokens"]
        summary["provider"], summary["notes"] = llm.provider_name(), sum(len(r["notes"]) for r in rows)
    print(json.dumps(summary, indent=1))
    if kind in ("final", "heldout"):
        Path("runs").mkdir(exist_ok=True)
        path = Path("runs") / f"step9_contracts_{kind}_{mode}_{time.strftime('%Y%m%d_%H%M%S')}.json"
        path.write_text(json.dumps({"seeds": [seeds.start, seeds.stop - 1], "options": opt, "clean": "--clean" in args, "summary": summary, "rows": rows}, indent=1))
        print("saved", path)
