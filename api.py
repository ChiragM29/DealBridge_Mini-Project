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
import time
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import Body, Cookie, Depends, FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse

import auditlog
import auth
import authority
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
import strategy
import survey
import whatif
from insights import Insights
from rag import PolicyIndex, make_embedder
from scenarios import make_multi_scenario
from session import APPROVED, Engine, Store, incoming_offer, waiting_for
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
}
AUDIT_TEXT = {"blocked_ai_move": "AI move blocked", "fallback_used": "Safe fallback used", "blocked_human_move": "Typed move refused",
              "permission_denied": "Permission denied", "manager_decision": "Manager decision", "login_failed": "Failed login",
              "signoff_decision": "Sign-off", "fulfilment_step": "Order step", "requisition": "Requisition"}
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


@lru_cache(maxsize=4)
def store(path: str) -> Store:
    con = db.init_db(path)
    if con.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 0:
        db.load_seed(con, "data")
    out = os.path.join(os.path.dirname(os.path.abspath(path)), "demo_users.txt")
    auth.seed_demo_users(con, out)
    auth.add_missing_demo_users(con, out)  # a database made before the eight new roles gets their people too
    con.close()
    return Store(path)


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
                  workflow=os.getenv("DEALBRIDGE_WORKFLOW", "0") == "1", clock=demo_today)


def demo_mode() -> bool:
    """The live demonstration (serve_web.py switches it on): replies are reused for a situation already negotiated, each message
    gets one rewrite at most, and the local model takes over when Groq's daily limit is spent or the internet is gone (see llm.py)."""
    return os.getenv("DEALBRIDGE_DEMO_MODE", "0") == "1"


@lru_cache(maxsize=4)
def insights(path: str) -> Insights:
    return Insights(path)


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

def current_user(dealbridge_session: str | None = Cookie(default=None)) -> dict:
    s = SESSIONS.get(dealbridge_session or "")
    if not s or s["until"] < time.time():
        raise HTTPException(401, "Please log in.")
    return s["user"]


def need(user: dict, roles, what: str = "") -> None:
    if user["role"] not in roles:
        auditlog.record(db_path(), "permission_denied", user["role"], None, {"tried": what})
        raise HTTPException(403, f"A {auth.ROLE_LABEL[user['role']]} may not {what or 'do this'}.")


def user_out(u) -> dict:
    return {"username": u.username, "name": u.full_name, "role": u.role, "label": auth.ROLE_LABEL[u.role], "side": auth.ROLE_SIDE[u.role]}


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
    """Is the server up, and how is it set: the brain, demo logins, demo mode and the language model's state (no keys)."""
    return {"ok": True, "brain": os.getenv("DEALBRIDGE_BRAIN", "human"), "demo": demo_enabled(), "demo_mode": demo_mode(),
            "llm": llm.status()}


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
    finally:
        con.close()
    if u is None:
        auditlog.record(db_path(), "login_failed", username.strip()[:60])
        raise HTTPException(401, "Wrong username or password.")
    return start_session(response, u)


@app.post("/api/demo-login")
def demo_login(response: Response, username: str = Body(..., embed=True)) -> dict:
    """One-click login as a demo user, for the demonstration (all data is made up). Off when DEALBRIDGE_DEMO=0."""
    if not demo_enabled():
        raise HTTPException(403, "Demo logins are switched off.")
    if username not in {u for u, _, _ in auth.DEMO_USERS}:
        raise HTTPException(404, "No such demo user.")
    store(db_path())
    con = db.connect(db_path())
    try:
        u = auth.get_user(con, username)
    finally:
        con.close()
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
    finally:
        con.close()
    vendors = pd.read_csv(HERE / "data" / "vendors.csv")
    return clean({"customers": customers, "products": products,
                  "vendors": [{"name": v["name"], "risk": v["risk_level"]} for _, v in vendors.iterrows()],
                  "samples": {"quotes": sample_quotes(),
                              "contracts": sorted(p.name for p in (SAMPLES / "contracts").glob("*.txt"))},
                  "brain": os.getenv("DEALBRIDGE_BRAIN", "human")})


# ------------------------------------------------------------------------------------------------ deals

