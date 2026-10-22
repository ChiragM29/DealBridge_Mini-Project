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
