"""Step 6 evidence for B2 (and the model half of E2): does the win-probability model find the hidden rule,
and do the prices it picks earn more than a fixed discount?

"Truth" here is the rule that generate_data.py used to make the simulated deals. The model never sees it.
Run:  python eval_pricing.py
The numbers are saved to runs/step6_<time>.json (git-ignored) so they can be quoted in the report.
"""
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

import tools
from generate_data import WIN_COEFFICIENTS, WIN_INTERCEPT, generate
from ml.pricing import (METHODS, WIN_FEATURES, WinModel, coefficient_intervals, compare_pricing, compare_win_models,
                        fixed_discount_offer, format_win_comparison, offer_features, win_training_frame)
from rules import SellerPolicy
from scenarios import load_scenarios

SEED = 42
RATE = SellerPolicy().cost_of_capital_percent
TRUE = {"intercept": WIN_INTERCEPT, **WIN_COEFFICIENTS}
out = {"seed": SEED}

customers = pd.read_csv("data/customers.csv")
deals = pd.read_csv("data/deals.csv")
products = pd.read_csv("data/products.csv")
X, y, groups = win_training_frame(customers, deals)

# ---------------------------------------------------------------- Part 1
print(f"=== Part 1: predicting whether a customer accepts ({len(X)} past deals, {y.mean():.0%} won) ===")
print("5-fold cross-validation repeated 5 times; a customer is never in both the training and the test part.\n")
cmp_ = compare_win_models(X, y, groups, seed=SEED)
print(format_win_comparison(cmp_))
out["win_model"] = cmp_

# ---------------------------------------------------------------- Part 2
print("\n=== Part 2: does the model recover the hidden rule? (effect on the log-odds of accepting) ===\n")
iv = coefficient_intervals(X, y, n_boot=300, seed=SEED)
print(f"  {'input':18} {'true':>8} {'found':>8}   95% interval (bootstrap)   true value inside?")
covered = 0
for name, row in iv.iterrows():
    inside = row["low"] <= TRUE[name] <= row["high"]
    covered += inside
    print(f"  {name:18} {TRUE[name]:8.3f} {row['estimate']:8.3f}   [{row['low']:7.3f}, {row['high']:7.3f}]       "
          f"{'yes' if inside else 'NO'}")
print(f"\n  The true value is inside the interval for {covered} of {len(iv)} numbers.")
out["coefficients"] = {n: {"true": TRUE[n], **{k: float(v) for k, v in r.items()}, "inside": bool(r['low'] <= TRUE[n] <= r['high'])}
                       for n, r in iv.iterrows()}

print("\n  With more past deals the estimates settle on the true values:")
print(f"  {'deals':>7} " + " ".join(f"{n[:12]:>13}" for n in WIN_FEATURES) + "   biggest error on the first three")
print(f"  {'true':>7} " + " ".join(f"{TRUE[n]:13.3f}" for n in WIN_FEATURES))
curve = {}
for n_deals in (500, 2000, 8000):
    c_, _, d_ = generate(seed=SEED, n_customers=150, n_deals=n_deals)
    Xn, yn, _ = win_training_frame(c_, d_)
    found = WinModel().fit(Xn, yn).coefficients()
    err = max(abs(found[n] - TRUE[n]) for n in WIN_FEATURES[:3])
    curve[n_deals] = {n: found[n] for n in WIN_FEATURES} | {"max_error_main": err}
    print(f"  {n_deals:7d} " + " ".join(f"{found[n]:13.3f}" for n in WIN_FEATURES) + f"   {err:.3f}")
out["coefficients_vs_data_size"] = curve

# ---------------------------------------------------------------- Part 3
# Seeds 100-109 were used to explore the design (which showed that letting the model also choose payment days and
# advance is too noisy with 500 deals, so the default picks the discount only). These are fresh seeds.
HISTORIES = range(200, 210)
print("\n=== Part 3: does it pick better prices than a fixed 8% discount with 30-day terms? ===")
print(f"{len(HISTORIES)} separate simulated histories of 500 deals; for each, a model is trained and then prices 200 new deals.")
print("Every offer is scored by its TRUE expected profit (true chance of acceptance x profit), so the model's own\n"
      "probabilities never mark its own homework. All methods may only use offers the seller policy allows.\n"
      "'Share' is the share of the best possible expected profit (the offer chosen with the true probabilities).\n")


def summarise(result):
    df = pd.DataFrame(result["rows"])
    for m in METHODS[:3]:
        df[m + "_share"] = df[m] / df["oracle"]
    df["gain_discount"] = (df["model_discount"] - df["fixed"]) / df["scenarios"]
    df["gain_all"] = (df["model_all"] - df["fixed"]) / df["scenarios"]
    return df