def lane(s, side: str, role: str) -> str:
    """Where a deal sits on the pipeline, from this person's point of view."""
    who = waiting_for(s)
    if s.outcome == "open":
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
           "extra_used": s.extra_used, "outcome": v["outcome"], "status": v["status"], "status_text": STATUS_TEXT.get(v["status"], v["status"]),
           "side": side, "modes": v["modes"], "waiting_for": {"kind": who[0], "side": who[1]} if who else None,
           "my_turn": bool(who and who[0] == "human" and who[1] == side and role == NEGOTIATORS[side]),
           "can_take_over": role == NEGOTIATORS[side] and v["outcome"] == "open" and v["modes"][side] == "ai",
           "can_let_ai": role == NEGOTIATORS[side] and v["outcome"] == "open" and v["modes"][side] == "human",
           "turns": [turn_out(t, side) for t in v["turns"]], "events": v["events"], "private": v["private"],
           "final_offer": v["final_offer"], "approval": v["approval"], "decision": v["decision"], "pending": v["pending"],
           "lane": lane(s, side, role), "brain": engine(db_path()).brain}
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
    rows = []
    for deal_id in st_.list_ids():
        s = st_.load(deal_id)
        sc = s.scenario
        last = next((t for t in reversed(s.turns) if t.offer is not None), None)
        who = waiting_for(s)
        rows.append({"id": deal_id, "customer": sc.customer_name, "product": sc.product_name, "qty": sc.qty, "list_value": sc.list_value,
                     "round": s.round, "max_rounds": s.max_rounds, "status": s.status, "status_text": STATUS_TEXT.get(s.status, s.status),
                     "outcome": s.outcome, "lane": lane(s, user["side"], user["role"]), "my_seat": s.modes[user["side"]],
                     "waiting_for": {"kind": who[0], "side": who[1]} if who else None,
                     "last_offer": dataclasses.asdict(last.offer) if last else None, "last_mood": last.mood if last else "",
                     "final_offer": dataclasses.asdict(s.final_offer) if s.final_offer else None})
    return clean(rows[::-1])


@app.post("/api/deals")
def new_deal(user: dict = Depends(current_user), customer_id: int = Body(...), product_id: int = Body(...), qty: int = Body(...),
             budget: float = Body(...), mode: str = Body("ai"), one_time_fees: float = Body(0.0), requisition_id: int | None = Body(None)) -> dict:
    """A purchase request to the seller. From an approved requisition, its company, item, quantity and budget are used."""
    need(user, ("procurement_officer",), "send a purchase request")
    req = None
    if requisition_id:
        con = db.connect(db_path())
        try:
            r = requisitions.get(con, int(requisition_id))
        except KeyError as err:
            raise HTTPException(404, str(err).strip("'\""))
        finally:
            con.close()
        if r["status"] != "approved":
            raise HTTPException(400, f"Requisition {r['number']} is {r['status']}; only an approved one can become a purchase request.")
        customer_id, product_id, qty, budget = r["customer_id"], r["product_id"], r["qty"], r["budget"]
        req = {"id": r["requisition_id"], "number": r["number"]}
    try:
        deal_id = engine(db_path()).new_deal(customer_id, product_id, int(qty), float(budget), buyer_mode="human" if mode == "human" else "ai",
                                             created_by=user["username"], one_time_fees=float(one_time_fees), requisition=req)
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
def deal(deal_id: int, lang: str = "en", user: dict = Depends(current_user)) -> dict:
    return deal_out(load_deal(deal_id), user, lang)


@app.post("/api/deals/{deal_id}/advance")
def advance(deal_id: int, user: dict = Depends(current_user)) -> dict:
    """Play the next AI turn, if it is an AI's turn. The website calls this in a loop, with a typing animation in between."""
    try:
        turn = engine(db_path()).advance_ai(deal_id)
    except llm.QuotaExhausted:
        raise HTTPException(503, "The AI's daily limit is used up. Take over to continue yourself, or try again later.")
    return {"moved": turn is not None, "deal": deal_out(load_deal(deal_id), user)}


@app.post("/api/deals/{deal_id}/move")
def move(deal_id: int, user: dict = Depends(current_user), action: str = Body("offer"), discount_percent: float = Body(0.0),
         advance_percent: float = Body(0.0), payment_days: int = Body(30), freebies_cost: float = Body(0.0), message: str = Body("")) -> dict:
    try:
        r = engine(db_path()).submit_human(deal_id, user["role"], {"action": action, "discount_percent": discount_percent, "advance_percent": advance_percent,
                                                                   "payment_days": payment_days, "freebies_cost": freebies_cost, "message": message})
    except PermissionError as err:
        raise HTTPException(403, str(err))
    return clean({"ok": r.ok, "problems": [getattr(p, "message", p) for p in r.problems],
                  "suggestion": dataclasses.asdict(r.suggestion) if r.suggestion else None, "deal": deal_out(load_deal(deal_id), user)})


@app.post("/api/deals/{deal_id}/seat")
def seat(deal_id: int, user: dict = Depends(current_user), mode: str = Body(..., embed=True)) -> dict:
    try:
        engine(db_path()).set_mode(deal_id, user["role"], mode)
    except (PermissionError, ValueError) as err:
        raise HTTPException(403, str(err))
    return deal_out(load_deal(deal_id), user)


