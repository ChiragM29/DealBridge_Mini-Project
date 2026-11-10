"""The negotiation brain (strategy.py): packages inside the rules, human concessions, moods, trade-offs and extra rounds."""
import pytest

import rules
import strategy
import tools
from agents import Turn, amount_variants
from negotiate import agreement_exists
from scenarios import load_scenarios
from tests.fakes import scenario
from tools import Offer

S = scenario()  # low risk, 10 laptops at Rs 60,000, unit cost Rs 47,000, budget Rs 5,40,000


def play(s, base=5, extra=True):
    """Both sides play by the brain alone; returns (outcome, final offer, turns, the last round played)."""
    turns, last, limit, r = [], {"seller": None, "buyer": None}, base, 1
    while True:
        for side, other in (("seller", "buyer"), ("buyer", "seller")):
            p = strategy.plan_move(side, s, r, limit, last[other], turns)
            turns.append(Turn(r, side, p.action, p.offer, "", mood=p.mood, thinking=p.notes))
            if p.action in ("accept", "walk_away"):
                return p.action, p.offer, turns, r
            last[side] = p.offer
        if r >= limit:
            if extra and limit < base + strategy.EXTRA_ROUNDS and all(strategy.wants_more_rounds(x, s, turns)[0] for x in ("seller", "buyer")):
                limit += 1
            else:
                return "max_rounds", None, turns, r
        r += 1


def allowed(side, o, s):
    if side == "seller":
        return not rules.check_seller_offer(o, s.unit_cost, s.customer_risk)
    return not rules.check_buyer_offer(o, s.budget, s.vendor_risk, s.one_time_fees)


@pytest.mark.parametrize("s", [S, scenario(customer_risk="medium", qty=40), scenario(customer_risk="high", qty=5, budget=280000)])
def test_every_package_the_brain_offers_passes_that_sides_rules(s):
    _, _, turns, _ = play(s)
    for t in turns:
        if t.action == "offer":
            assert allowed(t.side, t.offer, s), (t.side, t.offer)


def test_openings_are_what_a_person_would_ask_for():
    seller = strategy.plan_move("seller", S, 1, 5, None, [])
    assert seller.action == "offer" and seller.offer.discount_percent <= 3 and seller.mood == "neutral"
    history = [Turn(1, "seller", "offer", seller.offer, "")]
    buyer = strategy.plan_move("buyer", S, 1, 5, seller.offer, history)
    assert buyer.offer.advance_percent == 0 and buyer.offer.payment_days == 60  # the buyer opens with its ideal, not the vendor's terms
    assert buyer.offer.discount_percent >= 10


def test_concessions_are_never_taken_back_and_move_a_step_at_a_time():
    _, _, turns, _ = play(scenario(customer_risk="medium", qty=40))
    for side in ("seller", "buyer"):
        sp = strategy.space(side, scenario(customer_risk="medium", qty=40))
        mine = [t.offer for t in turns if t.side == side and t.action == "offer"]
        worth = [sp.utility(o) for o in mine]
        assert all(b <= a + strategy.BAND + 1e-9 for a, b in zip(worth, worth[1:])), worth  # what we ask for never gets better for us
        assert all(abs(b.advance_percent - a.advance_percent) <= strategy.STEPS["advance"] for a, b in zip(mine, mine[1:]))


def test_reciprocity_gives_less_when_the_other_side_does_not_move():
    o1 = strategy.plan_move("seller", S, 1, 5, None, []).offer
    b1 = Offer(10, 60000.0, 20, 0, 60, 0)
    base = [Turn(1, "seller", "offer", o1, ""), Turn(1, "buyer", "offer", b1, "")]
    o2 = strategy.plan_move("seller", S, 2, 5, b1, base).offer
    moved = Offer(10, 60000.0, 16, 0, 60, 0)
    after_move = strategy.plan_move("seller", S, 3, 5, moved, base + [Turn(2, "seller", "offer", o2, ""), Turn(2, "buyer", "offer", moved, "")])
    after_stay = strategy.plan_move("seller", S, 3, 5, b1, base + [Turn(2, "seller", "offer", o2, ""), Turn(2, "buyer", "offer", b1, "")])
    assert after_stay.target > after_move.target  # we give more when they gave
    assert after_stay.mood in ("impatient", "frustrated") and "hold firm" in " ".join(after_stay.notes)


def test_moods_follow_the_talks():
    assert set(strategy.MOODS) >= {"neutral", "pleased", "hopeful", "impatient", "frustrated", "worried", "relieved"}
    assert all(len(v) == 2 and v[0] and v[1] for v in strategy.MOODS.values())
    o1 = strategy.plan_move("seller", S, 1, 5, None, []).offer
    worse = [Turn(1, "seller", "offer", o1, ""), Turn(1, "buyer", "offer", Offer(10, 60000.0, 15, 0, 60, 0), ""),
             Turn(2, "seller", "offer", o1, ""), Turn(2, "buyer", "offer", Offer(10, 60000.0, 20, 0, 60, 0), "")]
    assert strategy.plan_move("seller", S, 3, 5, worse[-1].offer, worse).mood == "frustrated"  # they moved backwards
    outcome, final, turns, _ = play(S)
    assert outcome == "accept" and turns[-1].mood == "relieved"


