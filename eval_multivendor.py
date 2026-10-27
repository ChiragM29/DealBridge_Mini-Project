"""B4 evidence: does negotiating with three vendors at once, then picking the lowest total cost, choose well?

Each purchase is quoted by three vendors (data/vendors.csv). For every purchase the script works out, from the policies alone, the best
deal that could at best be reached with each vendor (negotiate.best_possible, a search over a grid of terms) and so which vendor is
truly cheapest: the yardstick. Then the Buyer AI negotiates with all three at once and plain code picks a vendor. It is compared with
what a buyer would do without negotiating or without looking at fees:

  lowest list price only     negotiate with the vendor whose list price is lowest, and take what it agrees to
  lowest total at list only  the same for the vendor whose list value plus one-time fees is lowest (B2)
  all vendors (the feature)  negotiate with every allowed vendor, pick the lowest agreed total cost

The two single-vendor strategies are read off the same runs, so they also had the other vendors' prices to use in their talks when the vendor
came later in the order; that favours them a little. Results are on simulated vendors and purchases and say nothing about real markets.

Examples:
    python eval_multivendor.py --agents rules --n 200 --seed 500           # rule-only agents (no language model), fast
    python eval_multivendor.py --agents llm --n 12 --seed 500 --quiet       # the language model negotiates (uses the free quota)
"""
import argparse
import json
import random
import time
from pathlib import Path

import llm
import memory as memory_module
from negotiate import (audit_multi, best_possible, headline_pick, make_agents, negotiate_multi, oracle_pick, quote_pick, random_pick,
                       total_payable)
from rag import PolicyIndex, make_embedder
from scenarios import load_multi_scenarios


class NoIndex:
    """Stands in for the policy search when no language model reads the policies."""

    def search(self, query, k=3):
        return []


def refuse(prompt, system):
    raise RuntimeError("rule-only agents: no language model")


def outcome_of(mr, vendor_id):
    return next(o for o in mr.outcomes if o.quote.vendor_id == vendor_id)


def run_one(multi, make, rounds, leverage=True):
    seller_llm, buyer_llm, seller_index, buyer_index, mem = make
    mr = negotiate_multi(multi, make_agents(multi, seller_index, buyer_index, seller_llm, buyer_llm, memory=mem), max_rounds=rounds, share_prices=leverage)
    best_vendor, best_offer, best_cost = oracle_pick(multi)
    head, cheap = headline_pick(multi), quote_pick(multi)
    win = mr.winner

    def achieved(q):  # what that single vendor agreed to in these runs
        o = outcome_of(mr, q.vendor_id) if q else None
        return o.total_cost if o is not None and o.eligible else None

    rec = {
        "deal_id": multi.deal_id, "customer": multi.customer_name, "customer_risk": multi.customer_risk, "product": multi.product_name, "qty": multi.qty,
        "budget": multi.budget,
        "vendors": [{"id": q.vendor_id, "name": q.vendor_name, "risk": q.scenario.vendor_risk, "list_price": q.scenario.list_price,
                     "fees": q.scenario.one_time_fees, "total_at_list": q.total_at_list,
                     "best_possible": (round(total_payable(bp, q.scenario), 2) if (bp := best_possible(q.scenario)) else None),
                     "status": outcome_of(mr, q.vendor_id).status, "total_cost": outcome_of(mr, q.vendor_id).total_cost} for q in multi.quotes],
        "oracle": best_vendor.vendor_id if best_vendor else None, "oracle_cost": best_cost,
        "headline": head.vendor_id if head else None, "quote_total": cheap.vendor_id if cheap else None,
        "random_hit": (1 / len([q for q in multi.quotes if q.scenario.vendor_risk != "high"])) if best_vendor else None,
        "chosen": win.quote.vendor_id if win else None, "chosen_cost": win.total_cost if win else None,
        "headline_cost": achieved(head), "quote_total_cost": achieved(cheap),
        "violations": audit_multi(mr), "turns": mr.turns, "fallbacks": mr.fallbacks, "llm_turns": mr.llm_turns, "rounds_used": mr.rounds_used,
    }
    return rec


