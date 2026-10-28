"""A1: what the Telegram bot says, tested without Telegram."""
import re
import time

import pytest

import auth
import db
import phone
import whatif
from insights import Insights
from scenarios import Scenario
from tests.test_app import web  # noqa: F401
from tests.test_reminders import won_deal

CUSTOMER = "Karnataka Agencies"  # low risk, small
HIGH_RISK_CUSTOMER = "Vijaya Distributors"
LINE = f"50 laptops, 12% off, 60 days, {CUSTOMER}"


@pytest.fixture
def con(web):
    c = db.connect(web[0])
    yield c
    c.close()


def tables(con):
    products = [dict(r) for r in con.execute("SELECT product_id, name, list_price, unit_cost FROM products")]
    customers = [dict(r) for r in con.execute("SELECT customer_id, name, risk_level, size FROM customers")]
    return products, customers


def user_id(con, username):
    return auth.get_user(con, username).user_id


def link(web, con, username="sales", chat=1000, throttle=None):
    code = phone.new_link_code(con, user_id(con, username))
    return phone.link_chat(con, chat, code, throttle=throttle or auth.LoginThrottle())


# ------------------------------------------------------------------------------------------ reading a line

@pytest.mark.parametrize("text, qty, product, discount, advance, days", [
    (LINE, 50, "Business laptop", 12.0, 0.0, 60),
    (f"check 50 x laptops 12% off 60 days {CUSTOMER}", 50, "Business laptop", 12.0, 0.0, 60),
    ("10 switches, 5% discount, 30% advance, net 45", 10, "Network switch", 5.0, 30.0, 45),
    ("20 UPS units 8% off", 20, "UPS 2kVA", 8.0, 0.0, 30),
    ("5 server racks, discount 4, advance 20, 90 days", 5, "Server rack unit", 4.0, 20.0, 90),
    ("120 Tablets 6.5% off 45 days", 120, "Tablet", 6.5, 0.0, 45),
    ("3 desktops 0% off", 3, "Desktop computer", 0.0, 0.0, 30),
    ("75x projector, discount of 6.5%, advance of 10%, 60-day terms", 75, "Projector", 6.5, 10.0, 60),
    ("20 office printers, 4% less, 45 day credit", 20, "Office printer", 4.0, 0.0, 45),
    ("40 switches 5 percent off, 90d", 40, "Network switch", 5.0, 0.0, 90),
    ("Ganga Systems: tablets x 75, 0 percent off, 30 days", 75, "Tablet", 0.0, 0.0, 30),
])
def test_one_line_becomes_a_deal(con, text, qty, product, discount, advance, days):
    p = phone.parse_check(text, *tables(con))
    assert (p["qty"], p["product"]["name"], p["discount"], p["advance"], p["days"]) == (qty, product, discount, advance, days)


def test_it_says_what_it_had_to_assume(con):
    p = phone.parse_check("20 printers", *tables(con))
    assert p["assumed"] == ["no discount", "no advance", "30 days to pay"] and p["customer"] is None
    assert phone.parse_check(LINE, *tables(con))["assumed"] == ["no advance"]


def test_the_customer_is_found_by_name(con):
    assert phone.parse_check(LINE, *tables(con))["customer"]["name"] == CUSTOMER
    assert phone.parse_check(f"10 laptops 5% off {CUSTOMER.lower()}", *tables(con))["customer"]["name"] == CUSTOMER
    assert phone.parse_check(f"10 laptops 5% off for {HIGH_RISK_CUSTOMER}", *tables(con))["customer"]["risk_level"] == "high"


@pytest.mark.parametrize("written", ["karnatakaAgencies", "karnataka agencies", "Karnatka Agencies", "karnataka agencys"])
def test_the_customer_is_found_without_spaces_or_with_a_small_typo(con, written):
    """Found on a real phone: names typed without a space ("kaveriInfotech") or with a slip of the thumb were not found."""
    assert phone.parse_check(f"10 laptops 5% off 30 days {written}", *tables(con))["customer"]["name"] == CUSTOMER


@pytest.mark.parametrize("written", ["kaveriTech", "lakshmi traders", "some company"])
def test_a_name_that_is_not_a_customer_is_not_guessed(con, written):
    assert phone.parse_check(f"10 laptops 5% off 30 days {written}", *tables(con))["customer"] is None


@pytest.mark.parametrize("text, budget", [("budget 6 lakh", 600000), ("budget Rs 6,00,000", 600000), ("budget 1.2 crore", 12000000), ("budget of 450000", 450000),
                                          ("budget 75k", 75000), ("no money mentioned", None)])
def test_a_budget_in_indian_words(text, budget):
    assert phone.parse_money(text) == budget


def test_the_budget_is_not_taken_for_the_quantity(con):
    p = phone.parse_check("12 laptops 8% off 45 days budget 6 lakh", *tables(con))
    assert (p["qty"], p["budget"], p["days"]) == (12, 600000, 45)


