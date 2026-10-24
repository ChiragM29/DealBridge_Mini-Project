import io
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import tools
from generate_data import WIN_COEFFICIENTS, WIN_INTERCEPT, generate, win_probability
from ml.pricing import (GRID_ADVANCE, GRID_DAYS, WIN_FEATURES, WinModel, coefficient_intervals, compare_pricing,
                        compare_win_models, feasible_offers, fixed_discount_offer, offer_features, pick_best,
                        standard_terms, win_training_frame)
from rules import SellerPolicy, check_seller_offer
from tools import Offer

RATE = SellerPolicy().cost_of_capital_percent
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def data():
    customers, _, deals = generate()  # the same data as data/*.csv
    return customers, deals


@pytest.fixture(scope="module")
def model(data):
    X, y, _ = win_training_frame(*data)
    return WinModel().fit(X, y)


# --------------------------------------------------- the generator's true rule

def test_true_win_probability_matches_the_stated_rule():
    # discount 6, no days, no advance, micro firm: log-odds exactly 0
    assert win_probability(6, 0, 0, "micro") == pytest.approx(0.5)
    # each discount point is worth 0.4 log-odds; medium firms +0.3; 30% advance costs 0.45
    z = 0.4 * 10 - 2.4 + 0.01 * 45 - 0.015 * 20 + 0.3
    assert win_probability(10, 45, 20, "medium") == pytest.approx(1 / (1 + np.exp(-z)))
    assert win_probability(10, 45, 20, "small") == pytest.approx(win_probability(10, 45, 20, "micro"))
    assert WIN_INTERCEPT == pytest.approx(-2.4) and WIN_COEFFICIENTS["discount_percent"] == pytest.approx(0.4)


def test_generator_still_produces_the_committed_csv_files(data):
    customers, _, deals = generate()
    for name, frame in (("customers", customers), ("deals", deals)):
        committed = pd.read_csv(f"data/{name}.csv")
        assert committed.equals(pd.read_csv(io.StringIO(frame.to_csv(index=False)))), name


# ---------------------------------------------------------------------- data

def test_training_frame_has_the_offer_terms_and_no_leaky_columns(data):
    customers, deals = data
    X, y, groups = win_training_frame(customers, deals)
    assert list(X.columns) == list(WIN_FEATURES)
    assert len(X) == len(y) == len(groups) == len(deals) == 500
    assert int(y.sum()) == int((deals["status"] == "won").sum())
    assert ((X["size_small"] + X["size_medium"]) <= 1).all()
    for leaky in ("qty", "margin_percent", "days_late", "status", "unit_cost", "list_price", "freebies_cost"):
        assert leaky not in X.columns


def test_offer_features_follow_the_offers_and_the_customer_size():
    offers = [Offer(5, 1000, 4, 10, 30), Offer(5, 1000, 9, 0, 60)]
    f = offer_features(offers, "medium")
    assert f["discount_percent"].tolist() == [4, 9] and f["payment_days"].tolist() == [30, 60]
    assert f["advance_percent"].tolist() == [10, 0]
    assert f["size_medium"].tolist() == [1, 1] and f["size_small"].tolist() == [0, 0]
    assert offer_features(offers, "micro")[["size_small", "size_medium"]].to_numpy().sum() == 0


# ------------------------------------------------------- what the model learns

def test_model_recovers_the_hidden_rule_when_given_enough_deals():
    # With 6,000 deals each estimate should be within about 4 standard errors of the truth.
    customers, _, deals = generate(seed=0, n_customers=150, n_deals=6000)
    X, y, _ = win_training_frame(customers, deals)
    found = WinModel().fit(X, y).coefficients()
    assert found["discount_percent"] == pytest.approx(0.4, abs=0.025)
    assert found["payment_days"] == pytest.approx(0.01, abs=0.005)
    assert found["advance_percent"] == pytest.approx(-0.015, abs=0.012)
    assert found["intercept"] == pytest.approx(-2.4, abs=0.3)


def test_win_model_beats_a_constant_guess_on_unseen_deals(data):
    X, y, groups = win_training_frame(*data)
    r = compare_win_models(X, y, groups, n_splits=3, n_repeats=1)
    assert r["constant"]["auc"][0] == pytest.approx(0.5)
    assert r["logistic"]["auc"][0] > 0.8
    assert r["logistic"]["log_loss"][0] < r["constant"]["log_loss"][0] - 0.1
    assert r["logistic"]["brier"][0] < r["constant"]["brier"][0]


