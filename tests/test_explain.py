import re

from explain import explain_deal, facts, is_grounded, template_explanation
from scoring import approval
from tests.fakes import scenario
from tools import Offer

S = scenario()


def offer(**changes):
    base = dict(qty=10, list_price=60000, discount_percent=10, advance_percent=10, payment_days=45)
    base.update(changes)
    return Offer(**base)


def test_seller_facts_show_margin_but_never_the_buyers_budget():
    text = "\n".join(facts("seller", offer(), S, approval("seller", offer(), S)))
    assert "Profit margin" in text and "Rs 540,000" in text  # the deal value, not the budget label
    assert "budget" not in text.lower()


def test_buyer_facts_show_the_budget_but_never_the_sellers_cost_or_margin():
    text = "\n".join(facts("buyer", offer(), S, approval("buyer", offer(), S)))
    assert "approved budget" in text and "within the budget" in text
    assert "margin" not in text.lower() and "47,000" not in text and "470,000" not in text


def test_decision_line_matches_the_approval_status():
    green = "\n".join(facts("seller", offer(), S, approval("seller", offer(), S)))
    assert "approved automatically" in green
    yellow_s = scenario(vendor_risk="medium")
    yellow = "\n".join(facts("buyer", offer(), yellow_s, approval("buyer", offer(), yellow_s)))
    assert "Finance Head must approve" in yellow
    red_offer = offer(discount_percent=15, payment_days=90)
    red = "\n".join(facts("seller", red_offer, S, approval("seller", red_offer, S)))
    assert "blocked" in red and "A safer offer" in red


def test_good_llm_text_is_used():
    ap = approval("seller", offer(), S)
    text = "This is a safe deal at a 10% discount with payment in 45 days, so no approval is needed."
    assert explain_deal("seller", offer(), S, ap, llm=lambda p, system: text) == text


def test_llm_text_with_an_invented_number_is_replaced_by_the_template():
    ap = approval("seller", offer(), S)
    made_up = "This deal earns a 25% margin and is safe."
    assert explain_deal("seller", offer(), S, ap, llm=lambda p, system: made_up) == template_explanation("seller", offer(), S, ap)


def test_llm_failure_or_empty_text_falls_back_to_the_template():
    ap = approval("seller", offer(), S)
    expected = template_explanation("seller", offer(), S, ap)

    def broken(p, system):
        raise TimeoutError("down")

    assert explain_deal("seller", offer(), S, ap, llm=broken) == expected
    assert explain_deal("seller", offer(), S, ap, llm=lambda p, system: "   ") == expected


def test_grounding_check_handles_commas_and_decimals():
    fact_lines = ["Deal value Rs 540,000. Margin 11.6%."]
    assert is_grounded("The deal is worth Rs 540,000 with a margin of 11.6%.", fact_lines)
    assert not is_grounded("The deal is worth Rs 450,000.", fact_lines)


def test_prompt_given_to_the_llm_contains_only_this_sides_facts():
    seen = []
    ap = approval("buyer", offer(), S)
    explain_deal("buyer", offer(), S, ap, llm=lambda p, system: seen.append(p) or "Safe deal.")
    assert "Finance Head" in seen[0] and "margin" not in seen[0].lower()
    assert not re.search(r"47,?000", seen[0])