def test_the_last_round_accepts_an_offer_inside_our_rules_rather_than_lose_the_deal():
    o1 = strategy.plan_move("buyer", S, 1, 5, Offer(10, 60000.0, 2, 20, 30, 0), [Turn(1, "seller", "offer", Offer(10, 60000.0, 2, 20, 30, 0), "")]).offer
    seller_offer = Offer(10, 60000.0, 10, 0, 45, 0)  # inside the buyer's rules (Rs 5,40,000) but not what it opened with
    history = [Turn(1, "seller", "offer", Offer(10, 60000.0, 2, 20, 30, 0), ""), Turn(1, "buyer", "offer", o1, ""),
               Turn(5, "seller", "offer", seller_offer, "")]
    p = strategy.plan_move("buyer", S, 5, 5, seller_offer, history)
    assert p.action == "accept" and p.offer == seller_offer and p.mood == "relieved"


def test_a_trade_off_is_offered_three_ways_all_worth_about_the_same():
    o1 = strategy.plan_move("seller", S, 1, 5, None, []).offer
    b1 = Offer(10, 60000.0, 18, 0, 60, 6000)
    p = strategy.plan_move("seller", S, 2, 5, b1, [Turn(1, "seller", "offer", o1, ""), Turn(1, "buyer", "offer", b1, "")])
    assert set(p.options) == {"A", "B", "C"} and p.options["A"] == p.offer
    sp = strategy.space("seller", S)
    worth = [sp.utility(o) for o in p.options.values()]
    assert max(worth) - min(worth) <= 3 * strategy.BAND + 1e-9
    assert all(allowed("seller", o, S) for o in p.options.values())


def test_extra_rounds_only_when_close_and_still_moving():
    near = [Turn(4, "seller", "offer", Offer(10, 60000.0, 9, 10, 45, 0), ""), Turn(4, "buyer", "offer", Offer(10, 60000.0, 12, 10, 45, 0), ""),
            Turn(5, "seller", "offer", Offer(10, 60000.0, 9.5, 10, 45, 0), ""), Turn(5, "buyer", "offer", Offer(10, 60000.0, 11, 10, 45, 0), "")]
    assert strategy.wants_more_rounds("seller", S, near)[0]
    stuck = near[:3] + [Turn(5, "buyer", "offer", Offer(10, 60000.0, 12, 10, 45, 0), "")]
    assert not strategy.wants_more_rounds("seller", S, stuck)[0]  # they stopped moving
    far = near[:3] + [Turn(5, "buyer", "offer", Offer(10, 60000.0, 11.5, 0, 90, 0), "")]
    assert not strategy.wants_more_rounds("seller", S, far)[0]


def test_the_reasons_never_hold_a_private_figure():
    for s in (S, scenario(customer_risk="medium", qty=40, unit_cost=45500.0, budget=2150000.0)):
        _, _, turns, _ = play(s)
        text = " ".join(" ".join(t.thinking) for t in turns)
        for secret in (s.unit_cost, s.unit_cost * s.qty, s.budget):
            assert not any(form in text for form in amount_variants(secret)), secret
        assert "margin" not in text.lower() and "budget" not in text.lower()


def test_plain_messages_state_the_terms_and_follow_the_mood():
    from humanlike import terms_mismatch
    o = Offer(10, 60000.0, 9.5, 15, 45, 1200)
    for mood in strategy.MOODS:
        plan = strategy.Plan("offer", o, {"A": o}, mood)
        text = strategy.template_message(plan, "seller", 3)
        assert "9.5% off" in text and terms_mismatch(text, o) is None
    texts = {strategy.template_message(strategy.Plan("offer", o, {"A": o}, m), "buyer", 2) for m in ("pleased", "frustrated", "hopeful")}
    assert len(texts) == 3
    assert "deal" in strategy.template_message(strategy.Plan("accept", o, {}, "relieved"), "buyer", 4).lower()


def test_on_the_step_14_deals_the_brain_closes_nearly_every_deal_that_can_close_and_breaks_no_rule():
    deals = load_scenarios(20, seed=1400)
    possible = closed = 0
    for s in deals:
        outcome, final, turns, _ = play(s)
        if outcome == "accept":
            assert allowed("seller", final, s) and allowed("buyer", final, s)
            assert tools.margin_percent(final, s.unit_cost, 12.0) >= 10.0
        if agreement_exists(s) is not None:
            possible += 1
            closed += outcome == "accept"
    assert possible >= 8 and closed >= possible - 1
