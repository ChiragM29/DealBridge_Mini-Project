"""What-if calculators (C8): change a term and see the result at once. Pure calculation, no AI.

The seller version shows the real margin and health colour; the buyer version shows the total cost against the
budget. Each side only ever gets its own private figures.
"""
from dataclasses import dataclass

import rules
import tools
from rules import SellerPolicy, seller_policy
from scenarios import Scenario
from scoring import Health, buyer_health, seller_health
from tools import Offer


@dataclass(frozen=True)
class SellerWhatIf:
    offer: Offer
    revenue: float
    profit: float
    margin_percent: float
    waiting_cost: float  # the cost of waiting for payment
    unpaid: float  # still unpaid after the advance
    health: Health
    closest: Offer | None  # the closest offer that passes every seller rule
    closest_margin: float | None


@dataclass(frozen=True)
class BuyerWhatIf:
    offer: Offer
    total_payable: float
    budget_left: float  # negative when over budget
    within_budget: bool
    health: Health
    closest: Offer | None


def _offer(s: Scenario, discount: float, advance: float, days: int, freebies: float) -> Offer:
    return Offer(s.qty, s.list_price, discount, advance, int(days), freebies)


def seller_what_if(s: Scenario, discount: float, advance: float, days: int, freebies: float = 0.0) -> SellerWhatIf:
    o = _offer(s, discount, advance, days, freebies)
    rate = seller_policy().cost_of_capital_percent
    closest = rules.repair_seller_offer(o, s.unit_cost, s.customer_risk)
    return SellerWhatIf(
        offer=o,
        revenue=tools.revenue(o),
        profit=tools.profit(o, s.unit_cost, rate),
        margin_percent=tools.margin_percent(o, s.unit_cost, rate),
        waiting_cost=tools.financing_cost(o, rate),
        unpaid=tools.credit_exposure(o),
        health=seller_health(o, s.unit_cost, s.customer_risk),
        closest=closest,
        closest_margin=tools.margin_percent(closest, s.unit_cost, rate) if closest else None,
    )


def buyer_what_if(s: Scenario, discount: float, advance: float, days: int, freebies: float = 0.0) -> BuyerWhatIf:
    o = _offer(s, discount, advance, days, freebies)
    total = tools.revenue(o) + s.one_time_fees
    return BuyerWhatIf(
        offer=o,
        total_payable=total,
        budget_left=s.budget - total,
        within_budget=total <= s.budget,
        health=buyer_health(o, s.budget, s.vendor_risk, s.one_time_fees),
        closest=rules.repair_buyer_offer(o, s.budget, s.vendor_risk, s.one_time_fees),
    )


def margin_curve(s: Scenario, advance: float, days: int, freebies: float = 0.0, max_discount: float = 20.0,
                 step: float = 0.5) -> list[dict]:
    """Margin and health colour at every discount level, for the chart behind the slider."""
    rows, d = [], 0.0
    while d <= max_discount + 1e-9:
        w = seller_what_if(s, d, advance, days, freebies)
        rows.append({"discount": round(d, 2), "margin": round(w.margin_percent, 2), "color": w.health.color})
        d += step
    return rows
