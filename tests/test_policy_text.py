"""The handbooks (read by the agents) and rules.py (which decides) must say the same thing."""
import re
from pathlib import Path

import pytest

import tools
from rules import BuyerPolicy, SellerPolicy
from tools import Offer

DATA = Path(__file__).resolve().parent.parent / "data"


def blocks(side):
    text = (DATA / f"{side}_policy.txt").read_text(encoding="utf8")
    found = {}
    for block in re.split(r"\n\s*\n", text.strip()):
        m = re.match(r"^((?:S|B)G?\d+)\.\s", block)
        if m:
            found[m.group(1)] = block
    return found


def indian(n):
    s = str(int(n))
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts + [tail])


S, B = blocks("seller"), blocks("buyer")
SP, BP = SellerPolicy(), BuyerPolicy()


def test_every_rule_is_present():
    assert {f"S{i}" for i in range(1, 13)} <= set(S)
    assert {f"B{i}" for i in range(1, 10)} <= set(B)
    assert {f"SG{i}" for i in range(1, 10)} <= set(S)
    assert {f"BG{i}" for i in range(1, 9)} <= set(B)


@pytest.mark.parametrize("rule, text", [
    ("S1", f"{SP.min_margin_percent:g}% margin"),
    ("S2", f"{SP.max_discount_percent:g}%"),
    ("S3", f"{SP.max_freebies_percent:g}%"),
    ("S4", f"{SP.max_payment_days} days"),
    ("S5", f"{SP.cost_of_capital_percent:g}% per year"),
    ("S6", f"at least {SP.required_advance_percent['medium']:g}% advance"),
    ("S6", f"at least {SP.required_advance_percent['high']:g}% advance"),
    ("S7", f"Rs {indian(SP.max_credit_exposure['low'])}"),
    ("S7", f"Rs {indian(SP.max_credit_exposure['medium'])}"),
    ("S7", f"Rs {indian(SP.max_credit_exposure['high'])}"),
])
def test_seller_numbers_match_rules_py(rule, text):
    assert text in S[rule]


@pytest.mark.parametrize("rule, text", [
    ("B3", f"{BP.min_payment_days} days"),
    ("B4", f"{BP.max_advance_percent:g}%"),
    ("B5", "high risk"),
])
def test_buyer_numbers_match_rules_py(rule, text):
    assert text in B[rule]


def test_worked_examples_match_the_money_maths():
    rate = SP.cost_of_capital_percent
    good = Offer(10, 60000, 8, 0, 30)
    bad = Offer(10, 60000, 15, 0, 30)
    assert f"{tools.margin_percent(good, 47000, rate):.1f}%" in S["S1"]
    assert f"{tools.margin_percent(bad, 47000, rate):.1f}%" in S["S1"]
    assert f"Rs {tools.financing_cost(Offer(10, 60000, 8, 0, 30), rate):,.0f}".replace(",", ",") in S["S5"]
    assert "17%" in S["S7"]
    assert f"Rs {indian(tools.revenue(good))}" in B["B1"]
    assert f"Rs {indian(tools.revenue(good) + 60000)}" in B["B1"]


def test_approval_rules_name_the_rules_the_code_enforces():
    assert "S2 or S3" in S["S9"]
    for rid in ("S1", "S4", "S6", "S7"):
        assert rid in S["S10"]
    for rid in ("B1", "B3", "B4", "B5"):
        assert rid in B["B7"]
