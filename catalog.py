"""The lists each company keeps on the Admin page: the selling company's products and customers, and the buying company's vendors.

A row can be added or changed on the page, or many at once from an Excel or CSV file (sheets.py): a file row whose name is already in
the list changes that row, and any other row is added. Every value is checked first, and an import is all or nothing: if one row is
wrong, nothing is written and the page lists each wrong row with the reason. A product or customer that a deal or a requisition
already uses is never deleted, because that history would lose it; it can still be changed. Deals keep the names and prices they were
agreed with (the negotiation stores its own copy), so a change counts for new deals only.
"""
import re
import sqlite3
from dataclasses import dataclass

import company_settings

RISKS = ("low", "medium", "high")
SIZES = ("micro", "small", "medium")


@dataclass(frozen=True)
class Col:
    key: str
    label: str  # on the page and in the Excel header
    kind: str  # text, money, number, whole, share or choice
    low: float = 0.0
    high: float = 1e12
    choices: tuple = ()
    required: bool = True
    longest: int = 80
    hint: str = ""


@dataclass(frozen=True)
class Catalog:
    kind: str
    table: str
    id_col: str
    side: str  # whose list it is
    title: str
    cols: tuple
    used_by: tuple = ()  # (table, column) that refer to a row: such a row is never deleted


LISTS = {
    "products": Catalog("products", "products", "product_id", "seller", "Products", (
        Col("name", "Product", "text"),
        Col("unit_cost", "Unit cost (Rs)", "money", 1, 1e9, hint="What one unit costs us. Private: the buyer never sees it."),
        Col("list_price", "List price (Rs)", "money", 1, 1e9, hint="The price per unit before any discount."),
        Col("hsn", "HSN code", "text", required=False, longest=8, hint="Printed on the GST invoice, for example 8471."),
    ), used_by=(("deals", "product_id"), ("requisitions", "product_id"))),
    "customers": Catalog("customers", "customers", "customer_id", "seller", "Customers", (
        Col("name", "Company", "text"),
        Col("sector", "Sector", "text", required=False),
        Col("size", "Size", "choice", choices=SIZES),
        Col("city", "City", "text", longest=60),
        Col("years_in_business", "Years in business", "whole", 0, 200),
        Col("annual_turnover_lakh", "Annual turnover (Rs lakh)", "number", 0, 1e7),
        Col("gst_filing_regularity", "GST returns filed on time", "share", 0, 1, hint="As a share: 0.87 or 87%."),
        Col("late_payments_12m", "Late payments in 12 months", "whole", 0, 1000),
        Col("legal_cases", "Legal cases", "whole", 0, 1000),
        Col("avg_delay_days", "Average payment delay (days)", "number", 0, 365),
        Col("risk_level", "Risk level", "choice", choices=RISKS, hint="Decides the advance (S6) and the credit limit (S7)."),
    ), used_by=(("deals", "customer_id"), ("requisitions", "customer_id"))),
    "vendors": Catalog("vendors", "vendors", "vendor_id", "buyer", "Vendors", (
        Col("name", "Vendor", "text"),
        Col("city", "City", "text", required=False, longest=60),
        Col("risk_level", "Risk level", "choice", choices=RISKS, hint="High-risk vendors are blocked (B5); medium-risk ones need the Finance Head."),
        Col("price_factor", "Price level", "number", 0.5, 2.0, hint="Their list price against the usual one: 1.02 is 2% dearer."),
        Col("cost_factor", "Cost level", "number", 0.3, 2.0, required=False,
            hint="For the vendor comparison's simulation only: their own cost against the usual one. Left empty: the same as the price level."),
        Col("delivery_fee_percent", "Delivery fee (%)", "number", 0, 25),
        Col("install_fee_percent", "Installation fee (%)", "number", 0, 25),
        Col("years_trading", "Years trading", "whole", 0, 200, required=False),
    )),
}


def get(kind: str) -> Catalog:
    if kind not in LISTS:
        raise KeyError(f"There is no list called {kind}.")
    return LISTS[kind]


def _key(header: str) -> str:
    """A header as written in a file, made comparable: 'List price (Rs)' -> 'list_price'."""
    return re.sub(r"[^a-z0-9]+", "_", re.sub(r"\(.*?\)", "", str(header).lower())).strip("_")


ALIASES = {"product": "name", "product_name": "name", "company": "name", "customer": "name", "vendor": "name", "vendor_name": "name",
           "hsn_code": "hsn", "cost": "unit_cost", "price": "list_price", "risk": "risk_level", "turnover": "annual_turnover_lakh",
           "annual_turnover": "annual_turnover_lakh", "gst_returns_filed_on_time": "gst_filing_regularity", "years": "years_in_business",
           "late_payments": "late_payments_12m", "late_payments_in_12_months": "late_payments_12m",
           "average_payment_delay": "avg_delay_days", "delivery_fee": "delivery_fee_percent", "installation_fee": "install_fee_percent",
           "price_level": "price_factor", "cost_level": "cost_factor"}


