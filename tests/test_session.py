import json

import pytest

import db
import llm
from humans import move_from_offer
from session import Engine, Store, incoming_offer, waiting_for
from tests.fakes import ScriptedLLM, StubIndex, reply, scenario
from tools import Offer

S = scenario()  # low-risk customer, 10 laptops, list 60,000, unit cost 47,000, budget 5,40,000
HIGH_MARGIN = scenario(unit_cost=40000.0)  # a 13% discount then breaks only the 12% rule (S2)
SELLER_REPLIES = [reply(discount=4, advance=0, days=60), reply(discount=10, advance=10, days=45)]
BUYER_REPLIES = [reply(discount=12, advance=10, days=45), reply(action="accept")]


def offer(d, adv, days, f=0):
    return Offer(10, 60000, d, adv, days, f)


@pytest.fixture
def store(tmp_path):
    path = str(tmp_path / "web.db")
    con = db.init_db(path)
    db.load_seed(con, "data")
    con.close()
    return Store(path)


def make(store, s=S, seller=SELLER_REPLIES, buyer=BUYER_REPLIES, modes=("ai", "ai"), **kw):
    engine = Engine(store, StubIndex(), StubIndex(), seller_llm=ScriptedLLM(*seller), buyer_llm=ScriptedLLM(*buyer),
                    use_llm_explanations=False)
    deal_id = store.create(s, 1, 1, {"seller": modes[0], "buyer": modes[1]}, "tester", **kw)
    return engine, deal_id


def run_ai(engine, deal_id, limit=30):
    for _ in range(limit):
        if engine.advance_ai(deal_id) is None:
            break
    return engine.store.load(deal_id)


def deal_row(store, deal_id):
    con = db.connect(store.path)
    try:
        return dict(con.execute("SELECT * FROM deals WHERE deal_id = ?", (deal_id,)).fetchone())
    finally:
        con.close()


def messages(store, deal_id):
    con = db.connect(store.path)
    try:
        return [dict(r) for r in con.execute("SELECT * FROM messages WHERE deal_id = ? ORDER BY message_id", (deal_id,))]
    finally:
        con.close()


# ---------------------------------------------------------------- creating deals

def test_a_new_deal_is_stored_and_round_trips(store):
    engine = Engine(store, StubIndex(), StubIndex(), use_llm_explanations=False)
    deal_id = engine.new_deal(customer_id=3, product_id=1, qty=12, budget=650_000, buyer_mode="human", created_by="priya")
    s = store.load(deal_id)
    assert s.scenario.qty == 12 and s.scenario.budget == 650_000 and s.scenario.product_name == "Business laptop"
    assert s.modes == {"seller": "ai", "buyer": "human"} and s.status == "open" and s.created_by == "priya"
    assert deal_row(store, deal_id)["status"] == "negotiating"
    assert waiting_for(s) == ("ai", "seller")


@pytest.mark.parametrize("qty, budget", [(0, 100), (5, 0), (-1, 100)])
def test_a_deal_needs_a_positive_quantity_and_budget(store, qty, budget):
    with pytest.raises(ValueError):
        Engine(store, StubIndex(), StubIndex()).new_deal(1, 1, qty, budget)


def test_fees_from_a_vendor_quotation_are_stored_and_count_against_the_buyers_budget(store):
    engine = Engine(store, StubIndex(), StubIndex(), use_llm_explanations=False)
    deal_id = engine.new_deal(customer_id=3, product_id=1, qty=10, budget=600_000, one_time_fees=62_000)
    s = store.load(deal_id)
    assert s.scenario.one_time_fees == 62_000
    assert engine.new_deal(customer_id=3, product_id=1, qty=10, budget=600_000) and store.load(deal_id + 1).scenario.one_time_fees == 0
    # 10 laptops at 60,000 less 8% = 5,52,000, plus the 62,000 of fees, is above a 6,00,000 budget, while 5,52,000 alone is not: the buyer rule B1 sees the fees
    from rules import check_buyer_offer
    assert "budget" in {v.rule for v in check_buyer_offer(offer(8, 0, 60), s.scenario.budget, "low", s.scenario.one_time_fees)}
    assert "budget" not in {v.rule for v in check_buyer_offer(offer(8, 0, 60), s.scenario.budget, "low", 0)}
    with pytest.raises(ValueError):
        engine.new_deal(customer_id=3, product_id=1, qty=10, budget=600_000, one_time_fees=-1)


