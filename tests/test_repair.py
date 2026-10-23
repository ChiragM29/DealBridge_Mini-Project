import random

import pytest

import rules
import tools
from rules import (BuyerPolicy, SellerPolicy, check_buyer_offer, check_seller_offer, repair_buyer_offer,
                   repair_seller_offer)
from tools import Offer

COST = 47000


def seller_offer(**changes):
    base = dict(qty=10, list_price=60000, discount_percent=8, advance_percent=0, payment_days=30)
    base.update(changes)
    return Offer(**base)


def test_allowed_offer_is_returned_unchanged():
    o = seller_offer()
    assert repair_seller_offer(o, COST, "low") == o


@pytest.mark.parametrize("changes, risk", [
    (dict(discount_percent=25), "low"),
    (dict(payment_days=120), "low"),
    (dict(advance_percent=0), "high"),
    (dict(freebies_cost=100_000), "low"),
    (dict(qty=100, discount_percent=0), "low"),  # unpaid amount over the limit
    (dict(discount_percent=14, payment_days=60), "medium"),  # margin too low
    (dict(discount_percent=12, payment_days=90, advance_percent=0, freebies_cost=30_000), "high"),
])
def test_repaired_seller_offer_passes_every_rule(changes, risk):
    fixed = repair_seller_offer(seller_offer(**changes), COST, risk)
    assert fixed is not None
    assert check_seller_offer(fixed, COST, risk) == []


def test_repair_only_moves_what_it_has_to():
    fixed = repair_seller_offer(seller_offer(discount_percent=20), COST, "low")
    assert fixed.discount_percent <= 12 and fixed.payment_days == 30 and fixed.advance_percent == 0


def test_exposure_repair_uses_the_smallest_advance():
    fixed = repair_seller_offer(seller_offer(qty=100, discount_percent=0), COST, "low")
    assert fixed.advance_percent == 17  # 60,00,000 deal, limit 50,00,000 -> at least 16.7%


def test_repair_fuzz_always_returns_an_allowed_offer():
    rng = random.Random(1)
    for _ in range(300):
        o = Offer(rng.randint(1, 150), rng.choice([12000, 60000, 150000]), rng.uniform(0, 40),
                  rng.uniform(0, 100), rng.randint(0, 200), rng.uniform(0, 50_000))
        risk = rng.choice(rules.RISK_LEVELS)
        fixed = repair_seller_offer(o, 0.8 * o.list_price, risk)
        assert fixed is None or check_seller_offer(fixed, 0.8 * o.list_price, risk) == []


def test_unfixable_seller_offer_returns_none():
    # unit cost above list price: no discount level can reach the minimum margin
    assert repair_seller_offer(seller_offer(), 70000, "low") is None


# ----------------------------------------------------------------- buyer side

def buyer_offer(**changes):
    base = dict(qty=10, list_price=60000, discount_percent=5, advance_percent=10, payment_days=60)
    base.update(changes)
    return Offer(**base)


def test_buyer_repair_fixes_payment_terms():
    fixed = repair_buyer_offer(buyer_offer(advance_percent=50, payment_days=10), 1_000_000, "low")
    assert fixed.advance_percent == 20 and fixed.payment_days == 45
    assert check_buyer_offer(fixed, 1_000_000, "low") == []


def test_buyer_repair_asks_for_the_discount_that_meets_the_budget():
    # list value 6,00,000; budget 5,40,000 -> at least 10% discount
    fixed = repair_buyer_offer(buyer_offer(discount_percent=0), 540_000, "low")
    assert fixed.discount_percent == 10
    assert tools.revenue(fixed) <= 540_000


def test_buyer_repair_returns_none_when_it_cannot_help():
    assert repair_buyer_offer(buyer_offer(), 1_000_000, "high") is None  # vendor not allowed
    assert repair_buyer_offer(buyer_offer(), 200_000, "low") is None  # would need a 66% discount
    assert repair_buyer_offer(buyer_offer(), 50_000, "low", one_time_fees=60_000) is None  # fees alone exceed budget


def test_buyer_repair_leaves_an_allowed_offer_alone():
    o = buyer_offer()
    assert repair_buyer_offer(o, 1_000_000, "low") == o


def test_buyer_repair_fuzz():
    rng = random.Random(2)
    for _ in range(300):
        o = Offer(rng.randint(1, 100), 60000, rng.uniform(0, 30), rng.uniform(0, 100), rng.randint(0, 120))
        budget = rng.uniform(100_000, 6_000_000)
        fixed = repair_buyer_offer(o, budget, rng.choice(["low", "medium"]))
        assert fixed is None or check_buyer_offer(fixed, budget, "low") == []


def test_thin_margin_drops_free_extras_before_cutting_the_discount():
    # 10% discount on a laptop with Rs 12,000 of free extras: margin is too low. Extras go first, the discount stays.
    o = seller_offer(discount_percent=10, freebies_cost=12_000, advance_percent=10, payment_days=45)
    assert check_seller_offer(o, COST, "medium") != []
    fixed = repair_seller_offer(o, COST, "medium")
    assert fixed.discount_percent == 10 and fixed.freebies_cost == 0
    assert check_seller_offer(fixed, COST, "medium") == []
