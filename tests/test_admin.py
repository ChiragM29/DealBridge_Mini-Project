"""The Admin page and the real logins: each company's administrator manages its own people (temporary passwords that must be changed,
roles, switching accounts off), its letterhead, its rules and sign-off amounts, and its lists (by hand or from an Excel file).
The AIs and the rule checker follow the rules in force; a person who is switched off, or whose role changed, is logged out."""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

import api
import auditlog
import auth
import authority
import company
import company_settings
import db
import pdfs
import rules
import sheets
from rules import check_buyer_offer, check_seller_offer
from tests.test_api import login
from tests.fakes import scenario
from tests.test_app import passwords, web  # noqa: F401
from tools import Offer


@pytest.fixture
def client(web):  # noqa: F811
    api.SESSIONS.clear()
    return TestClient(api.app)


def browser():
    """A second person's browser, with its own login cookie."""
    return TestClient(api.app)


def names(client, what="products"):
    return [x["name"] for x in client.get("/api/meta").json()[what]]


# ------------------------------------------------------------------------------------------------ who may use the Admin page

def test_only_an_administrator_opens_the_admin_page(client, web):  # noqa: F811
    login(client, "sales")
    assert client.get("/api/me").json()["is_admin"] is False
    for r in (client.get("/api/admin/staff"), client.get("/api/admin/settings"), client.post("/api/admin/rules", json={"reset": True}),
              client.get("/api/admin/lists/products"), client.get("/api/admin/export/products")):
        assert r.status_code == 403
    assert auditlog.counts(web[0]).get("permission_denied", 0) >= 5
    seller = login(client, "director")
    assert seller["is_admin"] is True
    r = client.get("/api/admin/staff").json()
    assert {s["role"] for s in r["staff"]} == set(auth.SELLER_STAFF)  # the selling company's people only
    assert {x["role"] for x in r["roles"]} == set(auth.SELLER_STAFF)
    assert all(s["telegram"] is False for s in r["staff"])
    assert login(client, "finance")["is_admin"] is True
    assert {s["role"] for s in client.get("/api/admin/staff").json()["staff"]} == set(auth.BUYER_STAFF)


