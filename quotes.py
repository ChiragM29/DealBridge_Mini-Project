"""Quote reader (C2): one total-cost figure for a vendor quotation, and the fees the vendor's own total leaves out.

Policy rules B1 and B2 say a purchase is judged on its total cost (price after discount, one-time fees, recurring fees over
the contract period and tax) and that "a cheaper headline price with hidden fees is not the cheaper quote". This module reads
the text lines of a quotation (from ocr.read_lines, or typed in) and works out that total with tools.total_cost, the same
function the rest of the app uses. No language model is involved: every figure comes from a rule that can be checked by hand.

A fee is *hidden* when the vendor's own total does not include it. Two clues decide, and they are checked against each other:
  - the words and the place: a fee that appears after the vendor's total, in the terms or notes, or that is "extra", "excluded",
    "payable separately", is hidden;
  - the arithmetic: the vendor's total must equal the items plus the fees it includes (plus tax). If a different choice of fees
    reproduces the printed total, that choice wins over the wording.
If the printed total cannot be reproduced either way, the quote says so in its warnings instead of guessing.
"""
import re
from dataclasses import dataclass
from itertools import combinations

import tools

FEE_WORDS = (  # (category, pattern): what a fee is called on a quotation
    ("installation", r"install\w*|commission\w*"),
    ("delivery", r"deliver\w*|freight|shipping|transport\w*|courier"),
    ("setup", r"set-?\s?up|configur\w*"),
    ("training", r"training"),
    ("support", r"maintenance|\bamc\b|support|subscription|licen[cs]e|hosting"),
)
GENERIC_FEE = re.compile(r"\b(?:fees?|charg(?:es?|ed)|surcharge|levy|costs?)\b", re.I)
ADD_LINE = re.compile(r"^\W*(?:add|plus)\b\s*:?\s*", re.I)
HIDDEN_WORDS = re.compile(r"not included|excluded|\bextra\b|separately|additional|in addition|over and above|"
                          r"will be (?:charged|billed|added)|to be paid by|at actuals|payable by", re.I)
LISTED_WORDS = re.compile(r"included in (?:our|the|this) (?:total|quote|price)", re.I)
TOTAL_LINE = re.compile(r"grand\s+total|total\s+payable|net\s+payable|total\s+value|amount\s+payable|total\s+amount|"
                        r"invoice\s+total|^\W*total\b", re.I)
SUBTOTAL_LINE = re.compile(r"sub\s*-?\s*total|taxable\s+(?:value|amount)|amount\s+before\s+tax|before\s+(?:gst|tax)", re.I)
TERMS_HEADING = re.compile(r"^\W*(?:terms|notes?|conditions|other\s+charges|remarks|important|please\s+note)\b", re.I)
TAX_WORDS = re.compile(r"\b(?:[ICSU]?GST|VAT|tax(?:es)?)\b", re.I)
PAYMENT_WORDS = re.compile(r"payment|advance|balance|\bnet\s+\d+", re.I)
# "Advance (10% of the goods)  Rs 31,680" and "Balance, due 45 days after delivery  Rs 2,85,120" say how the total is paid: they are
# not an item or a fee. Payment words are needed too, so an item named "Advance replacement warranty" or "Balance board" stays an item.
PAYMENT_SPLIT = re.compile(
    r"^\W*(?:advance\b(?=.*(?:%|\b(?:payment|paid|received|against|balance)\b|\bwith\s+(?:the\s+)?(?:order|po)\b))"
    r"|balance\b(?=.*(?:%|\b(?:due|payable|payment|paid)\b|\b\d+\s*days?\b|\b(?:on|after)\s+(?:delivery|dispatch|installation|invoice)\b)))",
    re.I)