def test_coefficient_intervals_have_the_expected_shape(data):
    X, y, _ = win_training_frame(*data)
    iv = coefficient_intervals(X, y, n_boot=30)
    assert list(iv.index) == ["intercept", *WIN_FEATURES] and list(iv.columns) == ["estimate", "low", "high"]
    assert (iv["low"] <= iv["high"]).all()
    assert iv.loc["discount_percent", "low"] > 0  # a bigger discount clearly makes a win more likely


def test_probabilities_rise_with_the_discount(model):
    offers = [Offer(10, 60000, d, 0, 30) for d in (0, 6, 12)]
    p = model.probabilities(offer_features(offers, "small"))
    assert p[0] < p[1] < p[2] and ((0 < p) & (p < 1)).all()


# ------------------------------------------------------------ choosing a price

def test_feasible_offers_all_pass_the_rule_checker():
    for risk in ("low", "medium", "high"):
        offers = feasible_offers(10, 60000, 47000, risk)
        assert offers
        for o in offers:
            assert check_seller_offer(o, 47000, risk) == []
            assert o.discount_percent <= 12 and o.payment_days in GRID_DAYS and o.advance_percent in GRID_ADVANCE
    assert min(o.advance_percent for o in feasible_offers(10, 60000, 47000, "high")) == 30  # policy S6


def test_no_allowed_offer_means_no_recommendation(model):
    # 1,000 servers on credit to a high-risk customer: the unpaid amount is far above the policy limit
    assert feasible_offers(1000, 150000, 118000, "high") == []
    assert model.recommend(1000, 150000, 118000, "high", "medium") is None


def test_pick_best_chooses_the_highest_chance_weighted_profit():
    a, b = Offer(10, 1000, 0, 0, 30), Offer(10, 1000, 5, 0, 30)
    # profit: a 2000 - 98.63 = 1901.37, b 1500 - 93.70 = 1406.30
    assert tools.profit(a, 800, RATE) == pytest.approx(1901.37, abs=0.01)
    assert tools.profit(b, 800, RATE) == pytest.approx(1406.30, abs=0.01)
    pick = pick_best([a, b], [0.5, 0.9], 800, RATE)
    assert pick.offer == b and pick.expected_profit == pytest.approx(0.9 * 1406.30, abs=0.01)
    assert pick.p_win == 0.9 and pick.profit == pytest.approx(1406.30, abs=0.01)
    assert pick_best([a, b], [0.9, 0.5], 800, RATE).offer == a
    assert pick_best([a, b], [0.5, 0.5], 800, RATE).offer == a  # a tie goes to the first offer


def test_fixed_baseline_uses_the_usual_terms_and_the_required_advance():
    low = fixed_discount_offer(10, 60000, 47000, "low")
    assert (low.discount_percent, low.payment_days, low.advance_percent) == (8.0, 30, 0.0)
    assert fixed_discount_offer(10, 60000, 47000, "medium").advance_percent == 15.0
    assert fixed_discount_offer(10, 60000, 47000, "high").advance_percent == 30.0


def test_fixed_baseline_is_moved_to_an_allowed_offer_when_the_margin_is_too_thin():
    o = fixed_discount_offer(10, 1000, 880, "low")  # 8% off leaves a margin below 10%
    assert o is not None and o.discount_percent < 8 and check_seller_offer(o, 880, "low") == []


def test_recommendation_is_allowed_and_adds_up(model):
    for risk, size, qty in (("low", "small", 12), ("medium", "medium", 40), ("high", "micro", 3)):
        pick = model.recommend(qty, 42000, 33500, risk, size)
        assert pick is not None and check_seller_offer(pick.offer, 33500, risk) == []
        assert 0 < pick.p_win < 1
        assert pick.expected_profit == pytest.approx(pick.p_win * pick.profit)
        assert pick.profit == pytest.approx(tools.profit(pick.offer, 33500, RATE))