def test_an_old_database_gets_the_new_columns_and_its_first_administrators(tmp_path):
    path = str(tmp_path / "old.db")
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE users (user_id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE, full_name TEXT NOT NULL,
                            role TEXT NOT NULL CHECK (role IN ('salesperson', 'sales_manager', 'procurement_officer', 'finance_head',
                            'credit_controller', 'legal_manager', 'director', 'accounts_receivable', 'requester', 'purchase_manager',
                            'stores', 'accounts_payable')), password_hash TEXT NOT NULL);
        CREATE TABLE products (product_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, unit_cost REAL NOT NULL, list_price REAL NOT NULL);
        INSERT INTO users (username, full_name, role, password_hash) VALUES ('director', 'Vikram Desai', 'director', 'x'),
                                                                           ('sales', 'Asha Rao', 'salesperson', 'x');
        INSERT INTO products VALUES (1, 'Business laptop', 47000, 60000);
    """)
    con.commit()
    con.close()
    con = db.init_db(path)
    db.load_hsn(con, company.DEFAULT_HSN)
    users = {r["username"]: (r["is_admin"], r["active"], r["must_change"]) for r in con.execute("SELECT * FROM users")}
    assert users == {"director": (1, 1, 0), "sales": (0, 1, 0)}
    assert con.execute("SELECT hsn FROM products").fetchone()[0] == "8471"
    con.close()


# ------------------------------------------------------------------------------------------------ people

def test_a_new_person_gets_a_temporary_password_and_must_choose_their_own(client, web):  # noqa: F811
    login(client, "director")
    person = {"username": "ravi.k", "full_name": "  Ravi   Kumar ", "role": "salesperson", "password": "Temp-pass-2026"}
    r = client.post("/api/admin/staff", json=person)
    assert r.status_code == 200, r.text
    for changes, words in (({"username": "r"}, "username needs"), ({"username": "RAVI.K"}, "is taken"), ({"username": "anu", "role": "procurement_officer"}, "own company's roles"),
                           ({"username": "anu", "password": "password"}, "too easy"), ({"username": "anu", "password": "short"}, "at least 8"),
                           ({"username": "anu", "full_name": "<b>"}, "full name")):
        r = client.post("/api/admin/staff", json={**person, **changes})
        assert r.status_code == 400 and words in r.json()["detail"], (changes, r.text)
    staff = {s["username"]: s for s in client.get("/api/admin/staff").json()["staff"]}
    assert staff["ravi.k"]["name"] == "Ravi Kumar" and staff["ravi.k"]["must_change"] and not staff["ravi.k"]["is_admin"]

    ravi = browser()
    r = ravi.post("/api/login", json={"username": "ravi.k", "password": "Temp-pass-2026"})
    assert r.status_code == 200 and r.json()["must_change"] is True
    assert ravi.get("/api/meta").status_code == 403  # nothing else until the temporary password is changed
    assert ravi.get("/api/deals").status_code == 403
    assert ravi.get("/api/me").status_code == 200
    assert ravi.post("/api/me/password", json={"current": "wrong-pass-1", "new": "Ravi-own-pass-1"}).status_code == 400
    assert ravi.post("/api/me/password", json={"current": "Temp-pass-2026", "new": "Temp-pass-2026"}).status_code == 400
    assert ravi.post("/api/me/password", json={"current": "Temp-pass-2026", "new": "ravi.k"}).status_code == 400
    r = ravi.post("/api/me/password", json={"current": "Temp-pass-2026", "new": "Ravi-own-pass-1"})
    assert r.status_code == 200 and r.json()["must_change"] is False
    assert ravi.get("/api/meta").status_code == 200
    ravi.post("/api/logout")
    assert ravi.post("/api/login", json={"username": "ravi.k", "password": "Temp-pass-2026"}).status_code == 401
    assert ravi.post("/api/login", json={"username": "RAVI.K", "password": "Ravi-own-pass-1"}).json()["must_change"] is False
    assert auditlog.counts(web[0])["password_changed"] == 1
    assert any("staff added" in e["detail"] for e in auditlog.recent(web[0], event="admin_change"))


def test_switching_a_person_off_or_changing_their_role_logs_them_out(client, web):  # noqa: F811
    pw = passwords(web[1])["sales"]
    asha = browser()
    assert asha.post("/api/login", json={"username": "sales", "password": pw}).status_code == 200
    login(client, "director")
    assert client.post("/api/admin/staff/sales", json={"active": False}).status_code == 200
    assert asha.get("/api/me").status_code == 401
    r = asha.post("/api/login", json={"username": "sales", "password": pw})
    assert r.status_code == 403 and "switched off" in r.json()["detail"]
    assert asha.post("/api/demo-login", json={"username": "sales"}).status_code == 403
    assert asha.post("/api/login", json={"username": "sales", "password": "not-her-password"}).status_code == 401  # says nothing more
    assert client.post("/api/admin/staff/sales", json={"active": True}).status_code == 200
    assert asha.post("/api/login", json={"username": "sales", "password": pw}).status_code == 200
    assert client.post("/api/admin/staff/sales", json={"role": "sales_manager"}).status_code == 200
    assert asha.get("/api/me").status_code == 401
    assert asha.post("/api/login", json={"username": "sales", "password": pw}).json()["role"] == "sales_manager"
    assert client.post("/api/admin/staff/sales", json={"role": "procurement_officer"}).status_code == 400  # the other company's role


def test_an_administrator_cannot_lock_themself_out_or_touch_the_other_company(client):
    login(client, "director")
    for body, words in (({"active": False}, "switch off your own"), ({"is_admin": False}, "own administrator right"), ({"role": "salesperson"}, "own role")):
        r = client.post("/api/admin/staff/director", json=body)
        assert r.status_code == 400 and words in r.json()["detail"]
    assert client.post("/api/admin/staff/director/password", json={"password": "Another-pass-1"}).status_code == 400
    assert client.post("/api/admin/staff/director", json={"full_name": "Vikram R Desai"}).status_code == 200
    assert client.get("/api/me").json()["name"] == "Vikram R Desai"  # still logged in, with the new name
    assert client.post("/api/admin/staff/procure", json={"active": False}).status_code == 404
    assert client.post("/api/admin/staff/procure/password", json={"password": "Another-pass-1"}).status_code == 404
    # a second administrator, who may then hand the right back
    assert client.post("/api/admin/staff/salesmgr", json={"is_admin": True}).status_code == 200
    login(client, "salesmgr")
    assert client.get("/api/admin/staff").status_code == 200
    assert client.post("/api/admin/staff/director", json={"is_admin": False}).status_code == 200
    assert client.post("/api/admin/staff/seller", json={"is_admin": False}).status_code == 200  # the company login is one too
    con = db.connect(api.db_path())
    try:
        assert auth.get_user(con, "director").is_admin is False
        with pytest.raises(ValueError, match="at least one active administrator"):
            auth.update_staff(con, auth.get_user(con, "director"), "salesmgr", is_admin=False)  # the last one cannot be removed
    finally:
        con.close()


def test_a_forgotten_password_is_replaced_by_a_temporary_one(client, web):  # noqa: F811
    pw = passwords(web[1])["sales"]
    asha = browser()
    asha.post("/api/login", json={"username": "sales", "password": pw})
    login(client, "director")
    assert client.post("/api/admin/staff/sales/password", json={"password": "short"}).status_code == 400
    assert client.post("/api/admin/staff/sales/password", json={"password": "Fresh-start-26"}).status_code == 200
    assert asha.get("/api/me").status_code == 401
    assert asha.post("/api/login", json={"username": "sales", "password": pw}).status_code == 401
    assert asha.post("/api/login", json={"username": "sales", "password": "Fresh-start-26"}).json()["must_change"] is True
    assert asha.get("/api/deals").status_code == 403


# ------------------------------------------------------------------------------------------------ rules and sign-off amounts

def test_the_selling_company_sets_its_own_rules_and_everything_follows_them(client, web):  # noqa: F811
    login(client, "director")
    s = client.get("/api/admin/settings").json()
    assert s["side"] == "seller" and s["policy"]["own"] is False and s["policy"]["current"] == s["policy"]["defaults"]
    assert s["limits"]["current"] == {"credit_days": 30, "legal_value": 1000000, "director_value": 2500000, "director_discount": 10}
    offer = Offer(qty=10, list_price=60000, discount_percent=10, advance_percent=0, payment_days=30)
    assert check_seller_offer(offer, 47000, "low") == []  # 10% is inside the handbook's 12%
    assert rules.in_force_note("seller") == ""

    policy = dict(s["policy"]["current"], max_discount_percent=8)
    limits = dict(s["limits"]["current"], director_value=1500000)
    r = client.post("/api/admin/rules", json={"policy": policy, "sign_offs": limits})
    assert r.status_code == 200, r.text
    assert r.json()["policy"]["own"] and r.json()["policy"]["current"]["max_discount_percent"] == 8
    assert "max_discount" in {v.rule for v in check_seller_offer(offer, 47000, "low")}  # the rule checker follows the company's 8%
    assert "S2" in rules.in_force_note("seller") and "8" in rules.in_force_note("seller") and rules.in_force_note("buyer") == ""
    assert authority.limits().director_value == 1500000
    big = Offer(qty=30, list_price=60000, discount_percent=5, advance_percent=50, payment_days=30)  # 17.1 lakh: under the handbook's 25
    assert [x["role"] for x in authority.seller_signoffs(big, scenario(qty=30))] == ["legal_manager", "director"]
    assert client.get("/api/meta").json()["limits"]["director_value"] == 1500000

    for bad, words in ((dict(policy, max_discount_percent=80), "S2"), (dict(policy, required_advance_percent={"low": 30, "medium": 20, "high": 10}), "S6"),
                       (dict(policy, max_payment_days=30.5), "whole number"), (dict(policy, min_margin_percent="ten"), "enter a number")):
        r = client.post("/api/admin/rules", json={"policy": bad, "sign_offs": limits})
        assert r.status_code == 400 and words in r.json()["detail"], r.text
    r = client.post("/api/admin/rules", json={"policy": policy, "sign_offs": dict(limits, credit_days=-1)})
    assert r.status_code == 400
    assert client.post("/api/admin/rules", json={"policy": policy}).status_code == 400  # both parts together
    assert rules.seller_policy().max_discount_percent == 8 and authority.limits().director_value == 1500000  # nothing half-saved

    login(client, "procure")
    assert set(client.get("/api/meta").json()["limits"]) == {"purchase_manager_value", "finance_value"}  # the buyer sees its own only
    login(client, "director")
    assert client.post("/api/admin/rules", json={"reset": True}).json()["policy"]["own"] is False
    assert rules.seller_policy() == rules.DEFAULT_SELLER and authority.limits() == authority.DEFAULT_LIMITS
    whats = [json.loads(e["detail"])["what"] for e in auditlog.recent(web[0], event="admin_change")]
    assert "rules saved" in whats and "rules back to the handbook's" in whats


def test_the_buying_company_sets_its_own_rules_and_amounts(client):
    login(client, "finance")
    s = client.get("/api/admin/settings").json()
    assert s["side"] == "buyer" and s["policy"]["current"]["blocked_vendor_risk"] == ["high"]
    policy = dict(s["policy"]["current"], blocked_vendor_risk=["medium", "high"], max_advance_percent=20)
    limits = dict(s["limits"]["current"], finance_value=1000000)
    assert client.post("/api/admin/rules", json={"policy": policy, "sign_offs": limits}).status_code == 200
    assert rules.buyer_policy().blocked_vendor_risk == ("medium", "high")
    offer = Offer(qty=10, list_price=60000, discount_percent=10, advance_percent=25, payment_days=45)
    assert "max_advance" in {v.rule for v in check_buyer_offer(offer, 600000, "low")}
    assert authority.requisition_approvers(1200000) == ["purchase_manager", "finance_head"]
    assert authority.limits().director_value == authority.DEFAULT_LIMITS.director_value  # the seller's amounts are not the buyer's to set
    assert rules.seller_policy() == rules.DEFAULT_SELLER
    r = client.post("/api/admin/rules", json={"policy": dict(policy, blocked_vendor_risk=["low"]), "sign_offs": limits})
    assert r.status_code == 400 and "B5" in r.json()["detail"]


def test_a_saved_value_edited_by_hand_is_left_out(web):  # noqa: F811
    con = db.connect(web[0])
    try:
        con.execute("INSERT INTO settings (key, value) VALUES ('seller_policy', ?)", (json.dumps({"max_discount_percent": 500}),))
        con.execute("INSERT INTO settings (key, value) VALUES ('seller_company', ?)", (json.dumps({"name": ""}),))
        company_settings.touch(con)
        company_settings.apply(con)
    finally:
        con.close()
    assert rules.seller_policy() == rules.DEFAULT_SELLER and company.SELLER == company.DEFAULT_SELLER


# ------------------------------------------------------------------------------------------------ the two companies

def test_the_selling_company_prints_its_own_letterhead(client):
    login(client, "director")
    details = {"name": "Kaveri Infotech Pvt. Ltd.", "short": "Kaveri Infotech", "line": "Computers and networks", "address": "12 MG Road, Mysuru",
               "gstin": "", "cin": "", "phone": "", "email": "sales@kaveri.example", "bank": ""}
    r = client.post("/api/admin/company", json={"details": details})
    assert r.status_code == 200 and r.json()["company"]["own"] is True
    assert company.SELLER["name"] == "Kaveri Infotech Pvt. Ltd." and company.fiction_note() == ""
    assert client.get("/api/health").json()["companies"]["seller"] == "Kaveri Infotech"
    assert pdfs._seller_block() == "Kaveri Infotech Pvt. Ltd.<br/>12 MG Road, Mysuru<br/>sales@kaveri.example"  # no empty GSTIN line
    for bad, words in (({**details, "name": " "}, "cannot be empty"), ({**details, "line": "<script>"}, "cannot contain"),
                       ({**details, "email": "not an email"}, "Email")):
        r = client.post("/api/admin/company", json={"details": bad})
        assert r.status_code == 400 and words in r.json()["detail"]
    assert client.post("/api/admin/company", json={"reset": True}).json()["company"]["own"] is False
    assert company.SELLER == company.DEFAULT_SELLER and company.fiction_note()


def test_the_buying_company_buys_for_itself_only(client):
    login(client, "finance")
    customers = client.get("/api/admin/settings").json()["customers"]
    deccan = next(c for c in customers if c["name"] == "Deccan Tech")
    other = next(c for c in customers if c["name"] != "Deccan Tech")
    assert client.post("/api/admin/company", json={"details": {"customer_id": 999999}}).status_code == 400
    r = client.post("/api/admin/company", json={"details": {"customer_id": deccan["id"], "address": "4 Hebbal Road\nMysuru 570016",
                                                             "gstin": "29ABCDE1234F1Z5", "phone": "", "email": ""}})
    assert r.status_code == 200, r.text
    assert client.get("/api/health").json()["companies"]["buyer"] == "Deccan Tech"
    assert company.buyer_address("Mysuru", "Deccan Tech") == "4 Hebbal Road<br/>Mysuru 570016<br/>GSTIN 29ABCDE1234F1Z5"
    assert company.buyer_address("Hubballi", other["name"]) == "Hubballi (fictional address)"

    login(client, "procure")
    meta = client.get("/api/meta").json()
    assert meta["buyer_company"]["id"] == deccan["id"]
    laptop = next(p["id"] for p in meta["products"] if p["name"] == "Business laptop")
    r = client.post("/api/deals", json={"customer_id": other["id"], "product_id": laptop, "qty": 10, "budget": 540000})
    assert r.status_code == 400 and "Deccan Tech" in r.json()["detail"]
    login(client, "requester")
    request = {"department": "IT", "product_id": laptop, "qty": 10, "budget": 540000, "justification": "Laptops for ten new joiners."}
    assert client.post("/api/requisitions", json={**request, "customer_id": other["id"]}).status_code == 400
    assert client.post("/api/requisitions", json={**request, "customer_id": deccan["id"]}).status_code == 200
    login(client, "director")  # the seller keeps the buying company in its customer list
    r = client.delete(f"/api/admin/lists/customers/rows/{deccan['id']}")
    assert r.status_code == 400 and "stays in the list" in r.json()["detail"]


# ------------------------------------------------------------------------------------------------ the lists

def test_products_customers_and_vendors_are_kept_by_their_own_company(client):
    login(client, "director")
    products = client.get("/api/admin/lists/products").json()
    assert [c["key"] for c in products["cols"]] == ["name", "unit_cost", "list_price", "hsn"]
    laptop = next(r for r in products["rows"] if r["name"] == "Business laptop")
    assert laptop["hsn"] == "8471" and laptop["used"] > 0  # the built-in code, and the past deals that use it
    dock = {"name": "Docking station", "unit_cost": "6,000", "list_price": "Rs 8000", "hsn": "8473"}
    r = client.post("/api/admin/lists/products", json={"values": dock})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    for changes, words in (({"name": "docking STATION"}, "already in the list"), ({"name": "Dock 2", "list_price": 5000}, "more than the unit cost"),
                           ({"name": "Dock 3", "hsn": "84"}, "HSN"), ({"name": "Dock 4", "unit_cost": "cheap"}, "not a number")):
        r = client.post("/api/admin/lists/products", json={"values": {**dock, **changes}})
        assert r.status_code == 400 and words in r.json()["detail"], r.text
    assert "Docking station" in names(client)
    assert company.HSN["Docking station"] == "8473"  # printed on its invoices
    assert client.post(f"/api/admin/lists/products/rows/{pid}", json={"values": {**dock, "list_price": 8500}}).status_code == 200
    assert next(p for p in client.get("/api/meta").json()["products"] if p["id"] == pid)["list_price"] == 8500
    r = client.delete(f"/api/admin/lists/products/rows/{laptop['id']}")
    assert r.status_code == 400 and "stays in the list" in r.json()["detail"]
    assert client.delete(f"/api/admin/lists/products/rows/{pid}").status_code == 200
    assert client.delete(f"/api/admin/lists/products/rows/{pid}").status_code == 404

    customer = {"name": "Hampi Textiles", "sector": "Manufacturing", "size": "Small", "city": "Ballari", "years_in_business": 12,
                "annual_turnover_lakh": 450, "gst_filing_regularity": "87%", "late_payments_12m": 1, "legal_cases": 0, "avg_delay_days": 6,
                "risk_level": "Medium"}
    assert client.post("/api/admin/lists/customers", json={"values": customer}).status_code == 200
    row = next(x for x in client.get("/api/admin/lists/customers").json()["rows"] if x["name"] == "Hampi Textiles")
    assert row["gst_filing_regularity"] == 0.87 and row["risk_level"] == "medium" and row["size"] == "small"
    assert client.get("/api/admin/lists/vendors").status_code == 403  # the buying company's list
    assert client.get("/api/admin/lists/nonsense").status_code == 404

    login(client, "finance")
    assert client.get("/api/admin/lists/products").status_code == 403
    assert client.post("/api/admin/lists/customers", json={"values": customer}).status_code == 403
    vendor = {"name": "Coorg Computers", "city": "Madikeri", "risk_level": "low", "price_factor": 1.03, "delivery_fee_percent": 1, "install_fee_percent": 0.5}
    assert client.post("/api/admin/lists/vendors", json={"values": vendor}).status_code == 200
    row = next(x for x in client.get("/api/admin/lists/vendors").json()["rows"] if x["name"] == "Coorg Computers")
    assert row["cost_factor"] == 1.03 and row["years_trading"] is None
    assert {"name": "Coorg Computers", "risk": "low"} in client.get("/api/meta").json()["vendors"]


def test_a_list_goes_to_excel_and_comes_back_all_or_nothing(client, web):  # noqa: F811
    login(client, "director")
    r = client.get("/api/admin/export/products")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml")
    assert "dealbridge_products.xlsx" in r.headers["content-disposition"]
    rows = sheets.read_table(r.content, "products.xlsx")
    assert list(rows[0]) == ["Product", "Unit cost (Rs)", "List price (Rs)", "HSN code"] and len(rows) == 8
    next(x for x in rows if x["Product"] == "Business laptop")["List price (Rs)"] = 61000
    rows.append({"Product": "Webcam", "Unit cost (Rs)": 1800, "List price (Rs)": 2500, "HSN code": "8525"})
    data = sheets.write_xlsx("Products", list(rows[0]), [list(x.values()) for x in rows])

    def send(content, filename="products.xlsx", write=False):
        return client.post("/api/admin/import/products", files={"file": (filename, content)}, data={"write": "true" if write else "false"})

    check = send(data).json()
    assert check["ok"] and (check["added"], check["changed"], check["same"]) == (1, 1, 7) and check["written"] is False
    assert "Webcam" not in names(client)  # only checked so far
    done = send(data, write=True).json()
    assert done["written"] is True and "Webcam" in names(client)
    assert next(p["list_price"] for p in client.get("/api/meta").json()["products"] if p["name"] == "Business laptop") == 61000
    assert send(data).json()["same"] == 9  # the same file again changes nothing

    bad = send(b"Product,Unit cost,List price\nMouse,300,450\nKeyboard,900,800\nMouse,310,460\n", "more.csv", write=True).json()
    assert bad["ok"] is False and bad["written"] is False and [e["row"] for e in bad["errors"]] == [3, 4]
    assert "Mouse" not in names(client)  # one wrong row and nothing is written
    missing = send(b"Product,Unit cost,Colour\nMouse,300,black\n", "less.csv").json()
    assert missing["errors"][0]["message"] == "Columns missing: List price (Rs)." and missing["ignored"] == ["Colour"]
    assert send(b"\xd0\xcf\x11\xe0 an old Excel file", "old.xls").status_code == 400
    assert send(b"", "empty.csv").status_code == 400
    imported = [json.loads(e["detail"]) for e in auditlog.recent(web[0], event="admin_change") if "imported" in e["detail"]]
    assert imported == [{"what": "products imported", "by": "Vikram Desai", "file": "products.xlsx", "added": 1, "changed": 1}]
    login(client, "finance")
    assert client.post("/api/admin/import/products", files={"file": ("p.csv", b"Product\nX\n")}).status_code == 403


# ------------------------------------------------------------------------------------------------ the real system

def test_only_an_administrator_moves_the_test_clock_in_the_real_system(client):
    login(client, "sales")
    assert client.post("/api/digest/clock", json={"days": 3}).status_code == 403
    login(client, "director")
    assert client.post("/api/digest/clock", json={"days": 3}).json()["offset"] == 3
    assert client.post("/api/digest/clock", json={"days": 0}).json()["offset"] == 0


def test_the_real_system_is_the_default_and_practice_mode_is_asked_for():
    import serve_web

    real, practice = serve_web.REAL_SETTINGS, serve_web.PRACTICE_SETTINGS
    assert real["DEALBRIDGE_DEMO"] == "0" and real["DEALBRIDGE_DEMO_MODE"] == "0" and "LLM_REUSE" not in real  # every reply written fresh
    assert practice["DEALBRIDGE_DEMO"] == "1" and practice["LLM_REUSE"] == "1"
