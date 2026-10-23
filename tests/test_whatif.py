import pytest

import tools
from rules import check_buyer_offer, check_seller_offer
from tests.fakes import scenario
from whatif import buyer_what_if, margin_curve, seller_what_if

S = scenario()  # low-risk customer, 10 laptops, list 60,000, unit cost 47,000, budget 5,40,000


def test_seller_numbers_match_the_hand_calculation():
    # 8% discount, 30 days, no advance: revenue 5,52,000, waiting cost 5,444, margin 13.87%
    w = seller_what_if(S, 8, 0, 30)
    assert w.revenue == pytest.approx(552_000)
    assert w.waiting_cost == pytest.approx(5_444.38, abs=0.01)
    assert w.profit == pytest.approx(76_555.62, abs=0.01)
    assert w.margin_percent == pytest.approx(13.87, abs=0.01)
    assert w.unpaid == pytest.approx(552_000)
    assert w.health.color == "green" and w.closest == w.offer


def test_a_bad_offer_is_red_and_comes_with_the_closest_allowed_offer():
    w = seller_what_if(S, 15, 0, 90)
    assert w.health.color == "red"
    assert w.closest is not None and check_seller_offer(w.closest, S.unit_cost, S.customer_risk) == []
    assert w.closest.discount_percent < 15 and w.closest_margin >= 10


def test_the_advance_slider_lowers_the_waiting_cost():
    low, high = seller_what_if(S, 8, 0, 60), seller_what_if(S, 8, 40, 60)
    assert high.waiting_cost < low.waiting_cost and high.margin_percent > low.margin_percent
    assert high.unpaid == pytest.approx(low.unpaid * 0.6)


def test_free_extras_reduce_profit():
    assert seller_what_if(S, 8, 0, 30, 10_000).profit == pytest.approx(seller_what_if(S, 8, 0, 30).profit - 10_000)


def test_invalid_slider_values_are_rejected():
    with pytest.raises(ValueError):
        seller_what_if(S, 100, 0, 30)
    with pytest.raises(ValueError):
        seller_what_if(S, 5, 120, 30)
    with pytest.raises(ValueError):
        seller_what_if(S, 5, 0, -1)


def test_margin_curve_falls_as_the_discount_rises_and_turns_red_before_the_end():
    curve = margin_curve(S, advance=0, days=30)
    margins = [p["margin"] for p in curve]
    assert margins == sorted(margins, reverse=True)
    assert curve[0]["discount"] == 0 and curve[-1]["discount"] == 20
    assert curve[0]["color"] == "green" and curve[-1]["color"] == "red"
    first_red = next(p["discount"] for p in curve if p["color"] == "red")
    assert 0 < first_red < 20


def test_curve_colours_agree_with_the_rule_checker():
    for p in margin_curve(S, advance=10, days=45)[::6]:
        broken = check_seller_offer(tools.Offer(S.qty, S.list_price, p["discount"], 10, 45), S.unit_cost, S.customer_risk)
        assert (p["color"] == "green") == (not broken)


# ----------------------------------------------------------------------- buyer

def test_buyer_total_and_budget_left():
    w = buyer_what_if(S, 10, 10, 45)  # 5,40,000 exactly the budget
    assert w.total_payable == pytest.approx(540_000) and w.budget_left == pytest.approx(0) and w.within_budget
    assert w.health.color == "green" and w.closest == w.offer


def test_buyer_over_budget_is_red_and_the_closest_offer_asks_for_more_discount():
    w = buyer_what_if(S, 4, 10, 45)  # 5,76,000
    assert not w.within_budget and w.budget_left == pytest.approx(-36_000) and w.health.color == "red"
    assert w.closest.discount_percent >= 10
    assert check_buyer_offer(w.closest, S.budget, S.vendor_risk) == []


def test_buyer_vendor_risk_changes_the_colour():
    assert buyer_what_if(scenario(vendor_risk="medium"), 10, 10, 45).health.color == "yellow"
    assert buyer_what_if(scenario(vendor_risk="high"), 10, 10, 45).health.color == "red"


def test_each_side_only_gets_its_own_private_figures():
    seller_fields, buyer_fields = set(vars(seller_what_if(S, 8, 0, 30))), set(vars(buyer_what_if(S, 8, 10, 45)))
    assert "budget_left" not in seller_fields and "margin_percent" not in buyer_fields
