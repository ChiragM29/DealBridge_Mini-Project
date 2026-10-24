"""The seller's model advice on the web pages (B1 credit, B2 price, B7 unusual offers), and that the buyer never sees it."""
from datetime import date

import dashboard
import db
from humans import move_from_offer
from insights import Insights
from session import Store
from tests.fakes import reply, scenario
from tests.test_app import (by_label, engine_for, finished_yellow_deal, goto, logged_in, low_risk_customer_id, metrics_of,  # noqa: F401
                            page_text, web)
from tools import Offer
import llm

ADVICE_WORDS = ("What the models say", "Chance of paying", "Best discount", "usual deals", "Will they pay on time",
                "payment risk (model)", "Unusual compared", "Late-payment chance")


def micro_customer_id(db_path):
    con = db.connect(db_path)
    try:
        return con.execute("SELECT customer_id FROM customers WHERE size = 'micro' ORDER BY customer_id").fetchone()[0]
    finally:
        con.close()


def test_the_seller_desk_shows_the_credit_price_and_unusual_offer_advice(web):
    db_path, _ = web
    low = low_risk_customer_id(db_path)
    engine_for(db_path).new_deal(customer_id=low, product_id=1, qty=10, budget=540000)
    at = logged_in(web, "sales")
    assert not at.exception
    text = page_text(at)
    assert "What the models say" in text and "Will they pay on time?" in text and "Which discount earns most?" in text
    ins = Insights(db_path)
    v = ins.credit_view(low)
    m = metrics_of(at)
    assert m["Chance of paying more than 20 days late"] == f"{100 * v['p_late']:.0f}%"
    assert v["reasons"][0] in text and "your file says" in text
    assert m["Best discount on the usual terms"].endswith("%") and any(b.label == "Use these terms" for b in at.button)
    assert "Looks like your usual deals" in text or "Unusual compared with your past deals" in text
    assert "Expected profit = the chance the customer accepts" in text


def test_use_these_terms_moves_the_what_if_sliders_to_the_suggestion(web):
    db_path, _ = web
    engine_for(db_path).new_deal(customer_id=low_risk_customer_id(db_path), product_id=1, qty=10, budget=540000)
    at = logged_in(web, "sales")
    sliders = lambda: {s.label: s.value for s in at.slider}
    before = sliders()
    suggested = float(metrics_of(at)["Best discount on the usual terms"].rstrip("%"))
    by_label(at.button, "Use these terms").click()
    at.run()
    after = sliders()
    assert not at.exception
    assert after["Discount %"] == suggested and after["Payment days"] == 30 and after["Advance %"] == 0
    assert (before["Discount %"], before["Advance %"], before["Payment days"]) != (after["Discount %"], after["Advance %"], after["Payment days"])
    assert metrics_of(at)["Best discount on the usual terms"] == f"{suggested:g}%"  # the suggestion itself does not move


def test_a_hugely_oversized_order_is_called_unusual_with_the_reason(web):
    db_path, _ = web
    engine_for(db_path).new_deal(customer_id=micro_customer_id(db_path), product_id=1, qty=300, budget=18_000_000)
    at = logged_in(web, "sales")
    assert not at.exception
    assert any("Unusual compared with your past deals" in e.value and "quantity" in e.value for e in at.warning)


def test_a_customer_the_model_fears_more_than_the_file_gets_a_warning(web):
    db_path, _ = web
    ins = Insights(db_path)
    worried = [int(c) for c in ins.customers["customer_id"] if ins.credit_view(int(c))["versus_file"] == "higher"]
    assert worried, "the sample data should contain a customer the model rates above the file"
    engine_for(db_path).new_deal(customer_id=worried[0], product_id=1, qty=10, budget=540000)
    at = logged_in(web, "sales")
    assert any("more worried than your file" in e.value for e in at.warning)


