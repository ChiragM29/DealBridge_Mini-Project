import random

import pytest

from agents import BuyerAgent, SellerAgent
from humans import ScriptedHuman, auto_human, move_from_offer
from negotiate import audit, negotiate
from orchestrator import Orchestrator, Seat, deal_status
from scenarios import load_scenarios
from scoring import Approval, Health
from tests.fakes import ScriptedLLM, StubIndex, reply, scenario
from tools import Offer

S = scenario()  # low-risk customer, 10 laptops, list 60,000, cost 47,000, budget 5,40,000
HIGH_MARGIN = scenario(unit_cost=40000.0)  # lets a 13% discount break only the 12% discount rule (S2)


def agents(s, seller_replies, buyer_replies):
    return (SellerAgent(s, StubIndex(), llm=ScriptedLLM(*seller_replies)),
            BuyerAgent(s, StubIndex(), llm=ScriptedLLM(*buyer_replies)))


def orch(s, seller_replies, buyer_replies, **kw):
    seller, buyer = agents(s, seller_replies, buyer_replies)
    kw.setdefault("use_llm_explanations", False)
    return Orchestrator(s, seller, buyer, **kw)


def offer(d, adv, days, f=0):
    return Offer(10, 60000, d, adv, days, f)


# the standard happy path: seller opens 4%, buyer asks 12%, seller offers 10%, buyer accepts
SELLER_REPLIES = [reply(discount=4, advance=0, days=60), reply(discount=10, advance=10, days=45)]
BUYER_REPLIES = [reply(discount=12, advance=10, days=45), reply(action="accept")]


# ------------------------------------------------------------------ AI and AI

def test_ai_vs_ai_matches_the_plain_loop():
    seller, buyer = agents(S, SELLER_REPLIES, BUYER_REPLIES)
    plain = negotiate(S, seller, buyer)
    graph = orch(S, SELLER_REPLIES, BUYER_REPLIES).run()
    assert (graph.outcome, graph.final_offer, graph.rounds_used) == (plain.outcome, plain.final_offer, plain.rounds_used)
    assert [t.offer for t in graph.turns] == [t.offer for t in plain.turns]
    assert all(t.actor == "ai" for t in graph.turns)


def test_safe_accepted_deal_is_approved_automatically_with_explanations():
    r = orch(S, SELLER_REPLIES, BUYER_REPLIES).run()
    assert r.outcome == "accepted" and r.status == "approved_automatically"
    assert {a.status for a in r.approvals.values()} == {"auto_approved"}
    assert "approved automatically" in r.explanations["seller"] and "approved budget" in r.explanations["buyer"]
    assert "budget" not in r.explanations["seller"].lower() and "margin" not in r.explanations["buyer"].lower()
    assert audit(r) == []


def test_walking_away_and_round_limit_have_their_own_status():
    walked = orch(S, [reply(discount=4, days=60)], [reply(action="walk_away")]).run()
    assert (walked.outcome, walked.status, walked.final_offer) == ("walked_away", "walked_away", None)
    stuck = orch(S, [reply(discount=4, days=60)], [reply(discount=12, advance=10, days=45)], max_rounds=3,
                 stop_when_repeated=False).run()
    assert (stuck.outcome, stuck.status, stuck.rounds_used, len(stuck.turns)) == ("max_rounds", "max_rounds", 3, 6)


def test_many_rounds_do_not_hit_the_graph_recursion_limit():
    r = orch(S, [reply(discount=4, days=60)], [reply(discount=12, advance=10, days=45)], max_rounds=15,
             stop_when_repeated=False).run()
    assert r.rounds_used == 15 and len(r.turns) == 30


# --------------------------------------------------------------- AI and human

def test_ai_seller_with_a_human_buyer():
    human = ScriptedHuman(move_from_offer(offer(12, 10, 45), "Could you do 12%?"), {"action": "accept", "message": "Deal."})
    r = orch(S, SELLER_REPLIES, [], buyer_mode="human", buyer_human=human).run()
    assert [t.actor for t in r.turns] == ["ai", "human", "ai", "human"]
    assert r.outcome == "accepted" and r.final_offer.discount_percent == 10
    assert audit(r) == []


