"""Step 12: customer card (A3), quotation and summary PDFs (A4), fairness meter (A5), Kannada and Hindi explanations (A6)."""
import io

import pandas as pd
import pymupdf
import pytest

import customer_card
import db
import explain
import pdfs
import scoring
from tests.fakes import scenario
from tests.test_app import web  # noqa: F401
from tools import Offer


def pdf_text(data: bytes) -> str:
    return "\n".join(p.get_text() for p in pymupdf.open(stream=io.BytesIO(data), filetype="pdf"))


# ------------------------------------------------------------------------------------------------ A3

@pytest.fixture
def con(web):
    c = db.connect(web[0])
    yield c
    c.close()


def test_the_card_matches_a_direct_query_for_every_customer(con):
    deals = pd.read_sql_query("SELECT * FROM deals", con)
    for cid in pd.read_sql_query("SELECT customer_id FROM customers", con)["customer_id"]:
        c = customer_card.card(con, int(cid))
        mine = deals[deals["customer_id"] == cid]
        won, lost = mine[mine["status"] == "won"], mine[mine["status"] == "lost"]
        assert (c["won"], c["lost"]) == (len(won), len(lost))
        if len(won):
            assert c["avg_discount"] == pytest.approx(won["discount_percent"].mean()) and c["avg_payment_days"] == pytest.approx(won["payment_days"].mean())
            assert c["avg_days_late"] == pytest.approx(won["days_late"].mean())
            assert c["value_won"] == pytest.approx((won["qty"] * won["list_price"] * (1 - won["discount_percent"] / 100)).sum())
            assert c["win_rate"] == pytest.approx(len(won) / (len(won) + len(lost)))
        else:
            assert c["avg_discount"] is None and c["win_rate"] is None or lost.empty is False


def test_price_memory_lists_the_earlier_won_deals_for_the_product(con):
    row = con.execute("SELECT customer_id, product_id FROM deals WHERE status = 'won' GROUP BY customer_id, product_id HAVING COUNT(*) >= 2 LIMIT 1").fetchone()
    c = customer_card.card(con, row["customer_id"], row["product_id"])
    direct = con.execute("SELECT discount_percent FROM deals WHERE customer_id = ? AND product_id = ? AND status = 'won' ORDER BY created DESC, deal_id DESC",
                         (row["customer_id"], row["product_id"])).fetchall()
    assert [r["discount_percent"] for r in c["price_memory"]] == [r[0] for r in direct][:5]
    assert c["product_avg_discount"] == pytest.approx(sum(r[0] for r in direct) / len(direct))
    assert all(r["net_unit_price"] == pytest.approx(c["product"]["list_price"] * (1 - r["discount_percent"] / 100)) for r in c["price_memory"])


def test_deals_in_negotiation_and_unpaid_deals(con):
    cid = 2
    before = customer_card.card(con, cid)
    con.execute("INSERT INTO deals (customer_id, product_id, created, qty, list_price, unit_cost, discount_percent, advance_percent, payment_days, freebies_cost, "
                "margin_percent, status, days_late) VALUES (2, 1, '2026-10-01', 10, 60000, 47000, 5, 10, 30, 0, 15, 'negotiating', NULL)")
    con.execute("INSERT INTO deals (customer_id, product_id, created, qty, list_price, unit_cost, discount_percent, advance_percent, payment_days, freebies_cost, "
                "margin_percent, status, days_late) VALUES (2, 1, '2026-10-02', 10, 60000, 47000, 5, 10, 30, 0, 15, 'won', NULL)")
    con.commit()
    after = customer_card.card(con, cid)
    assert after["won"] == before["won"] + 1 and after["lost"] == before["lost"]  # the negotiating deal is not counted
    assert len(after["unpaid"]) == len(before["unpaid"]) + 1 and after["unpaid"][-1]["balance"] == pytest.approx(10 * 60000 * 0.95 * 0.9)
    assert after["avg_days_late"] == pytest.approx(before["avg_days_late"])  # an unpaid deal has no delay yet


