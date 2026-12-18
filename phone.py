"""A1: what the Telegram bot says, with no Telegram in it, so it can be tested without a phone or a network.

A phone can ask for three things, one line each:

    /check 50 laptops, 12% off, 60 days, Shree Traders   margin, risk and a better offer (seller roles); total cost against the budget (buyer roles)
    /digest                                                the morning digest (digest.py)
    /reminders                                             the open payment reminders (seller roles; reminders.py)

A chat only gets answers after it has been linked to a DealBridge user: the web app shows a six-digit code (Morning digest page, "Get this on your phone"),
and `/link 123456` in the chat ties the chat to that user and their role. The seller's margins go only to the seller roles, as on the web pages. After 5 wrong
codes a chat is locked out for a while. Telegram is a third party and its bot chats are not end-to-end encrypted, so the bot says what it sends:
customer names and amounts, never passwords.
"""
import difflib
import re
import secrets
import time

import auth
import db
import digest
import reminders
import whatif
from dashboard import money
from scenarios import Scenario
from tools import Offer

CODE_SECONDS = 600
MAX_CHARS = 300
LINK_THROTTLE = auth.LoginThrottle()  # five wrong codes lock a chat out (the same lock as wrong passwords)
EXAMPLE = "50 laptops, 12% off, 60 days, Shree Traders"

HELP = (
    "DealBridge on your phone.\n"
    f"/check {EXAMPLE}: margin, risk and a better offer (the buyer side gets total cost against the budget: add 'budget 6 lakh')\n"
    "/digest: what needs you today\n"
    "/reminders: open payment reminders (seller side)\n"
    "/unlink: stop sending things to this chat\n"
    "You can also just type the deal on one line.\n"
    "This chat sends customer names and amounts through Telegram, which is not end-to-end encrypted. Passwords are never sent here."
)
NOT_LINKED = ("This chat is not linked to a DealBridge user yet. Open the web app, go to Morning digest, press 'Get this on your phone', "
              "and send me the six-digit code like this: /link 123456")


# --------------------------------------------------------------------------------------------------- linking

def new_link_code(con, user_id: int, now: float | None = None) -> str:
    """A six-digit code for this user, valid for ten minutes. An earlier unused code of theirs stops working."""
    now = time.time() if now is None else now
    con.execute("DELETE FROM link_codes WHERE expires < ? OR user_id = ?", (now, user_id))
    for _ in range(20):
        code = f"{secrets.randbelow(10 ** 6):06d}"
        if not con.execute("SELECT 1 FROM link_codes WHERE code = ?", (code,)).fetchone():
            break
    con.execute("INSERT INTO link_codes (code, user_id, expires) VALUES (?, ?, ?)", (code, user_id, now + CODE_SECONDS))
    con.commit()
    return code


def link_chat(con, chat_id: int, code: str, now: float | None = None, throttle: auth.LoginThrottle = LINK_THROTTLE) -> auth.User | None:
    """Tie a chat to the user who made the code. The code works once. Raises auth.TooManyAttempts after repeated wrong codes."""
    now = time.time() if now is None else now
    key = f"chat{chat_id}"
    throttle.check(key)
    row = con.execute("SELECT user_id FROM link_codes WHERE code = ? AND expires >= ?", (code.strip(), now)).fetchone()
    if row is None:
        throttle.failed(key)
        return None
    throttle.succeeded(key)
    con.execute("DELETE FROM link_codes WHERE code = ?", (code.strip(),))
    con.execute("INSERT INTO telegram_links (chat_id, user_id) VALUES (?, ?) ON CONFLICT(chat_id) DO UPDATE SET user_id = excluded.user_id, linked = CURRENT_TIMESTAMP",
                (chat_id, row["user_id"]))
    con.commit()
    u = con.execute("SELECT * FROM users WHERE user_id = ?", (row["user_id"],)).fetchone()
    return auth.user_from_row(u)  # with their company, so the phone shows only that company's deals


def linked_user(con, chat_id: int) -> auth.User | None:
    u = con.execute("SELECT u.* FROM telegram_links t JOIN users u ON u.user_id = t.user_id WHERE t.chat_id = ?", (chat_id,)).fetchone()
    return auth.user_from_row(u) if u else None