@pytest.mark.parametrize("text, words", [("laptops 12% off", "how many units"), ("50 widgets 12% off", "which product"), ("50 laptops 150% off", "under 100%")])
def test_a_line_it_cannot_read_gets_an_example_not_a_guess(con, text, words):
    with pytest.raises(phone.NotUnderstood) as err:
        phone.parse_check(text, *tables(con))
    assert words in str(err.value)


# --------------------------------------------------------------------------------------------- the answers

def margin_for(con, discount, advance, days, customer=CUSTOMER, qty=50, product_id=1):
    prod = con.execute("SELECT * FROM products WHERE product_id = ?", (product_id,)).fetchone()
    cust = con.execute("SELECT * FROM customers WHERE name = ?", (customer,)).fetchone()
    sc = Scenario(customer, cust["risk_level"], prod["name"], qty, prod["list_price"], prod["unit_cost"], 0.0)
    return whatif.seller_what_if(sc, discount, advance, days)


def test_the_seller_gets_margin_risk_and_a_better_offer(con):
    user = phone.linked_user(con, 1) or auth.get_user(con, "sales")
    text = phone.check(con, user, LINE)
    w = margin_for(con, 12, 0, 60)
    assert f"Margin {w.margin_percent:.1f}% (minimum 10%)" in text  # the number is the what-if calculator's own
    assert text.startswith(f"50 x Business laptop for {CUSTOMER}: 12% off, 0% advance, 60 days to pay.")
    assert "Risk: low on file." in text and ("GREEN" in text or "YELLOW" in text or "RED" in text)
    assert w.closest is not None and (w.closest == w.offer or "Try:" in text)


def test_a_risky_offer_comes_with_a_better_one(con):
    risky = f"50 laptops, 12% off, 90 days, {HIGH_RISK_CUSTOMER}"  # too long to pay, and no advance from a high-risk customer
    text = phone.check(con, auth.get_user(con, "sales"), risky)
    assert "RED: risky" in text and "Try: " in text
    better = margin_for(con, 12, 0, 90, HIGH_RISK_CUSTOMER).closest
    assert f"Try: {better.discount_percent:g}% off, {better.advance_percent:g}% advance, {better.payment_days} days: margin" in text


def test_the_models_add_the_credit_view_and_the_best_discount(web, con):
    insights = Insights(web[0])
    text = phone.check(con, auth.get_user(con, "sales"), LINE, insights)
    view = insights.credit_view(int(con.execute("SELECT customer_id FROM customers WHERE name = ?", (CUSTOMER,)).fetchone()[0]))
    assert f"{100 * view['p_late']:.0f}%" in text and "Best-profit discount" in text
    assert "Risk: low on file; the model puts the chance" in text


def test_no_customer_named_means_assumed_medium_risk(con):
    text = phone.check(con, auth.get_user(con, "sales"), "20 printers, 5% off, 45 days")
    assert "an unnamed customer (assumed medium risk)" in text and "Risk: medium (assumed)." in text


def test_the_buyer_side_never_gets_the_sellers_margin(con):
    prod = con.execute("SELECT unit_cost FROM products WHERE product_id = 1").fetchone()
    for username in ("procure", "finance"):
        text = phone.check(con, auth.get_user(con, username), f"{LINE}, budget 6 lakh")
        assert "Margin" not in text and "margin" not in text and str(int(prod["unit_cost"])) not in text.replace(",", "")
        assert "Total payable" in text and "budget left" in text


def test_the_buyer_side_is_told_when_the_budget_is_missed(con):
    text = phone.check(con, auth.get_user(con, "procure"), "50 laptops, 2% off, 60 days, budget 25 lakh")  # 50 x 60,000 less 2% is Rs 29.4 L
    assert "RED: risky" in text and "Closest allowed counter-offer: 17% off" in text and "budget left Rs -" in text
    hopeless = phone.check(con, auth.get_user(con, "procure"), "50 laptops, 2% off, 60 days, budget 6 lakh")  # no discount a vendor would give reaches it
    assert "RED: risky" in hopeless and "Closest allowed" not in hopeless


# -------------------------------------------------------------------------------------------------- linking

def test_a_code_links_one_chat_to_one_user_and_works_once(web, con):
    code = phone.new_link_code(con, user_id(con, "sales"))
    assert re.fullmatch(r"\d{6}", code)
    user = phone.link_chat(con, 7, code, throttle=auth.LoginThrottle())
    assert user.username == "sales" and phone.linked_user(con, 7).role == "salesperson"
    assert phone.link_chat(con, 8, code, throttle=auth.LoginThrottle()) is None  # used up: a second chat cannot reuse it
    assert phone.linked_user(con, 8) is None


