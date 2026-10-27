"""The Morning digest page: what needs each role, payments, the demo clock and the code that links a phone."""
import re
from datetime import date, timedelta

import auth
import db
import phone
import reminders
from tests.test_app import by_label, goto, logged_in, metrics_of, page_text, web  # noqa: F401
from tests.test_digest import deal_waiting_for_the_buyer
from tests.test_reminders import won_deal


def digest_page(web, user):
    return goto(logged_in(web, user), "Morning digest")


def test_every_role_has_the_digest(web):
    for user in ("sales", "salesmgr", "procure", "finance"):
        assert "Morning digest" in logged_in(web, user).sidebar.radio[0].options, user


def test_the_seller_side_sees_payments_and_the_buyer_side_does_not(web):
    con = db.connect(web[0])
    won_deal(con, created="2026-09-01", payment_days=30, advance=0, discount=0)  # long overdue
    con.close()
    seller = digest_page(web, "sales")
    assert not seller.exception and seller.header[0].value == "Morning digest"
    assert set(metrics_of(seller)) == {"Your move", "Waiting for your approval", "Payments overdue", "Due within 7 days"} and metrics_of(seller)["Payments overdue"] == "1"
    assert "Payments overdue" in [s.value for s in seller.subheader] and "Demo clock" in [e.label for e in seller.expander]
    buyer = digest_page(web, "procure")
    assert set(metrics_of(buyer)) == {"Your move", "Waiting for your approval"}
    assert "Payments overdue" not in [s.value for s in buyer.subheader] and "Demo clock" not in [e.label for e in buyer.expander]
    assert "Record that a payment arrived" not in [e.label for e in buyer.expander]


def test_the_page_shows_the_persons_own_move(web):
    deal_waiting_for_the_buyer(web[0])
    at = digest_page(web, "procure")
    assert metrics_of(at)["Your move"] == "1" and "Your move" in [s.value for s in at.subheader]
    assert any(df.value["Customer"].iloc[0] == "Kaveri Tech" for df in at.dataframe)
    assert metrics_of(digest_page(web, "sales"))["Your move"] == "0"


def test_a_quiet_day_says_so(web):
    assert any("Nothing needs you right now" in s.value for s in digest_page(web, "finance").success)
    assert any("Nothing needs you right now" in s.value for s in digest_page(web, "salesmgr").success)


def test_recording_a_payment_from_the_page_closes_the_deal(web):
    con = db.connect(web[0])
    deal = won_deal(con, created="2026-09-01", payment_days=30, advance=0, discount=0)
    con.close()
    at = digest_page(web, "sales")
    by_label(at.button, "The payment arrived").click()
    at.run()
    assert not at.exception and any("recorded as paid" in s.value for s in at.success)
    con = db.connect(web[0])
    late = con.execute("SELECT days_late FROM deals WHERE deal_id = ?", (deal,)).fetchone()[0]
    assert late == float((date.today() - (date(2026, 9, 1) + timedelta(days=30))).days)  # paid today: that many days after the due date
    con.close()
    assert metrics_of(goto(logged_in(web, "sales"), "Morning digest"))["Payments overdue"] == "0"


def test_simulating_days_later_creates_a_reminder_and_the_clock_can_go_back(web):
    con = db.connect(web[0])
    deal = won_deal(con, created=date.today().isoformat(), payment_days=6)  # its first reminder is 3 days from now
    con.close()
    at = digest_page(web, "sales")
    assert not any("falls due" in m.value for m in at.markdown)
    due = date.today() + timedelta(days=6)
    assert any(f"falls due on {due:%d %b %Y}, in 6 days" in c.value for c in at.caption)  # the page says where to move the clock
    by_label(at.button, "Simulate 3 days later").click()
    at.run()
    assert not at.exception
    assert any(f"{3} days ahead of the real date" in c.value for c in at.caption)
    assert any("falls due" in m.value and f"deal {deal}" in m.value for m in at.markdown)  # the reminder
    by_label(at.button, "Back to the real date").click()
    at.run()
    assert not any("ahead of the real date" in c.value for c in at.caption)
    assert not any("falls due" in m.value for m in at.markdown)  # open reminders are only shown while their day has come


def test_the_clock_days_can_be_changed(web):
    at = digest_page(web, "salesmgr")
    by_label(at.number_input, "Days").set_value(10)
    at.run()
    by_label(at.button, "Simulate 10 days later").click()
    at.run()
    con = db.connect(web[0])
    assert reminders.clock_offset(con) == 10
    con.close()
    assert any("10 days ahead" in c.value for c in at.caption)


def test_a_code_for_the_phone_links_the_account(web):
    at = digest_page(web, "sales")
    assert any("No chat is linked" in w.value for w in at.markdown)
    by_label(at.button, "Make a code").click()
    at.run()
    shown = at.code[0].value
    assert re.fullmatch(r"/link \d{6}", shown)
    con = db.connect(web[0])
    assert phone.link_chat(con, 4242, shown.split()[1], throttle=auth.LoginThrottle()).username == "sales"
    con.close()
    again = goto(logged_in(web, "sales"), "Morning digest")
    assert any("This account has a linked chat." in m.value for m in again.markdown)
    other = digest_page(web, "procure")  # linking is per account
    assert any("No chat is linked" in m.value for m in other.markdown)
