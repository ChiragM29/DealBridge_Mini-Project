"""Deal scenarios: who is buying what, and the private limits each side holds."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from generate_data import QTY_RANGE


@dataclass(frozen=True)
class Scenario:
    customer_name: str
    customer_risk: str  # seller's view of the buyer: low, medium or high
    product_name: str
    qty: int
    list_price: float  # per unit
    unit_cost: float  # SELLER SECRET
    budget: float  # BUYER SECRET
    vendor_risk: str = "low"  # buyer's view of the seller
    one_time_fees: float = 0.0
    deal_id: int | None = None

    @property
    def list_value(self) -> float:
        return self.qty * self.list_price


@dataclass(frozen=True)
class VendorQuote:
    """One vendor's side of a multi-vendor purchase: its own list price, cost, risk and fees, as an ordinary Scenario."""

    vendor_id: int
    vendor_name: str
    scenario: Scenario

    @property
    def total_at_list(self) -> float:
        """What the vendor's quotation costs with no discount: list value plus its one-time fees (B2)."""
        return self.scenario.list_value + self.scenario.one_time_fees


@dataclass(frozen=True)
class MultiScenario:
    """One purchase, quoted by several vendors at once (B4). The budget and the buyer are the same for every vendor."""

    customer_name: str
    customer_risk: str
    product_name: str
    qty: int
    budget: float  # BUYER SECRET
    quotes: tuple  # of VendorQuote
    deal_id: int | None = None

    def quote(self, vendor_id: int) -> VendorQuote:
        return next(q for q in self.quotes if q.vendor_id == vendor_id)


def vendor_scenario(vendor, customer_name: str, customer_risk: str, product_name: str, qty: int, list_price: float, unit_cost: float,
                    budget: float, deal_id: int | None = None) -> VendorQuote:
    """The deal as one vendor sees it: the reference list price and cost scaled by the vendor's own factors, plus its fees."""
    own_list = round(list_price * float(vendor["price_factor"]), -2)
    fees = round(own_list * qty * (float(vendor["delivery_fee_percent"]) + float(vendor["install_fee_percent"])) / 100, -2)
    sc = Scenario(customer_name, customer_risk, product_name, qty, own_list, round(unit_cost * float(vendor["cost_factor"]), -2), float(budget),
                  vendor["risk_level"], fees, deal_id)
    return VendorQuote(int(vendor["vendor_id"]), str(vendor["name"]), sc)


def make_multi_scenario(customer_name: str, customer_risk: str, product_name: str, qty: int, list_price: float, unit_cost: float, budget: float,
                        vendors, deal_id: int | None = None) -> MultiScenario:
    """vendors: rows of data/vendors.csv (a DataFrame or a list of dicts)."""
    rows = vendors.to_dict("records") if hasattr(vendors, "to_dict") else list(vendors)
    quotes = tuple(vendor_scenario(v, customer_name, customer_risk, product_name, qty, list_price, unit_cost, budget, deal_id) for v in rows)
    return MultiScenario(customer_name, customer_risk, product_name, qty, float(budget), quotes, deal_id)


def load_multi_scenarios(n: int, seed: int = 0, data_dir: str = "data", vendors_per_deal: int = 3) -> list[MultiScenario]:
    """n random purchases, each quoted by vendors_per_deal vendors drawn from data/vendors.csv.

    The budget is 93% to 102% of the lowest total cost at list price among the quoting vendors (what a buyer who has seen the quotations would
    approve), so the cheapest vendor usually needs a discount and some vendors cannot be agreed with inside the buyer's rules. High-risk vendors are
    included on purpose: the buyer's policy forbids them (B5), and the cheapest vendor is sometimes one of them.
    """
    customers = pd.read_csv(f"{data_dir}/customers.csv")
    products = pd.read_csv(f"{data_dir}/products.csv")
    vendors = pd.read_csv(f"{data_dir}/vendors.csv")
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        c = customers.iloc[int(rng.integers(len(customers)))]
        p = products.iloc[int(rng.integers(len(products)))]
        low, high = QTY_RANGE[c["size"]]
        qty = int(rng.integers(low, high))
        chosen = vendors.iloc[sorted(rng.choice(len(vendors), size=vendors_per_deal, replace=False))]
        share = float(rng.uniform(0.93, 1.02))
        args = (c["name"], c["risk_level"], p["name"], qty, float(p["list_price"]), float(p["unit_cost"]))
        cheapest = min(q.total_at_list for q in make_multi_scenario(*args, 1.0, chosen).quotes)
        out.append(make_multi_scenario(*args, round(cheapest * share, -3), chosen, i + 1))
    return out


def load_scenarios(n: int, seed: int = 0, data_dir: str = "data") -> list[Scenario]:
    """n random scenarios built from the seed customers and products.

    The buyer's budget is 86% to 100% of the list value, so some deals can be agreed
    inside both policies and some cannot.
    """
    customers = pd.read_csv(f"{data_dir}/customers.csv")
    products = pd.read_csv(f"{data_dir}/products.csv")
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        c = customers.iloc[int(rng.integers(len(customers)))]
        p = products.iloc[int(rng.integers(len(products)))]
        low, high = QTY_RANGE[c["size"]]
        qty = int(rng.integers(low, high))
        budget = round(qty * p["list_price"] * float(rng.uniform(0.86, 1.0)), -3)
        out.append(Scenario(
            customer_name=c["name"], customer_risk=c["risk_level"], product_name=p["name"], qty=qty,
            list_price=float(p["list_price"]), unit_cost=float(p["unit_cost"]), budget=float(budget),
            deal_id=i + 1,
        ))
    return out
