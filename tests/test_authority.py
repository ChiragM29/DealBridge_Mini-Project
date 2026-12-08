"""The delegation of authority (authority.py): who signs off which deal, and in what order the paperwork follows."""
from datetime import date

import pytest

import authority
from tests.fakes import scenario
from tools import Offer


def deal(qty=10, list_price=60000.0, discount=8.0, advance=10.0, days=45):
    return Offer(qty, list_price, discount, advance, days, 0.0)


def roles(chain):
    return [step["role"] for step in chain]


# ------------------------------------------------------------------ the selling company

def test_a_small_safe_deal_with_a_low_risk_customer_needs_no_extra_signature():
    assert authority.seller_signoffs(deal(), scenario()) == []


@pytest.mark.parametrize("risk, days, needed", [("low", 60, False), ("medium", 30, False), ("medium", 45, True), ("high", 31, True)])
def test_the_credit_controller_signs_long_credit_to_a_risky_customer(risk, days, needed):
    chain = authority.seller_signoffs(deal(days=days), scenario(customer_risk=risk))
    assert ("credit_controller" in roles(chain)) is needed


def test_no_credit_question_when_everything_is_paid_in_advance():
    assert authority.seller_signoffs(deal(advance=100.0, days=60), scenario(customer_risk="high")) == []


def test_legal_reviews_a_deal_of_ten_lakh_and_the_director_signs_twenty_five_lakh():
    assert roles(authority.seller_signoffs(deal(qty=18), scenario())) == []  # 18 x 60,000 x 0.92 = 9.94 lakh
    assert roles(authority.seller_signoffs(deal(qty=19), scenario())) == ["legal_manager"]  # 10.49 lakh
    assert roles(authority.seller_signoffs(deal(qty=46), scenario())) == ["legal_manager", "director"]  # 25.39 lakh


def test_a_discount_of_ten_percent_or_more_goes_to_the_director():
    chain = authority.seller_signoffs(deal(discount=10.0), scenario())
    assert roles(chain) == ["director"] and chain[0]["rule"] == "DOA-S4" and "10%" in chain[0]["reason"]
    assert authority.seller_signoffs(deal(discount=9.5), scenario()) == []


def test_the_seller_chain_runs_credit_then_legal_then_director():
    chain = authority.seller_signoffs(deal(qty=50, discount=11.0, days=60), scenario(customer_risk="high"))
    assert roles(chain) == ["credit_controller", "legal_manager", "director"]
    assert all(step["status"] == "waiting" and step["by"] is None for step in chain)


# ------------------------------------------------------------------ the buying company

def test_the_buyer_signs_by_value():
    small = deal(qty=3)  # 1.66 lakh
    assert authority.buyer_signoffs(small, scenario()) == []
    assert roles(authority.buyer_signoffs(deal(), scenario())) == ["purchase_manager"]  # 5.52 lakh
    assert roles(authority.buyer_signoffs(deal(qty=28), scenario())) == ["purchase_manager", "finance_head"]  # 15.46 lakh


def test_one_time_fees_count_towards_the_buyers_limits():
    s = scenario(one_time_fees=60000.0)
    assert roles(authority.buyer_signoffs(deal(qty=3), s)) == ["purchase_manager"]  # 1.66 + 0.6 lakh


def test_the_finance_head_is_not_asked_twice():
    assert roles(authority.buyer_signoffs(deal(qty=28), scenario(), finance_head_decided=True)) == ["purchase_manager"]


def test_requisitions_need_the_purchase_manager_and_big_ones_the_finance_head():
    assert authority.requisition_approvers(14_99_999) == ["purchase_manager"]
    assert authority.requisition_approvers(15_00_000) == ["purchase_manager", "finance_head"]


# ------------------------------------------------------------------ chains and the paperwork

def test_a_chain_is_signed_in_order_and_one_refusal_ends_it():
    chain = [{"role": "a", "status": "waiting"}, {"role": "b", "status": "waiting"}]
    assert authority.chain_state([]) == "none" and authority.chain_state(chain) == "waiting"
    assert authority.next_signoff(chain)["role"] == "a"
    chain[0]["status"] = "approved"
    assert authority.next_signoff(chain)["role"] == "b"
    chain[1]["status"] = "rejected"
    assert authority.chain_state(chain) == "rejected" and authority.next_signoff(chain) is None
    chain[1]["status"] = "approved"
    assert authority.chain_state(chain) == "approved"


def test_document_numbers_follow_the_deal_and_the_year():
    assert authority.doc_number("PO", 42, date(2026, 12, 3)) == "PO/2026/00042"


def test_the_steps_after_the_signoffs_come_in_order():
    done = {"purchase_order": {}, "sales_order": {}}
    assert [s.key for s in authority.steps_ready(done)] == ["invoice", "goods_received"]
    done.update(invoice={}, goods_received={})
    assert [s.key for s in authority.steps_ready(done)] == ["payment_released"]
    done["payment_released"] = {}
    assert [(s.key, s.role) for s in authority.steps_ready(done)] == [("payment_received", "accounts_receivable")]
    assert {s.role for s in authority.STEPS if s.role} == {"accounts_receivable", "stores", "accounts_payable"}
