"""B2: win-probability pricing. Learn how likely a customer is to accept an offer, then pick the offer with the
best expected profit among the offers the seller's policy allows.

    expected profit = chance the customer accepts  x  profit if they do (tools.profit)

The model only sees the offer terms (discount, payment days, advance) and the customer's size, learned from past
deals. The rule checker still decides what is allowed: only offers with no policy violation are ever considered.
Real company data would replace the simulated deals; here the generator's true rule is known, so tests and
eval_pricing.py can check both what the model learned and how good its price choices are.

Run the evidence with:  python eval_pricing.py
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score

import tools
from generate_data import QTY_RANGE, generate, win_probability
from ml.validation import make_folds
from rules import SellerPolicy, check_seller_offer, repair_seller_offer, seller_policy
from tools import Offer

WIN_FEATURES = ("discount_percent", "payment_days", "advance_percent", "size_small", "size_medium")

# The offers tried when looking for the best price: whole-number discounts up to the policy maximum, and these
# payment days and advances. They stay inside the range of the past deals (advance up to 30%), so the model is never
# asked about an offer unlike anything it has seen. Free extras are not offered because the model has nothing to
# say about them.
GRID_DAYS = (0, 15, 30, 45, 60)
GRID_ADVANCE = (0, 10, 15, 20, 30)

FIXED_DISCOUNT = 8.0  # the baseline a salesperson might use for every deal (E2)
FIXED_DAYS = 30


# ------------------------------------------------------------------- data

def win_training_frame(customers: pd.DataFrame, deals: pd.DataFrame):
    """One row per past deal that ended (won or lost): the offer terms and customer size, and 1 if the customer accepted.

    Deals still open or being negotiated are left out: they have no outcome yet.

    Also returns the customer id of each row so that evaluation can keep a customer on one side of a split.
    """
    d = deals[deals["status"].isin(["won", "lost"])].merge(customers[["customer_id", "size"]], on="customer_id")
    X = pd.DataFrame({
        "discount_percent": d["discount_percent"].astype(float),
        "payment_days": d["payment_days"].astype(float),
        "advance_percent": d["advance_percent"].astype(float),
        "size_small": (d["size"] == "small").astype(float),
        "size_medium": (d["size"] == "medium").astype(float),
    })
    return X, (d["status"] == "won").astype(int), d["customer_id"].to_numpy()


def offer_features(offers: list[Offer], size: str) -> pd.DataFrame:
    """The model's inputs for a list of offers to a customer of the given size."""
    n = len(offers)
    return pd.DataFrame({
        "discount_percent": [float(o.discount_percent) for o in offers],
        "payment_days": [float(o.payment_days) for o in offers],
        "advance_percent": [float(o.advance_percent) for o in offers],
        "size_small": [float(size == "small")] * n,
        "size_medium": [float(size == "medium")] * n,
    })


# ------------------------------------------------------------ choosing a price

@dataclass(frozen=True)
class Pick:
    """An offer with its chance of being accepted, its profit if accepted, and the product of the two."""
    offer: Offer
    p_win: float
    profit: float
    expected_profit: float


def feasible_offers(qty: int, list_price: float, unit_cost: float, customer_risk: str,
                    policy: SellerPolicy | None = None) -> list[Offer]:
    """Every offer on the grid that breaks no seller rule (checked by the rule checker, not by the model).

    The advance the policy requires for this customer is added to the grid when it lies inside the range of past deals.
    """
    policy = policy or seller_policy()
    required = policy.required_advance_percent.get(customer_risk)
    advances = sorted({*GRID_ADVANCE, required} if required is not None and required <= max(GRID_ADVANCE) else GRID_ADVANCE)
    offers = []
    for discount in range(int(policy.max_discount_percent) + 1):
        for days in GRID_DAYS:
            if days > policy.max_payment_days:
                continue
            for advance in advances:
                offer = Offer(qty, list_price, float(discount), float(advance), days, 0.0)
                if not check_seller_offer(offer, unit_cost, customer_risk, policy):
                    offers.append(offer)
    return offers


def standard_terms(offers: list[Offer], customer_risk: str, policy: SellerPolicy | None = None) -> list[Offer]:
    """The offers that keep the usual payment period and the policy's advance, so only the discount differs."""
    policy = policy or seller_policy()
    advance = policy.required_advance_percent[customer_risk]
    return [o for o in offers if o.payment_days == FIXED_DAYS and o.advance_percent == advance]


