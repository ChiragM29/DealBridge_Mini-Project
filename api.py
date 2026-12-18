"""The DealBridge web API: the tested engine behind the new website (the React app in web/).

    python -m uvicorn api:app --port 8000          then open http://localhost:8000 (the built website is served from web/dist)

Every screen of the website calls these endpoints. They use the same code as app.py: the negotiation engine (session.Engine), the
rule checker, the models, the quote and contract readers and the documents. The same role rules apply (auth.ROLE_PAGES), and each
side only ever receives its own private figures (Engine.view_for). A login is kept as a random token in an HttpOnly cookie.
"""
import dataclasses
import math
import os
import re
import secrets
import socket
import threading
import time
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import Body, Cookie, Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse

import auditlog
import auth
import authority
import catalog
import company
import company_settings
import contracts
import customer_card
import dashboard
import db
import digest
import explain
import fullspeed
import humanlike
import llm
import memory
import negotiate
import ocr
import pdfs
import phone
import quotes
import reminders
import requisitions
import scoring
import sheets
import strategy
import survey
import whatif
from insights import Insights
from rag import PolicyIndex, make_embedder
from scenarios import make_multi_scenario
from session import ACCEPT_ROLES, APPROVED, Engine, Store, incoming_offer, waiting_for
from tools import Offer

HERE = Path(__file__).parent
WEB = HERE / "web" / "dist"
SAMPLES = HERE / "data" / "samples"
COOKIE = "dealbridge_session"
SESSION_HOURS = 12
# On the internet (the Hugging Face Space, DEALBRIDGE_PUBLIC=1) the site is served over HTTPS and also shown inside the Space's own page,
# in a frame from another site, where a plain SameSite=Lax cookie is not sent: the login cookie is then marked for that (partitioned,
# so it stays tied to the page it was made on). On the laptop it stays a plain first-party cookie.
PUBLIC = os.getenv("DEALBRIDGE_PUBLIC", "0") == "1"
PUBLIC_FLAGS = "Path=/; SameSite=None; Secure; Partitioned"  # written by hand: Starlette writes Partitioned only on Python 3.14+
STATUS_TEXT = {
    "open": "In progress", "accepted": "Agreed", "walked_away": "A side walked away", "max_rounds": "No deal (round limit)",
    "stalled": "No deal (neither side moved)", "approved_automatically": "Agreed and approved automatically",
    "approved_by_manager": "Agreed and approved by a manager", "waiting_for_manager": "Agreed, waiting for a manager",
    "rejected_by_manager": "Agreed, but rejected by a manager", "waiting_for_signoffs": "Agreed, waiting for sign-offs",
    "approved_after_signoffs": "Agreed and signed off", "rejected_in_signoff": "Agreed, but refused at sign-off",
    "declined": "Request declined",
}
WAITING_TEXT = {"seller": "Waiting for the seller to accept the request", "buyer": "Waiting for the buyer to confirm"}


def status_text(s) -> str:
    """The deal's status in words; before the negotiation, whose answer it waits for."""
    who = waiting_for(s)
    if who and who[0] == "accept":
        return WAITING_TEXT[who[1]]
    return STATUS_TEXT.get(s.status, s.status)
AUDIT_TEXT = {"blocked_ai_move": "AI move blocked", "fallback_used": "Safe fallback used", "blocked_human_move": "Typed move refused",
              "permission_denied": "Permission denied", "manager_decision": "Manager decision", "login_failed": "Failed login",
              "signoff_decision": "Sign-off", "fulfilment_step": "Order step", "requisition": "Requisition", "admin_change": "Admin change",
              "password_changed": "Password changed", "role_switched": "Role switched", "request_decision": "Request answered"}
SELLER_ROLES, BUYER_ROLES = auth.SELLER_STAFF, auth.BUYER_STAFF  # everyone in a company may see that company's own figures
PURCHASING_ROLES = ("procurement_officer", "purchase_manager", "finance_head")  # read vendor quotations, compare vendors
PAYMENT_ROLES = ("salesperson", "sales_manager", "accounts_receivable")  # record that the customer paid
DASHBOARD_ROLES = ("sales_manager", "director", "credit_controller", "accounts_receivable")
AUDIT_ROLES = ("sales_manager", "finance_head", "director")
NEGOTIATORS = {"seller": "salesperson", "buyer": "procurement_officer"}

app = FastAPI(title="DealBridge", docs_url="/api/docs", openapi_url="/api/openapi.json")
SESSIONS: dict[str, dict] = {}  # token -> {"user": {...}, "until": epoch seconds}


# ------------------------------------------------------------------------------------------------ shared set-up

def db_path() -> str:
    return os.getenv("DEALBRIDGE_DB", "dealbridge.db")


# The first requests to a new database arrive together (the page and its API calls). Only one of them may
# fill it: two at once both created the starting accounts, and one failed on a username the other had just made.
_SETUP_LOCK = threading.Lock()


@lru_cache(maxsize=4)
def store(path: str) -> Store:
    with _SETUP_LOCK:  # every step below checks what is already there, so a request that waited does nothing twice
        con = db.init_db(path)
        try:
            if con.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 0:
                db.load_seed(con, "data")
            out = os.path.join(os.path.dirname(os.path.abspath(path)), "demo_users.txt")
            auth.seed_demo_users(con, out)
            auth.add_missing_demo_users(con, out)  # a database made before the eight new roles gets their people too
            auth.add_company_logins(con, out)  # and the company logins (five buyers, five sellers), after the people (seeding needs it empty)
            db.load_vendors(con, "data")  # the buying company's vendor list, filled once from data/vendors.csv
            db.load_hsn(con, company.DEFAULT_HSN)  # the built-in products' HSN codes, written into the product list once
        finally:
            con.close()
    return Store(path)


_IN_FORCE = {"path": None, "version": None}  # which database's saved set-up this process has put in force, and its version


def settings_in_force() -> None:
    """Put the company's saved set-up (company_settings.py) in force when it changed since the last request: one small read."""
    path = db_path()
    store(path)
    con = db.connect(path)
    try:
        version = company_settings.version(con)
        if _IN_FORCE["path"] != path or _IN_FORCE["version"] != version:
            if _IN_FORCE["path"] == path:
                insights.cache_clear()  # the models learn from the lists and use the rules: they are trained again when next needed
            company_settings.apply(con)
            _IN_FORCE.update(path=path, version=version)
    finally:
        con.close()


def demo_today() -> date:
    """Today on the demo clock (reminders.py), so the paperwork and the reminders agree on the date."""
    con = db.connect(db_path())
    try:
        return reminders.today(con)
    finally:
        con.close()


@lru_cache(maxsize=4)
def engine(path: str) -> Engine:
    fullspeed.keep_full_speed()
    embedder = make_embedder(os.getenv("RAG_EMBEDDINGS", "auto"))
    brain = os.getenv("DEALBRIDGE_BRAIN", "human")
    talk = humanlike.SPEECH_TEMPERATURE if brain == "human" else 0.0
    return Engine(store(path), PolicyIndex("seller", embedder=embedder), PolicyIndex("buyer", embedder=embedder),
                  seller_llm=llm.json_caller(os.getenv("GROQ_MODEL_SELLER") or None, temperature=talk),
                  buyer_llm=llm.json_caller(os.getenv("GROQ_MODEL_BUYER") or None, temperature=talk),
                  explain_llm=llm.text_caller(os.getenv("GROQ_MODEL_EXPLAIN") or None),
                  use_llm_explanations=os.getenv("DEALBRIDGE_LLM_EXPLANATIONS", "1") == "1",
                  memory=memory.NegotiationMemory(memory.load_history("data")), brain=brain,
                  max_retries=1 if demo_mode() else 2,  # the demo: one rewrite per refused message, then the safe fallback
                  workflow=os.getenv("DEALBRIDGE_WORKFLOW", "0") == "1", clock=demo_today,
                  handshake=os.getenv("DEALBRIDGE_HANDSHAKE", "0") == "1")  # the seller accepts a request and the buyer confirms it first


def demo_mode() -> bool:
    """The live demonstration (serve_web.py switches it on): replies are reused for a situation already negotiated, each message
    gets one rewrite at most, and the local model takes over when Groq's daily limit is spent or the internet is gone (see llm.py)."""
    return os.getenv("DEALBRIDGE_DEMO_MODE", "0") == "1"


@lru_cache(maxsize=12)
def insights(path: str, seller_id: int | None = None) -> Insights:
    return Insights(path, seller_id)


def clean(x):
    """Make anything JSON-safe: numpy and pandas values, dates, dataclasses, NaN."""
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [clean(v) for v in x]
    if isinstance(x, pd.DataFrame):
        return clean(x.to_dict("records"))
    if isinstance(x, pd.Series):
        return clean(x.to_dict())
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        return clean(dataclasses.asdict(x))
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, (float, np.floating)):
        v = float(x)
        return None if math.isnan(v) or math.isinf(v) else v
    if isinstance(x, (pd.Timestamp, datetime, date)):
        return x.isoformat()[:10] if isinstance(x, date) and not isinstance(x, datetime) else x.isoformat()
    return x


# ------------------------------------------------------------------------------------------------ logins

PASSWORD_PAGES = ("/api/me", "/api/me/password")  # all a person with a temporary password may use until they choose their own


def current_user(request: Request, dealbridge_session: str | None = Cookie(default=None)) -> dict:
    s = SESSIONS.get(dealbridge_session or "")
    if not s or s["until"] < time.time():
        raise HTTPException(401, "Please log in.")
    if s["user"].get("must_change") and request.url.path not in PASSWORD_PAGES:
        raise HTTPException(403, "Choose your own password first: your administrator gave you a temporary one.")
    settings_in_force()
    return s["user"]


