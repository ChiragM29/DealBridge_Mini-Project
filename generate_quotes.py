"""Made-up vendor quotations, as digital PDFs and as scanned pictures, each with an answer key.

Real vendor quotes are confidential, so the quote reader (C2) and the OCR step (B6) are tested on quotes we make
ourselves. Every quote is generated from a QuoteSpec; the answer key comes from the same spec, never from reading the
printed quote, so marking an extraction is automatic and exact. Nothing here is a real company.

  - layouts  : four are used while the reader is being built ("table", "letter", "proforma", "plain"); "ledger" is kept
               back, with wording the reader has not been designed for, to see how it copes with an unfamiliar quote.
  - hidden   : a fee that the vendor's own total leaves out, printed in the notes or terms ("installation will be charged
               extra"). The true cost is the vendor's total plus those fees (policy rules B1 and B2).
  - scanning : scan_image() turns the page into a picture the way a copier or a phone camera would: skewed, soft, noisy,
               unevenly lit and compressed. "clean" is a good office scan, "phone" a photo taken in bad light, "poor" a stress test below any phone camera.

Run:  python generate_quotes.py <folder> [first_seed] [how_many]     (writes quote_<seed>.pdf, .png and .json files)
"""
import io
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

import tools

LAYOUTS = ("table", "letter", "proforma", "plain")  # used while building the reader
HELD_OUT_LAYOUT = "ledger"  # never looked at while building it
ALL_LAYOUTS = LAYOUTS + (HELD_OUT_LAYOUT,)
SCAN_LEVELS = ("clean", "phone")  # the two scan levels reported for E6
SCAN_SETTINGS = {
    "clean": dict(dpi=150, tilt=1.0, perspective=0.0, blur=(0.3, 0.6), noise=4, light=0.04, contrast=0.95, quality=85),  # office scanner
    "phone": dict(dpi=150, tilt=3.0, perspective=0.015, blur=(0.7, 1.1), noise=9, light=0.20, contrast=0.80, quality=55),  # phone photo, bad light
    "poor": dict(dpi=100, tilt=3.5, perspective=0.025, blur=(0.9, 1.4), noise=13, light=0.28, contrast=0.70, quality=38),  # a stress test: worse than any phone camera
}

VENDORS = ["Hoysala Tech Supplies", "Cauvery Business Systems", "Malnad Infotech", "Mysuru Digital Hub",
           "Chamundi Electronics", "Kabini Networks", "Sahyadri Office Solutions", "Nandi Computers",
           "Brindavan Software Services", "Anjana Networks Pvt Ltd", "Sri Lakshmi Computers", "Gokula Technologies",
           "Tunga Systems", "Bharani Enterprises", "Vijaya Office Mart", "Kaveri IT Services"]
STREETS = ["2nd Cross, Hebbal", "Ashoka Road", "KRS Road", "Gokulam 3rd Stage", "Vijayanagar 2nd Stage", "Bannimantap"]
PRODUCTS = [("Business laptop 14 inch", 45000, 75000), ("Desktop computer i5", 30000, 50000),
            ("Laser printer A4", 12000, 30000), ("Wi-Fi 6 access point", 8000, 20000),
            ("Network switch 24 port", 15000, 45000), ("UPS 3 kVA online", 35000, 70000),
            ("CCTV camera kit 8 channel", 20000, 50000), ("Tablet 10 inch", 20000, 40000),
            ("Projector 4000 lumen", 35000, 65000), ("Rack server 1U", 120000, 300000)]
EXTRA_ITEMS = [("Wireless mouse and keyboard", 900, 2500), ("Carry case", 800, 2000), ("HDMI cable 2 m", 300, 900),
               ("Surge protector", 700, 2200)]