def test_a_new_code_replaces_the_old_one_and_codes_expire(con):
    uid = user_id(con, "sales")
    first = phone.new_link_code(con, uid, now=1000.0)
    second = phone.new_link_code(con, uid, now=1001.0)
    assert phone.link_chat(con, 1, first, now=1002.0, throttle=auth.LoginThrottle()) is None
    assert phone.link_chat(con, 1, second, now=1001.0 + phone.CODE_SECONDS + 1, throttle=auth.LoginThrottle()) is None  # expired
    third = phone.new_link_code(con, uid, now=5000.0)
    assert phone.link_chat(con, 1, third, now=5000.0 + phone.CODE_SECONDS - 1, throttle=auth.LoginThrottle()).username == "sales"


def test_five_wrong_codes_lock_the_chat_out_even_for_the_right_one(con):
    throttle = auth.LoginThrottle(max_attempts=5, lock_seconds=60)
    right = phone.new_link_code(con, user_id(con, "sales"))
    for guess in ("000000", "111111", "222222", "333333", "444444"):
        assert phone.link_chat(con, 9, guess, throttle=throttle) is None
    with pytest.raises(auth.TooManyAttempts):
        phone.link_chat(con, 9, right, throttle=throttle)
    assert phone.link_chat(con, 10, right, throttle=throttle).username == "sales"  # another chat is not locked


def test_unlinking_and_relinking_a_chat(con):
    link(None, con, "sales", chat=3)
    assert phone.unlink(con, 3) and phone.linked_user(con, 3) is None and not phone.unlink(con, 3)
    link(None, con, "procure", chat=3)  # the chat can be tied to someone else afterwards
    assert phone.linked_user(con, 3).username == "procure"


def test_linked_chats_can_be_listed_by_side(con):
    link(None, con, "sales", chat=1)
    link(None, con, "salesmgr", chat=2)
    link(None, con, "procure", chat=3)
    assert [c for c, _ in phone.linked_chats(con)] == [1, 2, 3]
    assert [c for c, _ in phone.linked_chats(con, "seller")] == [1, 2] and [c for c, _ in phone.linked_chats(con, "buyer")] == [3]


# ------------------------------------------------------------------------------------------------ the chat

def say(web, chat, text, **kw):
    return phone.handle(web[0], chat, text, throttle=kw.pop("throttle", auth.LoginThrottle()), **kw)


def test_a_stranger_gets_nothing_but_help_and_how_to_link(web):
    assert say(web, 55, "/help") == phone.HELP and say(web, 55, "/start") == phone.HELP
    for text in ("/digest", "/check " + LINE, LINE, "/reminders", "/unlink"):
        assert say(web, 55, text) == phone.NOT_LINKED, text


def test_the_whole_conversation(web, con):
    code = phone.new_link_code(con, user_id(con, "sales"))
    throttle = auth.LoginThrottle()
    assert say(web, 70, f"/link {code}", throttle=throttle).startswith("Linked: Asha Rao (Salesperson).")
    assert "Margin" in say(web, 70, "/check " + LINE) and "Margin" in say(web, 70, LINE)  # with or without the command
    assert say(web, 70, "/digest").startswith("Good morning, Asha Rao.")
    assert say(web, 70, "/reminders") == "No payment reminders are open."
    assert say(web, 70, "/check") .startswith("Send the deal on one line")
    assert say(web, 70, "/dance") == "I do not know that command. /help lists what I can do."
    assert say(web, 70, "blah blah") .startswith("I could not find how many units")
    assert say(web, 70, "/unlink").startswith("Unlinked.") and say(web, 70, "/digest") == phone.NOT_LINKED


def test_the_chat_uses_the_roles_of_the_linked_user(web, con):
    link(web, con, "procure", chat=80)
    assert "Margin" not in say(web, 80, "/check " + LINE) and say(web, 80, "/reminders") == "Payment reminders are for the seller side."


def test_the_reminders_command_lists_what_is_open(web, con):
    link(web, con, "sales", chat=81)
    won_deal(con, created="2026-09-01", payment_days=30)  # long overdue: today's real date is later than that
    text = say(web, 81, "/reminders")
    assert text.startswith("Open reminders:") and "overdue" in text


def test_a_wrong_code_and_a_long_message_get_plain_answers(web):
    assert say(web, 90, "/link 123456").startswith("That code is wrong or has expired.")
    assert "too long" in say(web, 90, "x" * 400)
    locked = auth.LoginThrottle(max_attempts=2)
    say(web, 91, "/link 1", throttle=locked)
    say(web, 91, "/link 2", throttle=locked)
    assert say(web, 91, "/link 3", throttle=locked).startswith("Too many wrong passwords")


def test_the_command_may_carry_the_bots_name(web, con):
    link(web, con, "sales", chat=95)
    assert say(web, 95, "/digest@DealBridgeBot").startswith("Good morning")