def my_company(user: dict) -> int | None:
    """The buying company this person works for; None for a selling company's people (see my_seller)."""
    return user.get("company_id") if user["side"] == "buyer" else None


def my_seller(user: dict) -> int | None:
    """The selling company this person works for, by its row in the sellers table; None for the main one (and for a buyer's people)."""
    return user.get("seller_id") if user["side"] == "seller" else None


def seller_names() -> dict:
    con = db.connect(db_path())
    try:
        return company_settings.seller_names(con)
    finally:
        con.close()


def seller_letterhead(s) -> dict:
    """The details of the company selling in this deal, for its documents."""
    con = db.connect(db_path())
    try:
        return company_settings.letterhead(con, s.seller_id)
    finally:
        con.close()


def deal_owners() -> dict:
    """Each deal's two companies: deal id -> (the buyer's customer record, the seller's row or None for the main one)."""
    con = db.connect(db_path())
    try:
        return {r[0]: (r[1], r[2]) for r in con.execute("SELECT deal_id, customer_id, seller_id FROM deals")}
    finally:
        con.close()


def mine(user: dict, deal_id: int, owners: dict | None = None) -> bool:
    """A company sees only its own deals: a buyer those it asked for, a seller those it was asked."""
    pair = (owners if owners is not None else deal_owners()).get(deal_id)
    if user["side"] == "seller":
        return pair is not None and pair[1] == my_seller(user)
    cid = my_company(user)
    return cid is None or (pair is not None and pair[0] == cid)


def deal_user(deal_id: int, user: dict = Depends(current_user)) -> dict:
    """The logged-in person, for a page about one deal: another company's deal does not exist for them."""
    if not mine(user, deal_id):
        raise HTTPException(404, f"There is no deal {deal_id}.")
    return user


def log(user: dict, event: str, deal_id: int | None = None, detail=None, actor: str | None = None) -> None:
    """An audit line from this person's step, marked with their own company so only it reads it."""
    auditlog.record(db_path(), event, actor or user["role"], deal_id, detail, company_id=my_company(user), seller_id=my_seller(user))


def need_admin(user: dict, what: str) -> None:
    """Only a company's administrator may change its set-up, and only its own company's."""
    if not user.get("is_admin"):
        log(user, "permission_denied", None, {"tried": what})
        raise HTTPException(403, "Only your company's administrator may do this.")


def end_sessions(username: str) -> None:
    """Log a person out everywhere (their role, rights or account changed)."""
    for token in [t for t, s in SESSIONS.items() if s["user"]["username"].lower() == username.lower()]:
        SESSIONS.pop(token, None)


def need(user: dict, roles, what: str = "") -> None:
    if user["role"] not in roles:
        log(user, "permission_denied", None, {"tried": what})
        raise HTTPException(403, f"A {auth.ROLE_LABEL[user['role']]} may not {what or 'do this'}.")


def user_out(u) -> dict:
    con = db.connect(db_path())
    try:
        cid = auth.company_of(con, u)
        row = con.execute("SELECT name FROM customers WHERE customer_id = ?", (cid,)).fetchone() if cid is not None else None
        name = row[0] if row else company_settings.seller_names(con).get(u.seller_id) if u.side == "seller" and u.seller_id is not None else None
    finally:
        con.close()
    return {"company_id": cid, "seller_id": u.seller_id if u.side == "seller" else None, "company": name, "username": u.username, "name": u.full_name, "role": u.role, "label": auth.ROLE_LABEL[u.role], "side": auth.ROLE_SIDE[u.role],
            "is_admin": u.is_admin, "must_change": u.must_change, "all_roles": u.all_roles,
            "roles": [{"role": r, "label": auth.ROLE_LABEL[r]} for r in u.roles]}


def start_session(response: Response, u) -> dict:
    token = secrets.token_urlsafe(32)
    SESSIONS[token] = {"user": user_out(u), "until": time.time() + SESSION_HOURS * 3600}
    if PUBLIC:
        response.headers.append("set-cookie", f"{COOKIE}={token}; HttpOnly; Max-Age={SESSION_HOURS * 3600}; {PUBLIC_FLAGS}")
    else:
        response.set_cookie(COOKIE, token, httponly=True, samesite="lax", max_age=SESSION_HOURS * 3600)
    return SESSIONS[token]["user"]


@app.get("/api/health")
def health() -> dict:
    """Is the server up, and how is it set: the brain, practice logins, practice mode, the two companies' names and the language
    model's state (no keys)."""
    settings_in_force()
    return {"ok": True, "brain": os.getenv("DEALBRIDGE_BRAIN", "human"), "demo": demo_enabled(), "demo_mode": demo_mode(),
            "companies": companies(), "llm": llm.status()}


def companies() -> dict:
    """The companies by name, for the login page: the main selling and buying companies, and every buying and selling company that has a
    company login (with its username, which the login page fills in)."""
    store(db_path())
    con = db.connect(db_path())
    try:
        buyers = [{"username": r[0], "name": r[1]} for r in con.execute(
            "SELECT u.username, c.name FROM users u JOIN customers c ON c.customer_id = u.company_id WHERE u.all_roles = 1 AND u.active = 1 "
            "ORDER BY u.user_id")]
        names = company_settings.seller_names(con)
        sellers = [{"username": r[0], "name": names[r[1]]} for r in con.execute(
            "SELECT username, seller_id FROM users WHERE all_roles = 1 AND active = 1 AND role IN "
            f"({', '.join('?' * len(auth.SELLER_STAFF))}) ORDER BY seller_id IS NOT NULL, seller_id", auth.SELLER_STAFF) if r[1] in names]
    finally:
        con.close()
    return {"seller": company.SELLER["short"], "buyer": company.BUYER.get("name"), "buyers": buyers, "sellers": sellers}


def demo_enabled() -> bool:
    return os.getenv("DEALBRIDGE_DEMO", "1") == "1"


@app.post("/api/login")
def login(response: Response, username: str = Body(...), password: str = Body(...)) -> dict:
    store(db_path())
    con = db.connect(db_path())
    try:
        u = auth.authenticate(con, username, password, auth.THROTTLE)
    except auth.TooManyAttempts as err:
        raise HTTPException(429, str(err))
    except auth.AccountOff as err:
        raise HTTPException(403, str(err))
    finally:
        con.close()
    if u is None:
        auditlog.record(db_path(), "login_failed", username.strip()[:60])
        raise HTTPException(401, "Wrong username or password.")
    return start_session(response, u)


@app.post("/api/demo-login")
def demo_login(response: Response, username: str = Body(..., embed=True)) -> dict:
    """Practice mode only (python serve_web.py --demo): one-click login as one of the twelve starting accounts. Off when DEALBRIDGE_DEMO=0,
    as in the real system, where everyone logs in with their own password."""
    if not demo_enabled():
        raise HTTPException(403, "One-click logins are switched off. Log in with your username and password.")
    if username not in {u for u, _, _ in auth.DEMO_USERS}:
        raise HTTPException(404, "No such account.")
    store(db_path())
    con = db.connect(db_path())
    try:
        u = auth.get_user(con, username)
    finally:
        con.close()
    if u is None or not u.active:
        raise HTTPException(403, "This account is switched off.")
    return start_session(response, u)


@app.get("/api/demo-users")
def demo_users() -> list:
    return [{"username": u, "name": n, "role": r, "label": auth.ROLE_LABEL[r], "side": auth.ROLE_SIDE[r]} for u, n, r in auth.DEMO_USERS] if demo_enabled() else []


@app.post("/api/logout")
def logout(response: Response, dealbridge_session: str | None = Cookie(default=None)) -> dict:
    SESSIONS.pop(dealbridge_session or "", None)
    if PUBLIC:
        response.headers.append("set-cookie", f'{COOKIE}=""; HttpOnly; Max-Age=0; {PUBLIC_FLAGS}')
    else:
        response.delete_cookie(COOKIE)
    return {"ok": True}


@app.get("/api/me")
def me(user: dict = Depends(current_user)) -> dict:
    return user


@app.post("/api/me/role")
def switch_role(role: str = Body(..., embed=True), user: dict = Depends(current_user), dealbridge_session: str | None = Cookie(default=None)) -> dict:
    """A company login (buyer, seller) starts working as another of its own company's roles: the menu on the top bar. Only this
    login changes; a person's own login has one role and may not switch."""
    if role not in {r["role"] for r in user.get("roles", [])}:
        log(user, "permission_denied", None, {"tried": f"work as {role}"[:80]})
        raise HTTPException(403, "This login may not work in that role.")
    s = SESSIONS[dealbridge_session or ""]
    s["user"] = {**s["user"], "role": role, "label": auth.ROLE_LABEL[role]}
    if role != user["role"]:
        log(user, "role_switched", None, {"who": user["name"], "from": user["role"]}, actor=role)
    return s["user"]


@app.post("/api/me/password")
def change_my_password(user: dict = Depends(current_user), current: str = Body(...), new: str = Body(...)) -> dict:
    """Anyone changes their own password; a temporary one from the administrator must be changed before anything else."""
    con = db.connect(db_path())
    try:
        u = auth.change_password(con, user["username"], current, new)
    except PermissionError as err:
        raise HTTPException(400, str(err))
    except ValueError as err:
        raise HTTPException(400, str(err))
    finally:
        con.close()
    for s in SESSIONS.values():  # every open login of this person may carry on
        if s["user"]["username"].lower() == u.username.lower():
            s["user"]["must_change"] = False
    log(user, "password_changed", None, {"who": user["name"]})
    return {**user, "must_change": False}