VENDOR_LABEL = re.compile(r"^\W*(?:from|vendor|supplier|seller|quoted\s+by)\s*[:\-]\s*", re.I)  # "From: Sahyadri Systems Pvt. Ltd."
LIST_NUMBER = re.compile(r"^(\d{1,2})[.)]\s")  # "2. GST @ 18% is extra as applicable."
JOINED_LIST_NUMBER = re.compile(r"^(\d{1,2})\.(?=\d{1,3}(?:\.\d{1,2})?\s*%)")  # "1.100% advance ...": OCR lost the space after "1."
SERIAL_HEADER = re.compile(r"^\W*(?:s[li1]\.?|s\.?\s?no\.?|sr\.?(?:\s?no\.?)?|#)\s+(?:description|item|particulars|product)", re.I)  # "Sl  Description  Qty ..." (OCR may read Sl as SI)
DISCOUNT_LINE = re.compile(r"^\W*(?:less\b|disc)", re.I)
LABEL_LINE = re.compile(r"^(?:quantity|qty|unit price|rate|item)\b", re.I)
PER_PERIOD = re.compile(r"(?:\bper\b|\ba\b|\beach\b|/)\s*(month|quarter|year|annum)\b|\b(monthly|quarterly|yearly|annually)\b", re.I)
BILLING = {"month": "monthly", "monthly": "monthly", "quarter": "quarterly", "quarterly": "quarterly",
           "year": "yearly", "yearly": "yearly", "annum": "yearly", "annually": "yearly"}
NUMBER = re.compile(r"(?<![\w.,])(\d[\d,.]*\d|\d)(?!\w)")
DIGIT_TOKEN = re.compile(r"(?<![\w])([\dOolI|][\dOolI|,.]*[\dOolI|])(?![\w])")
NARRATIVE_ITEM = re.compile(r"(\d+)\s*(?:nos?\.?|units?|pcs|pieces|licen[cs]es?)\s+(.+?)\s+at\s+(?:Rs\s*)?(\d[\d,.]*\d|\d)\s*(?:per|each|/)", re.I)  # OCR may drop the rupee sign
HEADER_LINE = re.compile(r"\b(?:date|gstin|phone|quote\s+no|valid\s+for|pin)\b", re.I)
MIN_PRICE, MIN_AMOUNT = 20.0, 100.0  # a unit price below Rs 20 or a line amount below Rs 100 is not a quoted item
TOLERANCE = 1.0  # rupees: printed totals are rounded to paise


# ---------------------------------------------------------------------------------------------- numbers and lines

def parse_number(token: str) -> float | None:
    """'18,40,575' -> 1840575; '3.34.507.50' (commas misread as points by OCR) -> 334507.5; '34.500' -> 34500; '12.5' -> 12.5."""
    groups = re.split(r"[.,]", token.strip(".,"))
    if not groups or any(not g.isdigit() for g in groups):
        return None
    if len(groups) == 1:
        return float(groups[0])
    head, last = groups[:-1], groups[-1]
    if len(last) in (1, 2):  # a decimal part, so everything before it is a whole number grouped in thousands
        decimals = len(last)
    elif len(last) == 3:  # the last separator is a thousands separator too
        head, last, decimals = groups, "0", 0
    else:
        return None
    if not 1 <= len(head[0]) <= 3 or any(len(g) not in (2, 3) for g in head[1:]):
        return None
    return int("".join(head)) + (int(last) / 10 ** decimals if decimals else 0)


def normalize(line: str) -> str:
    """One spelling for the rupee sign, digits that OCR wrote as letters put right, spaces tidied."""
    s = line.replace("₹", "Rs ").replace(" ", " ")
    s = re.sub(r"(?<![A-Za-z])(?:INR|Rs|Rupees)\b\.?[ ]?", "Rs ", s, flags=re.I)  # a second space is a table gap: keep it
    s = re.sub(r"Rs {3,}", "Rs  ", s)

    def digits(m):
        token = m.group(1)
        return token.translate(str.maketrans("OolI|", "00111")) if any(c.isdigit() for c in token) else token

    s = DIGIT_TOKEN.sub(digits, s)
    return re.sub(r" {3,}", "  ", re.sub(r"\t", " ", s)).strip()


@dataclass(frozen=True)
class Num:
    value: float
    start: int
    end: int
    percent: bool  # followed by a percent sign
    money: bool  # preceded by Rs


def numbers(text: str) -> list[Num]:
    found = []
    for m in NUMBER.finditer(text):
        value = parse_number(m.group(1))
        if value is not None:
            before = text[max(0, m.start() - 4):m.start()]
            found.append(Num(value, m.start(), m.end(), text[m.end():m.end() + 2].lstrip().startswith("%"), bool(re.search(r"Rs\s*$", before))))
    return found


