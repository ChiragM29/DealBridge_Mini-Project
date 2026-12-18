"""Drives the real Streamlit app like a user would, with a scripted fake LLM (no internet, no API key)."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import auth
import db
import llm
from auth import LoginThrottle
from session import Engine, Store
from tests.fakes import StubIndex, reply, scenario
from tools import Offer

APP = str(Path(__file__).resolve().parent.parent / "app.py")
SELLER_REPLIES = [reply(discount=4, advance=0, days=60), reply(discount=10, advance=10, days=45)]
BUYER_REPLIES = [reply(discount=12, advance=10, days=45), reply(action="accept")]


class FakeModel:
    """Stands in for llm.ask_json: replies by side, in order, then repeats the last one."""

    def __init__(self, seller=SELLER_REPLIES, buyer=BUYER_REPLIES):
        self.replies, self.calls = {"seller": list(seller), "buyer": list(buyer)}, {"seller": 0, "buyer": 0}

    def __call__(self, prompt, system="", temperature=0.0, model=None):
        side = "seller" if "Seller AI" in system else "buyer"
        i = min(self.calls[side], len(self.replies[side]) - 1)
        self.calls[side] += 1
        return self.replies[side][i]


@pytest.fixture
def web(tmp_path, monkeypatch):
    db_path = str(tmp_path / "web.db")
    monkeypatch.setenv("DEALBRIDGE_DB", db_path)
    monkeypatch.setenv("RAG_EMBEDDINGS", "hashing")
    monkeypatch.setenv("DEALBRIDGE_LLM_EXPLANATIONS", "0")
    monkeypatch.setattr(auth, "THROTTLE", LoginThrottle())
    monkeypatch.setattr(llm, "ask_json", FakeModel())
    monkeypatch.setenv("DEALBRIDGE_BRAIN", "classic")  # these page tests replay scripted moves of the classic agents; test_humanlike.py covers the default brain
    con = db.init_db(db_path)  # the same set-up the app does on first start
    db.load_seed(con, "data")
    auth.seed_demo_users(con, str(tmp_path / "demo_users.txt"))
    con.close()
    return db_path, tmp_path


def passwords(tmp_path):
    lines = (tmp_path / "demo_users.txt").read_text(encoding="utf8").splitlines()[2:]
    return {line.split()[0]: line.split()[1] for line in lines}


def new_app():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    return at


def by_label(elements, label):
    found = [e for e in elements if getattr(e, "label", None) == label]
    assert found, f"no element labelled {label!r}; have {[getattr(e, 'label', None) for e in elements]}"
    return found[0]


def log_in(at, tmp_path, username):
    at.text_input[0].input(username)
    at.text_input[1].input(passwords(tmp_path)[username])
    by_label(at.button, "Log in").click()
    at.run()
    return at


def logged_in(web, username):
    _, tmp_path = web
    at = new_app()
    return log_in(at, tmp_path, username)


def page_text(at):
    chunks = []
    for kind in ("markdown", "caption", "text", "info", "success", "warning", "error", "metric", "subheader", "header", "title"):
        chunks += [str(getattr(e, "value", "")) for e in getattr(at, kind)]
    return "\n".join(chunks)


def goto(at, page):
    at.sidebar.radio[0].set_value(page)
    at.run()
    return at


def low_risk_customer_index(db_path):
    con = db.connect(db_path)
    try:
        rows = con.execute("SELECT customer_id, name, risk_level FROM customers ORDER BY name").fetchall()
    finally:
        con.close()
    return next(i for i, r in enumerate(rows) if r["risk_level"] == "low")


def low_risk_customer_id(db_path):
    con = db.connect(db_path)
    try:
        return con.execute("SELECT customer_id FROM customers WHERE risk_level = 'low' ORDER BY customer_id").fetchone()[0]
    finally:
        con.close()


def engine_for(db_path):
    return Engine(Store(db_path), StubIndex(), StubIndex(), seller_llm=llm.json_caller(), buyer_llm=llm.json_caller(),
                  use_llm_explanations=False)


def create_request(at, db_path, human=False):
    at.selectbox[0].select_index(low_risk_customer_index(db_path))
    by_label(at.number_input, "Quantity").set_value(10)
    by_label(at.number_input, "Your budget in rupees (private: the seller never sees it)").set_value(540000)
    by_label(at.radio, "Who negotiates for you?").set_value("I negotiate myself" if human else "My AI negotiates")
    by_label(at.button, "Send request").click()
    at.run()


# --------------------------------------------------------------------------- login

def test_the_login_screen_shows_first_and_rejects_wrong_passwords(web):
    at = new_app()
    assert not at.exception and at.title[0].value == "DealBridge" and not at.sidebar.radio
    at.text_input[0].input("sales")
    at.text_input[1].input("definitely-wrong")
    by_label(at.button, "Log in").click()
    at.run()
    assert "Wrong username or password." in [e.value for e in at.error]
    assert not at.sidebar.radio


def test_only_the_two_main_companies_can_use_this_older_app(web):
    con = db.connect(web[0])
    auth.add_company_logins(con, str(web[1] / "demo_users.txt"))
    con.close()
    for username, allowed in (("buyer", True), ("seller", True), ("ganga", False), ("hoysala", False)):
        at = new_app()
        log_in(at, web[1], username)
        refused = any("not in this older app" in e.value for e in at.error)
        assert refused == (not allowed), username
        assert bool(at.sidebar.button) == allowed, username


def test_five_wrong_passwords_lock_the_account(web):
    at = new_app()
    for _ in range(5):
        at.text_input[0].input("sales")
        at.text_input[1].input("wrong-wrong")
        by_label(at.button, "Log in").click()
        at.run()
    # the 5th wrong attempt locks the account; the next attempt, even with the right password, is refused
    at.text_input[0].input("sales")
    at.text_input[1].input(passwords(web[1])["sales"])
    by_label(at.button, "Log in").click()
    at.run()
    assert any("Too many wrong passwords" in e.value for e in at.error) and not at.sidebar.radio


@pytest.mark.parametrize("username, role", [("sales", "salesperson"), ("salesmgr", "sales_manager"),
                                            ("procure", "procurement_officer"), ("finance", "finance_head"),
                                            ("director", "director"), ("payables", "accounts_payable")])
def test_each_role_sees_only_its_own_pages(web, username, role):
    at = logged_in(web, username)
    assert not at.exception
    assert list(at.sidebar.radio[0].options) == list(auth.ROLE_PAGES[role])


def test_a_role_cannot_reach_another_roles_page(web):
    at = logged_in(web, "procure")
    with pytest.raises(ValueError):  # the menu simply does not offer it
        at.sidebar.radio[0].set_value("Seller desk")
        at.run()
    at = new_app()  # a fresh page, still logged out; the buyer's own page is the only one a buyer can reach
    log_in(at, web[1], "procure")
    assert not at.exception and at.header[0].value == "My purchases"
    assert not any(m.label == "Profit margin" for m in at.metric) and "What-if calculator" not in page_text(at)


def test_logging_out_returns_to_the_login_screen(web):
    at = logged_in(web, "sales")
    by_label(at.sidebar.button, "Log out").click()
    at.run()
    assert at.title[0].value == "DealBridge" and not at.sidebar.radio


# ---------------------------------------------------------------- a request, AI vs AI

def test_a_buyer_sends_a_request_and_the_ais_close_the_deal(web):
    db_path, _ = web
    at = logged_in(web, "procure")
    assert at.header[0].value == "My purchases"
    create_request(at, db_path)
    assert any("sent" in e.value for e in at.success) and not at.exception
    store = Store(db_path)
    assert len(store.list_ids()) == 1
    goto(at, "Negotiation room")
    assert not at.exception
    s = Store(db_path).load(store.list_ids()[0])
    assert s.outcome == "accepted" and s.status == "approved_automatically" and s.final_offer.discount_percent == 10
    text = page_text(at)
    assert "Agreed and approved automatically" in text and "Explain this deal" in text
    assert len(at.chat_message) >= 4


def test_the_room_never_shows_the_other_sides_private_figures(web):
    db_path, tmp_path = web
    at = logged_in(web, "procure")
    create_request(at, db_path)
    goto(at, "Negotiation room")
    buyer_page = page_text(at)
    s = Store(db_path).load(Store(db_path).list_ids()[0])
    assert f"{s.scenario.budget:,.0f}" in buyer_page  # their own budget
    assert f"{s.scenario.unit_cost:,.0f}" not in buyer_page and "Your unit cost" not in buyer_page
    assert "margin" not in buyer_page.lower() and "unit cost" not in buyer_page.lower()
    by_label(at.sidebar.button, "Log out").click()
    at.run()
    log_in(at, tmp_path, "sales")
    goto(at, "Negotiation room")
    seller_page = page_text(at)
    assert f"{s.scenario.unit_cost:,.0f}" in seller_page
    # (the deal closed at exactly the budget, so that number may appear as the deal value; the word "budget" must not)
    assert "budget" not in seller_page.lower()


# ------------------------------------------------------------ a person plays the buyer

def test_a_human_buyer_is_stopped_by_the_rules_and_then_closes_the_deal(web):
    db_path, _ = web
    at = logged_in(web, "procure")
    at.selectbox[0].select_index(low_risk_customer_index(db_path))
    by_label(at.radio, "Who negotiates for you?").set_value("I negotiate myself")
    by_label(at.number_input, "Your budget in rupees (private: the seller never sees it)").set_value(540000)
    by_label(at.number_input, "Quantity").set_value(10)
    by_label(at.button, "Send request").click()
    at.run()
    deal_id = Store(db_path).list_ids()[0]  # the seed data already holds 500 past deals, so this is not deal 1
    goto(at, "Negotiation room")
    assert not at.exception and any(b.label == "Send offer" for b in at.button)  # the AI seller opened; it is my move
    by_label(at.number_input, "Payment days").set_value(10)  # breaks the buyer's 45-day minimum (B3)
    by_label(at.button, "Send offer").click()
    at.run()
    assert any("B3" in e.value for e in at.error)
    by_label(at.number_input, "Discount %").set_value(12.0)
    by_label(at.number_input, "Advance %").set_value(10.0)
    by_label(at.number_input, "Payment days").set_value(45)
    by_label(at.button, "Send offer").click()
    at.run()
    assert not at.exception
    by_label(at.button, "Accept their offer").click()
    at.run()
    s = Store(db_path).load(deal_id)
    assert s.outcome == "accepted" and [t.actor for t in s.turns][:2] == ["ai", "human"] and s.turns[-1].actor == "human"
    assert "Agreed" in page_text(at)


# ----------------------------------------------------------------- seller what-if

def test_the_seller_desk_what_if_calculator_reacts_to_the_sliders(web):
    db_path, _ = web
    engine_for(db_path).new_deal(customer_id=1, product_id=1, qty=10, budget=540000, created_by="t")
    at = logged_in(web, "sales")
    assert at.header[0].value == "Seller desk" and not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Profit margin"].endswith("%")
    low = float(metrics["Profit margin"].rstrip("%"))
    by_label(at.slider, "Discount %").set_value(20.0)
    at.run()
    high = float({m.label: m.value for m in at.metric}["Profit margin"].rstrip("%"))
    assert high < low and any("RED" in e.value for e in at.error)
    assert "never shown to the buyer" in page_text(at).lower()


def test_the_salesperson_can_take_over_from_the_ai_on_the_desk(web):
    db_path, _ = web
    deal_id = engine_for(db_path).new_deal(customer_id=1, product_id=1, qty=10, budget=540000)
    at = logged_in(web, "sales")
    by_label(at.button, "Take over").click()
    at.run()
    assert Store(db_path).load(deal_id).modes["seller"] == "human"
    assert any(b.label == "Let AI continue" for b in at.button)


# ------------------------------------------------------------------- approvals

def finished_yellow_deal(db_path):
    store = Store(db_path)
    engine = engine_for(db_path)
    deal_id = store.create(scenario(vendor_risk="medium"), 1, 1, {"seller": "ai", "buyer": "ai"}, "t")
    for _ in range(10):
        if engine.advance_ai(deal_id) is None:
            break
    assert store.load(deal_id).status == "waiting_for_manager"
    return deal_id


def test_the_finance_head_approves_a_deal_from_the_approvals_page(web):
    db_path, _ = web
    deal_id = finished_yellow_deal(db_path)
    at = logged_in(web, "finance")
    assert at.header[0].value == "Approvals" and not at.exception
    assert any(b.label == "Approve" for b in at.button)
    by_label(at.button, "Approve").click()
    at.run()
    assert Store(db_path).load(deal_id).status == "approved_by_manager"
    assert any("Nothing is waiting" in e.value for e in at.success)


def test_the_sales_manager_does_not_see_the_buyers_approval(web):
    db_path, _ = web
    deal_id = finished_yellow_deal(db_path)
    at = logged_in(web, "salesmgr")
    assert not any(b.label == "Approve" for b in at.button)
    assert any("Nothing is waiting" in e.value for e in at.success)
    assert Store(db_path).load(deal_id).status == "waiting_for_manager"


def test_a_borderline_offer_shows_up_for_the_sales_manager_and_can_be_approved(web):
    db_path, _ = web
    store, engine = Store(db_path), engine_for(db_path)
    llm.ask_json.replies["seller"] = [reply(discount=4, days=60)]
    deal_id = store.create(scenario(unit_cost=40000.0), 1, 1, {"seller": "ai", "buyer": "human"}, "t")
    engine.advance_ai(deal_id)
    from humans import move_from_offer
    assert engine.submit_human(deal_id, "procurement_officer", move_from_offer(Offer(10, 60000, 13, 0, 45))).ok
    assert store.load(deal_id).pending is not None
    at = logged_in(web, "salesmgr")
    assert "borderline" in page_text(at).lower()
    by_label(at.button, "Approve").click()
    at.run()
    s = store.load(deal_id)
    assert s.status == "approved_by_manager" and s.final_offer.discount_percent == 13


# -------------------------------------------- nothing unexpected is printed on a page

def internals(at):
    """Streamlit prints an object's documentation when a bare expression, such as a one-line `st.a() if x else st.b()`,
    stands on a line of its own. AppTest reports that as a 'help_info' element."""
    return at.get("help_info")


def test_no_line_of_app_py_leaves_a_bare_expression_for_streamlit_to_print():
    import ast
    tree = ast.parse(Path(APP).read_text(encoding="utf8"))
    bare = [node.lineno for node in ast.walk(tree)
            if isinstance(node, ast.Expr) and not isinstance(node.value, ast.Call)
            and not (isinstance(node.value, ast.Constant) and isinstance(node.value.value, str))]
    assert bare == [], f"bare expressions on lines {bare}: write them as if/else statements"


@pytest.mark.parametrize("username", ["sales", "salesmgr", "procure", "finance"])
def test_empty_pages_print_no_streamlit_internals(web, username):
    at = logged_in(web, username)
    for page in list(at.sidebar.radio[0].options):
        goto(at, page)
        assert not at.exception and not internals(at), f"{username} on {page!r}"


@pytest.mark.parametrize("username", ["sales", "salesmgr", "procure", "finance"])
def test_pages_with_every_kind_of_deal_print_no_streamlit_internals(web, username):
    db_path, _ = web
    store, engine = Store(db_path), engine_for(db_path)
    low = low_risk_customer_id(db_path)
    ended = engine.new_deal(customer_id=low, product_id=1, qty=10, budget=540000)  # AI against AI, agreed
    while engine.advance_ai(ended) is not None:
        pass
    walked = store.create(scenario(), 1, 1, {"seller": "ai", "buyer": "human"}, "t")  # the person walks away
    engine.advance_ai(walked)
    assert engine.submit_human(walked, "procurement_officer", {"action": "walk_away", "message": ""}).ok
    finished_yellow_deal(db_path)  # agreed, waiting for a manager
    engine.new_deal(customer_id=2, product_id=2, qty=5, budget=300000)  # still open
    assert store.load(ended).final_offer and not store.load(walked).final_offer  # both kinds of ending are covered
    at = logged_in(web, username)
    for page in list(at.sidebar.radio[0].options):
        goto(at, page)
        assert not at.exception and not internals(at), f"{username} on {page!r}"
        deals = [e for e in at.selectbox if getattr(e, "label", None) == "Deal"]
        for i in range(len(deals[0].options) if deals else 0):
            deals[0].select_index(i)
            at.run()
            assert not at.exception and not internals(at), f"{username} on {page!r}, deal choice {i}"
            deals = [e for e in at.selectbox if getattr(e, "label", None) == "Deal"]


# ------------------------------------------------------------------------ dashboard

def metrics_of(at):
    return {m.label: m.value for m in at.metric}


def test_the_dashboard_is_for_the_sales_manager_only(web):
    for username in ("sales", "procure", "finance"):
        assert "Dashboard" not in logged_in(web, username).sidebar.radio[0].options, username
    assert "Dashboard" in logged_in(web, "salesmgr").sidebar.radio[0].options


def test_the_dashboard_numbers_match_the_database(web):
    db_path, _ = web
    at = goto(logged_in(web, "salesmgr"), "Dashboard")
    assert not at.exception and at.header[0].value == "Dashboard"
    con = db.connect(db_path)
    try:
        one = lambda sql: con.execute(sql).fetchone()[0]
        won, lost = one("SELECT COUNT(*) FROM deals WHERE status = 'won'"), one("SELECT COUNT(*) FROM deals WHERE status = 'lost'")
        margin = one("SELECT AVG(margin_percent) FROM deals WHERE status = 'won'")
        value = one("SELECT SUM(qty * list_price * (1 - discount_percent / 100.0)) FROM deals WHERE status = 'won'")
    finally:
        con.close()
    m = metrics_of(at)
    assert m["Deals won"] == str(won) and m["Deals lost"] == str(lost) and m["In progress"] == "0"
    assert m["Win rate"] == f"{100 * won / (won + lost):.1f}%" and m["Average margin (won deals)"] == f"{margin:.1f}%"
    assert value > 10_000_000 and m["Value of won deals"] == f"Rs {value / 10_000_000:.2f} Cr"  # crore: it must fit on a card
    assert m["Pending payments"] == "Rs 0" and m["Overdue"] == "Rs 0"
    assert any("No payments are pending" in e.value for e in at.success)
    assert any("Won deals waiting for their balance: 0, of which 0 past the due date." in c.value for c in at.caption)


def test_a_deal_in_progress_and_a_finished_deal_move_the_numbers(web):
    db_path, _ = web
    before = metrics_of(goto(logged_in(web, "salesmgr"), "Dashboard"))
    engine, low = engine_for(db_path), low_risk_customer_id(db_path)
    engine.new_deal(customer_id=low, product_id=1, qty=3, budget=170000)  # left waiting
    finished = engine.new_deal(customer_id=low, product_id=1, qty=10, budget=540000)
    while engine.advance_ai(finished) is not None:
        pass
    s = Store(db_path).load(finished)
    assert s.status == "approved_automatically"
    at = goto(logged_in(web, "salesmgr"), "Dashboard")
    after = metrics_of(at)
    assert not at.exception
    assert after["Deals won"] == str(int(before["Deals won"]) + 1) and after["Deals lost"] == before["Deals lost"]
    assert after["In progress"] == "1"
    o = s.final_offer
    balance = 10 * 60000 * (1 - o.discount_percent / 100) * (1 - o.advance_percent / 100)  # the advance is already received
    assert 100_000 <= balance < 10_000_000 and after["Pending payments"] == f"Rs {balance / 100_000:.2f} L"
    table = at.dataframe[0].value
    assert table["Deal"].tolist() == [finished] and table["Balance (Rs)"].tolist() == [round(balance)]
    assert after["Overdue"] == "Rs 0"  # created today, so nothing is late yet
    assert any("Won deals waiting for their balance: 1, of which 0 past the due date." in c.value for c in at.caption)  # one deal, no "1 deals"
