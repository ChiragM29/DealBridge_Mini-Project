from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

import db
from generate_data import generate
from insights import MIN_HISTORY, Insights
from ml.cashflow import CashflowForecaster, first_monday
from ml.credit import train_customer_model
from rules import SellerPolicy
from session import Store
from tests.fakes import scenario
from tools import Offer, profit

RATE = SellerPolicy().cost_of_capital_percent


def make_db(tmp_path, name="live.db", seed=True):
    path = str(tmp_path / name)
    con = db.init_db(path)
    if seed:
        db.load_seed(con, "data")
    con.close()
    return path


def start_deal(path, **changes):
    """A deal as the app creates it: one row in deals (negotiating, no final terms) and one in negotiations."""
    return Store(path).create(scenario(**changes), 1, 1, {"seller": "ai", "buyer": "ai"}, "t")


def finish_as_won(path, deal_id, discount=5, advance=0, days=30, freebies=0):
    con = db.connect(path)
    con.execute("UPDATE deals SET status='won', discount_percent=?, advance_percent=?, payment_days=?, freebies_cost=? "
                "WHERE deal_id=?", (discount, advance, days, freebies, deal_id))
    con.commit()
    con.close()


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    path = make_db(tmp_path_factory.mktemp("insights"))
    return path, Insights(path)


# ------------------------------------------------------------------ set-up

def test_every_model_is_trained_on_the_seed_history(seeded):
    _, ins = seeded
    assert ins.history_size == 500 and ins.notes == {}
    assert ins.credit is not None and ins.win is not None and ins.anomaly is not None


def test_deals_made_in_the_app_are_left_out_of_training(tmp_path, seeded):
    _, base = seeded
    path = make_db(tmp_path)
    started, finished = start_deal(path), start_deal(path)
    finish_as_won(path, finished, discount=40, days=150)
    con = db.connect(path)
    con.execute("UPDATE deals SET status='lost' WHERE deal_id=?", (started,))
    con.commit()
    con.close()
    ins = Insights(path)
    assert ins.history_size == 500  # the two new deals are not history
    row = ins.customers
    assert ins.credit.predict_proba(row).tolist() == base.credit.predict_proba(row).tolist()  # same model as without them


def test_a_database_with_too_little_history_says_so_instead_of_failing(tmp_path):
    path = make_db(tmp_path, "empty.db", seed=False)
    ins = Insights(path)
    assert ins.credit is None and ins.win is None and ins.anomaly is None
    assert set(ins.notes) == {"credit", "price", "unusual"} and "at least" in ins.notes["credit"]
    assert ins.unusual_deals() is None and ins.price_view("small", "low", 10, 1000.0, 800.0, Offer(10, 1000.0)) is None
    assert ins.offer_check(1, 10, 1000.0, 800.0, Offer(10, 1000.0)) is None
    path2 = make_db(tmp_path, "few.db")
    con = db.connect(path2)
    con.execute("DELETE FROM deals WHERE deal_id > ?", (MIN_HISTORY - 1,))
    con.commit()
    con.close()
    assert Insights(path2).anomaly is None  # fewer than MIN_HISTORY deals left


# ----------------------------------------------------------------- B1 credit

def test_the_credit_view_gives_the_chance_the_band_the_reasons_and_the_risk_on_file(seeded):
    path, ins = seeded
    customers, _, deals = generate()
    model = train_customer_model(customers, deals)
    for cid in (1, 2, 3, 20, 40):
        v = ins.credit_view(cid)
        row = customers[customers["customer_id"] == cid]
        assert v["p_late"] == pytest.approx(float(model.predict_proba(row)[0]))
        assert v["band"] in ("low", "medium", "high") and v["file_risk"] == row["risk_level"].iloc[0]
        assert len(v["reasons"]) == 3 and all(r.endswith("the risk") for r in v["reasons"])
        assert v["late_days"] == 20
        expected = {-1: "lower", 0: "same", 1: "higher"}[np.sign(["low", "medium", "high"].index(v["band"]) - ["low", "medium", "high"].index(v["file_risk"]))]
        assert v["versus_file"] == expected


def test_the_model_ranks_high_risk_customers_above_low_risk_ones(seeded):
    _, ins = seeded
    high = ins.customers[ins.customers["risk_level"] == "high"]["customer_id"]
    low = ins.customers[ins.customers["risk_level"] == "low"]["customer_id"]
    mean_p = lambda ids: np.mean([ins.credit_view(int(i))["p_late"] for i in ids])
    assert mean_p(high) > mean_p(low) + 0.3


def test_an_unknown_customer_or_deal_is_refused(seeded):
    _, ins = seeded
    with pytest.raises(KeyError):
        ins.credit_view(9999)
    with pytest.raises(KeyError):
        ins.deal_customer(999999)


