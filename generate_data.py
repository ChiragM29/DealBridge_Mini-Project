"""Generate realistic made-up data: products, 50 customers and 500 past deals.

The data is fake but follows HIDDEN RULES, so the ML models in later steps have something
real to learn (and we can check that they find it):

  Customer risk   : poor GST filing, late payments and legal cases raise a risk score;
                    the top 20% by score are 'high', the next 30% 'medium', the rest 'low'.
  Payment delay   : a customer's usual delay in days grows with that risk score.
  Winning a deal  : bigger discounts and longer payment terms make a win more likely,
                    a demanded advance makes it less likely, medium firms are slightly easier.

Run:  python generate_data.py      (writes data/customers.csv, products.csv, deals.csv)
"""
from pathlib import Path

import numpy as np
import pandas as pd

from rules import SellerPolicy
from tools import Offer, margin_percent

PRODUCTS = [  # name, unit cost, list price (INR)
    ("Business laptop", 47000, 60000),
    ("Desktop computer", 33500, 42000),
    ("Office printer", 14000, 18000),
    ("Network switch", 19500, 25000),
    ("Server rack unit", 118000, 150000),
    ("UPS 2kVA", 9200, 12000),
    ("Tablet", 23800, 30000),
    ("Projector", 29500, 38000),
]
NAME_START = ["Shree", "Sai", "Kaveri", "Mysore", "Bharat", "Nandi", "Vijaya", "Karnataka",
              "Sri", "Lakshmi", "Ganga", "Surya", "Tunga", "Namma", "Deccan"]
NAME_END = ["Traders", "Enterprises", "Tech", "Solutions", "Stores", "Industries",
            "Distributors", "Systems", "Agencies", "Infotech"]
CITIES = ["Bengaluru", "Mysuru", "Hubballi", "Mangaluru", "Belagavi", "Davanagere", "Kalaburagi", "Shivamogga"]
SECTORS = ["Retail", "Manufacturing", "Education", "Healthcare", "IT services"]
QTY_RANGE = {"micro": (2, 16), "small": (5, 41), "medium": (20, 121)}  # (low, high exclusive)
TURNOVER_LAKH = {"micro": 30, "small": 150, "medium": 800}  # typical yearly turnover
ANCHOR_DATE = pd.Timestamp("2026-01-01")


def make_products() -> pd.DataFrame:
    df = pd.DataFrame(PRODUCTS, columns=["name", "unit_cost", "list_price"])
    df.insert(0, "product_id", range(1, len(df) + 1))
    return df


def make_customers(rng: np.random.Generator, n: int = 50) -> pd.DataFrame:
    size = rng.choice(["micro", "small", "medium"], size=n, p=[0.4, 0.4, 0.2])
    years = rng.integers(1, 31, n)
    gst = np.round(np.clip(rng.beta(5, 2, n), 0.2, 1.0), 2)
    late = rng.poisson(0.5 + 5 * (1 - gst))
    legal = rng.poisson(0.1 + 1.2 * (1 - gst))
    score = 0.45 * (1 - gst) + 0.06 * late + 0.12 * legal - 0.008 * years + rng.normal(0, 0.03, n)

    q50, q80 = np.quantile(score, [0.5, 0.8])
    risk = np.where(score >= q80, "high", np.where(score >= q50, "medium", "low"))
    scaled = (score - score.min()) / (score.max() - score.min())
    delay = np.round(np.clip(2 + 40 * scaled + rng.normal(0, 3, n), 0, None), 1)

    combos = rng.choice(len(NAME_START) * len(NAME_END), size=n, replace=False)
    names = [f"{NAME_START[c // len(NAME_END)]} {NAME_END[c % len(NAME_END)]}" for c in combos]
    turnover = np.array([TURNOVER_LAKH[s] for s in size]) * rng.lognormal(0, 0.4, n)

    return pd.DataFrame({
        "customer_id": range(1, n + 1),
        "name": names,
        "sector": rng.choice(SECTORS, n),
        "size": size,
        "city": rng.choice(CITIES, n),
        "years_in_business": years,
        "annual_turnover_lakh": np.round(turnover, 1),
        "gst_filing_regularity": gst,
        "late_payments_12m": late,
        "legal_cases": legal,
        "avg_delay_days": delay,
        "risk_level": risk,
    })


VENDOR_NAMES = ["Bisle Tech Supplies", "Netravati Business Systems", "Malnad Digital Traders", "Tungabhadra Computers", "Sahyadri Infotech",
                "Kodagu Office Solutions", "Nilgiri IT Distributors", "Chamundi Hardware Hub", "Gomti Enterprise Systems"]
VENDOR_RISKS = ["low"] * 5 + ["medium"] * 3 + ["high"]


