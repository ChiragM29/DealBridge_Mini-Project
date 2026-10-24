from datetime import date

import pandas as pd
import pytest

import dashboard
import db

# Eight deals, worked out by hand. (qty, list price, discount %, advance %, days to pay) -> value and balance:
#   1 won  Jan 10  10 x 1,000, 10% off, 20% advance, 30 days   value 9,000   balance 7,200   margin 10   paid, 5 days late
#   2 won  Jan 20   5 x 2,000, 0% off,   0% advance, 30 days   value 10,000  balance 10,000  margin 20   paid, 15 days late
#   3 won  Feb 05   2 x 5,000, 20% off, 50% advance, 45 days   value 8,000   balance 4,000   no margin   NOT paid, due 22 Mar
#   4 won  Feb 10   1 x 6,000, 0% off,   0% advance, 10 days   value 6,000   balance 6,000   margin 12   NOT paid, due 20 Feb
#   5 lost Jan 25   6 lost Feb 15   7 negotiating Mar 01   8 open Mar 02
ROWS = [
    (1, 1, "2025-01-10", 10, 1000, 10, 20, 30, 10.0, "won", 5.0),
    (2, 1, "2025-01-20", 5, 2000, 0, 0, 30, 20.0, "won", 15.0),
    (1, 2, "2025-02-05", 2, 5000, 20, 50, 45, None, "won", None),
    (2, 2, "2025-02-10", 1, 6000, 0, 0, 10, 12.0, "won", None),
    (1, 1, "2025-01-25", 3, 1000, 5, 0, 30, 8.0, "lost", None),
    (2, 2, "2025-02-15", 4, 6000, 5, 0, 30, 9.0, "lost", None),
    (1, 1, "2025-03-01", 1, 1000, 0, 0, 30, None, "negotiating", None),
    (2, 2, "2025-03-02", 1, 6000, 0, 0, 30, None, "open", None),
]


def make_db(rows=ROWS):
    con = db.init_db(":memory:")
    con.executemany("INSERT INTO customers (customer_id, name, risk_level) VALUES (?, ?, 'low')", [(1, "Alpha Traders"), (2, "Beta Stores")])
    con.executemany("INSERT INTO products (product_id, name, unit_cost, list_price) VALUES (?, ?, 500, 1000)", [(1, "Laptop"), (2, "Server")])
    con.executemany("INSERT INTO deals (customer_id, product_id, created, qty, list_price, unit_cost, discount_percent, "
                    "advance_percent, payment_days, margin_percent, status, days_late) VALUES (?, ?, ?, ?, ?, 500, ?, ?, ?, ?, ?, ?)", rows)
    con.commit()
    return con


def test_money_is_written_in_lakh_and_crore():
    assert dashboard.money(0) == "Rs 0"
    assert dashboard.money(99_999) == "Rs 99,999"
    assert dashboard.money(100_000) == "Rs 1.00 L"
    assert dashboard.money(552_000) == "Rs 5.52 L"
    assert dashboard.money(9_999_000) == "Rs 99.99 L"
    assert dashboard.money(9_999_999) == "Rs 1.00 Cr"  # not "100.00 L"
    assert dashboard.money(388_896_220) == "Rs 38.89 Cr"


def test_the_headline_numbers_match_the_hand_calculation():
    k = dashboard.kpis(make_db(), date(2025, 3, 1))
    assert (k["won"], k["lost"], k["in_progress"]) == (4, 2, 2)
    assert k["win_rate"] == pytest.approx(4 / 6)
    assert k["avg_margin"] == pytest.approx(14.0)  # (10 + 20 + 12) / 3: the won deal with no margin recorded is left out
    assert k["revenue_won"] == pytest.approx(33_000)
    assert (k["pending_count"], k["pending_amount"]) == (2, pytest.approx(10_000))  # 4,000 + 6,000
    assert (k["overdue_count"], k["overdue_amount"]) == (1, pytest.approx(6_000))  # only deal 4 (due 20 February)
    assert k["avg_days_late"] == pytest.approx(10.0)  # (5 + 15) / 2


