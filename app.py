"""DealBridge web app.

Run on one computer:        streamlit run app.py
Let other computers join:   streamlit run app.py --server.address 0.0.0.0
    then open  http://<this computer's IP address>:8501  from the other computer (same Wi-Fi).

Four roles, each with its own pages (see auth.py):
  Procurement Officer -> My purchases      Salesperson   -> Seller desk (with the what-if calculator)
  Finance Head, Sales Manager -> Approvals          Everyone -> Negotiation room and Contract check
  Sales Manager also -> Dashboard (the seller's own deal history, which includes margins)
  Procurement Officer and Finance Head also -> Quote reader (vendor quotations and their hidden fees) and Vendor comparison
  (the Buyer AI negotiates with several vendors at once and the cheapest total cost wins)
"""
import os
from dataclasses import asdict
from datetime import date
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import auditlog
import auth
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
import rules
import scoring
import strategy
import whatif
from insights import Insights
from rag import PolicyIndex, make_embedder
from scenarios import make_multi_scenario
from session import Engine, Store, _turn_to_dict, incoming_offer, waiting_for
from tools import Offer

DB_PATH = os.getenv("DEALBRIDGE_DB", "dealbridge.db")
POLL_SECONDS = 3
COLOR_TEXT = {"green": "GREEN: safe", "yellow": "YELLOW: borderline", "red": "RED: risky"}
STATUS_TEXT = {
    "open": "In progress", "accepted": "Agreed", "walked_away": "A side walked away", "max_rounds": "No deal (round limit)",
    "stalled": "No deal (neither side moved)", "approved_automatically": "Agreed and approved automatically",
    "approved_by_manager": "Agreed and approved by a manager", "waiting_for_manager": "Agreed, waiting for a manager",
    "rejected_by_manager": "Agreed, but rejected by a manager",
}

st.set_page_config(page_title="DealBridge", layout="wide")


# ------------------------------------------------------------------- shared setup

@st.cache_resource
def get_store(db_path: str) -> Store:
    con = db.init_db(db_path)
    if con.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 0:
        db.load_seed(con, "data")
    auth.seed_demo_users(con, os.path.join(os.path.dirname(os.path.abspath(db_path)), "demo_users.txt"))
    con.close()
    return Store(db_path)


@st.cache_resource
def get_engine(db_path: str, provider: str, embeddings: str) -> Engine:
    embedder = make_embedder(embeddings)
    brain = os.getenv("DEALBRIDGE_BRAIN", "human")
    talk = humanlike.SPEECH_TEMPERATURE if brain == "human" else 0.0  # the human-like negotiators' wording varies; their numbers come from code
    return Engine(get_store(db_path), PolicyIndex("seller", embedder=embedder), PolicyIndex("buyer", embedder=embedder),
                  seller_llm=llm.json_caller(os.getenv("GROQ_MODEL_SELLER") or None, temperature=talk),
                  buyer_llm=llm.json_caller(os.getenv("GROQ_MODEL_BUYER") or None, temperature=talk),
                  explain_llm=llm.text_caller(os.getenv("GROQ_MODEL_EXPLAIN") or None),
                  use_llm_explanations=os.getenv("DEALBRIDGE_LLM_EXPLANATIONS", "1") == "1",
                  memory=memory.NegotiationMemory(memory.load_history("data")),
                  brain=brain)


def db_signature(db_path: str) -> tuple:
    """A few numbers that change whenever the deals change, so cached forecasts are recomputed when they should be."""
    con = db.connect(db_path)
    try:
        return tuple(con.execute(
            "SELECT COUNT(*), COALESCE(MAX(deal_id), 0), COALESCE(SUM(status = 'won'), 0), "
            "COALESCE(SUM(status = 'won' AND days_late IS NULL), 0), COALESCE(SUM(discount_percent), 0) FROM deals").fetchone())
    finally:
        con.close()


@st.cache_data(show_spinner="Working out the forecast...")
def cached_forecast(db_path: str, as_of: str, signature: tuple) -> dict:
    return get_insights(db_path).cash_forecast(date.fromisoformat(as_of))


@st.cache_data(show_spinner=False)
def cached_unusual(db_path: str, signature: tuple):
    return get_insights(db_path).unusual_deals(10)


@st.cache_resource
def get_insights(db_path: str) -> Insights:
    """The models, trained once from the seller's own history. Only seller-side pages may show what they say."""
    return Insights(db_path)


@st.cache_resource
def settings_state(db_path: str) -> dict:
    """Which version of the company's saved set-up this process has put in force (None: not yet)."""
    return {"version": None}


def settings_in_force(db_path: str) -> None:
    """Put the rules, sign-off amounts and letterhead saved on the website's Admin page (company_settings.py) in force, as the
    website does (api.py): one small read per page view, and the models are trained again after the set-up changed."""
    con = db.connect(db_path)
    try:
        version = company_settings.version(con)
        state = settings_state(db_path)
        if state["version"] != version:
            if state["version"] is not None:
                get_insights.clear()
            company_settings.apply(con)
            state["version"] = version
    finally:
        con.close()


def engine() -> Engine:
    return get_engine(DB_PATH, os.getenv("LLM_PROVIDER", "groq"), os.getenv("RAG_EMBEDDINGS", "auto"))


def terms(o: dict | None) -> str:
    if not o:
        return ""
    return (f"{o['discount_percent']:g}% discount | {o['advance_percent']:g}% advance | {o['payment_days']} days | "
            f"free extras Rs {o['freebies_cost']:,.0f}")


def health_box(color: str, reasons) -> None:
    box = {"green": st.success, "yellow": st.warning, "red": st.error}[color]
    box(f"{COLOR_TEXT[color]}. " + " ".join(reasons))


def deals_table(store: Store, side: str) -> pd.DataFrame:
    rows = []
    for deal_id in store.list_ids(main_seller_only=side == "seller"):
        s = store.load(deal_id)
        who = waiting_for(s)
        rows.append({"Deal": deal_id, "Customer": s.scenario.customer_name, "Product": s.scenario.product_name,
                     "Qty": s.scenario.qty, "Round": f"{s.round}/{s.max_rounds}", "Status": STATUS_TEXT.get(s.status, s.status),
                     "Waiting for": f"{who[0]} ({who[1]})" if who else "-", "My seat": s.modes[side]})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------------- login

