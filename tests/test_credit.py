import numpy as np
import pandas as pd
import pytest

from generate_data import generate
from ml.credit import (CUSTOMER_COLUMNS, GERMAN_SENSITIVE, LATE_DAYS, Columns, CreditModel, Reason, best_f1_threshold,
                       compare_models, customer_training_frame, describe, format_comparison, load_german_credit,
                       risk_band, score_customers, train_customer_model)
from ml.validation import make_folds

COLUMNS = Columns(numeric=("signal", "noise"), categorical=("colour",))


def toy(n=400, seed=0):
    """Only 'signal' (and, weakly, colour 'red') decide the outcome; 'noise' is random."""
    rng = np.random.default_rng(seed)
    X = pd.DataFrame({"signal": rng.normal(size=n), "noise": rng.normal(size=n),
                      "colour": rng.choice(["red", "green", "blue"], n)})
    z = 2.5 * X["signal"] + np.where(X["colour"] == "red", 1.0, 0.0)
    y = (rng.random(n) < 1 / (1 + np.exp(-z))).astype(int)
    return X, y


# ------------------------------------------------------------------ data

def test_german_credit_file_is_complete_and_sensitive_columns_are_dropped():
    X, y, cols = load_german_credit()
    assert len(X) == 1000 and int(y.sum()) == 300 and set(y) == {0, 1}
    assert not X.isna().any().any()
    assert not set(GERMAN_SENSITIVE) & set(X.columns)
    assert sorted(cols.all) == sorted(X.columns) and len(cols.all) == 18
    assert "none" in set(X["other_parties"])  # 'none' is an answer, not a missing value


def test_german_credit_can_keep_every_column_when_asked():
    X, _, cols = load_german_credit(drop_sensitive=False)
    assert set(GERMAN_SENSITIVE) <= set(X.columns) and len(cols.all) == 20


# ------------------------------------------------------------ small helpers

def test_best_threshold_finds_the_gap_between_the_classes():
    y = np.array([0, 0, 0, 0, 1, 1, 1, 1])
    p = np.array([0.1, 0.15, 0.2, 0.25, 0.7, 0.75, 0.8, 0.9])
    assert 0.25 < best_f1_threshold(y, p) <= 0.7


def test_risk_band_words():
    assert [risk_band(v) for v in (0.0, 0.34, 0.35, 0.64, 0.65, 1.0)] == ["low", "low", "medium", "medium", "high", "high"]


def test_folds_with_groups_never_split_a_group():
    groups = np.repeat(np.arange(30), 4)
    y = np.tile([0, 1], 60)
    for seed in (1, 2):
        for train, test in make_folds(np.zeros((120, 1)), y, groups, 5, seed):
            assert not set(groups[train]) & set(groups[test])
            assert len(train) + len(test) == 120


def test_describe_uses_plain_words_and_the_right_direction():
    assert describe(Reason("late_payments_12m", 4, 0.8)) == "late payments 12m = 4 raises the risk"
    assert describe(Reason("gst", 0.95, -0.4), {"gst": "GST filing"}) == "GST filing = 0.95 lowers the risk"
    assert describe(Reason("sector", "Retail", 0.1)) == "sector = Retail raises the risk"


# ---------------------------------------------------------------- the model

def test_model_learns_the_signal_and_ignores_the_noise():
    X, y = toy()
    model = CreditModel(COLUMNS).fit(X, y)
    importance = model.importance(X)
    assert importance.index[0] == "signal"
    assert importance["noise"] < 0.25 * importance["signal"]


def test_reasons_point_the_right_way():
    X, y = toy()
    model = CreditModel(COLUMNS).fit(X, y)
    risky = pd.DataFrame({"signal": [2.0], "noise": [0.0], "colour": ["red"]})
    safe = pd.DataFrame({"signal": [-2.0], "noise": [0.0], "colour": ["blue"]})
    top_risky = model.explain(risky, top=2)[0]
    top_safe = model.explain(safe, top=2)[0]
    assert top_risky[0].feature == "signal" and top_risky[0].direction == "raises"
    assert top_safe[0].feature == "signal" and top_safe[0].direction == "lowers"
    assert model.predict_proba(risky)[0] > 0.9 > 0.1 > model.predict_proba(safe)[0]


def test_effects_add_up_to_the_prediction():
    X, y = toy()
    model = CreditModel(COLUMNS).fit(X, y)
    effects, base = model.effects(X.head(25))
    p = model.predict_proba(X.head(25))
    assert base + effects.sum(axis=1) == pytest.approx(np.log(p / (1 - p)), abs=1e-3)


def test_category_effects_are_added_up_per_original_column():
    X, y = toy()
    model = CreditModel(COLUMNS).fit(X, y)
    effects, _ = model.effects(X.head(10))
    assert effects.shape == (10, 3)  # one column each for signal, noise and colour, not one per colour
    reason_for_colour = [r for r in model.explain(X.head(1), top=3)[0] if r.feature == "colour"][0]
    assert reason_for_colour.value == X["colour"].iloc[0]


