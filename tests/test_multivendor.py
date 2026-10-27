"""B4: one purchase quoted by several vendors, negotiated at once, and the vendor chosen by plain code."""
import random

import pandas as pd
import pytest

import rules
from agents import BuyerAgent, SellerAgent
from generate_data import make_vendors
from negotiate import (MultiResult, Result, VendorOutcome, allowed_quotes, audit_multi, best_possible, explain_choice, headline_pick, make_agents,
                       negotiate_multi, oracle_pick, quote_pick, random_pick, total_payable)
from scenarios import load_multi_scenarios, make_multi_scenario
from tests.fakes import ScriptedLLM, StubIndex, reply
from tools import Offer

LAPTOP = dict(list_price=60000.0, unit_cost=47000.0)


def vendor(vendor_id, name, risk="low", price=1.0, cost=1.0, delivery=0.0, install=0.0):
    return {"vendor_id": vendor_id, "name": name, "risk_level": risk, "price_factor": price, "cost_factor": cost,
            "delivery_fee_percent": delivery, "install_fee_percent": install}


def purchase(vendors, budget=560000.0, customer_risk="low", qty=10):
    return make_multi_scenario("Kaveri Tech", customer_risk, "Business laptop", qty, budget=budget, vendors=vendors, **LAPTOP)


class PerVendor:
    """A fake model that answers by vendor: each key is text that appears only in that vendor's prompts (its list price)."""

    def __init__(self, table):
        self.table = {k: list(v) for k, v in table.items()}
        self.calls = {k: 0 for k in table}
        self.prompts = []

    def __call__(self, prompt, system):
        self.prompts.append(prompt)
        for key, replies in self.table.items():
            if key in prompt:
                i = min(self.calls[key], len(replies) - 1)
                self.calls[key] += 1
                return replies[i]
        raise AssertionError("no scripted reply for this prompt")


def run(multi, sellers, buyers, rounds=5, **kw):
    agents = make_agents(multi, StubIndex(), StubIndex(), PerVendor(sellers), PerVendor(buyers), **kw)
    return negotiate_multi(multi, agents, max_rounds=rounds)


# ------------------------------------------------------------------------------ the vendors and the scenarios

def test_the_vendor_list_is_deterministic_and_has_every_risk_level():
    a, b = make_vendors(), make_vendors()
    assert a.equals(b) and len(a) == 9 and a["name"].is_unique
    assert set(a["risk_level"]) == {"low", "medium", "high"} and (a["risk_level"] == "high").sum() == 1
    assert a["price_factor"].between(0.94, 1.08).all() and a["cost_factor"].between(0.93, 1.02).all()


def test_a_vendor_with_a_low_list_price_tends_to_charge_more_fees():
    v = make_vendors()
    fees = v["delivery_fee_percent"] + v["install_fee_percent"]
    assert v["price_factor"].corr(fees) < -0.5  # the cheap headline price is the usual trap (B2)


def test_the_vendor_file_matches_the_generator():
    assert pd.read_csv("data/vendors.csv").equals(make_vendors())


def test_a_vendor_scenario_scales_the_reference_price_cost_and_fees():
    multi = purchase([vendor(1, "A", price=0.96, cost=0.95, delivery=2.0, install=1.0)])
    sc = multi.quotes[0].scenario
    assert sc.list_price == 57600.0 and sc.unit_cost == 44600 and sc.vendor_risk == "low"  # 47,000 x 0.95, rounded to the nearest 100
    assert sc.one_time_fees == round(57600 * 10 * 0.03, -2) == 17300.0
    assert multi.quotes[0].total_at_list == 576000 + 17300


def test_random_purchases_are_repeatable_and_the_budget_follows_the_quotes():
    a, b = load_multi_scenarios(8, seed=3), load_multi_scenarios(8, seed=3)
    assert a == b and all(len(m.quotes) == 3 for m in a)
    for m in a:
        cheapest = min(q.total_at_list for q in m.quotes)
        assert 0.93 * cheapest - 1000 <= m.budget <= 1.02 * cheapest + 1000
        assert len({q.scenario.budget for q in m.quotes}) == 1 and len({q.vendor_id for q in m.quotes}) == 3


# ------------------------------------------------------------------------------ the yardstick