# ------------------------------------------------------------------------------------------------ reference data

@app.get("/api/meta")
def meta(user: dict = Depends(current_user)) -> dict:
    con = db.connect(db_path())
    try:
        customers = [dict(r) for r in con.execute("SELECT customer_id AS id, name, size, city FROM customers ORDER BY name")]
        if user["side"] == "seller":
            risk = {r["customer_id"]: r["risk_level"] for r in con.execute("SELECT customer_id, risk_level FROM customers")}
            for c in customers:
                c["risk"] = risk[c["id"]]
        products = [dict(r) for r in con.execute("SELECT product_id AS id, name, list_price FROM products ORDER BY name")]
        vendors = [{"name": r["name"], "risk": r["risk_level"]} for r in con.execute("SELECT name, risk_level FROM vendors ORDER BY name")]
        buyer_id = my_company(user) if user["side"] == "buyer" else company_settings.buyer_company_id(con)
        sellers = [{"id": k or 0, "name": v} for k, v in company_settings.seller_names(con).items()]  # 0: the main selling company
    finally:
        con.close()
    lim = authority.limits()
    mine = {k: getattr(lim, k) for k in company_settings.LIMIT_FIELDS[user["side"]]}  # each company sees only its own sign-off amounts
    return clean({"customers": customers, "products": products, "vendors": vendors, "sellers": sellers if user["side"] == "buyer" else [],
                  "buyer_company": next((c for c in customers if c["id"] == buyer_id), None),
                  "limits": mine,
                  "samples": {"quotes": sample_quotes(),
                              "contracts": sorted(p.name for p in (SAMPLES / "contracts").glob("*.txt"))},
                  "brain": os.getenv("DEALBRIDGE_BRAIN", "human")})


def own_company(customer_id: int, user: dict) -> int:
    """A buying company's staff buy for their own company (the main one once its administrator has chosen it on the Admin page)."""
    buyer_id = my_company(user)
    if buyer_id is not None and int(customer_id) != buyer_id:
        raise HTTPException(400, f"You buy for {user.get('company') or 'your own company'} only.")
    return int(customer_id)


# ------------------------------------------------------------------------------------------------ deals

def lane(s, side: str, role: str) -> str:
    """Where a deal sits on the pipeline, from this person's point of view."""
    who = waiting_for(s)
    if s.outcome == "open":
        if who and who[0] == "accept":
            return "your_move" if who[1] == side and role in ACCEPT_ROLES[side] else "negotiating"
        if who and who[0] == "human" and who[1] == side and role == NEGOTIATORS[side]:
            return "your_move"
        if who and who[0] == "manager":
            return "approval"
        return "negotiating"
    if s.status in ("waiting_for_manager", "waiting_for_signoffs"):
        return "approval"
    if s.outcome == "accepted" and s.status in APPROVED:
        return "won"
    return "closed"


def workflow_out(s, v: dict, role: str) -> dict:
    """The paperwork part of a deal for this person: their company's sign-offs, and the order-to-cash steps with what they may do."""
    chain = [{**step, "label": auth.ROLE_LABEL[step["role"]]} for step in v["signoffs"]]
    nxt = authority.next_signoff(v["signoffs"])
    done = v["fulfilment"]
    steps = []
    if s.status in APPROVED:
        for st in authority.STEPS:
            ready = st.key not in done and all(n in done for n in st.needs)
            steps.append({"key": st.key, "label": st.label, "side": st.side, "role": st.role, "role_label": auth.ROLE_LABEL.get(st.role, "System"),
                          "done": done.get(st.key), "ready": ready, "mine": bool(ready and st.role == role)})
    return {"workflow": v["workflow"], "signoffs": chain, "requisition": v["requisition"], "fulfilment": steps,
            "can_signoff": bool(v["workflow"] and s.status == "waiting_for_signoffs" and nxt and nxt["role"] == role),
            "paid": "payment_received" in done}


def turn_out(t: dict, side: str) -> dict:
    t = dict(t)
    mood = t.get("mood") or ""
    t["mood_emoji"] = strategy.MOODS[mood][0] if mood in strategy.MOODS else ""
    t["name"] = humanlike.PERSONAS[t["side"]][0] if t["actor"] == "ai" and mood else (
        "Manager" if t["actor"] == "manager" else ("You" if t["side"] == side else ("The seller" if t["side"] == "seller" else "The buyer")))
    t["terms"] = strategy.terms(Offer(**{"qty": 1, "list_price": 1.0, **t["offer"]})) if t.get("offer") else ""
    return t


def deal_out(s, user: dict, lang: str = "en") -> dict:
    side, role = user["side"], user["role"]
    v = Engine.view_for(s, side)
    sc = s.scenario
    who = waiting_for(s)
    out = {"id": s.deal_id, **v["public"], "list_value": sc.list_value, "round": v["round"], "max_rounds": v["max_rounds"],
           "extra_used": s.extra_used, "outcome": v["outcome"], "status": v["status"], "status_text": status_text(s),
           "handshake": s.handshake, "can_respond": bool(who and who[0] == "accept" and who[1] == side and role in ACCEPT_ROLES[side]),
           "side": side, "modes": v["modes"], "waiting_for": {"kind": who[0], "side": who[1]} if who else None,
           "my_turn": bool(who and who[0] == "human" and who[1] == side and role == NEGOTIATORS[side]),
           "can_take_over": role == NEGOTIATORS[side] and v["outcome"] == "open" and v["modes"][side] == "ai",
           "can_let_ai": role == NEGOTIATORS[side] and v["outcome"] == "open" and v["modes"][side] == "human",
           "turns": [turn_out(t, side) for t in v["turns"]], "events": v["events"], "private": v["private"],
           "final_offer": v["final_offer"], "approval": v["approval"], "decision": v["decision"], "pending": v["pending"],
           "lane": lane(s, side, role), "brain": engine(db_path()).brain}
    out["seller"] = seller_names().get(s.seller_id, "")
    out["partner"] = out["seller"] if side == "buyer" else sc.customer_name  # the company on the other side of the table
    out["explanation"] = v["explanation"]
    if lang != "en" and v["explanation"] and v["final_offer"]:
        o = Offer(**v["final_offer"])
        eng = engine(db_path())
        out["explanation"] = explain.explain_in(lang, side, o, sc, scoring.approval(side, o, sc), llm=eng.explain_llm, use_llm=eng.use_llm_explanations)
    if v["final_offer"]:
        f = scoring.fairness(Offer(**v["final_offer"]), sc)
        out["fairness"] = {"band": f["band"], "score": f["score"]} if f else None
    incoming = incoming_offer(s, side)
    if incoming is not None:
        h = scoring.side_health(side, incoming, sc)
        out["incoming"] = {"offer": dataclasses.asdict(incoming), "color": h.color, "reasons": list(h.reasons)}
        agent = engine(db_path())._agent(s, side)
        best = agent.repair(incoming)
        out["suggestion"] = dataclasses.asdict(best) if best else None
    else:
        agent = engine(db_path())._agent(s, side)
        best = agent.repair(agent.fallback_base(None))
        out["incoming"], out["suggestion"] = None, dataclasses.asdict(best) if best else None
    out["chart"] = [{"round": t["round"], "side": t["side"], "discount": t["offer"]["discount_percent"], "advance": t["offer"]["advance_percent"],
                     "days": t["offer"]["payment_days"]} for t in v["turns"] if t.get("offer")]
    out.update(workflow_out(s, v, role))
    if v["outcome"] == "open":
        out["phase"] = "negotiate"
    elif v["status"] in ("waiting_for_manager", "waiting_for_signoffs"):
        out["phase"] = "approve"
    else:
        out["phase"] = "close"
    return clean(out)


def load_deal(deal_id: int):
    try:
        return store(db_path()).load(deal_id)
    except Exception:
        raise HTTPException(404, f"No deal {deal_id}.")


@app.get("/api/deals")
def deals(user: dict = Depends(current_user)) -> list:
    st_ = store(db_path())
    rows, owners, sellers = [], deal_owners(), seller_names()
    for deal_id in st_.list_ids():
        if not mine(user, deal_id, owners):
            continue
        s = st_.load(deal_id)
        sc = s.scenario
        last = next((t for t in reversed(s.turns) if t.offer is not None), None)
        who = waiting_for(s)
        seller = sellers.get(s.seller_id, "")
        rows.append({"id": deal_id, "customer": sc.customer_name, "seller": seller,
                     "partner": seller if user["side"] == "buyer" else sc.customer_name, "product": sc.product_name, "qty": sc.qty, "list_value": sc.list_value,
                     "round": s.round, "max_rounds": s.max_rounds, "status": s.status, "status_text": status_text(s),
                     "outcome": s.outcome, "lane": lane(s, user["side"], user["role"]), "my_seat": s.modes[user["side"]],
                     "waiting_for": {"kind": who[0], "side": who[1]} if who else None,
                     "last_offer": dataclasses.asdict(last.offer) if last else None, "last_mood": last.mood if last else "",
                     "final_offer": dataclasses.asdict(s.final_offer) if s.final_offer else None})
    return clean(rows[::-1])


