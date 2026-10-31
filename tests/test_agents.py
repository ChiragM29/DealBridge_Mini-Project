import pytest

import rules
from agents import BuyerAgent, SellerAgent, amount_variants, fmt_offer
from tests.fakes import ScriptedLLM, StubIndex, reply, scenario
from tools import Offer

S = scenario()


def seller(*replies, **kw):
    llm = ScriptedLLM(*replies)
    return SellerAgent(kw.pop("scenario", S), StubIndex(), llm=llm, **kw), llm


def buyer(*replies, **kw):
    llm = ScriptedLLM(*replies)
    return BuyerAgent(kw.pop("scenario", S), StubIndex(), llm=llm, **kw), llm


def ask_from_buyer(**changes):
    base = dict(qty=10, list_price=60000, discount_percent=8, advance_percent=0, payment_days=45)
    base.update(changes)
    return Offer(**base)


# ------------------------------------------------------------------ seller

def test_clean_first_try_is_used_as_is():
    agent, llm = seller(reply(discount=4, days=60, cited=["S2"]))
    turn = agent.respond(1, 5, None, [])
    assert (turn.action, turn.used_fallback, len(turn.attempts), turn.first_attempt_clean) == ("offer", False, 1, True)
    assert turn.offer.discount_percent == 4 and turn.cited_rules == ["S2"]
    assert len(llm.prompts) == 1


def test_rule_breaking_offer_is_sent_back_for_a_retry():
    agent, llm = seller(reply(discount=25), reply(discount=8))
    turn = agent.respond(1, 5, None, [])
    assert turn.offer.discount_percent == 8 and not turn.used_fallback
    assert turn.rejected_attempts == 1 and not turn.first_attempt_clean
    assert "rejected" in llm.prompts[1] and "12%" in llm.prompts[1]  # told exactly what was wrong


def test_fallback_builds_an_allowed_offer_when_the_llm_keeps_failing():
    agent, llm = seller(reply(discount=50, advance=0, days=200))
    turn = agent.respond(1, 5, None, [])
    assert turn.used_fallback and len(turn.attempts) == 3  # first try plus 2 retries
    assert rules.check_seller_offer(turn.offer, S.unit_cost, S.customer_risk) == []


def test_accepting_an_offer_that_breaks_our_rules_is_blocked():
    bad = ask_from_buyer(discount_percent=15)  # margin below 10% and discount above 12%
    agent, _ = seller(reply(action="accept"))
    turn = agent.respond(2, 5, bad, [])
    assert turn.action == "offer" and turn.used_fallback
    assert rules.check_seller_offer(turn.offer, S.unit_cost, S.customer_risk) == []
    assert turn.offer.discount_percent < 15


def test_accepting_an_allowed_offer_works():
    good = ask_from_buyer()
    agent, _ = seller(reply(action="accept"))
    turn = agent.respond(2, 5, good, [])
    assert (turn.action, turn.offer, turn.used_fallback) == ("accept", good, False)


def test_cannot_accept_or_walk_away_before_any_offer_exists():
    agent, _ = seller(reply(action="accept"), reply(action="walk_away"), reply(discount=6))
    turn = agent.respond(1, 5, None, [])
    assert turn.action == "offer" and turn.offer.discount_percent == 6
    assert turn.rejected_attempts == 2


def test_message_that_reveals_the_unit_cost_is_rejected():
    for leak in ("Our cost is only Rs 47,000 per unit.", "Between us, our cost price is low.", "It costs us 4,70,000 overall 47000"):
        agent, _ = seller(reply(message=leak), reply(message="Happy to help with this order."))
        turn = agent.respond(1, 5, None, [])
        assert turn.attempts[0]["problems"] and not turn.used_fallback
        assert turn.message == "Happy to help with this order."


def test_message_that_gives_the_customer_a_wrong_risk_level_is_rejected():
    """Found on a real run: 'per our guidelines for medium-risk customers' said to a low-risk customer (S is low-risk)."""
    for wrong in ("Per our guidelines for medium-risk customers we need a 15% advance.", "As a high risk account you must pay early.",
                  "Our medium risk policy applies here.",
                  "but per our guidelines for medium\u2011risk customers we need a 15% advance.",  # the real reply: a non-breaking hyphen
                  "Our medium\u202frisk policy applies here."):
        agent, llm = seller(reply(advance=15, message=wrong), reply(advance=15, message="We would like a 15% advance on this order."))
        turn = agent.respond(1, 5, None, [])
        assert "low-risk on file" in turn.attempts[0]["problems"][0] and not turn.used_fallback
        assert turn.message == "We would like a 15% advance on this order." and "rejected" in llm.prompts[1]
    for right in ("This meets our guidelines for low-risk customers.", "Here is our offer.", "We see little risk in this order."):
        agent, _ = seller(reply(message=right))
        assert agent.respond(1, 5, None, []).first_attempt_clean