def test_unknown_deal_or_customer(store):
    with pytest.raises(KeyError):
        store.load(999)
    with pytest.raises(KeyError):
        Engine(store, StubIndex(), StubIndex()).new_deal(9999, 1, 5, 100)


# --------------------------------------------------------------------- AI vs AI

def test_ai_vs_ai_runs_to_an_approved_deal_and_is_saved(store):
    engine, deal_id = make(store)
    s = run_ai(engine, deal_id)
    assert s.outcome == "accepted" and s.status == "approved_automatically" and waiting_for(s) is None
    assert s.final_offer.discount_percent == 10
    row = deal_row(store, deal_id)
    assert row["status"] == "won" and row["discount_percent"] == 10 and row["margin_percent"] > 10
    assert [m["sender"] for m in messages(store, deal_id)] == ["seller_ai", "buyer_ai", "seller_ai", "buyer_ai"]


def test_each_ai_move_bumps_the_version_and_turns_are_not_duplicated(store):
    engine, deal_id = make(store)
    engine.advance_ai(deal_id)
    engine.advance_ai(deal_id)
    s = store.load(deal_id)
    assert s.version == 2 and len(s.turns) == 2 and len(messages(store, deal_id)) == 2


def test_stalled_and_round_limit_end_as_lost_deals(store):
    engine, deal_id = make(store, seller=[reply(discount=4, days=60)], buyer=[reply(discount=12, advance=10, days=45)])
    s = run_ai(engine, deal_id)
    assert (s.outcome, s.status) == ("stalled", "stalled") and deal_row(store, deal_id)["status"] == "lost"
    engine, deal_id = make(store, seller=[reply(discount=4, days=60), reply(discount=6, days=60)],
                           buyer=[reply(discount=12, advance=10, days=45), reply(discount=11, advance=10, days=45)], max_rounds=2)
    assert run_ai(engine, deal_id).outcome == "max_rounds"


def test_walking_away(store):
    engine, deal_id = make(store, seller=[reply(discount=4, days=60)], buyer=[reply(action="walk_away")])
    s = run_ai(engine, deal_id)
    assert (s.outcome, s.final_offer) == ("walked_away", None) and deal_row(store, deal_id)["status"] == "lost"


# ----------------------------------------------------------------- human moves

def test_human_buyer_is_refused_for_rule_breaking_moves_and_told_what_is_allowed(store):
    engine, deal_id = make(store, buyer=[], modes=("ai", "human"))
    engine.advance_ai(deal_id)  # the seller AI opens
    assert waiting_for(store.load(deal_id)) == ("human", "buyer")
    before = store.load(deal_id).version
    result = engine.submit_human(deal_id, "procurement_officer", move_from_offer(offer(5, 10, 10)))
    assert not result.ok and any("B3" in p for p in result.problems) and result.suggestion is not None
    assert store.load(deal_id).version == before  # nothing was recorded


def test_human_buyer_plays_a_full_deal_with_the_ai(store):
    engine, deal_id = make(store, buyer=[], modes=("ai", "human"))
    engine.advance_ai(deal_id)
    assert engine.submit_human(deal_id, "procurement_officer", move_from_offer(offer(12, 10, 45), "Could you do 12%?")).ok
    engine.advance_ai(deal_id)
    assert engine.submit_human(deal_id, "procurement_officer", {"action": "accept", "message": "Deal."}).ok
    s = store.load(deal_id)
    assert s.outcome == "accepted" and [t.actor for t in s.turns] == ["ai", "human", "ai", "human"]
    assert [m["sender"] for m in messages(store, deal_id)][1] == "procurement_officer"