CATEGORIES = ("installation", "delivery", "setup", "training", "support")
ONE_TIME_RANGE = {"installation": (2000, 12000), "delivery": (1500, 6000), "setup": (2500, 9000), "training": (3000, 10000)}
SUPPORT_RANGE = {"monthly": (800, 3500), "quarterly": (2500, 9000), "yearly": (8000, 30000)}
PERIOD_WORD = {"monthly": "month", "quarterly": "quarter", "yearly": "year"}
FEE_CHANCE = {"installation": 0.7, "delivery": 0.6, "setup": 0.3, "training": 0.3, "support": 0.45}
GST_RATES = [18] * 7 + [12, 5, 28]
LABELS = {  # how each layout words a fee line; the held-out layout uses words the reader was not designed around
    "table": {"installation": ["Installation & commissioning", "Installation charges", "On-site installation"],
              "delivery": ["Delivery and freight", "Delivery charges", "Freight & transport"],
              "setup": ["Set-up and configuration", "Configuration charges"],
              "training": ["User training", "Training for two staff"],
              "support": ["Annual maintenance contract", "Support & maintenance", "Technical support"]},
    "ledger": {"installation": ["Erection and testing", "Fitting-out"],
               "delivery": ["Carriage inwards", "Cartage"],
               "setup": ["Documentation fee", "Admin charge", "Onboarding fee"],
               "training": ["Staff orientation", "Familiarisation session"],
               "support": ["Service plan", "Care plan"]},
}
LABELS["letter"] = LABELS["proforma"] = LABELS["plain"] = LABELS["table"]
HIDDEN_SENTENCES = {  # {m} amount, {p} period word, {y} years; the fee is left out of the vendor's total
    "installation": ["Installation and commissioning will be charged extra at {m}.",
                     "On-site installation ({m}) is payable separately.",
                     "Installation charges of {m} are not included in the above total."],
    "delivery": ["Delivery and freight are charged separately at {m}.", "Transport charges of {m} will be billed extra.",
                 "Delivery ({m}) is not included in the quoted price."],
    "setup": ["A one-time set-up and configuration fee of {m} applies.",
              "Configuration charges of {m} will be added to the invoice."],
    "training": ["User training is available at {m} extra.", "Training charges of {m} are not included above."],
    "support": ["Support and maintenance at {m} per {p} for {y} will be billed separately.",
                "An annual maintenance contract is available at {m} per {p} for {y}, not included in the above total."],
}
HIDDEN_SENTENCES_LEDGER = {
    "installation": ["Erection and testing to be charged separately: {m}.", "Fitting-out cost of {m} is excluded."],
    "delivery": ["Carriage inwards of {m} is excluded from the above.", "Cartage {m} to be paid by the purchaser."],
    "setup": ["Documentation fee of {m} is to be paid by the purchaser.", "An admin charge of {m} applies."],
    "training": ["Staff orientation, if required, costs {m} extra.", "A familiarisation session costs {m}, excluded."],
    "support": ["A service plan at {m} per {p} for {y} is excluded from the above.",
                "Care plan: {m} per {p}, {y}, to be invoiced separately."],
}
FONTS = {"arial": ("arial.ttf", "arialbd.ttf"), "calibri": ("calibri.ttf", "calibrib.ttf"),
         "times": ("times.ttf", "timesbd.ttf"), "verdana": ("verdana.ttf", "verdanab.ttf"),
         "tahoma": ("tahoma.ttf", "tahomabd.ttf"), "georgia": ("georgia.ttf", "georgiab.ttf"),
         "segoeui": ("segoeui.ttf", "segoeuib.ttf"), "courier": ("cour.ttf", "courbd.ttf")}
BODY_FONTS = ("arial", "calibri", "times", "verdana", "tahoma", "georgia", "segoeui")
FONT_DIRS = (Path(r"C:\Windows\Fonts"), Path("/usr/share/fonts/truetype/msttcorefonts"), Path("/Library/Fonts"))
RUPEE_SIGN = "\u20b9"


@dataclass(frozen=True)
class FeeSpec:
    category: str  # installation | delivery | setup | training | support
    label: str  # as printed in a table or list
    amount: float  # one-time amount, or the amount for one billing period when recurring
    recurring: bool = False
    billing: str = "yearly"  # monthly | quarterly | yearly (recurring only)
    hidden: bool = False  # printed in the notes or terms, and left out of the vendor's own total
    sentence: int = 0  # which wording to use when it is printed as a sentence