def test_the_customer_and_size_of_a_deal_come_from_the_database(seeded):
    _, ins = seeded
    con = db.connect(ins.db_path)
    row = con.execute("SELECT d.customer_id, c.size FROM deals d JOIN customers c USING (customer_id) WHERE d.deal_id = 7").fetchone()
    con.close()
    assert ins.deal_customer(7) == (row["customer_id"], row["size"])


# ------------------------------------------------------------------ B2 price

def test_the_price_suggestion_is_an_allowed_discount_on_the_usual_terms(seeded):
    _, ins = seeded
    current = Offer(10, 60000.0, 5.0, 0.0, 30)
    v = ins.price_view("small", "low", 10, 60000.0, 47000.0, current)
    s = v["suggestion"]
    assert 0 <= s["discount"] <= 12 and s["days"] == 30 and s["advance"] == 0.0
    assert 0 < s["p_win"] < 1 and s["expected_profit"] == pytest.approx(s["p_win"] * s["profit"])
    assert s["profit"] == pytest.approx(profit(Offer(10, 60000.0, s["discount"], s["advance"], s["days"]), 47000.0, RATE))
    c = v["current"]
    assert c["expected_profit"] == pytest.approx(c["p_win"] * c["profit"]) and c["profit"] == pytest.approx(profit(current, 47000.0, RATE))
    assert s["expected_profit"] >= c["expected_profit"] - 1e-6  # the same terms, so the suggestion is at least as good


def test_a_bigger_discount_raises_the_estimated_chance_of_acceptance(seeded):
    _, ins = seeded
    chances = [ins.price_view("small", "low", 10, 60000.0, 47000.0, Offer(10, 60000.0, d, 0.0, 30))["current"]["p_win"] for d in (2, 6, 10)]
    assert chances[0] < chances[1] < chances[2]


def test_terms_beyond_anything_in_the_history_are_marked_as_a_guess(seeded):
    _, ins = seeded
    for current, in_range in ((Offer(10, 60000.0, 10.0, 20.0, 60), True), (Offer(10, 60000.0, 25.0, 0.0, 30), False),
                              (Offer(10, 60000.0, 5.0, 60.0, 30), False), (Offer(10, 60000.0, 5.0, 0.0, 120), False)):
        assert ins.price_view("small", "low", 10, 60000.0, 47000.0, current)["current"]["in_range"] is in_range, current


def test_no_suggestion_when_the_policy_allows_no_offer_on_the_usual_terms(seeded):
    _, ins = seeded
    v = ins.price_view("medium", "high", 1000, 150000.0, 118000.0, Offer(1000, 150000.0, 5.0, 30.0, 30))
    assert v["suggestion"] is None and 0 < v["current"]["p_win"] < 1


# ------------------------------------------------------------- B7 unusual deals

def test_an_ordinary_offer_is_not_flagged_and_a_wild_one_is_with_a_reason(seeded):
    _, ins = seeded
    fine = ins.offer_check(2, 12, 42000.0, 33500.0, Offer(12, 42000.0, 8.0, 10.0, 30))
    assert fine["flagged"] is False and fine["why"] == "" and 0 < fine["unusualness"] < 1
    wild = ins.offer_check(2, 400, 42000.0, 33500.0, Offer(400, 42000.0, 8.0, 10.0, 30))  # 400 where 40 is the most seen for this size
    assert wild["flagged"] is True and "quantity" in wild["why"]


def test_the_unusual_deals_table_lists_flagged_deals_strangest_first(seeded):
    _, ins = seeded
    t = ins.unusual_deals(top=5)
    assert list(t.columns) == ["Deal", "Customer", "Created", "Unusualness", "Why"]
    assert 1 <= len(t) <= 5 and t["Unusualness"].is_monotonic_decreasing and (t["Why"] != "").all()
    assert len(ins.unusual_deals(top=500)) >= len(t)


def test_a_won_deal_from_the_app_can_appear_but_a_lost_one_without_terms_never_does(tmp_path):
    path = make_db(tmp_path)
    ins = Insights(path)
    lost, odd = start_deal(path), start_deal(path)
    con = db.connect(path)
    con.execute("UPDATE deals SET status='lost' WHERE deal_id=?", (lost,))
    con.commit()
    con.close()
    finish_as_won(path, odd, discount=40, days=150, freebies=100000)
    shown = ins.unusual_deals(top=500)["Deal"].tolist()
    assert odd in shown and lost not in shown


# ---------------------------------------------------------------- B3 forecast

def test_a_past_forecast_matches_the_model_and_is_compared_with_what_arrived(seeded):
    path, ins = seeded
    customers, _, deals = generate()
    f = ins.cash_forecast(date(2025, 9, 29))
    assert f["ok"] and f["origin"] == pd.Timestamp("2025-09-29") and f["history_ends"] == date(2025, 12, 31)
    direct = CashflowForecaster().fit(deals, customers, pd.Timestamp("2025-09-29")).totals()
    assert f["totals"] == pytest.approx(direct)
    assert set(f["totals"]) == {"30 days", "60 days", "90 days"} and set(f["actual"]) == set(f["totals"])
    assert all(abs(f["totals"][h] - f["actual"][h]) / f["actual"][h] < 0.35 for h in f["totals"])  # the example from eval_cashflow.py
    assert len(f["weekly"]) == 13