def test_human_seller_can_open(store):
    engine, deal_id = make(store, seller=[], buyer=[reply(discount=10, advance=10, days=45)], modes=("human", "ai"))
    assert waiting_for(store.load(deal_id)) == ("human", "seller")
    assert engine.submit_human(deal_id, "salesperson", move_from_offer(offer(4, 0, 60))).ok
    assert engine.advance_ai(deal_id) is not None


def test_a_move_out_of_turn_is_refused(store):
    engine, deal_id = make(store, buyer=[], modes=("ai", "human"))
    result = engine.submit_human(deal_id, "procurement_officer", move_from_offer(offer(12, 10, 45)))
    assert not result.ok and "not your turn" in result.problems[0]


def test_ai_does_not_move_while_it_is_a_humans_turn(store):
    engine, deal_id = make(store, seller=[], modes=("human", "ai"))
    assert engine.advance_ai(deal_id) is None


def test_a_secret_in_a_humans_message_is_refused(store):
    engine, deal_id = make(store, buyer=[], modes=("ai", "human"))
    engine.advance_ai(deal_id)
    result = engine.submit_human(deal_id, "procurement_officer",
                                 {**move_from_offer(offer(12, 10, 45)), "message": "Our budget is 5,40,000."})
    assert not result.ok


# ------------------------------------------------------------------ permissions

@pytest.mark.parametrize("role", ["sales_manager", "finance_head", "hacker"])
def test_managers_and_strangers_may_not_negotiate(store, role):
    engine, deal_id = make(store, buyer=[], modes=("ai", "human"))
    engine.advance_ai(deal_id)
    with pytest.raises(PermissionError):
        engine.submit_human(deal_id, role, move_from_offer(offer(12, 10, 45)))


def test_a_salesperson_can_never_speak_for_the_buyer(store):
    engine, deal_id = make(store, buyer=[], modes=("ai", "human"))
    engine.advance_ai(deal_id)  # now it is the human buyer's turn
    before = store.load(deal_id).version
    result = engine.submit_human(deal_id, "salesperson", move_from_offer(offer(12, 10, 45)))
    assert not result.ok and "not your turn" in result.problems[0]  # a salesperson acts only for the seller side
    assert store.load(deal_id).version == before


def test_take_over_is_only_for_your_own_side(store):
    engine, deal_id = make(store)
    with pytest.raises(PermissionError):
        engine.set_mode(deal_id, "finance_head", "human")
    with pytest.raises(PermissionError):
        engine.set_mode(deal_id, "sales_manager", "human")
    assert engine.set_mode(deal_id, "procurement_officer", "human") is True


def test_only_the_right_manager_may_decide(store):
    engine, deal_id = make(store, s=scenario(vendor_risk="medium"))
    run_ai(engine, deal_id)  # the buyer side needs the Finance Head (medium-risk vendor)
    for role in ("salesperson", "procurement_officer", "hacker"):
        with pytest.raises(PermissionError):
            engine.manager_decide(deal_id, role, True)
    # the Sales Manager is a real manager, but for the SELLER side: they cannot touch the buyer's approval
    assert engine.manager_decide(deal_id, "sales_manager", True) is False
    assert store.load(deal_id).status == "waiting_for_manager"


# ------------------------------------------------------- Take over / Let AI continue

def test_take_over_and_let_ai_continue(store):
    engine, deal_id = make(store)
    assert engine.set_mode(deal_id, "procurement_officer", "human")
    assert store.load(deal_id).modes["buyer"] == "human"
    assert not engine.set_mode(deal_id, "procurement_officer", "human")  # already human
    assert engine.set_mode(deal_id, "procurement_officer", "ai")
    events = [e["event"] for e in store.load(deal_id).events]
    assert events == ["take_over", "let_ai_continue"]
    with pytest.raises(ValueError):
        engine.set_mode(deal_id, "procurement_officer", "robot")


