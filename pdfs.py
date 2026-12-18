"""A4: the documents of an agreed deal. Every figure comes from tools.py.

  quotation       what the customer may see: the item, quantity, list price, discount, net price, total, advance and balance, payment period
  deal summary    the seller's internal record: the same terms plus margin, profit, the cost of waiting for payment, health, approval,
                  the explanation and the fairness band. It is marked confidential and only seller-side pages offer it.
  purchase order  the buyer's order to the seller once both companies have signed off (authority.py)
  tax invoice     the seller's GST invoice, issued by Accounts Receivable: CGST 9% + SGST 9% for a supply inside Karnataka

The negotiation's money maths works before GST; only the tax invoice adds it. The selling company is fictional (company.py).
"""
import io
from datetime import date

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

import company
import tools
from rules import SellerPolicy, seller_policy
from xml.sax.saxutils import escape as esc
from scenarios import Scenario
from scoring import Approval
from tools import Offer

DARK = colors.HexColor("#0F3D33")
LIGHT = colors.HexColor("#EEF3F1")


def rupees(x: float) -> str:
    """Indian digit grouping (12,34,567), as on a real Indian quotation."""
    n = int(round(x))
    s = str(abs(n))
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ("-" if n < 0 else "") + "Rs " + ",".join(parts + [tail])


def _doc(title: str, flow: list) -> bytes:
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                      title=title, author="DealBridge").build(flow)
    return buf.getvalue()


def _table(rows: list[list[str]], widths, header: bool = True) -> Table:
    t = Table(rows, colWidths=widths)
    style = [("FONT", (0, 0), (-1, -1), "Helvetica", 9.5), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C5D2CD")),
             ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("TOPPADDING", (0, 0), (-1, -1), 4),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), DARK), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9.5)]
    t.setStyle(TableStyle(style))
    return t


def _terms(offer: Offer, s: Scenario) -> list:
    revenue, unpaid = tools.revenue(offer), tools.credit_exposure(offer)
    net = tools.net_unit_price(offer)
    rows = [["Item", "Qty", "List price", "Discount", "Net unit price", "Amount"],
            [s.product_name, str(offer.qty), rupees(offer.list_price), f"{offer.discount_percent:g}%", rupees(net), rupees(revenue)]]
    if offer.freebies_cost > 0:
        rows.append([f"Free extras (worth {rupees(offer.freebies_cost)})", "", "", "", "", "included"])
    if s.one_time_fees > 0:
        rows.append(["One-time fees (installation, delivery)", "", "", "", "", rupees(s.one_time_fees)])
    total = revenue + s.one_time_fees
    money = [["Total payable", rupees(total)],
             [f"Advance ({offer.advance_percent:g}% of the goods)", rupees(revenue - unpaid)],
             [f"Balance, due {offer.payment_days} days after delivery", rupees(total - (revenue - unpaid))]]
    return [_table(rows, [62 * mm, 14 * mm, 24 * mm, 18 * mm, 28 * mm, 28 * mm]), Spacer(1, 4 * mm),
            _table(money, [120 * mm, 54 * mm], header=False)]


def quotation_pdf(deal_id: int, offer: Offer, s: Scenario, seller: str | None = None, on: date | None = None, valid_days: int = 15,
                  letterhead: dict | None = None) -> bytes:
    """The quotation the buyer may see. No cost, margin or anything else private to the seller is on it."""
    seller = seller or (letterhead or company.SELLER)["name"]
    st = getSampleStyleSheet()
    on = on or date.today()
    flow = [Paragraph(f"<font color='#0F3D33'><b>Quotation Q-{deal_id}</b></font>", st["Title"]),
            Paragraph(f"From: {esc(seller)}<br/>To: {esc(s.customer_name)}<br/>Date: {on:%d %b %Y}. Valid for {valid_days} days.", st["Normal"]), Spacer(1, 5 * mm)]
    flow += _terms(offer, s)
    flow += [Spacer(1, 5 * mm), Paragraph("Taxes (GST) are not included and are charged as applicable. The terms above were agreed in negotiation "
                                          f"deal {deal_id}.", st["Normal"])]
    return _doc(f"Quotation Q-{deal_id}", flow)


