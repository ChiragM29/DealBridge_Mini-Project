"""Purchase requisitions (requisitions.py): raised by a department, approved by authority, then ordered once."""
from datetime import date

import pytest

import db
import requisitions

TODAY = date(2026, 12, 3)


@pytest.fixture
def con(tmp_path):
    c = db.init_db(str(tmp_path / "req.db"))
    db.load_seed(c, "data")
    yield c
    c.close()


def raise_one(con, budget=540000, **kw):
    args = dict(requested_by="requester", department="IT", customer_id=1, product_id=1, qty=10, budget=budget,
                justification="Ten new joiners in January need laptops.", need_by="2027-01-05", today=TODAY)
    args.update(kw)
    return requisitions.create(con, **args)


def test_a_requisition_gets_a_number_and_waits_for_the_purchase_manager(con):
    r = requisitions.get(con, raise_one(con))
    assert r["number"] == "PR/2026/00001" and r["status"] == "waiting" and r["waiting_for"] == "purchase_manager"
    assert r["product"] == "Business laptop" and r["department"] == "IT" and r["deal_id"] is None


@pytest.mark.parametrize("kw, message", [({"qty": 0}, "positive"), ({"budget": -5}, "positive"), ({"department": "Canteen"}, "Department"),
                                         ({"justification": "   "}, "why"), ({"customer_id": 9999}, "No such customer")])
def test_a_requisition_must_be_complete(con, kw, message):
    with pytest.raises(ValueError, match=message):
        raise_one(con, **kw)


def test_only_the_next_approver_decides(con):
    rid = raise_one(con)
    with pytest.raises(PermissionError, match="Purchase Manager"):
        requisitions.decide(con, rid, "finance_head", True)
    r = requisitions.decide(con, rid, "purchase_manager", True, by="Deepa Iyer", note="Within the IT budget.", today=TODAY)
    assert r["status"] == "approved" and r["approvals"][0]["by"] == "Deepa Iyer" and r["approvals"][0]["at"] == "2026-12-03"
    with pytest.raises(ValueError, match="already approved"):
        requisitions.decide(con, rid, "purchase_manager", False)


def test_a_big_requisition_also_needs_the_finance_head(con):
    rid = raise_one(con, budget=20_00_000)
    assert requisitions.decide(con, rid, "purchase_manager", True)["status"] == "waiting"
    assert requisitions.get(con, rid)["waiting_for"] == "finance_head"
    assert requisitions.decide(con, rid, "finance_head", True)["status"] == "approved"


def test_a_rejected_requisition_cannot_be_ordered(con):
    rid = raise_one(con)
    assert requisitions.decide(con, rid, "purchase_manager", False, note="Use the spare laptops first.")["status"] == "rejected"
    with pytest.raises(ValueError, match="approved"):
        requisitions.mark_ordered(con, rid, 501)


def test_an_approved_requisition_is_ordered_once(con):
    rid = raise_one(con)
    requisitions.decide(con, rid, "purchase_manager", True)
    requisitions.mark_ordered(con, rid, 501)
    r = requisitions.get(con, rid)
    assert r["status"] == "ordered" and r["deal_id"] == 501
    with pytest.raises(ValueError):
        requisitions.mark_ordered(con, rid, 502)
    assert [x["requisition_id"] for x in requisitions.list_all(con)] == [rid]
