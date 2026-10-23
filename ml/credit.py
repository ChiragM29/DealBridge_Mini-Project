"""B1: credit-risk model. XGBoost predicts the chance a customer is a bad payer and SHAP says why.

Two uses:
  * German Credit (public, 1,000 loan applicants) is the benchmark for E3: XGBoost against logistic regression.
    Source: UCI Statlog (German Credit Data), Hofmann 1994, licence CC BY 4.0, fetched once through OpenML
    ("credit-g") and kept in data/external/german_credit.csv so the project also works offline.
  * DealBridge customers: the chance that a won deal is paid more than LATE_DAYS days late. The customer and
    deal data is simulated (generate_data.py), so that result shows the pipeline finds a known rule; it does
    not claim real-world accuracy.

Run the comparison with:  python eval_credit.py
"""
import numbers
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import shap
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold, cross_val_predict
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from xgboost import XGBClassifier

GERMAN_PATH = Path("data/external/german_credit.csv")
# Sex-linked and nationality-linked columns. A credit model should not judge people on these, so they are dropped.
GERMAN_SENSITIVE = ("personal_status", "foreign_worker")

# Fixed, modest settings. They are not tuned on the data being scored.
XGB_PARAMS = dict(n_estimators=200, max_depth=3, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8,
                  min_child_weight=2, eval_metric="logloss", n_jobs=1, verbosity=0)

LATE_DAYS = 20  # a won deal paid more than this many days after the due date counts as a late payer


@dataclass(frozen=True)
class Columns:
    """Which input columns are numbers and which are categories."""
    numeric: tuple[str, ...]
    categorical: tuple[str, ...] = ()

    @property
    def all(self) -> list[str]:
        return list(self.numeric) + list(self.categorical)


# ------------------------------------------------------------------ models

def _encoder(columns: Columns, scale: bool) -> ColumnTransformer:
    numbers_step = StandardScaler() if scale else "passthrough"
    return ColumnTransformer(
        [("num", numbers_step, list(columns.numeric)),
         ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), list(columns.categorical))],
        verbose_feature_names_out=False)


def make_xgboost(columns: Columns, seed: int = 42) -> Pipeline:
    return Pipeline([("prep", _encoder(columns, scale=False)),
                     ("model", XGBClassifier(random_state=seed, **XGB_PARAMS))])


def make_logistic(columns: Columns, seed: int = 42) -> Pipeline:
    """The baseline XGBoost has to beat."""
    return Pipeline([("prep", _encoder(columns, scale=True)),
                     ("model", LogisticRegression(max_iter=2000, random_state=seed))])


# --------------------------------------------------------------- evaluation

def make_folds(X, y, groups, n_splits: int, seed: int):
    """Train/test index pairs. With groups (for example customers), no group is on both sides of a split."""
    if groups is None:
        return list(StratifiedKFold(n_splits, shuffle=True, random_state=seed).split(X, y))
    return list(StratifiedGroupKFold(n_splits, shuffle=True, random_state=seed).split(X, y, groups))


def best_f1_threshold(y, p) -> float:
    """The probability cut-off that gives the best F1 on the given labels."""
    grid = np.linspace(0.05, 0.95, 91)
    scores = [f1_score(y, p >= t, zero_division=0) for t in grid]
    return float(grid[int(np.argmax(scores))])