def test_best_possible_is_allowed_by_both_sides_and_cannot_be_beaten_on_the_grid():
    s = purchase([vendor(1, "A", price=0.96, cost=0.95, delivery=2.0, install=1.0)]).quotes[0].scenario
    best = best_possible(s)
    assert best is not None and not rules.check_seller_offer(best, s.unit_cost, s.customer_risk) and not rules.check_buyer_offer(best, s.budget, s.vendor_risk, s.one_time_fees)
    for d2 in range(0, 25):
        for adv in range(0, 41, 5):
            for days in range(45, 61, 5):
                o = Offer(s.qty, s.list_price, d2 / 2, float(adv), days, 0.0)
                if not rules.check_seller_offer(o, s.unit_cost, s.customer_risk) and not rules.check_buyer_offer(o, s.budget, s.vendor_risk, s.one_time_fees):
                    assert total_payable(o, s) >= total_payable(best, s) - 0.005


def test_nothing_is_possible_when_the_policies_cannot_meet():
    high_risk_customer = purchase([vendor(1, "A")], customer_risk="high").quotes[0].scenario  # S6 wants 30% advance, B4 allows 20%
    assert best_possible(high_risk_customer) is None
    too_poor = purchase([vendor(1, "A")], budget=300000.0).quotes[0].scenario
    assert best_possible(too_poor) is None
    blocked = purchase([vendor(1, "A", risk="high")]).quotes[0].scenario
    assert best_possible(blocked) is None  # B5


def test_the_picks_a_buyer_could_make_without_negotiating():
    multi = purchase([vendor(1, "Cheap list", price=0.96, delivery=4.0, install=2.0), vendor(2, "Honest", price=1.0),
                      vendor(3, "Risky", risk="high", price=0.9)])
    assert headline_pick(multi).vendor_name == "Cheap list"  # the high-risk vendor's lower list price is ignored (B5)
    assert quote_pick(multi).vendor_name == "Honest"  # 576,000 + 34,600 against 600,000
    assert [q.vendor_name for q in allowed_quotes(multi)] == ["Cheap list", "Honest"]
    assert random_pick(multi, random.Random(0)).vendor_name in ("Cheap list", "Honest")
    assert oracle_pick(multi)[0].vendor_name in ("Cheap list", "Honest")


# ------------------------------------------------------------------------------ negotiating with all of them

def trap_purchase():
    """A has the lowest list price but 6% in fees; B has no fees. Both agree; B's total is lower. C is high risk and is never used."""
    return purchase([vendor(1, "A Cheap Headline", price=0.96, cost=0.95, delivery=4.0, install=2.0), vendor(2, "B No Fees", price=1.0, cost=0.95),
                     vendor(3, "C Risky", risk="high", price=0.9, cost=0.9)])


A_KEY, B_KEY = "Rs 57,600", "Rs 60,000"
SELLERS = {A_KEY: [reply(discount=5, days=60), reply(discount=10, days=60)], B_KEY: [reply(discount=4, days=60), reply(discount=8, days=60)]}
BUYERS = {A_KEY: [reply(discount=12, days=60), reply(action="accept")], B_KEY: [reply(discount=12, days=60), reply(action="accept")]}


def test_the_buyer_picks_the_lowest_total_cost_not_the_lowest_list_price():
    multi = trap_purchase()
    mr = run(multi, SELLERS, BUYERS)
    a, b, c = mr.outcomes
    assert (a.status, b.status) == ("agreed", "agreed") and c.blocked and c.status.startswith("not used")
    assert a.total_cost == 57600 * 0.9 * 10 + 34600 and b.total_cost == 60000 * 0.92 * 10  # 553,000 against 552,000
    assert mr.winner is b and [o.quote.vendor_name for o in mr.ranking] == ["B No Fees", "A Cheap Headline"]
    assert headline_pick(multi).vendor_name == "A Cheap Headline"  # what comparing list prices would have done
    assert audit_multi(mr) == [] and mr.turns == 8 and mr.rounds_used == 2
    text = explain_choice(mr)
    assert "Choose B No Fees" in text and "Rs 552,000" in text and "Rs 1,000 more" in text and "lowest list price belongs to A Cheap Headline" in text
    assert "C Risky" in text and "(B5)" in text


def test_a_vendor_that_is_not_allowed_is_not_negotiated_with():
    multi = trap_purchase()
    seller_llm, buyer_llm = PerVendor(SELLERS), PerVendor(BUYERS)
    agents = make_agents(multi, StubIndex(), StubIndex(), seller_llm, buyer_llm)
    assert agents[2] is None
    mr = negotiate_multi(multi, agents)
    assert not any("Rs 54,000" in p for p in seller_llm.prompts + buyer_llm.prompts)  # C's list price never appears in a prompt
    assert mr.outcomes[2].result is None and mr.outcomes[2].final_offer is None and mr.outcomes[2].total_cost is None