def _list_numbers_apart(lines: list[str]) -> list[str]:
    """In a numbered list of terms OCR can drop the space after the number: "1. 100% advance payment is required before dispatch."
    came back as "1.100% advance ...", a 1.1% advance. The space is put back only when the line sits in such a list: the numbered
    line before it carries the previous number, or the numbered line after it the next one. So "2.5% advance" above the list of
    terms, or anywhere else on its own, stays 2.5%."""
    marks = [int(m.group(1)) if (m := LIST_NUMBER.match(line)) else None for line in lines]
    out = []
    for i, line in enumerate(lines):
        m = JOINED_LIST_NUMBER.match(line)
        if m:
            k = int(m.group(1))
            before = next((n for n in reversed(marks[:i]) if n is not None), None)
            after = next((n for n in marks[i + 1:] if n is not None), None)
            if (k > 1 and before == k - 1) or after == k + 1:
                line = f"{m.group(1)}. {line[m.end():]}"
        out.append(line)
    return out


def _prose(line: str) -> bool:
    """A line that looks like running text, not a table row or a heading."""
    return len(line.split()) >= 6 and "  " not in line


def _close_wrapped_cells(lines: list[str]) -> list[str]:
    """A table cell that wrapped: "Add: AMC (2 years at Rs  74,400" then "3,100 per month)" becomes one row again."""
    out: list[str] = []
    skip = False
    for i, line in enumerate(lines):
        if skip:
            skip = False
            continue
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if line.count("(") > line.count(")") and ")" in nxt and "(" not in nxt:
            label, gap, amount = line.rpartition("  ")
            if gap and re.fullmatch(r"[\d.,]+", amount.strip()):
                line = f"{label} {nxt}  {amount}"
            else:
                line = f"{line} {nxt}"
            skip = True
        out.append(line)
    return out


def merge_wrapped(lines: list[str]) -> list[str]:
    """Join a sentence that wrapped onto a second line, then split lines that hold several sentences or fees."""
    merged: list[str] = []
    for line in _close_wrapped_cells(lines):
        # a wrapped sentence goes on in lower case, or with an amount; a line that starts a new sentence or a "label: value" line does not
        continues = "  " not in line and (line[:1].islower() or bool(re.match(r"(?:Rs\b|\d)(?!\d*\.\s)", line)))
        if merged and _prose(merged[-1]) and continues and not re.search(r"[.:;)]$", merged[-1]):
            merged[-1] += " " + line
        else:
            merged.append(line)
    units = []
    for line in merged:
        if _prose(line):
            units += [p.strip() for p in re.split(r";\s*|(?<=[a-z)%])\.\s+(?=[A-Z])", line) if p.strip()]  # not after a list number "1."
        else:
            units.append(line)
    return units


# ---------------------------------------------------------------------------------------------- the result

@dataclass(frozen=True)
class Item:
    description: str
    qty: int
    list_price: float
    net_amount: float  # after the discount


@dataclass(frozen=True)
class Fee:
    category: str  # installation, delivery, setup, training, support or other
    label: str
    amount: float | None  # one-time amount, or the amount for one billing period; None if the quote gives no amount
    recurring: bool = False
    billing: str | None = None
    hidden: bool = False  # the vendor's own total leaves it out
    why: str = ""  # how it was recognised as hidden or listed
    source: str = ""  # the line it was read from


@dataclass(frozen=True)
class Quote:
    vendor: str
    items: tuple
    discount_percent: float
    fees: tuple
    tax_percent: float | None
    tax_included: bool
    advance_percent: float | None
    payment_days: int | None
    years: float  # contract period for recurring fees
    stated_total: float | None  # the vendor's own total
    warnings: tuple = ()

    @property
    def net_subtotal(self) -> float:
        return sum(i.net_amount for i in self.items)

    @property
    def hidden_fees(self) -> tuple:
        return tuple(f for f in self.fees if f.hidden)

    def total_cost(self, include_hidden: bool = True) -> float:
        """Total over the contract period with tools.total_cost. A fee with no stated amount cannot be counted."""
        fees = [f for f in self.fees if f.amount is not None and (include_hidden or not f.hidden)]
        one_time = sum(f.amount for f in fees if not f.recurring)
        recurring = sum(tools.annualize(f.amount, f.billing or "yearly") for f in fees if f.recurring)
        tax = 0.0 if self.tax_included or self.tax_percent is None else self.tax_percent
        return tools.total_cost(self.net_subtotal, 1, one_time, recurring, "yearly", self.years, tax)

    @property
    def headline_total(self) -> float:
        """What the quote costs if only the fees the vendor's own total includes are counted."""
        return self.total_cost(include_hidden=False)

    @property
    def hidden_cost(self) -> float:
        return self.total_cost() - self.headline_total