def test_an_unknown_customer_and_the_one_line_summary(con):
    with pytest.raises(KeyError):
        customer_card.card(con, 9999)
    text = customer_card.summary(customer_card.card(con, 2))
    assert text.startswith("Karnataka Agencies: won ") and "usual discount" in text and text.endswith("risk low on file.")


# ------------------------------------------------------------------------------------------------ A5

def test_fairness_moves_from_the_seller_to_the_buyer_as_the_discount_grows():
    s = scenario(budget=560000.0)  # a room of Rs 531,000 (11.5% off, the seller's margin limit) to Rs 558,000 (7% off, the buyer's budget)
    assert scoring.price_room(s) == (531000.0, 558000.0)
    shares = [scoring.fairness(Offer(10, 60000.0, d, 0, 45), s)["seller_share"] for d in (6, 7, 8, 9.25, 10.5, 11.5)]
    assert shares == sorted(shares, reverse=True) and shares[0] == shares[1] == 1.0 and shares[-1] == 0.0
    mid = scoring.fairness(Offer(10, 60000.0, 9.25, 0, 45), s)
    assert mid["score"] == pytest.approx(1.0, abs=0.01) and mid["band"] == "balanced"


@pytest.mark.parametrize("discount, band", [(5.0, "leans strongly to the seller"), (8.0, "leans to the seller"), (9.25, "balanced"),
                                            (10.5, "leans to the buyer"), (11.5, "leans strongly to the buyer")])
def test_the_bands(discount, band):
    assert scoring.fairness(Offer(10, 60000.0, discount, 0, 45), scenario(budget=560000.0))["band"] == band


def test_no_room_means_no_fairness_score():
    assert scoring.fairness(Offer(10, 60000.0, 5, 0, 45), scenario(customer_risk="high")) is None  # S6 wants 30% advance, B4 allows 20%
    assert scoring.fairness(Offer(10, 60000.0, 5, 0, 45), scenario(budget=300000.0)) is None


def test_the_score_is_zero_at_either_edge_and_never_outside_zero_to_one():
    s = scenario(budget=560000.0)
    for d in (0, 3, 6, 8, 10, 12, 20):
        f = scoring.fairness(Offer(10, 60000.0, d, 0, 45), s)
        assert 0.0 <= f["score"] <= 1.0 and 0.0 <= f["seller_share"] <= 1.0


# ------------------------------------------------------------------------------------------------ A4

OFFER = Offer(10, 60000.0, 8, 10, 45, 5000.0)


def test_rupees_use_indian_grouping():
    assert pdfs.rupees(552000) == "Rs 5,52,000" and pdfs.rupees(1234567) == "Rs 12,34,567" and pdfs.rupees(999) == "Rs 999" and pdfs.rupees(-1500) == "-Rs 1,500"


def test_the_quotation_carries_the_deal_record_and_nothing_private():
    s = scenario(one_time_fees=20000.0)
    data = pdfs.quotation_pdf(7, OFFER, s)
    assert data.startswith(b"%PDF")
    text = pdf_text(data)
    revenue = 10 * 60000 * 0.92  # 552,000
    for needle in ("Quotation Q-7", "Kaveri Tech", "Business laptop", "Rs 60,000", "8%", "Rs 55,200", "Rs 5,52,000", "Rs 20,000", "Rs 5,72,000",
                   "Rs 5,16,800", "45 days"):
        assert needle in text, needle
    assert revenue == 552000
    for secret in ("47,000", "margin", "Margin", "unit cost", "CONFIDENTIAL", str(int(s.budget))):
        assert secret not in text, secret


def test_the_deal_summary_has_the_private_figures_and_is_marked_confidential():
    s = scenario()
    ap = scoring.approval("seller", Offer(10, 60000.0, 8, 10, 45), s)
    text = pdf_text(pdfs.deal_summary_pdf(7, Offer(10, 60000.0, 8, 10, 45), s, ap, "A short explanation.", "balanced"))
    assert "CONFIDENTIAL" in text and "Deal summary, deal 7" in text and "Profit margin" in text and "13.5%" in text and "balanced" in text
    assert "A short explanation." in text and "green (auto approved)" in text