def compare_models(X: pd.DataFrame, y, columns: Columns, groups=None, n_splits: int = 5, n_repeats: int = 5,
                   seed: int = 42) -> dict:
    """Logistic regression against XGBoost on repeated cross-validation.

    AUC does not depend on a cut-off. F1 (bad payers are the positive class) is given at 0.5 and at a cut-off
    picked on the training part only, so the test part never influences it.
    """
    X = X[columns.all].reset_index(drop=True)
    y = np.asarray(y)
    groups = None if groups is None else np.asarray(groups)
    makers = {"logistic": make_logistic, "xgboost": make_xgboost}
    scores = {name: {"auc": [], "f1_at_half": [], "f1_tuned": []} for name in makers}

    for repeat in range(n_repeats):
        for train, test in make_folds(X, y, groups, n_splits, seed + repeat):
            X_train, y_train = X.iloc[train], y[train]
            inner = make_folds(X_train, y_train, None if groups is None else groups[train], 3, seed + repeat)
            for name, make in makers.items():
                p = make(columns, seed).fit(X_train, y_train).predict_proba(X.iloc[test])[:, 1]
                oof = cross_val_predict(make(columns, seed), X_train, y_train, cv=inner, method="predict_proba")[:, 1]
                scores[name]["auc"].append(roc_auc_score(y[test], p))
                scores[name]["f1_at_half"].append(f1_score(y[test], p >= 0.5, zero_division=0))
                scores[name]["f1_tuned"].append(f1_score(y[test], p >= best_f1_threshold(y_train, oof), zero_division=0))

    summary = {name: {metric: (float(np.mean(v)), float(np.std(v))) for metric, v in metrics.items()}
               for name, metrics in scores.items()}
    gain = np.array(scores["xgboost"]["auc"]) - np.array(scores["logistic"]["auc"])
    summary["folds"] = len(gain)
    summary["auc_gain_mean"] = float(gain.mean())
    summary["xgboost_better_in"] = int((gain > 0).sum())
    return summary


def format_comparison(result: dict, title: str) -> str:
    lines = [title, f"  {'':10} {'AUC':>14} {'F1 at 0.5':>14} {'F1 tuned':>14}"]
    for name in ("logistic", "xgboost"):
        cells = [f"{result[name][m][0]:.3f} ± {result[name][m][1]:.3f}" for m in ("auc", "f1_at_half", "f1_tuned")]
        lines.append(f"  {name:10} {cells[0]:>14} {cells[1]:>14} {cells[2]:>14}")
    lines.append(f"  XGBoost AUC minus logistic AUC: {result['auc_gain_mean']:+.3f} on average, "
                 f"XGBoost ahead in {result['xgboost_better_in']} of {result['folds']} folds")
    return "\n".join(lines)


# ------------------------------------------------------- the model, with reasons

@dataclass(frozen=True)
class Reason:
    """One input and how far it pushed this customer's risk (SHAP value in log-odds; above 0 raises risk)."""
    feature: str
    value: object
    effect: float

    @property
    def direction(self) -> str:
        return "raises" if self.effect > 0 else "lowers"


def describe(reason: Reason, labels: dict | None = None) -> str:
    name = (labels or {}).get(reason.feature, reason.feature.replace("_", " "))
    value = f"{reason.value:g}" if isinstance(reason.value, numbers.Real) else reason.value
    return f"{name} = {value} {reason.direction} the risk"


def risk_band(p: float, low_below: float = 0.35, high_from: float = 0.65) -> str:
    """Turn a probability into the low / medium / high words the rest of DealBridge uses."""
    return "low" if p < low_below else "high" if p >= high_from else "medium"


class CreditModel:
    """XGBoost bad-payer model that can say why, using SHAP values added up per original column."""

    def __init__(self, columns: Columns, seed: int = 42):
        self.columns = columns
        self.seed = seed
        self.pipeline = None

    def fit(self, X: pd.DataFrame, y) -> "CreditModel":
        self.pipeline = make_xgboost(self.columns, self.seed).fit(X[self.columns.all], np.asarray(y))
        self._explainer = shap.TreeExplainer(self.pipeline["model"])
        sizes = [1] * len(self.columns.numeric)
        if self.columns.categorical:
            sizes += [len(c) for c in self.pipeline["prep"].named_transformers_["cat"].categories_]
        edges = np.cumsum([0] + sizes)
        self._slices = list(zip(edges[:-1], edges[1:]))  # which encoded columns belong to each original column
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        """Chance of the bad outcome (1), one value per row."""
        return self.pipeline.predict_proba(X[self.columns.all])[:, 1]

    def effects(self, X: pd.DataFrame) -> tuple[np.ndarray, float]:
        """SHAP effect of each original column on each row, and the base value (all in log-odds)."""
        encoded = self.pipeline["prep"].transform(X[self.columns.all])
        values = np.asarray(self._explainer.shap_values(encoded))
        if values.ndim == 3:
            values = values[..., 1]
        per_column = np.column_stack([values[:, a:b].sum(axis=1) for a, b in self._slices])
        return per_column, float(np.ravel(self._explainer.expected_value)[0])

    def explain(self, X: pd.DataFrame, top: int = 3) -> list[list[Reason]]:
        """The strongest reasons behind each row's score, strongest first."""
        effects, _ = self.effects(X)
        names = self.columns.all
        reasons = []
        for i in range(len(X)):
            row = X.iloc[i]
            order = np.argsort(-np.abs(effects[i]))[:top]
            reasons.append([Reason(names[j], row[names[j]], float(effects[i, j])) for j in order])
        return reasons

    def importance(self, X: pd.DataFrame) -> pd.Series:
        """Average size of each column's effect over the given rows, largest first."""
        effects, _ = self.effects(X)
        return pd.Series(np.abs(effects).mean(axis=0), index=self.columns.all).sort_values(ascending=False)


