"""E2, the language-model half: does the win-probability model pick better discounts than a language model asked to choose one?

The same simulated histories and the same new deals as eval_pricing.py (histories 200 to 204, the first 40 deals of each). For each deal the language model is told what a
seller would know (product, quantity, list price, unit cost, the customer's size and risk, the allowed range of discounts and the terms that apply) and
asked to choose the discount that earns the most expected profit. Its choice is moved to the nearest allowed offer on the usual terms (as the rule gate would
do), and every method is scored by its TRUE expected profit, as in eval_pricing.py. Share = share of the best possible expected profit.

    python eval_llm_discount.py            # about 200 model calls (some 100,000 tokens)
"""
import json
import time
from pathlib import Path

import numpy as np

import llm
import tools
from generate_data import QTY_RANGE, generate, win_probability
from ml.pricing import (WinModel, feasible_offers, fixed_discount_offer, offer_features, pick_best, standard_terms, win_training_frame)
from rules import SellerPolicy

SEEDS, PER_SEED = range(200, 205), 40
RATE = SellerPolicy().cost_of_capital_percent
SYSTEM = "You are a pricing assistant for a hardware reseller in India. Reply with one JSON object only."


def ask_discount(ask, product, qty, list_price, unit_cost, size, risk, usual) -> float | None:
    lo, hi = min(o.discount_percent for o in usual), max(o.discount_percent for o in usual)
    t = usual[0]
    prompt = (f"A {size} customer ({risk} credit risk) wants {qty} x {product}. List price Rs {list_price:,.0f} each; our unit cost Rs {unit_cost:,.0f} each. "
              f"Terms that apply: {t.advance_percent:g}% advance, payment in {t.payment_days} days. The allowed discount is from {lo:g}% to {hi:g}%. "
              "A bigger discount makes the customer more likely to accept but lowers the profit if they do. Choose the discount that earns the most "
              'expected profit. Reply with {"discount_percent": number}.')
    try:
        raw = ask(prompt, SYSTEM)
        return float(raw["discount_percent"])
    except llm.QuotaExhausted:
        raise
    except Exception:
        return None


def main():
    ask = llm.json_caller()
    llm.reset_usage()
    totals = {k: 0.0 for k in ("fixed", "model_discount", "llm", "oracle")}
    n_scen, unusable, chosen = 0, 0, []
    per_seed = []
    for seed in SEEDS:
        customers, products, deals = generate(seed=seed, n_customers=50, n_deals=500)
        X, y, _ = win_training_frame(customers, deals)
        model = WinModel().fit(X, y)
        rng = np.random.default_rng(10_000 + seed)
        seed_tot, seed_n = {k: 0.0 for k in totals}, 0
        for _ in range(200):  # the same draws as compare_pricing; only the first PER_SEED usable deals are used
            c = customers.iloc[int(rng.integers(len(customers)))]
            p = products.iloc[int(rng.integers(len(products)))]
            qty = int(rng.integers(*QTY_RANGE[c["size"]]))
            size, unit_cost = c["size"], float(p["unit_cost"])
            offers = feasible_offers(qty, float(p["list_price"]), unit_cost, c["risk_level"])
            usual = standard_terms(offers, c["risk_level"])
            fixed = fixed_discount_offer(qty, float(p["list_price"]), unit_cost, c["risk_level"])
            if not usual or fixed is None:
                continue
            if seed_n >= PER_SEED:
                break
            truth = lambda os: [win_probability(o.discount_percent, o.payment_days, o.advance_percent, size) for o in os]
            want = ask_discount(ask, p["name"], qty, float(p["list_price"]), unit_cost, size, c["risk_level"], usual)
            if want is None:
                unusable += 1
                want = fixed.discount_percent  # an unreadable answer falls back to the fixed discount
            llm_offer = min(usual, key=lambda o: abs(o.discount_percent - want))
            picks = {"fixed": fixed, "model_discount": pick_best(usual, model.probabilities(offer_features(usual, size)), unit_cost, RATE).offer,
                     "llm": llm_offer, "oracle": pick_best(offers, truth(offers), unit_cost, RATE).offer}
            for name, o in picks.items():
                v = truth([o])[0] * tools.profit(o, unit_cost, RATE)
                totals[name] += v
                seed_tot[name] += v
            chosen.append((want, picks["model_discount"].discount_percent, picks["oracle"].discount_percent))
            seed_n += 1
            n_scen += 1
        per_seed.append({"seed": seed, "deals": seed_n, **{k: (v / seed_tot["oracle"] if seed_tot["oracle"] else None) for k, v in seed_tot.items() if k != "oracle"}})
    share = {k: totals[k] / totals["oracle"] for k in totals if k != "oracle"}
    c = np.array(chosen)
    out = {"histories": [SEEDS.start, SEEDS.stop - 1], "deals": n_scen, "unreadable_answers": unusable,
           "share_of_best_possible": {k: round(100 * v, 1) for k, v in share.items()},
           "mean_discount_chosen": {"llm_asked": round(float(c[:, 0].mean()), 2), "model": round(float(c[:, 1].mean()), 2), "best_possible": round(float(c[:, 2].mean()), 2)},
           "per_seed": per_seed, "tokens": llm.USAGE["prompt_tokens"] + llm.USAGE["completion_tokens"]}
    print(json.dumps(out, indent=1))
    path = Path("runs") / f"step14_llm_discount_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps(out, indent=1), encoding="utf8")
    print("saved", path)


if __name__ == "__main__":
    main()
