import numpy as np
import pandas as pd
import pytest

from generate_data import generate
from ml.cashflow import (HORIZONS, METHODS, MIN_TRAINING_WEEKS, WARM_UP_WEEKS, WEEKS, CashflowForecaster,
                         actual_totals, compare_cashflow, deal_amounts, expected_delays, first_monday, known_at,
                         payment_events, pipeline_forecast, prophet_forecast, weekly_receipts)

COLUMNS = ["customer_id", "created", "qty", "list_price", "discount_percent", "advance_percent", "payment_days",
           "status", "days_late"]
NAN = np.nan


def frame(rows):
    return pd.DataFrame(rows, columns=COLUMNS)


# Four deals, worked out by hand (dates are Mondays unless noted):
#   D0  won   100,000 on 2024-01-01, 20% advance (20,000 that day), 80,000 due 30 days later + 10 late  -> 2024-02-10
#   D1  won    90,000 on 2024-01-08, no advance, 60 days + 5 late                                          -> 90,000 on 2024-03-13
#   D2  lost  (ignored)
#   D3  won    50,000 on 2024-01-15, 50% advance (25,000 that day), 25,000 due 30 days + 20 late          -> 2024-03-05
DEALS = frame([
    [1, "2024-01-01", 10, 10000, 0, 20, 30, "won", 10],
    [1, "2024-01-08", 5, 20000, 10, 0, 60, "won", 5],
    [2, "2024-01-15", 3, 40000, 5, 0, 30, "lost", NAN],
    [2, "2024-01-15", 1, 50000, 0, 50, 30, "won", 20],
])
CUSTOMERS = pd.DataFrame({"customer_id": [1, 2]})
ORIGIN = pd.Timestamp("2024-02-12")


@pytest.fixture(scope="module")
def sim():
    customers, _, deals = generate()  # the same data as data/*.csv
    return customers, deals


# ---------------------------------------------------------------- the ledger

def test_amounts_are_worked_out_from_the_offer():
    a = deal_amounts(DEALS)
    assert a["revenue"].tolist() == pytest.approx([100_000, 90_000, 114_000, 50_000])
    assert a["advance"].tolist() == pytest.approx([20_000, 0, 0, 25_000])
    assert a["balance"].tolist() == pytest.approx([80_000, 90_000, 114_000, 25_000])


def test_the_week_starts_on_a_monday():
    assert first_monday(["2024-01-05", "2024-03-01"]) == pd.Timestamp("2024-01-01")  # a Friday
    assert first_monday(["2024-01-01"]) == pd.Timestamp("2024-01-01")  # already a Monday


def test_known_at_hides_what_had_not_happened_yet():
    extra = pd.concat([DEALS, frame([[1, "2024-02-12", 1, 1000, 0, 0, 30, "won", 5]])], ignore_index=True)
    known = known_at(extra, ORIGIN)
    assert len(known) == 4  # the deal created on the origin day itself is not known yet
    assert known.loc[0, "days_late"] == 10  # paid on 10 February, before the origin: the delay is known
    assert np.isnan(known.loc[1, "days_late"]) and np.isnan(known.loc[3, "days_late"])  # paid in March: still open


