"""A company's own set-up, kept in the database and changed on the Admin page: the letterhead printed on the documents, the rules the
AIs and the rule checker enforce, and the amounts that decide who signs.

Nothing has to be set to start: without a saved value the built-in ones are used (the handbooks in data/ through rules.py, authority.py
and company.py). apply() puts the saved values in force in this process; the website calls it whenever they change (the version number
below), so a change counts from the next move of every deal. Deals already agreed keep the approvals and sign-offs they were given.
The selling company's administrator sets the seller's parts and the buying company's administrator the buyer's. Every value is checked
before it is saved, with a plain message when it does not make sense.
"""
import json
import logging
from dataclasses import asdict

import authority
import company
import rules

KEYS = ("seller_company", "buyer_company", "seller_policy", "buyer_policy", "seller_limits", "buyer_limits")
VERSION_KEY = "settings_version"
RISKS = rules.RISK_LEVELS
SELLER_COMPANY_FIELDS = {  # key: (label, longest)
    "name": ("Company name", 120), "short": ("Short name", 60), "line": ("What the company does", 120), "address": ("Address", 300),
    "gstin": ("GSTIN", 40), "cin": ("CIN", 40), "phone": ("Phone", 40), "email": ("Email", 120), "bank": ("Bank account for payments", 200),
}
BUYER_COMPANY_FIELDS = {"address": ("Address", 300), "gstin": ("GSTIN", 40), "phone": ("Phone", 40), "email": ("Email", 120)}
LIMIT_FIELDS = {
    "seller": ("credit_days", "legal_value", "director_value", "director_discount"),
    "buyer": ("purchase_manager_value", "finance_value"),
}
log = logging.getLogger("dealbridge.settings")


# ------------------------------------------------------------------------------------------------ storage

def load(con) -> dict:
    """The saved values, by key (only the keys that were saved)."""
    rows = con.execute(f"SELECT key, value FROM settings WHERE key IN ({', '.join('?' * len(KEYS))})", KEYS).fetchall()
    return {k: json.loads(v) for k, v in rows}


def version(con) -> int:
    """Goes up by one with every saved change, so other parts know when to put the values in force again."""
    row = con.execute("SELECT value FROM settings WHERE key = ?", (VERSION_KEY,)).fetchone()
    return int(row[0]) if row else 0


def touch(con) -> None:
    """Count a change that apply() reads from the lists (a product's HSN code, the buying company's name)."""
    con.execute("INSERT INTO settings (key, value) VALUES (?, '1') "
                "ON CONFLICT(key) DO UPDATE SET value = CAST(value AS INTEGER) + 1", (VERSION_KEY,))
    con.commit()


def _save(con, key: str, value) -> None:
    if value is None:
        con.execute("DELETE FROM settings WHERE key = ?", (key,))
    else:
        con.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, json.dumps(value)))
    touch(con)


# ------------------------------------------------------------------------------------------------ checking the values

def _number(d: dict, key: str, label: str, low: float, high: float, whole: bool = False):
    raw = d.get(key) if isinstance(d, dict) else None
    try:
        x = float(str(raw).replace(",", "").strip())
    except (TypeError, ValueError):
        raise ValueError(f"{label}: enter a number.")
    if x != x or not low <= x <= high:
        raise ValueError(f"{label} must be between {low:,g} and {high:,g}.")
    if whole:
        if not x.is_integer():
            raise ValueError(f"{label} must be a whole number.")
        return int(x)
    return round(x, 4)


def _text(d: dict, fields: dict) -> dict:
    out = {}
    for key, (label, longest) in fields.items():
        v = str(d.get(key, "") or "").strip()
        if len(v) > longest:
            raise ValueError(f"{label} is too long: at most {longest} characters.")
        if any(ch in v for ch in "<>"):
            raise ValueError(f"{label} cannot contain < or >.")
        out[key] = v
    if out.get("email") and ("@" not in out["email"] or " " in out["email"]):
        raise ValueError("Email does not look like an email address.")
    return out