def test_human_seller_with_an_ai_buyer():
    human = ScriptedHuman(move_from_offer(offer(4, 0, 60)), {"action": "accept"})
    r = orch(S, [], [reply(discount=10, advance=10, days=45)], seller_mode="human", seller_human=human).run()
    assert [t.actor for t in r.turns] == ["human", "ai", "human"]
    assert r.outcome == "accepted" and r.status == "approved_automatically"
    assert audit(r) == []


def test_a_humans_rule_breaking_move_is_rejected_and_they_are_shown_why_and_what_is_allowed():
    illegal = move_from_offer(offer(5, 10, 10))  # pays after 10 days: breaks the 45-day minimum (B3)
    legal = move_from_offer(offer(12, 10, 45))
    human = ScriptedHuman(illegal, legal, {"action": "accept"})
    r = orch(S, SELLER_REPLIES, [], buyer_mode="human", buyer_human=human).run()
    first, second = human.contexts[0], human.contexts[1]
    assert first.problems == [] and any("B3" in p for p in second.problems)  # told which rules it broke
    assert second.suggestion is not None
    turn = r.turns[1]
    assert turn.actor == "human" and len(turn.attempts) == 2 and turn.attempts[0]["problems"]
    assert audit(r) == []


def test_a_human_cannot_reveal_the_budget_either():
    human = ScriptedHuman({**move_from_offer(offer(12, 10, 45)), "message": "Our budget is 5,40,000."},
                          move_from_offer(offer(12, 10, 45), "Too high for us."), {"action": "accept"})
    r = orch(S, SELLER_REPLIES, [], buyer_mode="human", buyer_human=human).run()
    assert r.turns[1].message == "Too high for us."


def test_a_human_who_never_gives_an_allowed_move_gets_the_closest_allowed_offer():
    def stubborn(ctx):
        return move_from_offer(offer(50, 0, 0))

    r = orch(S, [reply(discount=4, days=60)], [], buyer_mode="human", buyer_human=stubborn, max_rounds=1).run()
    turn = r.turns[1]
    assert turn.actor == "human" and turn.used_fallback and "closest allowed" in turn.message
    assert audit(r) == []


def test_cooperative_demo_human_reaches_a_deal_with_the_ai():
    r = orch(S, SELLER_REPLIES, [], buyer_mode="human", buyer_human=auto_human).run()
    assert r.outcome == "accepted" and audit(r) == []


# --------------------------------------------------- Take over / Let AI continue

def test_taking_over_part_way_through_a_deal():
    def controller(side, round_no, mode, history):
        return "take_over" if (side == "buyer" and round_no == 2 and mode == "ai") else None

    human = ScriptedHuman({"action": "accept", "message": "Fine."})
    r = orch(S, SELLER_REPLIES, [reply(discount=12, advance=10, days=45)],
             buyer_human=human, controller=controller).run()
    assert [t.actor for t in r.turns] == ["ai", "ai", "ai", "human"]
    assert any(e["event"] == "take_over" and e["side"] == "buyer" and e["round"] == 2 for e in r.events)
    assert r.outcome == "accepted"


def test_human_hands_back_to_the_ai_with_let_ai_continue():
    human = ScriptedHuman(move_from_offer(offer(12, 10, 45)), {"command": "ai"})
    r = orch(S, SELLER_REPLIES, [reply(action="accept")], buyer_mode="human", buyer_human=human).run()
    assert [t.actor for t in r.turns] == ["ai", "human", "ai", "ai"]
    assert any(e["event"] == "let_ai_continue" and e["side"] == "buyer" for e in r.events)
    assert r.outcome == "accepted"