def test_default_recommendation_changes_only_the_discount(model):
    pick = model.recommend(20, 25000, 19500, "medium", "medium")
    assert pick.offer.payment_days == 30 and pick.offer.advance_percent == 15.0
    assert pick.offer in standard_terms(feasible_offers(20, 25000, 19500, "medium"), "medium")


def test_recommendation_is_never_worse_than_the_fixed_offer_by_its_own_model(model):
    # Both are on the same grid, so the model's own best must be at least as good as 8% under the same model.
    for risk, size, qty in (("low", "small", 12), ("medium", "medium", 40), ("low", "micro", 3)):
        fixed = fixed_discount_offer(qty, 42000, 33500, risk)
        pick = model.recommend(qty, 42000, 33500, risk, size)
        p_fixed = float(model.probabilities(offer_features([fixed], size))[0])
        assert pick.expected_profit >= p_fixed * tools.profit(fixed, 33500, RATE) - 1e-6


def test_choosing_terms_as_well_can_change_payment_days_or_advance(model):
    pick = model.recommend(20, 25000, 19500, "low", "medium", discount_only=False)
    assert check_seller_offer(pick.offer, 19500, "low") == []
    best_usual = model.recommend(20, 25000, 19500, "low", "medium")
    assert pick.expected_profit >= best_usual.expected_profit - 1e-6  # a bigger search can only do as well or better


# --------------------------------------------------------- comparing methods

def test_compare_pricing_is_repeatable_and_the_oracle_is_the_best_possible():
    a = compare_pricing([300, 301], n_scenarios=40)
    b = compare_pricing([300, 301], n_scenarios=40)
    assert a == b
    assert len(a["rows"]) == 2
    for row in a["rows"]:
        assert 0 < row["scenarios"] <= 40
        assert row["oracle"] >= row["model_discount"] and row["oracle"] >= row["model_all"]  # the oracle searches the most
        assert min(row["fixed"], row["model_discount"], row["model_all"], row["oracle"]) > 0
    assert set(a["shapes"]) == {"fixed", "model_discount", "model_all", "oracle"}
    assert a["skipped"] + sum(r["scenarios"] for r in a["rows"]) == 80


# ------------------------------------------------------ grid and imports

def test_policy_required_advance_is_added_to_the_grid_when_inside_the_range_of_past_deals(model):
    custom = SellerPolicy(required_advance_percent={"low": 0.0, "medium": 25.0, "high": 30.0})
    offers = feasible_offers(10, 60000, 47000, "medium", custom)
    assert offers and {o.advance_percent for o in offers} == {25.0, 30.0}  # 25 is new; 0, 10, 15 and 20 now break S6
    assert fixed_discount_offer(10, 60000, 47000, "medium", policy=custom).advance_percent == 25.0
    pick = model.recommend(10, 60000, 47000, "medium", "small", custom)
    assert pick.offer.advance_percent == 25.0 and check_seller_offer(pick.offer, 47000, "medium", custom) == []


def test_a_required_advance_beyond_the_past_deals_gives_no_suggestion(model):
    far = SellerPolicy(required_advance_percent={"low": 0.0, "medium": 15.0, "high": 40.0})
    assert feasible_offers(10, 60000, 47000, "high", far) == []  # the model never saw advances above 30%
    assert model.recommend(10, 60000, 47000, "high", "small", far) is None
    assert feasible_offers(10, 60000, 47000, "low", far)  # the other risk levels are unaffected


def test_unknown_risk_level_is_still_refused():
    with pytest.raises(ValueError):
        feasible_offers(10, 60000, 47000, "unknown")


def test_importing_the_pricing_model_does_not_load_shap_or_xgboost():
    code = "import sys, ml.pricing; sys.exit(1 if {'shap', 'xgboost'} & set(sys.modules) else 0)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT)
    assert result.returncode == 0, result.stderr


def test_deals_still_open_have_no_outcome_and_are_not_used_to_learn_acceptance(data):
    customers, deals = data
    live = deals.copy()
    live.loc[live.index[:12], "status"] = "negotiating"
    live.loc[live.index[12:20], "status"] = "open"
    X, y, groups = win_training_frame(customers, live)
    X0, _, _ = win_training_frame(customers, deals)
    assert len(X) == len(X0) - 20 and len(y) == len(groups) == len(X)
