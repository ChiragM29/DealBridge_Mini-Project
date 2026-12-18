"""The seller's model advice, for the pages: B1 credit score, B2 price suggestion, B7 unusual-deal check, B3 cash forecast.

This is the glue between the database and the models. The models learn from the seller's own history, meaning the deals
that were made before the app existed. Deals negotiated in the app are left out of training: a deal that is still being
negotiated has no outcome, and a finished one is not yet a record of what a customer accepted.

Each selling company has its own: the models of one never learn from, or speak about, another company's deals. A company without enough
history of its own gets a plain note instead of advice.

The answers are advice. The rule checker still decides what is allowed, and nothing here changes what the agents may offer.
They come from the seller's private data (customer payment history, margins), so only seller-side pages may show them.
"""
from datetime import date

import pandas as pd

import db
from ml.anomaly import AnomalyDetector
from ml.cashflow import MIN_TRAINING_WEEKS, WARM_UP_WEEKS, WEEKS, CashflowForecaster, actual_totals, first_monday
from ml.credit import CUSTOMER_COLUMNS, CUSTOMER_LABELS, LATE_DAYS, CreditModel, customer_training_frame, describe, risk_band
from ml.pricing import WinModel, offer_features, win_training_frame
from rules import SellerPolicy, seller_policy
from tools import Offer, profit

MIN_PAID_DEALS = 30  # won deals with a recorded payment, for the credit model
MIN_DECIDED_DEALS = 50  # won and lost deals, for the price model
MIN_HISTORY = 50  # deals, for the unusual-deal detector
RANK = {"low": 0, "medium": 1, "high": 2}