@dataclass(frozen=True)
class QuoteSpec:
    seed: int
    layout: str
    vendor: str
    address: str
    number: str
    date: str
    items: tuple  # (description, qty, list_price) one or two lines
    discount_percent: float
    fees: tuple
    tax_percent: float
    tax_included: bool
    advance_percent: float
    payment_days: int
    years: int  # contract period for recurring fees
    money: str  # "indian" or "western" digit grouping
    currency: str  # "Rs", "Rs.", "INR" or the rupee sign
    font: str
    variant: int  # picks between equivalent wordings


# ------------------------------------------------------------------------------------------ making a quote

def make_spec(seed: int, layout: str | None = None) -> QuoteSpec:
    rng = np.random.default_rng(seed)
    layout = layout or LAYOUTS[int(rng.integers(len(LAYOUTS)))]
    if layout not in ALL_LAYOUTS:
        raise ValueError(f"layout must be one of {ALL_LAYOUTS}")
    name, low, high = PRODUCTS[int(rng.integers(len(PRODUCTS)))]
    items = [(name, int(rng.integers(2, 61)), float(int(rng.integers(low // 500, high // 500 + 1)) * 500))]
    if rng.random() < 0.3:
        extra, lo, hi = EXTRA_ITEMS[int(rng.integers(len(EXTRA_ITEMS)))]
        items.append((extra, items[0][1], float(int(rng.integers(lo // 100, hi // 100 + 1)) * 100)))
    discount = float(rng.choice([0, 2, 3, 4, 5, 6, 8, 10, 12]))
    years = int(rng.choice([1, 2, 3]))
    no_hidden = rng.random() < 0.25
    fees = []
    for category in CATEGORIES:
        if rng.random() >= FEE_CHANCE[category]:
            continue
        label = LABELS[layout][category][int(rng.integers(len(LABELS[layout][category])))]
        hidden = bool(not no_hidden and rng.random() < 0.4)
        sentence = int(rng.integers(0, 6))
        if category == "support":
            billing = str(rng.choice(["monthly", "quarterly", "yearly"]))
            amount = float(int(rng.integers(SUPPORT_RANGE[billing][0] // 100, SUPPORT_RANGE[billing][1] // 100 + 1)) * 100)
            fees.append(FeeSpec(category, label, amount, True, billing, hidden, sentence))
        else:
            lo, hi = ONE_TIME_RANGE[category]
            fees.append(FeeSpec(category, label, float(int(rng.integers(lo // 100, hi // 100 + 1)) * 100), False, "yearly", hidden, sentence))
    if not any(f.recurring for f in fees):
        years = 1
    full_advance = rng.random() < 0.05
    advance = 100.0 if full_advance else float(rng.choice([0, 0, 10, 20, 25, 30, 50]))
    font = "courier" if layout == "plain" else str(rng.choice(BODY_FONTS))
    currency = str(rng.choice(["Rs", "Rs.", "INR", RUPEE_SIGN], p=[0.35, 0.2, 0.2, 0.25]))
    if currency == RUPEE_SIGN and not _has_rupee_sign(font):
        currency = "Rs"
    month = int(rng.integers(1, 13))
    return QuoteSpec(
        seed=seed, layout=layout, vendor=VENDORS[int(rng.integers(len(VENDORS)))],
        address=f"No. {int(rng.integers(3, 120))}, {STREETS[int(rng.integers(len(STREETS)))]}, Mysuru 5700{int(rng.integers(10, 30))}",
        number=f"Q-{int(rng.integers(1000, 9999))}", date=f"{int(rng.integers(1, 29)):02d}/{month:02d}/2026",
        items=tuple(items), discount_percent=discount, fees=tuple(fees), tax_percent=float(GST_RATES[int(rng.integers(len(GST_RATES)))]),
        tax_included=bool(rng.random() < 0.2), advance_percent=advance,
        payment_days=0 if full_advance else int(rng.choice([15, 30, 45, 45, 60, 90])), years=years,
        money=str(rng.choice(["indian", "western"], p=[0.6, 0.4])), currency=currency, font=font, variant=int(rng.integers(0, 1000)))


def answer_key(spec: QuoteSpec) -> dict:
    """What a perfect reader would extract. The totals use tools.total_cost, the same function the app uses."""
    gross = sum(q * p for _, q, p in spec.items)
    net = gross * (1 - spec.discount_percent / 100)
    tax = 0.0 if spec.tax_included else spec.tax_percent

    def total(fees):
        one_time = sum(f.amount for f in fees if not f.recurring)
        recurring = sum(tools.annualize(f.amount, f.billing) for f in fees if f.recurring)
        return tools.total_cost(net, 1, one_time, recurring, "yearly", spec.years, tax)

    return {
        "vendor": spec.vendor, "layout": spec.layout, "qty": spec.items[0][1], "list_price": spec.items[0][2],
        "items": [{"description": d, "qty": q, "list_price": p} for d, q, p in spec.items],
        "discount_percent": spec.discount_percent, "net_subtotal": round(net, 2),
        "fees": [{"category": f.category, "amount": f.amount, "recurring": f.recurring,
                  "billing": f.billing if f.recurring else None, "hidden": f.hidden} for f in spec.fees],
        "tax_percent": spec.tax_percent, "tax_included": spec.tax_included, "advance_percent": spec.advance_percent,
        "payment_days": spec.payment_days, "years": spec.years if any(f.recurring for f in spec.fees) else None,
        "headline_total": round(total([f for f in spec.fees if not f.hidden]), 2),
        "true_total": round(total(spec.fees), 2),
    }


# ------------------------------------------------------------------------------------------ small helpers

def fmt_number(x: float, style: str) -> str:
    text = f"{abs(x):.2f}"
    whole, frac = text.split(".")
    if style == "indian" and len(whole) > 3:
        head, tail, parts = whole[:-3], whole[-3:], []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        whole = ",".join(([head] if head else []) + parts + [tail])
    elif style != "indian":
        whole = f"{int(whole):,}"
    return ("-" if x < 0 else "") + whole + ("" if frac == "00" else "." + frac)


def money(spec: QuoteSpec, x: float) -> str:
    return f"{spec.currency}{'' if spec.currency == RUPEE_SIGN else ' '}{fmt_number(x, spec.money)}"


def _font_path(name: str) -> Path | None:
    for folder in FONT_DIRS:
        for part in FONTS[name]:
            if not (folder / part).exists():
                break
        else:
            return folder
    return None


def _has_rupee_sign(font: str) -> bool:
    folder = _font_path(font)
    if folder is None:
        return False
    from reportlab.pdfbase.ttfonts import TTFont
    return 0x20B9 in TTFont("probe-" + font, str(folder / FONTS[font][0])).face.charToGlyph


def _register_font(name: str) -> tuple[str, str]:
    """(regular, bold) font names for reportlab; falls back to the built-in Helvetica when the file is missing."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    folder = _font_path(name)
    if folder is None:
        return "Helvetica", "Helvetica-Bold"
    regular, bold = f"dbq-{name}", f"dbq-{name}-b"
    if regular not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(regular, str(folder / FONTS[name][0])))
        pdfmetrics.registerFont(TTFont(bold, str(folder / FONTS[name][1])))
        pdfmetrics.registerFontFamily(regular, normal=regular, bold=bold, italic=regular, boldItalic=bold)
    return regular, bold


def _years_text(spec: QuoteSpec) -> str:
    return f"{spec.years} year" + ("s" if spec.years != 1 else "")


def _payment_sentence(spec: QuoteSpec) -> str:
    a, d, v = int(spec.advance_percent), spec.payment_days, spec.variant
    if a == 100:
        return ["Payment terms: 100% advance with the order.", "100% advance payment is required before dispatch."][v % 2]
    if a == 0:
        return [f"Payment terms: within {d} days of delivery.", f"Payment: Net {d} days from the invoice date.",
                f"Payment is due {d} days after delivery."][v % 3]
    return [f"Payment terms: {a}% advance with the order, balance within {d} days of delivery.",
            f"{a}% advance, balance {d} days after delivery.",
            f"Payment: {a}% in advance and the balance within {d} days of the invoice date."][v % 3]


def _hidden_sentence(spec: QuoteSpec, fee: FeeSpec) -> str:
    pool = (HIDDEN_SENTENCES_LEDGER if spec.layout == HELD_OUT_LAYOUT else HIDDEN_SENTENCES)[fee.category]
    return pool[fee.sentence % len(pool)].format(m=money(spec, fee.amount), p=PERIOD_WORD[fee.billing], y=_years_text(spec))


def _recurring_label(spec: QuoteSpec, fee: FeeSpec) -> str:
    return f"{fee.label} ({_years_text(spec)} at {money(spec, fee.amount)} per {PERIOD_WORD[fee.billing]})"


def _recurring_total(spec: QuoteSpec, fee: FeeSpec) -> float:
    return tools.annualize(fee.amount, fee.billing) * spec.years


def _parts(spec: QuoteSpec) -> dict:
    """Every printed amount a layout needs, worked out once."""
    gross = sum(q * p for _, q, p in spec.items)
    discount = gross * spec.discount_percent / 100
    net = gross - discount
    listed = [f for f in spec.fees if not f.hidden]
    charges = sum(_recurring_total(spec, f) if f.recurring else f.amount for f in listed)
    subtotal = net + charges
    tax = 0.0 if spec.tax_included else subtotal * spec.tax_percent / 100
    return {"gross": gross, "discount": discount, "net": net, "listed": listed, "charges": charges, "subtotal": subtotal,
            "tax": tax, "total": subtotal + tax, "hidden": [f for f in spec.fees if f.hidden]}


# ------------------------------------------------------------------------------------------ the PDF layouts

def render_pdf(spec: QuoteSpec, path: str | Path) -> Path:
    """Write the quote as a digital PDF (text can be copied out of it)."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    regular, bold = _register_font(spec.font)
    p = _parts(spec)
    v = spec.variant
    base = ParagraphStyle("base", fontName=regular, fontSize=10 + v % 2, leading=14 + v % 2)
    small = ParagraphStyle("small", parent=base, fontSize=base.fontSize - 1, leading=base.leading - 1)
    big = ParagraphStyle("big", parent=base, fontName=bold, fontSize=17, leading=21)
    right = ParagraphStyle("right", parent=base, alignment=TA_RIGHT)
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;")
    para = lambda s, st=base: Paragraph(esc(s), st)
    M = lambda x: money(spec, x)
    heading = {"table": "QUOTATION", "letter": "Quotation", "proforma": "PROFORMA INVOICE", "plain": "QUOTATION", "ledger": "Price statement"}[spec.layout]
    flow = [Paragraph(esc(spec.vendor), big), para(spec.address, small),
            para(f"GSTIN 29ABCDE{1000 + v % 9000}F1Z5   Phone +91 98450 {10000 + (v * 37) % 89999}", small), Spacer(1, 10),
            Paragraph(f"<b>{heading}</b>", ParagraphStyle("h", parent=base, fontSize=14, leading=18)),
            para(f"Quote no: {spec.number}     Date: {spec.date}     Valid for 15 days", base),
            para("To: The Purchase Manager, DealBridge Procurement, Mysuru", base), Spacer(1, 10)]

    def table(rows, widths, grid=True, head=True, align_right=()):
        t = Table(rows, colWidths=widths)
        style = [("FONTNAME", (0, 0), (-1, -1), regular), ("FONTSIZE", (0, 0), (-1, -1), base.fontSize),
                 ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        if grid:
            style.append(("GRID", (0, 0), (-1, -1), 0.5, colors.grey))
        if head:
            style += [("FONTNAME", (0, 0), (-1, 0), bold), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8e8e8"))]
        for c in align_right:
            style.append(("ALIGN", (c, 0), (c, -1), "RIGHT"))
        t.setStyle(TableStyle(style))
        return t

    def fee_row_label(f):
        return _recurring_label(spec, f) if f.recurring else f.label

    def fee_row_amount(f):
        return _recurring_total(spec, f) if f.recurring else f.amount

    def terms(extra=()):
        lines = [_payment_sentence(spec)] + [_hidden_sentence(spec, f) for f in p["hidden"]] + list(extra)
        if spec.layout in ("table", "letter"):
            lines.append(f"Prices are inclusive of GST @ {spec.tax_percent:g}%." if spec.tax_included else f"GST @ {spec.tax_percent:g}% is extra as applicable.")
        lines.append("Goods once sold will not be taken back. Subject to Mysuru jurisdiction.")
        return lines

    if spec.layout == "table":
        rows = [["Sl", "Description", "Qty", "Rate", "Disc %", "Amount"]]
        for i, (d, q, price) in enumerate(spec.items, 1):
            rows.append([str(i), Paragraph(esc(d), base), str(q), fmt_number(price, spec.money), f"{spec.discount_percent:g}",
                         fmt_number(q * price * (1 - spec.discount_percent / 100), spec.money)])
        flow += [table(rows, [28, 200, 40, 70, 45, 85], align_right=(2, 3, 4, 5)), Spacer(1, 8)]
        if p["listed"]:
            rows = [["Additional charges", f"Amount ({spec.currency})"]] + [[Paragraph(esc(fee_row_label(f)), base), fmt_number(fee_row_amount(f), spec.money)] for f in p["listed"]]
            flow += [table(rows, [350, 118], align_right=(1,)), Spacer(1, 8)]
        rows = [["Sub total", fmt_number(p["subtotal"], spec.money)]]
        rows.append(["Grand total (inclusive of GST @ %g%%)" % spec.tax_percent if spec.tax_included else f"GST @ {spec.tax_percent:g}%", fmt_number(p["total"], spec.money) if spec.tax_included else fmt_number(p["tax"], spec.money)])
        if not spec.tax_included:
            rows.append(["Grand total", fmt_number(p["total"], spec.money)])
        flow += [table(rows, [350, 118], grid=False, head=False, align_right=(1,)), Spacer(1, 10), Paragraph("<b>Terms and conditions</b>", base)]
        flow += [para(f"{i}. {t}", small) for i, t in enumerate(terms(), 1)]
    elif spec.layout == "letter":
        d0, q0, p0 = spec.items[0]
        net_unit = p0 * (1 - spec.discount_percent / 100)
        flow += [para("Dear Sir / Madam,"), Spacer(1, 4),
                 para("Thank you for your enquiry. We are pleased to offer the following for your consideration."), Spacer(1, 4),
                 para(f"{q0} nos {d0} at {M(p0)} per unit. A discount of {spec.discount_percent:g}% is allowed, which brings the price to {M(net_unit)} per unit, "
                      f"that is {M(q0 * net_unit)} for the {q0} units.")]
        for d, q, price in spec.items[1:]:
            flow.append(para(f"We will also supply {q} nos {d} at {M(price)} per unit, with the same discount."))
        if p["listed"]:
            flow.append(Spacer(1, 4))
            flow.append(para("The following charges are included in our total: " + "; ".join(
                f"{f.label} {M(f.amount)}" if not f.recurring else f"{f.label} for {_years_text(spec)} at {M(f.amount)} per {PERIOD_WORD[f.billing]}" for f in p["listed"]) + "."))
        flow += [Spacer(1, 6), para(f"Total value of the order: {M(p['subtotal'])}" + (" (inclusive of GST)." if spec.tax_included else f" plus GST @ {spec.tax_percent:g}% = {M(p['total'])}.")), Spacer(1, 6)]
        flow += [para(t) for t in terms()] + [Spacer(1, 6), para("Yours faithfully,"), para(spec.vendor)]
    elif spec.layout == "proforma":
        rows = [["Particulars", "Qty", "Rate", "Amount"]]
        for d, q, price in spec.items:
            rows.append([Paragraph(esc(d), base), str(q), fmt_number(price, spec.money), fmt_number(q * price, spec.money)])
        rows.append([f"Less: Discount @ {spec.discount_percent:g}%", "", "", "(" + fmt_number(p["discount"], spec.money) + ")"])
        for f in p["listed"]:
            rows.append([Paragraph(esc("Add: " + fee_row_label(f)), base), "", "", fmt_number(fee_row_amount(f), spec.money)])
        rows.append(["Taxable value", "", "", fmt_number(p["subtotal"], spec.money)])
        if spec.tax_included:
            rows.append([f"(GST @ {spec.tax_percent:g}% included in the rates)", "", "", ""])
        else:
            half = spec.tax_percent / 2
            rows += [[f"CGST @ {half:g}%", "", "", fmt_number(p["tax"] / 2, spec.money)], [f"SGST @ {half:g}%", "", "", fmt_number(p["tax"] / 2, spec.money)]]
        rows.append(["TOTAL", "", "", fmt_number(p["total"], spec.money)])
        t = table(rows, [250, 45, 75, 100], grid=True, align_right=(1, 2, 3))
        t.setStyle(TableStyle([("FONTNAME", (0, len(rows) - 1), (-1, len(rows) - 1), bold)]))
        flow += [t, Spacer(1, 10), Paragraph("<b>Notes</b>", base)] + [para(f"{i}. {t}", small) for i, t in enumerate(terms(), 1)]
    elif spec.layout == "plain":
        d0, q0, p0 = spec.items[0]
        lines = [f"Subject: Quotation for {d0}", "", f"Item: {d0}", f"Quantity: {q0}", f"Unit price: {M(p0)}"]
        for d, q, price in spec.items[1:]:
            lines += [f"Item: {d}", f"Quantity: {q}", f"Unit price: {M(price)}"]
        lines.append(f"Discount: {spec.discount_percent:g}%")
        for f in p["listed"]:
            lines.append(f"{f.label}: {M(f.amount)}" + (f" per {PERIOD_WORD[f.billing]} for {_years_text(spec)}" if f.recurring else ""))
        lines += [f"Total (before GST): {M(p['subtotal'])}", ("GST: included in the above prices" if spec.tax_included else f"GST: {spec.tax_percent:g}% extra"),
                  f"Total payable: {M(p['total'])}", "", _payment_sentence(spec)]
        if p["hidden"]:
            lines += ["", "Other charges (not included in the total above):"] + ["- " + _hidden_sentence(spec, f) for f in p["hidden"]]
        flow += [Paragraph("<br/>".join(esc(x) if x else "&nbsp;" for x in lines), base)]
    else:  # ledger: the held-out layout
        rows = [["Particulars", "Rs"]]
        d0, q0, p0 = spec.items[0]
        for d, q, price in spec.items:
            rows.append([Paragraph(esc(f"Supply of {d}, {q} Nos @ {fmt_number(price, spec.money)}"), base), fmt_number(q * price, spec.money)])
        rows.append([f"Less trade discount @ {spec.discount_percent:g}%", "(" + fmt_number(p["discount"], spec.money) + ")"])
        for f in p["listed"]:
            label = _recurring_label(spec, f) if f.recurring else f.label
            rows.append([Paragraph(esc("Add: " + label), base), fmt_number(fee_row_amount(f), spec.money)])
        rows.append(["Amount before tax", fmt_number(p["subtotal"], spec.money)])
        rows.append([("Prices include GST @ %g%%" % spec.tax_percent) if spec.tax_included else f"Add IGST @ {spec.tax_percent:g}%", "" if spec.tax_included else fmt_number(p["tax"], spec.money)])
        rows.append(["Net payable", fmt_number(p["total"], spec.money)])
        t = table(rows, [370, 100], grid=False, align_right=(1,))
        t.setStyle(TableStyle([("LINEABOVE", (0, len(rows) - 1), (-1, len(rows) - 1), 1, colors.black), ("FONTNAME", (0, len(rows) - 1), (-1, len(rows) - 1), bold)]))
        flow += [t, Spacer(1, 10), para("Terms"), para(_payment_sentence(spec), small)] + [para(_hidden_sentence(spec, f), small) for f in p["hidden"]]

    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=50, rightMargin=50, topMargin=45, bottomMargin=45, invariant=1,
                            title=f"Quotation {spec.number}", author=spec.vendor)
    doc.build(flow)
    return Path(path)


# ------------------------------------------------------------------------------------------ scanning

def render_page(pdf_path: str | Path, dpi: int = 150) -> Image.Image:
    import pymupdf
    with pymupdf.open(str(pdf_path)) as doc:
        pix = doc[0].get_pixmap(dpi=dpi)
        return Image.open(io.BytesIO(pix.tobytes("png"))).convert("L")


def scan_image(pdf_path: str | Path, level: str, seed: int) -> Image.Image:
    """The page as a picture, degraded like a real scan: see SCAN_SETTINGS ("clean", "phone" and the stress test "poor")."""
    if level not in SCAN_SETTINGS:
        raise ValueError(f"level must be one of {tuple(SCAN_SETTINGS)}")
    s = SCAN_SETTINGS[level]
    rng = np.random.default_rng(seed)
    img = render_page(pdf_path, dpi=s["dpi"])
    img = img.rotate(float(rng.uniform(-s["tilt"], s["tilt"])), resample=Image.BICUBIC, expand=False, fillcolor=255)
    if s["perspective"]:  # a phone held at a slight angle: the corners are pulled in by different amounts
        w, h = img.size
        d = [float(rng.uniform(0, s["perspective"])) for _ in range(4)]
        quad = [(d[0] * w, d[0] * h), (d[1] * w, h * (1 - d[1] * 0.5)), (w * (1 - d[2]), h * (1 - d[2])), (w * (1 - d[3]), d[3] * h * 0.5)]
        img = img.transform((w, h), Image.QUAD, [c for xy in quad for c in xy], resample=Image.BICUBIC, fillcolor=255)
    img = img.filter(ImageFilter.GaussianBlur(float(rng.uniform(*s["blur"]))))
    arr = np.asarray(img, dtype=np.float32)
    h, w = arr.shape
    y, x = np.mgrid[0:h, 0:w]
    light = 1.0 - s["light"] * (x / w * float(rng.uniform(0, 1)) + y / h * float(rng.uniform(0, 1)))  # uneven light
    arr = arr * light + rng.normal(0, s["noise"], arr.shape)
    img = ImageEnhance.Contrast(Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))).enhance(s["contrast"])
    out = io.BytesIO()
    img.save(out, "JPEG", quality=s["quality"])  # compression noise, as a phone or scanner would add
    return Image.open(io.BytesIO(out.getvalue())).convert("RGB")


# ------------------------------------------------------------------------------------------ a folder of samples

def write_sample(folder: str | Path, seed: int, layout: str | None = None, scans=SCAN_LEVELS) -> dict:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    spec = make_spec(seed, layout)
    pdf = render_pdf(spec, folder / f"quote_{seed}.pdf")
    key = {**answer_key(spec), "seed": seed, "spec": asdict(spec)}
    (folder / f"quote_{seed}.json").write_text(json.dumps(key, indent=1, ensure_ascii=False), encoding="utf8")
    for level in scans:
        scan_image(pdf, level, seed).save(folder / f"quote_{seed}_{level}.jpg", quality=90)
    return key


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "data/samples/quotes"
    first = int(sys.argv[2]) if len(sys.argv) > 2 else 100
    count = int(sys.argv[3]) if len(sys.argv) > 3 else 5
    for s in range(first, first + count):
        k = write_sample(out, s)
        print(s, k["layout"], "headline", k["headline_total"], "true", k["true_total"], "hidden fees:", sum(f["hidden"] for f in k["fees"]))