def deal_summary_pdf(deal_id: int, offer: Offer, s: Scenario, approval: Approval | None, explanation: str = "", fairness_band: str | None = None,
                     on: date | None = None) -> bytes:
    """The seller's internal record of the deal: the terms plus the private figures. Confidential."""
    st = getSampleStyleSheet()
    rate = seller_policy().cost_of_capital_percent
    on = on or date.today()
    figures = [["Profit margin (after discount, free extras and the cost of waiting for payment)", f"{tools.margin_percent(offer, s.unit_cost, rate):.1f}%"],
               ["Profit", rupees(tools.profit(offer, s.unit_cost, rate))],
               ["Cost of waiting for payment", rupees(tools.financing_cost(offer, rate))],
               ["Still unpaid after the advance", rupees(tools.credit_exposure(offer))],
               ["Customer risk on file", s.customer_risk]]
    if approval is not None:
        figures.append(["Health", f"{approval.health.color} ({approval.status.replace('_', ' ')})"])
    if fairness_band:
        figures.append(["Fairness", fairness_band])
    flow = [Paragraph(f"<font color='#0F3D33'><b>Deal summary, deal {deal_id}</b></font>", st["Title"]),
            Paragraph(f"CONFIDENTIAL: the seller's internal figures. Customer: {esc(s.customer_name)}. Date: {on:%d %b %Y}.", st["Normal"]), Spacer(1, 5 * mm)]
    flow += _terms(offer, s)
    flow += [Spacer(1, 5 * mm), _table(figures, [120 * mm, 54 * mm], header=False)]
    if approval is not None and approval.health.reasons:
        flow += [Spacer(1, 4 * mm), Paragraph("<b>Why:</b> " + " ".join(approval.health.reasons), st["Normal"])]
    if explanation:
        flow += [Spacer(1, 4 * mm), Paragraph("<b>Explain this deal:</b> " + explanation.replace("\n", "<br/>"), st["Normal"])]
    return _doc(f"Deal summary {deal_id}", flow)


# ------------------------------------------------------------------ after the sign-offs: the purchase order and the tax invoice

_ONES = ("", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen",
         "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen")