class Insights:
    """Models trained once from a database file; answers about one customer, one offer or the cash outlook."""

    def __init__(self, db_path: str, seller_id: int | None = None):
        self.db_path, self.seller_id = db_path, seller_id  # seller_id: the selling company (None: the main one)
        customers, deals, negotiated = self._load()
        self.customers = customers
        history = deals[~deals["deal_id"].isin(negotiated)].reset_index(drop=True)
        self.history_size = len(history)
        self.notes = {}  # why a model is not available, in plain words

        X, y, _ = customer_training_frame(customers, history)
        if len(X) >= MIN_PAID_DEALS and y.nunique() == 2:
            self.credit = CreditModel(CUSTOMER_COLUMNS).fit(X, y)
        else:
            self.credit = None
            self.notes["credit"] = f"The credit model needs at least {MIN_PAID_DEALS} paid deals; there are {len(X)}."

        X, y, _ = win_training_frame(customers, history)
        if len(X) >= MIN_DECIDED_DEALS and y.nunique() == 2:
            self.win = WinModel().fit(X, y)
            self.win_range = {"discount_percent": float(X["discount_percent"].max()), "payment_days": float(X["payment_days"].max()),
                              "advance_percent": float(X["advance_percent"].max())}
        else:
            self.win = None
            self.notes["price"] = f"The price model needs at least {MIN_DECIDED_DEALS} won or lost deals; there are {len(X)}."

        if len(history) >= MIN_HISTORY:
            self.anomaly = AnomalyDetector().fit(history, customers)
        else:
            self.anomaly = None
            self.notes["unusual"] = f"The unusual-deal check needs at least {MIN_HISTORY} past deals; there are {len(history)}."

    def _load(self):
        con = db.connect(self.db_path)
        try:
            customers = pd.read_sql_query("SELECT * FROM customers", con)
            deals = pd.read_sql_query("SELECT * FROM deals WHERE seller_id IS ?", con, params=(self.seller_id,)).drop(columns="seller_id")
            negotiated = {r[0] for r in con.execute("SELECT deal_id FROM negotiations")}
        finally:
            con.close()
        return customers, deals, negotiated

    def _customer(self, customer_id: int) -> pd.DataFrame:
        row = self.customers[self.customers["customer_id"] == customer_id]
        if row.empty:
            raise KeyError(f"No customer {customer_id}")
        return row

    def deal_customer(self, deal_id: int) -> tuple[int, str]:
        """The customer of a deal and that customer's size (the negotiation itself does not store them)."""
        con = db.connect(self.db_path)
        try:
            row = con.execute("SELECT d.customer_id, c.size FROM deals d JOIN customers c ON c.customer_id = d.customer_id "
                              "WHERE d.deal_id = ?", (deal_id,)).fetchone()
        finally:
            con.close()
        if row is None:
            raise KeyError(f"No deal {deal_id}")
        return int(row["customer_id"]), row["size"]

    # ---- B1
    def credit_view(self, customer_id: int) -> dict | None:
        """Chance the customer pays more than LATE_DAYS late, in words, with the reasons, next to the risk on file."""
        if self.credit is None:
            return None
        row = self._customer(customer_id)
        p = float(self.credit.predict_proba(row)[0])
        band, file_risk = risk_band(p), row["risk_level"].iloc[0]
        difference = RANK[band] - RANK[file_risk]
        return {"p_late": p, "band": band, "file_risk": file_risk, "late_days": LATE_DAYS,
                "versus_file": "higher" if difference > 0 else "lower" if difference < 0 else "same",
                "reasons": [describe(r, CUSTOMER_LABELS) for r in self.credit.explain(row, 3)[0]]}

    # ---- B2
    def price_view(self, size: str, customer_risk: str, qty: int, list_price: float, unit_cost: float, current: Offer) -> dict | None:
        """The best discount on the usual terms, and what the model expects for the offer on the screen."""
        if self.win is None:
            return None
        rate = seller_policy().cost_of_capital_percent
        pick = self.win.recommend(qty, list_price, unit_cost, customer_risk, size)
        p_now = float(self.win.probabilities(offer_features([current], size))[0])
        profit_now = profit(current, unit_cost, rate)
        view = {"current": {"p_win": p_now, "profit": profit_now, "expected_profit": p_now * profit_now,
                            "in_range": (current.discount_percent <= self.win_range["discount_percent"]
                                         and current.payment_days <= self.win_range["payment_days"]
                                         and current.advance_percent <= self.win_range["advance_percent"])},
                "suggestion": None}
        if pick is not None:
            o = pick.offer
            view["suggestion"] = {"discount": o.discount_percent, "advance": o.advance_percent, "days": o.payment_days,
                                  "p_win": pick.p_win, "profit": pick.profit, "expected_profit": pick.expected_profit}
        return view

    # ---- B7
    def offer_check(self, customer_id: int, qty: int, list_price: float, unit_cost: float, offer: Offer) -> dict | None:
        """Is this offer unusual compared with the seller's past deals, and if so why?"""
        if self.anomaly is None:
            return None
        row = pd.DataFrame([{"customer_id": customer_id, "qty": qty, "list_price": list_price, "unit_cost": unit_cost,
                             "discount_percent": offer.discount_percent, "advance_percent": offer.advance_percent,
                             "payment_days": offer.payment_days, "freebies_cost": offer.freebies_cost}])
        s = self.anomaly.score(row, self.customers).iloc[0]
        return {"flagged": bool(s["flagged"]), "why": s["why"], "unusualness": float(s["unusualness"])}

    def unusual_deals(self, top: int = 10) -> pd.DataFrame | None:
        """The strangest deals on the books: past deals, and deals the app has won (read from the database now)."""
        if self.anomaly is None:
            return None
        customers, deals, negotiated = self._load()
        keep = ~deals["deal_id"].isin(negotiated) | (deals["status"] == "won")  # a lost deal made in the app has no final terms
        deals = deals[keep].reset_index(drop=True)
        scores = self.anomaly.score(deals, customers)
        names = customers.set_index("customer_id")["name"]
        found = pd.DataFrame({"Deal": deals["deal_id"], "Customer": deals["customer_id"].map(names), "Created": deals["created"],
                              "Unusualness": scores["unusualness"].round(2), "Why": scores["why"]})[scores["flagged"].to_numpy()]
        return found.sort_values("Unusualness", ascending=False).head(top).reset_index(drop=True)

    # ---- B3
    def cash_forecast(self, as_of: date | None = None) -> dict:
        """Money expected in the next 30, 60 and 90 days, made on the first Monday on or after as_of.

        A forecast made from today (or later) starts on the next Monday after today, so that every deal made up to now,
        today's included, is known. When a forecast lies wholly in the past, what really arrived is included for comparison.
        """
        as_of = as_of or date.today()
        customers, deals, negotiated = self._load()
        monday = pd.Timestamp(as_of) + pd.Timedelta(days=(-pd.Timestamp(as_of).weekday()) % 7)
        made_today = as_of >= date.today()
        origin = monday + pd.Timedelta(days=7) if made_today and monday <= pd.Timestamp(date.today()) else monday
        past = deals[~deals["deal_id"].isin(negotiated)]
        out = {"ok": False, "origin": origin, "made_today": made_today, "history_ends": pd.to_datetime(past["created"]).max().date() if len(past) else None}
        try:
            f = CashflowForecaster().fit(deals, customers, origin)
        except ValueError as err:
            out["reason"] = str(err)
            return out
        out.update(ok=True, totals=f.totals(), weekly=f.weekly(), open_deals=float(f.open_now.sum()))
        if origin + pd.Timedelta(weeks=WEEKS) <= pd.Timestamp(date.today()):
            out["actual"] = actual_totals(deals, origin)
        return out

    def default_forecast_date(self) -> date:
        """Today when the history is up to date. When the history of deals ended long ago (as the sample data does), the
        latest date whose next 90 days the history still covers, so the forecast can be checked against what arrived."""
        _, deals, negotiated = self._load()
        past = deals[~deals["deal_id"].isin(negotiated)]
        if past.empty:
            return date.today()
        ends = pd.to_datetime(past["created"]).max()
        if (pd.Timestamp(date.today()) - ends).days <= 60:
            return date.today()
        start = first_monday(deals["created"])
        last_week = int((ends - start).days // 7)
        return max((start + pd.Timedelta(weeks=last_week - WEEKS)).date(), self.earliest_forecast_date())

    def earliest_forecast_date(self) -> date | None:
        """The first date from which there is enough payment history to forecast (None when there are no deals)."""
        _, deals, _ = self._load()
        if deals.empty:
            return None
        return (first_monday(deals["created"]) + pd.Timedelta(weeks=WARM_UP_WEEKS + MIN_TRAINING_WEEKS)).date()
