"""The website's API with the companies' paperwork on (as serve_web.py runs it): a requisition, the negotiation, the sign-offs by
authority, then the purchase order, the goods received, the tax invoice and the payment, each by the right person."""
import pytest
from fastapi.testclient import TestClient

import api
import db
from tests.test_api import login, play
from tests.test_app import low_risk_customer_index, web  # noqa: F401


@pytest.fixture
def client(web, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DEALBRIDGE_WORKFLOW", "1")  # the classic agents and their scripted replies agree at 10% off, 10% advance, 45 days
    api.SESSIONS.clear()
    return TestClient(api.app)


def laptop_and_low_risk_customer(client, db_path):
    meta = client.get("/api/meta").json()
    return meta["customers"][low_risk_customer_index(db_path)]["id"], next(p["id"] for p in meta["products"] if p["name"] == "Business laptop")


def tasks(client, username):
    login(client, username)
    return client.get("/api/tasks").json()


def test_a_requisition_is_raised_approved_and_ordered(client, web):  # noqa: F811
    login(client, "requester")
    cid, pid = laptop_and_low_risk_customer(client, web[0])
    assert client.post("/api/deals", json={"customer_id": cid, "product_id": pid, "qty": 10, "budget": 540000}).status_code == 403
    r = client.post("/api/requisitions", json={"department": "IT", "customer_id": cid, "product_id": pid, "qty": 10, "budget": 540000,
                                               "justification": "Laptops for ten new joiners.", "need_by": "2027-01-05"})
    assert r.status_code == 200, r.text
    rid, number = r.json()["id"], r.json()["number"]
    assert number.startswith("PR/")
    assert client.post(f"/api/requisitions/{rid}/decide", json={"approve": True}).status_code == 403  # a requester does not approve
    assert [t["kind"] for t in tasks(client, "purchasemgr")] == ["requisition"]
    login(client, "finance")
    assert client.post(f"/api/requisitions/{rid}/decide", json={"approve": True}).status_code == 403  # not the Finance Head's turn (under 15 lakh)
    login(client, "purchasemgr")
    assert client.post(f"/api/requisitions/{rid}/decide", json={"approve": True, "note": "Within budget."}).json()["status"] == "approved"
    assert [t["kind"] for t in tasks(client, "procure")] == ["order"]
    deal_id = client.post("/api/deals", json={"customer_id": 0, "product_id": 0, "qty": 1, "budget": 1, "requisition_id": rid}).json()["id"]
    d = client.get(f"/api/deals/{deal_id}").json()
    assert d["requisition"]["number"] == number and d["qty"] == 10 and d["private"]["budget"] == 540000  # the requisition's values were used
    reqs = client.get("/api/requisitions").json()
    assert reqs[0]["status"] == "ordered" and reqs[0]["deal_id"] == deal_id and not reqs[0]["can_order"]
    login(client, "sales")
    assert client.get("/api/requisitions").status_code == 403  # the seller never sees the buyer's requisitions


def test_a_deal_goes_from_agreement_to_payment_through_every_role(client, web):  # noqa: F811
    login(client, "procure")
    cid, pid = laptop_and_low_risk_customer(client, web[0])
    deal_id = client.post("/api/deals", json={"customer_id": cid, "product_id": pid, "qty": 10, "budget": 540000}).json()["id"]
    d = play(client, deal_id)
    assert d["outcome"] == "accepted" and d["status"] == "waiting_for_signoffs" and d["phase"] == "approve" and d["lane"] == "approval"
    assert [s["role"] for s in d["signoffs"]] == ["purchase_manager"] and not d["can_signoff"]
    login(client, "sales")
    seller = client.get(f"/api/deals/{deal_id}").json()
    assert [(s["role"], s["label"]) for s in seller["signoffs"]] == [("director", "Director")] and seller["status_text"] == "Agreed, waiting for sign-offs"

    # the sign-offs: the Director (a 10% discount) and the Purchase Manager (Rs 5.4 lakh)
    login(client, "stores")
    assert client.post(f"/api/deals/{deal_id}/signoff", json={"approve": True}).status_code == 403
    assert [t["kind"] for t in tasks(client, "director")] == ["signoff"]
    r = client.post(f"/api/deals/{deal_id}/signoff", json={"approve": True, "note": "Long-term customer."}).json()
    assert r["ok"] and r["deal"]["signoffs"][0]["by"] == "Vikram Desai" and r["deal"]["status"] == "waiting_for_signoffs"
    assert client.get(f"/api/deals/{deal_id}/purchase_order.pdf").status_code == 400  # no order before the buyer signs
    assert [t["kind"] for t in tasks(client, "purchasemgr")] == ["signoff"]
    d = client.post(f"/api/deals/{deal_id}/signoff", json={"approve": True}).json()["deal"]
    assert d["status"] == "approved_after_signoffs" and d["lane"] == "won" and d["phase"] == "close"
    po = client.get(f"/api/deals/{deal_id}/purchase_order.pdf")
    assert po.status_code == 200 and po.headers["content-type"] == "application/pdf" and po.content[:4] == b"%PDF"

    # the paperwork: goods received, invoice, payment released, payment received
    assert [t["step"] for t in tasks(client, "stores")] == ["goods_received"]
    assert [t["step"] for t in tasks(client, "receivables")] == ["invoice"]
    assert tasks(client, "payables") == []  # nothing to pay before the goods and the invoice
    login(client, "payables")
    early = client.post(f"/api/deals/{deal_id}/fulfil", json={"step": "payment_released"})
    assert early.status_code == 400 and "Tax invoice issued" in early.json()["detail"]
    login(client, "stores")
    assert client.post(f"/api/deals/{deal_id}/fulfil", json={"step": "goods_received", "note": "All 10 received."}).json()["entry"]["number"].startswith("GRN/")
    login(client, "sales")
    assert client.post(f"/api/deals/{deal_id}/fulfil", json={"step": "invoice"}).status_code == 403  # only Accounts Receivable invoices
    assert client.get(f"/api/deals/{deal_id}/invoice.pdf").status_code == 400
    login(client, "receivables")
    assert client.post(f"/api/deals/{deal_id}/fulfil", json={"step": "invoice"}).status_code == 200
    inv = client.get(f"/api/deals/{deal_id}/invoice.pdf")
    assert inv.status_code == 200 and inv.content[:4] == b"%PDF"
    assert [t["step"] for t in tasks(client, "payables")] == ["payment_released"]
    assert client.post(f"/api/deals/{deal_id}/fulfil", json={"step": "payment_released"}).status_code == 200
    login(client, "receivables")
    d = client.post(f"/api/deals/{deal_id}/fulfil", json={"step": "payment_received"}).json()["deal"]
    assert d["paid"] and all(s["done"] for s in d["fulfilment"])
    con = db.connect(web[0])
    try:
        assert con.execute("SELECT days_late FROM deals WHERE deal_id = ?", (deal_id,)).fetchone()[0] is not None  # the reminders stop
    finally:
        con.close()
    login(client, "director")
    assert any(r["event"] == "fulfilment_step" for r in client.get("/api/audit").json()["rows"])


def test_the_new_roles_log_in_to_their_own_side(client):
    for username, side in (("credit", "seller"), ("legal", "seller"), ("receivables", "seller"), ("requester", "buyer"), ("stores", "buyer"),
                           ("payables", "buyer"), ("purchasemgr", "buyer"), ("director", "seller")):
        assert login(client, username)["side"] == side
    login(client, "stores")
    assert client.post("/api/quotes/read", data={"samples": "quote_demo_a.pdf"}).status_code == 403  # quotations are for purchasing
    assert client.get("/api/dashboard").status_code == 403
    login(client, "credit")
    assert client.get("/api/dashboard").status_code == 200