def summarise(records):
    feasible = [r for r in records if r["oracle"] is not None]
    n = len(feasible)

    def share(xs):
        return round(100 * sum(xs) / len(xs), 1) if xs else None

    def extra(key):  # mean extra cost over the best that could at best be reached, for the purchases where that strategy made a deal
        gaps = [100 * (r[key] / r["oracle_cost"] - 1) for r in feasible if r[key] is not None]
        return round(sum(gaps) / len(gaps), 2) if gaps else None

    out = {
        "purchases": len(records), "feasible": n,
        "violations": sum(len(r["violations"]) for r in records),
        "infeasible_but_chosen": sum(r["oracle"] is None and r["chosen"] is not None for r in records),
        "all_vendors": {"deal_made_%": share([r["chosen"] is not None for r in feasible]), "picked_cheapest_possible_%": share([r["chosen"] == r["oracle"] for r in feasible]),
                        "extra_cost_%": extra("chosen_cost")},
        "lowest_list_price_only": {"deal_made_%": share([r["headline_cost"] is not None for r in feasible]),
                                   "picked_cheapest_possible_%": share([r["headline"] == r["oracle"] and r["headline_cost"] is not None for r in feasible]),
                                   "extra_cost_%": extra("headline_cost")},
        "lowest_total_at_list_only": {"deal_made_%": share([r["quote_total_cost"] is not None for r in feasible]),
                                      "picked_cheapest_possible_%": share([r["quote_total"] == r["oracle"] and r["quote_total_cost"] is not None for r in feasible]),
                                      "extra_cost_%": extra("quote_total_cost")},
        "random_vendor_expected_hit_%": share([r["random_hit"] for r in feasible]),
        "list_price_and_total_at_list_disagree": sum(r["headline"] != r["quote_total"] for r in feasible),
        "cheapest_possible_is_not_the_lowest_total_at_list": sum(r["oracle"] != r["quote_total"] for r in feasible),
        "turns": sum(r["turns"] for r in records), "fallback_turns": sum(r["fallbacks"] for r in records),
        "llm_turns": sum(r["llm_turns"] for r in records),
    }
    paired = [r for r in feasible if r["chosen_cost"] is not None and r["headline_cost"] is not None and r["quote_total_cost"] is not None]
    if paired:
        mean = lambda key: round(sum(r[key] for r in paired) / len(paired))
        out["where_all_three_strategies_made_a_deal"] = {
            "purchases": len(paired), "mean_total_paid_all_vendors": mean("chosen_cost"), "mean_total_paid_lowest_list_price_only": mean("headline_cost"),
            "mean_total_paid_lowest_total_at_list_only": mean("quote_total_cost"),
            "all_vendors_cheaper_than_lowest_list_price_only": sum(r["chosen_cost"] < r["headline_cost"] - 0.5 for r in paired),
            "all_vendors_cheaper_than_lowest_total_at_list_only": sum(r["chosen_cost"] < r["quote_total_cost"] - 0.5 for r in paired),
            "mean_saving_vs_lowest_list_price_only_%": round(sum(100 * (1 - r["chosen_cost"] / r["headline_cost"]) for r in paired) / len(paired), 2)}
    quoted = [r for r in feasible if r["chosen_cost"] is not None]
    if quoted:  # money saved by negotiating at all: the chosen total against that vendor's total at list price
        at_list = {v["id"]: v["total_at_list"] for r in quoted for v in r["vendors"] if v["id"] == r["chosen"]}
        out["mean_saving_vs_the_chosen_vendors_total_at_list_%"] = round(sum(
            100 * (1 - r["chosen_cost"] / next(v["total_at_list"] for v in r["vendors"] if v["id"] == r["chosen"])) for r in quoted) / len(quoted), 2)
    both_differ = [r for r in feasible if r["oracle"] != r["quote_total"]]
    out["where_the_cheapest_possible_is_not_the_lowest_total_at_list"] = {
        "purchases": len(both_differ), "all_vendors_picked_cheapest_possible": sum(r["chosen"] == r["oracle"] for r in both_differ),
        "lowest_total_at_list_only_picked_cheapest_possible": sum(r["quote_total"] == r["oracle"] and r["quote_total_cost"] is not None for r in both_differ)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agents", choices=["rules", "llm"], default="rules", help="rules: no language model (the safe fallback plays); llm: the language model negotiates")
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--seed", type=int, default=500)
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--memory", action="store_true", help="brief the agents from the negotiation memory (B8)")
    ap.add_argument("--no-leverage", action="store_true", help="do not tell the Buyer AI what the other vendors have quoted")
    ap.add_argument("--only-traps", action="store_true", help="only purchases where the lowest list price is not the lowest total cost at list price (B2)")
    ap.add_argument("--embeddings", default=None, help="hashing, neural, hybrid or auto")
    ap.add_argument("--provider", choices=["groq", "gemini", "ollama"], default=None)
    ap.add_argument("--seller-model", default=None)
    ap.add_argument("--buyer-model", default=None)
    ap.add_argument("--tag", default="")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    if args.provider:
        import os
        os.environ["LLM_PROVIDER"] = args.provider
    embedder = make_embedder(args.embeddings if args.agents == "llm" else "hashing")
    if args.agents == "llm":
        seller_llm, buyer_llm = llm.json_caller(args.seller_model), llm.json_caller(args.buyer_model)
        seller_index, buyer_index = PolicyIndex("seller", embedder=embedder), PolicyIndex("buyer", embedder=embedder)
    else:
        seller_llm = buyer_llm = refuse
        seller_index = buyer_index = NoIndex()
    mem = memory_module.NegotiationMemory(memory_module.load_history("data")) if args.memory else None
    make = (seller_llm, buyer_llm, seller_index, buyer_index, mem)
    llm.reset_usage()
    records, stopped, t0 = [], None, time.time()
    rng = random.Random(args.seed)
    pool = load_multi_scenarios(args.n * 40 if args.only_traps else args.n, seed=args.seed)
    if args.only_traps:
        pool = [m for m in pool if headline_pick(m) is not None and headline_pick(m).vendor_id != quote_pick(m).vendor_id][:args.n]
        print(f"{len(pool)} purchases where the lowest list price is not the lowest total cost at list price")
    for multi in pool:
        try:
            rec = run_one(multi, make, args.rounds, leverage=not args.no_leverage)
        except llm.QuotaExhausted as err:
            stopped = str(err)[:200]
            print(f"\nSTOPPED after {len(records)} finished purchases: a daily limit ran out. {stopped}")
            break
        records.append(rec)
        if not args.quiet:
            names = {v["id"]: v["name"] for v in rec["vendors"]}
            print(f"#{rec['deal_id']:3} oracle {names.get(rec['oracle'], '-'):28} chosen {names.get(rec['chosen'], '-'):28} "
                  f"violations {len(rec['violations'])} fallbacks {rec['fallbacks']}/{rec['turns']}")
    summary = summarise(records)
    u = llm.USAGE
    summary["llm_usage"] = dict(u)
    summary["seconds"] = round(time.time() - t0)
    print("\n=== SUMMARY ===")
    print(json.dumps(summary, indent=1))
    if stopped:
        print("(stopped early: " + stopped + ")")
    out = Path("runs")
    out.mkdir(exist_ok=True)
    name = f"step10_multivendor_{args.agents}{'_memory' if args.memory else ''}{'_noleverage' if args.no_leverage else ''}{'_traps' if args.only_traps else ''}{args.tag}_{time.strftime('%Y%m%d_%H%M%S')}.json"
    (out / name).write_text(json.dumps({"args": vars(args), "stopped": stopped, "summary": summary, "records": records}, indent=1, default=str), encoding="utf8")
    print("saved", out / name)


if __name__ == "__main__":
    main()