def test_payment_events_are_dated_when_the_money_arrives():
    events = payment_events(known_at(DEALS, ORIGIN), ORIGIN).sort_values("date")
    assert events["date"].tolist() == [pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-15"), pd.Timestamp("2024-02-10")]
    assert events["amount"].tolist() == pytest.approx([20_000, 25_000, 80_000])  # lost deal, zero advance and unpaid balances absent


def test_weekly_receipts_land_in_the_right_week():
    events = payment_events(known_at(DEALS, ORIGIN), ORIGIN)
    weekly = weekly_receipts(events, pd.Timestamp("2024-01-01"), ORIGIN)
    assert weekly.index[0] == pd.Timestamp("2024-01-01") and len(weekly) == 6
    assert weekly.tolist() == pytest.approx([20_000, 0, 25_000, 0, 0, 80_000])  # 10 February is in the week of 5 February


def test_actual_totals_for_30_60_and_90_days():
    got = actual_totals(DEALS, pd.Timestamp("2024-01-01"))
    assert got["30 days"] == pytest.approx(45_000)  # weeks 0 to 3: both advances
    assert got["60 days"] == pytest.approx(125_000)  # plus the 80,000 of 10 February
    assert got["90 days"] == pytest.approx(240_000)  # plus 25,000 on 5 March and 90,000 on 13 March


# ------------------------------------------------------------- the open deals

def test_each_customers_usual_delay_leans_toward_the_overall_average():
    paid = frame([[1, "2024-01-01", 1, 1000, 0, 0, 30, "won", 10], [1, "2024-01-08", 1, 1000, 0, 0, 30, "won", 20],
                  [2, "2024-01-15", 1, 1000, 0, 0, 30, "won", 40], [2, "2024-01-22", 1, 1000, 0, 0, 30, "lost", NAN]])
    customers = pd.DataFrame({"customer_id": [1, 2, 3]})
    delays, overall = expected_delays(paid, customers)
    assert overall == pytest.approx(70 / 3)
    assert delays[1] == pytest.approx((30 + 3 * overall) / 5) and delays[1] == pytest.approx(20.0)
    assert delays[2] == pytest.approx((40 + 3 * overall) / 4) and delays[2] == pytest.approx(27.5)
    assert delays[3] == pytest.approx(overall)  # a customer with no paid deals gets the overall average


def test_an_open_deal_is_expected_on_its_due_date_plus_the_usual_delay():
    paid = frame([[1, "2023-06-05", 1, 1000, 0, 0, 30, "won", 10], [1, "2023-06-12", 1, 1000, 0, 0, 30, "won", 20]])
    open_deal = frame([[1, "2024-01-01", 10, 10000, 0, 20, 30, "won", NAN]])  # 80,000 still to come
    known = pd.concat([paid, open_deal], ignore_index=True)
    # usual delay = 15 days, so the money is expected on 31 January + 15 days = 15 February
    got = pipeline_forecast(known, CUSTOMERS.iloc[[0]], pd.Timestamp("2024-01-29"))
    assert got.sum() == pytest.approx(80_000) and got[2] == pytest.approx(80_000)  # 17 days away: the third week (index 2)
    late = pipeline_forecast(known, CUSTOMERS.iloc[[0]], pd.Timestamp("2024-03-04"))
    assert late[0] == pytest.approx(80_000)  # past the expected date and still unpaid: assumed to arrive at once
    far = pipeline_forecast(known, CUSTOMERS.iloc[[0]], pd.Timestamp("2023-11-01"))
    assert far.sum() == 0  # more than 13 weeks away: outside the forecast
    assert len(got) == WEEKS


def test_paid_and_lost_deals_are_not_in_the_open_pipeline():
    got = pipeline_forecast(known_at(DEALS, pd.Timestamp("2024-06-03")), CUSTOMERS, pd.Timestamp("2024-06-03"))
    assert got.sum() == 0  # by June every deal is paid or lost


# ------------------------------------------------------------------- Prophet

def test_prophet_without_a_trend_forecasts_the_usual_level():
    history = pd.Series(100 + np.random.default_rng(0).uniform(-1, 1, 60), index=pd.date_range("2024-01-01", periods=60, freq="7D"))
    got = prophet_forecast(history)
    assert len(got) == WEEKS and (got >= 0).all() and np.allclose(got, 100, atol=3)


# ----------------------------------------------------------------- forecaster

def start_of(deals):
    return first_monday(deals["created"])


def test_the_forecast_is_prophet_corrected_by_what_the_open_deals_promise(sim):
    customers, deals = sim
    origin = start_of(deals) + pd.Timedelta(weeks=70)
    f = CashflowForecaster().fit(deals, customers, origin)
    weekly = f.weekly()
    assert weekly.shape == (WEEKS, 4) and weekly.index[0] == origin and (weekly.index[1] - weekly.index[0]).days == 7
    assert np.allclose(weekly["forecast"], np.maximum(weekly["prophet"] + weekly["open_deals"] - weekly["open_deals_usual"], 0))
    assert (weekly["forecast"] >= 0).all() and (weekly["open_deals_usual"] >= 0).all()
    totals = f.totals()
    assert list(totals) == [name for name, _ in HORIZONS]
    assert totals["30 days"] == pytest.approx(weekly["forecast"].iloc[:4].sum())
    assert totals["90 days"] == pytest.approx(weekly["forecast"].sum())
    assert totals["30 days"] <= totals["60 days"] <= totals["90 days"]
    assert len(f.history) == 70 - WARM_UP_WEEKS


def test_it_asks_for_enough_history(sim):
    customers, deals = sim
    start = start_of(deals)
    CashflowForecaster().fit(deals, customers, start + pd.Timedelta(weeks=WARM_UP_WEEKS + MIN_TRAINING_WEEKS))  # just enough
    with pytest.raises(ValueError, match="at least"):
        CashflowForecaster().fit(deals, customers, start + pd.Timedelta(weeks=WARM_UP_WEEKS + MIN_TRAINING_WEEKS - 1))


def test_the_forecast_cannot_see_the_future(sim):
    # Change everything that happens on or after the origin: later deals, and the delays of payments not yet made.
    customers, deals = sim
    origin = start_of(deals) + pd.Timedelta(weeks=70)
    before = CashflowForecaster().fit(deals, customers, origin)
    changed = deals.copy()
    created = pd.to_datetime(changed["created"])
    paid_on = created + pd.to_timedelta(changed["payment_days"] + changed["days_late"], unit="D")
    changed.loc[created >= origin, ["qty", "advance_percent"]] = [999, 90]
    changed.loc[(created < origin) & (paid_on >= origin), "days_late"] += 60
    assert not changed.equals(deals)
    after = CashflowForecaster().fit(changed, customers, origin)
    assert np.allclose(before.adjusted, after.adjusted, rtol=1e-6) and np.allclose(before.open_now, after.open_now)
    assert np.allclose(before.history.to_numpy(), after.history.to_numpy())
    # ...and the open deals really are used (if they silently vanished the check above would pass for the wrong reason):
    # their expected money is a good part of the balances that were unpaid on the origin date, and never more.
    unpaid = deals[(created < origin) & (paid_on >= origin) & (deals["status"] == "won")]
    unpaid_balance = deal_amounts(unpaid)["balance"].sum()
    assert 0.5 * unpaid_balance <= before.open_now.sum() <= unpaid_balance + 1e-6


def test_the_forecast_is_repeatable(sim):
    customers, deals = sim
    origin = start_of(deals) + pd.Timedelta(weeks=65)
    a = CashflowForecaster().fit(deals, customers, origin).adjusted
    b = CashflowForecaster().fit(deals, customers, origin).adjusted
    assert np.allclose(a, b, rtol=1e-6)


# ----------------------------------------------------------------- comparison

def test_the_comparison_covers_every_method_and_horizon_and_is_repeatable():
    a = compare_cashflow([300], step=16)
    b = compare_cashflow([300], step=16)
    assert a == b
    row = a["rows"][0]
    assert row["origins"] == 2
    assert set(row["mape"]) == set(METHODS)
    for method in METHODS:
        for horizon, _ in HORIZONS:
            assert 0 <= row["mape"][method][horizon] < 5
    assert all(0 < v < 1.5 for v in row["known_share"].values())


def test_an_empty_deals_table_is_refused_with_a_clear_message():
    with pytest.raises(ValueError, match="no deals"):
        CashflowForecaster().fit(DEALS.iloc[0:0], CUSTOMERS, pd.Timestamp("2025-01-06"))
