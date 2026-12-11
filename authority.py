"""Delegation of authority: who must sign off an agreed deal in each company, and the paperwork that follows it.

A real company never lets one person commit it to any deal. It writes down who may approve what, by value and by risk, and which
department does each step after the deal is signed. This module is that table for the two companies, in plain code, so the
website, the tests and the company handbooks (make_company_docs.py) all read the same numbers. The amounts below are the defaults;
a company can set its own on the Admin page (company_settings.py), and then those decide who signs (limits()).

Selling company (order to cash), after both sides agree:
  DOA-S1  Sales Manager       a borderline deal (allowed, but near the limits, rule S9): the manager decision in session.py
  DOA-S2  Credit Controller   more than 30 days of credit to a medium- or high-risk customer
  DOA-S3  Legal Manager       a deal worth Rs 10 lakh or more: the sales contract is reviewed before it is signed
  DOA-S4  Director            a deal worth Rs 25 lakh or more, or a discount of 10% or more
Buying company (procure to pay):
  DOA-B0  Purchase Manager    approves every purchase requisition; the Finance Head also signs one of Rs 15 lakh or more
  DOA-B1  Purchase Manager    signs a purchase of Rs 2 lakh or more (total cost)
  DOA-B2  Finance Head        a borderline purchase (the manager decision in session.py), or a purchase of Rs 15 lakh or more
After both companies have signed off (the fulfilment track, in order):
  the purchase order and the sales order are numbered; Accounts Receivable issues the tax invoice; Stores records the goods received
  (GRN); Accounts Payable matches the order, the goods received and the invoice (three-way match) and releases the payment;
  Accounts Receivable confirms that the money has arrived, which stops the payment reminders.
Within one side the sign-offs happen in the order above; the two companies work in parallel.
"""
from dataclasses import dataclass
from datetime import date

import tools
from scenarios import Scenario
from tools import Offer

LAKH = 100_000
CREDIT_DAYS = 30  # DOA-S2: longer credit than this to a medium- or high-risk customer needs the Credit Controller
LEGAL_VALUE = 10 * LAKH  # DOA-S3
DIRECTOR_VALUE = 25 * LAKH  # DOA-S4
DIRECTOR_DISCOUNT = 10.0  # DOA-S4
PURCHASE_MANAGER_VALUE = 2 * LAKH  # DOA-B1
FINANCE_VALUE = 15 * LAKH  # DOA-B0 (requisitions) and DOA-B2

SIGNOFF_ROLES = {"seller": ("credit_controller", "legal_manager", "director"), "buyer": ("purchase_manager", "finance_head")}


@dataclass(frozen=True)
class Limits:
    """The amounts that decide who signs: the numbers above, or a company's own from the Admin page."""
    credit_days: int = CREDIT_DAYS  # DOA-S2
    legal_value: float = LEGAL_VALUE  # DOA-S3
    director_value: float = DIRECTOR_VALUE  # DOA-S4
    director_discount: float = DIRECTOR_DISCOUNT  # DOA-S4
    purchase_manager_value: float = PURCHASE_MANAGER_VALUE  # DOA-B1
    finance_value: float = FINANCE_VALUE  # DOA-B0 and DOA-B2


DEFAULT_LIMITS = Limits()
_IN_FORCE: list = [None]  # a company's own amounts (company_settings.apply); None: the defaults


def use_limits(limits: Limits | None) -> None:
    """Put a company's own sign-off amounts in force from now on; None puts the defaults back."""
    _IN_FORCE[0] = limits


def limits() -> Limits:
    """The sign-off amounts in force."""
    return _IN_FORCE[0] or DEFAULT_LIMITS


def amount(x: float) -> str:
    """A sign-off amount as people say it: Rs 10 lakh, Rs 2.5 lakh."""
    return f"Rs {x / LAKH:g} lakh"


@dataclass(frozen=True)
class Step:
    key: str
    role: str | None  # None: the system does it
    side: str
    needs: tuple
    label: str
    prefix: str  # of the document number