@pytest.mark.parametrize("leak", [
    "Our cost is Rs 47\u202f000 per unit.",  # narrow no-break space, as the model writes between words
    "Our cost is Rs 47\u00a0000 per unit.",
    "It is \uff14\uff17\uff10\uff10\uff10 for us.",  # full-width digits
    "Between us: 47\u200b000.",  # an invisible character inside the number
    "Between us: 4 7 0 0 0.",
    "Between us: 47.000 each.",
    "Our unit\u00a0cost is low.",
    "The whole order costs us 4\u202f70\u202f000.",
])
def test_a_secret_written_with_unusual_characters_is_still_caught(leak):
    """Models use non-breaking hyphens and narrow no-break spaces; an exact-text check would let these through."""
    agent, _ = seller(reply(message=leak), reply(message="Happy to help with this order."))
    turn = agent.respond(1, 5, None, [])
    assert turn.attempts[0]["problems"] and turn.message == "Happy to help with this order."


def test_ordinary_unicode_in_a_message_is_not_mistaken_for_a_leak():
    agent, _ = seller(reply(message="We offer 8\u202f% off with 30\u2011day payment for this low\u2011risk order; a 4.7\u202f% saving on 10 units."))
    assert agent.respond(1, 5, None, []).first_attempt_clean


def test_the_risk_level_check_follows_the_customer_on_file():
    agent, _ = seller(reply(advance=30, message="Our policy for high-risk customers needs a 30% advance."), scenario=scenario(customer_risk="high"))
    assert agent.respond(1, 5, None, []).first_attempt_clean


@pytest.mark.parametrize("bad_terms", [
    {"action": "offer", "discount_percent": "lots", "advance_percent": 0, "payment_days": 30},
    {"action": "offer", "discount_percent": float("nan"), "advance_percent": 0, "payment_days": 30},
    {"action": "offer", "discount_percent": None, "advance_percent": 0, "payment_days": 30},
    {"action": "offer", "discount_percent": 5},
    {"action": "dance", "discount_percent": 5, "advance_percent": 0, "payment_days": 30},
    {"action": "offer", "discount_percent": 150, "advance_percent": 0, "payment_days": 30},
    {},
])
def test_malformed_replies_are_rejected_and_replaced(bad_terms):
    agent, _ = seller(bad_terms)
    turn = agent.respond(1, 5, None, [])
    assert turn.used_fallback
    assert rules.check_seller_offer(turn.offer, S.unit_cost, S.customer_risk) == []


def test_non_dict_reply_does_not_crash():
    agent, _ = seller(["not", "a", "dict"])
    assert seller_ok(agent.respond(1, 5, None, []))


def seller_ok(turn):
    return turn.offer is not None and rules.check_seller_offer(turn.offer, S.unit_cost, S.customer_risk) == []


def test_llm_error_falls_back_without_retrying():
    agent, llm = seller(ConnectionError("network down"))
    turn = agent.respond(1, 5, None, [])
    assert turn.used_fallback and len(llm.prompts) == 1
    assert "llm_error" in turn.attempts[0]["problems"][0]
    assert seller_ok(turn)


def test_fallback_accepts_when_the_buyers_offer_is_already_fine():
    good = ask_from_buyer()
    agent, _ = seller(ConnectionError("down"))
    turn = agent.respond(2, 5, good, [])
    assert turn.action == "accept" and turn.offer == good


def test_high_risk_customer_gets_the_required_advance_in_the_fallback():
    s = scenario(customer_risk="high")
    agent, _ = seller(reply(advance=0), scenario=s)
    turn = agent.respond(1, 5, None, [])
    assert turn.offer.advance_percent >= 30


def test_prompt_contains_deal_facts_and_calculator_but_not_the_buyers_budget():
    agent, llm = seller(reply())
    agent.respond(2, 5, ask_from_buyer(discount_percent=15), [])
    prompt = llm.prompts[0]
    assert "Kaveri Tech" in prompt and "Business laptop" in prompt and "Round 2 of 5" in prompt
    assert "breaks our rules" in prompt.lower() or "Does it break" in prompt
    assert "540,000" not in prompt and "5,40,000" not in prompt  # buyer's secret never reaches the seller


def test_last_round_prompt_says_so():
    agent, llm = seller(reply())
    agent.respond(5, 5, ask_from_buyer(), [])
    assert "LAST round" in llm.prompts[0]


def test_unknown_style_is_rejected():
    with pytest.raises(ValueError):
        SellerAgent(S, StubIndex(), llm=ScriptedLLM(reply()), style="rude")


# ------------------------------------------------------------------- buyer

def seller_offer(**changes):
    base = dict(qty=10, list_price=60000, discount_percent=10, advance_percent=10, payment_days=45)
    base.update(changes)
    return Offer(**base)


