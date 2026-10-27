"""B8 evidence: does the negotiation memory hold something worth showing the agents?

The history is simulated with hidden rules (memory.generate_history), so the question can be put exactly: for the most recent deal of each
customer (or purchase from each vendor), how well do the EARLIER negotiations of the same partner predict it, compared with a model that
has no memory of that partner? Nothing from the held-out negotiation, or from any later one, is used.

  predicting the discount a customer settles at     memory: the mean of its earlier deals;   no memory: the mean of other customers of the same size
  predicting how far above that it first asks       memory: its earlier gaps;                no memory: the mean gap of all other customers
  predicting its payment period (45 or 60 days)     memory: its most common earlier period;  no memory: the most common period of all other customers
  predicting how late a vendor delivers             memory: the vendor's earlier deliveries; no memory: the mean of vendors of the same risk level
  finding the most similar earlier negotiation      the search must return the same partner's negotiations, and the same product first when there is one

A design run (the seed the generator was written with) is shown beside runs on seeds that were never used while writing it. Because the
hidden rules are written by us, this shows that the memory finds what is there to be found, not that real customers behave like this.

    python eval_memory.py                  # five fresh seeds plus the design seed, offline embeddings
    python eval_memory.py --embeddings auto
"""
import argparse
import json
import time
from collections import Counter
from pathlib import Path
from statistics import mean

import pandas as pd

import memory as M
from rag import make_embedder

DESIGN_SEED = 42
FRESH_SEEDS = [101, 102, 103, 104, 105]


def split_latest(records, kind, min_won):
    """For each partner with enough history: (partner id, the latest won negotiation held out, the earlier ones)."""
    out = []
    by = {}
    for r in records:
        if r.partner_kind == kind:
            by.setdefault(r.partner_id, []).append(r)
    for pid, recs in by.items():
        recs = sorted(recs, key=lambda r: (r.day, r.nid))
        won = [r for r in recs if r.outcome == "won"]
        if len(won) < min_won:
            continue
        held = won[-1]
        earlier = [r for r in recs if (r.day, r.nid) < (held.day, held.nid)]
        if any(r.outcome == "won" for r in earlier):
            out.append((pid, held, earlier))
    return out