def test_a_tie_goes_to_the_longer_payment_period_then_the_smaller_advance():
    multi = purchase([vendor(1, "A", cost=0.95), vendor(2, "B", cost=0.9)])

    def ranked(offer_a, offer_b):
        results = [Result(q.scenario, "accepted", o, [], 1) for q, o in zip(multi.quotes, (offer_a, offer_b))]
        return [o.quote.vendor_name for o in MultiResult(multi, [VendorOutcome(q, r) for q, r in zip(multi.quotes, results)]).ranking]

    assert ranked(Offer(10, 60000.0, 8, 0, 45), Offer(10, 60000.0, 8, 0, 60)) == ["B", "A"]  # the same total cost: B lets us pay later
    assert ranked(Offer(10, 60000.0, 8, 10, 60), Offer(10, 60000.0, 8, 0, 60)) == ["B", "A"]  # then the smaller advance
    assert ranked(Offer(10, 60000.0, 9, 0, 45), Offer(10, 60000.0, 8, 0, 60)) == ["A", "B"]  # but a lower total cost always comes first


def test_a_vendor_whose_agreed_terms_break_a_buyer_rule_is_never_chosen():
    multi = purchase([vendor(1, "A", cost=0.95)])
    bad = VendorOutcome(multi.quotes[0], Result(multi.quotes[0].scenario, "accepted", Offer(10, 60000.0, 8, 0, 30), [], 1))  # pays after 30 days (B3)
    mr = MultiResult(multi, [bad])
    assert bad.status == "agreed, but breaks a buyer rule" and mr.winner is None


def test_vendors_that_do_not_agree_are_reported_and_nothing_is_chosen_when_none_does():
    multi = purchase([vendor(1, "A", cost=0.95), vendor(2, "B", cost=0.95)])  # the same list price, so one script answers for both
    mr = run(multi, {"Rs 60,000": [reply(discount=5, days=60)]}, {"Rs 60,000": [reply(action="walk_away", message="Too dear.")]})
    assert mr.winner is None and all(o.status == "no agreement (a side walked away)" for o in mr.outcomes)
    assert explain_choice(mr).startswith("No vendor could be agreed with inside our rules") and audit_multi(mr) == []


def test_a_medium_risk_vendor_can_win_but_the_finance_head_must_approve():
    multi = purchase([vendor(1, "Medium", risk="medium", cost=0.95), vendor(2, "Low", price=1.05, cost=0.95)])
    sellers = {"Rs 60,000": [reply(discount=8, days=60)], "Rs 63,000": [reply(discount=12, days=60)]}
    buyers = {"Rs 60,000": [reply(action="accept")], "Rs 63,000": [reply(action="accept")]}
    mr = run(multi, sellers, buyers)
    assert mr.winner.quote.vendor_name == "Medium" and mr.winner.approval.status == "needs_manager"
    assert "Finance Head must approve" in explain_choice(mr)


def test_every_offer_still_goes_through_the_rule_gate():
    multi = trap_purchase()
    sellers = {A_KEY: [reply(discount=30, days=200)] * 3, B_KEY: [reply(discount=30, days=200)] * 3}  # nonsense offers, all against the rules
    mr = run(multi, sellers, BUYERS)
    assert audit_multi(mr) == []  # the gate replaced them with the closest allowed offers
    assert mr.fallbacks > 0


# ------------------------------------------------------------------------------ what each buyer knows about the others

def buyer_prompts(llm):
    return [p for p in llm.prompts if "Vendor list price" in p]


def test_the_buyer_hears_about_a_lower_quote_but_only_after_another_vendor_has_quoted():
    multi = purchase([vendor(1, "Alpha Traders", price=1.0, cost=0.95), vendor(2, "Beta Traders", price=1.02, cost=0.95)])
    seller_llm = PerVendor({"Rs 60,000": [reply(discount=5, days=60)], "Rs 61,200": [reply(discount=5, days=60)]})
    buyer_llm = PerVendor({"Rs 60,000": [reply(discount=12, days=60)], "Rs 61,200": [reply(discount=12, days=60)]})
    negotiate_multi(multi, make_agents(multi, StubIndex(), StubIndex(), seller_llm, buyer_llm), max_rounds=2)
    prompts = buyer_prompts(buyer_llm)
    first_a = next(p for p in prompts if "Rs 60,000" in p)
    first_b = next(p for p in prompts if "Rs 61,200" in p)
    assert "other vendors" not in first_a  # Alpha is the first to speak: nobody else has quoted
    assert "other vendors" in first_b and "never name the other vendor" in first_b
    assert "Rs 570,000" in first_b  # Alpha's quote: 5% off 600,000, no fees; the amount only
    assert not any("Alpha" in p or "Beta" in p for p in prompts)  # a vendor's name never reaches another vendor's prompt (or any buyer prompt)