def test_the_forecast_is_made_on_the_first_monday_on_or_after_the_date(seeded):
    _, ins = seeded
    assert ins.cash_forecast(date(2025, 9, 30))["origin"] == pd.Timestamp("2025-10-06")  # a Tuesday
    assert ins.cash_forecast(date(2025, 10, 6))["origin"] == pd.Timestamp("2025-10-06")


def test_too_early_a_date_gives_a_reason_not_an_error(seeded):
    _, ins = seeded
    f = ins.cash_forecast(date(2024, 6, 3))
    assert f["ok"] is False and "weeks" in f["reason"] and "totals" not in f
    assert ins.earliest_forecast_date() == (first_monday(generate()[2]["created"]) + pd.Timedelta(weeks=60)).date()
    assert ins.cash_forecast(ins.earliest_forecast_date())["ok"] is True
    assert ins.cash_forecast(ins.earliest_forecast_date() - timedelta(days=7))["ok"] is False


def test_a_forecast_from_today_has_no_actuals_yet_and_counts_unpaid_won_deals(tmp_path):
    path = make_db(tmp_path)
    ins = Insights(path)
    before = ins.cash_forecast()
    assert before["ok"] and "actual" not in before and before["open_deals"] == 0
    deal = start_deal(path)
    finish_as_won(path, deal, discount=5, advance=0, days=30)  # created today; 10 laptops at 60,000 less 5%
    after = ins.cash_forecast()
    assert after["open_deals"] == pytest.approx(10 * 60000 * 0.95)  # won, unpaid, expected within 13 weeks
    assert after["totals"]["90 days"] > before["totals"]["90 days"]


def test_the_default_forecast_date_is_inside_a_stale_history_and_today_for_a_current_one(seeded, tmp_path):
    _, ins = seeded
    assert ins.default_forecast_date() == date(2025, 9, 29)  # the sample history ends on 31 December 2025
    assert ins.default_forecast_date() >= ins.earliest_forecast_date()
    path = make_db(tmp_path)
    con = db.connect(path)
    newest = pd.to_datetime(con.execute("SELECT MAX(created) FROM deals").fetchone()[0])
    shift = (pd.Timestamp(date.today()) - newest).days - 5  # make the newest past deal five days old
    con.execute("UPDATE deals SET created = date(created, ?)", (f"+{shift} days",))
    con.commit()
    con.close()
    assert Insights(path).default_forecast_date() == date.today()


def test_with_no_deals_at_all_there_is_no_forecast_and_no_crash(tmp_path):
    ins = Insights(make_db(tmp_path, "nodeals.db", seed=False))
    assert ins.earliest_forecast_date() is None and ins.default_forecast_date() == date.today()
    f = ins.cash_forecast()
    assert f["ok"] is False and "no deals" in f["reason"] and f["history_ends"] is None


# ----------------------------------------------- a forecast made today must count deals made today, on any weekday

@pytest.mark.parametrize("today, first_week", [(date(2026, 10, 26), "2026-11-02"),   # a Monday
                                               (date(2026, 10, 27), "2026-11-02"),   # a Tuesday
                                               (date(2026, 10, 31), "2026-11-02"),   # a Saturday
                                               (date(2026, 11, 1), "2026-11-02")])   # a Sunday
def test_a_forecast_made_today_counts_deals_made_today_whatever_the_weekday(tmp_path, monkeypatch, today, first_week):
    import insights

    class FixedDay(date):
        @classmethod
        def today(cls):
            return cls(today.year, today.month, today.day)

    monkeypatch.setattr(insights, "date", FixedDay)
    path = make_db(tmp_path)
    ins = Insights(path)
    deal = start_deal(path)
    finish_as_won(path, deal, discount=5, advance=0, days=30)
    con = db.connect(path)
    con.execute("UPDATE deals SET created = ? WHERE deal_id = ?", (today.isoformat(), deal))
    con.commit()
    con.close()
    f = ins.cash_forecast()
    assert f["ok"] and f["made_today"] and f["origin"] == pd.Timestamp(first_week)
    assert f["open_deals"] == pytest.approx(10 * 60000 * 0.95)  # the deal made today is known


def test_a_forecast_for_a_past_monday_still_starts_on_that_monday_and_is_not_marked_as_made_today(seeded):
    _, ins = seeded
    f = ins.cash_forecast(date(2025, 9, 29))
    assert f["origin"] == pd.Timestamp("2025-09-29") and f["made_today"] is False
