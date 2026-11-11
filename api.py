"""The DealBridge web API: the tested engine behind the new website (the React app in web/).

    python -m uvicorn api:app --port 8000          then open http://localhost:8000 (the built website is served from web/dist)

Every screen of the website calls these endpoints. They use the same code as app.py: the negotiation engine (session.Engine), the
rule checker, the models, the quote and contract readers and the documents. The same role rules apply (auth.ROLE_PAGES), and each
side only ever receives its own private figures (Engine.view_for). A login is kept as a random token in an HttpOnly cookie.
"""
import dataclasses
import math
import os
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
import scoring
import strategy
import survey
import whatif
from insights import Insights
from rag import PolicyIndex, make_embedder
from scenarios import make_multi_scenario
from session import Engine, Store, incoming_offer, waiting_for
from tools import Offer

HERE = Path(__file__).parent
WEB = HERE / "web" / "dist"
SAMPLES = HERE / "data" / "samples"
COOKIE = "dealbridge_session"
SESSION_HOURS = 12
STATUS_TEXT = {
    "open": "In progress", "accepted": "Agreed", "walked_away": "A side walked away", "max_rounds": "No deal (round limit)",
    "stalled": "No deal (neither side moved)", "approved_automatically": "Agreed and approved automatically",
    "approved_by_manager": "Agreed and approved by a manager", "waiting_for_manager": "Agreed, waiting for a manager",
    "rejected_by_manager": "Agreed, but rejected by a manager",
}
AUDIT_TEXT = {"blocked_ai_move": "AI move blocked", "fallback_used": "Safe fallback used", "blocked_human_move": "Typed move refused",
              "permission_denied": "Permission denied", "manager_decision": "Manager decision", "login_failed": "Failed login"}
SELLER_ROLES, BUYER_ROLES = ("salesperson", "sales_manager"), ("procurement_officer", "finance_head")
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
    auth.seed_demo_users(con, os.path.join(os.path.dirname(os.path.abspath(path)), "demo_users.txt"))
    con.close()
    return Store(path)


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
                  max_retries=1 if demo_mode() else 2)  # the demo: one rewrite per refused message, then the safe fallback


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
                  "samples": {"quotes": sorted(p.name for p in (SAMPLES / "quotes").glob("*") if p.suffix in (".pdf", ".jpg")),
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
    if s.status == "waiting_for_manager":
        return "approval"
    if s.outcome == "accepted" and s.status in ("approved_automatically", "approved_by_manager"):
        return "won"
    return "closed"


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
    if v["outcome"] == "open":
        out["phase"] = "negotiate"
    elif v["status"] == "waiting_for_manager":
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
             budget: float = Body(...), mode: str = Body("ai"), one_time_fees: float = Body(0.0)) -> dict:
    need(user, ("procurement_officer",), "send a purchase request")
    try:
        deal_id = engine(db_path()).new_deal(customer_id, product_id, int(qty), float(budget), buyer_mode="human" if mode == "human" else "ai",
                                             created_by=user["username"], one_time_fees=float(one_time_fees))
    except ValueError as err:
        raise HTTPException(400, str(err))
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


@app.get("/api/dashboard")
def dashboard_view(user: dict = Depends(current_user)) -> dict:
    need(user, ("sales_manager",), "see the sales dashboard")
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
    need(user, ("sales_manager", "finance_head"), "read the audit log")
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
    need(user, SELLER_ROLES, "record a payment")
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

def quote_out(name: str, reading, q, budget: float | None) -> dict:
    return {"name": name, "vendor": q.vendor, "method": reading.method, "confidence": reading.confidence, "seconds": reading.seconds,
            "headline": q.stated_total or q.headline_total, "hidden": q.hidden_cost, "total": q.total_cost(),
            "within_budget": (q.total_cost() <= budget) if budget else None,
            "hidden_fees": [{"category": f.category, "amount": f.amount} for f in q.hidden_fees],
            "fees": [{"category": f.category, "amount": f.amount, "recurring": f.recurring, "hidden": f.hidden, "why": f.why} for f in q.fees],
            "items": [{"description": i.description, "qty": i.qty, "list_price": i.list_price, "net": i.net_amount} for i in q.items],
            "discount": q.discount_percent, "advance": q.advance_percent, "payment_days": q.payment_days, "warnings": list(q.warnings),
            "lines": list(reading.lines)}


@app.post("/api/quotes/read")
async def read_quotes(user: dict = Depends(current_user), files: list[UploadFile] = File(default=[]), samples: str = Form(""),
                      budget: float = Form(0.0)) -> dict:
    need(user, BUYER_ROLES, "read vendor quotations")
    data = {f.filename: await f.read() for f in files}
    for name in [n for n in samples.split(",") if n]:
        p = SAMPLES / "quotes" / Path(name).name
        if p.exists():
            data[p.name] = p.read_bytes()
    read, errors = {}, []
    for name, raw in data.items():
        try:
            reading = ocr.read_lines(raw, name=name)
            read[name] = (reading, quotes.read_quote(reading.lines))
        except Exception as err:
            errors.append(f"{name}: {err}")
    rows = quotes.compare({n: q for n, (_, q) in read.items()}, budget or None) if len(read) > 1 else []
    return clean({"quotes": [quote_out(n, r, q, budget or None) for n, (r, q) in read.items()], "compare": rows,
                  "misleading": quotes.headline_misleads(rows) if rows else False, "errors": errors})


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
    need(user, BUYER_ROLES, "compare vendors")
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
