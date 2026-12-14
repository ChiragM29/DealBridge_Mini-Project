"""The two company logins (buyer, seller): one username and password for each company, which works in any of that company's six
roles and switches between them on the top bar, so two people on two devices need only two logins. A person's own login keeps
its one role, and no login works in the other company's roles."""
import pytest
from fastapi.testclient import TestClient

import api
import auditlog
import auth
import db
from tests.test_api_workflow import laptop_and_low_risk_customer
from tests.test_app import passwords, web  # noqa: F401


@pytest.fixture
def client(web, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DEALBRIDGE_WORKFLOW", "1")
    db_path, tmp = web
    con = db.connect(db_path)
    try:
        assert auth.add_company_logins(con, str(tmp / "demo_users.txt")) == ["buyer", "seller"]
    finally:
        con.close()
    api.SESSIONS.clear()
    return TestClient(api.app)


def log_in(client, tmp, username):
    r = client.post("/api/login", json={"username": username, "password": passwords(tmp)[username]})
    assert r.status_code == 200, r.text
    return r.json()


def switch(client, role):
    return client.post("/api/me/role", json={"role": role})


def test_each_company_has_one_login_for_all_its_roles(client, web):  # noqa: F811
    db_path, tmp = web
    con = db.connect(db_path)
    try:
        for username in ("buyer", "seller"):
            u = auth.get_user(con, username)
            assert u.all_roles and u.is_admin and u.active and not u.must_change and u.side == username
            assert u.roles == (auth.BUYER_STAFF if username == "buyer" else auth.SELLER_STAFF)
            stored = con.execute("SELECT password_hash FROM users WHERE username = ?", (username,)).fetchone()[0]
            assert auth.verify_password(passwords(tmp)[username], stored)
        assert auth.get_user(con, "procure").roles == ("procurement_officer",)  # a person's own login keeps its one role
        assert auth.add_company_logins(con, str(tmp / "demo_users.txt")) == []  # made once only
    finally:
        con.close()
    first_words = [line.split()[0] for line in (tmp / "demo_users.txt").read_text(encoding="utf8").splitlines() if line.strip()]
    assert first_words.count("buyer") == 1 and first_words.count("seller") == 1


def test_the_buyer_login_raises_approves_and_orders_by_switching_roles(client, web):  # noqa: F811
    db_path, tmp = web
    me = log_in(client, tmp, "buyer")
    assert me["all_roles"] and me["role"] == "procurement_officer"
    assert [r["role"] for r in me["roles"]] == list(auth.BUYER_STAFF)
    assert switch(client, "requester").json()["role"] == "requester"
    assert client.get("/api/me").json()["label"] == "Requester"
    cid, pid = laptop_and_low_risk_customer(client, db_path)
    r = client.post("/api/requisitions", json={"department": "IT", "customer_id": cid, "product_id": pid, "qty": 2, "budget": 120000,
                                               "justification": "Laptops for two new joiners.", "need_by": "2027-01-05"})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert client.post(f"/api/requisitions/{rid}/decide", json={"approve": True}).status_code == 403  # each role still does only its own step
    switch(client, "purchase_manager")
    assert client.post(f"/api/requisitions/{rid}/decide", json={"approve": True}).json()["status"] == "approved"
    switch(client, "procurement_officer")
    r = client.post("/api/deals", json={"customer_id": 0, "product_id": 0, "qty": 1, "budget": 1, "requisition_id": rid})
    assert r.status_code == 200, r.text
    assert auditlog.counts(db_path)["role_switched"] == 3  # every switch is in the audit log


def test_a_login_switches_only_inside_its_own_company(client, web):  # noqa: F811
    db_path, tmp = web
    log_in(client, tmp, "seller")
    for role in ("procurement_officer", "finance_head", "nobody"):
        assert switch(client, role).status_code == 403
    assert client.get("/api/me").json()["role"] == "salesperson"
    assert switch(client, "director").json()["role"] == "director"
    staff = client.get("/api/admin/staff").json()["staff"]
    assert [s["username"] for s in staff if s["all_roles"]] == ["seller"]
    person = TestClient(api.app)  # someone else, in another browser
    assert [r["role"] for r in log_in(person, tmp, "procure")["roles"]] == ["procurement_officer"]
    assert switch(person, "requester").status_code == 403
    assert client.get("/api/me").json()["role"] == "director"  # the other browser changed nothing here
