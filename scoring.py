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


# ------------------------------------------------------------------------------------------- fairness (A5)
# Where an agreed price sits inside the room both policies allow. The lowest price either side's rules accept is the buyer's ideal and
# the highest is the seller's; a fair deal shares the room. The room comes from both sides' private limits (the seller's cost, the buyer's
# budget), so the pages show only a coarse band, never the share itself or the edges of the room.

FAIR_BANDS = ((0.2, "leans strongly to the buyer"), (0.4, "leans to the buyer"), (0.6, "balanced"), (0.8, "leans to the seller"),
              (1.01, "leans strongly to the seller"))


def price_room(s: Scenario) -> tuple[float, float] | None:
    """(lowest, highest) price after discount that some offer passing both sides' rules has. None when no offer passes both."""
    feasible = []
    for d2 in range(0, 41):  # discounts from 0% to 20% in steps of 0.5
        for adv in range(0, 41, 5):
            if any(not rules.check_seller_offer(o := Offer(s.qty, s.list_price, d2 / 2, float(adv), days, 0.0), s.unit_cost, s.customer_risk)
                   and not rules.check_buyer_offer(o, s.budget, s.vendor_risk, s.one_time_fees) for days in range(45, 61, 5)):
                feasible.append(s.qty * s.list_price * (1 - d2 / 200))
                break
    return (min(feasible), max(feasible)) if feasible else None


def fairness(offer: Offer, s: Scenario) -> dict | None:
    """seller_share: 0 = the buyer got all of the room, 1 = the seller did. score: 1 at the middle, 0 at either edge. None without a room."""
    room = price_room(s)
    if room is None:
        return None
    low, high = room
    price = offer.qty * offer.list_price * (1 - offer.discount_percent / 100)
    share = 0.5 if high - low < 0.5 else min(1.0, max(0.0, (price - low) / (high - low)))
    band = next(label for limit, label in FAIR_BANDS if share < limit)
    return {"seller_share": share, "score": 1 - abs(2 * share - 1), "band": band}
