"""DealBridge web app.

Run on one computer:        streamlit run app.py
Let other computers join:   streamlit run app.py --server.address 0.0.0.0
    then open  http://<this computer's IP address>:8501  from the other computer (same Wi-Fi).

Four roles, each with its own pages (see auth.py):
  Procurement Officer -> My purchases      Salesperson   -> Seller desk (with the what-if calculator)
  Finance Head, Sales Manager -> Approvals          Everyone -> Negotiation room
  Sales Manager also -> Dashboard (the seller's own deal history, which includes margins)
"""
import os
from dataclasses import asdict
from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

import auth
import dashboard
import db
import llm
import whatif
from insights import Insights
from rag import PolicyIndex, make_embedder
from session import Engine, Store, incoming_offer, waiting_for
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
    return Engine(get_store(db_path), PolicyIndex("seller", embedder=embedder), PolicyIndex("buyer", embedder=embedder),
                  seller_llm=llm.json_caller(os.getenv("GROQ_MODEL_SELLER") or None),
                  buyer_llm=llm.json_caller(os.getenv("GROQ_MODEL_BUYER") or None),
                  explain_llm=llm.text_caller(os.getenv("GROQ_MODEL_EXPLAIN") or None),
                  use_llm_explanations=os.getenv("DEALBRIDGE_LLM_EXPLANATIONS", "1") == "1")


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
    for deal_id in store.list_ids():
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
        except auth.TooManyAttempts as err:
            st.error(str(err))
            return
        finally:
            con.close()
        if user is None:
            st.error("Wrong username or password.")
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
        send = st.form_submit_button("Send request")
    if send:
        deal_id = eng.new_deal(company["customer_id"], product["product_id"], int(qty), float(budget),
                               buyer_mode="human" if seat.startswith("I") else "ai", created_by=user["username"])
        st.session_state["open_deal"] = deal_id
        st.success(f"Request {deal_id} sent. Open the Negotiation room to follow it.")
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
    curve = pd.DataFrame(whatif.margin_curve(sc, advance, days, extras)).set_index("discount")
    curve["10% minimum"] = 10.0
    st.line_chart(curve[["margin", "10% minimum"]], y_label="margin %", x_label="discount %")
    st.divider()
    seat_controls(eng, s, user)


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
    with st.chat_message("assistant" if t["side"] == "seller" else "user"):
        st.markdown(f"**{name} ({who}), round {t['round']}: {t['action'].replace('_', ' ')}**")
        if t["offer"]:
            st.caption(terms(t["offer"]))
        if t["message"]:
            st.write(t["message"])
        if t["side"] == my_side and t.get("cited_rules"):
            st.caption("Rules relied on: " + ", ".join(t["cited_rules"]))
        if t["side"] == my_side and t.get("used_fallback"):
            st.caption("The safe fallback offer was used for this turn.")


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
                st.write(v["explanation"])


def page_room(user: dict) -> None:
    store = get_store(DB_PATH)
    st.header("Negotiation room")
    ids = store.list_ids()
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
    for deal_id in store.list_ids():
        s = store.load(deal_id)
        v = eng.view_for(s, side)
        waiting = None
        if v["pending"]:
            waiting = ("A borderline offer in a live negotiation", v["pending"]["explanation"], terms(v["pending"]["offer"]))
        elif s.outcome == "accepted" and s.decisions.get(side, False) is None:
            waiting = ("An agreed deal that needs your approval", v["explanation"], terms(v["final_offer"]))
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


# --------------------------------------------------------------------------- main

PAGE_FUNCS = {"My purchases": page_my_purchases, "Seller desk": page_seller_desk, "Negotiation room": page_room,
              "Approvals": page_approvals, "Dashboard": page_dashboard}


def main() -> None:
    get_store(DB_PATH)
    user = st.session_state.get("user")
    if not user:
        login_screen()
        return
    with st.sidebar:
        st.markdown(f"**{user['name']}**")
        st.caption(auth.ROLE_LABEL[user["role"]])
        page = st.radio("Page", auth.ROLE_PAGES[user["role"]])
        if st.button("Log out"):
            st.session_state.clear()
            st.rerun()
    if not auth.can_open(user["role"], page):  # belt and braces: the menu already hides other pages
        st.error("You do not have access to this page.")
        return
    PAGE_FUNCS[page](user)


main()
