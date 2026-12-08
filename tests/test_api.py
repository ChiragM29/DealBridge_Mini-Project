"""The web API behind the new website: logins, roles, private figures, a whole deal played through it, and the tools."""
import pytest
from fastapi.testclient import TestClient

import api
import auth
import llm
from tests.test_app import low_risk_customer_index, passwords, web  # noqa: F401
from tests.test_humanlike import Speaker


@pytest.fixture
def client(web, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DEALBRIDGE_BRAIN", "human")
    monkeypatch.setattr(llm, "ask_json", Speaker())
    api.SESSIONS.clear()
    return TestClient(api.app)


def login(client, username):
    r = client.post("/api/demo-login", json={"username": username})
    assert r.status_code == 200, r.text
    return r.json()


def new_deal(client, db_path, mode="ai", budget=540000):
    login(client, "procure")
    customers = client.get("/api/meta").json()["customers"]
    cid = customers[low_risk_customer_index(db_path)]["id"]
    products = client.get("/api/meta").json()["products"]
    laptop = next(p for p in products if p["name"] == "Business laptop")
    r = client.post("/api/deals", json={"customer_id": cid, "product_id": laptop["id"], "qty": 10, "budget": budget, "mode": mode})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def play(client, deal_id, limit=40):
    d = None
    for _ in range(limit):
        r = client.post(f"/api/deals/{deal_id}/advance").json()
        d = r["deal"]
        if not r["moved"]:
            break
    return d


def test_logins_need_the_right_password_and_a_session(client, web):  # noqa: F811
    assert client.get("/api/me").status_code == 401
    assert client.post("/api/login", json={"username": "sales", "password": "wrong-wrong"}).status_code == 401
    r = client.post("/api/login", json={"username": "sales", "password": passwords(web[1])["sales"]})
    assert r.status_code == 200 and r.json()["role"] == "salesperson"
    assert client.get("/api/me").json()["side"] == "seller"
    client.post("/api/logout")
    assert client.get("/api/me").status_code == 401
    assert {u["username"] for u in client.get("/api/demo-users").json()} == {u for u, _, _ in auth.DEMO_USERS}


def test_demo_logins_can_be_switched_off(client, monkeypatch):
    monkeypatch.setenv("DEALBRIDGE_DEMO", "0")
    assert client.post("/api/demo-login", json={"username": "sales"}).status_code == 403 and client.get("/api/demo-users").json() == []


def test_the_login_cookie_is_first_party_on_the_laptop_and_marked_for_https_on_the_internet(client, monkeypatch):
    cookie = client.post("/api/demo-login", json={"username": "sales"}).headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "secure" not in cookie
    # the Hugging Face Space (DEALBRIDGE_PUBLIC=1) also shows the site inside a frame on huggingface.co
    monkeypatch.setattr(api, "PUBLIC", True)
    cookie = client.post("/api/demo-login", json={"username": "sales"}).headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=none" in cookie and "secure" in cookie and "partitioned" in cookie
    assert "partitioned" in client.post("/api/logout").headers["set-cookie"].lower()  # the same cookie is removed


def test_the_telegram_card_knows_whether_the_bot_runs_with_this_server(client, monkeypatch):
    login(client, "sales")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    assert client.get("/api/digest").json()["telegram_bot"] is False
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:not-a-real-token")
    assert client.get("/api/digest").json()["telegram_bot"] is True


def test_only_the_procurement_officer_sends_a_request_and_only_sellers_see_customer_risk(client, web):  # noqa: F811
    login(client, "sales")
    meta = client.get("/api/meta").json()
    assert "risk" in meta["customers"][0] and meta["brain"] == "human"
    assert client.post("/api/deals", json={"customer_id": 1, "product_id": 1, "qty": 10, "budget": 500000}).status_code == 403
    login(client, "procure")
    assert "risk" not in client.get("/api/meta").json()["customers"][0]


def test_a_whole_deal_plays_through_the_api_and_each_side_sees_only_its_own_figures(client, web):  # noqa: F811
    deal_id = new_deal(client, web[0])
    d = play(client, deal_id)
    assert d["outcome"] != "open" and d["turns"] and all(t["mood_emoji"] for t in d["turns"])
    assert {t["name"] for t in d["turns"]} >= {"Meera", "Rohan"}
    assert any(t.get("used_fallback") is False for t in d["turns"] if t["side"] == "buyer")  # the model's words reached the page, not only the fallback's
    buyer_view = client.get(f"/api/deals/{deal_id}").json()
    assert "budget" in buyer_view["private"] and "unit_cost" not in buyer_view["private"]
    assert all("thinking" in t for t in buyer_view["turns"] if t["side"] == "buyer")
    assert not any("thinking" in t for t in buyer_view["turns"] if t["side"] == "seller")
    login(client, "sales")
    seller_view = client.get(f"/api/deals/{deal_id}").json()
    assert "unit_cost" in seller_view["private"] and "budget" not in seller_view["private"]
    assert seller_view["chart"] and seller_view["phase"] in ("approve", "close")
    deals = client.get("/api/deals").json()
    assert deals[0]["id"] == deal_id and deals[0]["lane"] in ("won", "approval", "closed")


def test_a_person_negotiates_through_the_api_and_the_rules_still_apply(client, web):  # noqa: F811
    deal_id = new_deal(client, web[0], mode="human")
    d = play(client, deal_id)  # the Seller AI opens; then it is the person's move
    assert d["my_turn"] and d["incoming"] and d["suggestion"]
    bad = client.post(f"/api/deals/{deal_id}/move", json={"discount_percent": 12, "advance_percent": 10, "payment_days": 10, "message": "Deal?"}).json()
    assert not bad["ok"] and any("B3" in p for p in bad["problems"])
    good = client.post(f"/api/deals/{deal_id}/move", json={"discount_percent": 12, "advance_percent": 10, "payment_days": 45, "message": "How about this?"}).json()
    assert good["ok"] and good["deal"]["turns"][-1]["name"] == "You"
    login(client, "sales")
    turn = client.post(f"/api/deals/{deal_id}/move", json={"discount_percent": 1}).json()
    assert not turn["ok"] and turn["problems"] == ["It is not your turn."]  # the seller's seat belongs to its AI right now
    login(client, "salesmgr")
    assert client.post(f"/api/deals/{deal_id}/move", json={"discount_percent": 1}).status_code == 403  # a manager never types moves
    login(client, "sales")
    assert client.post(f"/api/deals/{deal_id}/seat", json={"mode": "human"}).json()["modes"]["seller"] == "human"


def test_the_seller_desk_figures_are_for_seller_roles_only(client, web):  # noqa: F811
    deal_id = new_deal(client, web[0])
    assert client.get(f"/api/deals/{deal_id}/insights").status_code == 403
    login(client, "sales")
    r = client.get(f"/api/deals/{deal_id}/insights", params={"discount": 8, "advance": 15, "days": 45}).json()
    assert r["whatif"]["terms"]["discount"] == 8 and r["whatif"]["color"] in ("green", "yellow", "red") and r["whatif"]["curve"]
    assert r["deal"]["unit_cost"] > 0 and "card" in r and "memory" in r


def test_documents_and_manager_pages(client, web):  # noqa: F811
    deal_id = new_deal(client, web[0], budget=10 ** 7)
    d = play(client, deal_id)
    assert d["final_offer"]
    pdf = client.get(f"/api/deals/{deal_id}/quotation.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert client.get(f"/api/deals/{deal_id}/summary.pdf").status_code == 403  # the buyer never gets the seller's summary
    login(client, "salesmgr")
    assert client.get(f"/api/deals/{deal_id}/summary.pdf").content[:4] == b"%PDF"
    assert isinstance(client.get("/api/approvals").json(), list)
    assert "labels" in client.get("/api/audit").json()
    dash = client.get("/api/dashboard").json()
    assert dash["kpis"]["won"] >= 1 and dash["monthly"]
    login(client, "finance")
    assert client.get("/api/dashboard").status_code == 403


def test_the_digest_the_quote_reader_and_the_contract_check(client, web):  # noqa: F811
    login(client, "sales")
    d = client.get("/api/digest").json()
    assert "digest" in d and d["text"].startswith("Good morning")
    assert len(client.post("/api/telegram/code").json()["code"]) == 6
    assert client.post("/api/quotes/read", data={"samples": "quote_demo_a.pdf"}).status_code == 403
    r = client.post("/api/contracts/check", data={"sample": "contract_300.txt"}).json()
    assert r["findings"] and r["numbered"]
    login(client, "procure")
    q = client.post("/api/quotes/read", data={"samples": "quote_demo_a.pdf,quote_demo_b.pdf", "budget": "900000"}).json()
    assert len(q["quotes"]) == 2 and len(q["compare"]) == 2 and q["misleading"]


def test_vendor_comparison_with_rule_only_agents(client, web):  # noqa: F811
    login(client, "procure")
    meta = client.get("/api/meta").json()
    laptop = next(p for p in meta["products"] if p["name"] == "Business laptop")
    low = [v["name"] for v in meta["vendors"] if v["risk"] != "high"][:3]
    r = client.post("/api/vendors/compare", json={"customer_id": meta["customers"][0]["id"], "product_id": laptop["id"], "qty": 20,
                                                  "budget": 1150000, "vendors": low, "rules_only": True}).json()
    assert len(r["rows"]) == 3 and sum(row["chosen"] for row in r["rows"]) == 1 and not r["problems"]


def test_the_website_route_never_shadows_the_api(client):
    assert client.get("/api/no-such-thing").status_code == 404
    assert client.get("/assets/no-such-file.js").status_code == 404  # a missing script is a 404, never the page in its place
    if (api.WEB / "index.html").exists():
        page = client.get("/app/deals/1")  # any page of the app gets the app, never cached, so a rebuild is seen at once
        assert page.status_code == 200 and "<div id=\"root\">" in page.text and page.headers["cache-control"] == "no-cache"


def test_demo_mode_is_shown_and_gives_each_message_one_rewrite(client, web, monkeypatch):  # noqa: F811
    h = client.get("/api/health").json()
    assert h["demo_mode"] is False and {"provider", "reuse", "paused", "today"} <= set(h["llm"])
    monkeypatch.setenv("DEALBRIDGE_DEMO_MODE", "1")
    api.engine.cache_clear()
    deal_id = new_deal(client, web[0])
    assert client.get("/api/health").json()["demo_mode"] is True
    eng = api.engine(api.db_path())
    assert eng.max_retries == 1 and eng._agent(api.load_deal(deal_id), "seller").max_retries == 1
    api.engine.cache_clear()
