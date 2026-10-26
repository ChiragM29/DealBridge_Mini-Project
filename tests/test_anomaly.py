import math

import numpy as np
import pandas as pd
import pytest

import tools
from generate_data import QTY_RANGE, generate, make_deals
from ml.anomaly import FEATURES, KINDS, AnomalyDetector, deal_features, evaluate_detector, plant_anomalies
from tools import Offer


@pytest.fixture(scope="module")
def world():
    customers, products, deals = generate()  # the same data as data/*.csv
    return customers, products, deals


@pytest.fixture(scope="module")
def detector(world):
    customers, _, deals = world
    return AnomalyDetector(seed=1).fit(deals, customers)


def strange(world, kind, strength, n=40, seed=5):
    customers, products, _ = world
    rng = np.random.default_rng(seed)
    base = make_deals(rng, customers, products, n)
    return base, plant_anomalies(base, customers, kind, strength, rng)


# ----------------------------------------------------------------- features

def test_features_match_a_hand_calculation():
    customers = pd.DataFrame({"customer_id": [1], "size": ["small"], "annual_turnover_lakh": [100.0]})
    deals = pd.DataFrame({"customer_id": [1], "qty": [10], "list_price": [50000.0], "unit_cost": [40000.0],
                          "discount_percent": [10.0], "advance_percent": [20.0], "payment_days": [30],
                          "freebies_cost": [5000.0]})
    f = deal_features(deals, customers, {"small": 20.0}).iloc[0]
    assert list(deal_features(deals, customers, {"small": 20.0}).columns) == list(FEATURES)
    assert f["log_value"] == pytest.approx(math.log(450_000))  # 10 x 50,000 less 10%
    assert f["qty_ratio"] == pytest.approx(0.5)
    assert (f["discount_percent"], f["advance_percent"], f["payment_days"]) == (10, 20, 30)
    assert f["freebies_percent"] == pytest.approx(100 * 5000 / 450_000)
    assert f["margin_percent"] == pytest.approx(tools.margin_percent(Offer(10, 50000, 10, 20, 30, 5000), 40000, 12))
    assert f["margin_percent"] == pytest.approx(9.21, abs=0.01)  # (450,000 - 400,000 - 5,000 - 3,550.68) / 450,000
    assert f["value_vs_turnover"] == pytest.approx(0.045)


def test_features_keep_the_callers_row_labels(world):
    customers, _, deals = world
    part = deals.iloc[100:110]
    f = deal_features(part, customers, {"micro": 8.0, "small": 25.0, "medium": 74.0})
    assert list(f.index) == list(part.index) and not f.isna().any().any()


def test_a_deal_for_an_unknown_customer_is_refused(world):
    customers, _, deals = world
    bad = deals.head(2).copy()
    bad.loc[bad.index[0], "customer_id"] = 9999
    with pytest.raises(ValueError):
        deal_features(bad, customers, {"micro": 8.0, "small": 25.0, "medium": 74.0})


# ----------------------------------------------------------------- detector

def test_typical_quantity_is_the_median_for_each_size(world, detector):
    customers, _, deals = world
    sizes = deals.merge(customers[["customer_id", "size"]], on="customer_id")
    assert detector.typical_qty == sizes.groupby("size")["qty"].median().to_dict()


def test_the_forest_flags_about_the_chosen_share_of_ordinary_past_deals(world, detector):
    customers, _, deals = world
    s = detector.score(deals, customers)
    assert 0.02 <= s["by_forest"].mean() <= 0.045


def test_spread_is_never_zero_even_for_features_that_are_mostly_the_same_value(detector):
    assert (detector.spread > 0).all() and np.isfinite(detector.spread).all()


def test_scores_are_repeatable(world):
    customers, _, deals = world
    a = AnomalyDetector(seed=3).fit(deals, customers).score(deals, customers)
    b = AnomalyDetector(seed=3).fit(deals, customers).score(deals, customers)
    assert a.equals(b)


def test_flagged_deals_come_with_a_reason_and_the_others_do_not(world, detector):
    customers, _, deals = world
    s = detector.score(deals, customers)
    assert s["flagged"].any() and (~s["flagged"]).any()
    assert (s.loc[s["flagged"], "why"] != "").all() and (s.loc[~s["flagged"], "why"] == "").all()
    assert ((s["unusualness"] > 0) & (s["unusualness"] < 1)).all()
    assert (s["flagged"] == (s["by_forest"] | s["by_extreme"])).all()


def test_the_extreme_value_check_can_be_switched_off(world):
    customers, _, deals = world
    s = AnomalyDetector(seed=1, z_limit=None).fit(deals, customers).score(deals, customers)
    assert not s["by_extreme"].any() and (s["flagged"] == s["by_forest"]).all()


def test_an_order_five_times_too_big_is_flagged_and_the_reason_says_quantity(world, detector):
    customers, _, _ = world
    _, odd = strange(world, "oversize", 5.0)
    s = detector.score(odd, customers)
    assert s["flagged"].mean() >= 0.9
    assert all("quantity" in why for why in s["why"][s["flagged"]])


