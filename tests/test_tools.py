import pytest

import tools
from tools import Offer

# Worked example, checked by hand:
# 50 units, list 60,000, 15% discount -> net 51,000 -> revenue 25,50,000
# goods cost 50 x 47,000 = 23,50,000
# waiting 90 days on the full amount at 12%/year = 25,50,000 x 0.12 x 90/365 = 75,452.05
# profit = 25,50,000 - 23,50,000 - 75,452.05 = 1,24,547.95  -> margin 4.884%
RATE = 12.0
COST = 47000


def example(**changes):
    base = dict(qty=50, list_price=60000, discount_percent=15, advance_percent=0, payment_days=90)
    base.update(changes)
    return Offer(**base)


def test_net_price_and_revenue():
    o = example()
    assert tools.net_unit_price(o) == pytest.approx(51000)
    assert tools.revenue(o) == pytest.approx(2_550_000)


def test_financing_cost_hand_calculation():
    assert tools.financing_cost(example(), RATE) == pytest.approx(75_452.05, abs=0.01)


def test_profit_and_margin_hand_calculation():
    assert tools.profit(example(), COST, RATE) == pytest.approx(124_547.95, abs=0.01)
    assert tools.margin_percent(example(), COST, RATE) == pytest.approx(4.884, abs=0.001)


def test_advance_reduces_waiting_cost():
    o = example(advance_percent=30)
    assert tools.credit_exposure(o) == pytest.approx(1_785_000)
    assert tools.financing_cost(o, RATE) == pytest.approx(75_452.05 * 0.7, abs=0.01)


def test_zero_payment_days_has_no_financing_cost():
    assert tools.financing_cost(example(payment_days=0), RATE) == 0


def test_freebies_reduce_profit():
    plain = tools.profit(example(), COST, RATE)
    with_freebies = tools.profit(example(freebies_cost=10_000), COST, RATE)
    assert plain - with_freebies == pytest.approx(10_000)


def test_longer_payment_never_improves_margin():
    margins = [tools.margin_percent(example(payment_days=d), COST, RATE) for d in (0, 30, 60, 90)]
    assert margins == sorted(margins, reverse=True)


@pytest.mark.parametrize("bad", [
    dict(qty=0), dict(list_price=0), dict(discount_percent=100), dict(discount_percent=-1),
    dict(advance_percent=101), dict(payment_days=-5), dict(freebies_cost=-1),
])
def test_offer_rejects_invalid_values(bad):
    with pytest.raises(ValueError):
        example(**bad)


def test_profit_rejects_bad_cost_or_rate():
    with pytest.raises(ValueError):
        tools.profit(example(), 0, RATE)
    with pytest.raises(ValueError):
        tools.financing_cost(example(), -1)


# ---------------------------------------------------------------- buyer side

def test_total_cost_matches_hand_calculation():
    # (10 x 1000) + 500 one-time + (100/month x 12 x 2 years = 2,400) = 12,900 ; +18% tax = 15,222
    got = tools.total_cost(1000, 10, one_time_fees=500, recurring_fee=100, billing="monthly", years=2, tax_percent=18)
    assert got == pytest.approx(15_222)


def test_monthly_and_yearly_quotes_become_comparable():
    monthly = tools.total_cost(0, 1, recurring_fee=100, billing="monthly", years=1)
    yearly = tools.total_cost(0, 1, recurring_fee=1200, billing="yearly", years=1)
    assert monthly == yearly == 1200


def test_hidden_fee_changes_which_quote_is_cheaper():
    a = tools.total_cost(1000, 10)  # cheaper headline price? no: 10,000
    b = tools.total_cost(900, 10, one_time_fees=2000)  # 9,000 + 2,000 hidden fee = 11,000
    assert a < b


def test_total_cost_rejects_bad_input():
    with pytest.raises(ValueError):
        tools.total_cost(1000, 10, billing="weekly")
    with pytest.raises(ValueError):
        tools.total_cost(1000, 0)
    with pytest.raises(ValueError):
        tools.total_cost(-1, 5)
