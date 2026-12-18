"""C10: the seller's dashboard numbers, read straight from the deals table so they always match the database.

How the words are defined:
  won / lost      a deal that ended with an agreed (and approved) offer, or without one
  in progress     a deal still open or being negotiated
  average margin  the mean real margin of the won deals (the margin stored when the deal was agreed)
  value won       what the won deals are worth after discount (quantity x list price x (1 - discount))
  pending         a won deal with no payment delay recorded yet, so the money has not arrived. The advance is counted as
                  already received, so only the balance (value x (1 - advance)) is pending
  overdue         pending, and its due date (created + payment days) is before the "as of" date

With several selling companies each one sees only its own deals: seller_id is its row in the sellers table, None the main one.
This is the seller's own history, with its margins, so the page is for the Sales Manager only (see auth.ROLE_PAGES).
"""
from datetime import date

import pandas as pd

REVENUE = "d.qty * d.list_price * (1 - d.discount_percent / 100.0)"


def money(amount: float) -> str:
    """Rupees the way Indian businesses read them: lakh (1,00,000) and crore (1,00,00,000), so big numbers fit on a card."""
    if abs(amount) >= 9_999_500:
        return f"Rs {amount / 10_000_000:.2f} Cr"
    if abs(amount) >= 100_000:
        return f"Rs {amount / 100_000:.2f} L"
    return f"Rs {amount:,.0f}"


ALL = "all"  # every selling company's deals (only for making the payment reminders)


def _deals(con, seller_id=None) -> pd.DataFrame:
    where, args = ("", ()) if seller_id == ALL else ("WHERE d.seller_id IS ? ", (seller_id,))
    return pd.read_sql_query(
        f"SELECT d.deal_id, c.name AS customer, p.name AS product, d.created, d.payment_days, d.advance_percent, "
        f"d.margin_percent, d.status, d.days_late, {REVENUE} AS revenue "
        "FROM deals d JOIN customers c ON c.customer_id = d.customer_id JOIN products p ON p.product_id = d.product_id "
        f"{where}ORDER BY d.deal_id", con, params=args)


def _pending(deals: pd.DataFrame, as_of: date) -> pd.DataFrame:
    """Won deals whose payment has not been recorded, with the balance still to come and how late it is."""
    p = deals[(deals["status"] == "won") & deals["days_late"].isna()].copy()
    p["balance"] = p["revenue"] * (1 - p["advance_percent"] / 100)
    p["due"] = pd.to_datetime(p["created"]) + pd.to_timedelta(p["payment_days"], unit="D")
    p["days_overdue"] = (pd.Timestamp(as_of) - p["due"]).dt.days.clip(lower=0)
    return p


def kpis(con, as_of: date | None = None, seller_id=None) -> dict:
    """The headline numbers. Rates and averages are None when there is nothing to average."""
    as_of = as_of or date.today()
    d = _deals(con, seller_id)
    won, lost = d[d["status"] == "won"], d[d["status"] == "lost"]
    pending = _pending(d, as_of)
    overdue = pending[pending["days_overdue"] > 0]
    decided = len(won) + len(lost)
    return {
        "won": len(won),
        "lost": len(lost),
        "in_progress": int(d["status"].isin(["open", "negotiating"]).sum()),
        "win_rate": len(won) / decided if decided else None,
        "avg_margin": float(won["margin_percent"].mean()) if won["margin_percent"].notna().any() else None,
        "revenue_won": float(won["revenue"].sum()),
        "pending_count": len(pending),
        "pending_amount": float(pending["balance"].sum()),
        "overdue_count": len(overdue),
        "overdue_amount": float(overdue["balance"].sum()),
        "avg_days_late": float(won["days_late"].mean()) if won["days_late"].notna().any() else None,
    }


def monthly_outcomes(con, seller_id=None) -> pd.DataFrame:
    """Deals won and lost in each month (by the month the deal was created), oldest first."""
    d = _deals(con, seller_id)
    d = d[d["status"].isin(["won", "lost"])]
    counts = d.groupby([d["created"].str[:7], "status"]).size().unstack(fill_value=0)
    counts = counts.reindex(columns=["won", "lost"], fill_value=0)
    counts.index.name = "month"
    return counts.sort_index()


def pending_payments(con, as_of: date | None = None, seller_id=None) -> pd.DataFrame:
    """Won deals still waiting for their balance, the most overdue first."""
    p = _pending(_deals(con, seller_id), as_of or date.today()).sort_values(["due", "deal_id"])
    return pd.DataFrame({"Deal": p["deal_id"], "Customer": p["customer"], "Product": p["product"],
                         "Balance (Rs)": p["balance"].round(0), "Due date": p["due"].dt.date,
                         "Days overdue": p["days_overdue"]}).reset_index(drop=True)
