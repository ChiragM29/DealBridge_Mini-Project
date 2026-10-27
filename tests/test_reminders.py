"""C11: payment reminders that grow firmer until the payment is recorded, and the demo clock."""
from datetime import date, timedelta

import pytest

import dashboard
import db
import reminders
from tests.test_app import web  # noqa: F401  (a database with the seed data and the four demo users)

HIGH_RISK = 1  # Vijaya Distributors in the seed data
LOW_RISK = 2  # Karnataka Agencies


@pytest.fixture
def con(web):
    c = db.connect(web[0])
    yield c
    c.close()


def won_deal(con, customer_id=LOW_RISK, created="2026-10-01", payment_days=30, advance=10.0, qty=10, discount=5.0, status="won", days_late=None) -> int:
    cur = con.execute("INSERT INTO deals (customer_id, product_id, created, qty, list_price, unit_cost, discount_percent, advance_percent, payment_days, "
                      "freebies_cost, margin_percent, status, days_late) VALUES (?, 1, ?, ?, 60000, 47000, ?, ?, ?, 0, 15, ?, ?)",
                      (customer_id, created, qty, discount, advance, payment_days, status, days_late))
    con.commit()
    return cur.lastrowid


def kinds(con, deal_id, only_open=True):
    sql = "SELECT kind FROM reminders WHERE deal_id = ?" + (" AND done = 0" if only_open else "") + " ORDER BY reminder_id"
    return [r[0] for r in con.execute(sql, (deal_id,))]


D = date(2026, 10, 31)  # a deal created on 1 Oct 2026 with 30 days to pay falls due on 31 Oct


def test_nothing_is_sent_before_the_reminder_window(con):
    deal = won_deal(con)
    assert reminders.sync(con, D - timedelta(days=4)) == [] and kinds(con, deal, False) == []


def test_reminders_grow_firmer_as_the_date_passes_and_replace_each_other(con):
    deal = won_deal(con)
    for offset, expected_new, expected_open in [(-3, "upcoming", ["upcoming"]), (0, "due", ["due"]), (3, "overdue_3", ["overdue_3"]),
                                                (7, "overdue_7", ["overdue_7"]), (14, "overdue_14", ["overdue_14"])]:
        made = reminders.sync(con, D + timedelta(days=offset))
        assert [m["kind"] for m in made] == [expected_new] and kinds(con, deal) == expected_open, offset
    assert kinds(con, deal, False) == ["upcoming", "due", "overdue_3", "overdue_7", "overdue_14"]  # all five happened, one open at a time


def test_running_it_again_makes_nothing_new(con):
    deal = won_deal(con)
    assert len(reminders.sync(con, D)) == 1
    assert reminders.sync(con, D) == [] and reminders.sync(con, D + timedelta(days=1)) == []
    assert kinds(con, deal, False) == ["due"]


def test_a_clock_that_jumps_makes_one_reminder_not_four(con):
    deal = won_deal(con)
    made = reminders.sync(con, D + timedelta(days=20))
    assert [m["kind"] for m in made] == ["overdue_14"] and kinds(con, deal, False) == ["overdue_14"]


def test_the_message_has_the_amount_the_customer_and_the_date(con):
    deal = won_deal(con)  # 10 x 60,000 less 5% = 570,000, less the 10% advance = 513,000 still to come
    made = reminders.sync(con, D)[0]
    assert made["deal_id"] == deal and made["due_at"] == "2026-10-31"
    name = con.execute("SELECT name FROM customers WHERE customer_id = ?", (LOW_RISK,)).fetchone()[0]
    assert made["message"] == f"Payment of Rs 5.13 L from {name} (deal {deal}) is due today (31 Oct 2026)."


def test_a_high_risk_customer_is_sent_to_the_sales_manager_at_seven_days(con):
    won_deal(con, customer_id=HIGH_RISK)
    won_deal(con, customer_id=LOW_RISK)
    texts = {m["deal_id"]: m["message"] for m in reminders.sync(con, D + timedelta(days=7))}
    assert sorted("ask the Sales Manager before giving more credit" in t for t in texts.values()) == [False, True]
    assert all("Call the customer" in t for t in texts.values())