_TENS = ("", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety")


def _below_100(n: int) -> str:
    return _ONES[n] if n < 20 else (_TENS[n // 10] + (" " + _ONES[n % 10] if n % 10 else ""))


def _below_1000(n: int) -> str:
    head = f"{_ONES[n // 100]} Hundred" if n >= 100 else ""
    tail = _below_100(n % 100)
    return " ".join(p for p in (head, tail) if p)


def amount_in_words(x: float) -> str:
    """Rupees in words the Indian way (crore, lakh, thousand), as printed on an Indian invoice."""
    n = int(round(x))
    if n == 0:
        return "Rupees Zero Only"
    parts = []
    for size, name in ((10_000_000, "Crore"), (100_000, "Lakh"), (1000, "Thousand")):
        if n >= size:
            parts.append(f"{_below_1000(n // size) if size == 10_000_000 else _below_100(n // size)} {name}")
            n %= size
    if n:
        parts.append(_below_1000(n))
    return "Rupees " + " ".join(parts) + " Only"


def _parties(left: tuple[str, str], right: tuple[str, str]) -> Table:
    st = getSampleStyleSheet()
    t = Table([[Paragraph(f"<b>{left[0]}</b><br/>{left[1]}", st["Normal"]), Paragraph(f"<b>{right[0]}</b><br/>{right[1]}", st["Normal"])]],
              colWidths=[87 * mm, 87 * mm])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#C5D2CD")), ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C5D2CD")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (-1, -1), LIGHT)]))
    return t


def _seller_block(letterhead: dict | None = None) -> str:
    """The seller's name, address, GSTIN and email; a field the company left empty on the Admin page is left out."""
    c = {k: esc(str(v).strip()).replace("\n", "<br/>") for k, v in (letterhead or company.SELLER).items()}
    return "<br/>".join(x for x in (c["name"], c["address"], f"GSTIN {c['gstin']}" if c["gstin"] else "", c["email"]) if x)


def _fiction(st, letterhead: dict):
    """The fiction note while the built-in company is in use (company.fiction_note); nothing once a company has its own letterhead."""
    note = company.fiction_note(letterhead)
    return Paragraph(f"<font size='7' color='#6B7B75'>{note}</font>", st["Normal"]) if note else Spacer(1, 0)


def purchase_order_pdf(deal_id: int, offer: Offer, s: Scenario, number: str, on: date, buyer_city: str = "", requisition: str = "",
                       letterhead: dict | None = None) -> bytes:
    """The buyer's order to the seller at the negotiated terms, issued after both companies' sign-offs. Prices are before GST.
    letterhead: the selling company's details (company.SELLER's fields); None: the main one's."""
    letterhead = letterhead or company.SELLER
    st = getSampleStyleSheet()
    refs = f"Negotiation: deal {deal_id}. Quotation: Q-{deal_id}." + (f" Requisition: {requisition}." if requisition else "")
    flow = [Paragraph(f"<font color='#0F3D33'><b>Purchase Order {number}</b></font>", st["Title"]),
            Paragraph(f"Date: {on:%d %b %Y}. {refs}", st["Normal"]), Spacer(1, 4 * mm),
            _parties(("Buyer", f"{esc(s.customer_name)}<br/>{company.buyer_address(buyer_city, s.customer_name)}"), ("Supplier", _seller_block(letterhead))),
            Spacer(1, 5 * mm)]
    flow += _terms(offer, s)
    terms = ["Delivery: within 15 days of this order, to the buyer's address, with a delivery challan.",
             f"Payment: {offer.advance_percent:g}% advance against this order; the balance {offer.payment_days} days after the goods are "
             "received and accepted (goods received note).",
             "Invoice: a GST tax invoice quoting this order number. Payment follows a three-way match of this order, the goods received "
             "note and the invoice.",
             "GST is charged extra as applicable. Warranty as per the manufacturer."]
    flow += [Spacer(1, 5 * mm), Paragraph("<b>Terms</b>", st["Normal"])] + [Paragraph(f"&bull; {t}", st["Normal"]) for t in terms]
    flow += [Spacer(1, 10 * mm), Paragraph(f"For {esc(s.customer_name)}: authorised signatory (Procurement)", st["Normal"]), Spacer(1, 8 * mm), _fiction(st, letterhead)]
    return _doc(f"Purchase Order {number}", flow)


def tax_invoice_pdf(deal_id: int, offer: Offer, s: Scenario, number: str, on: date, buyer_city: str = "", po_number: str = "",
                    letterhead: dict | None = None) -> bytes:
    """The seller's GST tax invoice: the goods at the agreed price, one-time fees, CGST 9% and SGST 9%, the advance and the balance."""
    letterhead = letterhead or company.SELLER
    st = getSampleStyleSheet()
    goods = tools.revenue(offer)
    taxable = goods + s.one_time_fees
    half = company.GST_PERCENT / 2
    cgst = sgst = round(taxable * half / 100, 2)
    total = taxable + cgst + sgst
    advance = goods * offer.advance_percent / 100 * (1 + company.GST_PERCENT / 100)
    rows = [["Description", "HSN", "Qty", "Rate", "Taxable value"],
            [f"{s.product_name} ({offer.discount_percent:g}% discount)", company.HSN.get(s.product_name, ""), str(offer.qty),
             rupees(tools.net_unit_price(offer)), rupees(goods)]]
    if s.one_time_fees > 0:
        rows.append(["Installation and delivery", "9987", "1", rupees(s.one_time_fees), rupees(s.one_time_fees)])
    if offer.freebies_cost > 0:
        rows.append([f"Free extras (worth {rupees(offer.freebies_cost)}), no charge", "", "", "", rupees(0)])
    money = [["Taxable value", rupees(taxable)], [f"CGST {half:g}%", rupees(cgst)], [f"SGST {half:g}%", rupees(sgst)],
             ["Invoice total", rupees(total)], [f"Less advance received ({offer.advance_percent:g}% of the goods, with GST)", rupees(advance)],
             [f"Balance payable within {offer.payment_days} days", rupees(total - advance)]]
    flow = [Paragraph(f"<font color='#0F3D33'><b>Tax Invoice {number}</b></font>", st["Title"]),
            Paragraph(f"Date: {on:%d %b %Y}. Your order: {po_number or '-'}. Place of supply: Karnataka (29). Reverse charge: no.", st["Normal"]),
            Spacer(1, 4 * mm),
            _parties(("Supplier", _seller_block(letterhead)), ("Bill to", f"{esc(s.customer_name)}<br/>{company.buyer_address(buyer_city, s.customer_name)}")), Spacer(1, 5 * mm),
            _table(rows, [70 * mm, 16 * mm, 14 * mm, 34 * mm, 40 * mm]), Spacer(1, 4 * mm),
            _table(money, [120 * mm, 54 * mm], header=False), Spacer(1, 3 * mm),
            Paragraph(f"<b>Amount in words:</b> {amount_in_words(total)}", st["Normal"]), Spacer(1, 3 * mm),
            Paragraph((f"<b>Pay to:</b> {esc(letterhead['bank'])}. " if letterhead["bank"].strip() else "")
                      + "Delayed payment carries interest as agreed in the contract.", st["Normal"]),
            Spacer(1, 10 * mm), Paragraph(f"For {esc(letterhead['name'])}: authorised signatory (Accounts)", st["Normal"]), Spacer(1, 8 * mm),
            _fiction(st, letterhead)]
    return _doc(f"Tax Invoice {number}", flow)