# ---------------------------------------------------------------------------------------------- reading one quotation

def _category(text: str) -> str | None:
    return next((c for c, pattern in FEE_WORDS if re.search(pattern, text, re.I)), None)


def _billing(text: str) -> str | None:
    m = PER_PERIOD.search(text)
    return BILLING[next(g for g in m.groups() if g).lower()] if m else None


def _years_in(text: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*[- ]?\s*(?:years?|yrs?)\b", text, re.I)
    if m:
        return float(m.group(1))
    m = re.search(r"(\d+)\s*months?\b", text, re.I)
    return int(m.group(1)) / 12 if m else None


def _item_from_row(unit: str) -> Item | None:
    """A table row whose quantity, rate and amount agree (with a discount column if the amount is already reduced)."""
    nums = numbers(unit)
    if len(nums) < 2 or len(unit.split()) > 16 or HEADER_LINE.search(unit) or PER_PERIOD.search(unit) or ADD_LINE.search(unit):
        return None  # a fee quoted "per year" or added to the items, such as 3 years at 9,000 = 27,000, is not a product row
    best = None
    for q in nums if len(nums) >= 3 else []:
        if q.percent or q.value != int(q.value) or not 0 < q.value <= 100000:
            continue
        for r in nums:
            if r is q or r.percent or r.value < MIN_PRICE:
                continue
            for a in nums:
                if a is q or a is r or a.percent or a.value < r.value or a.value < MIN_AMOUNT:
                    continue
                gross = q.value * r.value
                errors = [abs(gross - a.value)] + [abs(gross * (1 - d.value / 100) - a.value)
                                                   for d in nums if d not in (q, r, a) and 0 < d.value < 100]
                if min(errors) <= TOLERANCE and (best is None or a.value > best[2]):
                    best = (q.value, r.value, a.value)
    if best is None:
        best = _solve_quantity(unit, nums)
    if best is None:
        return None
    return Item(_describe(unit), int(best[0]), best[1], best[2])


def _describe(unit: str) -> str:
    """The product's name from a table row: the first cell with words in it, without a trailing "12 Nos @ 60,000"."""
    cells = [c.strip() for c in re.split(r" {2,}", unit)]
    cell = next((c for c in cells if re.search(r"[A-Za-z]{3}", c)), "")
    cell = re.sub(r"^supply\s+of\s+", "", cell, flags=re.I)  # "Supply of Tablet 10 inch, 35 Nos @ 37,000": the product is the tablet
    return re.sub(r"[,\s]*\d+\s*(?:nos?\.?|units?|pcs)\b.*$|\s*@.*$", "", cell, flags=re.I).strip(" :-,")


def _solve_quantity(unit: str, nums: list[Num]) -> tuple | None:
    """A product row whose quantity OCR could not read: the quantity is the amount divided by the rate (less any discount shown).
    Only used when exactly one whole quantity fits, so a guess is never made between two."""
    if not re.match(r"\W*[A-Za-z]{3}", unit):  # a product row starts with its description
        return None
    found = set()
    for r in nums:
        for a in nums:
            if a is r or r.percent or a.percent or r.value < MIN_PRICE or a.value < MIN_AMOUNT or a.value <= r.value:
                continue
            for d in [0.0] + [n.value for n in nums if n not in (r, a) and not n.percent and 0 < n.value < 100]:
                q = round(a.value / (r.value * (1 - d / 100)))
                if 1 <= q <= 100000 and abs(q * r.value * (1 - d / 100) - a.value) <= TOLERANCE:
                    found.add((float(q), r.value, a.value))
    return found.pop() if len(found) == 1 else None


def _discount_in(text: str) -> float | None:
    m = (re.search(r"discount(?:\s+of)?\s*(?:@|:)?\s*(\d+(?:\.\d+)?)\s*%", text, re.I)
         or re.search(r"(\d+(?:\.\d+)?)\s*%\s*(?:discount|off)\b", text, re.I))
    return float(m.group(1)) if m else None


def _tax_in(units: list[str]) -> tuple[float | None, bool]:
    rates: dict[str, float] = {}
    included = False
    for u in units:
        for kind, rate in re.findall(r"\b([ICSU]?GST|VAT)\s*(?:@|of|:)?\s*(\d+(?:\.\d+)?)\s*%", u, re.I):
            rates[kind.upper()] = float(rate)
        if re.search(r"(?:inclusive of|including|incl\.?|included in)\s*(?:the\s*)?(?:[ICSU]?GST|tax)"
                     r"|[ICSU]?GST\s*:?\s*(?:@\s*\d+(?:\.\d+)?\s*%\s*)?(?:is\s*)?(?:included|inclusive)"
                     r"|prices?\s+(?:are\s+)?(?:inclusive|include)", u, re.I):
            included = True
    if "CGST" in rates and "SGST" in rates:
        return rates["CGST"] + rates["SGST"], included
    return next(((rates[k], included) for k in ("IGST", "GST", "VAT") if k in rates), (None, included))


def _payment_in(units: list[str]) -> tuple[float | None, int | None]:
    advance = days = None
    for u in units:
        if not PAYMENT_WORDS.search(u):
            continue
        m = (re.search(r"(\d+(?:\.\d+)?)\s*%\s*(?:in\s+)?(?:advance|upfront|with (?:the )?order)", u, re.I)
             or re.search(r"advance(?: payment)?\s*(?:of|:|\()?\s*(\d+(?:\.\d+)?)\s*%", u, re.I))
        if m and advance is None:
            advance = float(m.group(1))
        m = (re.search(r"within\s+(\d+)\s*days", u, re.I) or re.search(r"\bnet\s+(\d+)", u, re.I)
             or re.search(r"(\d+)\s*days\s+(?:after|from)", u, re.I) or re.search(r"due\s+(\d+)\s*days", u, re.I))
        if m and days is None:
            days = int(m.group(1))
    if advance is not None and advance >= 100 and days is None:
        days = 0
    return advance, days


def _vendor(lines: list[str]) -> str:
    skip = re.compile(r"quotation|quote|proforma|invoice|statement|subject|dear|date|price", re.I)
    for line in lines[:6]:
        if re.search(r"[A-Za-z]{3}", line) and not skip.search(line) and not re.match(r"^(?:no\.|gstin|to:)", line, re.I):
            return VENDOR_LABEL.sub("", line).strip()
    return ""


def _is_total(unit: str) -> bool:
    return bool(TOTAL_LINE.search(unit)) and not TERMS_HEADING.search(unit) and any(not n.percent for n in numbers(unit)) \
        and not re.search(r"not included|excluded|total above|above total", unit, re.I)


def _find_items(units: list[str], warnings: list[str]) -> tuple[list[Item], float]:
    discount, items, from_rows, pending, named = None, [], [], None, ""
    numbered = any(SERIAL_HEADER.search(u) for u in units)  # the table has a serial-number column
    for u in units:
        if discount is None:
            discount = _discount_in(u)
        if PAYMENT_SPLIT.search(u):  # "Balance, due 45 days after delivery  Rs 2,85,120" is not 6,336 units at Rs 45
            continue
        narrative = NARRATIVE_ITEM.search(u)
        if narrative and parse_number(narrative.group(3)):
            qty, price = int(narrative.group(1)), parse_number(narrative.group(3))
            items.append(Item(narrative.group(2).strip(), qty, price, qty * price))
            continue
        item_m = re.match(r"^item\s*:\s*(\S.*)$", u, re.I)
        if item_m:
            named = item_m.group(1).strip()
            continue
        qty_m = re.match(r"^(?:quantity|qty)\s*[:=-]?\s*(\d+)\b", u, re.I)
        price_m = re.match(r"^(?:unit price|rate|price per unit|list price|price)\s*[:=-]?\s*(?:Rs\s*)?(\d[\d,.]*\d|\d)", u, re.I)
        if qty_m:
            pending = int(qty_m.group(1))
        elif price_m and pending and parse_number(price_m.group(1)):
            items.append(Item(named, pending, parse_number(price_m.group(1)), pending * parse_number(price_m.group(1))))
            pending, named = None, ""
        elif not TAX_WORDS.search(u) and not TOTAL_LINE.search(u):
            row = _item_from_row(u)
            if row:
                serial = rf"{len(items) + 1}[.)]?\s+(?=\S)"
                if numbered and re.match(serial, re.split(r" {2,}", u)[0]):  # OCR joined the serial number to the name: "1 Wi-Fi 6 access point"
                    row = Item(re.sub("^" + serial, "", row.description), row.qty, row.list_price, row.net_amount)
                items.append(row)
                gross = row.qty * row.list_price
                if abs(gross - row.net_amount) > TOLERANCE:  # the amount is already after a discount column
                    from_rows.append(round(100 * (1 - row.net_amount / gross), 2))
    discount = discount if discount is not None else (from_rows[0] if from_rows else 0.0)
    final = []
    for it in items:
        gross = it.qty * it.list_price
        net = it.net_amount if abs(gross - it.net_amount) > TOLERANCE else gross * (1 - discount / 100)
        final.append(Item(it.description, it.qty, it.list_price, round(net, 2)))
    if not final:
        warnings.append("No quantity and price could be read; check the quote by eye.")
    return final, discount


def _fee_amount(body: str, amounts: list[Num], recurring: bool) -> float:
    if recurring:  # the amount followed by "per year" is the fee; a later figure for the whole period is not
        marked = [n for n in amounts if re.match(r"\s*(?:per|a|each|/)\s*(?:month|quarter|year|annum)", body[n.end:], re.I)]
        return (marked or amounts)[0].value
    money = [n for n in amounts if n.money]
    return money[0].value if money else amounts[-1].value


def _find_fees(units: list[str], last_total: int | None, terms_from: int | None, warnings: list[str]) -> list[Fee]:
    fees, seen = [], set()
    for index, u in enumerate(units):
        if (TAX_WORDS.search(u) or TOTAL_LINE.search(u) or SUBTOTAL_LINE.search(u) or DISCOUNT_LINE.search(u)
                or LABEL_LINE.search(u) or PAYMENT_SPLIT.search(u) or _item_from_row(u)):
            continue  # a payment split ("Balance, due 45 days after delivery") is part of the total, not a delivery fee
        body = ADD_LINE.sub("", u)
        category = _category(body)
        in_tail = (last_total is not None and index > last_total) or (terms_from is not None and index >= terms_from)
        extra_cost = in_tail and any(n.value >= 100 and not n.percent for n in numbers(body)) and bool(HIDDEN_WORDS.search(body))  # "Cartage Rs 2,400 to be paid by the purchaser"
        if (category is None and not GENERIC_FEE.search(body) and not ADD_LINE.search(u) and not extra_cost) \
                or (PAYMENT_WORDS.search(body) and "Rs" not in body):
            continue
        amounts = [n for n in numbers(body) if not n.percent]
        if not amounts:
            if category and HIDDEN_WORDS.search(body):
                fees.append(Fee(category, body, None, hidden=True, why="the quote says it is charged but gives no amount", source=u))
                warnings.append(f"{category.capitalize()}: the quote says it is charged but gives no amount; ask the vendor (BG1).")
            continue
        recurring = bool(PER_PERIOD.search(body))
        amount = _fee_amount(body, amounts, recurring)
        if (category or "other", amount, recurring) in seen:
            continue
        seen.add((category or "other", amount, recurring))
        if LISTED_WORDS.search(body) and not re.search(r"not included", body, re.I):
            hidden, why = False, "stated as included in the vendor's total"
        elif HIDDEN_WORDS.search(body):
            hidden, why = True, "the quote says it is extra or excluded"
        elif in_tail:
            hidden, why = True, "mentioned in the terms, after the vendor's total"
        else:
            hidden, why = False, "listed with the price"
        label = re.sub(r"\s*(?:Rs\s*)?\d[\d,.]*\d?\s*$", "", body).strip(" :-(") or body
        fees.append(Fee(category or "other", label, amount, recurring, _billing(body) if recurring else None, hidden, why, u))
    return fees


def read_quote(lines) -> Quote:
    """Read a quotation from its text lines (a list of strings, as ocr.read_lines gives them)."""
    lines = _list_numbers_apart([normalize(l) for l in lines if l and l.strip()])
    units = merge_wrapped(lines)
    warnings: list[str] = []
    total_at = [i for i, u in enumerate(units) if _is_total(u)]
    last_total = max(total_at) if total_at else None
    terms_from = next((i for i, u in enumerate(units) if TERMS_HEADING.search(u) and not re.search(r"\d", u)), None)
    candidates = [n.value for i, u in enumerate(units) if i in total_at or SUBTOTAL_LINE.search(u) for n in numbers(u) if not n.percent]
    stated_total = [n.value for n in numbers(units[last_total]) if not n.percent][-1] if last_total is not None else None

    items, discount = _find_items(units, warnings)
    tax_percent, tax_included = _tax_in(units)
    if tax_percent is None and not tax_included:  # OCR may have lost the rate; the vendor's own totals still show it
        inferred = _infer_tax(units, total_at)
        if inferred:
            tax_percent, tax_included = inferred
            warnings.append("The GST rate was not readable; it was worked out from the vendor's subtotal and total.")
    advance, days = _payment_in(units)
    fees = _find_fees(units, last_total, terms_from, warnings)
    years = max([y for f in fees if f.recurring for y in [_years_in(f.source)] if y] or [1.0])
    if any(f.recurring for f in fees) and not any(_years_in(f.source) for f in fees if f.recurring):
        warnings.append("The contract period for the recurring fees is not stated; one year is assumed.")
    net = sum(i.net_amount for i in items)
    subtotals = [v[-1] for u in units if SUBTOTAL_LINE.search(u) for v in [[n.value for n in numbers(u) if not n.percent]] if v]
    fees = _repair_one_fee(fees, net, subtotals, years, warnings)
    fees = _reconcile(fees, net, tax_percent, tax_included, years, candidates, warnings)
    if tax_percent is None and not tax_included:
        warnings.append("No GST rate is stated; the total is shown without tax.")
    return Quote(_vendor(lines), tuple(items), discount, tuple(fees), tax_percent, tax_included, advance, days, years, stated_total,
                 tuple(warnings))


# ---------------------------------------------------------------------------------------------- checking the arithmetic

GST_SLABS = (3.0, 5.0, 12.0, 18.0, 28.0)


def _infer_tax(units: list[str], total_at: list[int]) -> tuple[float | None, bool] | None:
    """The GST rate from the vendor's own subtotal and total, for when OCR lost the line that states it."""
    pairs = []
    last_sub = next((v[-1] for u in reversed(units) if SUBTOTAL_LINE.search(u) for v in [[n.value for n in numbers(u) if not n.percent]] if v), None)
    for i in total_at:
        values = [n.value for n in numbers(units[i]) if not n.percent]
        if len(values) >= 2:
            pairs.append((values[0], values[-1]))
    if last_sub is not None and total_at:
        values = [n.value for n in numbers(units[max(total_at)]) if not n.percent]
        if values:
            pairs.append((last_sub, values[-1]))
    for subtotal, total in pairs:
        if subtotal <= 0 or total < subtotal:
            continue
        added = (total / subtotal - 1) * 100
        if added < 0.05:  # nothing is added to the subtotal, so any tax is inside the prices
            return None, True
        slab = min(GST_SLABS, key=lambda s: abs(s - added))
        if abs(slab - added) <= 0.1:
            return slab, False
    return None


def _digit_distance(a: float, b: float) -> int:
    """How many digits differ between two whole amounts (edit distance of their digits)."""
    s, t = str(int(round(a))), str(int(round(b)))
    row = list(range(len(t) + 1))
    for i, cs in enumerate(s, 1):
        prev, row[0] = row[0], i
        for j, ct in enumerate(t, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (cs != ct))
    return row[-1]


def _repair_one_fee(fees: list[Fee], net: float, subtotals: list[float], years: float, warnings: list[str]) -> list[Fee]:
    """If the fees the vendor includes do not add up to its printed subtotal, and exactly one listed fee could be a
    misread of the amount that would make it add up (a digit or two off), take the amount that makes it add up."""
    sized = [f for f in fees if f.amount is not None and not f.hidden]
    if not subtotals or not sized or net <= 0:
        return fees
    gap = subtotals[-1] - net - sum(_contribution(f, years) for f in sized)
    if abs(gap) <= TOLERANCE:
        return fees
    fits = [(i, f.amount + gap) for i, f in enumerate(fees) if f in sized and not f.recurring and f.amount + gap > 0
            and _digit_distance(f.amount, f.amount + gap) <= 2]
    if len(fits) != 1:
        return fees
    i, amount = fits[0]
    warnings.append(f"The {fees[i].category} amount was read as {fees[i].amount:,.0f}; {amount:,.0f} makes the vendor's subtotal add up, so that was used.")
    out = list(fees)
    out[i] = Fee(fees[i].category, fees[i].label, amount, fees[i].recurring, fees[i].billing, fees[i].hidden,
                 "amount corrected so that the vendor's subtotal adds up", fees[i].source)
    return out


def _contribution(fee: Fee, years: float) -> float:
    if fee.amount is None:
        return 0.0
    return tools.annualize(fee.amount, fee.billing or "yearly") * years if fee.recurring else fee.amount


def _matches(subtotal: float, tax_factor: float, candidates: list[float]) -> bool:
    return any(abs(subtotal * tax_factor - c) <= TOLERANCE or abs(subtotal - c) <= TOLERANCE for c in candidates)


def _reconcile(fees: list[Fee], net: float, tax_percent, tax_included: bool, years: float, candidates: list[float],
               warnings: list[str]) -> list[Fee]:
    """Check which fees the vendor's printed total includes. Arithmetic that reproduces the total beats the wording."""
    if not candidates or not fees or net <= 0:
        return fees
    factor = 1.0 if tax_included or tax_percent is None else 1 + tax_percent / 100
    sized = [i for i, f in enumerate(fees) if f.amount is not None]
    by_text = {i for i in sized if not fees[i].hidden}
    if _matches(net + sum(_contribution(fees[i], years) for i in by_text), factor, candidates):
        return fees
    options = [set(s) for r in range(len(sized) + 1) for s in combinations(sized, r)
               if _matches(net + sum(_contribution(fees[i], years) for i in s), factor, candidates)]
    if not options:
        warnings.append("The vendor's printed total could not be reproduced from the items and fees read; check the quote by eye.")
        return fees
    best = min(options, key=lambda s: len(s ^ by_text))  # the reading closest to what the words said
    out = []
    for i, f in enumerate(fees):
        if i in sized and (i in best) == f.hidden:
            f = Fee(f.category, f.label, f.amount, f.recurring, f.billing, i not in best,
                    "the vendor's total only adds up " + ("with this fee" if i in best else "without this fee"), f.source)
        out.append(f)
    return out


# ---------------------------------------------------------------------------------------------- comparing quotes

def unique_name(name: str, taken: set) -> str:
    """The file's name, with " (2)", " (3)" ... added when a quotation chosen earlier has the same name (in any case): two vendors'
    files are often both called Quotation.pdf, and each must be read, compared and shown as itself. Records the name in taken."""
    stem, dot, ext = name.rpartition(".")
    stem, suffix = (stem, dot + ext) if stem else (name, "")  # split at the last dot, as the Quotations page does
    label, n = name, 1
    while label.lower() in taken:
        n += 1
        label = f"{stem} ({n}){suffix}"
    taken.add(label.lower())
    return label


def compare(quotes: dict, budget: float | None = None) -> list[dict]:
    """Rank quotes by total cost (B2), cheapest first. 'headline' is what the vendor's own total includes; 'total' adds the
    hidden fees (B1). 'within_budget' is None when no budget is given."""
    rows = [{"quote": name, "vendor": q.vendor, "headline": q.headline_total, "hidden": q.hidden_cost, "total": q.total_cost(),
             "within_budget": None if budget is None else q.total_cost() <= budget} for name, q in quotes.items()]
    by_headline = sorted(rows, key=lambda r: r["headline"])
    rows.sort(key=lambda r: r["total"])
    for r in rows:
        r["rank_by_total"], r["rank_by_headline"] = rows.index(r) + 1, by_headline.index(r) + 1
    return rows


def headline_misleads(rows: list[dict]) -> bool:
    """True when the cheapest quote by the vendors' own totals is not the cheapest once hidden fees are counted."""
    return len(rows) > 1 and min(rows, key=lambda r: r["headline"]) is not min(rows, key=lambda r: r["total"])