@app.post("/api/deals/{deal_id}/decide")
def decide(deal_id: int, user: dict = Depends(current_user), approve: bool = Body(..., embed=True)) -> dict:
    try:
        ok = engine(db_path()).manager_decide(deal_id, user["role"], approve)
    except PermissionError as err:
        raise HTTPException(403, str(err))
    return {"ok": ok, "deal": deal_out(load_deal(deal_id), user)}


@app.post("/api/deals/{deal_id}/signoff")
def signoff(deal_id: int, user: dict = Depends(current_user), approve: bool = Body(...), note: str = Body("")) -> dict:
    """The next person in this company's sign-off chain approves or refuses the agreed deal (authority.py)."""
    try:
        ok = engine(db_path()).signoff(deal_id, user["role"], approve, by=user["name"], note=note)
    except PermissionError as err:
        raise HTTPException(403, str(err))
    return {"ok": ok, "deal": deal_out(load_deal(deal_id), user)}


@app.post("/api/deals/{deal_id}/fulfil")
def fulfil(deal_id: int, user: dict = Depends(current_user), step: str = Body(...), note: str = Body("")) -> dict:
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
def purchase_order_pdf(deal_id: int, user: dict = Depends(current_user)):
    s = load_deal(deal_id)
    po = s.fulfilment.get("purchase_order")
    if s.final_offer is None or not po:
        raise HTTPException(400, "There is no purchase order yet: it is issued once both companies have signed off.")
    return Response(pdfs.purchase_order_pdf(deal_id, s.final_offer, s.scenario, po["number"], date.fromisoformat(po["at"]),
                                            _buyer_city(deal_id), (s.requisition or {}).get("number", "")),
                    media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="purchase_order_{deal_id}.pdf"'})


@app.get("/api/deals/{deal_id}/invoice.pdf")
def invoice_pdf(deal_id: int, user: dict = Depends(current_user)):
    s = load_deal(deal_id)
    inv, po = s.fulfilment.get("invoice"), s.fulfilment.get("purchase_order")
    if s.final_offer is None or not inv:
        raise HTTPException(400, "There is no tax invoice yet: Accounts Receivable issues it after the sales order.")
    return Response(pdfs.tax_invoice_pdf(deal_id, s.final_offer, s.scenario, inv["number"], date.fromisoformat(inv["at"]),
                                         _buyer_city(deal_id), po["number"] if po else ""),
                    media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="tax_invoice_{deal_id}.pdf"'})


@app.get("/api/deals/{deal_id}/quotation.pdf")
def quotation_pdf(deal_id: int, user: dict = Depends(current_user)):
    s = load_deal(deal_id)
    if s.final_offer is None:
        raise HTTPException(400, "There is no agreed offer yet.")
    return Response(pdfs.quotation_pdf(deal_id, s.final_offer, s.scenario), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="quotation_Q{deal_id}.pdf"'})


@app.get("/api/deals/{deal_id}/summary.pdf")
def summary_pdf(deal_id: int, user: dict = Depends(current_user)):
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
                  extras: float | None = None, user: dict = Depends(current_user)) -> dict:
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
    ins = insights(db_path())
    customer_id, size = ins.deal_customer(deal_id)
    eng = engine(db_path())
    mem = eng.memory
    cid = mem.partner_id("customer", sc.customer_name)
    profile = mem.profile("customer", cid) if cid is not None else None
    con = db.connect(db_path())
    try:
        row = con.execute("SELECT customer_id, product_id FROM deals WHERE deal_id = ?", (deal_id,)).fetchone()
        card = customer_card.card(con, row["customer_id"], row["product_id"]) if row else None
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
    out = []
    for deal_id in st_.list_ids():
        s = st_.load(deal_id)
        v = Engine.view_for(s, user["side"])
        if v["pending"] or (s.outcome == "accepted" and s.decisions.get(user["side"], False) is None):
            out.append(deal_out(s, user, lang))
    return out


@app.get("/api/tasks")
def tasks(user: dict = Depends(current_user)) -> list:
    """What this person has to do now: a manager's decision, a sign-off, an order step, or a requisition to approve or order."""
    role, side = user["role"], user["side"]
    out = []
    st_ = store(db_path())
    for deal_id in st_.list_ids():
        s = st_.load(deal_id)
        sc = s.scenario
        title = f"Deal {deal_id}: {sc.qty} x {sc.product_name}, {sc.customer_name}"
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
                head = f"{r['number']}: {r['qty']} x {r['product']} for {r['department']}"
                if r["status"] == "waiting" and r["waiting_for"] == role:
                    out.append({"kind": "requisition", "requisition_id": r["requisition_id"], "title": head, "what": "Approve the requisition",
                                "detail": r["justification"]})
                elif r["status"] == "approved" and role == "procurement_officer":
                    out.append({"kind": "order", "requisition_id": r["requisition_id"], "title": head, "what": "Send the purchase request"})
        finally:
            con.close()
    return clean(out)


@app.get("/api/requisitions")
def requisitions_list(user: dict = Depends(current_user)) -> list:
    need(user, BUYER_ROLES, "see the purchase requisitions")
    con = db.connect(db_path())
    try:
        rows = requisitions.list_all(con)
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
    con = db.connect(db_path())
    try:
        rid = requisitions.create(con, user["username"], department, int(customer_id), int(product_id), int(qty), float(budget),
                                  justification, need_by, reminders.today(con))
        number = requisitions.get(con, rid)["number"]
    except ValueError as err:
        raise HTTPException(400, str(err))
    finally:
        con.close()
    auditlog.record(db_path(), "requisition", user["role"], None, {"requisition": number, "action": "raised", "budget": float(budget)})
    return {"id": rid, "number": number}


@app.post("/api/requisitions/{requisition_id}/decide")
def requisition_decide(requisition_id: int, user: dict = Depends(current_user), approve: bool = Body(...), note: str = Body("")) -> dict:
    need(user, ("purchase_manager", "finance_head"), "approve purchase requisitions")
    con = db.connect(db_path())
    try:
        r = requisitions.decide(con, requisition_id, user["role"], approve, user["name"], note, reminders.today(con))
    except KeyError as err:
        raise HTTPException(404, str(err).strip("'\""))
    except PermissionError as err:
        raise HTTPException(403, str(err))
    except ValueError as err:
        raise HTTPException(400, str(err))
    finally:
        con.close()
    auditlog.record(db_path(), "requisition", user["role"], None, {"requisition": r["number"], "action": "approved" if approve else "rejected"})
    return clean(r)


@app.get("/api/dashboard")
def dashboard_view(user: dict = Depends(current_user)) -> dict:
    need(user, DASHBOARD_ROLES, "see the sales dashboard")
    con = db.connect(db_path())
    try:
        k, monthly, pending = dashboard.kpis(con), dashboard.monthly_outcomes(con), dashboard.pending_payments(con)
    finally:
        con.close()
    ins = insights(db_path())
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
                  "unusual": odd.to_dict("records") if odd is not None and not odd.empty else []})