def pick_best(offers: list[Offer], p_win, unit_cost: float, rate_percent: float) -> Pick:
    """The offer with the highest chance-weighted profit. Ties go to the earlier offer in the list."""
    p = np.asarray(p_win, dtype=float)
    profits = np.array([tools.profit(o, unit_cost, rate_percent) for o in offers])
    expected = p * profits
    i = int(np.argmax(expected))
    return Pick(offers[i], float(p[i]), float(profits[i]), float(expected[i]))


def fixed_discount_offer(qty: int, list_price: float, unit_cost: float, customer_risk: str,
                         discount: float = FIXED_DISCOUNT, days: int = FIXED_DAYS,
                         policy: SellerPolicy | None = None) -> Offer | None:
    """The same-for-everyone baseline: a fixed discount and payment period, with the advance the policy requires.

    If that breaks a rule (for example a thin margin) it is moved to the closest allowed offer; None if none exists.
    """
    policy = policy or seller_policy()
    offer = Offer(qty, list_price, discount, policy.required_advance_percent[customer_risk], days, 0.0)
    return repair_seller_offer(offer, unit_cost, customer_risk, policy)


# ------------------------------------------------------------------- the model

class WinModel:
    """Logistic regression for the chance that a customer accepts an offer.

    Logistic regression is used because it gives honest probabilities, which the price choice needs, and because
    its coefficients can be read and compared with the rule that made the data. C is huge, so there is
    effectively no shrinkage and the coefficients are plain maximum-likelihood estimates.
    """

    def __init__(self, C: float = 1e6):
        self.C = C
        self.model = None

    def fit(self, X: pd.DataFrame, y) -> "WinModel":
        self.model = LogisticRegression(C=self.C, max_iter=5000).fit(X[list(WIN_FEATURES)], np.asarray(y))
        return self

    def probabilities(self, X: pd.DataFrame) -> np.ndarray:
        return self.model.predict_proba(X[list(WIN_FEATURES)])[:, 1]

    def coefficients(self) -> dict:
        """Log-odds effect of one more unit of each input, plus the intercept."""
        return {"intercept": float(self.model.intercept_[0]),
                **{name: float(v) for name, v in zip(WIN_FEATURES, self.model.coef_[0])}}

    def recommend(self, qty: int, list_price: float, unit_cost: float, customer_risk: str, size: str,
                  policy: SellerPolicy | None = None, discount_only: bool = True) -> Pick | None:
        """The allowed offer with the best expected profit, or None when no allowed offer exists.

        None also means that every allowed offer needs terms outside the range of the past deals (for example a very
        large order that needs an advance above 30% to stay under the credit limit); the model does not guess there.

        With discount_only (the default) the payment period and advance stay at the usual terms and only the discount
        is chosen. Letting the model also choose payment days and advance only pays off with a long history of deals
        (see eval_pricing.py): with 500 past deals the estimates are too noisy.
        """
        policy = policy or seller_policy()
        offers = feasible_offers(qty, list_price, unit_cost, customer_risk, policy)
        if discount_only:
            offers = standard_terms(offers, customer_risk, policy)
        if not offers:
            return None
        return pick_best(offers, self.probabilities(offer_features(offers, size)), unit_cost,
                         policy.cost_of_capital_percent)


# ------------------------------------------------------------------ evaluation

def _constant(seed):
    return DummyClassifier(strategy="prior")


def _logistic(seed):
    return LogisticRegression(C=1e6, max_iter=5000)


def _boosting(seed):
    return GradientBoostingClassifier(n_estimators=100, max_depth=2, learning_rate=0.1, random_state=seed)


def compare_win_models(X: pd.DataFrame, y, groups=None, n_splits: int = 5, n_repeats: int = 5, seed: int = 42) -> dict:
    """How well each model predicts acceptance on deals it has not seen (repeated cross-validation).

    AUC measures ranking. Log-loss and Brier score also punish wrong probabilities, which is what pricing needs.
    The constant model always predicts the overall win rate.
    """
    X = X[list(WIN_FEATURES)].reset_index(drop=True)
    y = np.asarray(y)
    groups = None if groups is None else np.asarray(groups)
    makers = {"constant": _constant, "logistic": _logistic, "boosting": _boosting}
    scores = {name: {"auc": [], "log_loss": [], "brier": []} for name in makers}
    for repeat in range(n_repeats):
        for train, test in make_folds(X, y, groups, n_splits, seed + repeat):
            for name, make in makers.items():
                p = make(seed + repeat).fit(X.iloc[train], y[train]).predict_proba(X.iloc[test])[:, 1]
                scores[name]["auc"].append(roc_auc_score(y[test], p))
                scores[name]["log_loss"].append(log_loss(y[test], p, labels=[0, 1]))
                scores[name]["brier"].append(brier_score_loss(y[test], p))
    summary = {name: {metric: (float(np.mean(v)), float(np.std(v))) for metric, v in metrics.items()}
               for name, metrics in scores.items()}
    summary["folds"] = n_splits * n_repeats
    return summary


