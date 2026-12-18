"""The company logins: one username and password for each company, which works in any of that company's six roles and switches
between them on the top bar. Five buying companies (buyer is Deccan Tech; bharat, ganga, mysore, vijaya) and five selling ones
(seller is Sahyadri Systems; the others are in test_selling_companies.py). A buying company sees only its own requisitions, deals,
tasks, audit lines and people; the seller sees the deals of every buyer that asked it. A person's own login keeps its one role, and no login works in the other side's roles."""
import pytest
from fastapi.testclient import TestClient

import api
import auditlog
import auth
import db
from tests.test_app import passwords, web  # noqa: F401

BUYERS = ("buyer", "bharat", "ganga", "mysore", "vijaya")


@pytest.fixture
def client(web, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DEALBRIDGE_WORKFLOW", "1")
    db_path, tmp = web
    con = db.connect(db_path)
    try:
        assert auth.add_company_logins(con, str(tmp / "demo_users.txt")) == [u for u, _, _ in auth.COMPANY_LOGINS]
    finally:
        con.close()
    api.SESSIONS.clear()
    return TestClient(api.app)


def log_in(client, tmp, username):
    r = client.post("/api/login", json={"username": username, "password": passwords(tmp)[username]})
    assert r.status_code == 200, r.text
    return r.json()


def device(tmp, username, role=None):
    """Another person's browser, logged in, working as the given role."""
    c = TestClient(api.app)
    log_in(c, tmp, username)
    if role:
        assert switch(c, role).status_code == 200
    return c


def switch(client, role):
    return client.post("/api/me/role", json={"role": role})


def laptop(client):
    return next(p["id"] for p in client.get("/api/meta").json()["products"] if p["name"] == "Business laptop")


def raise_and_order(c, qty=2):
    """As a buying company login: raise a requisition, approve it and send the purchase request. Returns (requisition id, deal id)."""
    switch(c, "requester")
    me = c.get("/api/me").json()
    r = c.post("/api/requisitions", json={"department": "IT", "customer_id": me["company_id"], "product_id": laptop(c), "qty": qty, "budget": 60000 * qty,
                                          "justification": "Laptops for new joiners.", "need_by": "2027-01-05"})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    switch(c, "purchase_manager")
    assert c.post(f"/api/requisitions/{rid}/decide", json={"approve": True}).json()["status"] == "approved"
    switch(c, "procurement_officer")
    r = c.post("/api/deals", json={"customer_id": 0, "product_id": 0, "qty": 1, "budget": 1, "requisition_id": rid})
    assert r.status_code == 200, r.text
    return rid, r.json()["id"]


def test_the_main_seller_and_five_buying_companies_each_with_one_login(client, web):  # noqa: F811
    db_path, tmp = web
    con = db.connect(db_path)
    try:
        companies = {}
        for username in BUYERS + ("seller",):
            u = auth.get_user(con, username)
            assert u.all_roles and u.is_admin and u.active and not u.must_change
            assert u.roles == (auth.SELLER_STAFF if username == "seller" else auth.BUYER_STAFF)
            stored = con.execute("SELECT password_hash FROM users WHERE username = ?", (username,)).fetchone()[0]
            assert auth.verify_password(passwords(tmp)[username], stored)
            if username != "seller":
                companies[username] = con.execute("SELECT name FROM customers WHERE customer_id = ?", (u.company_id,)).fetchone()[0]
        assert companies == auth.BUYER_COMPANIES  # five different buying companies, each one a customer of the seller
        assert auth.get_user(con, "seller").company_id is None
        assert auth.get_user(con, "procure").roles == ("procurement_officer",)  # a person's own login keeps its one role
        assert auth.add_company_logins(con, str(tmp / "demo_users.txt")) == []  # made once only
    finally:
        con.close()
    first_words = [line.split()[0] for line in (tmp / "demo_users.txt").read_text(encoding="utf8").splitlines() if line.strip()]
    assert all(first_words.count(u) == 1 for u in BUYERS + ("seller",))
    shown = client.get("/api/health").json()["companies"]["buyers"]  # the login page's list of buying companies
    assert [(b["username"], b["name"]) for b in shown] == list(auth.BUYER_COMPANIES.items())


def test_a_buying_company_login_raises_approves_and_orders_by_switching_roles(client, web):  # noqa: F811
    db_path, tmp = web
    me = log_in(client, tmp, "bharat")
    assert me["all_roles"] and me["role"] == "procurement_officer" and me["company"] == "Bharat Systems"
    assert [r["role"] for r in me["roles"]] == list(auth.BUYER_STAFF)
    assert switch(client, "requester").json()["label"] == "Requester"
    other = next(c["id"] for c in client.get("/api/meta").json()["customers"] if c["name"] == "Ganga Tech")
    r = client.post("/api/requisitions", json={"department": "IT", "customer_id": other, "product_id": laptop(client), "qty": 2, "budget": 120000,
                                               "justification": "x", "need_by": "2027-01-05"})
    assert r.status_code == 400 and "Bharat Systems" in r.json()["detail"]  # it buys for itself only
    rid, deal_id = raise_and_order(client)
    switch(client, "requester")
    assert client.post(f"/api/requisitions/{rid}/decide", json={"approve": True}).status_code == 403  # each role still does only its own step
    assert client.get(f"/api/deals/{deal_id}").json()["customer"] == "Bharat Systems"
    assert auditlog.counts(db_path)["role_switched"] >= 4  # every switch is in the audit log


def test_a_buying_company_sees_only_its_own_work_and_the_seller_sees_all(client, web):  # noqa: F811
    db_path, tmp = web
    bharat = device(tmp, "bharat")
    rid, deal_id = raise_and_order(bharat)
    ganga = device(tmp, "ganga")
    assert ganga.get("/api/deals").json() == [] and ganga.get(f"/api/deals/{deal_id}").status_code == 404
    for path in ("advance", "seat", "decide", "signoff", "fulfil"):
        assert ganga.post(f"/api/deals/{deal_id}/{path}", json={"mode": "ai", "approve": True, "step": "goods_received"}).status_code == 404
    assert ganga.get(f"/api/deals/{deal_id}/purchase_order.pdf").status_code == 404
    switch(ganga, "purchase_manager")
    assert ganga.get("/api/requisitions").json() == [] and ganga.get("/api/tasks").json() == []
    assert ganga.post(f"/api/requisitions/{rid}/decide", json={"approve": False}).status_code == 404
    switch(ganga, "finance_head")
    assert not any("PR/" in str(r.get("detail")) for r in ganga.get("/api/audit").json()["rows"])  # nor Bharat's audit lines
    assert ganga.get("/api/approvals").json() == []
    assert [d["id"] for d in bharat.get("/api/deals").json()] == [deal_id]
    seller = device(tmp, "seller")
    assert deal_id in [d["id"] for d in seller.get("/api/deals").json()]  # the seller deals with every buyer
    assert seller.get(f"/api/deals/{deal_id}").json()["customer"] == "Bharat Systems"


def test_each_buying_company_runs_its_own_people_and_shares_the_buying_rules(client, web):  # noqa: F811
    db_path, tmp = web
    bharat, ganga = device(tmp, "bharat"), device(tmp, "ganga")
    assert [s["username"] for s in bharat.get("/api/admin/staff").json()["staff"]] == ["bharat"]
    r = bharat.post("/api/admin/staff", json={"username": "anil.b", "full_name": "Anil Bhat", "role": "stores", "password": "Temp-pass-2026"})
    assert r.status_code == 200, r.text
    assert [s["username"] for s in bharat.get("/api/admin/staff").json()["staff"]] == ["bharat", "anil.b"]
    assert "anil.b" not in [s["username"] for s in ganga.get("/api/admin/staff").json()["staff"]]
    assert ganga.post("/api/admin/staff/anil.b", json={"active": False}).status_code == 404  # another company's person
    assert bharat.post("/api/admin/staff/bharat", json={"is_admin": False}).status_code == 400  # cannot drop its own right
    # Deccan Tech (the buyer login) becomes the main buying company; it keeps the shared rules, the others read them
    deccan = device(tmp, "buyer")
    me = deccan.get("/api/me").json()
    assert deccan.post("/api/admin/company", json={"details": {"customer_id": me["company_id"]}}).status_code == 200
    rules = deccan.get("/api/admin/settings").json()
    body = {"policy": rules["policy"]["current"], "sign_offs": rules["limits"]["current"]}
    assert deccan.post("/api/admin/rules", json=body).status_code == 200
    r = bharat.post("/api/admin/rules", json=body)
    assert r.status_code == 403 and "Deccan Tech" in r.json()["detail"]
    assert bharat.get("/api/admin/settings").status_code == 200


def test_a_login_switches_only_inside_its_own_company(client, web):  # noqa: F811
    db_path, tmp = web
    log_in(client, tmp, "seller")
    for role in ("procurement_officer", "finance_head", "nobody"):
        assert switch(client, role).status_code == 403
    assert client.get("/api/me").json()["role"] == "salesperson"
    assert switch(client, "director").json()["role"] == "director"
    staff = client.get("/api/admin/staff").json()["staff"]
    assert [s["username"] for s in staff if s["all_roles"]] == ["seller"]
    person = device(tmp, "procure")  # someone else, in another browser
    assert [r["role"] for r in person.get("/api/me").json()["roles"]] == ["procurement_officer"]
    assert switch(person, "requester").status_code == 403
    assert client.get("/api/me").json()["role"] == "director"  # the other browser changed nothing here