def unlink(con, chat_id: int) -> bool:
    cur = con.execute("DELETE FROM telegram_links WHERE chat_id = ?", (chat_id,))
    con.commit()
    return cur.rowcount == 1


def linked_chats(con, side: str | None = None) -> list[tuple[int, auth.User]]:
    """Every linked chat with its user, optionally only those of one side (seller or buyer)."""
    rows = con.execute("SELECT t.chat_id, u.* FROM telegram_links t JOIN users u ON u.user_id = t.user_id ORDER BY t.chat_id").fetchall()
    out = [(r["chat_id"], auth.user_from_row(r)) for r in rows]
    return [(c, u) for c, u in out if side is None or auth.ROLE_SIDE[u.role] == side]


# ---------------------------------------------------------------------------------------------- reading a line

class NotUnderstood(ValueError):
    """The line could not be turned into a deal; the message says what to try."""


def _number(text: str) -> float:
    return float(text.replace(",", ""))


def parse_money(text: str) -> float | None:
    """'budget 6 lakh', 'budget Rs 6,00,000', 'budget 1.2 crore' -> rupees."""
    m = re.search(r"budget\s*(?:of|is)?\s*(?:rs\.?|inr|₹)?\s*([\d][\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|l\b|crores?|cr\b|k\b)?", text.lower())
    if not m:
        return None
    unit = (m.group(2) or "")
    scale = 100_000 if unit.startswith(("lakh", "lac", "l")) else 10_000_000 if unit.startswith("cr") else 1000 if unit == "k" else 1
    return _number(m.group(1)) * scale


def _words(s: str) -> list[str]:
    return re.findall(r"[a-z]+", s.lower())


NOT_PRODUCT_WORDS = {"unit", "units", "pcs", "piece", "pieces", "of", "for", "off", "discount", "day", "days", "advance", "at", "with", "the", "and", "to", "pay",
                     "net", "rs", "inr", "check", "budget", "lakh", "lakhs", "crore", "crores"}


def _match_product(text_words: list[str], products: list[dict]) -> dict | None:
    text_words = [w for w in text_words if w not in NOT_PRODUCT_WORDS]
    best, best_score = None, 0.0
    for p in products:
        for token in _words(p["name"]):
            for w in text_words:
                if len(w) < 2:
                    continue
                for cand in {w, w.rstrip("s"), w.rstrip("es")}:
                    score = 1.0 if cand == token else difflib.SequenceMatcher(None, cand, token).ratio() if len(cand) >= 4 else 0.0
                    if score > best_score:
                        best, best_score = p, score
    return best if best_score >= 0.82 else None


def _squash(s: str) -> str:
    return "".join(_words(s))


def _match_customer(low: str, customers: list[dict]) -> dict | None:
    """The customer's name, found as written, written without spaces ("kaveriTech") or with a small typo ("kavery tech")."""
    for c in sorted(customers, key=lambda c: -len(c["name"])):
        if c["name"].lower() in low:
            return c
    words = set(_words(low))
    for c in customers:
        if all(w in words for w in _words(c["name"])):
            return c
    squashed = _squash(low)
    for c in sorted(customers, key=lambda c: -len(_squash(c["name"]))):
        if len(_squash(c["name"])) >= 6 and _squash(c["name"]) in squashed:
            return c
    text_words = _words(low)
    best, best_score = None, 0.0
    for c in customers:
        target = _squash(c["name"])
        if len(target) < 6:
            continue
        for i in range(len(text_words)):
            run = ""
            for w in text_words[i:i + 4]:
                run += w
                score = difflib.SequenceMatcher(None, run, target).ratio()
                if score > best_score:
                    best, best_score = c, score
    return best if best_score >= 0.86 else None


