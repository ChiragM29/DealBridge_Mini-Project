"""B7: unusual-deal detection. An Isolation Forest learns what ordinary past deals look like and flags new ones that
differ sharply, so that a person looks at them before they are signed.

It complements the rule checker rather than replacing it. The rules say what is NOT ALLOWED; this says what is
UNUSUAL. A deal can be allowed and still strange (an order many times the customer's usual size, a mistyped price),
and a deal can break a rule and still be quite normal for this business.

The simulated history has no real fraud in it, so eval_anomaly.py plants strange deals of known kinds and measures how
many are caught and how often ordinary deals are flagged by mistake.

Run the evidence with:  python eval_anomaly.py
"""
import math

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import roc_auc_score

import tools
from generate_data import QTY_RANGE, generate, make_deals
from rules import SellerPolicy, check_seller_offer, seller_policy
from tools import Offer

# The list price is left out on purpose: in the simulated data every deal uses the catalogue price, so it never varies
# and a forest cannot learn from it. A wrong price shows up in the margin and the deal value instead.
FEATURES = ("log_value", "qty_ratio", "discount_percent", "advance_percent", "payment_days", "freebies_percent",
            "margin_percent", "value_vs_turnover")
REASON_TAIL = 0.02  # a value rarer than this among past deals can be named as a reason


# ---------------------------------------------------------------- features

def deal_features(deals: pd.DataFrame, customers: pd.DataFrame, typical_qty: dict,
                  policy: SellerPolicy | None = None) -> pd.DataFrame:
    """Numbers describing each deal, in the form the forest learns from. One row per deal, in the same order."""
    policy = policy or seller_policy()
    d = deals.merge(customers[["customer_id", "size", "annual_turnover_lakh"]], on="customer_id", how="left")
    if len(d) != len(deals) or d["size"].isna().any():
        raise ValueError("every deal must belong to exactly one known customer")
    d.index = deals.index
    revenue = d["qty"] * d["list_price"] * (1 - d["discount_percent"] / 100)
    margin = [tools.margin_percent(Offer(int(r.qty), float(r.list_price), float(r.discount_percent),
                                         float(r.advance_percent), int(r.payment_days), float(r.freebies_cost)),
                                   float(r.unit_cost), policy.cost_of_capital_percent) for r in d.itertuples()]
    return pd.DataFrame({
        "log_value": np.log(revenue),
        "qty_ratio": d["qty"] / d["size"].map(typical_qty),
        "discount_percent": d["discount_percent"].astype(float),
        "advance_percent": d["advance_percent"].astype(float),
        "payment_days": d["payment_days"].astype(float),
        "freebies_percent": 100 * d["freebies_cost"] / revenue,
        "margin_percent": pd.Series(margin, index=d.index),
        "value_vs_turnover": revenue / (d["annual_turnover_lakh"] * 100_000),
    })[list(FEATURES)]


def _whole(value: float) -> str:
    """A whole number, with a tiny negative such as -0.4 written as 0 rather than '-0'."""
    text = f"{value:.0f}"
    return "0" if text == "-0" else text


def _share(value: float) -> str:
    """A share of the customer's turnover as a percentage; one decimal when it is under 1%, so a small deal is not '0%'."""
    percent = 100 * value
    return f"{percent:.0f}%" if percent >= 1 else f"{percent:.1f}%"


def _phrase(feature: str, value: float, usual: float) -> str:
    if feature == "log_value":
        return f"deal value Rs {math.exp(value):,.0f} (usual about Rs {math.exp(usual):,.0f})"
    if feature == "qty_ratio":
        return f"quantity is {value:.1f} times the usual for this size of customer"
    if feature == "discount_percent":
        return f"discount {value:.0f}% (usual {usual:.0f}%)"
    if feature == "advance_percent":
        return f"advance {value:.0f}% (usual {usual:.0f}%)"
    if feature == "payment_days":
        return f"{value:.0f} days to pay (usual {usual:.0f})"
    if feature == "freebies_percent":
        return f"free extras worth {value:.1f}% of the deal (usual {usual:.1f}%)"
    if feature == "margin_percent":
        return f"margin {_whole(value)}% (usual {_whole(usual)}%)"
    return f"deal is {_share(value)} of the customer's yearly turnover (usual {_share(usual)})"


