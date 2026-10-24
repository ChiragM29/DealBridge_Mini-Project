"""B3: cash-flow forecast. How much money will arrive in the next 30, 60 and 90 days?

Two kinds of information are combined:
  * Prophet learns the usual amount that arrives each week from the payment history (used with no trend, because the
    simulated history has none; with Prophet's default trend the forecast was clearly worse, see eval_cashflow.py);
  * the deals already won but not yet paid are known: each is expected on its due date plus its customer's usual delay.

If the open deals promise more than they usually do at this point, next weeks' receipts should be higher than the usual
level, and the other way round. The forecast is Prophet's weekly figure corrected by that difference.

Money is counted when it arrives: the advance on the day the deal is created, the rest payment_days + days_late days
later. The history is simulated (generate_data.py), so eval_cashflow.py checks the method against what really happened
next, on several simulated histories, against simple "same as before" forecasts.

Run the evidence with:  python eval_cashflow.py
"""
import logging

import numpy as np
import pandas as pd

from generate_data import generate

WEEKS = 13  # forecast length: 13 weeks is about 90 days
HORIZONS = (("30 days", 4), ("60 days", 9), ("90 days", 13))  # whole weeks nearest to 30, 60 and 90 days
WARM_UP_WEEKS = 20  # money from deals created before the history starts is missing for about this long
MIN_TRAINING_WEEKS = 40
MIN_BASELINE_ORIGINS = 8
DELAY_PRIOR = 3.0  # a customer with few paid deals counts as this many deals at the overall average delay
CHANGEPOINT_PRIOR_SCALE = 0.05  # Prophet's default; only matters when growth is "linear"
GROWTH = "flat"  # a level with no trend: the simulated history has none, and Prophet's default trend only added noise
METHODS = ("naive_last", "naive_mean", "prophet", "pipeline_only", "mean_plus_pipeline", "prophet_plus_pipeline")


# ------------------------------------------------------------------- the ledger

def deal_amounts(deals: pd.DataFrame) -> pd.DataFrame:
    """Value of each deal, the advance paid up front, and the balance still to be paid."""
    revenue = deals["qty"] * deals["list_price"] * (1 - deals["discount_percent"] / 100)
    advance = revenue * deals["advance_percent"] / 100
    return pd.DataFrame({"revenue": revenue, "advance": advance, "balance": revenue - advance})


def first_monday(dates) -> pd.Timestamp:
    first = pd.to_datetime(pd.Series(dates)).min().normalize()
    return first - pd.Timedelta(days=first.weekday())


def known_at(deals: pd.DataFrame, origin: pd.Timestamp) -> pd.DataFrame:
    """What was known on the origin date: deals created earlier, with the payment delay hidden for any that were not
    yet paid. In the live app nothing needs hiding; this lets a simulated history be replayed honestly."""
    d = deals[pd.to_datetime(deals["created"]) < origin].copy()
    paid_on = pd.to_datetime(d["created"]) + pd.to_timedelta(d["payment_days"] + d["days_late"], unit="D")
    d.loc[(paid_on >= origin).to_numpy(), "days_late"] = np.nan
    return d


def payment_events(known: pd.DataFrame, origin: pd.Timestamp) -> pd.DataFrame:
    """Every payment received before the origin: the advance of each won deal, and the balance of each paid one."""
    won = known[known["status"] == "won"]
    created, amount = pd.to_datetime(won["created"]), deal_amounts(won)
    paid = won[won["days_late"].notna()]
    balance_date = pd.to_datetime(paid["created"]) + pd.to_timedelta(paid["payment_days"] + paid["days_late"], unit="D")
    events = pd.concat([pd.DataFrame({"date": created, "amount": amount["advance"]}),
                        pd.DataFrame({"date": balance_date, "amount": amount.loc[paid.index, "balance"]})])
    return events[(events["amount"] > 0) & (events["date"] < origin)]


