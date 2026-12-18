"""Five selling companies, each with one login, like the five buying ones. The buyer chooses which one it asks; only that company sees the
request, accepts it, sells and invoices under its own name. The main one (seller, Sahyadri Systems) keeps the shared selling rules,
products and customers. One seller's deals, people, payments, history and model advice never show in another's pages or phone."""
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

import api
import auth
import bot
import company
import company_settings
import db
import digest
import pdfs
import phone
import reminders
from tests.test_api import play
from tests.test_app import passwords, web  # noqa: F401
from tests.test_company_logins import device, laptop, switch

SELLERS = ("seller", "hoysala", "konkan", "malabar", "chalukya")


@pytest.fixture
def ready(web, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DEALBRIDGE_WORKFLOW", "1")
    monkeypatch.setenv("DEALBRIDGE_HANDSHAKE", "1")
    db_path, tmp = web
    con = db.connect(db_path)
    try:
        auth.add_company_logins(con, str(tmp / "demo_users.txt"))
    finally:
        con.close()
    api.SESSIONS.clear()
    return db_path, tmp


def ask(buyer, seller_name, qty=10, budget=540000):
    """The buyer's Procurement Officer sends a purchase request to one selling company."""
    switch(buyer, "procurement_officer")
    sellers = {s["name"]: s["id"] for s in buyer.get("/api/meta").json()["sellers"]}
    r = buyer.post("/api/deals", json={"customer_id": buyer.get("/api/me").json()["company_id"], "product_id": laptop(buyer), "qty": qty,
                                       "budget": budget, "seller_id": sellers[seller_name]})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def finish(buyer, seller, deal_id):
    """Both companies take an accepted request through to payment, each person doing only their own task."""
    assert seller.post(f"/api/deals/{deal_id}/respond", json={"accept": True, "note": ""}).status_code == 200
    switch(buyer, "procurement_officer")
    assert buyer.post(f"/api/deals/{deal_id}/respond", json={"accept": True, "note": ""}).status_code == 200
    assert play(buyer, deal_id)["outcome"] == "accepted"
    for _ in range(12):
        progress = False
        for c, roles in ((buyer, auth.BUYER_STAFF), (seller, auth.SELLER_STAFF)):
            for role in roles:
                switch(c, role)
                for t in c.get("/api/tasks").json():
                    path, body = {"manager": ("decide", {"approve": True}), "signoff": ("signoff", {"approve": True}),
                                  "fulfil": ("fulfil", {"step": t.get("step")})}[t["kind"]]
                    assert c.post(f"/api/deals/{t['deal_id']}/{path}", json=body).status_code == 200
                    progress = True
        if not progress:
            return seller.get(f"/api/deals/{deal_id}").json()


def won_deal(db_path, seller_id, created):
    """A won deal of one selling company whose balance has not arrived, written straight into the deals table."""
    con = db.connect(db_path)
    try:
        cur = con.execute("INSERT INTO deals (customer_id, product_id, created, qty, list_price, unit_cost, discount_percent, advance_percent, "
                          "payment_days, margin_percent, status, seller_id) VALUES (1, 1, ?, 5, 60000, 48000, 5, 10, 30, 12, 'won', ?)",
                          (created.isoformat(), seller_id))
        con.commit()
        return cur.lastrowid
    finally:
        con.close()


def test_five_selling_companies_each_with_its_own_login(ready):
    db_path, tmp = ready
    con = db.connect(db_path)
    try:
        ids = []
        for username in SELLERS:
            u = auth.get_user(con, username)
            assert u.all_roles and u.is_admin and u.roles == auth.SELLER_STAFF and u.company_id is None
            ids.append(u.seller_id)
        assert ids[0] is None and len(set(ids)) == 5 and None not in ids[1:]
        names = company_settings.seller_names(con)
        assert [names[i] for i in ids] == list(auth.SELLER_COMPANIES.values())
        assert auth.get_user(con, "sales").seller_id is None  # the people from before work for the main selling company
        assert db.load_sellers(con, company.OTHER_SELLERS) == 4 and auth.add_company_logins(con, str(tmp / "demo_users.txt")) == []
    finally:
        con.close()
    c = TestClient(api.app)
    shown = c.get("/api/health").json()["companies"]["sellers"]  # the login page's list
    assert [(s["username"], s["name"]) for s in shown] == list(auth.SELLER_COMPANIES.items())
    assert device(tmp, "hoysala").get("/api/me").json()["company"] == "Hoysala Computers"


def test_an_older_database_gets_the_sellers_and_keeps_its_deals_with_the_main_one(tmp_path):
    path = str(tmp_path / "old.db")
    con = db.init_db(path)
    db.load_seed(con, "data")
    for table in ("users", "deals"):
        con.execute(f"ALTER TABLE {table} DROP COLUMN seller_id")
    con.execute("DROP TABLE sellers")
    auth_row = ("seller", "Selling team", "salesperson", auth.hash_password("old-pass-2026"))
    con.execute("INSERT INTO users (username, full_name, role, password_hash, is_admin, all_roles) VALUES (?, ?, ?, ?, 1, 1)", auth_row)
    con.commit()
    con.close()
    con = db.init_db(path)
    try:
        added = auth.add_company_logins(con, str(tmp_path / "demo_users.txt"))
        assert set(SELLERS[1:]) <= set(added) and "seller" not in added
        assert auth.get_user(con, "seller").full_name == "Sahyadri Systems team"
        assert auth.verify_password("old-pass-2026", con.execute("SELECT password_hash FROM users WHERE username = 'seller'").fetchone()[0])
        assert con.execute("SELECT COUNT(*) FROM deals WHERE seller_id IS NOT NULL").fetchone()[0] == 0
    finally:
        con.close()


def test_only_the_seller_that_was_asked_sees_the_request(ready):
    db_path, tmp = ready
    bharat, hoysala, konkan, main = (device(tmp, u) for u in ("bharat", "hoysala", "konkan", "seller"))
    deal_id = ask(bharat, "Hoysala Computers")
    d = hoysala.get(f"/api/deals/{deal_id}").json()
    assert d["can_respond"] and d["partner"] == "Bharat Systems" and d["seller"] == "Hoysala Computers"
    row = bharat.get("/api/deals").json()[0]
    assert row["partner"] == "Hoysala Computers"
    assert [t["deal_id"] for t in hoysala.get("/api/tasks").json()] == [deal_id]
    assert [a["deal_id"] for a in hoysala.get("/api/digest").json()["digest"]["actions"]] == [deal_id]
    for other in (konkan, main):
        assert other.get("/api/deals").json() == [] and other.get("/api/tasks").json() == []
        assert other.get("/api/digest").json()["digest"]["actions"] == []
        assert other.get(f"/api/deals/{deal_id}").status_code == 404 and other.get(f"/api/deals/{deal_id}/insights").status_code == 404
        for path in ("respond", "advance", "move", "seat", "decide", "signoff", "fulfil"):
            r = other.post(f"/api/deals/{deal_id}/{path}", json={"accept": True, "approve": True, "mode": "human", "step": "invoice", "note": ""})
            assert r.status_code == 404, path
    switch(bharat, "procurement_officer")
    bad = {"customer_id": bharat.get("/api/me").json()["company_id"], "product_id": laptop(bharat), "qty": 1, "budget": 60000, "seller_id": 99}
    assert bharat.post("/api/deals", json=bad).status_code == 400
    assert "sellers" in konkan.get("/api/meta").json() and konkan.get("/api/meta").json()["sellers"] == []  # a seller is not shown its rivals


def test_another_seller_takes_a_deal_to_payment_under_its_own_name(ready, monkeypatch):
    db_path, tmp = ready
    printed = {}
    for name in ("purchase_order_pdf", "tax_invoice_pdf", "quotation_pdf"):
        real = getattr(pdfs, name)

        def spy(*args, _real=real, _name=name, **kwargs):
            printed[_name] = kwargs.get("letterhead") or args[-1]
            return _real(*args, **kwargs)
        monkeypatch.setattr(pdfs, name, spy)
    ganga, hoysala, main = device(tmp, "ganga"), device(tmp, "hoysala"), device(tmp, "seller")
    deal_id = ask(ganga, "Hoysala Computers")
    d = finish(ganga, hoysala, deal_id)
    assert d["lane"] == "won" and d["paid"]
    for doc in ("purchase_order", "invoice", "quotation"):
        assert hoysala.get(f"/api/deals/{deal_id}/{doc}.pdf").content[:4] == b"%PDF"
        assert main.get(f"/api/deals/{deal_id}/{doc}.pdf").status_code == 404
    assert {v["name"] for v in printed.values()} == {"Hoysala Computers Pvt. Ltd."} and len(printed) == 3
    switch(hoysala, "director"), switch(main, "director")
    assert hoysala.get("/api/dashboard").json()["kpis"]["won"] == 1
    con = db.connect(db_path)
    try:
        main_won = con.execute("SELECT COUNT(*) FROM deals WHERE status = 'won' AND seller_id IS NULL").fetchone()[0]
    finally:
        con.close()
    assert main.get("/api/dashboard").json()["kpis"]["won"] == main_won
    theirs, ours = (c.get("/api/audit").json()["rows"] for c in (main, hoysala))
    assert any(r["deal_id"] == deal_id for r in ours) and not any(r["deal_id"] == deal_id for r in theirs)
    assert not any("Hoysala" in str(r["detail"]) for r in theirs)  # nor its role switches
    assert not any(r["event"] == "requisition" for r in theirs + ours)  # a buyer's requisition (with its budget) is the buyer's own


def test_a_new_seller_gets_no_advice_from_the_main_sellers_private_history(ready):
    db_path, tmp = ready
    bharat, konkan, main = device(tmp, "bharat"), device(tmp, "konkan"), device(tmp, "seller")
    theirs, ours = ask(bharat, "Konkan Networks"), ask(bharat, "Sahyadri Systems")
    k, m = konkan.get(f"/api/deals/{theirs}/insights").json(), main.get(f"/api/deals/{ours}/insights").json()
    assert m["credit"] and m["price"] and m["card"]["won"] > 0
    assert k["credit"] is None and k["price"] is None and k["unusual"] is None and set(k["notes"]) == {"credit", "price", "unusual"}
    assert k["card"]["won"] == 0 and k["card"]["price_memory"] == [] and k["memory"] == {"profile": None, "lever": None, "similar": []}
    assert k["whatif"]["margin"] == m["whatif"]["margin"]  # its own calculator works the same
    eng = api.engine(db_path)
    assert eng._agent(eng.store.load(theirs), "seller") is not None


def test_payments_reminders_and_the_phone_stay_inside_each_company(ready):
    db_path, tmp = ready
    today = date.today()
    con = db.connect(db_path)
    hoysala_user, main_user = auth.get_user(con, "hoysala"), auth.get_user(con, "seller")
    theirs = won_deal(db_path, hoysala_user.seller_id, today - timedelta(days=40))
    ours = won_deal(db_path, None, today - timedelta(days=41))
    reminders.sync(con)
    assert [r["deal_id"] for r in reminders.open_reminders(con, seller_id=hoysala_user.seller_id)] == [theirs]
    assert [r["deal_id"] for r in reminders.open_reminders(con)] == [ours]
    d = digest.build(db_path, "salesperson", seller_id=hoysala_user.seller_id)
    assert [p["deal_id"] for p in d["payments"]["overdue"]] == [theirs] and [r["deal_id"] for r in d["reminders"]] == [theirs]
    hoysala, main = device(tmp, "hoysala"), device(tmp, "seller")
    assert [p["deal_id"] for p in hoysala.get("/api/digest").json()["waiting_payments"]] == [theirs]
    assert main.post(f"/api/payments/{theirs}/paid").status_code == 404
    # a linked phone knows its person's company
    bharat_user = auth.get_user(con, "bharat")
    for chat, u in ((1, hoysala_user), (2, main_user), (3, bharat_user)):
        assert phone.link_chat(con, chat, phone.new_link_code(con, u.user_id)) == u == phone.linked_user(con, chat)
    assert f"deal {theirs}" in phone.handle(db_path, 1, "/reminders") and f"deal {ours}" not in phone.handle(db_path, 1, "/reminders")
    assert f"deal {theirs}" not in phone.handle(db_path, 2, "/digest")
    assert dict(phone.linked_chats(con))[3].company_id == bharat_user.company_id  # it used to fall back to the main buying company
    asked = []
    phone.handle(db_path, 1, "/check 50 laptops, 12% off, 60 days, Shree Traders", insights=lambda: asked.append(1))
    assert asked == []  # the models are the main company's
    assert hoysala.post(f"/api/payments/{theirs}/paid").status_code == 200
    con.close()


def test_the_bot_sends_each_reminder_only_to_its_own_company(ready):
    import asyncio
    from types import SimpleNamespace

    db_path, _ = ready
    con = db.connect(db_path)
    hoysala_user, main_user = auth.get_user(con, "hoysala"), auth.get_user(con, "seller")
    theirs = won_deal(db_path, hoysala_user.seller_id, date.today() - timedelta(days=40))
    ours = won_deal(db_path, None, date.today() - timedelta(days=40))
    for chat, u in ((1, hoysala_user), (2, main_user)):
        phone.link_chat(con, chat, phone.new_link_code(con, u.user_id))
    con.close()
    sent = []

    async def send_message(chat_id, text):
        sent.append((chat_id, text))
    context = SimpleNamespace(application=SimpleNamespace(bot_data={"db_path": db_path}), bot=SimpleNamespace(send_message=send_message))
    assert asyncio.run(bot.push_reminders(context)) == 2
    assert {(chat, theirs if f"deal {theirs}" in text else ours) for chat, text in sent} == {(1, theirs), (2, ours)}


def test_each_seller_runs_its_people_and_letterhead_and_the_main_one_keeps_the_rules(ready):
    db_path, tmp = ready
    hoysala, konkan, main = device(tmp, "hoysala"), device(tmp, "konkan"), device(tmp, "seller")
    r = hoysala.post("/api/admin/staff", json={"username": "ramesh.h", "full_name": "Ramesh Hegde", "role": "accounts_receivable", "password": "Temp-pass-2026"})
    assert r.status_code == 200, r.text
    assert [s["username"] for s in hoysala.get("/api/admin/staff").json()["staff"]] == ["hoysala", "ramesh.h"]
    for other in (konkan, main):
        assert "ramesh.h" not in [s["username"] for s in other.get("/api/admin/staff").json()["staff"]]
        assert other.post("/api/admin/staff/ramesh.h", json={"active": False}).status_code == 404
    # its letterhead is its own
    before = main.get("/api/admin/settings").json()
    settings = hoysala.get("/api/admin/settings").json()
    assert settings["company"]["current"]["name"] == "Hoysala Computers Pvt. Ltd." and not settings["company"]["own"]
    details = {**settings["company"]["current"], "name": "Hoysala IT Pvt. Ltd.", "short": "Hoysala IT"}
    saved = hoysala.post("/api/admin/company", json={"details": details})
    assert saved.status_code == 200 and saved.json()["company"]["own"]
    assert hoysala.get("/api/me").json()["company"] == "Hoysala IT"
    assert main.get("/api/admin/settings").json()["company"] == before["company"]
    assert konkan.post("/api/admin/company", json={"details": {"name": "Sahyadri Systems"}}).status_code == 400  # a name already taken
    assert hoysala.post("/api/admin/company", json={"reset": True}).json()["company"]["current"]["short"] == "Hoysala Computers"
    # the rules and lists are shared: the main company keeps them
    assert settings["kept_by"] == "Sahyadri Systems" and before["kept_by"] is None
    body = {"policy": before["policy"]["current"], "sign_offs": before["limits"]["current"]}
    r = hoysala.post("/api/admin/rules", json=body)
    assert r.status_code == 403 and "Sahyadri Systems" in r.json()["detail"]
    assert main.post("/api/admin/rules", json=body).status_code == 200
    assert hoysala.get("/api/admin/lists/products").status_code == 200
    assert hoysala.post("/api/admin/lists/products", json={"values": {"name": "X", "unit_cost": 1, "list_price": 2}}).status_code == 403
