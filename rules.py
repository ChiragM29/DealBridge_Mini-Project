"""Rule checker: policy limits enforced in plain Python.

The numbers here mirror data/seller_policy.txt and data/buyer_policy.txt. The LLM agents
read the text; this file decides. Nothing the AI (or a person) proposes passes unless
check_seller_offer / check_buyer_offer returns an empty list.
"""
from dataclasses import dataclass, field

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


def _check_risk(risk: str) -> None:
    if risk not in RISK_LEVELS:
        raise ValueError(f"risk must be one of {RISK_LEVELS}, got '{risk}'")


def check_seller_offer(
    offer: Offer, unit_cost: float, customer_risk: str, policy: SellerPolicy = SellerPolicy()
) -> list[Violation]:
    """Return every seller-policy rule the offer breaks. An empty list means the offer is allowed."""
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
    policy: BuyerPolicy = BuyerPolicy(),
) -> list[Violation]:
    """Return every buyer-policy rule the offer breaks. An empty list means the offer is allowed."""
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
