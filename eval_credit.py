"""Step 5 evidence for B1 and E3: XGBoost against logistic regression, and SHAP reasons.

Part 1 uses the public German Credit data (E3). Part 2 uses the simulated DealBridge customers.
Run:  python eval_credit.py
The numbers are saved to runs/step5_<time>.json (git-ignored) so they can be quoted in the report.
"""
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from generate_data import generate
from ml.credit import (CUSTOMER_COLUMNS, CUSTOMER_LABELS, CreditModel, compare_models, customer_training_frame,
                       describe, format_comparison, load_german_credit, risk_band)
from ml.validation import make_folds

SEED = 42
out = {"seed": SEED}

# ---------------------------------------------------------------- German Credit
print("=== Part 1: German Credit (1,000 real applicants, 30% bad payers), 5-fold CV repeated 5 times ===\n")
X, y, cols = load_german_credit()
print(f"{len(X)} applicants, {y.sum()} bad payers, {len(cols.all)} columns used "
      f"(sex-linked and nationality-linked columns are left out)\n")
main = compare_models(X, y, cols, seed=SEED)
print(format_comparison(main, "Without the sensitive columns (the version DealBridge uses):"))
Xf, yf, colsf = load_german_credit(drop_sensitive=False)
full = compare_models(Xf, yf, colsf, seed=SEED)
print()
print(format_comparison(full, "With all 20 columns (for comparison only):"))
out["german"] = {"main": main, "all_columns": full}

model = CreditModel(cols, SEED).fit(X, y)
print("\nWhich columns matter most on German Credit (average SHAP effect, log-odds):")
imp = model.importance(X)
for name, value in imp.head(6).items():
    print(f"  {name:26} {value:.3f}")
p = model.predict_proba(X)
for label, i in (("Highest-risk applicant", int(np.argmax(p))), ("Lowest-risk applicant", int(np.argmin(p)))):
    print(f"\n{label}: chance of being a bad payer {p[i]:.0%} (in-sample; the model was fitted on this applicant)")
    for reason in model.explain(X.iloc[[i]], top=3)[0]:
        print("  -", describe(reason))
out["german"]["importance"] = {k: float(v) for k, v in imp.items()}

# ------------------------------------------------------------ DealBridge customers
print("\n=== Part 2: DealBridge customers (simulated): will a won deal be paid more than 20 days late? ===\n")
customers = pd.read_csv("data/customers.csv")
deals = pd.read_csv("data/deals.csv")
Xc, yc, groups = customer_training_frame(customers, deals)
print(f"{len(Xc)} won deals from {len(set(groups))} customers, {yc.mean():.0%} paid late. "
      "A customer is never in both the training and the test part.\n")
cust = compare_models(Xc, yc, CUSTOMER_COLUMNS, groups=groups, seed=SEED)
print(format_comparison(cust, "Customers:"))
out["customers"] = {"compare": cust, "late_share": float(yc.mean())}

cmodel = CreditModel(CUSTOMER_COLUMNS, SEED).fit(Xc, yc)
imp = cmodel.importance(Xc)
print("\nWhat the model learned (the generator's hidden rule uses GST filing, late payments, legal cases and years; "
      "it never uses sector):")
for name, value in imp.items():
    print(f"  {CUSTOMER_LABELS[name]:38} {value:.3f}")
out["customers"]["importance"] = {k: float(v) for k, v in imp.items()}

# Honest check of the low/medium/high words: each customer is scored by models that never saw that customer.
oof = np.full(len(Xc), np.nan)
for train, test in make_folds(Xc, yc, groups, 5, SEED):
    oof[test] = CreditModel(CUSTOMER_COLUMNS, SEED).fit(Xc.iloc[train], yc.iloc[train]).predict_proba(Xc.iloc[test])
per_customer = pd.Series(oof).groupby(groups).mean()
band = per_customer.map(risk_band)
truth = customers.set_index("customer_id").loc[per_customer.index, "risk_level"]
agree = float((band == truth).mean())
print(f"\nBand from the ML model (customers it had not seen) vs the generator's risk level: {agree:.0%} the same "
      f"({(band == truth).sum()} of {len(truth)} customers)")
print(pd.crosstab(truth.rename("generator"), band.rename("ML band")).reindex(
    index=["low", "medium", "high"], columns=["low", "medium", "high"], fill_value=0).to_string())
out["customers"]["band_agreement"] = agree

# Logistic regression beat XGBoost on the 50 simulated customers. Is that only because there is little data?
print("\n=== Part 3: does XGBoost catch up with 3 times as many simulated customers? ===\n")
more_customers, _, more_deals = generate(seed=SEED, n_customers=150, n_deals=1500)  # 150 is the most the name list allows
Xm, ym, gm = customer_training_frame(more_customers, more_deals)
more = compare_models(Xm, ym, CUSTOMER_COLUMNS, groups=gm, seed=SEED)
print(f"{len(set(gm))} customers, {len(Xm)} won deals")
print(format_comparison(more, "More customers:"))
out["customers"]["more_data"] = more

Path("runs").mkdir(exist_ok=True)
path = Path("runs") / f"step5_{time.strftime('%Y%m%d_%H%M%S')}.json"
path.write_text(json.dumps(out, indent=2))
print(f"\nSaved {path}")