def test_taking_over_mid_deal_hands_the_buyers_turn_to_the_person(store):
    engine, deal_id = make(store)
    engine.advance_ai(deal_id)  # seller opens
    engine.set_mode(deal_id, "procurement_officer", "human")
    assert waiting_for(store.load(deal_id)) == ("human", "buyer") and engine.advance_ai(deal_id) is None


def test_no_mode_change_once_the_deal_is_over(store):
    engine, deal_id = make(store)
    run_ai(engine, deal_id)
    assert engine.set_mode(deal_id, "salesperson", "human") is False


# ------------------------------------------------------------- manager approvals

def borderline_setup(store, **kw):
    engine, deal_id = make(store, s=HIGH_MARGIN, seller=[reply(discount=4, days=60), reply(discount=12, advance=0, days=45)],
                           buyer=[], modes=("ai", "human"), **kw)
    engine.advance_ai(deal_id)
    assert engine.submit_human(deal_id, "procurement_officer", move_from_offer(offer(13, 0, 45))).ok
    return engine, deal_id


def test_a_borderline_offer_waits_for_the_sales_manager_who_approves(store):
    engine, deal_id = borderline_setup(store)
    s = store.load(deal_id)
    assert s.pending is not None and waiting_for(s) == ("manager", "seller")
    assert "Sales Manager" in s.pending["explanation"] and engine.advance_ai(deal_id) is None  # the AI waits
    assert engine.manager_decide(deal_id, "sales_manager", True)
    s = store.load(deal_id)
    assert (s.outcome, s.status, s.final_offer.discount_percent) == ("accepted", "approved_by_manager", 13)
    assert s.turns[-1].actor == "manager" and deal_row(store, deal_id)["status"] == "won"
    assert messages(store, deal_id)[-1]["sender"] == "manager"


def test_a_rejected_borderline_offer_is_countered_and_not_asked_again(store):
    engine, deal_id = borderline_setup(store)
    assert engine.manager_decide(deal_id, "sales_manager", False)
    s = store.load(deal_id)
    assert s.pending is None and s.outcome == "open" and waiting_for(s) == ("ai", "seller")
    turn = engine.advance_ai(deal_id)
    assert turn.offer.discount_percent == 12  # the seller's counter
    assert store.load(deal_id).pending is None


def test_escalation_can_be_switched_off(store):
    engine, deal_id = borderline_setup(store, escalate_borderline=False)
    assert store.load(deal_id).pending is None and waiting_for(store.load(deal_id)) == ("ai", "seller")


def test_a_manager_cannot_decide_when_nothing_is_waiting(store):
    engine, deal_id = make(store)
    assert engine.manager_decide(deal_id, "sales_manager", True) is False


# ------------------------------------------------------------- final approvals

def test_a_yellow_deal_waits_for_the_finance_head_then_is_approved(store):
    engine, deal_id = make(store, s=scenario(vendor_risk="medium"))
    s = run_ai(engine, deal_id)
    assert s.status == "waiting_for_manager" and waiting_for(s) == ("manager", "buyer")
    assert deal_row(store, deal_id)["status"] == "negotiating"
    assert engine.manager_decide(deal_id, "finance_head", True)
    s = store.load(deal_id)
    assert s.status == "approved_by_manager" and waiting_for(s) is None and deal_row(store, deal_id)["status"] == "won"
    assert not engine.manager_decide(deal_id, "finance_head", False)  # already decided


def test_a_yellow_deal_the_finance_head_rejects_is_lost(store):
    engine, deal_id = make(store, s=scenario(vendor_risk="medium"))
    run_ai(engine, deal_id)
    engine.manager_decide(deal_id, "finance_head", False)
    assert store.load(deal_id).status == "rejected_by_manager" and deal_row(store, deal_id)["status"] == "lost"