def parse_check(text: str, products: list[dict], customers: list[dict]) -> dict:
    """Read '50 laptops, 12% off, 60 days, Shree Traders' (in any order, with or without commas) into a deal. Says what it had to assume."""
    low = " ".join(text.lower().replace("₹", " rs ").split())
    low = re.sub(r"\s*(?:percent|per cent|pct)\b", "%", low)
    for prefix in ("/check", "check"):
        if low.startswith(prefix):
            low = low[len(prefix):].strip()
    discount = re.search(r"(\d+(?:\.\d+)?)\s*%\s*(?:off|discount|less)|discount\s*(?:of)?\s*(\d+(?:\.\d+)?)\s*%?", low)
    advance = re.search(r"(\d+(?:\.\d+)?)\s*%\s*advance|advance\s*(?:of)?\s*(\d+(?:\.\d+)?)\s*%?", low)
    days = re.search(r"(\d{1,3})[\s-]*(?:days?|d)\b|net\s*(\d{1,3})", low)
    budget = parse_money(low)
    stripped = low
    for m in (discount, advance, days):
        if m:
            stripped = stripped.replace(m.group(0), " ")
    stripped = re.sub(r"budget\s*(?:of|is)?\s*(?:rs\.?|inr)?\s*[\d][\d,]*(?:\.\d+)?\s*(?:lakhs?|lacs?|l\b|crores?|cr\b|k\b)?", " ", stripped)
    qty = re.search(r"(?<![\d.,])(\d{1,6})(?![\d%]|[.,]\d)", stripped)
    if not qty or int(qty.group(1)) < 1:
        raise NotUnderstood(f"I could not find how many units. Try: {EXAMPLE}")
    product = _match_product(_words(stripped), products)
    if product is None:
        raise NotUnderstood("I could not tell which product you mean. The products are: " + ", ".join(p["name"] for p in products) + f". Try: {EXAMPLE}")
    customer = _match_customer(low, customers)
    assumed = []
    d = float(discount.group(1) or discount.group(2)) if discount else 0.0
    if not discount:
        assumed.append("no discount")
    a = float(advance.group(1) or advance.group(2)) if advance else 0.0
    if not advance:
        assumed.append("no advance")
    n = int(days.group(1) or days.group(2)) if days else 30
    if not days:
        assumed.append("30 days to pay")
    if not 0 <= d < 100 or not 0 <= a <= 100:
        raise NotUnderstood("A discount must be under 100% and an advance at most 100%.")
    return {"qty": int(qty.group(1)), "product": product, "customer": customer, "discount": d, "advance": a, "days": n, "budget": budget, "assumed": assumed}


# ------------------------------------------------------------------------------------------------ answering

def _rows(con, sql: str) -> list[dict]:
    return [dict(r) for r in con.execute(sql)]


def check(con, user: auth.User, text: str, insights=None) -> str:
    """The answer to a one-line deal, for this user's side. The seller's margin and unit cost never go to the buyer side."""
    products = _rows(con, "SELECT product_id, name, list_price, unit_cost FROM products")
    customers = _rows(con, "SELECT customer_id, name, risk_level, size FROM customers")
    try:
        p = parse_check(text, products, customers)
        return _answer(con, user, p, insights)
    except (NotUnderstood, ValueError) as err:  # a number the calculator refuses is answered, not raised
        return str(err) if isinstance(err, NotUnderstood) else f"I could not work that deal out ({err}). Try: {EXAMPLE}"