def test_without_enough_history_the_advice_says_why_instead_of_failing(web):
    db_path, _ = web
    con = db.connect(db_path)
    con.execute("DELETE FROM deals")
    con.commit()
    con.close()
    engine_for(db_path).new_deal(customer_id=low_risk_customer_id(db_path), product_id=1, qty=10, budget=540000)
    at = logged_in(web, "sales")
    infos = " ".join(e.value for e in at.info)
    assert not at.exception
    assert "needs at least 30 paid deals" in infos and "needs at least 50 won or lost deals" in infos
    assert "needs at least 50 past deals" in infos
    assert any(m.label == "Profit margin" for m in at.metric)  # the what-if calculator still works


def test_the_buyer_side_never_sees_the_sellers_model_advice(web):
    db_path, _ = web
    engine_for(db_path).new_deal(customer_id=low_risk_customer_id(db_path), product_id=1, qty=10, budget=540000, buyer_mode="human")
    for username in ("procure", "finance"):
        at = logged_in(web, username)
        for page in list(at.sidebar.radio[0].options):
            goto(at, page)
            seen = page_text(at)
            assert not at.exception and not any(w in seen for w in ADVICE_WORDS), (username, page)


def borderline_deal(db_path):
    """A seller-side offer that only breaks the discount limit: it waits for the Sales Manager."""
    store, engine = Store(db_path), engine_for(db_path)
    llm.ask_json.replies["seller"] = [reply(discount=4, days=60)]
    deal_id = store.create(scenario(unit_cost=40000.0), 1, 1, {"seller": "ai", "buyer": "human"}, "t")
    engine.advance_ai(deal_id)
    assert engine.submit_human(deal_id, "procurement_officer", move_from_offer(Offer(10, 60000, 13, 0, 45))).ok
    assert store.load(deal_id).pending is not None
    return deal_id


def test_the_sales_manager_sees_the_models_view_of_the_offer_to_approve(web):
    db_path, _ = web
    borderline_deal(db_path)
    at = logged_in(web, "salesmgr")
    text = page_text(at)
    assert not at.exception and "Customer payment risk (model)" in text and "chance of paying more than 20 days late" in text
    assert "This offer looks like your usual deals" in text or any("Unusual compared" in e.value for e in at.warning)
    assert any(b.label == "Approve" for b in at.button)  # the decision itself is unchanged


def test_the_finance_head_approving_a_buyer_side_deal_gets_no_seller_advice(web):
    db_path, _ = web
    finished_yellow_deal(db_path)
    at = logged_in(web, "finance")
    assert any(b.label == "Approve" for b in at.button)
    assert not any(w in page_text(at) for w in ADVICE_WORDS)


def test_the_sellers_private_panel_in_the_room_shows_the_late_payment_chance_and_the_buyers_does_not(web):
    db_path, _ = web
    low = low_risk_customer_id(db_path)
    engine_for(db_path).new_deal(customer_id=low, product_id=1, qty=10, budget=540000, buyer_mode="human")
    seller = goto(logged_in(web, "sales"), "Negotiation room")
    chance = Insights(db_path).credit_view(low)["p_late"]
    assert f"Late-payment chance (model): {100 * chance:.0f}%" in page_text(seller) or any(
        f"Late-payment chance (model): {100 * chance:.0f}%" in str(e.value) for e in seller.markdown)
    buyer = goto(logged_in(web, "procure"), "Negotiation room")
    assert "Late-payment chance" not in page_text(buyer)


# ------------------------------------------------------------ the dashboard's forecast and unusual deals

def dashboard_page(web):
    return goto(logged_in(web, "salesmgr"), "Dashboard")


def table_with(at, column):
    found = [d.value for d in at.dataframe if column in d.value.columns]
    assert found, f"no table with a {column!r} column"
    return found[0]