def test_an_unseen_category_does_not_crash_the_model():
    X, y = toy()
    model = CreditModel(COLUMNS).fit(X, y)
    new = pd.DataFrame({"signal": [0.0], "noise": [0.0], "colour": ["purple"]})
    assert 0 <= model.predict_proba(new)[0] <= 1
    assert len(model.explain(new)[0]) == 3


def test_model_works_with_numbers_only():
    X, y = toy()
    numbers_only = Columns(numeric=("signal", "noise"))
    model = CreditModel(numbers_only).fit(X, y)
    assert model.effects(X.head(3))[0].shape == (3, 2)


def test_same_seed_gives_the_same_predictions():
    X, y = toy()
    a = CreditModel(COLUMNS, seed=3).fit(X, y).predict_proba(X)
    b = CreditModel(COLUMNS, seed=3).fit(X, y).predict_proba(X)
    assert np.array_equal(a, b)


# ---------------------------------------------------------------- comparison

def test_comparison_reports_both_models_and_both_beat_chance():
    X, y = toy()
    r = compare_models(X, y, COLUMNS, n_splits=3, n_repeats=2)
    assert r["folds"] == 6
    for name in ("logistic", "xgboost"):
        auc_mean, auc_std = r[name]["auc"]
        assert 0.8 < auc_mean <= 1 and auc_std >= 0
        for metric in ("f1_at_half", "f1_tuned"):
            assert 0 <= r[name][metric][0] <= 1
    assert 0 <= r["xgboost_better_in"] <= 6
    text = format_comparison(r, "toy")
    assert "logistic" in text and "xgboost" in text and "of 6 folds" in text


def test_comparison_is_repeatable():
    X, y = toy(200)
    a = compare_models(X, y, COLUMNS, n_splits=3, n_repeats=1)
    b = compare_models(X, y, COLUMNS, n_splits=3, n_repeats=1)
    assert a == b


def test_comparison_on_shuffled_labels_is_near_chance():
    # If the pipeline leaked test labels, this would score well above 0.5.
    X, y = toy()
    shuffled = np.random.default_rng(1).permutation(y)
    r = compare_models(X, shuffled, COLUMNS, n_splits=3, n_repeats=2)
    assert r["xgboost"]["auc"][0] < 0.6 and r["logistic"]["auc"][0] < 0.6


# --------------------------------------------------- DealBridge customers

@pytest.fixture(scope="module")
def sim():
    customers, _, deals = generate(seed=42)
    return customers, deals


def test_leaky_columns_are_not_used_for_customers():
    assert "avg_delay_days" not in CUSTOMER_COLUMNS.all and "risk_level" not in CUSTOMER_COLUMNS.all


def test_training_rows_are_won_deals_with_the_late_label(sim):
    customers, deals = sim
    X, y, groups = customer_training_frame(customers, deals)
    won = deals[deals["status"] == "won"]
    assert len(X) == len(y) == len(groups) == len(won)
    assert list(X.columns) == CUSTOMER_COLUMNS.all
    assert int(y.sum()) == int((won["days_late"] > LATE_DAYS).sum())
    assert set(groups) <= set(customers["customer_id"])


def test_scores_one_row_per_customer_and_ranks_the_risky_above_the_safe(sim):
    customers, deals = sim
    model = train_customer_model(customers, deals)
    scored = score_customers(model, customers)
    assert len(scored) == len(customers) and list(scored["customer_id"]) == list(customers["customer_id"])
    assert scored["p_late"].between(0, 1).all() and set(scored["band"]) <= {"low", "medium", "high"}
    assert scored["why"].str.count(r"\bthe risk\b").eq(3).all()
    risk = customers.set_index("customer_id")["risk_level"]
    mean_p = scored.set_index("customer_id")["p_late"].groupby(risk).mean()
    assert mean_p["high"] > mean_p["medium"] > mean_p["low"]


def test_sector_matters_less_than_the_real_drivers(sim):
    # The generator never uses sector, so the model should not rely on it.
    customers, deals = sim
    X, y, _ = customer_training_frame(customers, deals)
    importance = CreditModel(CUSTOMER_COLUMNS).fit(X, y).importance(X)
    for driver in ("gst_filing_regularity", "late_payments_12m", "legal_cases"):
        assert importance["sector"] < importance[driver]


def test_won_deals_with_no_payment_recorded_are_not_counted_as_on_time(sim_data=None):
    customers, _, deals = generate()
    live = deals.copy()
    unpaid = live[live["status"] == "won"].head(20).index
    live.loc[unpaid, "days_late"] = np.nan  # as in the live app: won, payment not recorded yet
    X, y, groups = customer_training_frame(customers, live)
    X0, y0, _ = customer_training_frame(customers, deals)
    assert len(X) == len(X0) - 20 and len(y) == len(groups) == len(X)