def evaluate(seed, embedder):
    customers, vendors, products = (pd.read_csv(f"data/{n}.csv") for n in ("customers", "vendors", "products"))
    records = M.generate_history(customers, vendors, products, seed)
    size_of, risk_of = customers.set_index("customer_id")["size"], vendors.set_index("vendor_id")["risk_level"]
    res = {"seed": seed, "records": len(records)}

    # ---- customers: the settled discount, the first-ask gap and the payment period
    rows = []
    cust = split_latest(records, "customer", 3)
    for pid, held, earlier in cust:
        won_before = [r for r in earlier if r.outcome == "won"]
        others = [r for r in records if r.partner_kind == "customer" and r.partner_id != pid and r.outcome == "won" and r.day < held.day]
        same_size = [r for r in others if size_of[r.partner_id] == size_of[pid]]
        gap = lambda rs: mean(r.first_ask - r.discount for r in rs)
        days = lambda rs: Counter(r.payment_days for r in rs).most_common(1)[0][0]
        rows.append({"n_before": len(won_before),
                     "disc_mem": abs(mean(r.discount for r in won_before) - held.discount), "disc_size": abs(mean(r.discount for r in same_size) - held.discount),
                     "disc_all": abs(mean(r.discount for r in others) - held.discount),
                     "gap_mem": abs(gap(won_before) - (held.first_ask - held.discount)), "gap_all": abs(gap(others) - (held.first_ask - held.discount)),
                     "days_mem": days(won_before) == held.payment_days, "days_all": days(others) == held.payment_days})
    df = pd.DataFrame(rows)
    res["customers"] = {
        "tested": len(df),
        "discount_mae_memory": round(df.disc_mem.mean(), 2), "discount_mae_same_size_mean": round(df.disc_size.mean(), 2), "discount_mae_overall_mean": round(df.disc_all.mean(), 2),
        "memory_closer_than_same_size_%": round(100 * (df.disc_mem < df.disc_size).mean(), 1),
        "first_ask_gap_mae_memory": round(df.gap_mem.mean(), 2), "first_ask_gap_mae_overall": round(df.gap_all.mean(), 2),
        "payment_days_right_memory_%": round(100 * df.days_mem.mean(), 1), "payment_days_right_overall_%": round(100 * df.days_all.mean(), 1),
        "by_earlier_deals": {label: {"customers": int(((df.n_before >= lo) & (df.n_before <= hi)).sum()),
                                     "memory_abs_error_sum": float(df[(df.n_before >= lo) & (df.n_before <= hi)].disc_mem.sum()),
                                     "same_size_abs_error_sum": float(df[(df.n_before >= lo) & (df.n_before <= hi)].disc_size.sum())}
                             for label, lo, hi in (("1 to 2", 1, 2), ("3 to 5", 3, 5), ("6 or more", 6, 99))},
    }

    # ---- vendors: lateness of the latest delivery and the settled discount
    vrows = []
    for pid, held, earlier in split_latest(records, "vendor", 2):
        late_before = [r.late_days for r in earlier if r.outcome == "won" and r.late_days is not None]
        won_before = [r for r in earlier if r.outcome == "won"]
        peers = [r for r in records if r.partner_kind == "vendor" and r.partner_id != pid and r.outcome == "won" and r.late_days is not None
                 and risk_of[r.partner_id] == risk_of[pid] and r.day < held.day]
        if not late_before or not peers:
            continue
        vrows.append({"late_mem": abs(mean(late_before) - held.late_days), "late_risk": abs(mean(r.late_days for r in peers) - held.late_days),
                      "disc_mem": abs(mean(r.discount for r in won_before) - held.discount)})
    vf = pd.DataFrame(vrows)
    res["vendors"] = {"tested": len(vf), "late_days_mae_memory": round(vf.late_mem.mean(), 2) if len(vf) else None,
                      "late_days_mae_same_risk_mean": round(vf.late_risk.mean(), 2) if len(vf) else None}

    # ---- searching: a memory that does not contain the held-out negotiations is asked about them
    held_ids = {h.nid for _, h, _ in cust}
    mem = M.NegotiationMemory([r for r in records if r.nid not in held_ids], embedder)
    right_partner = same_product = chance = eligible = 0
    for pid, held, earlier in cust:
        found = mem.recall("customer", pid, f"{held.product_name} {held.qty}", k=3)
        right_partner += all(r.partner_id == pid and r.partner_kind == "customer" for r in found)
        pool = [r for r in mem.history("customer", pid)]
        same = [r for r in pool if r.product_name == held.product_name]
        if same:
            eligible += 1
            same_product += found[0].product_name == held.product_name
            chance += len(same) / len(pool)
    res["search"] = {"queries": len(cust), "all_results_from_the_right_customer_%": round(100 * right_partner / len(cust), 1),
                     "queries_with_an_earlier_same_product_negotiation": eligible,
                     "top_result_is_the_same_product_%": round(100 * same_product / eligible, 1) if eligible else None,
                     "chance_%": round(100 * chance / eligible, 1) if eligible else None}
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--embeddings", default="hashing", help="hashing (offline), neural, hybrid or auto")
    ap.add_argument("--seeds", type=int, nargs="*", default=[DESIGN_SEED] + FRESH_SEEDS)
    args = ap.parse_args()
    embedder = make_embedder(args.embeddings)
    print(f"search embeddings: {embedder.name}")
    runs = [evaluate(s, embedder) for s in args.seeds]
    for r in runs:
        tag = "design seed" if r["seed"] == DESIGN_SEED else "fresh seed"
        c, v, s = r["customers"], r["vendors"], r["search"]
        print(f"\n{tag} {r['seed']}: {r['records']} negotiations; {c['tested']} customers and {v['tested']} vendors tested")
        print(f"  discount a customer settles at, mean error in points:  memory {c['discount_mae_memory']}   same-size mean {c['discount_mae_same_size_mean']}   "
              f"overall mean {c['discount_mae_overall_mean']}   (memory closer than same-size for {c['memory_closer_than_same_size_%']}%)")
        print(f"  first-ask gap, mean error in points:  memory {c['first_ask_gap_mae_memory']}   overall mean {c['first_ask_gap_mae_overall']}")
        print(f"  payment period right:  memory {c['payment_days_right_memory_%']}%   overall most common {c['payment_days_right_overall_%']}%")
        print(f"  vendor delivery lateness, mean error in days:  memory {v['late_days_mae_memory']}   same-risk mean {v['late_days_mae_same_risk_mean']}")
        print(f"  search: {s['all_results_from_the_right_customer_%']}% of searches returned only the right customer; the top result had the same product in "
              f"{s['top_result_is_the_same_product_%']}% of {s['queries_with_an_earlier_same_product_negotiation']} searches (chance {s['chance_%']}%)")
    fresh = [r for r in runs if r["seed"] != DESIGN_SEED]
    if fresh:
        avg = lambda f: round(mean(f(r) for r in fresh), 2)
        summary = {"fresh_seeds": [r["seed"] for r in fresh],
                   "discount_mae_memory": avg(lambda r: r["customers"]["discount_mae_memory"]), "discount_mae_same_size_mean": avg(lambda r: r["customers"]["discount_mae_same_size_mean"]),
                   "discount_mae_overall_mean": avg(lambda r: r["customers"]["discount_mae_overall_mean"]),
                   "first_ask_gap_mae_memory": avg(lambda r: r["customers"]["first_ask_gap_mae_memory"]), "first_ask_gap_mae_overall": avg(lambda r: r["customers"]["first_ask_gap_mae_overall"]),
                   "payment_days_right_memory_%": avg(lambda r: r["customers"]["payment_days_right_memory_%"]), "payment_days_right_overall_%": avg(lambda r: r["customers"]["payment_days_right_overall_%"]),
                   "late_days_mae_memory": avg(lambda r: r["vendors"]["late_days_mae_memory"]), "late_days_mae_same_risk_mean": avg(lambda r: r["vendors"]["late_days_mae_same_risk_mean"]),
                   "top_result_same_product_%": avg(lambda r: r["search"]["top_result_is_the_same_product_%"]), "chance_%": avg(lambda r: r["search"]["chance_%"]),
                   "right_customer_%": avg(lambda r: r["search"]["all_results_from_the_right_customer_%"])}
        pooled = {}
        for label in ("1 to 2", "3 to 5", "6 or more"):
            parts = [r["customers"]["by_earlier_deals"][label] for r in fresh]
            n = sum(p["customers"] for p in parts)
            pooled[label] = {"customers": n, "memory_mae": round(sum(p["memory_abs_error_sum"] for p in parts) / n, 2),
                             "same_size_mae": round(sum(p["same_size_abs_error_sum"] for p in parts) / n, 2)}
        summary["discount_mae_by_number_of_earlier_deals_pooled_over_fresh_seeds"] = pooled
        summary["memory_closer_than_same_size_%_by_seed"] = [r["customers"]["memory_closer_than_same_size_%"] for r in fresh]
        print("\nMean over the fresh seeds:", json.dumps(summary, indent=1))
    out = Path("runs")
    out.mkdir(exist_ok=True)
    path = out / f"step10_memory_{embedder.name}_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps({"embeddings": embedder.name, "runs": runs, "fresh_mean": summary if fresh else None}, indent=1), encoding="utf8")
    print("saved", path)


if __name__ == "__main__":
    main()
