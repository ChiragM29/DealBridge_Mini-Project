"""Rule checker: policy limits enforced in plain Python.

The numbers here mirror data/seller_policy.txt and data/buyer_policy.txt. The LLM agents
read the text; this file decides. Nothing the AI (or a person) proposes passes unless
check_seller_offer / check_buyer_offer returns an empty list.

Those handbook numbers are the defaults. A company can set its own on the Admin page (company_settings.py); from then on every
check, every AI move and every score uses the rules in force (seller_policy / buyer_policy), unless a policy is passed in.
"""
import math
from dataclasses import dataclass, field, replace

import tools
from tools import Offer

RISK_LEVELS = ("low", "medium", "high")


def inr(amount: float) -> str:
    return f"Rs {amount:,.0f}"


@dataclass(frozen=True)
class Violation:
    rule: str  # short id, e.g. "min_margin"
    message: str  # plain-language explanation shown to the user


@dataclass(frozen=True)
class SellerPolicy:
    min_margin_percent: float = 10.0  # S1
    max_discount_percent: float = 12.0  # S2
    max_freebies_percent: float = 2.0  # S3
    max_payment_days: int = 60  # S4
    cost_of_capital_percent: float = 12.0  # S5
    required_advance_percent: dict = field(default_factory=lambda: {"low": 0.0, "medium": 15.0, "high": 30.0})  # S6
    max_credit_exposure: dict = field(default_factory=lambda: {"low": 5_000_000.0, "medium": 2_500_000.0, "high": 1_000_000.0})  # S7


@dataclass(frozen=True)
class BuyerPolicy:
    min_payment_days: int = 45  # B3
    max_advance_percent: float = 20.0  # B4
    blocked_vendor_risk: tuple = ("high",)  # B5


DEFAULT_SELLER, DEFAULT_BUYER = SellerPolicy(), BuyerPolicy()
_IN_FORCE: dict = {"seller": None, "buyer": None}  # a company's own rules (company_settings.apply); None: the defaults above


def use_policies(seller: SellerPolicy | None = None, buyer: BuyerPolicy | None = None) -> None:
    """Put a company's own rules in force for every check from now on; None puts the handbook's defaults back."""
    _IN_FORCE["seller"], _IN_FORCE["buyer"] = seller, buyer


def seller_policy() -> SellerPolicy:
    """The selling company's rules in force."""
    return _IN_FORCE["seller"] or DEFAULT_SELLER


def buyer_policy() -> BuyerPolicy:
    """The buying company's rules in force."""
    return _IN_FORCE["buyer"] or DEFAULT_BUYER


def in_force_note(side: str) -> str:
    """For the AIs' prompts: the company's own limits when they differ from the handbook's, so that a number in a handbook excerpt
    cannot mislead the model (the rule checker enforces these limits either way). Empty while the handbook's defaults are in force."""
    head = "LIMITS IN FORCE NOW (set by the company; where an excerpt gives another number, these apply): "
    if side == "seller":
        p = seller_policy()
        if p == DEFAULT_SELLER:
            return ""
        advance = ", ".join(f"{r} risk {p.required_advance_percent[r]:g}%" for r in RISK_LEVELS)
        credit = ", ".join(f"{r} risk {inr(p.max_credit_exposure[r])}" for r in RISK_LEVELS)
        return (head + f"S1 margin at least {p.min_margin_percent:g}%; S2 discount at most {p.max_discount_percent:g}%; "
                f"S3 free items at most {p.max_freebies_percent:g}% of the deal value; S4 payment within {p.max_payment_days} days; "
                f"S5 cost of capital {p.cost_of_capital_percent:g}% a year; S6 advance at least: {advance}; S7 credit limit: {credit}.")
    p = buyer_policy()
    if p == DEFAULT_BUYER:
        return ""
    blocked = ", ".join(p.blocked_vendor_risk) or "none"
    return (head + f"B3 payment period at least {p.min_payment_days} days; B4 advance at most {p.max_advance_percent:g}%; "
            f"B5 risk levels of vendors we do not buy from: {blocked}.")


def _check_risk(risk: str) -> None:
    if risk not in RISK_LEVELS:
        raise ValueError(f"risk must be one of {RISK_LEVELS}, got '{risk}'")


def check_seller_offer(
    offer: Offer, unit_cost: float, customer_risk: str, policy: SellerPolicy | None = None
) -> list[Violation]:
    """Return every seller-policy rule the offer breaks. An empty list means the offer is allowed."""
    policy = policy or seller_policy()
    _check_risk(customer_risk)
    found: list[Violation] = []

    if offer.discount_percent > policy.max_discount_percent:
        found.append(Violation(
            "max_discount",
            f"Discount {offer.discount_percent:g}% is above the {policy.max_discount_percent:g}% maximum (S2).",
        ))

    margin = tools.margin_percent(offer, unit_cost, policy.cost_of_capital_percent)
    if margin < policy.min_margin_percent:
        found.append(Violation(
            "min_margin",
            f"Margin is {margin:.1f}%, below the {policy.min_margin_percent:g}% minimum (S1).",
        ))

    deal_value = tools.revenue(offer)
    if offer.freebies_cost > deal_value * policy.max_freebies_percent / 100:
        found.append(Violation(
            "max_freebies",
            f"Free items cost {inr(offer.freebies_cost)}, above {policy.max_freebies_percent:g}% of the deal value (S3).",
        ))

    if offer.payment_days > policy.max_payment_days:
        found.append(Violation(
            "max_payment_days",
            f"Payment period {offer.payment_days} days is longer than the {policy.max_payment_days}-day maximum (S4).",
        ))

    need_advance = policy.required_advance_percent[customer_risk]
    if offer.advance_percent < need_advance:
        found.append(Violation(
            "required_advance",
            f"A {customer_risk}-risk customer must pay at least {need_advance:g}% in advance; offer has {offer.advance_percent:g}% (S6).",
        ))

    exposure = tools.credit_exposure(offer)
    limit = policy.max_credit_exposure[customer_risk]
    if exposure > limit:
        found.append(Violation(
            "credit_exposure",
            f"Unpaid amount {inr(exposure)} is above the {inr(limit)} limit for a {customer_risk}-risk customer (S7).",
        ))

    return found