def test_overdue_depends_on_the_as_of_date():
    con = make_db()
    assert dashboard.kpis(con, date(2025, 2, 20))["overdue_count"] == 0  # due today is not yet overdue
    assert dashboard.kpis(con, date(2025, 2, 21))["overdue_count"] == 1
    late = dashboard.kpis(con, date(2025, 4, 1))
    assert (late["overdue_count"], late["overdue_amount"]) == (2, pytest.approx(10_000))
    assert dashboard.kpis(con)["overdue_count"] == 2  # with no date given, today's date is used (well after both due dates)


def test_the_pending_table_lists_the_most_overdue_first():
    t = dashboard.pending_payments(make_db(), date(2025, 3, 1))
    assert list(t.columns) == ["Deal", "Customer", "Product", "Balance (Rs)", "Due date", "Days overdue"]
    assert t["Deal"].tolist() == [4, 3]
    assert t["Balance (Rs)"].tolist() == [6000, 4000]
    assert t["Due date"].tolist() == [date(2025, 2, 20), date(2025, 3, 22)]
    assert t["Days overdue"].tolist() == [9, 0]
    assert t["Customer"].tolist() == ["Beta Stores", "Alpha Traders"]


def test_monthly_outcomes_count_only_finished_deals_by_the_month_created():
    m = dashboard.monthly_outcomes(make_db())
    assert list(m.columns) == ["won", "lost"] and m.index.name == "month"
    assert m.to_dict("index") == {"2025-01": {"won": 2, "lost": 1}, "2025-02": {"won": 2, "lost": 1}}  # March has none finished


def test_an_empty_database_gives_zeros_and_empty_tables():
    con = make_db([])
    k = dashboard.kpis(con, date(2025, 3, 1))
    assert (k["won"], k["lost"], k["in_progress"], k["pending_count"], k["pending_amount"], k["revenue_won"]) == (0, 0, 0, 0, 0, 0)
    assert k["win_rate"] is None and k["avg_margin"] is None and k["avg_days_late"] is None
    assert dashboard.monthly_outcomes(con).empty and dashboard.pending_payments(con).empty


def test_only_lost_deals_still_give_both_columns():
    con = make_db([(1, 1, "2025-01-25", 3, 1000, 5, 0, 30, 8.0, "lost", None)])
    m = dashboard.monthly_outcomes(con)
    assert m.to_dict("index") == {"2025-01": {"won": 0, "lost": 1}}
    assert dashboard.kpis(con)["win_rate"] == 0.0


def test_the_numbers_match_plain_sql_on_the_seed_data():
    con = db.init_db(":memory:")
    db.load_seed(con, "data")
    k = dashboard.kpis(con, date(2026, 10, 24))
    one = lambda sql: con.execute(sql).fetchone()[0]
    assert k["won"] == one("SELECT COUNT(*) FROM deals WHERE status = 'won'") == 329
    assert k["lost"] == one("SELECT COUNT(*) FROM deals WHERE status = 'lost'") == 171
    assert k["avg_margin"] == pytest.approx(one("SELECT AVG(margin_percent) FROM deals WHERE status = 'won'"))
    assert k["revenue_won"] == pytest.approx(one("SELECT SUM(qty * list_price * (1 - discount_percent / 100.0)) FROM deals WHERE status = 'won'"))
    assert k["avg_days_late"] == pytest.approx(one("SELECT AVG(days_late) FROM deals WHERE status = 'won'"))
    assert k["pending_count"] == one("SELECT COUNT(*) FROM deals WHERE status = 'won' AND days_late IS NULL") == 0  # every past deal is paid
    m = dashboard.monthly_outcomes(con)
    assert int(m["won"].sum()) == 329 and int(m["lost"].sum()) == 171 and m.index.is_monotonic_increasing
    assert isinstance(pd.DataFrame(m).index[0], str)