def test_a_quotation_without_fees_or_free_extras_omits_those_rows():
    text = pdf_text(pdfs.quotation_pdf(1, Offer(5, 42000.0, 0, 0, 30), scenario(list_price=42000.0)))
    assert "Free extras" not in text and "One-time fees" not in text and "Rs 2,10,000" in text


# ------------------------------------------------------------------------------------------------ A6

@pytest.mark.parametrize("lang", ["hi", "kn"])
@pytest.mark.parametrize("side, offer", [("seller", Offer(10, 60000.0, 8, 10, 45)), ("buyer", Offer(10, 60000.0, 8, 10, 45)), ("seller", Offer(10, 60000.0, 15, 0, 90, 3000.0))])
def test_the_fixed_text_uses_exactly_the_facts_numbers_and_the_right_script(lang, side, offer):
    s = scenario(budget=560000.0)
    ap = scoring.approval(side, offer, s)
    text = explain.template_in(lang, side, offer, s, ap)
    assert explain.is_grounded(text, explain.facts(side, offer, s, ap)) and explain.in_script(text, lang, 0.5)
    assert s.product_name in text


def test_each_decision_and_risk_has_its_own_words():
    s = scenario()
    seen = set()
    for offer, s in ((Offer(10, 60000.0, 8, 10, 45), s), (Offer(10, 60000.0, 5, 30, 45), scenario(customer_risk="high")), (Offer(10, 60000.0, 25, 0, 90), s)):  # approved, borderline, blocked
        ap = scoring.approval("seller", offer, s)
        seen.add((ap.status, explain.template_in("hi", "seller", offer, s, ap).splitlines()[-1], explain.template_in("kn", "seller", offer, s, ap).splitlines()[-1]))
    assert len(seen) == 3
    hs, ho = scenario(customer_risk="high"), Offer(10, 60000.0, 5, 30, 45)
    manager = explain.template_in("kn", "seller", ho, hs, scoring.approval("seller", ho, hs))
    assert "ಸೇಲ್ಸ್ ಮ್ಯಾನೇಜರ್" in manager


def test_a_model_translation_is_used_only_if_it_is_in_the_script_and_grounded():
    s, o = scenario(), Offer(10, 60000.0, 8, 10, 45)
    ap = scoring.approval("seller", o, s)
    fixed = explain.template_in("hi", "seller", o, s, ap)
    good = "यह सौदा 10 लैपटॉप का है, छूट 8% और अग्रिम 10% है। भुगतान 45 दिन में होगा और मार्जिन 13.5% है।"
    assert explain.explain_in("hi", "seller", o, s, ap, llm=lambda p, sys: good) == good
    devanagari_digits = "सौदा १० लैपटॉप का है, छूट ८% है और भुगतान ४५ दिन में।"
    assert explain.explain_in("hi", "seller", o, s, ap, llm=lambda p, sys: devanagari_digits) == devanagari_digits  # their digits are read as numbers
    assert explain.explain_in("hi", "seller", o, s, ap, llm=lambda p, sys: "This deal is fine, 8% off.") == fixed  # English is not a translation
    assert explain.explain_in("hi", "seller", o, s, ap, llm=lambda p, sys: "छूट 9% है और भुगतान 45 दिन में।") == fixed  # an invented number
    assert explain.explain_in("hi", "seller", o, s, ap, llm=lambda p, sys: (_ for _ in ()).throw(RuntimeError("down"))) == fixed
    assert explain.explain_in("hi", "seller", o, s, ap, use_llm=False) == fixed


def test_english_passes_through_and_other_languages_are_refused():
    s, o = scenario(), Offer(10, 60000.0, 8, 10, 45)
    ap = scoring.approval("seller", o, s)
    assert explain.explain_in("en", "seller", o, s, ap, use_llm=False) == explain.template_explanation("seller", o, s, ap)
    with pytest.raises(ValueError):
        explain.explain_in("fr", "seller", o, s, ap)
