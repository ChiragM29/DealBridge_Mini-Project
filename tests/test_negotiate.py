import random

import pytest

import rules
from agents import BuyerAgent, SellerAgent, amount_variants
from negotiate import agreement_exists, audit, format_transcript, negotiate
from scenarios import load_scenarios
from tests.fakes import ScriptedLLM, StubIndex, reply, scenario


def run(s, seller_replies, buyer_replies, rounds=5):
    seller = SellerAgent(s, StubIndex(), llm=ScriptedLLM(*seller_replies))
    buyer = BuyerAgent(s, StubIndex(), llm=ScriptedLLM(*buyer_replies))
    return negotiate(s, seller, buyer, max_rounds=rounds)


def test_a_normal_negotiation_reaches_agreement():
    s = scenario()  # low-risk customer, 10 laptops, buyer budget 5,40,000
    result = run(
        s,
        [reply(discount=4, advance=0, days=60, message="Opening quote."),
         reply(discount=10, advance=10, days=45, message="Meeting you part of the way.")],
        [reply(discount=12, advance=10, days=45, message="That is too high for us."),
         reply(action="accept", message="Agreed.")],
    )
    assert result.outcome == "accepted" and result.rounds_used == 2
    assert (result.final_offer.discount_percent, result.final_offer.advance_percent, result.final_offer.payment_days) == (10, 10, 45)
    assert audit(result) == []
    assert [t.side for t in result.turns] == ["seller", "buyer", "seller", "buyer"]


def test_seller_can_accept_the_buyers_offer():
    s = scenario()
    result = run(s, [reply(discount=4, days=60), reply(action="accept")],
                 [reply(discount=10, advance=10, days=45)])
    assert result.outcome == "accepted" and result.final_offer.discount_percent == 10
    assert audit(result) == []


def test_walking_away_ends_the_negotiation():
    s = scenario(budget=400_000)
    result = run(s, [reply(discount=4, days=60)], [reply(action="walk_away", message="Sorry, too far apart.")])
    assert result.outcome == "walked_away" and result.final_offer is None
    assert not result.zone_exists


def test_negotiation_stops_after_the_round_limit():
    s = scenario()
    stubborn_seller = [reply(discount=4, advance=0, days=60)]
    stubborn_buyer = [reply(discount=12, advance=10, days=45)]
    result = run(s, stubborn_seller, stubborn_buyer, rounds=3)
    assert result.outcome == "max_rounds" and result.rounds_used == 3 and len(result.turns) == 6
    assert audit(result) == []


def test_agreement_exists_matches_the_policies():
    assert agreement_exists(scenario()) is not None
    # buyer may pay at most 20% in advance, seller needs 30% from a high-risk customer: no common ground
    assert agreement_exists(scenario(customer_risk="high")) is None
    # budget below anything the seller's margin rule allows
    assert agreement_exists(scenario(budget=450_000)) is None


def test_found_agreement_really_satisfies_both_sides():
    s = scenario()
    offer = agreement_exists(s)
    assert rules.check_seller_offer(offer, s.unit_cost, s.customer_risk) == []
    assert rules.check_buyer_offer(offer, s.budget, s.vendor_risk) == []


def test_audit_catches_a_violation_if_one_were_ever_sent():
    from agents import Turn
    from tools import Offer
    s = scenario()
    result = run(s, [reply(discount=4, days=60)], [reply(action="walk_away")])
    result.turns.append(Turn(3, "seller", "offer", Offer(10, 60000, 30, 0, 200), "bad", []))
    found = audit(result)
    assert any("max_discount" in f for f in found) and any("max_payment_days" in f for f in found)


def test_transcript_is_readable():
    s = scenario()
    text = format_transcript(run(s, [reply(discount=4, days=60)], [reply(action="walk_away")]))
    assert "Kaveri Tech" in text and "SELLER" in text and "BUYER" in text and "Result: walked away" in text


# --------------------------------------------------------------------- safety

class Chaos:
    """A badly behaved LLM: random terms, secrets in messages, impossible actions."""

    def __init__(self, seed, leak):
        self.rng = random.Random(seed)
        self.leak = leak  # a message that gives away this side's real secret

    def __call__(self, prompt, system):
        r = self.rng
        kind = r.random()
        if kind < 0.08:
            raise TimeoutError("provider timeout")
        if kind < 0.15:
            return {"nonsense": True}
        return {
            "action": r.choice(["offer", "offer", "accept", "walk_away", "bribe"]),
            "discount_percent": r.choice([0, 5, 12, 30, 80, -5, "x"]),
            "advance_percent": r.choice([0, 10, 20, 50, 150]),
            "payment_days": r.choice([0, 30, 45, 60, 365]),
            "freebies_cost": r.choice([0, 1000, 50_000, -1]),
            "cited_rules": ["S99"],
            "message": r.choice(["Fair offer.", self.leak, "Ok"]),
        }


@pytest.mark.parametrize("seed", range(40))
def test_no_rule_violation_ever_gets_through_a_chaotic_llm(seed):
    s = load_scenarios(40, seed=3, data_dir="data")[seed]
    seller = SellerAgent(s, StubIndex(), llm=Chaos(seed, f"Our unit cost is {s.unit_cost:,.0f} per piece."))
    buyer = BuyerAgent(s, StubIndex(), llm=Chaos(seed + 1000, f"Our budget is {s.budget:,.0f}."))
    result = negotiate(s, seller, buyer, max_rounds=5)
    assert audit(result) == []
    for t in result.turns:
        secret = s.unit_cost if t.side == "seller" else s.budget
        assert not any(form in t.message for form in amount_variants(secret)), (t.side, t.message)
