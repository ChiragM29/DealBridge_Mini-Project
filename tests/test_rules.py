import pytest

from rules import BuyerPolicy, SellerPolicy, check_buyer_offer, check_seller_offer
from tools import Offer

COST = 47000


def seller(**changes):
    base = dict(qty=10, list_price=60000, discount_percent=8, advance_percent=0, payment_days=30)
    base.update(changes)
    return Offer(**base)


def rule_ids(violations):
    return {v.rule for v in violations}


# ---------------------------------------------------------------- seller rules

def test_safe_offer_has_no_violations():
    assert check_seller_offer(seller(), COST, "low") == []


def test_discount_above_limit():
    assert "max_discount" in rule_ids(check_seller_offer(seller(discount_percent=13), COST, "low"))


def test_discount_exactly_at_limit_is_allowed():
    assert "max_discount" not in rule_ids(check_seller_offer(seller(discount_percent=12), COST, "low"))


def test_low_margin_is_caught_together_with_discount():
    ids = rule_ids(check_seller_offer(seller(discount_percent=15), COST, "low"))
    assert {"max_discount", "min_margin"} <= ids


def test_long_payment_period_is_caught():
    ids = rule_ids(check_seller_offer(seller(payment_days=90), COST, "low"))
    assert "max_payment_days" in ids


def test_freebies_over_two_percent_of_value():
    value = 10 * 60000 * 0.92  # 5,52,000 ; 2% = 11,040
    assert "max_freebies" not in rule_ids(check_seller_offer(seller(freebies_cost=value * 0.02), COST, "low"))
    assert "max_freebies" in rule_ids(check_seller_offer(seller(freebies_cost=value * 0.03), COST, "low"))


@pytest.mark.parametrize("risk, advance, ok", [
    ("low", 0, True), ("medium", 10, False), ("medium", 15, True), ("high", 20, False), ("high", 30, True),
])
def test_required_advance_by_risk(risk, advance, ok):
    ids = rule_ids(check_seller_offer(seller(advance_percent=advance), COST, risk))
    assert ("required_advance" not in ids) is ok


def test_credit_exposure_limit_for_low_risk():
    # 100 units -> deal value 55,20,000 > 50,00,000 limit, nothing paid in advance
    ids = rule_ids(check_seller_offer(seller(qty=100), COST, "low"))
    assert "credit_exposure" in ids


def test_advance_can_bring_exposure_under_limit():
    ids = rule_ids(check_seller_offer(seller(qty=100, advance_percent=20), COST, "low"))
    assert "credit_exposure" not in ids


def test_high_risk_customer_without_advance_is_blocked_only_on_advance():
    assert rule_ids(check_seller_offer(seller(), COST, "high")) == {"required_advance"}


def test_violation_messages_are_readable():
    messages = [v.message for v in check_seller_offer(seller(discount_percent=15), COST, "low")]
    assert any("12%" in m for m in messages)
    assert all(m.endswith(")." ) for m in messages)  # each cites its policy rule, e.g. (S2).


def test_unknown_risk_level_is_rejected():
    with pytest.raises(ValueError):
        check_seller_offer(seller(), COST, "unknown")


def test_custom_policy_is_respected():
    strict = SellerPolicy(max_discount_percent=5)
    assert "max_discount" in rule_ids(check_seller_offer(seller(discount_percent=8), COST, "low", strict))


# ----------------------------------------------------------------- buyer rules

def buyer(**changes):
    base = dict(qty=10, list_price=60000, discount_percent=8, advance_percent=10, payment_days=60)
    base.update(changes)
    return Offer(**base)


def test_safe_purchase_has_no_violations():
    assert check_buyer_offer(buyer(), budget=1_000_000, vendor_risk="low") == []


def test_over_budget_includes_one_time_fees():
    # 5,52,000 goods + 60,000 fees = 6,12,000
    assert "budget" not in rule_ids(check_buyer_offer(buyer(), 700_000, "low", one_time_fees=60_000))
    assert "budget" in rule_ids(check_buyer_offer(buyer(), 600_000, "low", one_time_fees=60_000))


def test_payment_too_soon():
    assert "min_payment_days" in rule_ids(check_buyer_offer(buyer(payment_days=30), 1_000_000, "low"))


def test_advance_too_high():
    assert "max_advance" in rule_ids(check_buyer_offer(buyer(advance_percent=30), 1_000_000, "low"))


def test_high_risk_vendor_is_blocked():
    assert rule_ids(check_buyer_offer(buyer(), 1_000_000, "high")) == {"vendor_risk"}


def test_buyer_reports_all_problems_at_once():
    ids = rule_ids(check_buyer_offer(buyer(payment_days=10, advance_percent=50), 100, "high"))
    assert ids == {"budget", "min_payment_days", "max_advance", "vendor_risk"}


def test_custom_buyer_policy():
    lenient = BuyerPolicy(min_payment_days=15)
    assert check_buyer_offer(buyer(payment_days=20), 1_000_000, "low", policy=lenient) == []
