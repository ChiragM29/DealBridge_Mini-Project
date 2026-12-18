"""A3: the customer card and price memory. What the seller's own records say about one customer, read from the database.

  the customer      size, sector, city, years in business, risk level on file
  the history       deals won and lost, win rate, average discount and payment period of the won deals, average delay in paying, value won
  price memory      the earlier won deals for the same product: when, how many, at what discount and net unit price
  money owed        won deals whose payment has not been recorded yet

Deals still being negotiated have no outcome yet and are left out of the averages. This is the seller's private history (it includes
the discounts it gave), so only seller-side pages show it, and each selling company sees only its own deals with the customer.
"""
REVENUE = "qty * list_price * (1 - discount_percent / 100.0)"


def _one(con, sql: str, args=()) -> dict:
    row = con.execute(sql, args).fetchone()
    return dict(row) if row else {}


def card(con, customer_id: int, product_id: int | None = None, recent: int = 5, seller_id: int | None = None) -> dict:
    """Everything the card shows, from one selling company's deals (None: the main one's). Averages are None when there is nothing to average."""
    customer = _one(con, "SELECT customer_id, name, sector, size, city, years_in_business, risk_level, avg_delay_days FROM customers WHERE customer_id = ?",
                    (customer_id,))
    if not customer:
        raise KeyError(f"No customer {customer_id}")
    stats = _one(con, f"""SELECT SUM(status = 'won') AS won, SUM(status = 'lost') AS lost,
                                 AVG(CASE WHEN status = 'won' THEN discount_percent END) AS avg_discount,
                                 AVG(CASE WHEN status = 'won' THEN payment_days END) AS avg_payment_days,
                                 AVG(CASE WHEN status = 'won' AND days_late IS NOT NULL THEN days_late END) AS avg_days_late,
                                 SUM(CASE WHEN status = 'won' THEN {REVENUE} ELSE 0 END) AS value_won,
                                 MAX(CASE WHEN status IN ('won', 'lost') THEN created END) AS last_deal
                          FROM deals WHERE customer_id = ? AND seller_id IS ?""", (customer_id, seller_id))
    won, lost = int(stats["won"] or 0), int(stats["lost"] or 0)
    out = {
        "customer": customer,
        "won": won, "lost": lost, "win_rate": won / (won + lost) if won + lost else None,
        "avg_discount": stats["avg_discount"], "avg_payment_days": stats["avg_payment_days"], "avg_days_late": stats["avg_days_late"],
        "value_won": float(stats["value_won"] or 0.0), "last_deal": stats["last_deal"],
        "unpaid": [dict(r) for r in con.execute(
            f"SELECT deal_id, created, payment_days, {REVENUE} * (1 - advance_percent / 100.0) AS balance FROM deals "
            "WHERE customer_id = ? AND seller_id IS ? AND status = 'won' AND days_late IS NULL ORDER BY created", (customer_id, seller_id))],
        "product": None, "price_memory": [], "product_avg_discount": None,
    }
    if product_id is not None:
        out["product"] = _one(con, "SELECT product_id, name, list_price FROM products WHERE product_id = ?", (product_id,))
        rows = con.execute(f"SELECT deal_id, created, qty, discount_percent, payment_days, list_price * (1 - discount_percent / 100.0) AS net_unit_price "
                           "FROM deals WHERE customer_id = ? AND product_id = ? AND seller_id IS ? AND status = 'won' ORDER BY created DESC, deal_id DESC",
                           (customer_id, product_id, seller_id)).fetchall()
        out["price_memory"] = [dict(r) for r in rows[:recent]]
        out["product_avg_discount"] = sum(r["discount_percent"] for r in rows) / len(rows) if rows else None
    return out


def summary(c: dict) -> str:
    """One line for a phone or a caption."""
    name = c["customer"]["name"]
    if not c["won"] and not c["lost"]:
        return f"{name}: no finished deals yet (risk {c['customer']['risk_level']} on file)."
    parts = [f"{name}: won {c['won']} of {c['won'] + c['lost']} deals"]
    if c["avg_discount"] is not None:
        parts.append(f"usual discount {c['avg_discount']:.1f}%")
    if c["avg_days_late"] is not None:
        parts.append(f"pays {c['avg_days_late']:.0f} days late on average")
    return ", ".join(parts) + f"; risk {c['customer']['risk_level']} on file."