def _answer(con, user: auth.User, p: dict, insights) -> str:
    prod, cust = p["product"], p["customer"]
    qty, d, a, n = p["qty"], p["discount"], p["advance"], p["days"]
    side = auth.ROLE_SIDE[user.role]
    if side == "seller" and user.seller_id is not None:
        insights = None  # the models learned from the main selling company's own history, which is private to it
    insights = insights() if callable(insights) else insights
    note = ("Assumed: " + ", ".join(p["assumed"]) + ".") if p["assumed"] else ""
    if side == "seller":
        risk = cust["risk_level"] if cust else "medium"
        who = cust["name"] if cust else "an unnamed customer (assumed medium risk)"
        sc = Scenario(who, risk, prod["name"], qty, float(prod["list_price"]), float(prod["unit_cost"]), 0.0)
        w = whatif.seller_what_if(sc, d, a, n)
        lines = [f"{qty} x {prod['name']} for {who}: {d:g}% off, {a:g}% advance, {n} days to pay.",
                 f"Margin {w.margin_percent:.1f}% (minimum 10%), profit {money(w.profit)}, still unpaid after the advance {money(w.unpaid)}.",
                 f"{ {'green': 'GREEN: safe', 'yellow': 'YELLOW: borderline', 'red': 'RED: risky'}[w.health.color] }. " + " ".join(w.health.reasons)]
        if cust and insights is not None:
            cv = insights.credit_view(int(cust["customer_id"]))
            if cv is not None:
                lines.append(f"Risk: {risk} on file; the model puts the chance of paying more than {cv['late_days']} days late at {100 * cv['p_late']:.0f}%.")
            else:
                lines.append(f"Risk: {risk} on file.")
        else:
            lines.append(f"Risk: {risk}" + (" on file." if cust else " (assumed)."))
        if w.closest is not None and w.closest != w.offer:
            o = w.closest
            lines.append(f"Try: {o.discount_percent:g}% off, {o.advance_percent:g}% advance, {o.payment_days} days: margin {w.closest_margin:.1f}%.")
        if cust and insights is not None:
            view = insights.price_view(cust["size"], risk, qty, float(prod["list_price"]), float(prod["unit_cost"]), w.offer)
            if view and view["suggestion"]:
                s = view["suggestion"]
                lines.append(f"Best-profit discount on the usual terms: {s['discount']:g}% ({100 * s['p_win']:.0f}% chance they accept).")
    else:
        budget = p["budget"]
        sc = Scenario("Our company", "low", prod["name"], qty, float(prod["list_price"]), float(prod["unit_cost"]), budget if budget else 1e12)
        w = whatif.buyer_what_if(sc, d, a, n)
        lines = [f"{qty} x {prod['name']} at list price {money(float(prod['list_price']))}: {d:g}% off, {a:g}% advance, {n} days to pay.",
                 f"Total payable {money(w.total_payable)}" + (f"; budget left {money(w.budget_left)}." if budget else " (add 'budget 6 lakh' to check it against your budget)."),
                 f"{ {'green': 'GREEN: safe', 'yellow': 'YELLOW: borderline', 'red': 'RED: risky'}[w.health.color] }. " + " ".join(w.health.reasons)]
        if w.closest is not None and w.closest != w.offer:
            o = w.closest
            lines.append(f"Closest allowed counter-offer: {o.discount_percent:g}% off, {o.advance_percent:g}% advance, {o.payment_days} days: total {money(o.qty * o.list_price * (1 - o.discount_percent / 100))}.")
    if note:
        lines.append(note)
    return "\n".join(lines)


def reminders_text(con, user: auth.User) -> str:
    if auth.ROLE_SIDE[user.role] != "seller":
        return "Payment reminders are for the seller side."
    reminders.sync(con)
    open_ = reminders.open_reminders(con, seller_id=user.seller_id)
    return "Open reminders:\n" + "\n".join(f"- {r['message']}" for r in open_) if open_ else "No payment reminders are open."


def handle(db_path: str, chat_id: int, text: str, insights=None, now: float | None = None, throttle: auth.LoginThrottle = LINK_THROTTLE) -> str:
    """The reply to one message from one chat."""
    text = (text or "").strip()
    if len(text) > MAX_CHARS:
        return f"That message is too long ({len(text)} characters; the limit is {MAX_CHARS})."
    cmd, _, rest = text.partition(" ")
    cmd = cmd.split("@")[0].lower() if cmd.startswith("/") else ""
    con = db.connect(db_path)
    try:
        if cmd in ("/start", "/help"):
            return HELP
        if cmd == "/link":
            try:
                user = link_chat(con, chat_id, rest, now, throttle)
            except auth.TooManyAttempts as err:
                return str(err)
            if user is None:
                return "That code is wrong or has expired. Make a new one in the web app and try again."
            return f"Linked: {user.full_name} ({user.label}). Try /digest or /check {EXAMPLE}."
        user = linked_user(con, chat_id)
        if user is None:
            return NOT_LINKED
        if cmd == "/unlink":
            unlink(con, chat_id)
            return "Unlinked. This chat will get nothing more until it is linked again."
        if cmd == "/digest":
            reminders.sync(con)
            return digest.to_text(digest.build(db_path, user.role, company_id=auth.company_of(con, user), seller_id=user.seller_id), user.full_name)
        if cmd == "/reminders":
            return reminders_text(con, user)
        if cmd in ("", "/check"):
            if cmd == "/check" and not rest.strip():
                return f"Send the deal on one line, for example: /check {EXAMPLE}"
            return check(con, user, rest if cmd == "/check" else text, insights)
        return "I do not know that command. /help lists what I can do."
    finally:
        con.close()