def report(label, result):
    df = summarise(result)
    line = {"label": label, "histories": len(df), "skipped": result["skipped"]}
    print(f"{label}")
    for m, name in (("fixed", "fixed 8% / 30 days"), ("model_discount", "model picks the discount"),
                    ("model_all", "model picks discount, days, advance")):
        ahead = "" if m == "fixed" else f", ahead of fixed in {int((df[m] > df['fixed']).sum())} of {len(df)} histories"
        print(f"  {name:38} {df[m + '_share'].mean():6.1%} of the best possible (± {df[m + '_share'].std():.1%}){ahead}")
        line[m] = {"share_mean": float(df[m + "_share"].mean()), "share_sd": float(df[m + "_share"].std()),
                   "ahead_in": int((df[m] > df["fixed"]).sum()) if m != "fixed" else None}
    for m, col in (("model_discount", "gain_discount"), ("model_all", "gain_all")):
        line[m]["gain_per_deal_mean"] = float(df[col].mean())
        line[m]["gain_per_deal_sd"] = float(df[col].std())
    print(f"  average gain per deal over fixed: discount-only Rs {df['gain_discount'].mean():,.0f} "
          f"(± {df['gain_discount'].std():,.0f}), all terms Rs {df['gain_all'].mean():,.0f} (± {df['gain_all'].std():,.0f}); "
          f"{result['skipped']} deals skipped (no allowed offer on the usual terms inside the range of past deals)")
    return line, df


main_result = compare_pricing(HISTORIES)
line, df = report("500 past deals (what this project has):", main_result)
out["pricing_500"] = line
print("\n  history  deals priced   fixed  discount-only  all terms")
for _, r in df.iterrows():
    print(f"  {int(r['seed']):7d} {int(r['scenarios']):13d} {r['fixed_share']:7.1%} {r['model_discount_share']:13.1%} {r['model_all_share']:10.1%}")
print("\n  Typical choices (average discount %, payment days, advance %):")
for name in METHODS:
    a = np.array(main_result["shapes"][name]).mean(axis=0)
    print(f"    {name:15} {a[0]:5.1f}  {a[1]:5.1f}  {a[2]:5.1f}")
out["pricing_500"]["typical"] = {k: np.array(v).mean(axis=0).tolist() for k, v in main_result["shapes"].items()}

print("\nWith a longer history of deals (150 customers):")
out["pricing_more_data"] = {}
for n_deals, seeds in ((2000, HISTORIES), (8000, range(200, 205))):
    line, _ = report(f"  {n_deals} past deals, {len(seeds)} histories:", compare_pricing(seeds, n_deals=n_deals, n_customers=150))
    out["pricing_more_data"][n_deals] = line

# ---------------------------------------------------------------- Part 4
print("\n=== Part 4: what the app would suggest on the project's own data (data/*.csv) ===\n")
model = WinModel().fit(X, y)
size_of = customers.set_index("name")["size"]
for s in load_scenarios(4, seed=5):
    size = size_of[s.customer_name]
    pick = model.recommend(s.qty, s.list_price, s.unit_cost, s.customer_risk, size)
    fixed = fixed_discount_offer(s.qty, s.list_price, s.unit_cost, s.customer_risk)
    head = f"{s.qty} x {s.product_name} for {s.customer_name} ({size}, {s.customer_risk} risk)"
    if pick is None:
        print(f"{head}\n  the policy allows no offer for this deal\n")
        continue
    o = pick.offer
    print(head)
    print(f"  suggested: {o.discount_percent:.0f}% off, {o.payment_days} days, {o.advance_percent:.0f}% advance -> "
          f"chance of acceptance {pick.p_win:.0%}, profit if accepted Rs {pick.profit:,.0f}, expected Rs {pick.expected_profit:,.0f}")
    if fixed is not None:
        pf = float(model.probabilities(offer_features([fixed], size))[0])
        print(f"  fixed 8%:  {fixed.discount_percent:.0f}% off, {fixed.payment_days} days, {fixed.advance_percent:.0f}% advance -> "
              f"chance {pf:.0%}, expected Rs {pf * tools.profit(fixed, s.unit_cost, RATE):,.0f} (by the same model)")
    print()

Path("runs").mkdir(exist_ok=True)
path = Path("runs") / f"step6_{time.strftime('%Y%m%d_%H%M%S')}.json"
path.write_text(json.dumps(out, indent=2, default=float))
print(f"Saved {path}")