def weekly_receipts(events: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
    """Money received in each whole week from start (a Monday) up to end, indexed by the Monday that starts the week."""
    n_weeks = int((end - start).days // 7)
    week = ((events["date"] - start).dt.days // 7)
    sums = events.groupby(week)["amount"].sum().reindex(range(n_weeks), fill_value=0.0)
    return pd.Series(sums.to_numpy(), index=pd.date_range(start, periods=n_weeks, freq="7D"))


# ----------------------------------------------------------- open deals ("pipeline")

def expected_delays(known: pd.DataFrame, customers: pd.DataFrame) -> tuple[pd.Series, float]:
    """Each customer's usual delay in days: their own average over paid deals, pulled toward the overall average when
    they have few. Returns the delays by customer and the overall average."""
    paid = known[(known["status"] == "won") & known["days_late"].notna()]
    overall = float(paid["days_late"].mean()) if len(paid) else 0.0
    stats = paid.groupby("customer_id")["days_late"].agg(["sum", "count"])
    delays = (stats["sum"] + DELAY_PRIOR * overall) / (stats["count"] + DELAY_PRIOR)
    return delays.reindex(customers["customer_id"]).fillna(overall), overall


def pipeline_forecast(known: pd.DataFrame, customers: pd.DataFrame, origin: pd.Timestamp,
                      weeks: int = WEEKS) -> np.ndarray:
    """Money expected in each of the next weeks from deals already won and not yet paid: each balance arrives on the
    due date plus the customer's usual delay (or in the first week if that date has already passed)."""
    delays, overall = expected_delays(known, customers)
    out = np.zeros(weeks)
    open_deals = known[(known["status"] == "won") & known["days_late"].isna()]
    if open_deals.empty:
        return out
    balance = deal_amounts(open_deals)["balance"]
    due = pd.to_datetime(open_deals["created"]) + pd.to_timedelta(open_deals["payment_days"], unit="D")
    wait = open_deals["customer_id"].map(delays).fillna(overall)
    expected = due + pd.to_timedelta(wait, unit="D")
    lead = np.maximum(0, np.floor((expected - origin).dt.total_seconds() / (7 * 86400)).astype(int))
    for k, amount in zip(lead, balance):
        if k < weeks:
            out[k] += amount
    return out


# ------------------------------------------------------------------ the forecaster

def prophet_forecast(history: pd.Series, weeks: int = WEEKS,
                     changepoint_prior_scale: float = CHANGEPOINT_PRIOR_SCALE, growth: str = GROWTH) -> np.ndarray:
    """Prophet's forecast of weekly receipts. No seasons are fitted: weekly data and under two years of it give too
    little to learn them from. Negative values are cut to zero."""
    from prophet import Prophet

    for name in ("cmdstanpy", "prophet", "prophet.plot"):  # one log line per fit is too much; set after the import
        logging.getLogger(name).disabled = True
    model = Prophet(growth=growth, yearly_seasonality=False, weekly_seasonality=False, daily_seasonality=False,
                    changepoint_prior_scale=changepoint_prior_scale)
    model.fit(pd.DataFrame({"ds": history.index, "y": history.to_numpy()}))
    future = model.make_future_dataframe(periods=weeks, freq="W-MON", include_history=False)
    return np.maximum(model.predict(future)["yhat"].to_numpy(), 0.0)


class CashflowForecaster:
    """Weekly cash forecast: Prophet's usual level, corrected by what the open deals promise this time.

    forecast = Prophet + (open deals now - what open deals usually promise at each week ahead), never below zero.
    """

    def __init__(self, changepoint_prior_scale: float = CHANGEPOINT_PRIOR_SCALE, cache: dict | None = None,
                 growth: str = GROWTH):
        self.changepoint_prior_scale = changepoint_prior_scale
        self.growth = growth
        self._cache = cache if cache is not None else {}  # pipeline forecasts made at past origins, reused across fits

    def _pipeline_at(self, deals, customers, origin) -> np.ndarray:
        if origin not in self._cache:
            self._cache[origin] = pipeline_forecast(known_at(deals, origin), customers, origin)
        return self._cache[origin]

    def fit(self, deals: pd.DataFrame, customers: pd.DataFrame, origin: pd.Timestamp) -> "CashflowForecaster":
        if deals.empty:
            raise ValueError("there are no deals yet, so there is no payment history")
        origin = pd.Timestamp(origin)
        self.origin = origin
        self.start = first_monday(deals["created"])
        known = known_at(deals, origin)
        history = weekly_receipts(payment_events(known, origin), self.start, origin).iloc[WARM_UP_WEEKS:]
        if len(history) < MIN_TRAINING_WEEKS:
            raise ValueError(f"need at least {MIN_TRAINING_WEEKS} weeks of payment history after the first {WARM_UP_WEEKS}, "
                             f"have {len(history)}")
        self.history = history
        self.prophet = prophet_forecast(history, WEEKS, self.changepoint_prior_scale, self.growth)
        self.open_now = pipeline_forecast(known, customers, origin)
        past = [self._pipeline_at(deals, customers, self.start + pd.Timedelta(weeks=w))
                for w in range(WARM_UP_WEEKS + 8, (origin - self.start).days // 7)]
        if len(past) < MIN_BASELINE_ORIGINS:
            raise ValueError("not enough earlier weeks to learn what the open deals usually promise")
        self.open_usual = np.mean(past, axis=0)
        self.adjusted = np.maximum(self.prophet + self.open_now - self.open_usual, 0.0)
        # The same correction on top of a plain average of the last 26 weeks: shows what Prophet itself adds.
        self.plain_mean = np.maximum(float(history.iloc[-26:].mean()) + self.open_now - self.open_usual, 0.0)
        return self

    def weekly(self) -> pd.DataFrame:
        weeks = pd.date_range(self.origin, periods=WEEKS, freq="7D")
        return pd.DataFrame({"prophet": self.prophet, "open_deals": self.open_now, "open_deals_usual": self.open_usual,
                             "forecast": self.adjusted}, index=weeks)

    def totals(self) -> dict:
        """Money expected over the next 30, 60 and 90 days."""
        return {name: float(self.adjusted[:n].sum()) for name, n in HORIZONS}


# --------------------------------------------------------------------- evaluation

def actual_totals(deals: pd.DataFrame, origin: pd.Timestamp) -> dict:
    """What really arrived in the 30, 60 and 90 days after the origin (needs the payment delays that came later)."""
    start = first_monday(deals["created"])
    horizon_end = pd.Timestamp(origin) + pd.Timedelta(weeks=WEEKS)
    week = int((pd.Timestamp(origin) - start).days // 7)
    receipts = weekly_receipts(payment_events(deals, horizon_end), start, horizon_end)
    return {name: float(receipts.iloc[week:week + n].sum()) for name, n in HORIZONS}


def _naive(history: pd.Series) -> dict:
    """The simple 'same as before' forecasts, as totals for each horizon."""
    return {"naive_last": {n: float(history.iloc[-w:].sum()) for n, w in HORIZONS},
            "naive_mean": {n: float(history.iloc[-26:].mean() * w) for n, w in HORIZONS}}


def compare_cashflow(history_seeds, n_deals: int = 500, n_customers: int = 50, step: int = 4,
                     changepoint_prior_scale: float = CHANGEPOINT_PRIOR_SCALE, growth: str = GROWTH) -> dict:
    """Forecast the next 30, 60 and 90 days from many past origins of simulated histories and compare with what happened.

    At each origin only what was known then is used. Errors are absolute percentage errors of the horizon total.
    Origins are every `step` weeks, from 40 weeks after the warm-up until the forecast still falls inside the weeks in
    which deals are being created (after that the simulated deal flow stops, which would distort the answer).
    """
    rows = []
    for seed in history_seeds:
        customers, _, deals = generate(seed=seed, n_customers=n_customers, n_deals=n_deals)
        start = first_monday(deals["created"])
        last_week = int((pd.to_datetime(deals["created"]).max() - start).days // 7)
        end = start + pd.Timedelta(weeks=last_week + 40)
        actual = weekly_receipts(payment_events(deals, end), start, end)
        cache, errors, share = {}, {m: {h: [] for h, _ in HORIZONS} for m in METHODS}, {h: [] for h, _ in HORIZONS}
        first_origin = WARM_UP_WEEKS + MIN_TRAINING_WEEKS
        for w in range(first_origin, last_week - WEEKS + 1, step):
            origin = start + pd.Timedelta(weeks=w)
            f = CashflowForecaster(changepoint_prior_scale, cache, growth).fit(deals, customers, origin)
            naive = _naive(f.history)
            known = known_at(deals, origin)
            open_ids = known[(known["status"] == "won") & known["days_late"].isna()].index
            open_pay = pd.to_datetime(deals.loc[open_ids, "created"]) + pd.to_timedelta(
                deals.loc[open_ids, "payment_days"] + deals.loc[open_ids, "days_late"], unit="D")
            open_bal = deal_amounts(deals.loc[open_ids])["balance"]
            for name, n in HORIZONS:
                truth = float(actual.iloc[w:w + n].sum())
                end_h = origin + pd.Timedelta(weeks=n)
                share[name].append(float(open_bal[(open_pay >= origin) & (open_pay < end_h)].sum()) / truth)
                forecasts = {"naive_last": naive["naive_last"][name], "naive_mean": naive["naive_mean"][name],
                             "prophet": float(f.prophet[:n].sum()), "pipeline_only": float(f.open_now[:n].sum()),
                             "mean_plus_pipeline": float(f.plain_mean[:n].sum()),
                             "prophet_plus_pipeline": float(f.adjusted[:n].sum())}
                for m, value in forecasts.items():
                    errors[m][name].append(abs(value - truth) / truth)
        rows.append({"seed": seed, "origins": len(errors["prophet"]["30 days"]),
                     "mape": {m: {h: float(np.mean(v)) for h, v in errors[m].items()} for m in METHODS},
                     "known_share": {h: float(np.mean(v)) for h, v in share.items()}})
    return {"rows": rows, "step": step, "changepoint_prior_scale": changepoint_prior_scale, "growth": growth}