def login_screen() -> None:
    st.title("DealBridge")
    st.caption("AI that checks profit and risk before a business deal is signed.")
    with st.form("login"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        go = st.form_submit_button("Log in")
    st.caption("Demo logins are saved in demo_users.txt next to the database, on the computer running this app.")
    if go:
        con = db.connect(DB_PATH)
        try:
            user = auth.authenticate(con, username, password, auth.THROTTLE)
            first = auth.get_user(con, "buyer")  # on a new database no buying company is chosen yet: the main one is this login's
            main = auth.main_buyer(con) or (first.company_id if first else None)
            other = user is not None and (user.seller_id is not None or user.company_id not in (None, main))
        except auth.TooManyAttempts as err:
            st.error(str(err))
            return
        finally:
            con.close()
        if user is None:
            auditlog.record(DB_PATH, "login_failed", username.strip()[:60])
            st.error("Wrong username or password.")
            return
        if other:  # this older app knows only the two main companies
            st.error("This login works on the DealBridge website, not in this older app.")
            return
        st.session_state["user"] = {"username": user.username, "name": user.full_name, "role": user.role}
        st.rerun()


# --------------------------------------------------------------------- my purchases

def page_my_purchases(user: dict) -> None:
    store, eng = get_store(DB_PATH), engine()
    st.header("My purchases")
    con = db.connect(DB_PATH)
    customers = [dict(r) for r in con.execute("SELECT customer_id, name FROM customers ORDER BY name")]
    products = [dict(r) for r in con.execute("SELECT product_id, name, list_price FROM products ORDER BY name")]
    con.close()
    with st.form("new_request"):
        st.subheader("New purchase request")
        company = st.selectbox("Buying company", customers, format_func=lambda r: r["name"])
        product = st.selectbox("Product", products, format_func=lambda r: f"{r['name']} (list Rs {r['list_price']:,.0f})")
        qty = st.number_input("Quantity", min_value=1, value=10, step=1)
        budget = st.number_input("Your budget in rupees (private: the seller never sees it)", min_value=1000, value=500000, step=10000)
        seat = st.radio("Who negotiates for you?", ["My AI negotiates", "I negotiate myself"], horizontal=True)
        attached = st.file_uploader("The vendor's quotation (optional: its one-time fees are counted against your budget)", type=QUOTE_TYPES, key="request_quote")
        send = st.form_submit_button("Send request")
    if send:
        fees, note = 0.0, ""
        if attached is not None:
            try:
                _, quote = read_quotation(attached.name, attached.getvalue())
                fees = sum(f.amount for f in quote.fees if f.amount is not None and not f.recurring)
                hidden = sum(f.amount for f in quote.hidden_fees if f.amount is not None and not f.recurring)
                note = f" The quotation's one-time fees, {rupees(fees)} ({rupees(hidden)} of them hidden), count against your budget (B1)."
            except Exception as err:
                st.warning(f"The quotation could not be read ({err}), so no fees were added.")
        deal_id = eng.new_deal(company["customer_id"], product["product_id"], int(qty), float(budget),
                               buyer_mode="human" if seat.startswith("I") else "ai", created_by=user["username"], one_time_fees=fees)
        st.session_state["open_deal"] = deal_id
        st.success(f"Request {deal_id} sent. Open the Negotiation room to follow it." + note)
    st.subheader("All requests")
    table = deals_table(store, "buyer")
    if len(table):
        st.dataframe(table, hide_index=True, width="stretch")
    else:
        st.info("No requests yet.")


# ---------------------------------------------------------------------- seller desk

def page_seller_desk(user: dict) -> None:
    store, eng = get_store(DB_PATH), engine()
    st.header("Seller desk")
    table = deals_table(store, "seller")
    if not len(table):
        st.info("No requests yet. They appear here when a buyer sends one.")
        return
    st.dataframe(table, hide_index=True, width="stretch")
    deal_id = st.selectbox("Deal", table["Deal"].tolist(), key="desk_deal")
    s = store.load(deal_id)
    sc = s.scenario
    st.subheader("What-if calculator (your private figures)")
    st.caption(f"{sc.qty} x {sc.product_name} for {sc.customer_name} (customer risk: {sc.customer_risk}). "
               f"List price Rs {sc.list_price:,.0f}; your unit cost Rs {sc.unit_cost:,.0f}. Never shown to the buyer.")
    incoming = incoming_offer(s, "seller")
    base = incoming or None
    c1, c2, c3, c4 = st.columns(4)
    discount = c1.slider("Discount %", 0.0, 25.0, float(base.discount_percent) if base else 5.0, 0.5, key=f"d{deal_id}")
    advance = c2.slider("Advance %", 0, 100, int(base.advance_percent) if base else 15, 5, key=f"a{deal_id}")
    days = c3.slider("Payment days", 0, 120, int(base.payment_days) if base else 45, 5, key=f"p{deal_id}")
    extras = c4.number_input("Free extras (Rs)", 0, 1_000_000, int(base.freebies_cost) if base else 0, 500, key=f"f{deal_id}")
    w = whatif.seller_what_if(sc, discount, advance, days, extras)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Profit margin", f"{w.margin_percent:.1f}%")
    m2.metric("Profit", f"Rs {w.profit:,.0f}")
    m3.metric("Cost of waiting for payment", f"Rs {w.waiting_cost:,.0f}")
    m4.metric("Still unpaid after advance", f"Rs {w.unpaid:,.0f}")
    health_box(w.health.color, w.health.reasons)
    if w.closest and w.closest != w.offer:
        o = w.closest
        st.info(f"Closest allowed offer: {o.discount_percent:g}% discount, {o.advance_percent:g}% advance, "
                f"{o.payment_days} days, free extras Rs {o.freebies_cost:,.0f} (margin {w.closest_margin:.1f}%).")
    model_advice(deal_id, sc, w.offer, (f"d{deal_id}", f"a{deal_id}", f"p{deal_id}"), allowed=w.health.color != "red")
    memory_card(sc)
    customer_card_view(sc, deal_id)
    curve = pd.DataFrame(whatif.margin_curve(sc, advance, days, extras)).set_index("discount")
    curve["10% minimum"] = 10.0
    st.line_chart(curve[["margin", "10% minimum"]], y_label="margin %", x_label="discount %")
    st.divider()
    seat_controls(eng, s, user)


LANG_NAMES = {"English": "en", "Hindi": "hi", "Kannada": "kn"}


def words_in(s, side: str, v: dict, offer: dict | None, text: str | None) -> str | None:
    """The explanation in the language chosen in the sidebar. English is the stored text; Hindi and Kannada are made from the same facts."""
    lang = LANG_NAMES.get(st.session_state.get("lang", "English"), "en")
    if lang == "en" or not text or not offer:
        return text
    ap = scoring.approval(side, Offer(**offer), s.scenario)
    return explain.explain_in(lang, side, Offer(**offer), s.scenario, ap, llm=engine().explain_llm, use_llm=engine().use_llm_explanations)


def fairness_note(s, offer: dict) -> None:
    """A coarse band for where the agreed price sits in the room both policies allow; never the share or the edges of the room (private limits)."""
    f = scoring.fairness(Offer(**offer), s.scenario)
    if f is not None:
        st.caption(f"Fairness: the agreed price {f['band']} (fairness score {f['score']:.2f} of 1).")


def deal_pdfs(s, side: str, offer: dict, v: dict) -> None:
    """Download buttons: the quotation for both sides, the seller's confidential deal summary for the seller side only."""
    o = Offer(**offer)
    c1, c2 = st.columns(2)
    c1.download_button("Download the quotation (PDF)", pdfs.quotation_pdf(s.deal_id, o, s.scenario), file_name=f"quotation_Q{s.deal_id}.pdf",
                       mime="application/pdf", key=f"q{s.deal_id}{side}")
    if side == "seller":
        ap = scoring.approval("seller", o, s.scenario)
        f = scoring.fairness(o, s.scenario)
        c2.download_button("Download the deal summary (PDF, confidential)", pdfs.deal_summary_pdf(s.deal_id, o, s.scenario, ap, v.get("explanation") or "",
                                                                                              f["band"] if f else None),
                           file_name=f"deal_summary_{s.deal_id}.pdf", mime="application/pdf", key=f"d{s.deal_id}")


def customer_card_view(sc, deal_id: int) -> None:
    """A3: the customer card and price memory, from the seller's own deal history. Seller side only."""
    con = db.connect(DB_PATH)
    try:
        row = con.execute("SELECT customer_id, product_id FROM deals WHERE deal_id = ?", (deal_id,)).fetchone()
        c = customer_card.card(con, row["customer_id"], row["product_id"]) if row else None
    finally:
        con.close()
    with st.expander("Customer card and price memory"):
        if c is None:
            st.write("This deal has no customer record.")
            return
        cu = c["customer"]
        st.caption(f"{cu['name']}: {cu['size']} {cu['sector']} business in {cu['city']}, {cu['years_in_business']} years trading, risk {cu['risk_level']} on file. "
                   "From your own finished deals; deals still being negotiated are left out.")
        m = st.columns(4)
        m[0].metric("Deals won / lost", f"{c['won']} / {c['lost']}")
        m[1].metric("Usual discount", f"{c['avg_discount']:.1f}%" if c["avg_discount"] is not None else "-")
        m[2].metric("Usual payment period", f"{c['avg_payment_days']:.0f} days" if c["avg_payment_days"] is not None else "-")
        m[3].metric("Pays late by", f"{c['avg_days_late']:.0f} days" if c["avg_days_late"] is not None else "-")
        st.write(f"Value won: {dashboard.money(c['value_won'])}." + (f" Waiting for payment: {len(c['unpaid'])} deal(s), {dashboard.money(sum(u['balance'] for u in c['unpaid']))}." if c["unpaid"] else ""))
        if c["product"]:
            st.markdown(f"**Earlier won deals for {c['product']['name']}**")
            if c["price_memory"]:
                st.dataframe(pd.DataFrame([{"Date": r["created"], "Qty": r["qty"], "Discount %": r["discount_percent"], "Net unit price (Rs)": round(r["net_unit_price"]),
                                            "Payment days": r["payment_days"]} for r in c["price_memory"]]), hide_index=True, width="stretch")
            else:
                st.write("This customer has not bought this product from you before.")


def memory_card(sc) -> None:
    """B8: what the negotiation memory holds about this customer. Seller side only: it is the seller's own history."""
    mem = engine().memory
    cid = mem.partner_id("customer", sc.customer_name)
    p = mem.profile("customer", cid) if cid is not None else None
    with st.expander("What we remember about this customer (negotiation memory)"):
        if p is None:
            st.write("No earlier negotiations with this customer.")
            return
        st.caption("Simulated history, generated for the project. The Seller AI reads the same summary before it negotiates, as background only: "
                   "it cannot allow anything the rules forbid.")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Earlier negotiations", p["n"])
        c2.metric("Ended in a deal", f"{p['won']} of {p['n']}")
        if p["won"]:
            c3.metric("Usual discount", f"{p['settle']:.1f}%")
            c4.metric("Usual payment period", f"{p['days']} days")
            st.write(f"It usually first asks for about {p['first_ask_gap']:.0f} points more than it settles at, and deals with it most often close by "
                     f"{memory.LEVER_WORDS[p['lever']]}.")
        st.markdown("**Most similar earlier negotiations**")
        for r in mem.recall("customer", cid, f"{sc.product_name} {sc.qty}", k=3):
            st.write(f"- {date.fromisoformat(r.day).strftime('%d %b %Y')}: {r.note}")


def use_suggestion(keys: tuple, s: dict) -> None:
    """Button callback: put the suggested terms on the what-if sliders."""
    st.session_state[keys[0]], st.session_state[keys[1]], st.session_state[keys[2]] = float(s["discount"]), int(s["advance"]), int(s["days"])


def model_advice(deal_id: int, sc, offer: Offer, slider_keys: tuple, allowed: bool = True) -> None:
    """B1 credit risk, B2 price suggestion and B7 unusual-offer check for the offer on the seller's screen."""
    ins = get_insights(DB_PATH)
    customer_id, size = ins.deal_customer(deal_id)
    st.subheader("What the models say")
    st.caption("Advice from models trained on your own past deals. The rules above still decide what is allowed.")
    credit_col, price_col, odd_col = st.columns(3)
    with credit_col:
        st.markdown("**Will they pay on time?**")
        v = ins.credit_view(customer_id)
        if v is None:
            st.info(ins.notes["credit"])
        else:
            st.metric(f"Chance of paying more than {v['late_days']} days late", f"{100 * v['p_late']:.0f}%")
            st.caption(f"The model calls this {v['band']} risk; your file says {v['file_risk']}.")
            if v["versus_file"] == "higher":
                st.warning("The model is more worried than your file. Ask your Sales Manager before giving credit. "
                           "The rules still use the risk level on file.")
            st.write("Why: " + "; ".join(v["reasons"]) + ".")
    with price_col:
        st.markdown("**Which discount earns most?**")
        p = ins.price_view(size, sc.customer_risk, sc.qty, sc.list_price, sc.unit_cost, offer)
        if p is None:
            st.info(ins.notes["price"])
        else:
            best, now = p["suggestion"], p["current"]
            if best is None:
                st.info("No suggestion: every allowed offer for this deal needs terms beyond your past deals, such as a bigger advance.")
            else:
                st.metric("Best discount on the usual terms", f"{best['discount']:g}%")
                st.caption(f"With {best['advance']:g}% advance and {best['days']} days: about {100 * best['p_win']:.0f}% chance the customer "
                           f"accepts, expected profit Rs {best['expected_profit']:,.0f}.")
                st.button("Use these terms", key=f"use{deal_id}", on_click=use_suggestion, args=(slider_keys, best))
            st.caption(f"Your offer on the screen: about {100 * now['p_win']:.0f}% chance, expected profit Rs {now['expected_profit']:,.0f}.")
            if not allowed:
                st.caption("The rules do not allow that offer, so those figures are for comparison only.")
            if not now["in_range"]:
                st.caption("Part of this offer is beyond anything in your past deals, so that chance is only a guess.")
            st.caption("Expected profit = the chance the customer accepts x the profit if they do.")
    with odd_col:
        st.markdown("**Is this offer unusual?**")
        check = ins.offer_check(customer_id, sc.qty, sc.list_price, sc.unit_cost, offer)
        if check is None:
            st.info(ins.notes["unusual"])
        elif check["flagged"]:
            st.warning("Unusual compared with your past deals: " + check["why"] + ".")
        else:
            st.success("Looks like your usual deals.")


def seat_controls(eng: Engine, s, user: dict) -> None:
    """Take over / Let AI continue, for a negotiator's own side."""
    side = auth.ROLE_SIDE[user["role"]]
    if user["role"] not in ("salesperson", "procurement_officer") or s.outcome != "open":
        return
    mode = s.modes[side]
    st.write(f"Your seat on this deal: **{'You negotiate' if mode == 'human' else 'Your AI negotiates'}**")
    if mode == "ai" and st.button("Take over", key=f"take{s.deal_id}{side}"):
        eng.set_mode(s.deal_id, user["role"], "human")
        st.rerun()
    if mode == "human" and st.button("Let AI continue", key=f"let{s.deal_id}{side}"):
        eng.set_mode(s.deal_id, user["role"], "ai")
        st.rerun()


# ----------------------------------------------------------------- negotiation room

def render_turn(t: dict, my_side: str) -> None:
    name = {"seller": "Seller", "buyer": "Buyer"}[t["side"]]
    who = {"ai": "AI", "human": "Person", "manager": "Manager"}[t["actor"]]
    mood = t.get("mood") or ""
    if mood and t["actor"] == "ai":  # a human-like negotiator: its name and its mood, as a person's face would show it
        label = f"{humanlike.PERSONAS[t['side']][0]} ({name} AI) {strategy.MOODS[mood][0]}"
    else:
        label = f"{name} ({who})"
    with st.chat_message("assistant" if t["side"] == "seller" else "user"):
        st.markdown(f"**{label}, round {t['round']}: {t['action'].replace('_', ' ')}**")
        if t["offer"]:
            st.caption(terms(t["offer"]))
        if t["message"]:
            st.write(t["message"])
        if t["side"] == my_side and t.get("thinking"):
            with st.expander("What your AI was thinking (only your side sees this)"):
                for note in t["thinking"]:
                    st.write("- " + note)
        if t["side"] == my_side and t.get("cited_rules"):
            st.caption("Rules relied on: " + ", ".join(t["cited_rules"]))
        if t["side"] == my_side and t.get("used_fallback"):
            st.caption("The AI's own wording failed a check, so its plan was sent in plain words.")


def human_move_form(eng: Engine, s, user: dict, side: str) -> None:
    incoming = incoming_offer(s, side)
    agent = eng._agent(s, side)
    suggestion = agent.repair(incoming if incoming is not None else agent.fallback_base(None))
    seed = suggestion or incoming
    st.subheader("Your move")
    if incoming is not None:
        st.write("Their latest offer: " + terms(asdict(incoming)))
    if suggestion is not None:
        st.caption("Closest allowed offer: " + terms(asdict(suggestion)))
    with st.form(f"move{s.deal_id}{side}"):
        c1, c2, c3, c4 = st.columns(4)
        d = c1.number_input("Discount %", 0.0, 99.0, float(seed.discount_percent) if seed else 5.0, 0.5)
        a = c2.number_input("Advance %", 0.0, 100.0, float(seed.advance_percent) if seed else 0.0, 5.0)
        n = c3.number_input("Payment days", 0, 365, int(seed.payment_days) if seed else 30, 5)
        f = c4.number_input("Free extras (Rs)", 0.0, 10_000_000.0, float(seed.freebies_cost) if seed else 0.0, 500.0)
        msg = st.text_input("Message to the other side (optional)")
        b1, b2, b3 = st.columns(3)
        send = b1.form_submit_button("Send offer")
        accept = b2.form_submit_button("Accept their offer", disabled=incoming is None)
        walk = b3.form_submit_button("Walk away")
    move = None
    if send:
        move = {"action": "offer", "discount_percent": d, "advance_percent": a, "payment_days": n, "freebies_cost": f, "message": msg}
    elif accept:
        move = {"action": "accept", "message": msg}
    elif walk:
        move = {"action": "walk_away", "message": msg}
    if move:
        result = eng.submit_human(s.deal_id, user["role"], move)
        if result.ok:
            st.rerun()
        for p in result.problems:
            st.error(p)
        if result.suggestion is not None:
            st.info("Try the closest allowed offer: " + terms(asdict(result.suggestion)))


def room_body(deal_id: int, user: dict, mode: str) -> None:
    store, eng = get_store(DB_PATH), engine()
    side = auth.ROLE_SIDE[user["role"]]
    s = store.load(deal_id)
    v = eng.view_for(s, side)
    pub, priv = v["public"], v["private"]
    st.subheader(f"Deal {deal_id}: {pub['qty']} x {pub['product']} for {pub['customer']}")
    st.caption(f"List price Rs {pub['list_price']:,.0f} each | round {v['round']} of {v['max_rounds']} | "
               f"{STATUS_TEXT.get(v['status'], v['status'])}")
    chat, side_panel = st.columns([3, 1])
    with side_panel:
        st.markdown("**Private to your side**")
        if side == "seller":
            st.write(f"Your unit cost: Rs {priv['unit_cost']:,.0f}")
            st.write(f"Customer risk: {priv['customer_risk']}")
            ins = get_insights(DB_PATH)
            credit = ins.credit_view(ins.deal_customer(deal_id)[0])
            if credit is not None:
                st.write(f"Late-payment chance (model): {100 * credit['p_late']:.0f}%")
        else:
            st.write(f"Your budget: Rs {priv['budget']:,.0f}")
            st.write(f"Vendor risk: {priv['vendor_risk']}")
        st.write(f"Seller seat: {v['modes']['seller']} | Buyer seat: {v['modes']['buyer']}")
        for e in v["events"]:
            st.caption(f"Round {e['round']}: {e['event'].replace('_', ' ')}")
    with chat:
        for t in v["turns"]:
            render_turn(t, side)
        who = waiting_for(s)
        fast = who == ("human", side) and user["role"] in ("salesperson", "procurement_officer")
        if (mode == "poll") == fast:  # the page needs a different refresh mode now
            st.rerun()
        if s.outcome == "open":
            if who and who[0] == "ai":
                if store.is_busy(deal_id):
                    st.info(f"The {who[1]} AI is thinking...")
                else:
                    with st.spinner(f"The {who[1]} AI is thinking..."):
                        try:
                            eng.advance_ai(deal_id)
                        except llm.QuotaExhausted:
                            st.error("The AI's daily limit is used up. Take over to continue yourself, or try again later.")
                            return
                        except Exception as err:  # keep the page alive if the LLM is unreachable
                            st.error(f"The AI could not answer ({type(err).__name__}). Take over, or try again.")
                            return
                    st.rerun()
            elif who and who[0] == "manager":
                st.info(f"Waiting for the {'Sales Manager' if who[1] == 'seller' else 'Finance Head'} to decide on a borderline offer.")
            elif fast:
                human_move_form(eng, s, user, side)
            elif who:
                st.info(f"Waiting for the {who[1]} to move.")
            seat_controls(eng, s, user)
        else:
            final = v["final_offer"]
            status_text = STATUS_TEXT.get(v["status"], v["status"])
            if final:
                st.success(status_text)
                st.write("Final terms: " + terms(final))
            else:
                st.warning(status_text)
            if v["approval"]:
                health_box(v["approval"]["color"], v["approval"]["reasons"])
            if v["explanation"]:
                st.markdown("**Explain this deal**")
                st.write(words_in(s, side, v, final, v["explanation"]))
            if final:
                fairness_note(s, final)
                deal_pdfs(s, side, final, v)


def page_room(user: dict) -> None:
    store = get_store(DB_PATH)
    st.header("Negotiation room")
    ids = store.list_ids(main_seller_only=auth.ROLE_SIDE[user["role"]] == "seller")
    if not ids:
        st.info("No deals yet.")
        return
    default = st.session_state.get("open_deal")
    deal_id = st.selectbox("Deal", ids, index=ids.index(default) if default in ids else 0, key="room_deal")
    s = store.load(deal_id)
    side = auth.ROLE_SIDE[user["role"]]
    fast = waiting_for(s) == ("human", side) and user["role"] in ("salesperson", "procurement_officer")
    mode = "still" if fast else "poll"  # do not refresh the page while you are typing your move
    st.fragment(run_every=None if fast else POLL_SECONDS)(room_body)(deal_id, user, mode)


# ----------------------------------------------------------------------- approvals

def manager_advice(deal_id: int, sc, offer: Offer) -> None:
    """What the models say about the offer a Sales Manager is asked to approve (seller side only)."""
    ins = get_insights(DB_PATH)
    customer_id, _ = ins.deal_customer(deal_id)
    credit = ins.credit_view(customer_id)
    if credit is not None:
        st.caption(f"Customer payment risk (model): about {100 * credit['p_late']:.0f}% chance of paying more than "
                   f"{credit['late_days']} days late; your file says {credit['file_risk']}.")
    profile = engine().memory.profile("customer", customer_id)
    if profile is not None and profile["won"]:
        st.caption(f"Memory: this customer's earlier deals ({profile['won']} of {profile['n']} negotiations) settled at about "
                   f"{profile['settle']:.1f}% discount; this offer has {offer.discount_percent:g}%.")
    check = ins.offer_check(customer_id, sc.qty, sc.list_price, sc.unit_cost, offer)
    if check is not None and check["flagged"]:
        st.warning("Unusual compared with your past deals: " + check["why"] + ".")
    elif check is not None:
        st.caption("This offer looks like your usual deals.")


def page_approvals(user: dict) -> None:
    store, eng = get_store(DB_PATH), engine()
    side = auth.ROLE_SIDE[user["role"]]
    manager = "Sales Manager" if side == "seller" else "Finance Head"
    st.header("Approvals")
    st.caption(f"Deals waiting for the {manager}.")
    found = False
    for deal_id in store.list_ids(main_seller_only=side == "seller"):
        s = store.load(deal_id)
        v = eng.view_for(s, side)
        waiting = None
        if v["pending"]:
            waiting = ("A borderline offer in a live negotiation", words_in(s, side, v, v["pending"]["offer"], v["pending"]["explanation"]), terms(v["pending"]["offer"]))
        elif s.outcome == "accepted" and s.decisions.get(side, False) is None:
            waiting = ("An agreed deal that needs your approval", words_in(s, side, v, v["final_offer"], v["explanation"]), terms(v["final_offer"]))
        if not waiting:
            continue
        found = True
        with st.container(border=True):
            st.markdown(f"**Deal {deal_id}: {v['public']['qty']} x {v['public']['product']} for {v['public']['customer']}**")
            st.caption(waiting[0])
            st.write(waiting[2])
            st.write(waiting[1])
            if side == "seller":
                manager_advice(deal_id, s.scenario, Offer(**(v["pending"]["offer"] if v["pending"] else v["final_offer"])))
            ok_col, no_col = st.columns(2)
            if ok_col.button("Approve", key=f"ok{deal_id}"):
                eng.manager_decide(deal_id, user["role"], True)
                st.rerun()
            if no_col.button("Reject", key=f"no{deal_id}"):
                eng.manager_decide(deal_id, user["role"], False)
                st.rerun()
    if not found:
        st.success("Nothing is waiting for you.")


# --------------------------------------------------------------------------- dashboard

def page_dashboard(user: dict) -> None:
    st.header("Dashboard")
    st.caption("Your own deal history, read straight from the database. It includes your margins, so only the Sales "
               "Manager sees this page.")
    con = db.connect(DB_PATH)
    try:
        k, monthly, pending = dashboard.kpis(con), dashboard.monthly_outcomes(con), dashboard.pending_payments(con)
    finally:
        con.close()
    a, b, c, d = st.columns(4)
    a.metric("Deals won", k["won"])
    b.metric("Deals lost", k["lost"])
    c.metric("Win rate", "-" if k["win_rate"] is None else f"{100 * k['win_rate']:.1f}%")
    d.metric("In progress", k["in_progress"])
    e, f = st.columns(2)  # two across, so that amounts such as "Rs 38.89 Cr" always fit
    e.metric("Average margin (won deals)", "-" if k["avg_margin"] is None else f"{k['avg_margin']:.1f}%")
    f.metric("Value of won deals", dashboard.money(k["revenue_won"]))
    g, h = st.columns(2)
    g.metric("Pending payments", dashboard.money(k["pending_amount"]))
    h.metric("Overdue", dashboard.money(k["overdue_amount"]))
    st.caption(f"Won deals waiting for their balance: {k['pending_count']}, of which {k['overdue_count']} past the due date. "
               "Advances are counted as already received.")
    if k["avg_days_late"] is not None:
        st.caption(f"Paid deals arrived {k['avg_days_late']:.1f} days after the due date on average.")
    st.subheader("Deals won and lost by month")
    if len(monthly):
        long = monthly.reset_index().melt("month", var_name="outcome", value_name="deals")
        # not interactive: Streamlit's built-in bar chart zooms when the mouse wheel is used over it, which hijacks scrolling
        chart = alt.Chart(long).mark_bar().encode(
            x=alt.X("month:N", title=None), y=alt.Y("deals:Q", title="deals"),
            color=alt.Color("outcome:N", title=None, scale=alt.Scale(domain=["won", "lost"])),
            order=alt.Order("outcome:N", sort="descending"))
        st.altair_chart(chart, width="stretch")
    else:
        st.info("No finished deals yet.")
    st.subheader("Payments still to arrive")
    if len(pending):
        st.dataframe(pending, hide_index=True, width="stretch",
                     column_config={"Balance (Rs)": st.column_config.NumberColumn(format="localized")})
    else:
        st.success("No payments are pending.")
    cash_outlook()
    unusual_deals_table()


def cash_outlook() -> None:
    """B3: money expected in the next 30, 60 and 90 days, from a date the manager can change."""
    st.subheader("Money expected in the next 30, 60 and 90 days")
    ins, today = get_insights(DB_PATH), date.today()
    earliest = ins.earliest_forecast_date()
    if earliest is None or earliest > today:
        st.info("There is not enough payment history yet to make a forecast.")
        return
    as_of = st.date_input("Forecast made on", value=min(max(ins.default_forecast_date(), earliest), today),
                          min_value=earliest, max_value=today, key="cash_as_of")
    f = cached_forecast(DB_PATH, as_of.isoformat(), db_signature(DB_PATH))
    if not f["ok"]:
        st.info("No forecast for this date: " + f["reason"] + ".")
        return
    if f["made_today"]:
        when = f"Made today: the weeks start on Monday {f['origin']:%d %B %Y}, and everything known up to now is used."
    else:
        when = (f"Made on Monday {f['origin']:%d %B %Y}, the first Monday on or after the date you chose, "
                "using only what was known then.")
    st.caption(when + " It is Prophet's usual weekly level, corrected by the won deals still waiting to be paid.")
    for column, period in zip(st.columns(3), ("30 days", "60 days", "90 days")):
        column.metric(f"Next {period}", dashboard.money(f["totals"][period]))
    if "actual" in f:
        rows = [{"Period": p, "Forecast": dashboard.money(f["totals"][p]), "What arrived": dashboard.money(f["actual"][p]),
                 "Error": f"{abs(f['totals'][p] - f['actual'][p]) / f['actual'][p]:.0%}"} for p in f["totals"]]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption(f"{dashboard.money(f['open_deals'])} of the next 13 weeks' money comes from deals already won and waiting to be paid.")
    if f["history_ends"] is not None and (f["origin"].date() - f["history_ends"]).days > 60:
        st.info(f"Your history of past deals ends on {f['history_ends']:%d %B %Y}. A forecast made after that assumes no new sales "
                "since then, so it looks low. Choose an earlier date to see how the forecast compares with what arrived.")
    weekly = f["weekly"]
    data = pd.DataFrame({"week": [d.strftime("%d %b") for d in weekly.index], "total": weekly["forecast"] / 1e5,
                         "won": weekly["open_deals"] / 1e5})
    week_axis = alt.X("week:N", sort=None, title="week starting", axis=alt.Axis(labelAngle=-45))  # plain dates, in order
    bars = alt.Chart(data).mark_bar().encode(x=week_axis, y=alt.Y("total:Q", title="Rs lakh a week"))
    line = alt.Chart(data).mark_line(point=alt.OverlayMarkDef(color="#ff9900"), color="#ff9900").encode(
        x=alt.X("week:N", sort=None), y="won:Q")
    st.altair_chart(bars + line, width="stretch")  # bars: expected in total; orange line: of which from deals already won
    st.caption("Bars: expected each week. Orange line: the part that comes from deals already won.")


def unusual_deals_table() -> None:
    """B7: the strangest deals on the books, with the reason each one was flagged."""
    st.subheader("Unusual deals")
    odd = cached_unusual(DB_PATH, db_signature(DB_PATH))
    if odd is None:
        st.info(get_insights(DB_PATH).notes["unusual"])
    elif odd.empty:
        st.success("No deals look unusual.")
    else:
        st.caption("The strangest deals on your books compared with the rest, past deals and deals won in the app. "
                   "The rule checker is separate and still blocks what the policy does not allow.")
        st.dataframe(odd, hide_index=True, width="stretch")


# ------------------------------------------------------------------------- quote reader and contract check

SAMPLES = Path(__file__).parent / "data" / "samples"
QUOTE_TYPES = ["pdf", "png", "jpg", "jpeg", "txt"]
SEVERITY_TEXT = {"high": "High", "medium": "Medium", "low": "Low"}
SIDE_TEXT = {"buyer": "Buyer", "seller": "Seller", "both": "Both sides"}
PERIOD_TEXT = {"monthly": "month", "quarterly": "quarter", "yearly": "year"}


def rupees(amount: float) -> str:
    return f"Rs {amount:,.0f}"


def sample_files(kind: str) -> dict[str, Path]:
    """The made-up sample quotations or contracts that ship with the app, by file name."""
    patterns = {"quotes": ("*.pdf", "*.jpg"), "contracts": ("*.txt",)}[kind]
    return {p.name: p for pattern in patterns for p in sorted((SAMPLES / kind).glob(pattern))}


@st.cache_data(show_spinner="Reading the quotation (a scan can take a while)...")
def read_quotation(name: str, data: bytes, engine: str = "rapidocr"):
    reading = ocr.read_lines(data, name=name, engine=engine)
    return reading, quotes.read_quote(reading.lines)


def quote_card(name: str, reading, quote, budget: float | None) -> None:
    policy = rules.buyer_policy()
    with st.container(border=True):
        st.subheader(f"{quote.vendor or 'Vendor not found'} ({name})")
        how = "read from the text of the PDF" if reading.method == "pdf text" else (
            f"read by OCR with {reading.confidence:.0%} confidence" if reading.confidence else "read from text")
        st.caption(f"{how}, in {reading.seconds:.1f} seconds")
        a, b, c = st.columns(3)
        a.metric("Vendor's own total", rupees(quote.stated_total) if quote.stated_total else rupees(quote.headline_total))
        b.metric("Hidden fees", rupees(quote.hidden_cost))
        c.metric("Total cost", rupees(quote.total_cost()))
        if quote.hidden_fees:
            st.warning("The vendor's total leaves out " + ", ".join(
                f"{f.category}" + ("" if f.amount is None else f" {rupees(f.amount)}") for f in quote.hidden_fees) + ". The total cost above includes them.")
        if budget:
            if quote.total_cost() <= budget:
                st.success(f"The total cost is within your budget of {rupees(budget)} (B1).")
            else:
                st.error(f"The total cost is {rupees(quote.total_cost() - budget)} over your budget of {rupees(budget)} (B1).")
        if quote.payment_days is not None and quote.advance_percent != 100 and quote.payment_days < policy.min_payment_days:  # all in advance: no days to count
            st.warning(f"Payment within {quote.payment_days} days is sooner than the {policy.min_payment_days} days policy B3 allows.")
        if quote.advance_percent is not None and quote.advance_percent > policy.max_advance_percent:
            st.warning(f"An advance of {quote.advance_percent:g}% is more than the {policy.max_advance_percent:g}% policy B4 allows.")
        for warning in quote.warnings:
            st.warning(warning)
        if quote.items:
            st.dataframe(pd.DataFrame([{"Item": i.description or "-", "Qty": i.qty, "List price (Rs)": i.list_price, "After discount (Rs)": i.net_amount}
                                       for i in quote.items]), hide_index=True, width="stretch",
                         column_config={"List price (Rs)": st.column_config.NumberColumn(format="localized"),
                                        "After discount (Rs)": st.column_config.NumberColumn(format="localized")})
        if quote.fees:
            st.dataframe(pd.DataFrame([{
                "Fee": f.category, "Amount (Rs)": None if f.amount is None else round(f.amount), "Charged": "once" if not f.recurring else f"per {PERIOD_TEXT[f.billing]}",
                "In the vendor's total?": "No: hidden" if f.hidden else "Yes", "Why": f.why, "Read from": f.source} for f in quote.fees]),
                hide_index=True, width="stretch", column_config={"Amount (Rs)": st.column_config.NumberColumn(format="localized")})
        terms = []
        if quote.tax_included:
            terms.append("prices include GST")
        elif quote.tax_percent is not None:
            terms.append(f"GST {quote.tax_percent:g}% added")
        if quote.discount_percent:
            terms.append(f"discount {quote.discount_percent:g}%")
        if quote.advance_percent is not None or quote.payment_days is not None:
            terms.append(f"payment: {quote.advance_percent or 0:g}% advance, balance within {quote.payment_days if quote.payment_days is not None else '?'} days")
        if any(f.recurring for f in quote.fees):
            terms.append(f"recurring fees counted for {quote.years:g} year(s)")
        if terms:
            st.caption("Terms read: " + "; ".join(terms) + ".")
        with st.expander("The lines that were read from the file"):
            st.code("\n".join(reading.lines) or "(nothing could be read)", language=None)


def page_quote_reader(user: dict) -> None:
    st.header("Quote reader")
    st.caption("Reads vendor quotations (a PDF, a scan, a photo or text) and works out the total cost, including the fees the vendor's own "
               "total leaves out (policy B1 and B2). It only advises: check what it read against the quotation.")
    uploads = st.file_uploader("Vendor quotations", type=QUOTE_TYPES, accept_multiple_files=True)
    samples = sample_files("quotes")
    picked = st.multiselect("Or try sample quotations (made up for the demo)", list(samples))
    budget = st.number_input("Your budget for this purchase in rupees (private; 0 means no budget)", min_value=0, value=0, step=10000)
    engine = "rapidocr"
    if ocr.paddle_available():
        engine = {"RapidOCR: about 2 seconds a page": "rapidocr", "PaddleOCR: a little more accurate, about 40 seconds a page": "paddle"}[
            st.radio("Reading scans and photos with", ["RapidOCR: about 2 seconds a page", "PaddleOCR: a little more accurate, about 40 seconds a page"])]
    taken = set()  # each file is read as itself: a second Quotation.pdf becomes "Quotation (2).pdf", and a sample never replaces an upload
    files = [(quotes.unique_name(name, taken), name, data)
             for name, data in [(u.name, u.getvalue()) for u in uploads] + [(name, samples[name].read_bytes()) for name in picked]]
    if not files:
        st.info("Add one or more quotations. With two or more, they are compared on total cost.")
        return
    read = {}
    for label, name, data in files:
        try:
            read[label] = read_quotation(name, data, engine)
        except Exception as err:  # an unreadable file, or a scan with no OCR installed
            st.error(f"{label}: {err}")
    if len(read) > 1:
        rows = quotes.compare({name: q for name, (_, q) in read.items()}, budget or None)
        table = pd.DataFrame([{"Quotation": r["quote"], "Vendor": r["vendor"], "Vendor's own total (Rs)": round(r["headline"]), "Hidden fees (Rs)": round(r["hidden"]),
                               "Total cost (Rs)": round(r["total"]), **({"Within budget": "Yes" if r["within_budget"] else "No"} if budget else {})} for r in rows])
        st.subheader("Compared on total cost")
        st.dataframe(table, hide_index=True, width="stretch", column_config={
            c: st.column_config.NumberColumn(format="localized") for c in ("Vendor's own total (Rs)", "Hidden fees (Rs)", "Total cost (Rs)")})
        cheapest_headline = min(rows, key=lambda r: r["headline"])
        if quotes.headline_misleads(rows):
            st.warning(f"The cheapest vendor total ({cheapest_headline['quote']}) is not the cheapest quotation once hidden fees are counted: "
                       f"{rows[0]['quote']} costs least at {rupees(rows[0]['total'])} (B2).")
        else:
            st.success(f"{rows[0]['quote']} is the cheapest on total cost, {rupees(rows[0]['total'])}.")
    for name, (reading, quote) in read.items():
        quote_card(name, reading, quote, budget or None)


def page_contract_check(user: dict) -> None:
    st.header("Contract check")
    side = auth.ROLE_SIDE[user["role"]]
    other = "seller" if side == "buyer" else "buyer"
    st.caption("Reads a supply contract clause by clause and flags risky clauses and clauses that are missing (the playbook K1 to K12). "
               "It only advises and is not legal advice: a person must read the contract before it is signed.")
    source = st.radio("The contract", ["Paste the text", "Upload a file", "Try a sample contract"], horizontal=True)
    text = ""
    if source == "Paste the text":
        text = st.text_area("Contract text, with numbered clauses", height=220)
    elif source == "Upload a file":
        upload = st.file_uploader("Contract (PDF, picture or text)", type=QUOTE_TYPES, key="contract_file")
        if upload is not None:
            try:
                text = "\n".join(ocr.read_lines(upload.getvalue(), name=upload.name).lines)
            except Exception as err:
                st.error(f"{upload.name}: {err}")
    else:
        samples = sample_files("contracts")
        name = st.selectbox("Sample contract (made up for the demo)", list(samples))
        text = samples[name].read_text(encoding="utf8") if name else ""
        with st.expander("Show the contract"):
            st.text(text)
    provider = llm.provider_name()
    local = provider == "ollama"
    use_model = st.checkbox(f"Also ask the language model ({provider})", value=local,
                            help=("It runs on this computer." if local else f"It sends the contract text to {provider}, so leave it off for a confidential contract.")
                            + " It understands more ways of wording a risk; its answers are used only when the words it quotes are in the contract.")
    both_sides = st.checkbox(f"Also show the risks that expose only the {other}", value=False)
    if st.button("Check the contract"):
        if not text.strip():
            st.info("Add the contract first.")
            return
        with st.spinner("Checking the contract..."):
            # kept in the session, not in a shared cache, so a failed call to the model is not remembered and the report stays when a tick box changes
            st.session_state["contract_report"] = ((text, use_model, provider), contracts.check_contract(text, llm=llm.json_caller() if use_model else None))
    saved = st.session_state.get("contract_report")
    if not saved or saved[0] != (text, use_model, provider):
        return
    report = saved[1]
    if not any(c.number for c in report.clauses):
        st.warning("No numbered clauses were found, so the checks may miss things. Number the clauses (1., 2., ...) and try again.")
    for note in report.notes:
        st.info(note)
    shown = report.findings if both_sides else report.for_side(side)
    if not shown:
        st.success("No risky clauses were found by the checks. This is not a promise that the contract is safe.")
        return
    counts = {s: sum(f.severity == s for f in shown) for s in SEVERITY_TEXT}
    cols = st.columns(3)
    for col, (severity, label) in zip(cols, SEVERITY_TEXT.items()):
        col.metric(f"{label} risk", counts[severity])
    st.dataframe(pd.DataFrame([{"Severity": SEVERITY_TEXT[f.severity], "Risk": f"{f.risk} {f.title}", "Clause": "missing" if f.missing else f"{f.clause}. {f.heading}",
                                "Exposes": SIDE_TEXT[f.exposes], "Found by": f.source} for f in shown]), hide_index=True, width="stretch")
    for f in shown:
        with st.expander(f"{SEVERITY_TEXT[f.severity]}: {f.title}" + ("" if f.missing else f" (clause {f.clause}, {f.heading})")):
            st.markdown(f"**What the contract says:** {f.excerpt}")
            st.markdown(f"**Why it matters:** {f.why}" + (f" (rule {f.rule})" if f.rule else ""))
            st.markdown(f"**Safer wording:** {f.fix}")
            st.caption(f"Exposes: {SIDE_TEXT[f.exposes].lower()}. Found by: {f.source}.")


# ------------------------------------------------------------------------- vendor comparison

RISK_TEXT = {"low": "Low", "medium": "Medium (Finance Head approves)", "high": "High (not allowed, B5)"}


def no_model(prompt: str, system: str) -> dict:
    """Stands in for the language model when the buyer chooses rule-only agents: the safe fallback then plays every turn."""
    raise RuntimeError("rule-only agents: no language model")


def show_multi_result(mr: negotiate.MultiResult, rules_only: bool = False) -> None:
    ranked = mr.ranking
    rest = [o for o in mr.outcomes if all(o is not r for r in ranked)]
    rows = []
    for o in ranked + rest:
        off = o.final_offer
        rows.append({"Vendor": o.quote.vendor_name, "Risk": o.scenario.vendor_risk.capitalize(), "Result": o.status,
                     "Discount %": f"{off.discount_percent:g}" if off else "-", "Advance %": f"{off.advance_percent:g}" if off else "-",
                     "Payment days": str(off.payment_days) if off else "-", "Total cost (Rs)": f"{round(o.total_cost):,}" if off else "-",
                     "Chosen": "Yes" if o is mr.winner else ""})
    st.subheader("Result")
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    text = negotiate.explain_choice(mr)
    (st.success if mr.winner else st.warning)(text)
    if mr.winner and mr.winner.approval and mr.winner.approval.status == "needs_manager":
        st.warning("The chosen vendor has medium risk: the purchase needs the Finance Head's approval before it is final (B5).")
    chart = pd.DataFrame([{"Vendor": o.quote.vendor_name, "At list price": round(o.quote.total_at_list),
                           "After negotiation": round(o.total_cost) if o.total_cost else None} for o in mr.outcomes if not o.blocked]).set_index("Vendor")
    st.caption("Total cost in rupees (price after discount plus every one-time fee). A vendor with no agreement has no second bar.")
    st.bar_chart(chart, stack=False)
    problems = negotiate.audit_multi(mr)
    if problems:
        st.error("Rule check found problems: " + "; ".join(problems))
    else:
        who = ("No language model was used: the rule-only agents played every turn." if rules_only
               else f"{mr.llm_turns - mr.fallbacks} turns came from the language model and {mr.fallbacks} from the safe fallback.")
        st.caption(f"Rule check: none of the {mr.turns} offers broke a rule, and the chosen vendor is the cheapest of those that agreed inside the "
                   f"buying rules. {who}")
    for o in mr.outcomes:
        if o.result is None:
            continue
        with st.expander(f"Talks with {o.quote.vendor_name}: {o.status}"):
            for t in o.result.turns:
                render_turn(_turn_to_dict(t), "buyer")


def page_vendor_comparison(user: dict) -> None:
    eng = engine()
    st.header("Vendor comparison")
    st.caption("Ask several vendors to quote the same purchase. Your Buyer AI negotiates with each vendor's Seller AI at once, round by round, and may say "
               "that a lower quote exists (never whose, never how much). When the rounds are over, plain code, not an AI, picks the vendor with the "
               "lowest total cost among those that agreed inside the buying rules (B2). A high-risk vendor is never used (B5).")
    vendors = pd.read_csv("data/vendors.csv")
    con = db.connect(DB_PATH)
    customers = [dict(r) for r in con.execute("SELECT customer_id, name, risk_level FROM customers ORDER BY name")]
    products = [dict(r) for r in con.execute("SELECT product_id, name, list_price, unit_cost FROM products ORDER BY name")]
    con.close()
    c1, c2, c3 = st.columns(3)
    company = c1.selectbox("Buying company", customers, format_func=lambda r: r["name"], key="mv_company")
    product = c2.selectbox("Product", products, format_func=lambda r: f"{r['name']} (reference list Rs {r['list_price']:,.0f})", key="mv_product")
    qty = c3.number_input("Quantity", min_value=1, value=20, step=1, key="mv_qty")
    picked = st.multiselect("Vendors to ask (two to four)", list(vendors["name"]), default=list(vendors[vendors["risk_level"] != "high"]["name"][:3]),
                            max_selections=4, key="mv_vendors")
    c4, c5 = st.columns(2)
    # 11.5 lakh: below every default vendor's total at list price, so the agents must bargain, yet all three can agree inside the rules (10 lakh: none can)
    budget = c4.number_input("Your budget in rupees (private: no vendor ever sees it)", min_value=1000, value=1150000, step=10000, key="mv_budget")
    rounds = c5.slider("Rounds with each vendor", 2, 5, 5, key="mv_rounds")
    rules_only = st.checkbox("Rule-only agents: no language model (instant and free; they follow the rules but do not argue)", key="mv_rules_only")
    if len(picked) < 2:
        st.info("Pick at least two vendors to compare.")
        return
    multi = make_multi_scenario(company["name"], company["risk_level"], product["name"], int(qty), float(product["list_price"]), float(product["unit_cost"]),
                                float(budget), vendors[vendors["name"].isin(picked)])
    st.subheader("The quotations at list price")
    st.dataframe(pd.DataFrame([{"Vendor": q.vendor_name, "Risk": RISK_TEXT[q.scenario.vendor_risk], "List price (Rs)": round(q.scenario.list_price),
                                "One-time fees (Rs)": round(q.scenario.one_time_fees), "Total at list (Rs)": round(q.total_at_list),
                                "Within budget at list": "Yes" if q.total_at_list <= budget else "No"} for q in multi.quotes]),
                 hide_index=True, width="stretch", column_config={c: st.column_config.NumberColumn(format="localized") for c in
                                                                  ("List price (Rs)", "One-time fees (Rs)", "Total at list (Rs)")})
    head, cheap = negotiate.headline_pick(multi), negotiate.quote_pick(multi)
    if head is not None and cheap is not None and head.vendor_id != cheap.vendor_id:
        st.warning(f"The lowest list price ({head.vendor_name}) is not the lowest total cost at list price ({cheap.vendor_name}): fees decide (B2).")
    with st.expander("What we remember about these vendors (negotiation memory)"):
        st.caption("Simulated history, generated for the project. The Buyer AI reads the same summary as background.")
        for q in multi.quotes:
            st.markdown(f"**{q.vendor_name}**")
            st.text(eng.memory.buyer_briefing(q.vendor_id, product["name"], int(qty)))
    key = (company["customer_id"], product["product_id"], int(qty), float(budget), tuple(picked), int(rounds), bool(rules_only))
    if st.button("Negotiate with these vendors"):
        with st.spinner("The AI agents are negotiating with each vendor..."):
            try:
                seller_llm, buyer_llm = (no_model, no_model) if rules_only else (eng.seller_llm, eng.buyer_llm)
                agents = negotiate.make_agents(multi, eng.seller_index, eng.buyer_index, seller_llm, buyer_llm, memory=eng.memory)
                st.session_state["multi_result"] = (key, negotiate.negotiate_multi(multi, agents, max_rounds=int(rounds)))
            except llm.QuotaExhausted:
                st.error("The AI's daily limit is used up. Try again later.")
                return
            except Exception as err:  # keep the page alive if the LLM is unreachable
                st.error(f"The AI could not answer ({type(err).__name__}). Try again.")
                return
    saved = st.session_state.get("multi_result")
    if saved and saved[0] == key:
        show_multi_result(saved[1], bool(rules_only))


# --------------------------------------------------------------------------------- audit log

AUDIT_TEXT = {"blocked_ai_move": "AI move blocked", "fallback_used": "Safe fallback used", "blocked_human_move": "Typed move refused", "permission_denied": "Permission denied",
              "manager_decision": "Manager decision", "login_failed": "Failed login"}


def page_audit_log(user: dict) -> None:
    st.header("Audit log")
    st.caption("Everything the system stopped, and every manager decision. The application only adds lines to it; it never changes or deletes one.")
    counts = auditlog.counts(DB_PATH)
    cols = st.columns(len(AUDIT_TEXT))
    for col, (event, label) in zip(cols, AUDIT_TEXT.items()):
        col.metric(label, counts.get(event, 0))
    choice = st.selectbox("Show", ["Everything"] + list(AUDIT_TEXT.values()), key="audit_filter")
    event = next((e for e, label in AUDIT_TEXT.items() if label == choice), None)
    rows = auditlog.recent(DB_PATH, 200, event)
    if not rows:
        st.info("Nothing has been logged yet.")
        return
    st.dataframe(pd.DataFrame([{"Time": r["ts"], "What": AUDIT_TEXT.get(r["event"], r["event"]), "Who": r["actor"], "Deal": r["deal_id"], "Detail": r["detail"] or ""} for r in rows]),
                 hide_index=True, width="stretch")


# ---------------------------------------------------------------------------- morning digest

def page_digest(user: dict) -> None:
    role = user["role"]
    seller = auth.ROLE_SIDE[role] == "seller"
    st.header("Morning digest")
    con = db.connect(DB_PATH)
    try:
        reminders.sync(con)
        offset, as_of = reminders.clock_offset(con), reminders.today(con)
        me = auth.get_user(con, user["username"])
        chats = con.execute("SELECT COUNT(*) FROM telegram_links WHERE user_id = ?", (me.user_id,)).fetchone()[0]
    finally:
        con.close()
    st.caption(f"What needs you today, read from the database. Today is {as_of:%d %b %Y}"
               + (f" on the demo clock, {offset} days ahead of the real date." if offset else "."))
    d = digest.build(DB_PATH, role, as_of)
    cols = st.columns(4 if seller else 2)
    cols[0].metric("Your move", len(d["actions"]))
    cols[1].metric("Waiting for your approval", len(d["approvals"]))
    if seller:
        cols[2].metric("Payments overdue", len(d["payments"]["overdue"]))
        cols[3].metric("Due within 7 days", len(d["payments"]["due_soon"]))
    for title, rows in (("Your move", d["actions"]), ("Waiting for your approval", d["approvals"])):
        if rows:
            st.subheader(title)
            st.dataframe(pd.DataFrame([{"Deal": r["deal_id"], "Customer": r["customer"], "Product": r["product"], "Qty": r["qty"], "What": r["what"]} for r in rows]),
                         hide_index=True, width="stretch")
    if seller:
        for title, rows in (("Payments overdue", d["payments"]["overdue"]), ("Payments due within 7 days", d["payments"]["due_soon"])):
            if rows:
                st.subheader(title)
                st.dataframe(pd.DataFrame([{"Deal": r["deal_id"], "Customer": r["customer"], "Balance (Rs)": round(r["balance"]), "Due": r["due"],
                                            "Days overdue": r["days_overdue"]} for r in rows]), hide_index=True, width="stretch",
                             column_config={"Balance (Rs)": st.column_config.NumberColumn(format="localized")})
        if d["reminders"]:
            st.subheader("Reminders")
            for r in d["reminders"]:
                st.write(f"- {r['message']}")
        if not (d["actions"] or d["approvals"] or d["reminders"] or d["payments"]["overdue"] or d["payments"]["due_soon"]):
            st.success("Nothing needs you right now.")
        con = db.connect(DB_PATH)
        try:
            waiting = reminders.pending(con, as_of)
        finally:
            con.close()
        with st.expander("Record that a payment arrived"):
            if waiting.empty:
                st.write("No won deal is waiting for its balance.")
            else:
                label = lambda i: f"Deal {waiting.at[i, 'deal_id']}: {waiting.at[i, 'customer']}, {dashboard.money(waiting.at[i, 'balance'])}, due {waiting.at[i, 'due']:%d %b %Y}"
                pick = st.selectbox("Deal", list(waiting.index), format_func=label, key="paid_deal")
                if st.button("The payment arrived", key="paid_button"):
                    con = db.connect(DB_PATH)
                    try:
                        late = reminders.record_payment(con, int(waiting.at[pick, "deal_id"]), role, as_of)
                    finally:
                        con.close()
                    st.session_state["paid_note"] = f"Deal {int(waiting.at[pick, 'deal_id'])} recorded as paid" + (f", {late:g} days late." if late else ", on time.")
                    st.rerun()
        if st.session_state.get("paid_note"):
            st.success(st.session_state.pop("paid_note"))
        with st.expander("Demo clock"):
            st.caption("Payments take weeks to fall due, so the demo can move the clock that reminders and this digest use. Every other page keeps the real date.")
            if not waiting.empty:
                first = waiting.iloc[0]
                st.caption(f"The next payment, deal {int(first['deal_id'])}, falls due on {first['due']:%d %b %Y}, in {(first['due'].date() - as_of).days} days. "
                           "Its first reminder comes 3 days before that: move the clock close to it.")
            days = int(st.number_input("Days", min_value=1, max_value=reminders.MAX_MOVE_DAYS, value=3, step=1, key="clock_days"))
            b1, b2 = st.columns(2)
            if b1.button(f"Simulate {days} days later", key="clock_move"):
                con = db.connect(DB_PATH)
                try:
                    reminders.move_clock(con, days)
                finally:
                    con.close()
                st.rerun()
            if b2.button("Back to the real date", key="clock_reset"):
                con = db.connect(DB_PATH)
                try:
                    reminders.reset_clock(con)
                finally:
                    con.close()
                st.rerun()
    elif not (d["actions"] or d["approvals"]):
        st.success("Nothing needs you right now.")
    with st.expander("Get this on your phone (Telegram)"):
        st.caption("The Telegram bot sends this digest every morning and answers one-line deal checks. Telegram sees what it sends (customer names and amounts); "
                   "passwords are never sent. The bot needs a token from @BotFather: see the README, Step 11.")
        st.write("This account has a linked chat." if chats else "No chat is linked to this account yet.")
        if st.button("Make a code", key="link_code_button"):
            con = db.connect(DB_PATH)
            try:
                st.session_state["link_code"] = phone.new_link_code(con, me.user_id)
            finally:
                con.close()
        if st.session_state.get("link_code"):
            st.code(f"/link {st.session_state['link_code']}")
            st.caption("Send this to the bot in Telegram within 10 minutes. It works once.")


# --------------------------------------------------------------------------- main

PAGE_FUNCS = {"Audit log": page_audit_log, "Morning digest": page_digest, "My purchases": page_my_purchases, "Seller desk": page_seller_desk, "Negotiation room": page_room,
              "Approvals": page_approvals, "Dashboard": page_dashboard, "Quote reader": page_quote_reader,
              "Vendor comparison": page_vendor_comparison, "Contract check": page_contract_check}


def main() -> None:
    fullspeed.keep_full_speed()  # the server runs behind the browser, where Windows may slow it down (see fullspeed.py)
    get_store(DB_PATH)
    settings_in_force(DB_PATH)
    user = st.session_state.get("user")
    if not user:
        login_screen()
        return
    with st.sidebar:
        st.markdown(f"**{user['name']}**")
        st.caption(auth.ROLE_LABEL[user["role"]])
        page = st.radio("Page", auth.ROLE_PAGES[user["role"]])
        st.radio("Explanations in", list(LANG_NAMES), key="lang", horizontal=True)
        if st.button("Log out"):
            st.session_state.clear()
            st.rerun()
    if not auth.can_open(user["role"], page):  # belt and braces: the menu already hides other pages
        st.error("You do not have access to this page.")
        return
    PAGE_FUNCS[page](user)


main()