def seller_policy(d: dict) -> rules.SellerPolicy:
    """The selling company's rules from the Admin page's values, checked."""
    advance, credit = d.get("required_advance_percent") or {}, d.get("max_credit_exposure") or {}
    p = rules.SellerPolicy(
        min_margin_percent=_number(d, "min_margin_percent", "S1 minimum margin", 0, 60),
        max_discount_percent=_number(d, "max_discount_percent", "S2 largest discount", 0, 60),
        max_freebies_percent=_number(d, "max_freebies_percent", "S3 free items", 0, 20),
        max_payment_days=_number(d, "max_payment_days", "S4 longest payment period", 0, 365, whole=True),
        cost_of_capital_percent=_number(d, "cost_of_capital_percent", "S5 cost of capital", 0, 40),
        required_advance_percent={r: _number(advance, r, f"S6 advance from a {r}-risk customer", 0, 100) for r in RISKS},
        max_credit_exposure={r: _number(credit, r, f"S7 credit limit for a {r}-risk customer", 0, 1e10) for r in RISKS},
    )
    a, c = p.required_advance_percent, p.max_credit_exposure
    if not a["low"] <= a["medium"] <= a["high"]:
        raise ValueError("S6: a riskier customer cannot pay a smaller advance (low, then medium, then high).")
    if not c["low"] >= c["medium"] >= c["high"]:
        raise ValueError("S7: a riskier customer cannot get a larger credit limit (low, then medium, then high).")
    return p


def buyer_policy(d: dict) -> rules.BuyerPolicy:
    """The buying company's rules from the Admin page's values, checked."""
    blocked = d.get("blocked_vendor_risk") or []
    blocked = [blocked] if isinstance(blocked, str) else list(blocked)
    if set(blocked) - {"medium", "high"}:
        raise ValueError("B5: only medium- or high-risk vendors can be blocked.")
    return rules.BuyerPolicy(
        min_payment_days=_number(d, "min_payment_days", "B3 shortest payment period", 0, 365, whole=True),
        max_advance_percent=_number(d, "max_advance_percent", "B4 largest advance", 0, 100),
        blocked_vendor_risk=tuple(r for r in RISKS if r in blocked),
    )


def limits(seller_part: dict | None, buyer_part: dict | None) -> authority.Limits:
    """The sign-off amounts: each company's part from the Admin page (rupees), the defaults for a part not given."""
    values = asdict(authority.DEFAULT_LIMITS)
    if seller_part:
        values.update(credit_days=_number(seller_part, "credit_days", "DOA-S2 credit period", 0, 365, whole=True),
                      legal_value=_number(seller_part, "legal_value", "DOA-S3 amount for Legal's review", 0, 1e10),
                      director_value=_number(seller_part, "director_value", "DOA-S4 amount for the Director", 0, 1e10),
                      director_discount=_number(seller_part, "director_discount", "DOA-S4 discount for the Director", 0, 100))
    if buyer_part:
        values.update(purchase_manager_value=_number(buyer_part, "purchase_manager_value", "DOA-B1 amount for the Purchase Manager", 0, 1e10),
                      finance_value=_number(buyer_part, "finance_value", "DOA-B0/B2 amount for the Finance Head", 0, 1e10))
    return authority.Limits(**values)


def seller_company(d: dict) -> dict:
    out = _text(d, SELLER_COMPANY_FIELDS)
    if not out["name"]:
        raise ValueError("Company name cannot be empty.")
    out["short"] = out["short"] or out["name"]
    return out


def buyer_company(con, d: dict) -> dict:
    try:
        cid = int(d.get("customer_id"))
    except (TypeError, ValueError):
        raise ValueError("Choose your company from the list.")
    if con.execute("SELECT 1 FROM customers WHERE customer_id = ?", (cid,)).fetchone() is None:
        raise ValueError("Choose your company from the list.")
    return {"customer_id": cid, **_text(d, BUYER_COMPANY_FIELDS)}


# ------------------------------------------------------------------------------------------------ the other selling companies

def seller_names(con) -> dict:
    """Each selling company's short name, by its row in the sellers table (None: the main one), the main one first."""
    return {None: company.SELLER["short"], **{r[0]: r[1] for r in con.execute("SELECT seller_id, short FROM sellers ORDER BY seller_id")}}


def letterhead(con, seller_id: int | None) -> dict:
    """A selling company's details as printed on its documents."""
    if seller_id is None:
        return dict(company.SELLER)
    row = con.execute(f"SELECT {', '.join(SELLER_COMPANY_FIELDS)} FROM sellers WHERE seller_id = ?", (seller_id,)).fetchone()
    if row is None:
        raise KeyError(f"There is no selling company {seller_id}.")
    return dict(row)


def other_seller_view(con, seller_id: int) -> dict:
    """The Admin page's company part for a selling company other than the main one."""
    current = letterhead(con, seller_id)
    defaults = dict(company.OTHER_SELLERS[seller_id - 1]) if 0 < seller_id <= len(company.OTHER_SELLERS) else current
    return {"current": current, "defaults": defaults, "own": current != defaults}