def test_buyer_accepts_an_offer_within_budget_and_rules():
    good = seller_offer()  # total 5,40,000 = budget
    agent, _ = buyer(reply(action="accept"))
    turn = agent.respond(1, 5, good, [])
    assert (turn.action, turn.offer, turn.used_fallback) == ("accept", good, False)


def test_buyer_cannot_accept_an_offer_over_budget():
    pricey = seller_offer(discount_percent=4)  # total 5,76,000 > 5,40,000
    agent, _ = buyer(reply(action="accept"))
    turn = agent.respond(1, 5, pricey, [])
    assert turn.action == "offer" and turn.used_fallback
    assert rules.check_buyer_offer(turn.offer, S.budget, S.vendor_risk) == []


def test_buyer_cannot_accept_payment_terms_that_break_the_rules():
    rushed = seller_offer(payment_days=15, advance_percent=40)
    agent, _ = buyer(reply(action="accept"))
    turn = agent.respond(1, 5, rushed, [])
    assert turn.action != "accept"


def test_buyer_message_must_not_reveal_the_budget():
    for leak in ("Our budget is 5,40,000.", "We can spend up to 540000.", "That is above 5.4 lakh? Our budget limit is tight."):
        agent, _ = buyer(reply(discount=12, advance=10, days=45, message=leak),
                         reply(discount=12, advance=10, days=45, message="That price is too high for us."))
        turn = agent.respond(1, 5, seller_offer(discount_percent=4), [])
        assert turn.attempts[0]["problems"] and turn.message == "That price is too high for us."


def test_buyer_walks_away_when_no_counter_can_meet_the_budget():
    s = scenario(budget=200_000)  # would need a 66% discount
    agent, _ = buyer(ConnectionError("down"), scenario=s)
    turn = agent.respond(1, 5, seller_offer(discount_percent=4), [])
    assert turn.action == "walk_away" and turn.offer is None


def test_buyer_never_buys_from_a_blocked_vendor():
    s = scenario(vendor_risk="high")
    agent, _ = buyer(reply(action="accept"), scenario=s)
    assert agent.respond(1, 5, seller_offer(), []).action == "walk_away"


def test_buyer_prompt_hides_nothing_it_needs_but_marks_the_budget_confidential():
    agent, llm = buyer(reply(action="accept"))
    agent.respond(1, 5, seller_offer(), [])
    assert "CONFIDENTIAL" in llm.prompts[0] and "47,000" not in llm.prompts[0]  # seller's cost never reaches the buyer


# ----------------------------------------------------------------- helpers

def test_amount_variants_cover_common_ways_of_writing_a_number():
    forms = amount_variants(5_40_000)
    assert {"540000", "540,000", "5,40,000", "5.4 lakh"} <= set(forms)


def test_fmt_offer_is_readable():
    text = fmt_offer(Offer(10, 60000, 8, 15, 45, 2000))
    assert "discount 8%" in text and "advance 15%" in text and "45 days" in text


def test_mentioning_margin_without_a_figure_is_allowed_but_stating_one_is_not():
    for fine in ("This stays within our margin guidelines.", "Our margin is healthy on this."):
        agent, _ = seller(reply(message=fine))
        assert not agent.respond(1, 5, None, []).attempts[0]["problems"], fine
    for leak in ("Our margin is 10% so we cannot go lower.", "We need a 10% margin.", "margin at 9.5 percent"):
        agent, _ = seller(reply(message=leak), reply(message="Happy to help."))
        assert agent.respond(1, 5, None, []).attempts[0]["problems"], leak


def test_seller_prompt_states_the_free_extras_limit_in_rupees():
    agent, llm = seller(reply())
    agent.respond(2, 5, ask_from_buyer(discount_percent=15), [])
    assert "Free extras must stay below Rs" in llm.prompts[0] and "drop free extras before cutting the discount" in llm.prompts[0]


def test_a_spent_daily_quota_stops_the_run_instead_of_hiding_behind_the_fallback():
    import llm
    agent, _ = seller(llm.QuotaExhausted("tokens per day"))
    with pytest.raises(llm.QuotaExhausted):
        agent.respond(1, 5, None, [])
    agent, _ = buyer(llm.QuotaExhausted("tokens per day"))
    with pytest.raises(llm.QuotaExhausted):
        agent.respond(1, 5, seller_offer(), [])


def test_prompt_policy_text_is_short_statements_only():
    from rag import Chunk
    chunk = Chunk("S1", "seller", "rule", "Pricing Rules", "S1. Minimum margin. At least 10%.\nWhy: reason.\nExample: long example.")
    text = SellerAgent._policy_text([chunk])
    assert "Minimum margin" in text and "Why:" not in text and "Example:" not in text
