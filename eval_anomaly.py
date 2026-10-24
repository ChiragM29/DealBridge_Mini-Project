"""Step 7 evidence for B7: does the detector catch deals that are strange, without crying wolf?

Strange deals are planted in a simulated history (the simulated data has no real fraud). Each is an ordinary deal with
one thing changed. The detector never sees which deals were planted. Three ways of flagging are compared: the Isolation
Forest alone, a plain statistics check alone (any number extremely far from the usual), and both together (the app).
Run:  python eval_anomaly.py
The numbers are saved to runs/step7_anomaly_<time>.json (git-ignored) so they can be quoted in the report.
"""
import json
import time
from pathlib import Path

import numpy as np

from generate_data import generate, make_deals
from ml.anomaly import KINDS, AnomalyDetector, evaluate_detector, plant_anomalies

SEED = 42
HISTORIES = range(300, 310)  # fresh simulated histories; the design (including the limit of 8) was fixed on seeds 100 to 109
out = {"seed": SEED, "histories": [HISTORIES.start, HISTORIES.stop - 1]}

result = evaluate_detector(HISTORIES)
rows = result["rows"]
print(f"=== {len(rows)} simulated histories of 500 deals; for each, 500 fresh ordinary deals and 40 planted strange deals of "
      f"each kind ===\n")

fa = {m: np.array([r["false_alarm"][m] for r in rows]) for m in ("forest", "extreme", "either")}
print("Ordinary deals flagged by mistake (false alarms):")
for m, label in (("forest", "Isolation Forest alone"), ("extreme", "extreme-value check alone"), ("either", "both together (the app)")):
    print(f"  {label:28} {fa[m].mean():5.1%} (± {fa[m].std():.1%})")
out["false_alarm"] = {m: [float(v.mean()), float(v.std())] for m, v in fa.items()}


def mean(name, f):
    return float(np.mean([f(r["kinds"][name]) for r in rows]))


print(f"\nShare of planted strange deals that are flagged:")
print(f"{'kind of strange deal':34} {'forest':>7} {'extreme':>8} {'both':>6} | {'AUC forest':>10} {'AUC extreme':>11} | {'rule checker blocks':>19} {'get past both':>13}")
table = {}
for name, _, _ in KINDS:
    t = {"recall": {m: mean(name, lambda k, m=m: k["recall"][m]) for m in ("forest", "extreme", "either")},
         "auc": {m: mean(name, lambda k, m=m: k["auc"][m]) for m in ("forest", "extreme")},
         "rules_block": mean(name, lambda k: k["rules_block"]),
         "caught_only_by_detector": mean(name, lambda k: k["caught_only_by_detector"]),
         "get_past_both": mean(name, lambda k: k["get_past_both"])}
    table[name] = t
    print(f"{name:34} {t['recall']['forest']:7.0%} {t['recall']['extreme']:8.0%} {t['recall']['either']:6.0%} | "
          f"{t['auc']['forest']:10.3f} {t['auc']['extreme']:11.3f} | {t['rules_block']:19.0%} {t['get_past_both']:13.0%}")
out["kinds"] = table
overall = {m: float(np.mean([table[n]["recall"][m] for n, _, _ in KINDS])) for m in ("forest", "extreme", "either")}
past = float(np.mean([table[n]["get_past_both"] for n, _, _ in KINDS]))
print(f"\nAverage over all kinds: forest {overall['forest']:.0%}, extreme-value check {overall['extreme']:.0%}, both {overall['either']:.0%}. "
      f"{past:.0%} of planted deals get past both the rule checker and the detector.")
out["overall_recall"] = overall
out["get_past_both"] = past

# What a person would see: planted deals scored by a detector trained on the project's own 500 deals.
customers, products, history = generate(seed=SEED)
detector = AnomalyDetector(seed=SEED).fit(history, customers)
rng = np.random.default_rng(1)
print("\nWhat the app would show for a few planted deals (detector trained on the project's own 500 deals, seed 42):")
examples = []
for name, kind, strength in (KINDS[1], KINDS[3], KINDS[5]):
    strange = plant_anomalies(make_deals(rng, customers, products, 1), customers, kind, strength, rng)
    s = detector.score(strange, customers).iloc[0]
    print(f"  {name}: {'FLAGGED' if s['flagged'] else 'not flagged'} - {s['why'] or '-'}")
    examples.append({"kind": name, "flagged": bool(s["flagged"]), "why": s["why"]})
out["examples"] = examples

Path("runs").mkdir(exist_ok=True)
path = Path("runs") / f"step7_anomaly_{time.strftime('%Y%m%d_%H%M%S')}.json"
path.write_text(json.dumps(out, indent=2))
print(f"\nSaved {path}")
