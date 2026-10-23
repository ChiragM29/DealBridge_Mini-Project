import pytest

from scoring import (approval, buyer_health, deal_color, is_borderline_for_seller, seller_health, side_health,
                     worst_color)
from tests.fakes import scenario
from tools import Offer

S = scenario()  # low-risk customer, 10 laptops, list 60,000, cost 47,000, budget 5,40,000


def offer(**changes):
    base = dict(qty=10, list_price=60000, discount_percent=8, advance_percent=10, payment_days=45)
    base.update(changes)
    return Offer(**base)


# --------------------------------------------------------------- seller colours

def test_safe_deal_is_green_for_a_low_risk_customer():
    h = seller_health(offer(), S.unit_cost, "low")
    assert h.color == "green" and h.approver is None


def test_discount_over_the_limit_only_is_yellow_and_goes_to_the_sales_manager():
    # a high-margin product so that only the 12% discount rule (S2) is broken
    o = offer(discount_percent=13, advance_percent=0, payment_days=30)
    h = seller_health(o, 40000, "low")
    assert (h.color, h.approver) == ("yellow", "Sales Manager")
    assert any("S2" in r for r in h.reasons)


def test_free_extras_over_the_limit_only_is_yellow():
    h = seller_health(offer(freebies_cost=40_000), S.unit_cost, "low")  # 40,000 is over 2% of the deal value
    assert h.color in ("yellow", "red")
    only_s3 = seller_health(offer(freebies_cost=11_500, discount_percent=8), 40000, "low")
    assert only_s3.color == "yellow"


@pytest.mark.parametrize("changes, risk", [
    (dict(discount_percent=15), "low"),  # margin too low (S1)
    (dict(payment_days=90), "low"),  # S4
    (dict(advance_percent=0), "high"),  # S6
    (dict(qty=100, discount_percent=0, advance_percent=0), "low"),  # S7
])
def test_margin_payment_advance_and_exposure_breaks_are_red(changes, risk):
    assert seller_health(offer(**changes), S.unit_cost, risk).color == "red"


def test_red_wins_when_a_red_and_a_yellow_rule_are_both_broken():
    h = seller_health(offer(discount_percent=20, payment_days=90), S.unit_cost, "low")
    assert h.color == "red" and len(h.reasons) >= 2


def test_compliant_deal_for_a_high_risk_customer_is_yellow_not_green():
    h = seller_health(offer(advance_percent=30, payment_days=30, discount_percent=5), S.unit_cost, "high")
    assert (h.color, h.approver) == ("yellow", "Sales Manager")


def test_borderline_detection():
    assert is_borderline_for_seller(offer(discount_percent=13, advance_percent=0, payment_days=30),
                                    scenario(unit_cost=40000.0))
    assert not is_borderline_for_seller(offer(), S)
    assert not is_borderline_for_seller(offer(payment_days=90), S)


# ---------------------------------------------------------------- buyer colours

def test_buyer_green_yellow_red():
    ok = offer(discount_percent=10)
    assert buyer_health(ok, S.budget, "low").color == "green"
    h = buyer_health(ok, S.budget, "medium")
    assert (h.color, h.approver) == ("yellow", "Finance Head")
    assert buyer_health(offer(discount_percent=2), S.budget, "low").color == "red"  # over budget
    assert buyer_health(ok, S.budget, "high").color == "red"  # blocked vendor


# ------------------------------------------------------------------- approvals

def test_green_is_approved_automatically():
    a = approval("seller", offer(), S)
    assert (a.status, a.suggestion) == ("auto_approved", None)


def test_yellow_goes_to_a_manager():
    a = approval("seller", offer(discount_percent=13, advance_percent=0, payment_days=30), scenario(unit_cost=40000.0))
    assert a.status == "needs_manager" and a.health.approver == "Sales Manager"


def test_red_is_blocked_and_a_safer_offer_is_suggested():
    a = approval("seller", offer(discount_percent=15, payment_days=90), S)
    assert a.status == "blocked"
    assert a.suggestion is not None and seller_health(a.suggestion, S.unit_cost, "low").color == "green"
    b = approval("buyer", offer(discount_percent=2, advance_percent=50), S)
    assert b.status == "blocked" and buyer_health(b.suggestion, S.budget, "low").color == "green"


def test_blocked_buyer_offer_with_an_unusable_vendor_has_no_suggestion():
    assert approval("buyer", offer(), scenario(vendor_risk="high")).suggestion is None


def test_deal_colour_is_the_worse_of_both_sides():
    assert worst_color("green", "yellow", "red") == "red"
    assert deal_color(offer(discount_percent=10), S) == "green"
    assert deal_color(offer(discount_percent=10), scenario(vendor_risk="medium")) == "yellow"
    assert deal_color(offer(discount_percent=2), S) == "red"


def test_unknown_side_is_rejected():
    with pytest.raises(ValueError):
        side_health("manager", offer(), S)