# ------------------------------------------------------- concurrency and failures

def test_only_one_browser_can_run_the_ai_turn(store):
    engine, deal_id = make(store)
    s = store.load(deal_id)
    assert store.claim(deal_id, s.version, 60) is True
    assert store.is_busy(deal_id)
    assert engine.advance_ai(deal_id) is None  # a second browser finds it taken
    assert store.claim(deal_id, s.version, 60) is False
    store.release(deal_id)
    assert engine.advance_ai(deal_id) is not None


def test_an_expired_claim_can_be_taken_again(store):
    _, deal_id = make(store)
    version = store.load(deal_id).version
    assert store.claim(deal_id, version, 10, now=1000)
    assert not store.claim(deal_id, version, 10, now=1005)
    assert store.claim(deal_id, version, 10, now=1011)


def test_a_stale_save_is_refused(store):
    _, deal_id = make(store)
    a, b = store.load(deal_id), store.load(deal_id)
    assert store.save(a, a.version) is True
    assert store.save(b, b.version) is False


def test_if_the_deal_changes_while_the_ai_thinks_its_move_is_dropped(store):
    engine, deal_id = make(store)

    def changes_the_deal(prompt, system):
        engine.set_mode(deal_id, "procurement_officer", "human")  # someone takes over mid-thought
        return reply(discount=4, days=60)

    engine.seller_llm = changes_the_deal
    assert engine.advance_ai(deal_id) is None
    s = store.load(deal_id)
    assert s.turns == [] and not store.is_busy(deal_id)


def test_a_spent_quota_stops_the_move_and_frees_the_claim(store):
    engine, deal_id = make(store, seller=[llm.QuotaExhausted("tokens per day")])
    with pytest.raises(llm.QuotaExhausted):
        engine.advance_ai(deal_id)
    assert not store.is_busy(deal_id) and store.load(deal_id).turns == []


# --------------------------------------------------------------------- privacy

def test_neither_side_receives_the_others_private_figures(store):
    engine, deal_id = make(store, s=HIGH_MARGIN)
    run_ai(engine, deal_id)
    s = store.load(deal_id)
    seller_json = json.dumps(engine.view_for(s, "seller"))
    buyer_json = json.dumps(engine.view_for(s, "buyer"))
    assert "540000" not in seller_json and '"budget"' not in seller_json  # the buyer's budget
    import re
    assert not re.search(r"(?<![\d.])40000(\.0)?(?![\d])", buyer_json)  # the unit cost as a stand-alone number
    assert '"unit_cost"' not in buyer_json and '"customer_risk"' not in buyer_json
    assert '"vendor_risk"' not in seller_json
    assert engine.view_for(s, "seller")["private"]["unit_cost"] == 40000.0
    assert engine.view_for(s, "buyer")["private"]["budget"] == 540000.0


def test_a_side_sees_its_own_internals_but_not_the_others(store):
    engine, deal_id = make(store)
    run_ai(engine, deal_id)
    s = store.load(deal_id)
    for side, other in (("seller", "buyer"), ("buyer", "seller")):
        for t in engine.view_for(s, side)["turns"]:
            assert ("cited_rules" in t) == (t["side"] == side)
            assert ("used_fallback" in t) == (t["side"] == side)


def test_pending_approval_is_only_visible_to_the_side_that_must_decide(store):
    engine, deal_id = borderline_setup(store)
    s = store.load(deal_id)
    assert engine.view_for(s, "seller")["pending"] is not None
    assert engine.view_for(s, "buyer")["pending"] is None


def test_incoming_offer_is_the_other_sides_latest(store):
    engine, deal_id = make(store)
    engine.advance_ai(deal_id)
    s = store.load(deal_id)
    assert incoming_offer(s, "buyer").discount_percent == 4 and incoming_offer(s, "seller") is None
