"""C11: smart payment reminders until the money arrives, and the clock the demo can move forward.

A won deal whose payment has not been recorded is a pending payment (the same definition as the dashboard: its due date is the day it was created plus
its payment days, and the advance counts as already received). Each pending payment gets reminders that grow firmer as the date passes:

    upcoming     3 days before the due date
    due          on the due date
    overdue_3    3 days late
    overdue_7    7 days late (high-risk customers: ask the Sales Manager before giving more credit)
    overdue_14   14 days late (escalate to the Sales Manager)

One reminder is open per deal at a time: a firmer one replaces the one before it, so a clock that jumps 20 days creates one reminder, not four.
When the payment is recorded (record_payment), every open reminder of that deal is closed and no new one is made.

The demo cannot wait 45 days for a payment to fall due, so the clock the reminders and the morning digest use can be moved forward (move_clock). It is stored
in the database (the `settings` table) and only these two features read it; every other page uses the real date.
"""
from datetime import date, timedelta

import auth
import dashboard

SCHEDULE = (("upcoming", -3), ("due", 0), ("overdue_3", 3), ("overdue_7", 7), ("overdue_14", 14))  # days from the due date
OFFSET_KEY = "clock_offset_days"
MAX_MOVE_DAYS = 366


# ------------------------------------------------------------------------------------------------- the clock

def clock_offset(con) -> int:
    row = con.execute("SELECT value FROM settings WHERE key = ?", (OFFSET_KEY,)).fetchone()
    return int(row[0]) if row else 0


def today(con) -> date:
    """The date these features work with: the real date plus however far the demo clock has been moved."""
    return date.today() + timedelta(days=clock_offset(con))


def move_clock(con, days: int) -> date:
    if not isinstance(days, int) or isinstance(days, bool) or not 0 < days <= MAX_MOVE_DAYS:
        raise ValueError(f"days must be a whole number from 1 to {MAX_MOVE_DAYS}")
    con.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (OFFSET_KEY, str(clock_offset(con) + days)))
    con.commit()
    return today(con)


def reset_clock(con) -> date:
    con.execute("DELETE FROM settings WHERE key = ?", (OFFSET_KEY,))
    con.commit()
    return today(con)


# ------------------------------------------------------------------------------------------------ the messages

def message(kind: str, deal_id: int, customer: str, risk: str, balance: float, due: date) -> str:
    amount = f"{dashboard.money(balance)} from {customer} (deal {deal_id})"
    if kind == "upcoming":
        return f"Payment of {amount} falls due on {due:%d %b %Y}, in 3 days."
    if kind == "due":
        return f"Payment of {amount} is due today ({due:%d %b %Y})."
    if kind == "overdue_3":
        return f"Payment of {amount} is 3 days overdue (due {due:%d %b %Y}). Send a friendly reminder."
    if kind == "overdue_7":
        extra = " The customer is high risk: ask the Sales Manager before giving more credit." if risk == "high" else ""
        return f"Payment of {amount} is 7 days overdue (due {due:%d %b %Y}). Call the customer.{extra}"
    if kind == "overdue_14":
        return f"Payment of {amount} is 14 days overdue (due {due:%d %b %Y}). Escalate to the Sales Manager."
    raise ValueError(f"unknown reminder kind {kind!r}")


# -------------------------------------------------------------------------------------------- making reminders

def pending(con, as_of: date | None = None, seller_id=None):
    """One selling company's (None: the main one's) won deals still waiting for their balance, with the customer's risk level (a DataFrame, most overdue first)."""
    as_of = as_of or today(con)
    p = dashboard._pending(dashboard._deals(con, seller_id), as_of)
    risk = {r["customer"]: r["risk_level"] for r in con.execute("SELECT name AS customer, risk_level FROM customers")}
    p["risk"] = p["customer"].map(risk)
    return p.sort_values(["due", "deal_id"]).reset_index(drop=True)