def test_controller_can_hand_a_human_seat_back_to_the_ai():
    human = ScriptedHuman(move_from_offer(offer(12, 10, 45)))

    def controller(side, round_no, mode, history):
        return "let_ai" if (side == "buyer" and round_no == 2) else None

    r = orch(S, SELLER_REPLIES, [reply(action="accept")], buyer_mode="human", buyer_human=human,
             controller=controller).run()
    assert [t.actor for t in r.turns][-1] == "ai" and any(e["event"] == "let_ai_continue" for e in r.events)


def test_take_over_is_ignored_when_no_human_is_available():
    r = orch(S, SELLER_REPLIES, BUYER_REPLIES, controller=lambda *a: "take_over").run()
    assert all(t.actor == "ai" for t in r.turns) and not r.events


def test_seat_validation():
    seller, _ = agents(S, [reply()], [reply()])
    with pytest.raises(ValueError):
        Seat(seller, "human")
    with pytest.raises(ValueError):
        Seat(seller, "robot")


# -------------------------------------------------------------- manager approval

def borderline_buyer_ask():
    return move_from_offer(offer(13, 0, 45))  # only the 12% discount rule (S2) is broken for the seller


def test_borderline_offer_goes_to_the_sales_manager_who_approves():
    calls = []

    def manager(side, o, note):
        calls.append((side, o.discount_percent, note))
        return True

    human = ScriptedHuman(borderline_buyer_ask())
    r = orch(HIGH_MARGIN, [reply(discount=4, days=60)], [], buyer_mode="human", buyer_human=human, manager=manager).run()
    assert r.outcome == "accepted" and r.final_offer.discount_percent == 13
    assert r.turns[-1].actor == "manager" and r.status == "approved_by_manager"
    assert calls and calls[0][0] == "seller" and "Sales Manager" in calls[0][2]
    assert any(e["event"] == "escalated_to_manager" and e["approved"] for e in r.events)
    assert audit(r) == []  # S9 lets the manager approve a deal that only breaks S2


def test_borderline_offer_the_manager_rejects_is_countered_instead():
    human = ScriptedHuman(borderline_buyer_ask(), {"action": "accept"})
    r = orch(HIGH_MARGIN, [reply(discount=4, days=60), reply(discount=12, advance=0, days=45)], [],
             buyer_mode="human", buyer_human=human, manager=lambda *a: False).run()
    assert r.outcome == "accepted" and r.final_offer.discount_percent == 12 and r.status == "approved_automatically"
    assert any(e["event"] == "escalated_to_manager" and not e["approved"] for e in r.events)
    assert audit(r) == []


def test_without_a_manager_a_borderline_offer_is_simply_countered():
    human = ScriptedHuman(borderline_buyer_ask())
    r = orch(HIGH_MARGIN, [reply(discount=4, days=60), reply(discount=12, advance=0, days=45)], [reply(action="accept")],
             buyer_mode="human", buyer_human=human).run()
    assert not any(e["event"] == "escalated_to_manager" for e in r.events)
    assert r.turns[2].offer.discount_percent == 12


def test_medium_risk_vendor_deal_waits_for_the_finance_head():
    s = scenario(vendor_risk="medium")
    assert orch(s, SELLER_REPLIES, BUYER_REPLIES).run().status == "waiting_for_manager"
    approved = orch(s, SELLER_REPLIES, BUYER_REPLIES, manager=lambda side, o, note: True).run()
    assert approved.status == "approved_by_manager" and approved.approvals["buyer"].health.approver == "Finance Head"
    rejected = orch(s, SELLER_REPLIES, BUYER_REPLIES, manager=lambda side, o, note: False).run()
    assert rejected.status == "rejected_by_manager"


def test_deal_status_rules():
    def ap(status):
        return Approval("seller", Health("green", ()), status)

    assert deal_status({"seller": ap("auto_approved"), "buyer": ap("auto_approved")}, {}) == "approved_automatically"
    assert deal_status({"seller": ap("blocked"), "buyer": ap("auto_approved")}, {}) == "blocked"
    both = {"seller": ap("needs_manager"), "buyer": ap("auto_approved")}
    assert deal_status(both, {"seller": None}) == "waiting_for_manager"
    assert deal_status(both, {"seller": True}) == "approved_by_manager"
    assert deal_status(both, {"seller": False}) == "rejected_by_manager"


