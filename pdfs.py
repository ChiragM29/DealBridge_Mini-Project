"""A4: a quotation PDF for the buyer and a deal-summary PDF for the seller, from the agreed deal. Every figure comes from tools.py.

  quotation      what the customer may see: the item, quantity, list price, discount, net price, total, advance and balance, payment period
  deal summary   the seller's internal record: the same terms plus margin, profit, the cost of waiting for payment, health, approval,
                 the explanation and the fairness band. It is marked confidential and only seller-side pages offer it.

Taxes are not added: the project's money maths works before GST, and the quotation says so.
"""
import io
from datetime import date

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

import tools
from rules import SellerPolicy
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


def quotation_pdf(deal_id: int, offer: Offer, s: Scenario, seller: str = "DealBridge Hardware", on: date | None = None, valid_days: int = 15) -> bytes:
    """The quotation the buyer may see. No cost, margin or anything else private to the seller is on it."""
    st = getSampleStyleSheet()
    on = on or date.today()
    flow = [Paragraph(f"<font color='#0F3D33'><b>Quotation Q-{deal_id}</b></font>", st["Title"]),
            Paragraph(f"From: {seller}<br/>To: {s.customer_name}<br/>Date: {on:%d %b %Y}. Valid for {valid_days} days.", st["Normal"]), Spacer(1, 5 * mm)]
    flow += _terms(offer, s)
    flow += [Spacer(1, 5 * mm), Paragraph("Taxes (GST) are not included and are charged as applicable. The terms above were agreed in negotiation "
                                          f"deal {deal_id}.", st["Normal"])]
    return _doc(f"Quotation Q-{deal_id}", flow)


def deal_summary_pdf(deal_id: int, offer: Offer, s: Scenario, approval: Approval | None, explanation: str = "", fairness_band: str | None = None,
                     on: date | None = None) -> bytes:
    """The seller's internal record of the deal: the terms plus the private figures. Confidential."""
    st = getSampleStyleSheet()
    rate = SellerPolicy().cost_of_capital_percent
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
            Paragraph(f"CONFIDENTIAL: the seller's internal figures. Customer: {s.customer_name}. Date: {on:%d %b %Y}.", st["Normal"]), Spacer(1, 5 * mm)]
    flow += _terms(offer, s)
    flow += [Spacer(1, 5 * mm), _table(figures, [120 * mm, 54 * mm], header=False)]
    if approval is not None and approval.health.reasons:
        flow += [Spacer(1, 4 * mm), Paragraph("<b>Why:</b> " + " ".join(approval.health.reasons), st["Normal"])]
    if explanation:
        flow += [Spacer(1, 4 * mm), Paragraph("<b>Explain this deal:</b> " + explanation.replace("\n", "<br/>"), st["Normal"])]
    return _doc(f"Deal summary {deal_id}", flow)