@app.get("/api/audit")
def audit(user: dict = Depends(current_user), event: str | None = None) -> dict:
    need(user, AUDIT_ROLES, "read the audit log")
    return clean({"labels": AUDIT_TEXT, "counts": auditlog.counts(db_path()), "rows": auditlog.recent(db_path(), 200, event)})


# ------------------------------------------------------------------------------------------------ the morning digest

@app.get("/api/digest")
def digest_view(user: dict = Depends(current_user)) -> dict:
    con = db.connect(db_path())
    try:
        reminders.sync(con)
        offset, as_of = reminders.clock_offset(con), reminders.today(con)
        u = auth.get_user(con, user["username"])
        chats = con.execute("SELECT COUNT(*) FROM telegram_links WHERE user_id = ?", (u.user_id,)).fetchone()[0]
        waiting = reminders.pending(con, as_of) if user["side"] == "seller" else None
    finally:
        con.close()
    d = digest.build(db_path(), user["role"], as_of)
    return clean({"as_of": as_of, "offset": offset, "digest": d, "text": digest.to_text(d, user["name"]), "telegram_linked": bool(chats),
                  "telegram_bot": bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip()),  # the bot (bot.py) runs where its token is
                  "waiting_payments": waiting.to_dict("records") if waiting is not None and not waiting.empty else []})


@app.post("/api/digest/clock")
def move_clock(user: dict = Depends(current_user), days: int = Body(..., embed=True)) -> dict:
    need(user, SELLER_ROLES, "move the demo clock")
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
    con = db.connect(db_path())
    try:
        c = con.execute("SELECT name, risk_level FROM customers WHERE customer_id = ?", (customer_id,)).fetchone()
        p = con.execute("SELECT name, list_price, unit_cost FROM products WHERE product_id = ?", (product_id,)).fetchone()
    finally:
        con.close()
    if c is None or p is None or len(vendors) < 2:
        raise HTTPException(400, "Pick a company, a product and at least two vendors.")
    table = pd.read_csv(HERE / "data" / "vendors.csv")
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