def test_the_dashboard_shows_the_cash_forecast_and_what_really_arrived(web):
    db_path, _ = web
    ins = Insights(db_path)
    at = dashboard_page(web)
    assert not at.exception and "Money expected in the next 30, 60 and 90 days" in page_text(at)
    chosen = ins.default_forecast_date()
    assert at.date_input[0].value == chosen and chosen == date(2025, 9, 29)  # the history ends in December 2025
    f = ins.cash_forecast(chosen)
    m = metrics_of(at)
    for period in ("30 days", "60 days", "90 days"):
        assert m[f"Next {period}"] == dashboard.money(f["totals"][period])
    t = table_with(at, "What arrived")
    assert t["Period"].tolist() == ["30 days", "60 days", "90 days"]
    assert t["What arrived"].tolist() == [dashboard.money(f["actual"][p]) for p in ("30 days", "60 days", "90 days")]
    assert all(e.endswith("%") for e in t["Error"])
    assert "history of past deals ends" not in " ".join(e.value for e in at.info)


def test_choosing_another_date_changes_the_forecast(web):
    db_path, _ = web
    at = dashboard_page(web)
    before = metrics_of(at)["Next 30 days"]
    at.date_input[0].set_value(date(2025, 6, 30))
    at.run()
    expected = dashboard.money(Insights(db_path).cash_forecast(date(2025, 6, 30))["totals"]["30 days"])
    assert not at.exception and metrics_of(at)["Next 30 days"] == expected and expected != before
    assert any("Made on Monday 30 June 2025" in c.value for c in at.caption)


def test_a_forecast_made_long_after_the_history_ends_warns_that_it_looks_low(web):
    at = dashboard_page(web)
    at.date_input[0].set_value(date.today())
    at.run()
    assert not at.exception
    assert any("history of past deals ends on 31 December 2025" in e.value for e in at.info)
    assert not any(t.columns.tolist() == ["Period", "Forecast", "What arrived", "Error"] for t in [d.value for d in at.dataframe])


def test_a_won_deal_waiting_to_be_paid_feeds_the_forecast_on_the_dashboard(web):
    db_path, _ = web
    ins = Insights(db_path)
    deal_id = engine_for(db_path).new_deal(customer_id=low_risk_customer_id(db_path), product_id=1, qty=10, budget=540000)
    con = db.connect(db_path)
    con.execute("UPDATE deals SET status='won', discount_percent=5, advance_percent=0, payment_days=30 WHERE deal_id=?", (deal_id,))
    con.commit()
    con.close()
    at = dashboard_page(web)
    at.date_input[0].set_value(date.today())
    at.run()
    assert not at.exception
    assert any(f"{dashboard.money(10 * 60000 * 0.95)} of the next 13 weeks" in c.value for c in at.caption)
    assert ins.cash_forecast()["open_deals"] == 10 * 60000 * 0.95


def test_the_unusual_deals_table_is_the_models_list(web):
    db_path, _ = web
    at = dashboard_page(web)
    t = table_with(at, "Unusualness")
    expected = Insights(db_path).unusual_deals(10)
    assert t["Deal"].tolist() == expected["Deal"].tolist() and (t["Why"] != "").all()
    assert any("The rule checker is separate" in c.value for c in at.caption)


def test_the_dashboard_of_a_database_with_no_deals_explains_instead_of_failing(web):
    db_path, _ = web
    con = db.connect(db_path)
    con.execute("DELETE FROM deals")
    con.commit()
    con.close()
    at = dashboard_page(web)
    infos = " ".join(e.value for e in at.info)
    assert not at.exception and "not enough payment history yet to make a forecast" in infos
    assert "needs at least 50 past deals" in infos and metrics_of(at)["Deals won"] == "0"


def test_figures_for_an_offer_the_rules_forbid_are_labelled_as_for_comparison_only(web):
    db_path, _ = web
    engine_for(db_path).new_deal(customer_id=low_risk_customer_id(db_path), product_id=1, qty=10, budget=540000)
    at = logged_in(web, "sales")
    assert not any("do not allow that offer" in c.value for c in at.caption)  # the starting offer is allowed
    by_label(at.slider, "Discount %").set_value(20.0)  # beyond the 12% maximum
    at.run()
    assert any("RED" in e.value for e in at.error)
    assert any("The rules do not allow that offer, so those figures are for comparison only." in c.value for c in at.caption)