# ------------------------------------------------------------------------------------------------ one value, one row

def _value(col: Col, raw):
    """The value as stored, or ValueError with the column's label in the message. None: left empty."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        if col.required:
            raise ValueError(f"{col.label} is needed.")
        return None
    if col.kind == "text":
        v = str(raw).strip()
        if isinstance(raw, float) and raw.is_integer():
            v = str(int(raw))  # an HSN code that a spreadsheet stored as a number
        if len(v) > col.longest:
            raise ValueError(f"{col.label} is too long: at most {col.longest} characters.")
        if any(ch in v for ch in "<>"):
            raise ValueError(f"{col.label} cannot contain < or >.")
        if col.key == "hsn" and not re.fullmatch(r"\d{4}(\d{2}){0,2}", v):
            raise ValueError("HSN code should be 4, 6 or 8 digits.")
        return v
    if col.kind == "choice":
        v = str(raw).strip().lower()
        if v not in col.choices:
            raise ValueError(f"{col.label} must be one of: {', '.join(col.choices)}.")
        return v
    text = str(raw).strip().replace(",", "").replace("Rs.", "").replace("Rs", "").replace("₹", "").strip()
    percent = text.endswith("%")
    try:
        x = float(text.rstrip("%").strip())
    except ValueError:
        raise ValueError(f"{col.label}: '{raw}' is not a number.")
    if col.kind == "share" and (percent or x > 1):
        x = x / 100  # 87% or 87 means 0.87
    if x != x or not col.low <= x <= col.high:
        raise ValueError(f"{col.label} must be between {col.low:,g} and {col.high:,g}.")
    if col.kind == "whole":
        if not x.is_integer():
            raise ValueError(f"{col.label} must be a whole number.")
        return int(x)
    return round(x, 2) if col.kind == "money" else round(x, 4)


def check(kind: str, values: dict) -> dict:
    """One row from the page or a file, checked and in the form it is stored. Raises ValueError with every problem found."""
    cat = get(kind)
    out, problems = {}, []
    for col in cat.cols:
        try:
            out[col.key] = _value(col, values.get(col.key))
        except ValueError as err:
            problems.append(str(err))
    if problems:
        raise ValueError(" ".join(problems))
    if kind == "products" and out["list_price"] <= out["unit_cost"]:
        raise ValueError("List price must be more than the unit cost, or every sale loses money.")
    if kind == "products":
        out["hsn"] = out["hsn"] or ""
    if kind == "customers":
        out["sector"] = out["sector"] or ""
    if kind == "vendors":
        out["city"] = out["city"] or ""
        out["cost_factor"] = out["cost_factor"] if out["cost_factor"] is not None else out["price_factor"]
    return out


# ------------------------------------------------------------------------------------------------ the list

def rows(con: sqlite3.Connection, kind: str) -> list[dict]:
    """Every row, by name, with how many deals and requisitions use it."""
    cat = get(kind)
    keys = ", ".join(c.key for c in cat.cols)
    out = []
    for r in con.execute(f"SELECT {cat.id_col} AS id, {keys} FROM {cat.table} ORDER BY name COLLATE NOCASE"):
        row = dict(r)
        row["used"] = _uses(con, cat, row["id"])
        out.append(row)
    return out


def _uses(con, cat: Catalog, row_id: int) -> int:
    return sum(con.execute(f"SELECT COUNT(*) FROM {table} WHERE {column} = ?", (row_id,)).fetchone()[0] for table, column in cat.used_by)


def _same_name(con, cat: Catalog, name: str, row_id: int | None = None) -> int | None:
    row = con.execute(f"SELECT {cat.id_col} FROM {cat.table} WHERE lower(name) = lower(?)", (name,)).fetchone()
    return row[0] if row and row[0] != row_id else None


def add(con, kind: str, values: dict) -> int:
    cat, v = get(kind), check(kind, values)
    if _same_name(con, cat, v["name"]) is not None:
        raise ValueError(f"{v['name']} is already in the list.")
    cols = list(v)
    cur = con.execute(f"INSERT INTO {cat.table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [v[c] for c in cols])
    con.commit()
    company_settings.touch(con)
    return cur.lastrowid


def update(con, kind: str, row_id: int, values: dict) -> None:
    cat, v = get(kind), check(kind, values)
    if con.execute(f"SELECT 1 FROM {cat.table} WHERE {cat.id_col} = ?", (row_id,)).fetchone() is None:
        raise KeyError(f"There is no such row in {cat.title.lower()}.")
    if _same_name(con, cat, v["name"], row_id) is not None:
        raise ValueError(f"{v['name']} is already in the list.")
    con.execute(f"UPDATE {cat.table} SET {', '.join(f'{c} = ?' for c in v)} WHERE {cat.id_col} = ?", [*v.values(), row_id])
    con.commit()
    company_settings.touch(con)


def delete(con, kind: str, row_id: int) -> str:
    """Delete a row nothing uses; returns its name."""
    cat = get(kind)
    row = con.execute(f"SELECT name FROM {cat.table} WHERE {cat.id_col} = ?", (row_id,)).fetchone()
    if row is None:
        raise KeyError(f"There is no such row in {cat.title.lower()}.")
    used = _uses(con, cat, row_id)
    if used:
        raise ValueError(f"{row[0]} is used by {used} deal{'s' if used != 1 else ''} or requisition{'s' if used != 1 else ''}, "
                         "so it stays in the list. You can still change it.")
    if kind == "customers" and company_settings.buyer_company_id(con) == row_id:
        raise ValueError(f"{row[0]} is the buying company itself, so it stays in the list.")
    con.execute(f"DELETE FROM {cat.table} WHERE {cat.id_col} = ?", (row_id,))
    con.commit()
    company_settings.touch(con)
    return row[0]


# ------------------------------------------------------------------------------------------------ files

def import_rows(con, kind: str, file_rows: list[dict], write: bool) -> dict:
    """Check every row of a file against the list. write=False only reports what would happen; write=True also saves it, and only
    when no row has a problem (all or nothing)."""
    cat = get(kind)
    known = {c.key for c in cat.cols}
    headers = list(file_rows[0]) if file_rows else []
    mapping = {}
    for h in headers:
        k = _key(h)
        k = k if k in known else ALIASES.get(k, k)
        if k in known and k not in mapping.values():
            mapping[h] = k
    missing = [c.label for c in cat.cols if c.required and c.key not in mapping.values()]
    if missing:
        return {"ok": False, "added": 0, "changed": 0, "same": 0, "errors": [{"row": 1, "message": "Columns missing: " + ", ".join(missing) + "."}],
                "ignored": [h for h in headers if h not in mapping], "rows": []}
    existing = {r["name"].lower(): r for r in rows(con, kind)}
    seen, errors, plan = {}, [], []
    for n, raw in enumerate(file_rows, start=2):  # row 1 is the header
        try:
            v = check(kind, {mapping[h]: raw.get(h) for h in mapping})
        except ValueError as err:
            errors.append({"row": n, "message": str(err)})
            continue
        name = v["name"].lower()
        if name in seen:
            errors.append({"row": n, "message": f"{v['name']} is also in row {seen[name]}."})
            continue
        seen[name] = n
        old = existing.get(name)
        if old is None:
            action = "add"
        elif all(old[k] == v[k] or (isinstance(old[k], float) and isinstance(v[k], (int, float)) and abs(old[k] - v[k]) < 1e-9) for k in v):
            action = "same"
        else:
            action = "change"
        plan.append({"row": n, "action": action, "id": old["id"] if old else None, "values": v})
    summary = {"ok": not errors, "added": sum(p["action"] == "add" for p in plan), "changed": sum(p["action"] == "change" for p in plan),
               "same": sum(p["action"] == "same" for p in plan), "errors": errors, "ignored": [h for h in headers if h not in mapping],
               "rows": [{"row": p["row"], "action": p["action"], **p["values"]} for p in plan[:200]], "written": False}
    if write and not errors and plan:
        try:
            for p in plan:
                v = p["values"]
                if p["action"] == "add":
                    cols = list(v)
                    con.execute(f"INSERT INTO {cat.table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [v[c] for c in cols])
                elif p["action"] == "change":
                    con.execute(f"UPDATE {cat.table} SET {', '.join(f'{c} = ?' for c in v)} WHERE {cat.id_col} = ?", [*v.values(), p["id"]])
            con.commit()
        except sqlite3.Error:
            con.rollback()
            raise
        company_settings.touch(con)
        summary["written"] = True
    return summary


def export(con, kind: str) -> tuple[list[str], list[list]]:
    """The list as a table for a spreadsheet: the page's column names, then one row per entry."""
    cat = get(kind)
    return [c.label for c in cat.cols], [[r[c.key] if r[c.key] is not None else "" for c in cat.cols] for r in rows(con, kind)]


def describe(kind: str) -> dict:
    """The columns, for the page's forms."""
    cat = get(kind)
    return {"kind": kind, "title": cat.title, "side": cat.side, "can_delete_used": False,
            "cols": [{"key": c.key, "label": c.label, "kind": c.kind, "choices": list(c.choices), "required": c.required,
                      "low": c.low, "high": c.high, "hint": c.hint} for c in cat.cols]}
