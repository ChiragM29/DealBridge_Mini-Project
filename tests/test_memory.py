"""B8: simulated past negotiations, stored in ChromaDB, retrieved per customer or vendor and shown to the agents."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

import memory
from generate_data import ANCHOR_DATE, make_vendors
from memory import NegotiationMemory, PastNegotiation, generate_history, load_history
from rag import HashingEmbedder


@pytest.fixture(scope="module")
def history():
    return load_history("data")


@pytest.fixture(scope="module")
def mem(history):
    return NegotiationMemory(history, HashingEmbedder())


def record(nid, kind="customer", partner=1, name="Kaveri Tech", product="Business laptop", day="2026-01-05", outcome="won", discount=8.0,
           first_ask=12.0, rounds=3, days=45, advance=0.0, lever="discount", late=None):
    return PastNegotiation(nid, kind, partner, name, product, 10, day, outcome, rounds, first_ask, discount, advance, days, lever, late)


# ------------------------------------------------------------------------------ the simulated history

def test_the_history_is_repeatable_and_a_different_seed_gives_a_different_one(history):
    again = load_history("data")
    assert again == history
    assert load_history("data", seed=7) != history


def test_every_customer_and_vendor_has_a_history_and_the_fields_make_sense(history):
    customers = pd.read_csv("data/customers.csv")
    assert {r.partner_id for r in history if r.partner_kind == "customer"} == set(customers["customer_id"])
    assert {r.partner_id for r in history if r.partner_kind == "vendor"} == set(make_vendors()["vendor_id"])
    assert len({r.nid for r in history}) == len(history)
    for r in history:
        assert 1 <= r.rounds <= 5 and 0 <= r.discount <= 12 and r.first_ask >= r.discount and r.outcome in ("won", "lost")
        assert r.lever in memory.LEVERS and r.payment_days in (45, 60)
        assert date.fromisoformat(r.day) < ANCHOR_DATE.date() and r.day >= (ANCHOR_DATE - pd.Timedelta(days=730)).date().isoformat()
        assert (r.late_days is not None) == (r.partner_kind == "vendor" and r.outcome == "won")


def test_the_hidden_rules_are_there_to_be_found(mem):
    by_customer = pd.read_csv("data/customers.csv").set_index("customer_id")
    rows = [(by_customer.loc[cid, "size"], mem.profile("customer", cid)) for cid in by_customer.index]
    rows = [(size, p) for size, p in rows if p and p["won"] >= 3]
    settle = pd.Series({i: p["settle"] for i, (size, p) in enumerate(rows)})
    sizes = pd.Series({i: size for i, (size, p) in enumerate(rows)})
    assert settle.groupby(sizes).mean()["medium"] > settle.groupby(sizes).mean()["micro"] + 2  # bigger firms settle at bigger discounts
    assert settle.std() > 1.0  # and customers of the same size still differ from each other: that is what only memory can know
    risk = make_vendors().set_index("vendor_id")["risk_level"]
    late = {risk[v]: np.mean([p["late_days"] for vid in risk.index if risk[vid] == risk[v] and (p := mem.profile("vendor", vid)) and p.get("late_days") is not None])
            for v in risk.index}
    assert late["low"] < late["medium"] < late["high"]


def test_a_note_reads_in_plain_words():
    won = record(1, discount=8.0, first_ask=12.0, rounds=1, late=1.0, partner=1, kind="vendor")
    assert won.note == "10 x Business laptop: asked 12% first, settled at 8% with 45 days to pay after 1 round, closed by a bigger discount. Delivered 1 day late."
    lost = record(2, outcome="lost", discount=5.0, first_ask=11.5, rounds=4, lever="payment_days")
    assert lost.note == ("10 x Business laptop: asked 11.5% first; no deal after 4 rounds, stuck on the payment period (5% was the last discount on the table).")


# ------------------------------------------------------------------------------ searching

def test_a_search_is_limited_to_one_partner_and_prefers_the_same_product():
    records = [record(1, product="Business laptop"), record(2, product="Office printer"), record(3, product="Tablet"),
               record(4, partner=2, name="Other Co", product="Business laptop")]
    m = NegotiationMemory(records, HashingEmbedder())
    found = m.recall("customer", 1, "Business laptop 12", k=3)
    assert [r.nid for r in found][0] == 1 and {r.nid for r in found} == {1, 2, 3}  # never Other Co's negotiation
    assert [r.nid for r in m.recall("customer", 1, "Tablet", k=1)] == [3]
    assert m.recall("customer", 99) == [] and m.recall("vendor", 1) == []
    assert [r.nid for r in m.recall("customer", 2, "anything", k=5)] == [4]


def test_equal_scores_always_come_back_in_the_same_order_newest_first():
    # the same note on three days scores the same for any query: the index may return them in any order, the recall may not
    # (found on 11 Nov: the Seller AI's briefing changed between restarts, so the demo's saved replies stopped matching)
    records = [record(nid, day=day) for nid, day in ((5, "2025-03-01"), (2, "2026-02-01"), (9, "2024-07-01"))]
    for _ in range(3):
        m = NegotiationMemory(records, HashingEmbedder())
        assert [r.nid for r in m.recall("customer", 1, "Business laptop 10", k=2)] == [2, 5]


def test_kinds_do_not_mix_even_when_the_ids_match():
    m = NegotiationMemory([record(1, kind="customer", partner=3, name="C"), record(2, kind="vendor", partner=3, name="V")], HashingEmbedder())
    assert [r.nid for r in m.recall("customer", 3)] == [1] and [r.nid for r in m.recall("vendor", 3)] == [2]


def test_history_is_newest_first_and_the_profile_adds_it_up():
    m = NegotiationMemory([record(1, day="2025-01-01", discount=6.0, first_ask=10.0), record(2, day="2026-03-01", discount=8.0, first_ask=14.0),
                           record(3, day="2026-02-01", outcome="lost", discount=4.0, first_ask=9.0), record(4, day="2026-04-01", discount=10.0, first_ask=15.0, days=60, lever="payment_days")],
                          HashingEmbedder())
    assert [r.nid for r in m.history("customer", 1)] == [4, 2, 3, 1]
    p = m.profile("customer", 1)
    assert (p["n"], p["won"]) == (4, 3) and p["win_rate"] == 0.75 and p["settle"] == 8.0 and (p["settle_low"], p["settle_high"]) == (6.0, 10.0)
    assert p["days"] == 45 and p["first_ask_gap"] == pytest.approx(5.0)  # (4 + 6 + 5) / 3 and p["last_day"] == "2026-04-01" and p["lever"] == "discount"
    early = m.profile("customer", 1, before="2026-02-15")  # only what was known then
    assert early["n"] == 2 and early["settle"] == 6.0
    assert m.profile("customer", 2) is None


def test_a_memory_needs_something_to_remember():
    with pytest.raises(ValueError):
        NegotiationMemory([], HashingEmbedder())


def test_the_search_survives_losing_the_in_memory_collection():
    m = NegotiationMemory([record(1), record(2, product="Tablet")], HashingEmbedder())
    m._client.delete_collection(m._name)
    assert len(m.recall("customer", 1, "Tablet", k=2)) == 2


# ------------------------------------------------------------------------------ what the agents read

def test_the_seller_is_briefed_on_the_customer_and_told_not_to_quote_it(mem, history):
    cust = next(r for r in history if r.partner_kind == "customer")
    text = mem.seller_briefing(cust.partner_name, cust.product_name, cust.qty)
    p = mem.profile("customer", cust.partner_id)
    assert text.startswith("WHAT WE REMEMBER ABOUT THIS CUSTOMER") and f"{p['n']} earlier negotiations" in text
    assert f"{p['won']} of {p['n']} ended in a deal" in text and "never quote it back" in text and "changes nothing that is allowed" in text
    assert "most similar earlier negotiations" in text
    assert "unit cost" not in text.lower() and "margin" not in text.lower()  # the seller's secrets stay out of the prompt text


def test_the_buyer_is_briefed_on_the_vendor_including_late_deliveries(mem):
    vid = next(v for v in make_vendors()["vendor_id"] if mem.profile("vendor", v)["won"])
    text = mem.buyer_briefing(vid, "Tablet", 12)
    assert text.startswith("WHAT WE REMEMBER ABOUT THIS VENDOR") and "deliveries were on average" in text and "never quote it back" in text
    assert "budget" not in text.lower()  # the buyer's secret stays out of the prompt text too


def test_a_stranger_gets_a_plain_answer(mem):
    assert "no earlier negotiations" in mem.seller_briefing("Nobody Ltd", "Tablet")
    assert "not bought from this vendor" in mem.buyer_briefing(999, "Tablet")


def test_the_lost_deals_are_remembered_too():
    m = NegotiationMemory([record(1, outcome="lost", discount=3.0), record(2, outcome="lost", discount=4.0)], HashingEmbedder())
    text = m.seller_briefing("Kaveri Tech", "Business laptop")
    assert "None of its 2 earlier negotiations ended in a deal" in text
