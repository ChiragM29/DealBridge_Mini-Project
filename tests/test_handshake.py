"""The handshake before a negotiation (DEALBRIDGE_HANDSHAKE=1, as serve_web.py runs it): a buying company sends a purchase request, the
seller accepts it, the buyer confirms it, and only then do the two AIs negotiate. Either side may say no, which ends the deal before any
bargaining. Then the rest runs as before: sign-offs by authority, the orders, the invoice, the goods received and the payment."""
import pytest
from fastapi.testclient import TestClient

import api
import auditlog
import auth
import db
from tests.test_api import login, play
from tests.test_app import passwords, web  # noqa: F401

SIDE_LOGIN = {"buyer": "bharat", "seller": "seller"}


@pytest.fixture
def client(web, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DEALBRIDGE_WORKFLOW", "1")  # the classic agents and their scripted replies agree at 10% off, 10% advance, 45 days
    monkeypatch.setenv("DEALBRIDGE_HANDSHAKE", "1")
    db_path, tmp = web
    con = db.connect(db_path)
    try:
        auth.add_company_logins(con, str(tmp / "demo_users.txt"))
    finally:
        con.close()
    api.SESSIONS.clear()
    return TestClient(api.app)


def company(tmp, side):
    """A browser logged in with that side's company login (Bharat Systems for the buyer)."""
    c = TestClient(api.app)
    r = c.post("/api/login", json={"username": SIDE_LOGIN[side], "password": passwords(tmp)[SIDE_LOGIN[side]]})
    assert r.status_code == 200, r.text
    return c


def as_role(c, role):
    assert c.post("/api/me/role", json={"role": role}).status_code == 200
    return c


def send_request(buyer, qty=10, budget=540000):
    as_role(buyer, "procurement_officer")
    me = buyer.get("/api/me").json()
    pid = next(p["id"] for p in buyer.get("/api/meta").json()["products"] if p["name"] == "Business laptop")
    r = buyer.post("/api/deals", json={"customer_id": me["company_id"], "product_id": pid, "qty": qty, "budget": budget})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def respond(c, deal_id, accept=True, note=""):
    return c.post(f"/api/deals/{deal_id}/respond", json={"accept": accept, "note": note})


def test_the_ais_wait_until_the_seller_accepts_and_the_buyer_confirms(client, web):  # noqa: F811
    db_path, tmp = web
    buyer, seller = company(tmp, "buyer"), company(tmp, "seller")
    deal_id = send_request(buyer)
    d = buyer.get(f"/api/deals/{deal_id}").json()
    assert d["waiting_for"] == {"kind": "accept", "side": "seller"} and d["status_text"] == "Waiting for the seller to accept the request"
    assert d["lane"] == "negotiating" and not d["can_respond"]
    assert buyer.post(f"/api/deals/{deal_id}/advance").json()["moved"] is False  # no AI talks before the handshake
    assert respond(buyer, deal_id).status_code == 400  # the buyer cannot confirm before the seller accepts

    as_role(seller, "credit_controller")
    assert respond(seller, deal_id).status_code == 403  # only the Salesperson or the Sales Manager answers a request
    as_role(seller, "salesperson")
    assert [t["kind"] for t in seller.get("/api/tasks").json()] == ["accept"]
    s = seller.get(f"/api/deals/{deal_id}").json()
    assert s["can_respond"] and s["lane"] == "your_move"
    d = respond(seller, deal_id, note="We have stock.").json()
    assert d["waiting_for"] == {"kind": "accept", "side": "buyer"} and d["handshake"]["seller"]["accepted"] is True
    assert seller.post(f"/api/deals/{deal_id}/advance").json()["moved"] is False  # still waiting for the buyer

    as_role(buyer, "requester")  # the Requester may confirm too (the task goes to the Procurement Officer when there is no requisition)
    assert buyer.get("/api/tasks").json() == []
    as_role(buyer, "procurement_officer")
    assert [t["kind"] for t in buyer.get("/api/tasks").json()] == ["accept"]
    d = respond(buyer, deal_id).json()
    assert d["waiting_for"]["kind"] == "ai" and d["status_text"] == "In progress"
    assert [e["event"] for e in d["events"]][:2] == ["request_answer", "request_answer"]  # both answers are in the conversation
    assert buyer.post(f"/api/deals/{deal_id}/advance").json()["moved"] is True  # now Meera speaks
    assert auditlog.counts(db_path)["request_decision"] == 2


def test_either_side_may_say_no_before_any_bargaining(client, web):  # noqa: F811
    db_path, tmp = web
    buyer, seller = company(tmp, "buyer"), company(tmp, "seller")
    first = send_request(buyer)
    as_role(seller, "sales_manager")
    d = respond(seller, first, accept=False, note="Out of stock this month.").json()
    assert d["outcome"] == "declined" and d["status_text"] == "Request declined" and d["phase"] == "close" and d["lane"] == "closed"
    assert respond(buyer, first).status_code == 400
    second = send_request(buyer)
    as_role(seller, "salesperson")
    respond(seller, second)
    d = respond(as_role(buyer, "procurement_officer"), second, accept=False).json()
    assert d["outcome"] == "declined" and d["turns"] == []
    con = db.connect(db_path)
    try:
        assert {r[0] for r in con.execute("SELECT status FROM deals WHERE deal_id IN (?, ?)", (first, second))} == {"lost"}
    finally:
        con.close()


def test_a_whole_deal_from_request_to_payment(client, web):  # noqa: F811
    """Two companies, each with its one login, take a deal through every step: the handshake, the AI negotiation, each company's
    sign-offs, then the orders, the goods received, the tax invoice and the payment."""
    db_path, tmp = web
    buyer, seller = company(tmp, "buyer"), company(tmp, "seller")
    deal_id = send_request(buyer)
    respond(as_role(seller, "salesperson"), deal_id)
    respond(as_role(buyer, "procurement_officer"), deal_id)
    d = play(buyer, deal_id)
    assert d["outcome"] == "accepted", d["status_text"]
    for _ in range(30):  # whoever has a task does it, on either side, until nothing is left
        progress = False
        for c, roles in ((buyer, auth.BUYER_STAFF), (seller, auth.SELLER_STAFF)):
            for role in roles:
                as_role(c, role)
                for t in c.get("/api/tasks").json():
                    if t.get("deal_id") != deal_id:
                        continue
                    if t["kind"] == "manager":
                        r = c.post(f"/api/deals/{deal_id}/decide", json={"approve": True})
                    elif t["kind"] == "signoff":
                        r = c.post(f"/api/deals/{deal_id}/signoff", json={"approve": True})
                    elif t["kind"] == "fulfil":
                        r = c.post(f"/api/deals/{deal_id}/fulfil", json={"step": t["step"]})
                    else:
                        continue
                    assert r.status_code == 200, (role, t, r.text)
                    progress = True
        if not progress:
            break
    final = seller.get(f"/api/deals/{deal_id}").json()
    assert final["status"] in ("approved_automatically", "approved_by_manager", "approved_after_signoffs") and final["lane"] == "won"
    assert final["paid"] and all(s["done"] for s in final["fulfilment"])
    for doc in ("purchase_order", "invoice", "quotation"):
        assert seller.get(f"/api/deals/{deal_id}/{doc}.pdf").content[:4] == b"%PDF"
    assert buyer.get(f"/api/deals/{deal_id}").json()["customer"] == "Bharat Systems"


def test_without_the_handshake_the_ais_start_at_once(web, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DEALBRIDGE_HANDSHAKE", "0")  # the tests and the old app: a request goes straight to the AIs
    api.SESSIONS.clear()
    c = TestClient(api.app)
    login(c, "procure")
    meta = c.get("/api/meta").json()
    deal_id = c.post("/api/deals", json={"customer_id": meta["customers"][0]["id"], "product_id": meta["products"][0]["id"], "qty": 2,
                                         "budget": 200000}).json()["id"]
    d = c.get(f"/api/deals/{deal_id}").json()
    assert d["waiting_for"]["kind"] == "ai" and d["handshake"] is None