def save_other_seller(con, seller_id: int, d: dict | None) -> None:
    """Save the letterhead of a selling company other than the main one (None: back to the built-in one), after checking it."""
    new = other_seller_view(con, seller_id)["defaults"] if d is None else seller_company(d)
    others = {v.lower() for k, v in seller_names(con).items() if k != seller_id}
    taken = con.execute("SELECT 1 FROM sellers WHERE lower(name) = lower(?) AND seller_id != ?", (new["name"], seller_id)).fetchone()
    if taken or new["short"].lower() in others or new["name"].lower() == company.SELLER["name"].lower():
        raise ValueError("Another selling company already has that name.")
    con.execute(f"UPDATE sellers SET {', '.join(f'{k} = ?' for k in SELLER_COMPANY_FIELDS)} WHERE seller_id = ?",
                [new[k] for k in SELLER_COMPANY_FIELDS] + [seller_id])
    con.commit()


# ------------------------------------------------------------------------------------------------ saving

def save_company(con, side: str, d: dict | None) -> None:
    """Save a company's details (None: back to the built-in ones), after checking them."""
    if side == "seller":
        _save(con, "seller_company", None if d is None else seller_company(d))
    else:
        _save(con, "buyer_company", None if d is None else buyer_company(con, d))


def save_rules(con, side: str, policy: dict | None, sign_offs: dict | None) -> None:
    """Save a company's rules and sign-off amounts (None: back to the defaults). Both are checked before either is saved."""
    checked_policy = None if policy is None else asdict(seller_policy(policy) if side == "seller" else buyer_policy(policy))
    checked_limits = None
    if sign_offs is not None:
        both = limits(sign_offs if side == "seller" else None, sign_offs if side == "buyer" else None)
        checked_limits = {k: getattr(both, k) for k in LIMIT_FIELDS[side]}
    _save(con, f"{side}_policy", checked_policy)
    _save(con, f"{side}_limits", checked_limits)


# ------------------------------------------------------------------------------------------------ putting the values in force

def buyer_company_id(con) -> int | None:
    """The customer record that is the buying company itself, once its administrator has chosen it."""
    s = load(con).get("buyer_company")
    return int(s["customer_id"]) if s else None


def apply(con) -> None:
    """Put the saved values in force in this process. A value that no longer passes the checks (edited by hand) is left out, so the
    defaults stand in for it and the website keeps working."""
    saved = load(con)

    def checked(key, make):
        if key not in saved:
            return None
        try:
            return make(saved[key])
        except (ValueError, TypeError, KeyError) as err:
            log.warning("saved %s ignored: %s", key, err)
            return None

    rules.use_policies(checked("seller_policy", seller_policy), checked("buyer_policy", buyer_policy))
    has_limits = "seller_limits" in saved or "buyer_limits" in saved
    try:
        authority.use_limits(limits(saved.get("seller_limits"), saved.get("buyer_limits")) if has_limits else None)
    except ValueError as err:
        log.warning("saved sign-off amounts ignored: %s", err)
        authority.use_limits(None)
    company.use_seller(checked("seller_company", seller_company))
    buyer = saved.get("buyer_company")
    row = con.execute("SELECT name, city FROM customers WHERE customer_id = ?", (int(buyer["customer_id"]),)).fetchone() if buyer else None
    company.use_buyer({**buyer, "name": row[0], "city": row[1]} if row else None)
    company.use_hsn({name: code for name, code in con.execute("SELECT name, hsn FROM products")})  # the list's codes, an empty one too


def view(con, side: str) -> dict:
    """What the Admin page shows for one company: the values in force, the defaults, and which ones are the company's own."""
    saved = load(con)
    lim, default_lim = authority.limits(), authority.DEFAULT_LIMITS
    if side == "seller":
        company_part = {"current": dict(company.SELLER), "defaults": dict(company.DEFAULT_SELLER), "own": "seller_company" in saved}
        policy, default_policy = asdict(rules.seller_policy()), asdict(rules.DEFAULT_SELLER)
    else:
        current = saved.get("buyer_company") or {}
        company_part = {"current": {"customer_id": current.get("customer_id"), **{k: current.get(k, "") for k in BUYER_COMPANY_FIELDS}},
                        "defaults": {"customer_id": None, **{k: "" for k in BUYER_COMPANY_FIELDS}}, "own": "buyer_company" in saved}
        policy, default_policy = asdict(rules.buyer_policy()), asdict(rules.DEFAULT_BUYER)
    return {"side": side, "company": company_part,
            "policy": {"current": policy, "defaults": default_policy, "own": f"{side}_policy" in saved},
            "limits": {"current": {k: getattr(lim, k) for k in LIMIT_FIELDS[side]}, "defaults": {k: getattr(default_lim, k) for k in LIMIT_FIELDS[side]},
                       "own": f"{side}_limits" in saved}}
