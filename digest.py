"""A2: the morning digest. What needs this person today, read from the database, so the page and the phone always match it.

  actions     negotiations where it is this person's own move (a seat they play themselves; an AI seat needs nobody)
  approvals   offers and deals waiting for this person as the Sales Manager or the Finance Head
  payments    seller side only: payments overdue and payments falling due within 7 days (the same definition as the dashboard)
  reminders   seller side only: the payment reminders that are open and due (reminders.py)

The buyer side sees no payments: the deals table is the seller's record, with its margins and its receivables.
Every number comes from the database now; nothing is kept between calls.
"""
from datetime import date

import auth
import company
import dashboard
import db
import reminders
from session import ACCEPT_ROLES, NEGOTIATING_ROLE, Store, waiting_for

SOON_DAYS = 7


def build(db_path: str, role: str, as_of: date | None = None, company_id: int | None = None, seller_id: int | None = None) -> dict:
    """What this role has to do today. company_id: a buying company sees only its own deals; seller_id: and so does a selling company
    (None: the main one)."""
    if role not in auth.ROLES:
        raise ValueError(f"unknown role {role!r}")
    side = auth.ROLE_SIDE[role]
    store, con = Store(db_path), db.connect(db_path)
    try:
        as_of = as_of or reminders.today(con)
        actions, approvals = [], []
        owners = {r[0]: (r[1], r[2]) for r in con.execute("SELECT deal_id, customer_id, seller_id FROM deals")}
        sellers = {None: company.SELLER["short"], **{r[0]: r[1] for r in con.execute("SELECT seller_id, short FROM sellers")}}
        for deal_id in store.list_ids():
            buyer, seller = owners.get(deal_id, (None, None))
            if (side == "buyer" and company_id is not None and buyer != company_id) or (side == "seller" and seller != seller_id):
                continue
            s = store.load(deal_id)
            who = waiting_for(s)
            if not who:
                continue
            sc = s.scenario
            line = {"deal_id": deal_id, "customer": sc.customer_name, "product": sc.product_name, "qty": sc.qty,
                    "seller": sellers.get(seller, "")}
            if who[0] == "accept" and who[1] == side and role in ACCEPT_ROLES[side]:
                actions.append({**line, "what": "A purchase request to accept." if side == "seller" else "The seller accepted: confirm the request."})
            elif who[0] == "human" and who[1] == side and NEGOTIATING_ROLE[side] == role:
                actions.append({**line, "what": f"Your move: round {s.round} of {s.max_rounds}."})
            elif who[0] == "manager" and who[1] == side and auth.MANAGER_FOR_SIDE[side] == role:
                what = "A borderline offer in a live negotiation needs your decision." if s.pending else "An agreed deal needs your approval."
                approvals.append({**line, "what": what})
        out = {"role": role, "as_of": as_of.isoformat(), "actions": actions, "approvals": approvals,
               "payments": {"overdue": [], "due_soon": []}, "reminders": []}
        if side == "seller":
            p = dashboard.pending_payments(con, as_of, seller_id)
            for r in p.itertuples(index=False):
                item = {"deal_id": int(r[0]), "customer": r[1], "product": r[2], "balance": float(r[3]), "due": r[4].isoformat(), "days_overdue": int(r[5])}
                days_to_due = (r[4] - as_of).days
                if item["days_overdue"] > 0:
                    out["payments"]["overdue"].append(item)
                elif days_to_due <= SOON_DAYS:
                    out["payments"]["due_soon"].append({**item, "days_to_due": days_to_due})
            out["reminders"] = reminders.open_reminders(con, as_of, seller_id)
        return out
    finally:
        con.close()


def to_text(d: dict, name: str = "") -> str:
    """The digest as plain text for the phone (and the page's copy of it)."""
    day = date.fromisoformat(d["as_of"])
    lines = [f"Good morning{', ' + name if name else ''}. Today is {day:%d %b %Y}."]
    empty = True
    if d["actions"]:
        empty = False
        lines.append(f"\nYour move ({len(d['actions'])}):")
        lines += [f"- Deal {a['deal_id']}: {a['qty']} x {a['product']} for {a['customer']}. {a['what']}" for a in d["actions"]]
    if d["approvals"]:
        empty = False
        lines.append(f"\nWaiting for your approval ({len(d['approvals'])}):")
        lines += [f"- Deal {a['deal_id']}: {a['qty']} x {a['product']} for {a['customer']}. {a['what']}" for a in d["approvals"]]
    over, soon = d["payments"]["overdue"], d["payments"]["due_soon"]
    if over:
        empty = False
        lines.append(f"\nPayments overdue ({len(over)}, {dashboard.money(sum(x['balance'] for x in over))}):")
        lines += [f"- Deal {x['deal_id']}: {x['customer']}, {dashboard.money(x['balance'])}, {x['days_overdue']} days overdue." for x in over]
    if soon:
        empty = False
        lines.append(f"\nPayments due within {SOON_DAYS} days ({len(soon)}, {dashboard.money(sum(x['balance'] for x in soon))}):")
        lines += [f"- Deal {x['deal_id']}: {x['customer']}, {dashboard.money(x['balance'])}, due {date.fromisoformat(x['due']):%d %b}"
                  f"{' (today)' if x['days_to_due'] == 0 else ''}." for x in soon]
    if d["reminders"]:
        empty = False
        lines.append(f"\nReminders ({len(d['reminders'])}):")
        lines += [f"- {r['message']}" for r in d["reminders"]]
    if empty:
        lines.append("\nNothing needs you right now.")
    return "\n".join(lines)