def test_llm_explanations_are_used_when_enabled_and_grounded():
    text = "A safe deal at a 10% discount; nothing for the manager to decide."
    r = orch(S, SELLER_REPLIES, BUYER_REPLIES, use_llm_explanations=True, explain_llm=lambda p, system: text).run()
    assert r.explanations["seller"] == text


# ------------------------------------------------------------------------ chaos

class ChaosLLM:
    def __init__(self, seed, leak):
        self.rng, self.leak = random.Random(seed), leak

    def __call__(self, prompt, system):
        r = self.rng
        if r.random() < 0.1:
            raise TimeoutError("down")
        return {"action": r.choice(["offer", "offer", "accept", "walk_away"]),
                "discount_percent": r.choice([0, 5, 10, 12, 13, 30, -3]), "advance_percent": r.choice([0, 10, 20, 60, 150]),
                "payment_days": r.choice([0, 30, 45, 60, 400]), "freebies_cost": r.choice([0, 800, 90_000]),
                "message": r.choice(["Fair offer.", self.leak])}


@pytest.mark.parametrize("seed", range(30))
def test_every_mode_stays_inside_the_rules_even_with_chaotic_players(seed):
    s = load_scenarios(30, seed=7, data_dir="data")[seed]
    rng = random.Random(seed)

    def chaotic_human(ctx):
        roll = rng.random()
        if roll < 0.15:
            return None  # hands over to the AI
        if roll < 0.3:
            return {"action": "accept"}
        return {"action": "offer", "discount_percent": rng.choice([0, 8, 15, 40]), "advance_percent": rng.choice([0, 15, 80]),
                "payment_days": rng.choice([10, 45, 60, 200]), "freebies_cost": rng.choice([0, 1e6]),
                "message": f"Our budget is {s.budget:,.0f}" if rng.random() < 0.3 else "ok"}

    def controller(side, round_no, mode, history):
        return rng.choice([None, None, "take_over", "let_ai"])

    seller = SellerAgent(s, StubIndex(), llm=ChaosLLM(seed, f"Our unit cost is {s.unit_cost:,.0f}."))
    buyer = BuyerAgent(s, StubIndex(), llm=ChaosLLM(seed + 99, f"Our budget is {s.budget:,.0f}."))
    modes = [("ai", "ai"), ("ai", "human"), ("human", "ai")][seed % 3]
    result = Orchestrator(s, seller, buyer, modes[0], modes[1], chaotic_human, chaotic_human, controller=controller,
                          manager=lambda side, o, note: rng.random() < 0.5, use_llm_explanations=False).run()
    assert audit(result) == []
    assert result.status


# ------------------------------------------------------------------------ stalled talks

def test_talks_stop_as_stalled_when_nobody_moves():
    r = orch(S, [reply(discount=4, days=60)], [reply(discount=12, advance=10, days=45)], max_rounds=5).run()
    assert (r.outcome, r.status, r.rounds_used, len(r.turns)) == ("stalled", "stalled", 2, 4)
    assert audit(r) == []


def test_talks_that_are_still_moving_are_not_stalled():
    moving_seller = [reply(discount=4, days=60), reply(discount=6, days=60), reply(discount=8, days=60)]
    moving_buyer = [reply(discount=12, advance=10, days=45), reply(discount=11, advance=10, days=45),
                    reply(discount=10, advance=10, days=45)]
    r = orch(S, moving_seller, moving_buyer, max_rounds=3).run()
    assert r.outcome == "max_rounds" and r.rounds_used == 3


def test_one_side_repeating_alone_is_not_a_stall():
    r = orch(S, [reply(discount=4, days=60), reply(discount=4, days=60), reply(discount=6, days=60)],
             [reply(discount=12, advance=10, days=45), reply(discount=11, advance=10, days=45),
              reply(discount=10, advance=10, days=45)], max_rounds=3).run()
    assert r.outcome == "max_rounds"