# ----------------------------------------------------------- German Credit (E3)

def load_german_credit(path: Path = GERMAN_PATH, drop_sensitive: bool = True):
    """Return (features, bad_payer 0/1, columns). Downloads and caches the file the first time."""
    path = Path(path)
    if not path.exists():
        from sklearn.datasets import fetch_openml
        path.parent.mkdir(parents=True, exist_ok=True)
        fetch_openml("credit-g", version=1, as_frame=True).frame.to_csv(path, index=False)
    df = pd.read_csv(path, keep_default_na=False, na_values=[""])  # "none" is a real answer here, not a gap
    y = (df["class"] == "bad").astype(int)
    X = df.drop(columns="class")
    if drop_sensitive:
        X = X.drop(columns=[c for c in GERMAN_SENSITIVE if c in X.columns])
    numeric = tuple(c for c in X.columns if pd.api.types.is_numeric_dtype(X[c]))
    categorical = tuple(c for c in X.columns if c not in numeric)
    return X, y, Columns(numeric, categorical)


# ------------------------------------------------------- DealBridge customers

# avg_delay_days and risk_level are left out on purpose: in the simulated data the late days are drawn around
# avg_delay_days and risk_level is computed from the same inputs, so using them would be cheating.
CUSTOMER_COLUMNS = Columns(
    numeric=("years_in_business", "annual_turnover_lakh", "gst_filing_regularity", "late_payments_12m", "legal_cases"),
    categorical=("size", "sector"))
CUSTOMER_LABELS = {
    "years_in_business": "years in business",
    "annual_turnover_lakh": "yearly turnover (lakh)",
    "gst_filing_regularity": "GST filing regularity",
    "late_payments_12m": "late payments in the last 12 months",
    "legal_cases": "legal cases",
    "size": "company size",
    "sector": "sector",
}


def customer_training_frame(customers: pd.DataFrame, deals: pd.DataFrame):
    """One row per won deal: the customer's details, and 1 if that deal was paid more than LATE_DAYS late.

    Also returns the customer id of each row, so that evaluation can keep a customer on one side of a split.
    """
    won = deals[deals["status"] == "won"].merge(customers, on="customer_id")
    X = won[CUSTOMER_COLUMNS.all].reset_index(drop=True)
    y = (won["days_late"] > LATE_DAYS).astype(int).reset_index(drop=True)
    return X, y, won["customer_id"].to_numpy()


def train_customer_model(customers: pd.DataFrame, deals: pd.DataFrame, seed: int = 42) -> CreditModel:
    X, y, _ = customer_training_frame(customers, deals)
    return CreditModel(CUSTOMER_COLUMNS, seed).fit(X, y)


def score_customers(model: CreditModel, customers: pd.DataFrame, top: int = 3) -> pd.DataFrame:
    """Chance of paying late, a low/medium/high band, and the top reasons in plain words, per customer."""
    p = model.predict_proba(customers)
    why = ["; ".join(describe(r, CUSTOMER_LABELS) for r in reasons) for reasons in model.explain(customers, top)]
    return pd.DataFrame({"customer_id": customers["customer_id"].to_numpy(), "p_late": np.round(p, 3),
                         "band": [risk_band(v) for v in p], "why": why})