def test_the_buyer_may_not_repeat_another_vendors_figures():
    multi = purchase([vendor(1, "A", price=1.0, cost=0.95), vendor(2, "B", price=1.02, cost=0.95)])
    seller_llm = PerVendor({"Rs 60,000": [reply(discount=5, days=60)], "Rs 61,200": [reply(discount=5, days=60)]})
    leak = reply(discount=12, days=60, message="Another vendor quotes Rs 570,000 so you must lower yours.")
    clean = reply(discount=12, days=60, message="We hold a lower quote, so please improve.")
    buyer_llm = PerVendor({"Rs 60,000": [clean], "Rs 61,200": [leak, clean]})
    mr = negotiate_multi(multi, make_agents(multi, StubIndex(), StubIndex(), seller_llm, buyer_llm), max_rounds=1)
    b_turn = [t for t in mr.outcomes[1].result.turns if t.side == "buyer"][0]
    assert b_turn.attempts[0]["problems"] and "570,000" in b_turn.attempts[0]["problems"][0]
    assert not b_turn.attempts[1]["problems"] and b_turn.message == "We hold a lower quote, so please improve."


def test_prices_are_not_shared_when_the_buyer_is_told_not_to():
    multi = purchase([vendor(1, "A", cost=0.95), vendor(2, "B", price=1.02, cost=0.95)])
    seller_llm = PerVendor({"Rs 60,000": [reply(discount=5, days=60)], "Rs 61,200": [reply(discount=5, days=60)]})
    buyer_llm = PerVendor({"Rs 60,000": [reply(discount=12, days=60)], "Rs 61,200": [reply(discount=12, days=60)]})
    negotiate_multi(multi, make_agents(multi, StubIndex(), StubIndex(), seller_llm, buyer_llm), max_rounds=2, share_prices=False)
    assert not any("other vendors" in p for p in buyer_prompts(buyer_llm))


# ------------------------------------------------------------------------------ the agents' background text

def test_background_text_reaches_the_prompt_and_is_optional():
    multi = purchase([vendor(1, "A", cost=0.95)])
    s = multi.quotes[0].scenario
    plain = SellerAgent(s, StubIndex(), llm=ScriptedLLM(reply())).build_prompt(1, 5, None, [])
    assert "BACKGROUND" not in plain
    briefed = SellerAgent(s, StubIndex(), llm=ScriptedLLM(reply()), briefing=lambda: "Something we remember.").build_prompt(1, 5, None, [])
    assert "BACKGROUND (context only" in briefed and "Something we remember." in briefed
    buyer = BuyerAgent(s, StubIndex(), llm=ScriptedLLM(reply()), briefing="Static text.").build_prompt(1, 5, None, [])
    assert "Static text." in buyer


def test_memory_is_briefed_to_each_side_when_given():
    class FakeMemory:
        def seller_briefing(self, customer, product, qty=None):
            return f"SELLER MEMORY about {customer}"

        def buyer_briefing(self, vendor_id, product, qty=None):
            return f"BUYER MEMORY about vendor {vendor_id}"

    multi = purchase([vendor(1, "A", cost=0.95)])
    seller_llm, buyer_llm = PerVendor({"Rs 60,000": [reply(discount=5, days=60)]}), PerVendor({"Rs 60,000": [reply(discount=12, days=60)]})
    negotiate_multi(multi, make_agents(multi, StubIndex(), StubIndex(), seller_llm, buyer_llm, memory=FakeMemory()), max_rounds=1)
    assert "SELLER MEMORY about Kaveri Tech" in seller_llm.prompts[0] and "BUYER MEMORY about vendor 1" in buyer_llm.prompts[0]
    assert "SELLER MEMORY" not in buyer_llm.prompts[0] and "BUYER MEMORY" not in seller_llm.prompts[0]  # each side reads only its own


def test_a_real_random_purchase_runs_end_to_end_with_rule_only_agents():
    def broken(prompt, system):
        raise RuntimeError("no model")

    checked = 0
    for multi in load_multi_scenarios(6, seed=11):
        mr = negotiate_multi(multi, make_agents(multi, StubIndex(), StubIndex(), broken, broken))
        assert audit_multi(mr) == []
        winner = mr.winner
        if winner is not None:
            assert all(winner.total_cost <= o.total_cost + 0.005 for o in mr.outcomes if o.eligible)
            checked += 1
    assert checked >= 1