STEPS = (
    Step("purchase_order", None, "buyer", (), "Purchase order issued", "PO"),
    Step("sales_order", None, "seller", ("purchase_order",), "Sales order confirmed", "SO"),
    Step("invoice", "accounts_receivable", "seller", ("sales_order",), "Tax invoice issued", "INV"),
    Step("goods_received", "stores", "buyer", ("purchase_order",), "Goods received and checked (GRN)", "GRN"),
    Step("payment_released", "accounts_payable", "buyer", ("invoice", "goods_received"), "Three-way match done, payment released", "PAY"),
    Step("payment_received", "accounts_receivable", "seller", ("payment_released",), "Payment received", "RCPT"),
)
STEP = {s.key: s for s in STEPS}


def lakh(x: float) -> str:
    return f"Rs {x / LAKH:.2f} lakh"


def _step(role: str, rule: str, reason: str) -> dict:
    return {"role": role, "rule": rule, "reason": reason, "status": "waiting", "by": None, "at": None, "note": ""}


def seller_signoffs(offer: Offer, s: Scenario) -> list[dict]:
    """The seller company's sign-offs for an agreed deal, in order (the Sales Manager's borderline decision is handled before these)."""
    value, lim = tools.revenue(offer), limits()
    out = []
    if s.customer_risk in ("medium", "high") and offer.payment_days > lim.credit_days and offer.advance_percent < 100:
        out.append(_step("credit_controller", "DOA-S2", f"{offer.payment_days} days of credit to a {s.customer_risk}-risk customer "
                                                         f"(more than {lim.credit_days} days needs the Credit Controller)."))
    if value >= lim.legal_value:
        out.append(_step("legal_manager", "DOA-S3",
                         f"The deal is worth {lakh(value)}; a contract of {amount(lim.legal_value)} or more is reviewed by Legal."))
    reasons = []
    if value >= lim.director_value:
        reasons.append(f"the deal is worth {lakh(value)} ({amount(lim.director_value)} or more)")
    if offer.discount_percent >= lim.director_discount:
        reasons.append(f"the discount is {offer.discount_percent:g}% ({lim.director_discount:g}% or more)")
    if reasons:
        out.append(_step("director", "DOA-S4", "The Director signs because " + " and ".join(reasons) + "."))
    return out


def buyer_signoffs(offer: Offer, s: Scenario, finance_head_decided: bool = False) -> list[dict]:
    """The buyer company's sign-offs for an agreed purchase, in order. finance_head_decided: the Finance Head already approved it as a
    borderline purchase (DOA-B2), so it is not asked twice."""
    total, lim = tools.revenue(offer) + s.one_time_fees, limits()
    out = []
    if total >= lim.purchase_manager_value:
        out.append(_step("purchase_manager", "DOA-B1",
                         f"A purchase of {lakh(total)}; {amount(lim.purchase_manager_value)} or more needs the Purchase Manager."))
    if total >= lim.finance_value and not finance_head_decided:
        out.append(_step("finance_head", "DOA-B2",
                         f"A purchase of {lakh(total)}; {amount(lim.finance_value)} or more also needs the Finance Head."))
    return out


def requisition_approvers(budget: float) -> list[str]:
    """DOA-B0: who approves a purchase requisition, in order."""
    return ["purchase_manager"] + (["finance_head"] if budget >= limits().finance_value else [])


def chain_state(chain: list[dict]) -> str:
    """none (nobody needs to sign), waiting, approved or rejected."""
    if not chain:
        return "none"
    if any(step["status"] == "rejected" for step in chain):
        return "rejected"
    return "approved" if all(step["status"] == "approved" for step in chain) else "waiting"


def next_signoff(chain: list[dict]) -> dict | None:
    """The first sign-off still waiting, unless someone already refused."""
    if chain_state(chain) != "waiting":
        return None
    return next(step for step in chain if step["status"] == "waiting")


def doc_number(prefix: str, deal_id: int, on: date) -> str:
    """For example PO/2026/00042: one document of each kind per deal, numbered by the deal."""
    return f"{prefix}/{on.year}/{deal_id:05d}"


def steps_ready(done: dict) -> list[Step]:
    """Fulfilment steps a person can do now: not done yet, and everything they need is done."""
    return [st for st in STEPS if st.role and st.key not in done and all(n in done for n in st.needs)]