# ---------------------------------------------------------------- detector

class AnomalyDetector:
    """Isolation Forest over deal features, with a plain-words reason for every flagged deal.

    A deal is flagged when the forest finds it unusual, or when one of its numbers is extremely far from the usual
    (robust z-score of z_limit or more). The second check is the plain-statistics baseline; it is kept as part of the
    detector because eval_anomaly.py shows the forest alone can miss a deal with a single wildly wrong number, while
    the forest finds deals where several numbers are off together. The limit of 8 was chosen on separate simulated
    histories as the best trade between deals caught and ordinary deals flagged by mistake.
    """

    def __init__(self, contamination: float = 0.03, seed: int = 42, z_limit: float | None = 8.0):
        self.contamination = contamination  # share of ordinary past deals that the forest flags
        self.seed = seed
        self.z_limit = z_limit  # None turns the extreme-value check off
        self.forest = None

    def fit(self, deals: pd.DataFrame, customers: pd.DataFrame) -> "AnomalyDetector":
        sizes = deals.merge(customers[["customer_id", "size"]], on="customer_id")
        self.typical_qty = sizes.groupby("size")["qty"].median().to_dict()
        X = deal_features(deals, customers, self.typical_qty)
        # Every deal is used for every tree: with only a few hundred deals the usual subsample of 256 ranked worse.
        self.forest = IsolationForest(n_estimators=300, max_samples=len(X), contamination=self.contamination,
                                      random_state=self.seed).fit(X)
        self.usual = X.median()
        mad = 1.4826 * (X - self.usual).abs().median()
        self.spread = mad.where(mad > 0, X.std()).replace(0, 1.0)
        self._sorted = {f: np.sort(X[f].to_numpy()) for f in FEATURES}
        return self

    def _tails(self, X: pd.DataFrame) -> pd.DataFrame:
        """How rare each value is among past deals: the smaller side's share, with a little smoothing."""
        out = {}
        for f in FEATURES:
            ref, v = self._sorted[f], X[f].to_numpy()
            at_most = np.searchsorted(ref, v, side="right")
            at_least = len(ref) - np.searchsorted(ref, v, side="left")
            out[f] = (np.minimum(at_most, at_least) + 1) / (len(ref) + 1)
        return pd.DataFrame(out, index=X.index)

    def score(self, deals: pd.DataFrame, customers: pd.DataFrame, top: int = 2) -> pd.DataFrame:
        """For each deal: how unusual it is, whether it is flagged (and by which check), and why.

        unusualness is the forest's score (0 to 1, higher is stranger); max_z is the largest robust z-score of any number.
        """
        X = deal_features(deals, customers, self.typical_qty)
        unusual = -self.forest.score_samples(X)
        by_forest = self.forest.decision_function(X) < 0
        z = ((X - self.usual) / self.spread).abs()
        by_extreme = (z.max(axis=1) >= self.z_limit).to_numpy() if self.z_limit is not None else np.zeros(len(X), bool)
        flagged = by_forest | by_extreme
        tails = self._tails(X)
        why = []
        for i in range(len(X)):
            if not flagged[i]:
                why.append("")
                continue
            rare = [f for f in FEATURES if tails.iloc[i][f] <= REASON_TAIL]
            rare.sort(key=lambda f: (tails.iloc[i][f], -z.iloc[i][f]))
            why.append("; ".join(_phrase(f, float(X.iloc[i][f]), float(self.usual[f])) for f in rare[:top])
                       or "an unusual combination of terms")
        return pd.DataFrame({"unusualness": unusual, "max_z": z.max(axis=1), "flagged": flagged,
                             "by_forest": by_forest, "by_extreme": by_extreme, "why": why}, index=X.index)


# ------------------------------------------------------------- planted tests

# (name, kind, strength). Each strange deal is a normal deal with one thing changed.
KINDS = (
    ("order 2x the biggest usual", "oversize", 2.0),
    ("order 5x the biggest usual", "oversize", 5.0),
    ("list price typed 1.5x too high", "price", 1.5),
    ("list price typed 5x too high", "price", 5.0),
    ("heavy concessions (mild)", "concessions", 1.0),
    ("heavy concessions (strong)", "concessions", 2.0),
)


