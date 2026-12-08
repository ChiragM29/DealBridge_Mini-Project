"""The companies' paperwork on a negotiated deal (session.Engine with the workflow on): the sign-offs by authority, then the orders,
the tax invoice, the goods received and the payment, each by the right person and in the right order."""
import pytest

import auditlog
from session import APPROVED, waiting_for
from tests.test_session import deal_row, make, run_ai, store  # noqa: F401  (store is a fixture)


def agreed(store):  # noqa: F811
    """The scripted deal ends at 10% off, 10% advance, 45 days for 10 laptops (Rs 5.4 lakh) with a low-risk customer: the
    Director signs for the discount (DOA-S4) and the Purchase Manager for the value (DOA-B1)."""
    engine, deal_id = make(store, workflow=True)
    s = run_ai(engine, deal_id)
    assert s.outcome == "accepted" and s.final_offer.discount_percent == 10
    return engine, deal_id


def test_without_the_paperwork_a_deal_ends_as_before(store):  # noqa: F811
    engine, deal_id = make(store)
    s = run_ai(engine, deal_id)
    assert s.status == "approved_automatically" and s.signoffs == {} and s.fulfilment == {} and not s.workflow


def test_an_agreed_deal_waits_for_the_director_and_the_purchase_manager(store):  # noqa: F811
    engine, deal_id = agreed(store)
    s = store.load(deal_id)
    assert s.status == "waiting_for_signoffs" and s.workflow
    assert [step["role"] for step in s.signoffs["seller"]] == ["director"]
    assert [step["role"] for step in s.signoffs["buyer"]] == ["purchase_manager"]
    assert waiting_for(s) == ("signoff", "seller") and s.fulfilment == {}
    assert deal_row(store, deal_id)["status"] == "negotiating"  # not won until both companies have signed


def test_both_companies_sign_then_the_orders_get_numbers(store):  # noqa: F811
    engine, deal_id = agreed(store)
    assert engine.signoff(deal_id, "director", True, by="Vikram Desai", note="Strategic customer.")
    s = store.load(deal_id)
    assert s.status == "waiting_for_signoffs" and s.signoffs["seller"][0]["by"] == "Vikram Desai"
    assert s.signoffs["seller"][0]["note"] == "Strategic customer." and waiting_for(s) == ("signoff", "buyer")
    assert engine.signoff(deal_id, "purchase_manager", True)
    s = store.load(deal_id)
    assert s.status == "approved_after_signoffs" and s.status in APPROVED
    assert set(s.fulfilment) == {"purchase_order", "sales_order"}
    assert s.fulfilment["purchase_order"]["number"].startswith("PO/") and s.fulfilment["purchase_order"]["number"].endswith(f"{deal_id:05d}")
    assert deal_row(store, deal_id)["status"] == "won" and waiting_for(s) is None
    events = [r["event"] for r in auditlog.recent(store.path, 50)]
    assert events.count("signoff_decision") == 2


def test_only_the_next_person_in_the_chain_may_sign(store):  # noqa: F811
    engine, deal_id = agreed(store)
    with pytest.raises(PermissionError):
        engine.signoff(deal_id, "salesperson", True)  # negotiators do not sign off their own deal
    with pytest.raises(PermissionError):
        engine.signoff(deal_id, "stores", True)  # not an approver at all
    assert engine.signoff(deal_id, "credit_controller", True) is False  # an approver, but not needed for this deal
    assert engine.signoff(deal_id, "finance_head", True) is False  # the buyer's chain only needs the Purchase Manager
    assert store.load(deal_id).status == "waiting_for_signoffs"


def test_one_refusal_stops_the_deal(store):  # noqa: F811
    engine, deal_id = agreed(store)
    assert engine.signoff(deal_id, "director", False, note="Too much discount.")
    s = store.load(deal_id)
    assert s.status == "rejected_in_signoff" and s.fulfilment == {}
    assert deal_row(store, deal_id)["status"] == "lost"
    assert engine.signoff(deal_id, "purchase_manager", True) is False


def test_the_steps_after_the_signoffs_are_done_by_the_right_people_in_order(store):  # noqa: F811
    engine, deal_id = agreed(store)
    engine.signoff(deal_id, "director", True)
    engine.signoff(deal_id, "purchase_manager", True)
    with pytest.raises(PermissionError):
        engine.fulfil(deal_id, "stores", "invoice")  # only Accounts Receivable issues the invoice
    with pytest.raises(ValueError, match="Tax invoice issued"):
        engine.fulfil(deal_id, "accounts_payable", "payment_released")  # no invoice and no goods received yet
    grn = engine.fulfil(deal_id, "stores", "goods_received", by="Ravi Naik", note="10 laptops, sealed boxes, serials checked.")
    assert grn["number"].startswith("GRN/") and grn["by"] == "Ravi Naik"
    assert engine.fulfil(deal_id, "accounts_receivable", "invoice")["number"].startswith("INV/")
    assert engine.fulfil(deal_id, "accounts_payable", "payment_released")["number"].startswith("PAY/")
    assert engine.fulfil(deal_id, "accounts_receivable", "payment_received")["number"].startswith("RCPT/")
    with pytest.raises(ValueError, match="already done"):
        engine.fulfil(deal_id, "accounts_receivable", "invoice")
    s = store.load(deal_id)
    assert list(s.fulfilment) == ["purchase_order", "sales_order", "goods_received", "invoice", "payment_released", "payment_received"]


def test_no_paperwork_before_the_signoffs(store):  # noqa: F811
    engine, deal_id = agreed(store)
    with pytest.raises(ValueError, match="not signed off"):
        engine.fulfil(deal_id, "stores", "goods_received")
    with pytest.raises(ValueError, match="No step"):
        engine.fulfil(deal_id, "stores", "purchase_order")  # the system issues orders, nobody types them


def test_each_side_sees_only_its_own_signoffs_but_both_see_the_orders(store):  # noqa: F811
    engine, deal_id = agreed(store)
    engine.signoff(deal_id, "director", True)
    engine.signoff(deal_id, "purchase_manager", True)
    s = store.load(deal_id)
    seller, buyer = engine.view_for(s, "seller"), engine.view_for(s, "buyer")
    assert [x["role"] for x in seller["signoffs"]] == ["director"] and [x["role"] for x in buyer["signoffs"]] == ["purchase_manager"]
    assert seller["fulfilment"] == buyer["fulfilment"] and "purchase_order" in buyer["fulfilment"]
    assert seller["workflow"] and buyer["workflow"]