def test_a_price_typed_five_times_too_high_is_flagged_and_the_reason_says_margin(world, detector):
    customers, _, _ = world
    _, odd = strange(world, "price", 5.0)
    s = detector.score(odd, customers)
    assert s["flagged"].mean() >= 0.9
    assert any("margin" in why for why in s["why"][s["flagged"]])


def test_heavy_concessions_are_flagged(world, detector):
    customers, _, _ = world
    _, odd = strange(world, "concessions", 2.0)
    assert detector.score(odd, customers)["flagged"].mean() >= 0.9


def test_fresh_ordinary_deals_are_rarely_flagged(world, detector):
    customers, products, _ = world
    fresh = make_deals(np.random.default_rng(99), customers, products, 500)
    assert detector.score(fresh, customers)["flagged"].mean() < 0.12


def test_tail_probability_is_smallest_beyond_everything_seen_and_about_half_at_the_middle(world, detector):
    customers, _, deals = world
    X = deal_features(deals, customers, detector.typical_qty)
    far = X.iloc[[0]].copy()
    far["qty_ratio"] = 100.0
    mid = X.iloc[[0]].copy()
    mid["qty_ratio"] = X["qty_ratio"].median()
    n = len(X)
    assert detector._tails(far)["qty_ratio"].iloc[0] == pytest.approx(1 / (n + 1))
    assert detector._tails(mid)["qty_ratio"].iloc[0] > 0.4


# ---------------------------------------------------------------- planting

def test_planting_changes_only_what_it_says(world):
    customers, _, _ = world
    for name, kind, strength in KINDS:
        base, odd = strange(world, kind, strength, n=25)
        assert len(odd) == len(base) and list(odd.columns) == list(base.columns)
        untouched = {"oversize": ["list_price", "discount_percent", "payment_days", "freebies_cost", "unit_cost"],
                     "price": ["qty", "discount_percent", "payment_days", "freebies_cost", "unit_cost"],
                     "concessions": ["qty", "list_price", "unit_cost", "advance_percent"]}[kind]
        for col in untouched + ["customer_id", "product_id"]:
            assert (odd[col].to_numpy() == base[col].to_numpy()).all(), (name, col)
        for r in odd.itertuples():  # every planted deal is still a valid offer
            Offer(int(r.qty), float(r.list_price), float(r.discount_percent), float(r.advance_percent),
                  int(r.payment_days), float(r.freebies_cost))


def test_each_kind_makes_the_intended_change(world):
    customers, _, _ = world
    size = customers.set_index("customer_id")["size"]
    base, big = strange(world, "oversize", 2.0)
    top = base["customer_id"].map(size).map({k: v[1] - 1 for k, v in QTY_RANGE.items()})
    assert ((big["qty"] >= 1.8 * top) & (big["qty"] <= 2.2 * top + 1)).all()
    base, typed = strange(world, "price", 5.0)
    assert np.allclose(typed["list_price"], 5.0 * base["list_price"])
    _, mild = strange(world, "concessions", 1.0)
    _, hard = strange(world, "concessions", 2.0)
    assert mild["discount_percent"].between(22, 26).all() and (mild["payment_days"] == 90).all()
    assert hard["discount_percent"].between(32, 40).all() and (hard["payment_days"] == 150).all()
    assert (mild["freebies_cost"] > 0).all() and (hard["freebies_cost"] > mild["freebies_cost"]).all()


def test_an_unknown_kind_is_refused(world):
    customers, products, _ = world
    rng = np.random.default_rng(0)
    with pytest.raises(ValueError):
        plant_anomalies(make_deals(rng, customers, products, 3), customers, "nonsense", 1.0, rng)


# --------------------------------------------------------------- evaluation

def test_the_evaluation_is_repeatable_and_complete():
    a = evaluate_detector([310, 311], per_kind=15, n_normal=150)
    b = evaluate_detector([310, 311], per_kind=15, n_normal=150)
    assert a == b and len(a["rows"]) == 2
    for row in a["rows"]:
        assert set(row["false_alarm"]) == {"forest", "extreme", "either"} and 0 <= row["false_alarm"]["either"] < 0.25
        assert set(row["kinds"]) == {name for name, _, _ in KINDS}
        for name, _, _ in KINDS:
            k = row["kinds"][name]
            assert 0.5 <= k["auc"]["forest"] <= 1 and 0 <= k["recall"]["either"] <= 1
            assert k["recall"]["either"] >= max(k["recall"]["forest"], k["recall"]["extreme"]) - 1e-9
        assert row["kinds"]["order 5x the biggest usual"]["recall"]["either"] >= 0.9
        assert row["kinds"]["heavy concessions (strong)"]["rules_block"] == 1.0  # the rules already stop these


# ------------------------------------------------------------- how the reasons read

def test_reasons_never_say_minus_zero_and_small_deals_are_not_zero_percent():
    from ml.anomaly import _phrase
    assert _phrase("margin_percent", -0.4, 12.0) == "margin 0% (usual 12%)"
    assert _phrase("margin_percent", -33.2, 12.0) == "margin -33% (usual 12%)"
    assert _phrase("value_vs_turnover", 0.0007, 0.05) == "deal is 0.1% of the customer's yearly turnover (usual 5%)"
    assert _phrase("value_vs_turnover", 0.97, 0.05) == "deal is 97% of the customer's yearly turnover (usual 5%)"
