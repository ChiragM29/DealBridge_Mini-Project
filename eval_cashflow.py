"""Step 7 evidence for B3 (and E7): is the 30, 60 and 90 day cash forecast better than simple "same as before" forecasts?

On each simulated history, forecasts are made from many past dates using only what was known on that date, and compared
with the money that really arrived. Error is the absolute percentage error of the total for the period (MAPE).
Run:  python eval_cashflow.py        (about three minutes)
The numbers are saved to runs/step7_cashflow_<time>.json (git-ignored) so they can be quoted in the report.
"""
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from generate_data import generate
from ml.cashflow import (HORIZONS, METHODS, WEEKS, CashflowForecaster, actual_totals, compare_cashflow, first_monday)

SEED = 42
HISTORIES = range(300, 310)  # fresh simulated histories; the design (no trend in Prophet) was fixed on seeds 100 to 109
LABELS = {
    "naive_last": "same as the previous period",
    "naive_mean": "26-week average, repeated",
    "prophet": "Prophet alone (no trend)",
    "pipeline_only": "open deals only",
    "mean_plus_pipeline": "26-week average + open deals",
    "prophet_plus_pipeline": "Prophet + open deals (the app)",
}
out = {"seed": SEED, "histories": [HISTORIES.start, HISTORIES.stop - 1]}

main = compare_cashflow(HISTORIES)
trend = compare_cashflow(HISTORIES, growth="linear")  # Prophet's default trend, for comparison
rows, rows_trend = main["rows"], trend["rows"]
print(f"=== {len(rows)} simulated histories of 500 deals (50 customers); {rows[0]['origins']} forecasts from each, "
      f"{sum(r['origins'] for r in rows)} in all ===\n")
print("Share of the money that arrives in the next period that comes from deals that were already won and unpaid:")
known = {h: float(np.mean([r["known_share"][h] for r in rows])) for h, _ in HORIZONS}
print("  " + "   ".join(f"{h}: {v:.0%}" for h, v in known.items()))
out["known_share"] = known

print(f"\nMean absolute percentage error of the money received in the next period (lower is better), mean ± spread across histories:")
print(f"{'':36}" + "".join(f"{h:>16}" for h, _ in HORIZONS))
table = {}
for m in METHODS:
    cells, table[m] = [], {}
    for h, _ in HORIZONS:
        v = np.array([r["mape"][m][h] for r in rows])
        table[m][h] = [float(v.mean()), float(v.std())]
        cells.append(f"{v.mean():8.0%} ± {v.std():3.0%}")
    print(f"{LABELS[m]:36}" + "".join(f"{c:>16}" for c in cells))
cells, table["prophet_plus_pipeline_with_trend"] = [], {}
for h, _ in HORIZONS:
    v = np.array([r["mape"]["prophet_plus_pipeline"][h] for r in rows_trend])
    table["prophet_plus_pipeline_with_trend"][h] = [float(v.mean()), float(v.std())]
    cells.append(f"{v.mean():8.0%} ± {v.std():3.0%}")
print(f"{'Prophet with its default trend + open deals':36}" + "".join(f"{c:>16}" for c in cells))
out["mape"] = table

print("\nHistories (out of 10) in which the app's forecast had a smaller error than:")
wins = {}
for rival in ("naive_last", "naive_mean", "prophet", "mean_plus_pipeline"):
    wins[rival] = {h: int(sum(r["mape"]["prophet_plus_pipeline"][h] < r["mape"][rival][h] for r in rows)) for h, _ in HORIZONS}
    print(f"  {LABELS[rival]:34}" + "".join(f"{h}: {wins[rival][h]:2d}   " for h, _ in HORIZONS))
out["wins_of_10"] = wins
gain = {h: 1 - table["prophet_plus_pipeline"][h][0] / table["naive_last"][h][0] for h, _ in HORIZONS}
print("\nError of the app's forecast compared with 'same as the previous period': " + ", ".join(f"{h} {-g:+.0%}" for h, g in gain.items()))
out["error_change_vs_naive_last"] = {h: float(-g) for h, g in gain.items()}

# One concrete forecast on the project's own 500 deals.
customers, _, deals = generate(seed=SEED)
start = first_monday(deals["created"])
last_week = int((pd.to_datetime(deals["created"]).max() - start).days // 7)
origin = start + pd.Timedelta(weeks=last_week - WEEKS)
f = CashflowForecaster().fit(deals, customers, origin)
real = actual_totals(deals, origin)
print(f"\nThe project's own 500 deals, forecast made on {origin.date()} (Rs lakh):")
print(f"  {'':10} {'forecast':>10} {'what arrived':>13} {'error':>7}")
example = {}
for h, _ in HORIZONS:
    predicted = f.totals()[h]
    print(f"  {h:10} {predicted / 1e5:10.1f} {real[h] / 1e5:13.1f} {abs(predicted - real[h]) / real[h]:7.0%}")
    example[h] = {"forecast": predicted, "actual": real[h]}
out["example"] = {"origin": str(origin.date()), "totals": example}

Path("runs").mkdir(exist_ok=True)
path = Path("runs") / f"step7_cashflow_{time.strftime('%Y%m%d_%H%M%S')}.json"
path.write_text(json.dumps(out, indent=2))
print(f"\nSaved {path}")