def make_vendors(seed: int = 42) -> pd.DataFrame:
    """Nine made-up vendors for multi-vendor negotiation (B4). Each differs from our reference product table in three hidden ways:

      price_factor   its list price against the reference list price (0.94 to 1.08)
      cost_factor    its own unit cost against the reference unit cost (0.93 to 1.02): a low cost leaves room to discount
      fees           a delivery charge and an installation charge, each a share of the vendor's own list value; a vendor with a low list price
                     tends to charge more of them, so the cheapest headline price is often not the cheapest total cost (policy B2)
    """
    rng = np.random.default_rng(seed + 1000)  # its own stream, so the customers, products and deals above do not change
    n = len(VENDOR_NAMES)
    risk = list(rng.permutation(VENDOR_RISKS))
    price = np.round(rng.uniform(0.94, 1.08, n), 2)
    cost = np.round(rng.uniform(0.93, 1.02, n), 2)
    fee_level = np.clip((1.08 - price) / 0.14 + rng.normal(0, 0.2, n), 0.0, 1.0)  # 1 = the highest fees
    delivery = np.round(fee_level * 3.0, 1)
    install = np.round(fee_level * 2.0 * rng.uniform(0.5, 1.0, n), 1)
    return pd.DataFrame({
        "vendor_id": range(1, n + 1), "name": VENDOR_NAMES, "city": rng.choice(CITIES, n), "risk_level": risk,
        "price_factor": price, "cost_factor": cost, "delivery_fee_percent": delivery, "install_fee_percent": install,
        "years_trading": rng.integers(2, 26, n),
    })


def _sigmoid(z: float) -> float:
    return 1 / (1 + np.exp(-z))


# The generator's TRUE rule for whether a customer accepts, in log-odds. Models never see these numbers; they are
# kept here so tests and evaluations can check what a model found, and score pricing decisions against the truth.
WIN_INTERCEPT = -6 / 2.5
WIN_COEFFICIENTS = {"discount_percent": 1 / 2.5, "payment_days": 0.01, "advance_percent": -0.015,
                    "size_small": 0.0, "size_medium": 0.3}


def win_probability(discount_percent: float, payment_days: float, advance_percent: float, size: str) -> float:
    """The true chance that a customer of this size accepts an offer with these terms."""
    c = WIN_COEFFICIENTS
    z = (WIN_INTERCEPT + c["discount_percent"] * discount_percent + c["payment_days"] * payment_days
         + c["advance_percent"] * advance_percent + (c["size_medium"] if size == "medium" else 0.0)
         + (c["size_small"] if size == "small" else 0.0))
    return float(_sigmoid(z))


def make_deals(rng: np.random.Generator, customers: pd.DataFrame, products: pd.DataFrame, n: int = 500) -> pd.DataFrame:
    rate = SellerPolicy().cost_of_capital_percent
    rows = []
    for _ in range(n):
        c = customers.iloc[int(rng.integers(len(customers)))]
        p = products.iloc[int(rng.integers(len(products)))]
        low, high = QTY_RANGE[c["size"]]
        qty = int(rng.integers(low, high))
        discount = int(rng.integers(0, 19))
        advance = int(rng.choice([0, 10, 20, 30]))
        days = int(rng.choice([0, 15, 30, 45, 60, 90]))
        value = qty * p["list_price"] * (1 - discount / 100)
        freebies = round(value * float(rng.choice([0, 0, 0, 0.01, 0.02, 0.03])))

        offer = Offer(qty, p["list_price"], discount, advance, days, freebies)
        margin = margin_percent(offer, p["unit_cost"], rate)

        won = rng.random() < win_probability(discount, days, advance, c["size"])
        days_late = round(max(0.0, rng.normal(c["avg_delay_days"], 4)), 1) if won else None

        rows.append({
            "customer_id": int(c["customer_id"]),
            "product_id": int(p["product_id"]),
            "created": (ANCHOR_DATE - pd.Timedelta(days=int(rng.integers(0, 730)))).date().isoformat(),
            "qty": qty,
            "list_price": p["list_price"],
            "unit_cost": p["unit_cost"],
            "discount_percent": discount,
            "advance_percent": advance,
            "payment_days": days,
            "freebies_cost": freebies,
            "margin_percent": round(margin, 2),
            "status": "won" if won else "lost",
            "days_late": days_late,
        })

    deals = pd.DataFrame(rows).sort_values("created", kind="stable").reset_index(drop=True)
    deals.insert(0, "deal_id", range(1, len(deals) + 1))
    return deals


def generate(seed: int = 42, n_customers: int = 50, n_deals: int = 500):
    rng = np.random.default_rng(seed)
    products = make_products()
    customers = make_customers(rng, n_customers)
    deals = make_deals(rng, customers, products, n_deals)
    return customers, products, deals


def main(out_dir: str = "data") -> None:
    customers, products, deals = generate()
    out = Path(out_dir)
    out.mkdir(exist_ok=True)
    customers.to_csv(out / "customers.csv", index=False)
    products.to_csv(out / "products.csv", index=False)
    deals.to_csv(out / "deals.csv", index=False)
    vendors = make_vendors()
    vendors.to_csv(out / "vendors.csv", index=False)
    print(f"Wrote {len(customers)} customers, {len(products)} products, {len(deals)} deals and {len(vendors)} vendors to {out}/")
    print("Risk mix:", customers["risk_level"].value_counts().to_dict())
    print("Win rate:", round((deals["status"] == "won").mean(), 2))


if __name__ == "__main__":
    main()
