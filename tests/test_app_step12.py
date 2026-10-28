"""Step 12 on the web pages: customer card, fairness band, PDF buttons and the language of the explanations."""
import customer_card
import db
from tests.test_app import (by_label, engine_for, finished_yellow_deal, goto, logged_in, low_risk_customer_id, page_text, web)  # noqa: F401
from tests.test_reminders import won_deal


def test_the_seller_desk_has_the_customer_card_and_the_buyer_side_does_not(web):
    db_path, _ = web
    cid = low_risk_customer_id(db_path)
    engine_for(db_path).new_deal(customer_id=cid, product_id=1, qty=10, budget=540000)
    at = logged_in(web, "sales")
    assert not at.exception
    assert "Customer card and price memory" in [e.label for e in at.expander]
    con = db.connect(db_path)
    c = customer_card.card(con, cid, 1)
    con.close()
    labels = {m.label: m.value for m in at.metric}
    assert labels["Deals won / lost"] == f"{c['won']} / {c['lost']}"
    assert labels["Usual discount"] == f"{c['avg_discount']:.1f}%"
    buyer = logged_in(web, "procure")
    assert not any("Customer card" in e.label for e in buyer.expander)


def test_the_explanation_can_be_read_in_hindi_and_kannada(web):
    db_path, _ = web
    finished_yellow_deal(db_path)
    at = logged_in(web, "finance")
    assert at.header[0].value == "Approvals"
    english = page_text(at)
    assert "Decision needed" in english or "must approve" in english
    for language, marker in (("Hindi", "सौदा"), ("Kannada", "ಒಪ್ಪಂದ")):
        by_label(at.sidebar.radio, "Explanations in").set_value(language)
        at.run()
        assert not at.exception, at.exception
        assert marker in page_text(at), language


def test_a_finished_deal_shows_the_fairness_band_and_the_pdf_buttons(web):
    db_path, _ = web
    deal = finished_yellow_deal(db_path)
    at = logged_in(web, "procure")
    at.session_state["open_deal"] = deal
    at = goto(at, "Negotiation room")
    assert not at.exception, at.exception
    text = " ".join(c.value for c in at.caption)
    assert "Fairness:" in text and "fairness score" in text
    names = [getattr(b, "label", "") for b in at.get("download_button")]
    assert "Download the quotation (PDF)" in names and not any("deal summary" in n for n in names)  # the buyer gets the quotation only
    seller = logged_in(web, "sales")
    seller.session_state["open_deal"] = deal
    seller = goto(seller, "Negotiation room")
    assert any("deal summary" in getattr(b, "label", "") for b in seller.get("download_button"))


def test_the_language_choice_leaves_the_other_pages_alone(web):
    at = logged_in(web, "sales")
    by_label(at.sidebar.radio, "Explanations in").set_value("Kannada")
    at.run()
    assert not at.exception and at.header[0].value == "Seller desk"