def test_reminders_stop_when_the_payment_is_recorded(con):
    deal = won_deal(con)
    reminders.sync(con, D + timedelta(days=3))
    assert kinds(con, deal) == ["overdue_3"]
    late = reminders.record_payment(con, deal, "salesperson", D + timedelta(days=5))
    assert late == 5.0 and kinds(con, deal) == [] and reminders.open_reminders(con, D + timedelta(days=30)) == []
    assert reminders.sync(con, D + timedelta(days=30)) == []  # and none is made later
    assert con.execute("SELECT days_late FROM deals WHERE deal_id = ?", (deal,)).fetchone()[0] == 5.0
    assert deal not in set(dashboard.pending_payments(con, D)["Deal"])  # the dashboard agrees that nothing is pending


def test_paying_early_or_on_time_is_zero_days_late(con):
    a, b = won_deal(con), won_deal(con)
    assert reminders.record_payment(con, a, "sales_manager", D - timedelta(days=10)) == 0.0
    assert reminders.record_payment(con, b, "salesperson", D) == 0.0


def test_only_the_seller_side_records_payments_and_only_once(con):
    deal = won_deal(con)
    for role in ("procurement_officer", "finance_head"):
        with pytest.raises(PermissionError):
            reminders.record_payment(con, deal, role, D)
    reminders.record_payment(con, deal, "salesperson", D)
    with pytest.raises(ValueError):
        reminders.record_payment(con, deal, "salesperson", D)  # already paid
    with pytest.raises(ValueError):
        reminders.record_payment(con, won_deal(con, status="lost"), "salesperson", D)  # not a won deal
    with pytest.raises(KeyError):
        reminders.record_payment(con, 99999, "salesperson", D)


def test_a_deal_that_stops_being_won_stops_its_reminders(con):
    deal = won_deal(con)
    reminders.sync(con, D)
    assert kinds(con, deal) == ["due"]
    con.execute("UPDATE deals SET status = 'lost' WHERE deal_id = ?", (deal,))
    con.commit()
    reminders.sync(con, D + timedelta(days=1))
    assert kinds(con, deal) == []


def test_old_paid_deals_in_the_seed_data_get_no_reminders(con):
    assert reminders.sync(con, D) == []  # every won deal in the 500 seed deals has a recorded payment
    assert con.execute("SELECT COUNT(*) FROM reminders").fetchone()[0] == 0


# ------------------------------------------------------------------------------------------ the demo clock

def test_the_clock_moves_forward_and_goes_back(con):
    assert reminders.today(con) == date.today() and reminders.clock_offset(con) == 0
    assert reminders.move_clock(con, 3) == date.today() + timedelta(days=3)
    assert reminders.move_clock(con, 4) == date.today() + timedelta(days=7)  # moves add up
    assert reminders.reset_clock(con) == date.today()


@pytest.mark.parametrize("bad", [0, -1, 367, 2.5, "3", True])
def test_the_clock_refuses_nonsense(con, bad):
    with pytest.raises(ValueError):
        reminders.move_clock(con, bad)


def test_simulating_three_days_later_creates_a_reminder(con):
    deal = won_deal(con, created=date.today().isoformat(), payment_days=6)  # falls due in 6 days: its first reminder is 3 days from now
    assert reminders.sync(con) == [] and kinds(con, deal, False) == []
    reminders.move_clock(con, 3)
    made = reminders.sync(con)
    assert [m["kind"] for m in made] == ["upcoming"] and made[0]["deal_id"] == deal
    assert [r["deal_id"] for r in reminders.open_reminders(con)] == [deal]
    reminders.record_payment(con, deal, "salesperson")  # paid on the demo clock's date
    assert reminders.open_reminders(con) == []  # the deal is closed: no reminders are left open
