"""A2: the morning digest lists what needs a person, and every number matches the database."""
from datetime import date, timedelta

import pytest

import dashboard
import db
import digest
import reminders
from session import Store
from tests.fakes import scenario
from tests.test_app import engine_for, finished_yellow_deal, web  # noqa: F401
from tests.test_reminders import won_deal

AS_OF = date(2026, 10, 31)


def deal_waiting_for_the_buyer(db_path) -> int:
    """A deal whose buyer seat is a person: after the seller AI's opening offer it is the procurement officer's move."""
    store, engine = Store(db_path), engine_for(db_path)
    deal_id = store.create(scenario(), 2, 1, {"seller": "ai", "buyer": "human"}, "t")
    assert engine.advance_ai(deal_id) is not None
    return deal_id


def test_a_persons_own_move_is_an_action_for_that_person_only(web):
    deal_id = deal_waiting_for_the_buyer(web[0])
    mine = digest.build(web[0], "procurement_officer", AS_OF)["actions"]
    assert [a["deal_id"] for a in mine] == [deal_id] and mine[0]["customer"] == "Kaveri Tech" and mine[0]["what"] == "Your move: round 1 of 5."
    for role in ("salesperson", "sales_manager", "finance_head"):
        assert digest.build(web[0], role, AS_OF)["actions"] == [], role


def test_an_ai_seat_needs_nobody(web):
    Store(web[0]).create(scenario(), 2, 1, {"seller": "ai", "buyer": "ai"}, "t")  # the seller AI is about to move
    for role in ("salesperson", "procurement_officer"):
        assert digest.build(web[0], role, AS_OF)["actions"] == []


def test_an_agreed_deal_waits_for_the_manager_of_the_side_that_needs_one(web):
    deal_id = finished_yellow_deal(web[0])  # a medium-risk vendor: the Finance Head must approve (B5)
    finance = digest.build(web[0], "finance_head", AS_OF)["approvals"]
    assert [a["deal_id"] for a in finance] == [deal_id] and finance[0]["what"] == "An agreed deal needs your approval."
    for role in ("sales_manager", "salesperson", "procurement_officer"):
        assert digest.build(web[0], role, AS_OF)["approvals"] == [], role


def test_payments_match_the_dashboard_and_a_direct_query(web):
    con = db.connect(web[0])
    overdue = won_deal(con, created="2026-09-01", payment_days=30, advance=0, discount=0)  # 10 x 60,000 due 1 Oct: 30 days overdue on 31 Oct
    soon = won_deal(con, created="2026-10-10", payment_days=25, advance=20, discount=0)  # due 4 Nov: in 4 days; 480,000 to come
    won_deal(con, created="2026-10-25", payment_days=60)  # not due for weeks
    d = digest.build(web[0], "salesperson", AS_OF)
    assert [(p["deal_id"], p["balance"], p["days_overdue"]) for p in d["payments"]["overdue"]] == [(overdue, 600000.0, 30)]
    assert [(p["deal_id"], p["balance"], p["days_to_due"]) for p in d["payments"]["due_soon"]] == [(soon, 480000.0, 4)]
    # the same figures, straight from the database
    sql = con.execute("SELECT SUM(qty * list_price * (1 - discount_percent / 100.0) * (1 - advance_percent / 100.0)) FROM deals "
                      "WHERE status = 'won' AND days_late IS NULL AND date(created, '+' || payment_days || ' days') < ?", (AS_OF.isoformat(),)).fetchone()[0]
    assert sql == sum(p["balance"] for p in d["payments"]["overdue"])
    assert len(d["payments"]["overdue"]) == dashboard.kpis(con, AS_OF)["overdue_count"]
    con.close()


def test_the_buyer_side_sees_no_payments_and_no_reminders(web):
    con = db.connect(web[0])
    won_deal(con, created="2026-09-01", payment_days=30)
    con.close()
    for role in ("procurement_officer", "finance_head"):
        d = digest.build(web[0], role, AS_OF)
        assert d["payments"] == {"overdue": [], "due_soon": []} and d["reminders"] == []
        assert "Payments" not in digest.to_text(d)


def test_open_reminders_are_in_the_seller_digest_and_leave_when_paid(web):
    con = db.connect(web[0])
    deal = won_deal(con, created="2026-10-01", payment_days=30)
    reminders.sync(con, AS_OF)
    d = digest.build(web[0], "sales_manager", AS_OF)
    assert [r["deal_id"] for r in d["reminders"]] == [deal]
    reminders.record_payment(con, deal, "sales_manager", AS_OF)
    assert digest.build(web[0], "sales_manager", AS_OF)["reminders"] == []
    con.close()


def test_the_digest_uses_the_demo_clock_unless_told_a_date(web):
    con = db.connect(web[0])
    deal = won_deal(con, created=date.today().isoformat(), payment_days=10)  # falls due in 10 days: not "soon" (within 7) yet
    assert digest.build(web[0], "salesperson")["payments"]["due_soon"] == []
    reminders.move_clock(con, 4)  # now it is due in 6 days
    soon = digest.build(web[0], "salesperson")["payments"]["due_soon"]
    assert [(p["deal_id"], p["days_to_due"]) for p in soon] == [(deal, 6)]
    assert digest.build(web[0], "salesperson", date.today())["payments"]["due_soon"] == []  # an explicit date wins over the clock
    con.close()


def test_the_text_for_the_phone_reads_in_plain_words(web):
    deal_waiting_for_the_buyer(web[0])
    con = db.connect(web[0])
    won_deal(con, created="2026-09-01", payment_days=30, advance=0, discount=0)
    con.close()
    text = digest.to_text(digest.build(web[0], "procurement_officer", AS_OF), "Priya")
    assert text.startswith("Good morning, Priya. Today is 31 Oct 2026.") and "Your move (1):" in text and "Kaveri Tech" in text
    seller = digest.to_text(digest.build(web[0], "salesperson", AS_OF), "Asha")
    assert "Payments overdue (1, Rs 6.00 L):" in seller and "30 days overdue" in seller


def test_a_quiet_day_says_so(web):
    assert digest.to_text(digest.build(web[0], "finance_head", AS_OF)).endswith("Nothing needs you right now.")


def test_an_unknown_role_is_refused(web):
    with pytest.raises(ValueError):
        digest.build(web[0], "janitor", AS_OF)