def check_buyer_offer(
    offer: Offer,
    budget: float,
    vendor_risk: str,
    one_time_fees: float = 0.0,
    policy: BuyerPolicy | None = None,
) -> list[Violation]:
    """Return every buyer-policy rule the offer breaks. An empty list means the offer is allowed."""
    policy = policy or buyer_policy()
    _check_risk(vendor_risk)
    found: list[Violation] = []

    total = tools.revenue(offer) + one_time_fees
    if total > budget:
        found.append(Violation(
            "budget", f"Total cost {inr(total)} is above the budget of {inr(budget)} (B1).",
        ))

    if offer.payment_days < policy.min_payment_days:
        found.append(Violation(
            "min_payment_days",
            f"Payment period {offer.payment_days} days is shorter than the {policy.min_payment_days}-day minimum (B3).",
        ))

    if offer.advance_percent > policy.max_advance_percent:
        found.append(Violation(
            "max_advance",
            f"Advance {offer.advance_percent:g}% is above the {policy.max_advance_percent:g}% maximum (B4).",
        ))

    if vendor_risk in policy.blocked_vendor_risk:
        found.append(Violation("vendor_risk", f"Vendor risk is {vendor_risk}; we do not buy from such vendors (B5)."))

    return found


# ------------------------------------------------------------------- repair
# When an offer breaks a rule, these functions move it to the closest allowed offer.
# They are used as a hint for the agents and as the safe fallback when the LLM keeps failing.

def repair_seller_offer(
    offer: Offer, unit_cost: float, customer_risk: str, policy: SellerPolicy | None = None
) -> Offer | None:
    """Closest offer that passes every seller rule, or None if no such offer exists."""
    policy = policy or seller_policy()
    _check_risk(customer_risk)
    o = offer
    for _ in range(400):
        problems = {v.rule for v in check_seller_offer(o, unit_cost, customer_risk, policy)}
        if not problems:
            return o
        if "max_discount" in problems:
            o = replace(o, discount_percent=policy.max_discount_percent)
        elif "max_payment_days" in problems:
            o = replace(o, payment_days=policy.max_payment_days)
        elif "required_advance" in problems:
            o = replace(o, advance_percent=policy.required_advance_percent[customer_risk])
        elif "max_freebies" in problems:
            o = replace(o, freebies_cost=float(math.floor(tools.revenue(o) * policy.max_freebies_percent / 100)))
        elif "credit_exposure" in problems:
            limit = policy.max_credit_exposure[customer_risk]
            needed = math.ceil(100 * (1 - limit / tools.revenue(o)))
            o = replace(o, advance_percent=min(100.0, max(o.advance_percent, float(needed))))
        elif "min_margin" in problems:
            if o.freebies_cost > 0:  # extras are optional; the discount is what the buyer cares about most
                o = replace(o, freebies_cost=0.0)
            elif o.discount_percent > 0:
                o = replace(o, discount_percent=max(0.0, o.discount_percent - 0.5))
            elif o.payment_days > 0:
                o = replace(o, payment_days=max(0, o.payment_days - 5))
            elif o.advance_percent < 100:
                o = replace(o, advance_percent=min(100.0, o.advance_percent + 5))
            else:
                return None
    return None


def repair_buyer_offer(
    offer: Offer,
    budget: float,
    vendor_risk: str,
    one_time_fees: float = 0.0,
    policy: BuyerPolicy | None = None,
    max_discount_ask: float = 40.0,
) -> Offer | None:
    """Closest offer that passes every buyer rule, or None (blocked vendor, or budget out of reach)."""
    policy = policy or buyer_policy()
    _check_risk(vendor_risk)
    if vendor_risk in policy.blocked_vendor_risk:
        return None
    o = replace(
        offer,
        payment_days=max(offer.payment_days, policy.min_payment_days),
        advance_percent=min(offer.advance_percent, policy.max_advance_percent),
    )
    if tools.revenue(o) + one_time_fees > budget:
        room = budget - one_time_fees
        if room <= 0:
            return None
        ask = math.ceil(2 * 100 * (1 - room / (o.qty * o.list_price))) / 2
        if ask > max_discount_ask or ask >= 100:
            return None
        o = replace(o, discount_percent=max(o.discount_percent, ask))
    return o if not check_buyer_offer(o, budget, vendor_risk, one_time_fees, policy) else None