@app.post("/api/deals")
def new_deal(user: dict = Depends(current_user), customer_id: int = Body(...), product_id: int = Body(...), qty: int = Body(...),
             budget: float = Body(...), mode: str = Body("ai"), one_time_fees: float = Body(0.0), requisition_id: int | None = Body(None),
             seller_id: int = Body(0)) -> dict:
    """A purchase request to one selling company (seller_id from /api/meta; 0: the main one). From an approved requisition, its company, item, quantity and budget are used."""
    need(user, ("procurement_officer",), "send a purchase request")
    if (seller_id or None) not in seller_names():
        raise HTTPException(400, "Choose a selling company from the list.")
    req = None
    if requisition_id:
        con = db.connect(db_path())
        try:
            r = requisitions.get(con, int(requisition_id))
        except KeyError as err:
            raise HTTPException(404, str(err).strip("'\""))
        finally:
            con.close()
        if my_company(user) is not None and r["customer_id"] != my_company(user):
            raise HTTPException(404, f"There is no requisition {requisition_id}.")
        if r["status"] != "approved":
            raise HTTPException(400, f"Requisition {r['number']} is {r['status']}; only an approved one can become a purchase request.")
        customer_id, product_id, qty, budget = r["customer_id"], r["product_id"], r["qty"], r["budget"]
        req = {"id": r["requisition_id"], "number": r["number"]}
    else:
        customer_id = own_company(customer_id, user)
    try:
        deal_id = engine(db_path()).new_deal(customer_id, product_id, int(qty), float(budget), buyer_mode="human" if mode == "human" else "ai",
                                             created_by=user["username"], one_time_fees=float(one_time_fees), requisition=req,
                                             seller_id=seller_id or None)
    except ValueError as err:
        raise HTTPException(400, str(err))
    if req:
        con = db.connect(db_path())
        try:
            requisitions.mark_ordered(con, req["id"], deal_id)
        finally:
            con.close()
    return {"id": deal_id}


@app.get("/api/deals/{deal_id}")
def deal(deal_id: int, lang: str = "en", user: dict = Depends(deal_user)) -> dict:
    return deal_out(load_deal(deal_id), user, lang)


@app.post("/api/deals/{deal_id}/advance")
def advance(deal_id: int, user: dict = Depends(deal_user)) -> dict:
    """Play the next AI turn, if it is an AI's turn. The website calls this in a loop, with a typing animation in between."""
    try:
        turn = engine(db_path()).advance_ai(deal_id)
    except llm.QuotaExhausted:
        raise HTTPException(503, "The AI's daily limit is used up. Take over to continue yourself, or try again later.")
    return {"moved": turn is not None, "deal": deal_out(load_deal(deal_id), user)}


@app.post("/api/deals/{deal_id}/respond")
def respond(deal_id: int, user: dict = Depends(deal_user), accept: bool = Body(...), note: str = Body("")) -> dict:
    """Before the negotiation: the seller accepts (or declines) the purchase request, then the buyer confirms (or withdraws) it."""
    try:
        ok = engine(db_path()).respond_request(deal_id, user["role"], accept, by=user["name"], note=note)
    except PermissionError as err:
        raise HTTPException(403, str(err))
    if not ok:
        raise HTTPException(400, "This request is not waiting for your company's answer.")
    return deal_out(load_deal(deal_id), user)


@app.post("/api/deals/{deal_id}/move")
def move(deal_id: int, user: dict = Depends(deal_user), action: str = Body("offer"), discount_percent: float = Body(0.0),
         advance_percent: float = Body(0.0), payment_days: int = Body(30), freebies_cost: float = Body(0.0), message: str = Body("")) -> dict:
    try:
        r = engine(db_path()).submit_human(deal_id, user["role"], {"action": action, "discount_percent": discount_percent, "advance_percent": advance_percent,
                                                                   "payment_days": payment_days, "freebies_cost": freebies_cost, "message": message})
    except PermissionError as err:
        raise HTTPException(403, str(err))
    return clean({"ok": r.ok, "problems": [getattr(p, "message", p) for p in r.problems],
                  "suggestion": dataclasses.asdict(r.suggestion) if r.suggestion else None, "deal": deal_out(load_deal(deal_id), user)})


@app.post("/api/deals/{deal_id}/seat")
def seat(deal_id: int, user: dict = Depends(deal_user), mode: str = Body(..., embed=True)) -> dict:
    try:
        engine(db_path()).set_mode(deal_id, user["role"], mode)
    except (PermissionError, ValueError) as err:
        raise HTTPException(403, str(err))
    return deal_out(load_deal(deal_id), user)


@app.post("/api/deals/{deal_id}/decide")
def decide(deal_id: int, user: dict = Depends(deal_user), approve: bool = Body(..., embed=True)) -> dict:
    try:
        ok = engine(db_path()).manager_decide(deal_id, user["role"], approve)
    except PermissionError as err:
        raise HTTPException(403, str(err))
    return {"ok": ok, "deal": deal_out(load_deal(deal_id), user)}


@app.post("/api/deals/{deal_id}/signoff")
def signoff(deal_id: int, user: dict = Depends(deal_user), approve: bool = Body(...), note: str = Body("")) -> dict:
    """The next person in this company's sign-off chain approves or refuses the agreed deal (authority.py)."""
    try:
        ok = engine(db_path()).signoff(deal_id, user["role"], approve, by=user["name"], note=note)
    except PermissionError as err:
        raise HTTPException(403, str(err))
    return {"ok": ok, "deal": deal_out(load_deal(deal_id), user)}


@app.post("/api/deals/{deal_id}/fulfil")
def fulfil(deal_id: int, user: dict = Depends(deal_user), step: str = Body(...), note: str = Body("")) -> dict:
    """One step after the deal is signed off: the tax invoice, the goods received, the payment released or received."""
    try:
        entry = engine(db_path()).fulfil(deal_id, user["role"], step, by=user["name"], note=note)
    except PermissionError as err:
        raise HTTPException(403, str(err))
    except ValueError as err:
        raise HTTPException(400, str(err))
    if step == "payment_received":  # the money is in: the deal's payment is recorded and the reminders stop
        con = db.connect(db_path())
        try:
            reminders.record_payment(con, deal_id, user["role"], reminders.today(con))
        except (KeyError, ValueError):
            pass  # already recorded from the reminders list
        finally:
            con.close()
    return {"ok": True, "entry": entry, "deal": deal_out(load_deal(deal_id), user)}


def _buyer_city(deal_id: int) -> str:
    con = db.connect(db_path())
    try:
        row = con.execute("SELECT c.city FROM deals d JOIN customers c USING (customer_id) WHERE d.deal_id = ?", (deal_id,)).fetchone()
    finally:
        con.close()
    return row["city"] if row else ""