def format_win_comparison(result: dict) -> str:
    lines = [f"  {'':10} {'AUC':>14} {'log-loss':>14} {'Brier':>14}   (lower log-loss and Brier are better)"]
    for name in ("constant", "logistic", "boosting"):
        cells = [f"{result[name][m][0]:.3f} ± {result[name][m][1]:.3f}" for m in ("auc", "log_loss", "brier")]
        lines.append(f"  {name:10} {cells[0]:>14} {cells[1]:>14} {cells[2]:>14}")
    return "\n".join(lines)


def coefficient_intervals(X: pd.DataFrame, y, n_boot: int = 300, seed: int = 42) -> pd.DataFrame:
    """Coefficients with 95% bootstrap intervals (deals are resampled with replacement)."""
    X = X[list(WIN_FEATURES)].reset_index(drop=True)
    y = np.asarray(y)
    rng = np.random.default_rng(seed)
    names = ["intercept", *WIN_FEATURES]
    draws = []
    for _ in range(n_boot):
        rows = rng.integers(0, len(X), len(X))
        coefs = WinModel().fit(X.iloc[rows], y[rows]).coefficients()
        draws.append([coefs[n] for n in names])
    draws = np.array(draws)
    estimate = WinModel().fit(X, y).coefficients()
    return pd.DataFrame({"estimate": [estimate[n] for n in names],
                         "low": np.percentile(draws, 2.5, axis=0),
                         "high": np.percentile(draws, 97.5, axis=0)}, index=names)


METHODS = ("fixed", "model_discount", "model_all", "oracle")


def compare_pricing(history_seeds, n_deals: int = 500, n_customers: int = 50, n_scenarios: int = 200,
                    policy: SellerPolicy = SellerPolicy()) -> dict:
    """Do the model's prices earn more than a fixed discount? Judged against the simulation's true rule.

    For each seed: simulate a history of past deals, train a model on it, then price new deals. Every method's
    offer is scored by its TRUE expected profit (true chance of acceptance x profit), so the model's own
    probabilities never mark its own homework. "oracle" picks with the true probabilities: the best possible.
    Methods: fixed (8%, 30 days), model_discount (model picks the discount only), model_all (model picks
    discount, payment days and advance). All use only offers the seller policy allows, inside the range of the past
    deals. Deals with no such offer on the usual terms are skipped for every method.
    """
    rate = policy.cost_of_capital_percent
    rows, shapes, skipped = [], {m: [] for m in METHODS}, 0
    for seed in history_seeds:
        customers, products, deals = generate(seed=seed, n_customers=n_customers, n_deals=n_deals)
        X, y, _ = win_training_frame(customers, deals)
        model = WinModel().fit(X, y)
        rng = np.random.default_rng(10_000 + seed)
        totals, n_ok = dict.fromkeys(METHODS, 0.0), 0
        for _ in range(n_scenarios):
            c = customers.iloc[int(rng.integers(len(customers)))]
            p = products.iloc[int(rng.integers(len(products)))]
            qty = int(rng.integers(*QTY_RANGE[c["size"]]))
            size, unit_cost = c["size"], float(p["unit_cost"])
            offers = feasible_offers(qty, float(p["list_price"]), unit_cost, c["risk_level"], policy)
            usual = standard_terms(offers, c["risk_level"], policy)
            fixed = fixed_discount_offer(qty, float(p["list_price"]), unit_cost, c["risk_level"], policy=policy)
            if not usual or fixed is None:
                skipped += 1
                continue
            truth = lambda os: [win_probability(o.discount_percent, o.payment_days, o.advance_percent, size) for o in os]
            picks = {
                "fixed": fixed,
                "model_discount": pick_best(usual, model.probabilities(offer_features(usual, size)), unit_cost, rate).offer,
                "model_all": pick_best(offers, model.probabilities(offer_features(offers, size)), unit_cost, rate).offer,
                "oracle": pick_best(offers, truth(offers), unit_cost, rate).offer,
            }
            for name, offer in picks.items():
                totals[name] += truth([offer])[0] * tools.profit(offer, unit_cost, rate)
                shapes[name].append((offer.discount_percent, offer.payment_days, offer.advance_percent))
            n_ok += 1
        rows.append({"seed": seed, "scenarios": n_ok, **totals})
    return {"rows": rows, "shapes": shapes, "skipped": skipped}
