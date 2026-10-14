"""Deterministic money maths for DealBridge.

No AI in this file. Every number must be exactly checkable by hand, because the agents
and the rule checker rely on it. All money is in Indian rupees.
"""
from dataclasses import dataclass

DAYS_IN_YEAR = 365

# How many billing periods fit in one year.
PERIODS_PER_YEAR = {"monthly": 12, "quarterly": 4, "yearly": 1}


@dataclass(frozen=True)
class Offer:
    """One offer on the table: what is sold, at what discount, and on what payment terms."""

    qty: int
    list_price: float  # per unit, before discount
    discount_percent: float = 0.0
    advance_percent: float = 0.0  # share of the deal value paid up front
    payment_days: int = 30  # days after delivery to pay the rest
    freebies_cost: float = 0.0  # total cost to the seller of free items or services

    def __post_init__(self):
        if self.qty <= 0:
            raise ValueError("qty must be positive")
        if self.list_price <= 0:
            raise ValueError("list_price must be positive")
        if not 0 <= self.discount_percent < 100:
            raise ValueError("discount_percent must be from 0 up to (not including) 100")
        if not 0 <= self.advance_percent <= 100:
            raise ValueError("advance_percent must be from 0 to 100")
        if self.payment_days < 0:
            raise ValueError("payment_days cannot be negative")
        if self.freebies_cost < 0:
            raise ValueError("freebies_cost cannot be negative")


# ---------------------------------------------------------------- seller side

def net_unit_price(offer: Offer) -> float:
    """Price per unit after the discount."""
    return offer.list_price * (1 - offer.discount_percent / 100)


def revenue(offer: Offer) -> float:
    """Total the buyer pays for the goods (after discount)."""
    return net_unit_price(offer) * offer.qty


def credit_exposure(offer: Offer) -> float:
    """Amount the seller is waiting to be paid: deal value minus the advance."""
    return revenue(offer) * (1 - offer.advance_percent / 100)


def financing_cost(offer: Offer, annual_rate_percent: float) -> float:
    """Cost of waiting for payment: the unpaid amount, for payment_days, at the annual rate."""
    if annual_rate_percent < 0:
        raise ValueError("annual_rate_percent cannot be negative")
    return credit_exposure(offer) * (annual_rate_percent / 100) * offer.payment_days / DAYS_IN_YEAR


def profit(offer: Offer, unit_cost: float, annual_rate_percent: float) -> float:
    """Real profit: revenue minus goods cost, free items, and the cost of waiting for payment."""
    if unit_cost <= 0:
        raise ValueError("unit_cost must be positive")
    return (
        revenue(offer)
        - unit_cost * offer.qty
        - offer.freebies_cost
        - financing_cost(offer, annual_rate_percent)
    )


def margin_percent(offer: Offer, unit_cost: float, annual_rate_percent: float) -> float:
    """Real profit as a percentage of revenue."""
    return profit(offer, unit_cost, annual_rate_percent) / revenue(offer) * 100


# ----------------------------------------------------------------- buyer side

def annualize(fee: float, billing: str) -> float:
    """Convert a recurring fee quoted per month, quarter or year into a yearly amount."""
    if billing not in PERIODS_PER_YEAR:
        raise ValueError(f"billing must be one of {list(PERIODS_PER_YEAR)}, got '{billing}'")
    return fee * PERIODS_PER_YEAR[billing]


def total_cost(
    unit_price: float,
    qty: int,
    one_time_fees: float = 0.0,
    recurring_fee: float = 0.0,
    billing: str = "yearly",
    years: float = 1,
    tax_percent: float = 0.0,
) -> float:
    """Total cost of a quote over the contract period, so different quotes can be compared fairly.

    recurring_fee is the fee for the whole order per billing period (for example per month).
    """
    if unit_price < 0 or qty <= 0 or one_time_fees < 0 or recurring_fee < 0 or years <= 0 or tax_percent < 0:
        raise ValueError("unit_price, fees and tax cannot be negative; qty and years must be positive")
    base = unit_price * qty + one_time_fees + annualize(recurring_fee, billing) * years
    return base * (1 + tax_percent / 100)