@app.get("/api/deals/{deal_id}/purchase_order.pdf")
def purchase_order_pdf(deal_id: int, user: dict = Depends(deal_user)):
    s = load_deal(deal_id)
    po = s.fulfilment.get("purchase_order")
    if s.final_offer is None or not po:
        raise HTTPException(400, "There is no purchase order yet: it is issued once both companies have signed off.")
    return Response(pdfs.purchase_order_pdf(deal_id, s.final_offer, s.scenario, po["number"], date.fromisoformat(po["at"]),
                                            _buyer_city(deal_id), (s.requisition or {}).get("number", ""), seller_letterhead(s)),
                    media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="purchase_order_{deal_id}.pdf"'})


@app.get("/api/deals/{deal_id}/invoice.pdf")
def invoice_pdf(deal_id: int, user: dict = Depends(deal_user)):
    s = load_deal(deal_id)
    inv, po = s.fulfilment.get("invoice"), s.fulfilment.get("purchase_order")
    if s.final_offer is None or not inv:
        raise HTTPException(400, "There is no tax invoice yet: Accounts Receivable issues it after the sales order.")
    return Response(pdfs.tax_invoice_pdf(deal_id, s.final_offer, s.scenario, inv["number"], date.fromisoformat(inv["at"]),
                                         _buyer_city(deal_id), po["number"] if po else "", seller_letterhead(s)),
                    media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="tax_invoice_{deal_id}.pdf"'})


@app.get("/api/deals/{deal_id}/quotation.pdf")
def quotation_pdf(deal_id: int, user: dict = Depends(deal_user)):
    s = load_deal(deal_id)
    if s.final_offer is None:
        raise HTTPException(400, "There is no agreed offer yet.")
    return Response(pdfs.quotation_pdf(deal_id, s.final_offer, s.scenario, letterhead=seller_letterhead(s)), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="quotation_Q{deal_id}.pdf"'})


@app.get("/api/deals/{deal_id}/summary.pdf")
def summary_pdf(deal_id: int, user: dict = Depends(deal_user)):
    need(user, SELLER_ROLES, "download the seller's confidential deal summary")
    s = load_deal(deal_id)
    if s.final_offer is None:
        raise HTTPException(400, "There is no agreed offer yet.")
    ap = scoring.approval("seller", s.final_offer, s.scenario)
    f = scoring.fairness(s.final_offer, s.scenario)
    return Response(pdfs.deal_summary_pdf(deal_id, s.final_offer, s.scenario, ap, s.explanations.get("seller") or "", f["band"] if f else None),
                    media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="deal_summary_{deal_id}.pdf"'})


# ------------------------------------------------------------------------------------------------ the seller's preparation

@app.get("/api/deals/{deal_id}/insights")
def deal_insights(deal_id: int, discount: float | None = None, advance: float | None = None, days: int | None = None,
                  extras: float | None = None, user: dict = Depends(deal_user)) -> dict:
    """Seller side only: the what-if figures, the three models' advice, the customer card and the negotiation memory.
    Terms left out start from the buyer's latest offer."""
    need(user, SELLER_ROLES, "see the seller's private figures")
    s = load_deal(deal_id)
    sc = s.scenario
    base = incoming_offer(s, "seller")
    d = discount if discount is not None else (base.discount_percent if base else 5.0)
    a = advance if advance is not None else (base.advance_percent if base else 15.0)
    n = days if days is not None else (base.payment_days if base else 45)
    extras = extras if extras is not None else (base.freebies_cost if base else 0.0)
    w = whatif.seller_what_if(sc, d, a, n, extras)
    ins = insights(db_path(), s.seller_id)
    customer_id, size = ins.deal_customer(deal_id)
    eng = engine(db_path())
    mem = eng.memory
    cid = mem.partner_id("customer", sc.customer_name) if s.seller_id is None else None  # the memory is the main company's own history
    profile = mem.profile("customer", cid) if cid is not None else None
    con = db.connect(db_path())
    try:
        row = con.execute("SELECT customer_id, product_id FROM deals WHERE deal_id = ?", (deal_id,)).fetchone()
        card = customer_card.card(con, row["customer_id"], row["product_id"], seller_id=s.seller_id) if row else None
    finally:
        con.close()
    return clean({
        "deal": {"customer": sc.customer_name, "product": sc.product_name, "qty": sc.qty, "list_price": sc.list_price, "unit_cost": sc.unit_cost,
                 "customer_risk": sc.customer_risk},
        "whatif": {"terms": {"discount": d, "advance": a, "days": n, "extras": extras}, "margin": w.margin_percent, "profit": w.profit,
                   "waiting_cost": w.waiting_cost, "unpaid": w.unpaid, "color": w.health.color, "reasons": list(w.health.reasons),
                   "closest": dataclasses.asdict(w.closest) if w.closest and w.closest != w.offer else None, "closest_margin": w.closest_margin,
                   "curve": whatif.margin_curve(sc, a, n, extras)},
        "credit": ins.credit_view(customer_id), "price": ins.price_view(size, sc.customer_risk, sc.qty, sc.list_price, sc.unit_cost, w.offer),
        "unusual": ins.offer_check(customer_id, sc.qty, sc.list_price, sc.unit_cost, w.offer), "notes": ins.notes,
        "card": card, "memory": {"profile": profile, "lever": memory.LEVER_WORDS.get(profile["lever"]) if profile and profile.get("lever") else None,
                                 "similar": [{"day": r.day, "note": r.note} for r in mem.recall("customer", cid, f"{sc.product_name} {sc.qty}", k=3)] if cid is not None else []},
    })


# ------------------------------------------------------------------------------------------------ managers

@app.get("/api/approvals")
def approvals(user: dict = Depends(current_user), lang: str = "en") -> list:
    need(user, ("sales_manager", "finance_head"), "see approvals")
    st_ = store(db_path())
    out, owners = [], deal_owners()
    for deal_id in st_.list_ids():
        if not mine(user, deal_id, owners):
            continue
        s = st_.load(deal_id)
        v = Engine.view_for(s, user["side"])
        if v["pending"] or (s.outcome == "accepted" and s.decisions.get(user["side"], False) is None):
            out.append(deal_out(s, user, lang))
    return out


@app.get("/api/tasks")
def tasks(user: dict = Depends(current_user)) -> list:
    """What this person has to do now: a manager's decision, a sign-off, an order step, or a requisition to approve or order."""
    role, side = user["role"], user["side"]
    out, owners, sellers = [], deal_owners(), seller_names()
    st_ = store(db_path())
    for deal_id in st_.list_ids():
        if not mine(user, deal_id, owners):
            continue
        s = st_.load(deal_id)
        sc = s.scenario
        title = f"Deal {deal_id}: {sc.qty} x {sc.product_name}, {sc.customer_name if side == 'seller' else 'from ' + sellers.get(s.seller_id, '')}"
        who = waiting_for(s)
        if who and who[0] == "accept" and who[1] == side and role == accept_task_role(s, side):
            out.append({"kind": "accept", "deal_id": deal_id, "title": title,
                        "what": "Accept the purchase request" if side == "seller" else "Confirm the request: the seller accepted it"})
        if role == auth.MANAGER_FOR_SIDE[side] and ((s.pending and s.pending["side"] == side) or
                                                     (s.outcome == "accepted" and s.decisions.get(side, False) is None)):
            out.append({"kind": "manager", "deal_id": deal_id, "title": title, "what": "Decide on a borderline deal"})
        if not s.workflow or s.outcome != "accepted":
            continue
        nxt = authority.next_signoff(s.signoffs.get(side, [])) if s.status == "waiting_for_signoffs" else None
        if nxt and nxt["role"] == role:
            out.append({"kind": "signoff", "deal_id": deal_id, "title": title, "what": "Sign off the agreed deal", "detail": nxt["reason"],
                        "rule": nxt["rule"]})
        if s.status in APPROVED:
            for st in authority.steps_ready(s.fulfilment):
                if st.role == role:
                    out.append({"kind": "fulfil", "deal_id": deal_id, "title": title, "what": st.label, "step": st.key})
    if side == "buyer":
        con = db.connect(db_path())
        try:
            for r in requisitions.list_all(con):
                if my_company(user) is not None and r["customer_id"] != my_company(user):
                    continue
                head = f"{r['number']}: {r['qty']} x {r['product']} for {r['department']}"
                if r["status"] == "waiting" and r["waiting_for"] == role:
                    out.append({"kind": "requisition", "requisition_id": r["requisition_id"], "title": head, "what": "Approve the requisition",
                                "detail": r["justification"]})
                elif r["status"] == "approved" and role == "procurement_officer":
                    out.append({"kind": "order", "requisition_id": r["requisition_id"], "title": head, "what": "Send the purchase request"})
        finally:
            con.close()
    return clean(out)


def accept_task_role(s, side: str) -> str:
    """Whose task list shows the request to answer: the salesperson's on the seller's side; on the buyer's side the requester's when it
    came from a requisition, otherwise the procurement officer's. (The other role in ACCEPT_ROLES may answer it too.)"""
    if side == "seller":
        return "salesperson"
    return "requester" if s.requisition else "procurement_officer"


@app.get("/api/requisitions")
def requisitions_list(user: dict = Depends(current_user)) -> list:
    need(user, BUYER_ROLES, "see the purchase requisitions")
    con = db.connect(db_path())
    try:
        rows = [r for r in requisitions.list_all(con) if my_company(user) is None or r["customer_id"] == my_company(user)]
    finally:
        con.close()
    for r in rows:
        r["waiting_for_label"] = auth.ROLE_LABEL.get(r["waiting_for"], "") if r["waiting_for"] else ""
        r["can_decide"] = r["waiting_for"] == user["role"]
        r["can_order"] = r["status"] == "approved" and user["role"] == "procurement_officer"
        for a in r["approvals"]:
            a["label"] = auth.ROLE_LABEL[a["role"]]
    return clean(rows)


@app.post("/api/requisitions")
def requisition_new(user: dict = Depends(current_user), department: str = Body(...), customer_id: int = Body(...), product_id: int = Body(...),
                    qty: int = Body(...), budget: float = Body(...), justification: str = Body(...), need_by: str = Body("")) -> dict:
    need(user, ("requester",), "raise a purchase requisition")
    customer_id = own_company(customer_id, user)
    con = db.connect(db_path())
    try:
        rid = requisitions.create(con, user["username"], department, int(customer_id), int(product_id), int(qty), float(budget),
                                  justification, need_by, reminders.today(con))
        number = requisitions.get(con, rid)["number"]
    except ValueError as err:
        raise HTTPException(400, str(err))
    finally:
        con.close()
    log(user, "requisition", None, {"requisition": number, "action": "raised", "budget": float(budget)})
    return {"id": rid, "number": number}


@app.post("/api/requisitions/{requisition_id}/decide")
def requisition_decide(requisition_id: int, user: dict = Depends(current_user), approve: bool = Body(...), note: str = Body("")) -> dict:
    need(user, ("purchase_manager", "finance_head"), "approve purchase requisitions")
    con = db.connect(db_path())
    try:
        if my_company(user) is not None and requisitions.get(con, requisition_id)["customer_id"] != my_company(user):
            raise KeyError(f"There is no requisition {requisition_id}.")
        r = requisitions.decide(con, requisition_id, user["role"], approve, user["name"], note, reminders.today(con))
    except KeyError as err:
        raise HTTPException(404, str(err).strip("'\""))
    except PermissionError as err:
        raise HTTPException(403, str(err))
    except ValueError as err:
        raise HTTPException(400, str(err))
    finally:
        con.close()
    log(user, "requisition", None, {"requisition": r["number"], "action": "approved" if approve else "rejected"})
    return clean(r)


@app.get("/api/dashboard")
def dashboard_view(user: dict = Depends(current_user)) -> dict:
    need(user, DASHBOARD_ROLES, "see the sales dashboard")
    con = db.connect(db_path())
    try:
        sid = my_seller(user)
        k, monthly, pending = dashboard.kpis(con, seller_id=sid), dashboard.monthly_outcomes(con, sid), dashboard.pending_payments(con, seller_id=sid)
    finally:
        con.close()
    ins = insights(db_path(), sid)
    earliest = ins.earliest_forecast_date()
    forecast = None
    if earliest is not None and earliest <= date.today():
        f = ins.cash_forecast(min(max(ins.default_forecast_date(), earliest), date.today()))
        if f["ok"]:
            weekly = f["weekly"]
            forecast = {"origin": f["origin"], "totals": f["totals"], "actual": f.get("actual"), "open_deals": f["open_deals"],
                        "weeks": [{"week": d.strftime("%d %b"), "total": float(r["forecast"]), "won": float(r["open_deals"])} for d, r in weekly.iterrows()]}
    odd = ins.unusual_deals(10)
    return clean({"kpis": k, "monthly": monthly.reset_index().to_dict("records") if len(monthly) else [],
                  "pending": pending.to_dict("records") if len(pending) else [], "forecast": forecast,
                  "notes": ins.notes, "unusual": odd.to_dict("records") if odd is not None and not odd.empty else []})


@app.get("/api/audit")
def audit(user: dict = Depends(current_user), event: str | None = None) -> dict:
    need(user, AUDIT_ROLES, "read the audit log")
    cid, sid, owners = my_company(user), my_seller(user), deal_owners()
    if user["side"] == "buyer" and cid is None:  # no buying company is set up at all: one buyer, one log
        return clean({"labels": AUDIT_TEXT, "counts": auditlog.counts(db_path()), "rows": auditlog.recent(db_path(), 200, event)})

    def ours(r) -> bool:
        """A company reads only its own lines: its people's steps and what happened in its own deals. The main selling company also
        reads the lines that belong to no company, such as failed logins."""
        if r["deal_id"] is not None and r["deal_id"] in owners:
            return mine(user, r["deal_id"], owners)
        if user["side"] == "buyer":
            return r["company_id"] == cid
        return r["company_id"] is None and r["seller_id"] == sid

    own = [r for r in auditlog.recent(db_path(), 1_000_000) if ours(r)]
    counts = {}
    for r in own:
        counts[r["event"]] = counts.get(r["event"], 0) + 1
    return clean({"labels": AUDIT_TEXT, "counts": counts, "rows": [r for r in own if event is None or r["event"] == event][:200]})


# ------------------------------------------------------------------------------------------------ the morning digest

@app.get("/api/digest")
def digest_view(user: dict = Depends(current_user)) -> dict:
    con = db.connect(db_path())
    try:
        reminders.sync(con)
        offset, as_of = reminders.clock_offset(con), reminders.today(con)
        u = auth.get_user(con, user["username"])
        chats = con.execute("SELECT COUNT(*) FROM telegram_links WHERE user_id = ?", (u.user_id,)).fetchone()[0]
        waiting = reminders.pending(con, as_of, my_seller(user)) if user["side"] == "seller" else None
    finally:
        con.close()
    d = digest.build(db_path(), user["role"], as_of, my_company(user), my_seller(user))
    return clean({"as_of": as_of, "offset": offset, "digest": d, "text": digest.to_text(d, user["name"]), "telegram_linked": bool(chats),
                  "telegram_bot": bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip()),  # the bot (bot.py) runs where its token is
                  "waiting_payments": waiting.to_dict("records") if waiting is not None and not waiting.empty else []})


@app.post("/api/digest/clock")
def move_clock(user: dict = Depends(current_user), days: int = Body(..., embed=True)) -> dict:
    """The test clock for the payment reminders and the morning digest: an administrator moves it to check them before real payments
    fall due (and the seller's staff in practice mode)."""
    if not (user.get("is_admin") or (demo_mode() and user["side"] == "seller")):
        need(user, (), "move the test clock")
    con = db.connect(db_path())
    try:
        reminders.reset_clock(con) if days == 0 else reminders.move_clock(con, int(days))
    except ValueError as err:
        raise HTTPException(400, str(err))
    finally:
        con.close()
    return digest_view(user)


@app.post("/api/payments/{deal_id}/paid")
def paid(deal_id: int, user: dict = Depends(current_user)) -> dict:
    need(user, PAYMENT_ROLES, "record a payment")
    if not mine(user, deal_id):
        raise HTTPException(404, f"There is no deal {deal_id}.")
    con = db.connect(db_path())
    try:
        late = reminders.record_payment(con, deal_id, user["role"], reminders.today(con))
    except (KeyError, ValueError) as err:
        raise HTTPException(400, str(err).strip("'\""))
    finally:
        con.close()
    return {"ok": True, "days_late": late}


@app.post("/api/telegram/code")
def telegram_code(user: dict = Depends(current_user)) -> dict:
    con = db.connect(db_path())
    try:
        u = auth.get_user(con, user["username"])
        return {"code": phone.new_link_code(con, u.user_id)}
    finally:
        con.close()


# ------------------------------------------------------------------------------------------------ the buyer's tools

QUOTE_SAMPLE_TYPES = {".pdf": "application/pdf", ".jpg": "image/jpeg"}
MAX_QUOTES = 10  # quotations read at once
MAX_QUOTE_BYTES = 15 * 1024 * 1024  # one quotation file


def sample_quotes() -> list[str]:
    """The sample quotations the Quotations page offers, by file name."""
    return sorted(p.name for p in (SAMPLES / "quotes").glob("*") if p.suffix in QUOTE_SAMPLE_TYPES)


async def chosen_quotes(files: list[UploadFile], samples: str, order: str) -> list[dict]:
    """The quotations the person chose: each exactly once, in the order chosen. order lists "file" or "sample" for each one (the
    next uploaded file, or the next sample name); without it the uploads come first. A sample is looked up by its exact name and
    never takes the place of an uploaded file with the same name, and a name that is not a sample is refused, not skipped."""
    offered = set(sample_quotes())
    picked = [n.strip() for n in samples.split(",") if n.strip()]
    for name in picked:
        if name not in offered:
            raise HTTPException(400, f"There is no sample quotation called {name}.")
    if len(set(picked)) < len(picked):
        raise HTTPException(400, "A sample quotation was chosen twice. Choose each one once.")
    steps = [t.strip() for t in order.split(",") if t.strip()] if order.strip() else ["file"] * len(files) + ["sample"] * len(picked)
    if set(steps) - {"file", "sample"} or steps.count("file") != len(files) or steps.count("sample") != len(picked):
        raise HTTPException(400, "The chosen quotations did not arrive as they were chosen. Choose them again.")
    if not steps:
        raise HTTPException(400, "Choose at least one quotation to read.")
    if len(steps) > MAX_QUOTES:
        raise HTTPException(400, f"Read at most {MAX_QUOTES} quotations at a time.")
    uploads, names, taken, chosen = iter(files), iter(picked), set(), []
    for position, step in enumerate(steps, 1):
        if step == "file":
            upload = next(uploads)
            sent = (upload.filename or "").replace("%22", '"').replace("%0D", "").replace("%0A", "")  # how a browser sends " (and line breaks) in a file name
            original = re.split(r"[\\/]", sent)[-1].strip() or f"quotation {position}"
            data = await upload.read()
            if len(data) > MAX_QUOTE_BYTES:
                raise HTTPException(400, f"{original} is larger than {MAX_QUOTE_BYTES // (1024 * 1024)} MB. Send a smaller file or a photo of each page.")
        else:
            original = next(names)
            data = (SAMPLES / "quotes" / original).read_bytes()
        chosen.append({"position": position, "name": quotes.unique_name(original, taken), "file": original, "source": step, "size": len(data), "data": data})
    return chosen


def quote_out(chosen: dict, reading, q, budget: float | None) -> dict:
    unsure = [f'Check this line on the quotation itself, the picture was hard to read there: "{line}"' for line in reading.unsure]
    return {"position": chosen["position"], "name": chosen["name"], "file": chosen["file"], "source": chosen["source"],
            "vendor": q.vendor, "method": reading.method, "confidence": reading.confidence, "seconds": reading.seconds,
            "headline": q.stated_total or q.headline_total, "hidden": q.hidden_cost, "total": q.total_cost(),
            "within_budget": (q.total_cost() <= budget) if budget else None,
            "hidden_fees": [{"category": f.category, "amount": f.amount} for f in q.hidden_fees],
            "fees": [{"category": f.category, "amount": f.amount, "recurring": f.recurring, "billing": f.billing, "hidden": f.hidden, "why": f.why} for f in q.fees],
            "items": [{"description": i.description, "qty": i.qty, "list_price": i.list_price, "net": i.net_amount} for i in q.items],
            "discount": q.discount_percent, "advance": q.advance_percent, "payment_days": q.payment_days,
            "tax_percent": q.tax_percent, "tax_included": q.tax_included, "years": q.years,  # so the page can say a hidden total carries GST
            "warnings": list(q.warnings) + unsure, "lines": list(reading.lines)}


@app.post("/api/quotes/read")
async def read_quotes(user: dict = Depends(current_user), files: list[UploadFile] = File(default=[]), samples: str = Form(""),
                      order: str = Form(""), budget: float = Form(0.0)) -> dict:
    """Read exactly the quotations the person chose, each once and in the order chosen; every result carries its place in that
    order and its file's name, so it can be matched to the document it came from."""
    need(user, PURCHASING_ROLES, "read vendor quotations")
    chosen = await chosen_quotes(files, samples, order)
    out, read, errors = [], {}, []
    for c in chosen:
        try:
            reading = ocr.read_lines(c["data"], name=c["file"])
            q = quotes.read_quote(reading.lines)
        except Exception as err:
            errors.append(f"{c['name']}: {err}")
            continue
        read[c["name"]] = q
        out.append(quote_out(c, reading, q, budget or None))
    rows = quotes.compare(read, budget or None) if len(read) > 1 else []
    place = {c["name"]: c["position"] for c in chosen}
    for row in rows:
        row["position"] = place[row["quote"]]
    return clean({"chosen": [{k: c[k] for k in ("position", "name", "file", "source", "size")} for c in chosen], "quotes": out, "compare": rows,
                  "misleading": quotes.headline_misleads(rows) if rows else False, "errors": errors})


@app.get("/api/quotes/samples/{name}")
def sample_quote_file(name: str, user: dict = Depends(current_user)) -> FileResponse:
    """A sample quotation itself, so the person can open the very document that was read."""
    need(user, PURCHASING_ROLES, "read vendor quotations")
    if name not in sample_quotes():
        raise HTTPException(404, "There is no sample quotation by that name.")
    path = SAMPLES / "quotes" / name
    return FileResponse(path, media_type=QUOTE_SAMPLE_TYPES[path.suffix], filename=name, content_disposition_type="inline")


@app.post("/api/contracts/check")
async def check_contract(user: dict = Depends(current_user), text: str = Form(""), sample: str = Form(""), use_model: bool = Form(False),
                         file: UploadFile | None = File(default=None)) -> dict:
    if sample:
        p = SAMPLES / "contracts" / Path(sample).name
        text = p.read_text(encoding="utf8") if p.exists() else ""
    elif file is not None:
        text = "\n".join(ocr.read_lines(await file.read(), name=file.filename).lines)
    if not text.strip():
        raise HTTPException(400, "Add the contract first.")
    report = contracts.check_contract(text, llm=llm.json_caller() if use_model else None)
    side = user["side"]
    mine = report.for_side(side)
    return clean({"text": text, "numbered": any(c.number for c in report.clauses), "notes": list(report.notes),
                  "findings": [{"severity": f.severity, "risk": f.risk, "title": f.title, "clause": None if f.missing else f.clause,
                                "heading": f.heading, "missing": f.missing, "exposes": f.exposes, "source": f.source, "excerpt": f.excerpt,
                                "why": f.why, "rule": f.rule, "fix": f.fix, "mine": f in mine} for f in report.findings]})


def no_model(prompt: str, system: str) -> dict:
    raise RuntimeError("rule-only agents: no language model")


@app.post("/api/vendors/compare")
def compare_vendors(user: dict = Depends(current_user), customer_id: int = Body(...), product_id: int = Body(...), qty: int = Body(...),
                    budget: float = Body(...), vendors: list[str] = Body(...), rounds: int = Body(5), rules_only: bool = Body(True)) -> dict:
    need(user, PURCHASING_ROLES, "compare vendors")
    customer_id = own_company(customer_id, user)
    con = db.connect(db_path())
    try:
        c = con.execute("SELECT name, risk_level FROM customers WHERE customer_id = ?", (customer_id,)).fetchone()
        p = con.execute("SELECT name, list_price, unit_cost FROM products WHERE product_id = ?", (product_id,)).fetchone()
        table = pd.read_sql_query("SELECT * FROM vendors", con)  # the buying company's vendor list (Admin page)
    finally:
        con.close()
    if c is None or p is None or len(vendors) < 2:
        raise HTTPException(400, "Pick a company, a product and at least two vendors.")
    multi = make_multi_scenario(c["name"], c["risk_level"], p["name"], int(qty), float(p["list_price"]), float(p["unit_cost"]), float(budget),
                                table[table["name"].isin(vendors)])
    eng = engine(db_path())
    seller_llm, buyer_llm = (no_model, no_model) if rules_only else (eng.seller_llm, eng.buyer_llm)
    try:
        mr = negotiate.negotiate_multi(multi, negotiate.make_agents(multi, eng.seller_index, eng.buyer_index, seller_llm, buyer_llm, memory=eng.memory),
                                       max_rounds=int(rounds))
    except llm.QuotaExhausted:
        raise HTTPException(503, "The AI's daily limit is used up. Try the rule-only agents.")
    rows = []
    for o in mr.outcomes:
        off = o.final_offer
        rows.append({"vendor": o.quote.vendor_name, "risk": o.scenario.vendor_risk, "status": o.status, "offer": dataclasses.asdict(off) if off else None,
                     "total": o.total_cost if off else None, "at_list": o.quote.total_at_list, "blocked": o.blocked, "chosen": o is mr.winner,
                     "needs_approval": bool(o is mr.winner and o.approval and o.approval.status == "needs_manager"),
                     "turns": [turn_out(dataclasses.asdict(t) | {"offer": dataclasses.asdict(t.offer) if t.offer else None}, "buyer")
                               for t in (o.result.turns if o.result else [])]})
    return clean({"rows": rows, "explanation": negotiate.explain_choice(mr), "problems": negotiate.audit_multi(mr), "turns": mr.turns})


# ------------------------------------------------------------------------------------------------ the Admin page (each company's own set-up)

def admin_record(user: dict, what: str, **detail) -> None:
    log(user, "admin_change", None, {"what": what, "by": user["name"], **detail})


def _me(con, user: dict) -> auth.User:
    u = auth.get_user(con, user["username"])
    if u is None:
        raise HTTPException(401, "Please log in.")
    return u


@app.get("/api/admin/staff")
def admin_staff(user: dict = Depends(current_user)) -> dict:
    """Everyone in the administrator's own company, and the roles a person there can have."""
    need_admin(user, "see the staff list")
    con = db.connect(db_path())
    try:
        rows = auth.staff(con, *auth.employer(con, _me(con, user)))
        linked = {r[0].lower() for r in con.execute("SELECT DISTINCT u.username FROM telegram_links t JOIN users u ON u.user_id = t.user_id")}
    finally:
        con.close()
    for r in rows:
        r["telegram"] = r["username"].lower() in linked
    return {"staff": rows, "me": user["username"],
            "roles": [{"role": r, "label": auth.ROLE_LABEL[r]} for r in auth.ROLES if auth.ROLE_SIDE[r] == user["side"]]}


@app.post("/api/admin/staff")
def admin_add_staff(user: dict = Depends(current_user), username: str = Body(...), full_name: str = Body(...), role: str = Body(...),
                    password: str = Body(...), is_admin: bool = Body(False)) -> dict:
    need_admin(user, "add staff")
    con = db.connect(db_path())
    try:
        u = auth.add_staff(con, _me(con, user), username, full_name, role, password, is_admin)
    except ValueError as err:
        raise HTTPException(400, str(err))
    finally:
        con.close()
    admin_record(user, "staff added", username=u.username, role=auth.ROLE_LABEL[u.role], admin=u.is_admin)
    return {"ok": True, "username": u.username}


@app.post("/api/admin/staff/{username}")
def admin_change_staff(username: str, user: dict = Depends(current_user), full_name: str | None = Body(None), role: str | None = Body(None),
                       is_admin: bool | None = Body(None), active: bool | None = Body(None)) -> dict:
    need_admin(user, "change staff")
    con = db.connect(db_path())
    try:
        before = auth.get_user(con, username)
        u = auth.update_staff(con, _me(con, user), username, full_name, role, is_admin, active)
    except KeyError as err:
        raise HTTPException(404, str(err).strip("'\""))
    except ValueError as err:
        raise HTTPException(400, str(err))
    finally:
        con.close()
    changes = {k: v for k, v in (("name", u.full_name), ("role", auth.ROLE_LABEL[u.role]), ("admin", u.is_admin), ("active", u.active))
               if v != {"name": before.full_name, "role": auth.ROLE_LABEL[before.role], "admin": before.is_admin, "active": before.active}[k]}
    if changes:
        if u.username.lower() == user["username"].lower():
            for s in SESSIONS.values():  # only one's own name can change here
                if s["user"]["username"].lower() == u.username.lower():
                    s["user"]["name"] = u.full_name
        else:
            end_sessions(u.username)  # their role, rights or account changed: they log in again
        admin_record(user, "staff changed", username=u.username, **changes)
    return {"ok": True}


@app.post("/api/admin/staff/{username}/password")
def admin_reset_password(username: str, user: dict = Depends(current_user), password: str = Body(..., embed=True)) -> dict:
    """A temporary password for someone who forgot theirs; they must choose their own at their next login."""
    need_admin(user, "set a temporary password")
    if username.lower() == user["username"].lower():
        raise HTTPException(400, "Change your own password on the My account page.")
    con = db.connect(db_path())
    try:
        auth.reset_password(con, _me(con, user), username, password)
    except KeyError as err:
        raise HTTPException(404, str(err).strip("'\""))
    except ValueError as err:
        raise HTTPException(400, str(err))
    finally:
        con.close()
    end_sessions(username)
    admin_record(user, "temporary password set", username=username)
    return {"ok": True}


@app.get("/api/admin/settings")
def admin_settings(user: dict = Depends(current_user)) -> dict:
    """The administrator's own company: its details, its rules and its sign-off amounts, with the defaults next to them."""
    need_admin(user, "see the company set-up")
    con = db.connect(db_path())
    try:
        out = company_settings.view(con, user["side"])
        if user["side"] == "buyer":
            out["customers"] = [dict(r) for r in con.execute("SELECT customer_id AS id, name, city FROM customers ORDER BY name COLLATE NOCASE")]
        elif my_seller(user) is not None:
            out["company"] = company_settings.other_seller_view(con, my_seller(user))
        out["kept_by"] = set_up_keeper(con, user)  # the main company on this side, when the rules and lists are kept there
    finally:
        con.close()
    return clean(out)


@app.post("/api/admin/company")
def admin_company(user: dict = Depends(current_user), details: dict | None = Body(None), reset: bool = Body(False)) -> dict:
    need_admin(user, "change the company details")
    if user["side"] == "buyer":
        shared_setup(user, "change the company details")
    con = db.connect(db_path())
    try:
        if my_seller(user) is not None:  # a selling company's letterhead is its own
            company_settings.save_other_seller(con, my_seller(user), None if reset else (details or {}))
            name = company_settings.seller_names(con)[my_seller(user)]
            for s in SESSIONS.values():  # its people's open pages show the new name
                if s["user"]["side"] == "seller" and s["user"].get("seller_id") == my_seller(user):
                    s["user"]["company"] = name
        else:
            company_settings.save_company(con, user["side"], None if reset else (details or {}))
    except ValueError as err:
        raise HTTPException(400, str(err))
    finally:
        con.close()
    admin_record(user, "company details back to the built-in ones" if reset else "company details saved")
    settings_in_force()
    return admin_settings(user)


@app.post("/api/admin/rules")
def admin_rules(user: dict = Depends(current_user), policy: dict | None = Body(None), sign_offs: dict | None = Body(None),
                reset: bool = Body(False)) -> dict:
    """The company's own rules (the AIs and the rule checker follow them from the next move) and its sign-off amounts."""
    need_admin(user, "change the company rules")
    shared_setup(user, "change the company rules")
    if not reset and (policy is None or sign_offs is None):
        raise HTTPException(400, "Send the rules and the sign-off amounts together.")
    con = db.connect(db_path())
    try:
        company_settings.save_rules(con, user["side"], None if reset else policy, None if reset else sign_offs)
    except ValueError as err:
        raise HTTPException(400, str(err))
    finally:
        con.close()
    admin_record(user, "rules back to the handbook's" if reset else "rules saved", **({} if reset else {"policy": policy, "sign_offs": sign_offs}))
    settings_in_force()
    return admin_settings(user)


def set_up_keeper(con, user: dict) -> str | None:
    """The main company on this person's side when it keeps the set-up they share; None when that is their own company."""
    if user["side"] == "seller":
        return None if my_seller(user) is None else company.SELLER["short"]
    main = company_settings.buyer_company_id(con)
    if main is None or my_company(user) == main:
        return None
    name = con.execute("SELECT name FROM customers WHERE customer_id = ?", (main,)).fetchone()
    return name[0] if name else "The main buying company"


def shared_setup(user: dict, what: str) -> None:
    """The five buying companies share one set of buying rules, sign-off amounts, company details and vendors, and the five selling
    companies one set of selling rules, sign-off amounts, products and customers: the main company's administrator on each side keeps
    them, and the others read them."""
    con = db.connect(db_path())
    try:
        keeper = set_up_keeper(con, user)
    finally:
        con.close()
    if keeper is not None:
        log(user, "permission_denied", None, {"tried": what})
        raise HTTPException(403, f"The {'buying' if user['side'] == 'buyer' else 'selling'} companies share this set-up; {keeper}'s administrator keeps it.")


def _own_list(user: dict, kind: str) -> catalog.Catalog:
    try:
        cat = catalog.get(kind)
    except KeyError:
        raise HTTPException(404, "There is no such list.")
    if cat.side != user["side"]:
        need(user, (), f"change the other company's {cat.title.lower()}")
    return cat


@app.get("/api/admin/lists/{kind}")
def admin_list(kind: str, user: dict = Depends(current_user)) -> dict:
    need_admin(user, f"see the {kind} list")
    _own_list(user, kind)
    con = db.connect(db_path())
    try:
        rows = catalog.rows(con, kind)
        buyer_id = company_settings.buyer_company_id(con) if kind == "customers" else None
    finally:
        con.close()
    return clean({**catalog.describe(kind), "rows": rows, "buyer_company": buyer_id})


@app.post("/api/admin/lists/{kind}")
def admin_list_add(kind: str, user: dict = Depends(current_user), values: dict = Body(..., embed=True)) -> dict:
    need_admin(user, f"add to the {kind} list")
    cat = _own_list(user, kind)
    shared_setup(user, f"add to the {kind} list")
    con = db.connect(db_path())
    try:
        row_id = catalog.add(con, kind, values)
    except ValueError as err:
        raise HTTPException(400, str(err))
    finally:
        con.close()
    admin_record(user, f"{cat.title.lower()[:-1]} added", name=str(values.get("name", "")).strip())
    return {"ok": True, "id": row_id}


@app.post("/api/admin/lists/{kind}/rows/{row_id}")
def admin_list_change(kind: str, row_id: int, user: dict = Depends(current_user), values: dict = Body(..., embed=True)) -> dict:
    need_admin(user, f"change the {kind} list")
    cat = _own_list(user, kind)
    shared_setup(user, f"change the {kind} list")
    con = db.connect(db_path())
    try:
        catalog.update(con, kind, row_id, values)
    except KeyError as err:
        raise HTTPException(404, str(err).strip("'\""))
    except ValueError as err:
        raise HTTPException(400, str(err))
    finally:
        con.close()
    admin_record(user, f"{cat.title.lower()[:-1]} changed", name=str(values.get("name", "")).strip())
    return {"ok": True}


@app.delete("/api/admin/lists/{kind}/rows/{row_id}")
def admin_list_delete(kind: str, row_id: int, user: dict = Depends(current_user)) -> dict:
    need_admin(user, f"delete from the {kind} list")
    cat = _own_list(user, kind)
    shared_setup(user, f"delete from the {kind} list")
    con = db.connect(db_path())
    try:
        name = catalog.delete(con, kind, row_id)
    except KeyError as err:
        raise HTTPException(404, str(err).strip("'\""))
    except ValueError as err:
        raise HTTPException(400, str(err))
    finally:
        con.close()
    admin_record(user, f"{cat.title.lower()[:-1]} deleted", name=name)
    return {"ok": True}


@app.post("/api/admin/import/{kind}")
async def admin_list_import(kind: str, user: dict = Depends(current_user), file: UploadFile = File(...), write: bool = Form(False)) -> dict:
    """An Excel or CSV file: first checked and shown (write=false), then saved as a whole (write=true) when no row has a problem."""
    need_admin(user, f"import the {kind} list")
    cat = _own_list(user, kind)
    shared_setup(user, f"import the {kind} list")
    data = await file.read()
    try:
        file_rows = sheets.read_table(data, file.filename or "")
    except sheets.SheetError as err:
        raise HTTPException(400, str(err))
    con = db.connect(db_path())
    try:
        summary = catalog.import_rows(con, kind, file_rows, bool(write))
    finally:
        con.close()
    if summary.get("written"):
        admin_record(user, f"{cat.title.lower()} imported", file=(file.filename or "")[:80], added=summary["added"], changed=summary["changed"])
    return clean(summary)


@app.get("/api/admin/export/{kind}")
def admin_list_export(kind: str, user: dict = Depends(current_user)):
    """The list as an Excel file: edit it in Excel and import it again."""
    need_admin(user, f"export the {kind} list")
    cat = _own_list(user, kind)
    con = db.connect(db_path())
    try:
        header, rows = catalog.export(con, kind)
    finally:
        con.close()
    data = sheets.write_xlsx(cat.title, header, rows, [max(12, min(40, len(h) + 6)) for h in header])
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="dealbridge_{kind}.xlsx"'})


# ------------------------------------------------------------------------------------------------ the classmate survey

def lan_address() -> str | None:
    """This laptop's address on the Wi-Fi, so classmates' phones can open the survey (no packet is sent)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return None


@app.get("/api/survey/questions")
def survey_questions() -> dict:
    """Public: anyone who watched the demo may answer, without logging in. No names are asked."""
    return {"questions": [{"key": k, "text": t} for k, t in survey.QUESTIONS], "most_human": survey.MOST_HUMAN, "who": survey.WHO}


@app.post("/api/survey")
def survey_answer(answers: dict = Body(...), most_human: str = Body(""), who: str = Body(""), comment: str = Body("")) -> dict:
    store(db_path())  # the table exists once the database is set up
    con = db.connect(db_path())
    try:
        response_id = survey.save(con, answers, most_human, who, comment)
    except ValueError as err:
        raise HTTPException(400, str(err))
    finally:
        con.close()
    return {"ok": True, "id": response_id}


@app.get("/api/survey/results")
def survey_results(user: dict = Depends(current_user)) -> dict:
    store(db_path())
    con = db.connect(db_path())
    try:
        r = survey.results(con)
    finally:
        con.close()
    ip = lan_address()
    port = os.getenv("PORT", "8000")
    r["share"] = {"here": "/survey", "wifi": f"http://{ip}:{port}/survey" if ip else None,
                  "open_to_wifi": os.getenv("HOST", "127.0.0.1") == "0.0.0.0"}
    return r


@app.get("/api/survey.csv")
def survey_csv(user: dict = Depends(current_user)):
    store(db_path())
    con = db.connect(db_path())
    try:
        text = survey.to_csv(con)
    finally:
        con.close()
    return Response(text, media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="dealbridge_survey.csv"'})


# ------------------------------------------------------------------------------------------------ the website itself

@app.get("/{path:path}", include_in_schema=False)
def website(path: str):
    """The built React app; any page that is not a file gets index.html, so links into the app work.

    index.html is never cached, so after a rebuild the browser always finds the new file names; the files in assets/ carry a hash
    in their names and may be kept for a year. A missing asset is a plain 404, not the page."""
    if path.startswith("api/"):
        return JSONResponse({"detail": "Not found"}, status_code=404)
    target = (WEB / path).resolve()
    if path and target.is_file() and WEB.resolve() in target.parents:
        return FileResponse(target, headers={"Cache-Control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else None)
    if path.startswith("assets/"):
        return JSONResponse({"detail": "Not found"}, status_code=404)
    index = WEB / "index.html"
    if index.exists():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return JSONResponse({"detail": "The website is not built yet: run 'npm run build' in web/."}, status_code=404)
