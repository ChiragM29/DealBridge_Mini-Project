"""Deal health (green / yellow / red) and approval status.

This turns the rule checker's list of broken rules into the three outcomes the handbooks describe:
  Seller (S8 to S10): green = safe, auto-approved; yellow = borderline, the Sales Manager decides;
                      red = risky, blocked with a safer offer suggested.
  Buyer  (B5 to B7):  green = safe; yellow = the vendor needs Finance Head approval; red = blocked.
"""
from dataclasses import dataclass

import rules
from rules import BuyerPolicy, SellerPolicy
from scenarios import Scenario
from tools import Offer

RED_SELLER_RULES = {"min_margin", "max_payment_days", "required_advance", "credit_exposure"}  # S1, S4, S6, S7
YELLOW_SELLER_RULES = {"max_discount", "max_freebies"}  # S2, S3
SEVERITY = {"green": 0, "yellow": 1, "red": 2}


@dataclass(frozen=True)
class Health:
    color: str  # green, yellow or red
    reasons: tuple  # plain-language reasons
    approver: str | None = None  # who must decide when the colour is yellow


@dataclass(frozen=True)
class Approval:
    side: str  # seller or buyer
    health: Health
    status: str  # auto_approved, needs_manager or blocked
    suggestion: Offer | None = None  # a safer offer, when blocked


def seller_health(offer: Offer, unit_cost: float, customer_risk: str, policy: SellerPolicy = SellerPolicy()) -> Health:
    broken = rules.check_seller_offer(offer, unit_cost, customer_risk, policy)
    ids = {v.rule for v in broken}
    if ids & RED_SELLER_RULES:
        return Health("red", tuple(v.message for v in broken))
    if ids:  # only S2 and/or S3
        return Health("yellow", tuple(v.message for v in broken), "Sales Manager")
    if customer_risk == "high":
        return Health("yellow", ("All rules are met, but the customer is high risk, so the Sales Manager decides.",),
                      "Sales Manager")
    return Health("green", ("All seller rules are met.",))


def buyer_health(offer: Offer, budget: float, vendor_risk: str, one_time_fees: float = 0.0,
                 policy: BuyerPolicy = BuyerPolicy()) -> Health:
    broken = rules.check_buyer_offer(offer, budget, vendor_risk, one_time_fees, policy)
    if broken:
        return Health("red", tuple(v.message for v in broken))
    if vendor_risk == "medium":
        return Health("yellow", ("The vendor has medium risk, so the Finance Head must approve (B5).",), "Finance Head")
    return Health("green", ("All buyer rules are met.",))


def side_health(side: str, offer: Offer, s: Scenario) -> Health:
    if side == "seller":
        return seller_health(offer, s.unit_cost, s.customer_risk)
    if side == "buyer":
        return buyer_health(offer, s.budget, s.vendor_risk, s.one_time_fees)
    raise ValueError("side must be 'seller' or 'buyer'")


def is_borderline_for_seller(offer: Offer, s: Scenario) -> bool:
    """True when the only broken seller rules are S2 and/or S3, so the Sales Manager could approve it (S9)."""
    ids = {v.rule for v in rules.check_seller_offer(offer, s.unit_cost, s.customer_risk)}
    return bool(ids) and ids <= YELLOW_SELLER_RULES


def approval(side: str, offer: Offer, s: Scenario) -> Approval:
    health = side_health(side, offer, s)
    if health.color == "green":
        return Approval(side, health, "auto_approved")
    if health.color == "yellow":
        return Approval(side, health, "needs_manager")
    fixed = (rules.repair_seller_offer(offer, s.unit_cost, s.customer_risk) if side == "seller"
             else rules.repair_buyer_offer(offer, s.budget, s.vendor_risk, s.one_time_fees))
    return Approval(side, health, "blocked", fixed)


def worst_color(*colors: str) -> str:
    return max(colors, key=SEVERITY.__getitem__)


def deal_color(offer: Offer, s: Scenario) -> str:
    """One colour for the whole deal: the worse of the seller's and the buyer's view."""
    return worst_color(side_health("seller", offer, s).color, side_health("buyer", offer, s).color)