def plant_anomalies(base: pd.DataFrame, customers: pd.DataFrame, kind: str, strength: float,
                    rng: np.random.Generator) -> pd.DataFrame:
    """A copy of the given ordinary deals, each changed in one way to make it strange."""
    d = base.merge(customers[["customer_id", "size"]], on="customer_id").copy()
    if kind == "oversize":  # more than the biggest order seen for this size of customer
        top = d["size"].map({k: v[1] - 1 for k, v in QTY_RANGE.items()})
        d["qty"] = np.ceil(strength * top * rng.uniform(0.9, 1.1, len(d))).astype(int)
    elif kind == "price":  # the catalogue price typed wrongly
        d["list_price"] = d["list_price"] * strength
    elif kind == "concessions":  # discount, credit period and free extras all far beyond anything seen
        mild = strength < 1.5
        d["discount_percent"] = np.round(rng.uniform(22, 26, len(d)) if mild else rng.uniform(32, 40, len(d)))
        d["payment_days"] = 90 if mild else 150
        revenue = d["qty"] * d["list_price"] * (1 - d["discount_percent"] / 100)
        d["freebies_cost"] = np.round(revenue * (0.04 if mild else 0.08))
    else:
        raise ValueError(f"unknown kind {kind!r}")
    return d.drop(columns="size")


def evaluate_detector(history_seeds, n_deals: int = 500, n_customers: int = 50, n_normal: int = 500,
                      per_kind: int = 40, contamination: float = 0.03, z_limit: float | None = 8.0) -> dict:
    """Plant strange deals of known kinds and measure what the detector (and the rule checker) catches.

    For each seed: simulate a history, train on it, then score fresh ordinary deals (to count false alarms) and
    strange ones. Three ways of flagging are compared: the forest alone, the extreme-value check alone (a plain
    z-score baseline) and both together, which is what the app uses. Also records how many strange deals the seller
    rule checker would already have blocked, and how many get past both the rules and the detector.
    """
    policy = SellerPolicy()
    rows = []
    for seed in history_seeds:
        customers, products, history = generate(seed=seed, n_customers=n_customers, n_deals=n_deals)
        detector = AnomalyDetector(contamination, seed, z_limit).fit(history, customers)
        rng = np.random.default_rng(50_000 + seed)
        normal = make_deals(rng, customers, products, n_normal)
        n = detector.score(normal, customers)
        risk = customers.set_index("customer_id")["risk_level"]
        row = {"seed": seed, "kinds": {},
               "false_alarm": {"forest": float(n["by_forest"].mean()), "extreme": float(n["by_extreme"].mean()),
                               "either": float(n["flagged"].mean())}}
        for name, kind, strength in KINDS:
            strange = plant_anomalies(make_deals(rng, customers, products, per_kind), customers, kind, strength, rng)
            s = detector.score(strange, customers)
            labels = np.r_[np.zeros(len(n)), np.ones(len(s))]
            blocked = np.array([bool(check_seller_offer(
                Offer(int(r.qty), float(r.list_price), float(r.discount_percent), float(r.advance_percent),
                      int(r.payment_days), float(r.freebies_cost)), float(r.unit_cost), risk[r.customer_id], policy))
                for r in strange.itertuples()])
            flagged = s["flagged"].to_numpy()
            row["kinds"][name] = {
                "recall": {"forest": float(s["by_forest"].mean()), "extreme": float(s["by_extreme"].mean()),
                           "either": float(flagged.mean())},
                "auc": {"forest": float(roc_auc_score(labels, np.r_[n["unusualness"], s["unusualness"]])),
                        "extreme": float(roc_auc_score(labels, np.r_[n["max_z"], s["max_z"]]))},
                "rules_block": float(blocked.mean()),
                "caught_only_by_detector": float((flagged & ~blocked).mean()),
                "get_past_both": float((~flagged & ~blocked).mean()),
            }
        rows.append(row)
    return {"rows": rows, "contamination": contamination, "z_limit": z_limit}
