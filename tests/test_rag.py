import pytest

from rag import HashingEmbedder, PolicyIndex, parse_policy
from retrieval_questions import BUYER_QUESTIONS, SELLER_QUESTIONS, hit_rates


@pytest.fixture(scope="module")
def seller():
    return PolicyIndex("seller", embedder=HashingEmbedder())


@pytest.fixture(scope="module")
def buyer():
    return PolicyIndex("buyer", embedder=HashingEmbedder())


def test_parser_finds_every_rule_and_guidance_note(seller, buyer):
    s_ids = {c.rule_id for c in seller.chunks}
    b_ids = {c.rule_id for c in buyer.chunks}
    assert s_ids == {f"S{i}" for i in range(1, 13)} | {f"SG{i}" for i in range(1, 10)}
    assert b_ids == {f"B{i}" for i in range(1, 10)} | {f"BG{i}" for i in range(1, 9)}


def test_kinds_and_sections_are_recorded(seller):
    assert seller.get("S2").kind == "rule" and seller.get("SG1").kind == "guidance"
    assert seller.get("S2").section == "Pricing Rules"
    assert seller.get("S6").section == "Payment Rules"


def test_headings_and_introductions_are_not_indexed():
    text = "TITLE LINE\n\nPURPOSE\n\nSome introduction.\n\nS1. First rule.\nWhy: reason.\n\nSG1. A note."
    chunks = parse_policy(text, "seller")
    assert [c.rule_id for c in chunks] == ["S1", "SG1"]
    assert "Why: reason." in chunks[0].text


def test_each_side_only_sees_its_own_policy(seller, buyer):
    for question, _ in BUYER_QUESTIONS + SELLER_QUESTIONS:
        assert all(c.rule_id.startswith("S") for c in seller.search(question, k=5))
        assert all(c.rule_id.startswith("B") for c in buyer.search(question, k=5))


def test_search_returns_requested_number_sorted_by_closeness(seller):
    found = seller.search("maximum discount", k=4)
    assert len(found) == 4
    assert [c.distance for c in found] == sorted(c.distance for c in found)


def test_exact_topic_comes_first(seller):
    assert seller.search("maximum discount allowed", k=1)[0].rule_id == "S2"


def test_two_indexes_in_one_process_do_not_disturb_each_other(seller):
    other = PolicyIndex("seller", embedder=HashingEmbedder())
    for index in (seller, other):
        assert index.count() == len(index.chunks)
        assert len(index.search("discount", k=50)) == len(index.chunks)
        assert index.rebuilds == 0  # nothing had to be repaired


def test_offline_embedder_finds_the_right_rule_most_of_the_time(seller, buyer):
    s_rates, _ = hit_rates(seller, SELLER_QUESTIONS)
    b_rates, _ = hit_rates(buyer, BUYER_QUESTIONS)
    # the offline embedder is only the fallback; the default hybrid search is measured by eval_rag.py
    assert s_rates[3] >= 0.7 and b_rates[3] >= 0.8


def test_unknown_side_is_rejected():
    with pytest.raises(ValueError):
        PolicyIndex("manager", embedder=HashingEmbedder())


def test_index_repairs_itself_if_its_data_disappears():
    index = PolicyIndex("seller", embedder=HashingEmbedder())
    index._client.delete_collection(index._collection.name)  # simulate the in-memory data vanishing
    found = index.search("maximum discount allowed", k=3)
    assert found and found[0].rule_id == "S2" and index.rebuilds == 1
    assert index.count() == len(index.chunks)


def test_count_also_repairs_an_index_that_lost_its_rules():
    index = PolicyIndex("buyer", embedder=HashingEmbedder())
    index._client.delete_collection(index._collection.name)
    assert index.count() == len(index.chunks) and index.rebuilds == 1


def test_the_same_query_gives_the_same_rules_in_the_same_order_in_every_index():
    # equal scores (a query sharing no word with several rules) must not come back in a different order after a restart
    runs = [PolicyIndex("seller", embedder=HashingEmbedder()).search("zzz unrelated words", k=5) for _ in range(3)]
    assert len({tuple(c.rule_id for c in r) for r in runs}) == 1
    for a, b in zip(runs[0], runs[0][1:]):
        if round(a.distance, 6) == round(b.distance, 6):
            assert a.rule_id < b.rule_id  # equally far: then in rule order