def sync(con, as_of: date | None = None) -> list[dict]:
    """Make the reminders that are due by as_of and close those of deals that are no longer pending. Returns the new ones.

    Safe to run as often as you like: a reminder is made once, and a firmer one only replaces an earlier one when its day has come."""
    as_of = as_of or today(con)
    p = pending(con, as_of, dashboard.ALL)  # made for every selling company; each one is shown only its own (open_reminders)
    created = []
    for row in p.itertuples():
        due = row.due.date()
        reached = [(kind, due + timedelta(days=offset)) for kind, offset in SCHEDULE if due + timedelta(days=offset) <= as_of]
        if not reached:
            continue
        kind, when = reached[-1]  # the firmest reminder whose day has come
        if con.execute("SELECT 1 FROM reminders WHERE deal_id = ? AND kind = ?", (row.deal_id, kind)).fetchone():
            continue
        text = message(kind, row.deal_id, row.customer, row.risk, row.balance, due)
        con.execute("UPDATE reminders SET done = 1 WHERE deal_id = ? AND done = 0", (row.deal_id,))  # the firmer one replaces the older
        cur = con.execute("INSERT INTO reminders (deal_id, kind, message, due_at, done) VALUES (?, ?, ?, ?, 0)",
                          (row.deal_id, kind, text, when.isoformat()))
        created.append({"reminder_id": cur.lastrowid, "deal_id": int(row.deal_id), "kind": kind, "message": text, "due_at": when.isoformat()})
    still = [int(x) for x in p["deal_id"]]
    marks = ",".join("?" * len(still))
    con.execute(f"UPDATE reminders SET done = 1 WHERE done = 0" + (f" AND deal_id NOT IN ({marks})" if still else ""), still)  # stop when the deal closes
    con.commit()
    return created


def open_reminders(con, as_of: date | None = None, seller_id: int | None = None) -> list[dict]:
    """One selling company's (None: the main one's) reminders that are open and whose day has come, most overdue first."""
    as_of = as_of or today(con)
    rows = con.execute("SELECT r.reminder_id, r.deal_id, r.kind, r.message, r.due_at, c.name AS customer "
                       "FROM reminders r JOIN deals d ON d.deal_id = r.deal_id JOIN customers c ON c.customer_id = d.customer_id "
                       "WHERE r.done = 0 AND r.due_at <= ? AND d.seller_id IS ? ORDER BY r.due_at, r.reminder_id",
                       (as_of.isoformat(), seller_id)).fetchall()
    return [dict(r) for r in rows]


# ----------------------------------------------------------------------------------------------- the payment

def record_payment(con, deal_id: int, role: str, paid_on: date | None = None) -> float:
    """Record that the balance of a won deal has arrived. Returns how many days late it was (0 when on time or early).

    Only the seller side receives payments, so only its roles may record one. The deal's days_late is what the credit model and the
    dashboard learn from, so a recorded payment also becomes part of the customer's history."""
    if role not in auth.ROLES or auth.ROLE_SIDE[role] != "seller":
        raise PermissionError(f"A {auth.ROLE_LABEL.get(role, role)} may not record a payment.")
    row = con.execute("SELECT created, payment_days, status, days_late FROM deals WHERE deal_id = ?", (deal_id,)).fetchone()
    if row is None:
        raise KeyError(f"No deal {deal_id}")
    if row["status"] != "won" or row["days_late"] is not None:
        raise ValueError(f"Deal {deal_id} is not waiting for a payment.")
    due = date.fromisoformat(row["created"]) + timedelta(days=int(row["payment_days"]))
    late = float(max(0, ((paid_on or today(con)) - due).days))
    con.execute("UPDATE deals SET days_late = ? WHERE deal_id = ?", (late, deal_id))
    con.execute("UPDATE reminders SET done = 1 WHERE deal_id = ?", (deal_id,))
    con.commit()
    return late
