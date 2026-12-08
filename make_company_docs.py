"""Write the company documents folder: corporate-format handbooks, forms and one deal from start to end for the two FICTIONAL demo
companies (Sahyadri Systems, the seller, and Deccan Tech, one of the buyers), a vendor's draft contract with the contract checker's
report, three REAL contracts (US SEC filings, from CUAD) and the two REAL Government of India documents the handbooks cite.

    python make_company_docs.py                     writes ../DealBridge Company Documents
    python make_company_docs.py "D:\\some\\folder"   writes there

Every rule, limit, price and name is read from the project's own files (data/seller_policy.txt and data/buyer_policy.txt, which the
two AIs read; authority.py; auth.py; data/products.csv; company.py), and the deal documents are printed by the same code as the
website (pdfs.py), so the folder always says what the system does. The real files come from data/real_documents (see eval_cuad.py).
The vendor's draft contract is also saved among the website's Contract check samples.
"""
import csv
import json
import re
import shutil
import sys
import zipfile
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

import auth
import authority
import company
import contracts
import pdfs
from scenarios import Scenario
from tools import Offer

HERE = Path(__file__).resolve().parent
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent / "DealBridge Company Documents"
REAL = HERE / "data" / "real_documents"
SAMPLES = HERE / "data" / "samples" / "contracts"
NAME = {role: name for _, name, role in auth.DEMO_USERS}

# ------------------------------------------------------------------------------------------------ look and feel

ss = getSampleStyleSheet()
BODY = ParagraphStyle("body", parent=ss["Normal"], fontName="Helvetica", fontSize=9.5, leading=13.6, spaceAfter=4)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8.2, leading=11.2, spaceBefore=3, textColor=colors.HexColor("#4A5A54"))
NOTE = ParagraphStyle("note", parent=SMALL, leftIndent=14, spaceAfter=3)
H1 = ParagraphStyle("h1", parent=BODY, fontName="Helvetica-Bold", fontSize=17, leading=21, spaceAfter=4)
SUB = ParagraphStyle("sub", parent=BODY, fontSize=10, textColor=colors.HexColor("#4A5A54"), spaceAfter=8)
H2 = ParagraphStyle("h2", parent=BODY, fontName="Helvetica-Bold", fontSize=11.5, leading=15, spaceBefore=9, spaceAfter=4, keepWithNext=1)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=8.6, leading=11.2, spaceAfter=0)
HEAD = ParagraphStyle("head", parent=CELL, fontName="Helvetica-Bold", textColor=colors.white)
CLAUSE = ParagraphStyle("clause", parent=BODY, spaceBefore=4)

SELLER = {"name": company.SELLER["name"], "line": f"{company.SELLER['line']} · Bengaluru · GSTIN {company.SELLER['gstin']}",
          "mark": "SS", "color": "#0F3D33", "accent": "#E3A13B", "fictional": True}
DEALBRIDGE = {"name": "DealBridge", "line": "Mini project · Department of CSE (AI & ML) · Vidyavardhaka College of Engineering, Mysuru",
              "mark": "DB", "color": "#16201C", "accent": "#E3A13B", "fictional": False}
FICTION_FOOTER = "Fictional company made for the DealBridge academic project (VVCE). Not a real company; numbers marked (sample) only show the format."


def buyer_brand(c: dict) -> dict:
    return {"name": c["name"], "line": f"{c['sector']} · {c['city']}, Karnataka (fictional address) · GSTIN 29AACCD5678Q1Z2 (sample)",
            "mark": "".join(w[0] for w in c["name"].split()[:2]).upper(), "color": "#1F3A5F", "accent": "#8FB3E0", "fictional": True}


def p(text: str, style=BODY) -> Paragraph:
    return Paragraph(text, style)


def t(text: str) -> str:
    return escape(text)


def h2(text: str, brand: dict) -> Paragraph:
    return Paragraph(f"<font color='{brand['color']}'>{t(text)}</font>", H2)


def table(rows: list[list], widths: list[float], brand: dict, header: bool = True) -> Table:
    data = [[c if isinstance(c, Paragraph) else Paragraph(t(str(c)), HEAD if header and i == 0 else CELL) for c in row] for i, row in enumerate(rows)]
    tb = Table(data, colWidths=[w * mm for w in widths], repeatRows=1 if header else 0, spaceAfter=3)
    style = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C5D2CD")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(brand["color"])))
    tb.setStyle(TableStyle(style))
    return tb


def control(brand: dict, rows: list[tuple[str, str]]) -> Table:
    """The document-control box under the title: number, version, dates, owner, approver, classification."""
    cells, line = [], []
    for k, v in rows:
        line += [Paragraph(f"<b>{t(k)}</b>", CELL), Paragraph(t(v), CELL)]
        if len(line) == 4:
            cells.append(line)
            line = []
    if line:
        cells.append(line + [Paragraph("", CELL)] * (4 - len(line)))
    tb = Table(cells, colWidths=[30 * mm, 57 * mm, 30 * mm, 57 * mm], spaceAfter=8)
    tb.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor(brand["color"])), ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#C5D2CD")),
                            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F2F5F4")), ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#F2F5F4")),
                            ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    return tb


def _decor(brand: dict, docno: str, version: str, title: str):
    def draw(canvas, doc):
        w, h = A4
        canvas.saveState()
        canvas.setFillColor(colors.HexColor(brand["color"]))
        canvas.rect(0, h - 21 * mm, w, 21 * mm, stroke=0, fill=1)
        canvas.setFillColor(colors.HexColor(brand["accent"]))
        canvas.roundRect(15 * mm, h - 16.5 * mm, 12 * mm, 12 * mm, 2.5 * mm, stroke=0, fill=1)
        canvas.setFillColor(colors.HexColor(brand["color"]))
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawCentredString(21 * mm, h - 12 * mm, brand["mark"])
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 12.5)
        canvas.drawString(31 * mm, h - 10.5 * mm, brand["name"])
        canvas.setFont("Helvetica", 7.6)
        canvas.drawString(31 * mm, h - 15 * mm, brand["line"][:125])
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(w - 15 * mm, h - 10.5 * mm, title[:58])
        canvas.setStrokeColor(colors.HexColor("#C5D2CD"))
        canvas.line(15 * mm, 15 * mm, w - 15 * mm, 15 * mm)
        canvas.setFillColor(colors.HexColor("#4A5A54"))
        canvas.setFont("Helvetica", 7.5)
        canvas.drawString(15 * mm, 11 * mm, f"{docno} · Version {version}")
        canvas.drawRightString(w - 15 * mm, 11 * mm, f"Page {doc.page}")
        if brand["fictional"]:
            canvas.setFont("Helvetica-Oblique", 6.6)
            canvas.drawCentredString(w / 2, 6.5 * mm, FICTION_FOOTER)
        canvas.restoreState()
    return draw


def build(path: Path, brand: dict, docno: str, version: str, title: str, flow: list) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=29 * mm, bottomMargin=20 * mm,
                            title=title, author=brand["name"])
    deco = _decor(brand, docno, version, title)
    doc.build(flow, onFirstPage=deco, onLaterPages=deco)
    return path


def signature(lines: list[str]) -> Table:
    cells = [[Paragraph(f"<br/><br/>______________________________<br/>{t(x)}", CELL) for x in lines]]
    tb = Table(cells, colWidths=[174 / len(lines) * mm] * len(lines))
    tb.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return tb


def policy_flow(path: Path, brand: dict) -> list:
    """A policy file the AIs read (data/*_policy.txt), set as a handbook: headings, rules in bold, Why and Example notes."""
    flow = []
    for line in path.read_text(encoding="utf8").splitlines()[2:]:
        s = line.strip()
        if not s:
            continue
        if s.isupper() and len(s) < 60:
            flow.append(h2(s.title().replace(" Ai", " AI"), brand))
            continue
        m = re.match(r"^((?:S|B|SG|BG)\d+)\.\s+(.*)$", s)
        if m:
            head = re.match(r"^([^.]{2,70}?)\.(?:\s+(.*))?$", m.group(2))
            text = (f"<b>{m.group(1)}  {t(head.group(1))}.</b> {t(head.group(2) or '')}" if head else f"<b>{m.group(1)}</b>  {t(m.group(2))}")
            flow.append(p(text, CLAUSE))
        elif s.startswith(("Why:", "Example:")):
            flow.append(p(f"<i>{t(s)}</i>", NOTE))
        elif s.startswith("- "):
            flow.append(p("&bull; " + t(s[2:]), NOTE))
        else:
            flow.append(p(t(s)))
    return flow


def contract_flow(text: str) -> list:
    """A contract written as numbered clauses, set with the clause headings in bold."""
    flow = []
    for block in [b.strip() for b in text.strip().split("\n\n") if b.strip()]:
        head, _, body = block.partition("\n")
        flow.append(p(f"<b>{t(head)}</b><br/>{t(body)}" if body else f"<b>{t(head)}</b>", CLAUSE))
    return flow


def lakh(x: float) -> str:
    return f"Rs {x / 100_000:g} lakh"


# ------------------------------------------------------------------------------------------------ the two companies' contracts

STANDARD_TERMS = """1. Parties and Purpose
These Standard Terms of Sale apply to every order placed with Sahyadri Systems Pvt. Ltd., Bengaluru (the "Supplier") by a business customer (the "Customer"), unless both parties sign different terms.

2. Quotations and Orders
A quotation is valid for 15 days. An order is accepted when the Supplier confirms it in writing with a sales order number.

3. Price
The prices for the goods are set out in the quotation. The prices stay fixed for the whole term of the order and can be changed only by a written amendment signed by both parties.

4. Charges and Taxes
Apart from GST, the Customer pays only the prices in the quotation, which are all-inclusive.

5. Payment
The Customer shall pay each invoice within 45 days of the invoice date. Any advance agreed in the quotation is payable with the purchase order.

6. Late Payment
If the Customer does not pay an invoice by its due date, interest at 1.5% per month is payable on the overdue amount from the due date until the date of payment.

7. Delivery and Acceptance
The Supplier delivers within 15 days of the purchase order to the Customer's address with a delivery challan. The Customer checks the goods on delivery and records a goods received note; goods not rejected within 7 days are accepted.

8. Term and Renewal
Each order runs until the goods are delivered and paid for, and does not renew automatically.

9. Termination
Either party may terminate an order for convenience by giving 30 days' written notice to the other party.

10. Warranty
The Supplier warrants that the goods will be free from defects for 12 months from delivery and will repair or replace any defective goods free of charge.

11. Limitation of Liability
Nothing in these terms limits liability for fraud or for death caused by negligence, but all other liability of either party shall not exceed the value of the order concerned.

12. Indemnity
Each party shall indemnify the other against third-party claims caused by its own negligence.

13. Confidentiality
Each party keeps the other party's business information confidential and uses it only for the order.

14. Governing Law and Disputes
These terms are governed by the laws of India. Any dispute shall be settled by arbitration in Bengaluru."""

VENDOR_DRAFT = """MASTER SUPPLY AGREEMENT (VENDOR DRAFT 0.3, FOR REVIEW)

1. Parties and Purpose
This Master Supply Agreement is made between Sahyadri Systems Pvt. Ltd., Bengaluru (the "Supplier") and Deccan Tech, Mysuru (the "Customer") for the supply of IT hardware.

2. Price
The Supplier may revise the prices at any time at its sole discretion by notice to the Customer.

3. Charges
The Supplier may add delivery, packing, installation and other charges at actuals.

4. Payment
The Customer shall pay each invoice within 30 days of the invoice date.

5. Term and Renewal
This Agreement runs for 24 months and shall renew automatically for successive periods of 24 months unless the Customer gives 90 days' written notice before the end of the current term.

6. Exclusivity
The Customer shall buy all its requirements of IT hardware exclusively from the Supplier during the term.

7. Termination
Only the Supplier may terminate this Agreement, at any time and without cause.

8. Warranty
The goods are supplied as is, without any warranty.

9. Liability
The Customer's liability for any loss or damage under this Agreement is unlimited.

10. Indemnity
The Customer shall indemnify the Supplier against any and all claims of any kind.

11. Governing Law
This Agreement is governed by the laws of Singapore and the courts of Singapore have exclusive jurisdiction."""


# ------------------------------------------------------------------------------------------------ the documents

def read_me(folder: Path, buyer: dict) -> None:
    rows = [["What", "Fictional or real", "Folder"],
            ["Sahyadri Systems Pvt. Ltd., the selling company", "Fictional: made up for the project; registration numbers are samples", "1"],
            [f"{buyer['name']}, a buying company", "Fictional: one of the 50 made-up customers in the demo data", "2"],
            ["One deal from requisition to payment", "Fictional deal, printed by DealBridge's own code", "3"],
            ["The vendor's draft contract and its check", "Fictional draft, written to show the contract checker", "4"],
            ["Three contracts filed with the US SEC", "Real, unchanged (CUAD dataset, CC BY 4.0)", "4"],
            ["MSMED Act 2006; Manual for Procurement of Goods 2024", "Real, official copies from Government of India websites", "5"]]
    folders = [["Folder", "What is in it"],
               ["1 Sahyadri Systems (seller)", "Company profile, sales and credit policy (the rules the Seller AI Meera follows), delegation of authority, standard terms of sale, price list"],
               [f"2 {buyer['name']} (buyer)", "Procurement policy (the rules the Buyer AI Rohan follows) with the legal rules behind it, delegation of authority"],
               ["3 One deal from start to end", "Deal file with the timeline, purchase requisition, quotation, purchase order, goods received note, tax invoice, payment advice"],
               ["4 Contracts", "The vendor's draft master supply agreement, the contract checker's report on it, and three real contracts with how the checker did on them"],
               ["5 Real laws and government rules", "The MSMED Act 2006 and the Manual for Procurement of Goods 2024 (official PDFs), the Act's text read by DealBridge's OCR, and how DealBridge follows them"]]
    flow = [p("Company documents for the DealBridge demonstration", H1),
            p("The documents two companies use when they do a deal, in the format a real company uses, to go with the DealBridge prototype.", SUB),
            p("Every rule, limit, price and name in these documents is the one the system enforces: they were read from the project's own files when "
              "this folder was made (make_company_docs.py), and the deal documents are printed by the same code as the website."),
            h2("What is fictional and what is real", DEALBRIDGE), table(rows, [72, 82, 20], DEALBRIDGE),
            p("Real companies do not publish their pricing limits, credit rules or approval powers, and putting a real company's name on made-up "
              "figures (calling it high-risk, for example) would be false. So the two companies are fictional, but their documents follow the format "
              "and the rules of real companies, and the contracts in folder 4 and the laws in folder 5 are real.", SMALL),
            h2("The folders", DEALBRIDGE), table(folders, [52, 122], DEALBRIDGE),
            h2("Using them in the demonstration", DEALBRIDGE),
            p("&bull; '01 Two-device demonstration, step by step' (next to this file) is the order of the live demonstration, with the "
              "website's own button names."),
            p("&bull; Show a handbook next to the website: the rule numbers (S1 to S12, B1 to B9) are the ones the rule gate cites on every refused offer."),
            p("&bull; The delegation of authority explains the sign-offs on a deal's Approve step: who signs, and why (DOA-S1 to DOA-S4, DOA-B0 to DOA-B2)."),
            p("&bull; The vendor's draft contract is also among the samples on the Contract check page; the report in folder 4 is what it finds."),
            p("&bull; One of the real contracts can be checked on the website as well (the samples whose names start with REAL).")]
    build(folder / "00 Read me first.pdf", DEALBRIDGE, "DB-DOC-00", "1.0", "Read me first", flow)


def demo_sheet(folder: Path, buyer: dict) -> None:
    """The live demonstration on two devices, one for each company, with the website's own button names."""
    b, s = buyer["name"], company.SELLER["short"]
    rows = [["#", "Device", "Log in as", "What to do", "What the other device shows"],
            ["1", "A (buyer)", f"{NAME['requester']}, Requester", "Requisitions > New requisition: " + b + ", Administration, Office printer, 20, "
             "budget 317000, a reason > Raise requisition", "-"],
            ["2", "A", f"{NAME['purchase_manager']}, Purchase Manager", "Approvals & tasks > Approve (DOA-B0)", "-"],
            ["3", "A", f"{NAME['procurement_officer']}, Procurement Officer", "Requisitions > Send the purchase request > Who negotiates for you: "
             "Rohan, my AI > Send request", f"B: log in as {NAME['salesperson']}, Salesperson > Deals: the new deal appears; open it"],
            ["4", "Both", "-", "Watch Rohan and Meera bargain (about 13 messages). Each side sees only its own figures: the seller its margin, "
             "the buyer its budget and total cost", "Each new message appears on the other device by itself within a few seconds"],
            ["5", "B (seller)", f"{NAME['director']}, Director", "Approvals & tasks > Sign off (12% off: DOA-S4)", "A: the deal waits for sign-offs"],
            ["6", "A", f"{NAME['purchase_manager']}, Purchase Manager", "Approvals & tasks > Sign off (Rs 3.17 lakh: DOA-B1)",
             "Both: the purchase order and sales order numbers; the purchase order PDF on the deal's Close step"],
            ["7", "B", f"{NAME['accounts_receivable']}, Accounts Receivable", "Approvals & tasks > Issue the tax invoice", "A: the tax invoice PDF"],
            ["8", "A", f"{NAME['stores']}, Stores", "Approvals & tasks > Record the goods received", "-"],
            ["9", "A", f"{NAME['accounts_payable']}, Accounts Payable", "Approvals & tasks > Match and release the payment", "B: 'Three-way match done, payment released' is ticked on the deal"],
            ["10", "B", f"{NAME['accounts_receivable']}, Accounts Receivable", "Approvals & tasks > Confirm the payment arrived",
             "Both: Paid: the deal is complete. The reminders stop"]]
    flow = [p("Two-device demonstration, step by step", H1),
            p(f"One deal between {b} (the buyer, device A) and {s} (the seller, device B), from the requisition to the payment", SUB),
            p("<b>Before you start.</b> Both devices open the same address: the website on the internet (the hf.space link), or the laptop's "
              "address on the same Wi-Fi (start it with <font face='Courier'>$env:HOST = \"0.0.0.0\"; python serve_web.py</font> and open "
              "http://&lt;laptop IP&gt;:8000). On the laptop, run <font face='Courier'>python clear_test_deals.py</font> first so the Deals board is "
              "empty. To change person, use Log out at the bottom of the menu, then pick the next person on the login page."),
            table(rows, [8, 18, 36, 64, 48], DEALBRIDGE),
            h2("What to point out", DEALBRIDGE),
            p("&bull; Step 4: every offer is checked in code against the company's rules (S1 to S12, B1 to B9) before it is sent; the AI cannot "
              "break them, and neither can a person who takes over."),
            p("&bull; Steps 5 and 6: who signs is decided by value and risk (the delegation of authority in folders 1 and 2), not by the AI."),
            p("&bull; Steps 6 to 10: each step opens only after the one before it; Accounts Payable cannot pay before the goods received note "
              "and the invoice are in (the three-way match)."),
            p("This deal is recorded, so it replays without using the AI's daily limit. Any other request is negotiated live.", SMALL)]
    build(folder / "01 Two-device demonstration, step by step.pdf", DEALBRIDGE, "DB-DOC-01", "1.0", "Two-device demonstration", flow)


def seller_docs(folder: Path, products: list[dict]) -> None:
    c = company.SELLER
    people = [["Role", "Person (demo)", "What they do in a deal"],
              ["Salesperson", NAME["salesperson"], "Answers purchase requests; lets Meera (the Seller AI) negotiate inside the rules, or negotiates herself"],
              ["Sales Manager", NAME["sales_manager"], "Decides on borderline deals (S9, DOA-S1); watches the dashboard, cash forecast and audit log"],
              ["Credit Controller", NAME["credit_controller"], f"Signs off more than {authority.CREDIT_DAYS} days of credit to a medium- or high-risk customer (DOA-S2)"],
              ["Legal Manager", NAME["legal_manager"], f"Reviews the contract of every deal of {lakh(authority.LEGAL_VALUE)} or more (DOA-S3)"],
              ["Director", NAME["director"], f"Signs deals of {lakh(authority.DIRECTOR_VALUE)} or more, or with a discount of {authority.DIRECTOR_DISCOUNT:g}% or more (DOA-S4)"],
              ["Accounts Receivable", NAME["accounts_receivable"], "Issues the GST tax invoice, follows up the payment and confirms when it arrives"]]
    reg = [["Registered name", c["name"]], ["Business", c["line"]], ["Registered office", c["address"]], ["CIN", c["cin"]], ["GSTIN", c["gstin"]],
           ["Phone", c["phone"]], ["Email", c["email"]], ["Bank", c["bank"]]]
    catalogue = [["Product", "HSN", "List price per unit"]] + [[x["name"], company.HSN.get(x["name"], ""), pdfs.rupees(float(x["list_price"]))] for x in products]
    flow = [p("Company profile", H1), p(f"{c['name']}: {c['line']}", SUB),
            control(SELLER, [("Document no.", "SS-ADM-001"), ("Version", "1.0"), ("Effective", "1 April 2026"), ("Owner", "Director"),
                             ("Approved by", f"{NAME['director']}, Director"), ("Classification", "Public")]),
            h2("Who we are", SELLER),
            p(f"{c['name']} sells, installs and maintains computers, printers, network and power equipment for small and medium businesses across "
              "Karnataka, from its office in Bengaluru. Customers are offices, schools, hospitals and traders who buy in tens of units, usually on "
              "credit of 30 to 60 days. Every deal is negotiated inside the company's sales and credit policy, partly by Meera, the company's "
              "AI negotiator, and approved by the people in the delegation of authority."),
            h2("Registration and contact", SELLER), table(reg, [42, 132], SELLER, header=False),
            h2("What we sell", SELLER), table(catalogue, [80, 30, 64], SELLER),
            h2("Our people in a deal", SELLER), table(people, [34, 32, 108], SELLER),
            h2("The documents that govern our deals", SELLER),
            p("&bull; SS-SAL-POL-002 Sales and credit policy handbook &bull; SS-FIN-DOA-003 Delegation of authority &bull; SS-LEG-TC-004 Standard "
              "terms and conditions of sale &bull; SS-SAL-PL-005 Price list")]
    build(folder / "01 Company profile.pdf", SELLER, "SS-ADM-001", "1.0", "Company profile", flow)

    flow = [p("Sales and credit policy handbook", H1), p("Which deals the company may accept, and on what terms", SUB),
            control(SELLER, [("Document no.", "SS-SAL-POL-002"), ("Version", "2.0"), ("Effective", "1 April 2026"), ("Next review", "31 March 2027"),
                             ("Owner", f"{NAME['sales_manager']}, Sales Manager"), ("Approved by", f"{NAME['director']}, Director"),
                             ("Applies to", "Sales team, Seller AI (Meera)"), ("Classification", "Internal")]),
            p("This is the handbook Meera, the company's AI negotiator, reads before every message (data/seller_policy.txt in DealBridge), and the "
              "rules S1 to S12 are checked in code on every offer, whether Meera or a salesperson makes it.", SMALL)]
    flow += policy_flow(HERE / "data" / "seller_policy.txt", SELLER)
    flow += [h2("Who may approve what", SELLER),
             p("Borderline deals go to the Sales Manager (S9). After a deal is agreed, the sign-offs of the delegation of authority (SS-FIN-DOA-003) "
               "follow: the Credit Controller, the Legal Manager and the Director, each when their condition applies."),
             Spacer(1, 6 * mm), signature([f"{NAME['sales_manager']}, Sales Manager (owner)", f"{NAME['director']}, Director (approved)"])]
    build(folder / "02 Sales and credit policy handbook.pdf", SELLER, "SS-SAL-POL-002", "2.0", "Sales and credit policy handbook", flow)

    doa = [["Rule", "Who signs", "When it is needed", "Why"],
           ["DOA-S1", "Sales Manager", "A borderline deal: only S2 or S3 broken, or a high-risk customer (S9)", "A person weighs a deal the rules allow but flag"],
           ["DOA-S2", "Credit Controller", f"More than {authority.CREDIT_DAYS} days of credit to a medium- or high-risk customer", "Credit risk: the money is at risk for longer"],
           ["DOA-S3", "Legal Manager", f"A deal worth {lakh(authority.LEGAL_VALUE)} or more", "The contract of a large deal is reviewed before signing"],
           ["DOA-S4", "Director", f"A deal worth {lakh(authority.DIRECTOR_VALUE)} or more, or a discount of {authority.DIRECTOR_DISCOUNT:g}% or more", "Large commitments and deep discounts are decided at the top"]]
    steps = [["Step", "Done by", "Document", "Needs first"]] + [[s.label, auth.ROLE_LABEL.get(s.role, "DealBridge (automatic)") + (" (buyer)" if s.side == "buyer" else ""),
                                                                 f"{s.prefix}/<year>/<deal no.>", ", ".join(authority.STEP[n].label for n in s.needs) or "Both companies signed off"]
                                                                for s in authority.STEPS]
    flow = [p("Delegation of authority", H1), p("Who may commit the company to a deal, and who does each step after it", SUB),
            control(SELLER, [("Document no.", "SS-FIN-DOA-003"), ("Version", "1.0"), ("Effective", "1 April 2026"), ("Owner", "Director"),
                             ("Approved by", f"{NAME['director']}, Director, for the Board"), ("Classification", "Internal")]),
            p("No single person commits the company to a deal. The rules below say who must sign an agreed deal, by value and by risk. They are "
              "checked in DealBridge's code (authority.py): a deal is not won until every sign-off it needs is given, in this order, and one "
              "refusal ends it."),
            h2("Sign-offs after a deal is agreed", SELLER), table(doa, [18, 30, 70, 56], SELLER),
            p("Example: 20 office printers at 12% off (Rs 3.17 lakh) need the Director's signature, because the discount is 10% or more; a deal "
              "of Rs 12 lakh at 8% off with 60 days' credit to a medium-risk customer needs the Credit Controller and the Legal Manager.", SMALL),
            h2("After the sign-offs: from order to cash", SELLER), table(steps, [52, 46, 36, 40], SELLER),
            p("Accounts Receivable issues the tax invoice once the sales order is confirmed, and confirms the payment when it arrives; that stops "
              "the payment reminders. The buyer's Stores and Accounts Payable do their steps in the buying company.", SMALL),
            h2("Responsibilities", SELLER)]
    for row in people[1:]:
        flow.append(p(f"&bull; <b>{t(row[0])}</b> ({t(row[1])}): {t(row[2])}."))
    build(folder / "03 Delegation of authority.pdf", SELLER, "SS-FIN-DOA-003", "1.0", "Delegation of authority", flow)

    report = contracts.check_contract(STANDARD_TERMS)
    clean = not report.findings
    flow = [p("Standard terms and conditions of sale", H1), p("The terms on which the company sells, unless both parties sign different terms", SUB),
            control(SELLER, [("Document no.", "SS-LEG-TC-004"), ("Version", "3.1"), ("Effective", "1 April 2026"), ("Owner", f"{NAME['legal_manager']}, Legal Manager"),
                             ("Approved by", f"{NAME['director']}, Director"), ("Classification", "Public")])]
    flow += contract_flow(STANDARD_TERMS)
    flow += [Spacer(1, 4 * mm), p(("Checked with DealBridge's contract checker: none of its twelve risks (K1 to K12) was found." if clean else
                                   "Checked with DealBridge's contract checker: " + "; ".join(f"{f.risk} {f.title}" for f in report.findings)), SMALL)]
    build(folder / "04 Standard terms and conditions of sale.pdf", SELLER, "SS-LEG-TC-004", "3.1", "Standard terms of sale", flow)
    if not clean:
        raise SystemExit("the standard terms should be clean: " + ", ".join(f.risk for f in report.findings))

    gst = company.GST_PERCENT
    rows = [["Product", "HSN", "List price (Rs)", f"GST {gst:g}% (Rs)", "Price with GST (Rs)"]]
    for x in products:
        lp = float(x["list_price"])
        rows.append([x["name"], company.HSN.get(x["name"], ""), pdfs.rupees(lp)[3:], pdfs.rupees(lp * gst / 100)[3:], pdfs.rupees(lp * (1 + gst / 100))[3:]])
    flow = [p("Price list", H1), p("Prices per unit, valid from 1 December 2026 to 31 March 2027", SUB),
            control(SELLER, [("Document no.", "SS-SAL-PL-005"), ("Version", "2026-12"), ("Valid", "1 Dec 2026 to 31 Mar 2027"), ("Owner", "Sales Manager"),
                             ("Approved by", f"{NAME['director']}, Director"), ("Classification", "Public")]),
            table(rows, [56, 18, 32, 32, 36], SELLER),
            h2("Terms", SELLER),
            p("&bull; Prices are per unit, before GST; GST is charged as CGST + SGST inside Karnataka (IGST outside)."),
            p("&bull; Discounts are agreed per deal within the sales policy: at most 12% without the Sales Manager (S2), and a discount of 10% or more "
              "needs the Director's signature (DOA-S4)."),
            p("&bull; Payment within 60 days of delivery at most (S4); an advance depends on the customer's risk rating (S6)."),
            p("&bull; Installation, delivery and similar extras, if offered free, are limited to 2% of the deal value (S3).")]
    build(folder / "05 Price list.pdf", SELLER, "SS-SAL-PL-005", "2026-12", "Price list", flow)


LEGAL_ROWS = [
    ["Rule", "Source", "In DealBridge"],
    ["Where no payment date is agreed, a buyer pays a micro or small supplier by the 'appointed day': 15 days after accepting the goods",
     "MSMED Act 2006, s. 2(b) and s. 15", "Every deal agrees its payment period in writing (the negotiated terms on the quotation and purchase order), so the default never applies"],
    ["An agreed payment period to a micro or small supplier may not exceed 45 days from acceptance",
     "MSMED Act 2006, s. 15", "Our rule B3 asks for at least 45 days, so with a registered micro or small supplier the period must be exactly 45 days. "
                              "The rule checker does not hold a vendor's MSE registration: Procurement checks it before the order and Accounts Payable before paying"],
    ["A buyer who pays such a supplier late owes compound interest with monthly rests at three times the RBI bank rate",
     "MSMED Act 2006, s. 16", "Accounts Payable pays inside the agreed period. On the selling side, the contract checker flags a contract with no late-payment interest (K4)"],
    ["Advance payment only in exceptional cases, with safeguards, and normally at most 30% of the contract value to a private firm",
     "Manual for Procurement of Goods 2024, para 6.5 (Rule 172(1) GFR 2017), PDF page 170", "Rule B4: at most 20% in advance, checked in code on every offer (stricter than the 30%)"],
    ["Payment for goods delivered at site: usually 100% on receipt and acceptance of the goods by the consignee",
     "Manual for Procurement of Goods 2024, para 6.3, PDF page 165", "Accounts Payable can release a payment only after Stores records the goods received note and the invoice is in (three-way match), checked in code"],
    ["Purchases are approved by officers within their delegated financial powers",
     "Delegation of Financial Powers Rules, named in the Manual's introduction (PDF page 25)", "Delegation of authority (DOA-B0 to DOA-B2): Purchase Manager from Rs 2 lakh, Finance Head from Rs 15 lakh, checked in code"],
]


def buyer_docs(folder: Path, buyer: dict) -> None:
    b = buyer_brand(buyer)
    people = [["Role", "Person (demo)", "What they do in a purchase"],
              ["Requester", NAME["requester"], "Raises a purchase requisition: what is needed, how many, the budget, by when and why"],
              ["Purchase Manager", NAME["purchase_manager"], f"Approves every requisition (DOA-B0) and signs purchases of {lakh(authority.PURCHASE_MANAGER_VALUE)} or more (DOA-B1)"],
              ["Procurement Officer", NAME["procurement_officer"], "Reads vendor quotations, sends the purchase request and lets Rohan (the Buyer AI) negotiate, or negotiates herself"],
              ["Finance Head", NAME["finance_head"], f"Decides on borderline purchases and medium-risk vendors (B5); signs purchases of {lakh(authority.FINANCE_VALUE)} or more (DOA-B2)"],
              ["Stores", NAME["stores"], "Receives the goods against the purchase order, inspects them and records the goods received note (GRN)"],
              ["Accounts Payable", NAME["accounts_payable"], "Matches the purchase order, the GRN and the tax invoice (three-way match) and releases the payment"]]
    flow = [p("Procurement policy handbook", H1), p("Which purchases the company may make, and on what terms", SUB),
            control(b, [("Document no.", "DT-PUR-POL-001"), ("Version", "2.0"), ("Effective", "1 April 2026"), ("Next review", "31 March 2027"),
                        ("Owner", f"{NAME['purchase_manager']}, Purchase Manager"), ("Approved by", f"{NAME['finance_head']}, Finance Head"),
                        ("Applies to", "Procurement team, Buyer AI (Rohan)"), ("Classification", "Internal")]),
            p("This is the handbook Rohan, the company's AI negotiator, reads before every message (data/buyer_policy.txt in DealBridge), and the "
              "rules B1 to B9 are checked in code on every offer, whether Rohan or a procurement officer makes it.", SMALL)]
    flow += policy_flow(HERE / "data" / "buyer_policy.txt", b)
    flow += [h2("Appendix A: the legal and government rules behind this policy", b),
             p("The company is a private buyer, so the Government's procurement manual is guidance for it, not law; the MSMED Act is law for every "
               "buyer from a micro or small enterprise. The handbook's rules are at least as strict."),
             table(LEGAL_ROWS, [62, 42, 70], b),
             Spacer(1, 6 * mm), signature([f"{NAME['purchase_manager']}, Purchase Manager (owner)", f"{NAME['finance_head']}, Finance Head (approved)"])]
    build(folder / "06 Procurement policy handbook.pdf", b, "DT-PUR-POL-001", "2.0", "Procurement policy handbook", flow)

    doa = [["Rule", "Who signs", "When it is needed"],
           ["DOA-B0", "Purchase Manager", "Every purchase requisition, before Procurement may ask a vendor"],
           ["DOA-B0", "Finance Head", f"A requisition with a budget of {lakh(authority.FINANCE_VALUE)} or more, after the Purchase Manager"],
           ["DOA-B1", "Purchase Manager", f"An agreed purchase with a total cost of {lakh(authority.PURCHASE_MANAGER_VALUE)} or more"],
           ["DOA-B2", "Finance Head", f"A borderline purchase or a medium-risk vendor (B5), or a total cost of {lakh(authority.FINANCE_VALUE)} or more"]]
    p2p = [["Step", "Done by", "Document"],
           ["1. Raise the requisition", "Requester", "Purchase requisition PR/<year>/<no.>"],
           ["2. Approve the requisition", "Purchase Manager (and Finance Head)", "Approval on the requisition"],
           ["3. Read quotations, send the purchase request", "Procurement Officer", "Purchase request (a deal in DealBridge)"],
           ["4. Negotiate inside the rules", "Rohan (Buyer AI) or the Procurement Officer", "Messages and offers, every one checked against B1 to B9"],
           ["5. Sign off the agreed purchase", "Purchase Manager, Finance Head (by value)", "Sign-offs on the deal"],
           ["6. Issue the purchase order", "DealBridge (automatic, once both companies signed)", "Purchase order PO/<year>/<deal no.>"],
           ["7. Receive and inspect the goods", "Stores", "Goods received note GRN/<year>/<deal no.>"],
           ["8. Three-way match and pay", "Accounts Payable", "Payment advice PAY/<year>/<deal no.>"]]
    flow = [p("Delegation of authority", H1), p("Who may approve a purchase, and who does each step of procure to pay", SUB),
            control(b, [("Document no.", "DT-FIN-DOA-002"), ("Version", "1.0"), ("Effective", "1 April 2026"), ("Owner", "Finance Head"),
                        ("Approved by", f"{NAME['finance_head']}, Finance Head"), ("Classification", "Internal")]),
            p("Approvals follow delegated powers, as the Government's own rules do (the Delegation of Financial Powers Rules named in the Manual for "
              "Procurement of Goods). They are checked in DealBridge's code (authority.py, requisitions.py)."),
            h2("Who signs", b), table(doa, [20, 34, 120], b),
            h2("Procure to pay, step by step", b), table(p2p, [62, 56, 56], b),
            h2("Responsibilities", b)]
    for row in people[1:]:
        flow.append(p(f"&bull; <b>{t(row[0])}</b> ({t(row[1])}): {t(row[2])}."))
    build(folder / "07 Delegation of authority.pdf", b, "DT-FIN-DOA-002", "1.0", "Delegation of authority", flow)


def deal_docs(folder: Path, buyer: dict) -> None:
    """The recorded demo deal (20 office printers, 12% off, 10% advance, 45 days) from requisition to payment."""
    b = buyer_brand(buyer)
    deal_id = 501
    s = Scenario(buyer["name"], buyer["risk_level"], "Office printer", 20, 18000.0, 14000.0, 317000.0, deal_id=deal_id)
    offer = Offer(20, 18000.0, 12.0, 10.0, 45, 0.0)
    goods = 20 * 18000 * 0.88
    d_pr, d_deal, d_po, d_grn, d_pay, d_rcpt = date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3), date(2026, 12, 10), date(2027, 1, 24), date(2027, 1, 25)
    num = {k: authority.doc_number(pre, deal_id, d) for k, pre, d in (("po", "PO", d_po), ("so", "SO", d_po), ("grn", "GRN", d_grn), ("inv", "INV", d_grn),
                                                                         ("pay", "PAY", d_pay), ("rcpt", "RCPT", d_rcpt))}
    pr_no = authority.doc_number("PR", 1, d_pr)
    total = goods * (1 + company.GST_PERCENT / 100)
    advance = goods * 0.10 * (1 + company.GST_PERCENT / 100)
    timeline = [["Date", "Step", "Who", "Document"],
                [f"{d_pr:%d %b %Y}", "Requisition raised and approved", f"{NAME['requester']} (Requester); {NAME['purchase_manager']} (Purchase Manager)", pr_no],
                [f"{d_deal:%d %b %Y}", "Purchase request; Rohan and Meera negotiate (two extra rounds) and agree 12% off, 10% advance, 45 days",
                 f"{NAME['procurement_officer']} (Procurement Officer); the two AIs", f"Quotation Q-{deal_id}"],
                [f"{d_deal:%d %b %Y}", "Sign-offs: Director (discount 12%, DOA-S4); Purchase Manager (Rs 3.17 lakh, DOA-B1)",
                 f"{NAME['director']}; {NAME['purchase_manager']}", "On the deal"],
                [f"{d_po:%d %b %Y}", "Purchase order and sales order issued; 10% advance paid", "DealBridge (automatic)", f"{num['po']}, {num['so']}"],
                [f"{d_grn:%d %b %Y}", "Goods received and inspected; tax invoice issued", f"{NAME['stores']} (Stores); {NAME['accounts_receivable']} (Accounts Receivable)",
                 f"{num['grn']}, {num['inv']}"],
                [f"{d_pay:%d %b %Y}", "Three-way match; balance paid 45 days after delivery (B3)", f"{NAME['accounts_payable']} (Accounts Payable)", num["pay"]],
                [f"{d_rcpt:%d %b %Y}", "Payment received; reminders stop", f"{NAME['accounts_receivable']} (Accounts Receivable)", num["rcpt"]]]
    flow = [p("Deal file: 20 office printers", H1), p(f"{buyer['name']} buys from {company.SELLER['name']}: deal {deal_id}, from requisition to payment", SUB),
            control(b, [("File", f"DEAL-{deal_id}"), ("Value", f"{pdfs.rupees(goods)} before GST"), ("Terms", "12% off, 10% advance, 45 days"),
                        ("Status", "Closed, paid on time")]),
            h2("Timeline", b), table(timeline, [22, 70, 50, 32], b),
            p("This is the deal recorded for the demonstration on the website (it replays without using the AI's daily limit). The documents in "
              "this folder are its paperwork; the quotation, purchase order and tax invoice are printed by DealBridge's own code.", SMALL)]
    build(folder / "00 Deal file and timeline.pdf", b, f"DEAL-{deal_id}", "1.0", "Deal file", flow)

    flow = [p(f"Purchase requisition {pr_no}", H1), p("A department asks for something to be bought", SUB),
            control(b, [("Requisition no.", pr_no), ("Date", f"{d_pr:%d %b %Y}"), ("Department", "Administration"), ("Requested by", f"{NAME['requester']}, Requester"),
                        ("Needed by", "31 Dec 2026"), ("Status", "Approved")]),
            h2("What is needed", b),
            table([["Item", "Qty", "Estimated price", "Budget"], ["Office printer", "20", "Rs 18,000 each at list price", pdfs.rupees(317000)]], [70, 16, 50, 38], b),
            h2("Why", b), p("Twenty printers for the new branch office in Hubballi, which opens in January."),
            h2("Approval (DOA-B0)", b),
            table([["Approver", "Decision", "Date", "Note"], [f"{NAME['purchase_manager']}, Purchase Manager", "Approved", f"{d_pr:%d %b %Y}", "Budgeted for the new branch."]],
                  [56, 26, 28, 64], b),
            p(f"The budget is under {lakh(authority.FINANCE_VALUE)}, so the Finance Head's signature is not needed.", SMALL)]
    build(folder / "01 Purchase requisition.pdf", b, pr_no, "1.0", "Purchase requisition", flow)

    (folder / "02 Quotation.pdf").write_bytes(pdfs.quotation_pdf(deal_id, offer, s, on=d_deal))
    (folder / "03 Purchase order.pdf").write_bytes(pdfs.purchase_order_pdf(deal_id, offer, s, num["po"], d_po, buyer["city"], pr_no))

    flow = [p(f"Goods received note {num['grn']}", H1), p("Stores records what arrived, against the purchase order", SUB),
            control(b, [("GRN no.", num["grn"]), ("Date", f"{d_grn:%d %b %Y}"), ("Purchase order", num["po"]), ("Supplier", company.SELLER["name"]),
                        ("Delivery challan", "DC-2026-0451 (sample)"), ("Received by", f"{NAME['stores']}, Stores")]),
            h2("Goods", b),
            table([["Item", "Ordered", "Received", "Accepted", "Rejected"], ["Office printer", "20", "20", "20", "0"]], [70, 26, 26, 26, 26], b),
            h2("Inspection", b),
            p("Boxes sealed; serial numbers checked against the delivery challan; two units switched on and tested; installation by the supplier's "
              "engineer on the same day."),
            p("This note lets Accounts Payable match the purchase order, the goods received and the tax invoice before paying (para 6.3 of the "
              "Manual for Procurement of Goods: payment on receipt and acceptance of the goods).", SMALL),
            Spacer(1, 6 * mm), signature([f"{NAME['stores']}, Stores", "Administration department (user)"])]
    build(folder / "04 Goods received note.pdf", b, num["grn"], "1.0", "Goods received note", flow)

    (folder / "05 Tax invoice.pdf").write_bytes(pdfs.tax_invoice_pdf(deal_id, offer, s, num["inv"], d_grn, buyer["city"], num["po"]))

    match = [["Checked", "Purchase order", "Goods received", "Tax invoice", "Match"],
             ["Item and quantity", "20 Office printer", "20 received, 20 accepted", "20 Office printer", "Yes"],
             ["Price per unit", "Rs 15,840", "-", "Rs 15,840", "Yes"],
             ["Value before GST", pdfs.rupees(goods), "-", pdfs.rupees(goods), "Yes"]]
    flow = [p(f"Payment advice {num['pay']}", H1), p("Accounts Payable pays after the three-way match", SUB),
            control(b, [("Advice no.", num["pay"]), ("Date", f"{d_pay:%d %b %Y}"), ("Pay to", company.SELLER["name"]), ("Invoice", num["inv"]),
                        ("Prepared by", f"{NAME['accounts_payable']}, Accounts Payable"), ("Payment due", "45 days after delivery (B3)")]),
            h2("Three-way match", b), table(match, [34, 38, 40, 38, 24], b),
            h2("Amount", b),
            table([["Invoice total (with GST)", pdfs.rupees(total)], ["Less advance paid with the purchase order", pdfs.rupees(advance)],
                   ["Paid now", pdfs.rupees(total - advance)]], [120, 54], b, header=False),
            p("Paid 45 days after the goods were received and accepted, as rule B3 asks; no interest is due.", SMALL)]
    build(folder / "06 Payment advice.pdf", b, num["pay"], "1.0", "Payment advice", flow)


def contract_docs(folder: Path, buyer: dict) -> None:
    flow = [p("Master supply agreement: vendor's draft", H1), p(f"Draft 0.3 from {company.SELLER['name']} to {buyer['name']}, for review before signing", SUB),
            control(SELLER, [("Document no.", "SS-LEG-MSA-0.3"), ("Status", "Draft for review"), ("Prepared by", "Sales"), ("Reviewers", "Legal Manager; the customer's Finance Head")])]
    flow += contract_flow(VENDOR_DRAFT.split("\n\n", 1)[1])
    build(folder / "01 Master supply agreement - vendor draft.pdf", SELLER, "SS-LEG-MSA-0.3", "0.3 draft", "Master supply agreement (draft)", flow)
    SAMPLES.mkdir(parents=True, exist_ok=True)
    (SAMPLES / "Sahyadri Systems - Master supply agreement (vendor draft).txt").write_text(VENDOR_DRAFT + "\n", encoding="utf8")

    report = contracts.check_contract(VENDOR_DRAFT)
    rows = [["Risk", "Severity", "Clause", "What it says", "Safer wording"]]
    for f in report.findings:
        rows.append([f"{f.risk} {f.title}", f.severity, "missing" if f.missing else f"{f.clause}. {f.heading}", f.excerpt, f.fix])
    flow = [p("Contract check report", H1), p("DealBridge's contract checker on the vendor's draft master supply agreement (SS-LEG-MSA-0.3)", SUB),
            control(DEALBRIDGE, [("Checked", "the draft's 11 clauses"), ("Method", "keyword rules (no AI needed)"), ("Risks found", str(len(report.findings))),
                                 ("Who acts", "Legal Manager (seller); Finance Head (buyer)")]),
            table(rows, [29, 18, 24, 53, 50], DEALBRIDGE),
            h2("What happens next", DEALBRIDGE),
            p("The customer's Finance Head would not sign this draft: it lets the vendor change prices at will (K6), renews for two years unless "
              "notice is given 90 days ahead (K3), ties the customer to one vendor (K8) and sends disputes to Singapore (K12). The vendor's own "
              "Legal Manager would add the late-payment interest the draft forgets (K4). The company's standard terms (SS-LEG-TC-004) are the "
              "safe version: the same checker finds nothing in them."),
            p("The draft is among the Contract check samples on the website, so this report can be repeated there.", SMALL)]
    build(folder / "02 Contract check report on the vendor draft.pdf", DEALBRIDGE, "DB-CHK-MSA-0.3", "1.0", "Contract check report", flow)

    real = folder / "Real contracts (US SEC filings, CUAD)"
    real.mkdir(parents=True, exist_ok=True)
    picks = [("c031", "Supply Agreement - Agape ATP Corporation.pdf"), ("c060", "Distributor Agreement - Blackboxstocks Inc.pdf"),
             ("c499", "Support and Maintenance Agreement - XACCT Technologies.pdf")]
    index = {r["id"]: r["original_name"] for r in csv.DictReader(open(REAL / "cuad" / "index.csv", encoding="utf8"))}
    key = lambda n: re.sub(r"[^a-z0-9]", "", re.sub(r"\.(pdf|txt)$", "", n.strip(), flags=re.I).lower())  # noqa: E731
    with zipfile.ZipFile(REAL / "cuad" / "CUAD_v1.zip") as z:
        pdf_names = {key(n.split("/")[-1]): n for n in z.namelist() if n.lower().endswith(".pdf")}
        for cid, short in picks:
            src = pdf_names.get(key(index[cid]))
            if src:
                (real / short).write_bytes(z.read(src))
    runs = {name: json.loads((HERE / "runs" / f"cuad_eval_20261203{name}.json").read_text(encoding="utf8")) for name in ("_first_look", "_after_fixes", "_others_after_fixes")}
    rows = [["Risk", "First look (167 supply-type)", "After two fixes (same 167)", "343 contracts never looked at"]]
    for k in ("K12", "K11", "K3", "K8", "K1"):
        cells = [f"{k} {runs['_first_look']['rules'][k]['risk']}"]
        for name in ("_first_look", "_after_fixes", "_others_after_fixes"):
            sc = runs[name]["rules"][k]
            cells.append(f"recall {sc['recall_%']}%, precision {sc['precision_%']}%")
        rows.append(cells)
    flow = [p("The real contracts, and how the checker did on them", H1), p("Contracts filed with the US Securities and Exchange Commission, from CUAD v1", SUB),
            p("The three PDFs in this folder are real commercial contracts, unchanged. The companies filed them with the US Securities and Exchange "
              "Commission (SEC EDGAR), and The Atticus Project collected 510 such contracts in CUAD v1, with labels by lawyers for 41 kinds of "
              "clause (atticusprojectai.org/cuad; data: zenodo.org/records/4595826; licence CC BY 4.0). Parts marked [***] were left out by the "
              "companies themselves. The same three contracts are among the website's Contract check samples (names starting with REAL)."),
            h2("The keyword rules on 510 real contracts (eval_cuad.py)", DEALBRIDGE),
            table(rows, [40, 45, 45, 44], DEALBRIDGE),
            p("Five of the checker's twelve risks have a matching CUAD label, so only these could be scored. The first look showed two problems: "
              "the phrase 'including, without limitation' raised most of K1's false alarms, and real contracts renew 'for successive periods' "
              "without the word 'automatically'. Both rules were fixed in general ways, and the 343 contracts never looked at give similar "
              "numbers (a few points lower for K1 and K11), so the fixes were not fitted to the first 167. Foreign law (K12), the missing liability cap (K11) and automatic renewal "
              "(K3) carry over well to real, lawyer-written contracts. Unlimited liability (K1) does not: real contracts usually write it as an "
              "exception to a cap, and the fix that removed most of its false alarms also lost half of what it found. "
              "The language-model reading, which found 95% of the planted risks in made-up contracts written in other wordings, has not yet been "
              "measured on these real ones.", SMALL)]
    build(folder / "03 About the real contracts.pdf", DEALBRIDGE, "DB-REAL-CUAD", "1.0", "About the real contracts", flow)


def law_docs(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REAL / "msmed_act" / "MSMED2006act.pdf", folder / "01 MSMED Act 2006 (official copy, Ministry of MSME).pdf")
    shutil.copyfile(REAL / "procurement_manual" / "Manual_for_Procurement_of_Goods_2024.pdf",
                    folder / "02 Manual for Procurement of Goods 2024 (official copy, Ministry of Finance).pdf")
    ocr_text = REAL / "msmed_act" / "MSMED2006act_ocr.txt"
    if ocr_text.exists():
        shutil.copyfile(ocr_text, folder / "03 MSMED Act 2006 - text read by DealBridge OCR.txt")
    flow = [p("How DealBridge follows these rules", H1), p("Real laws and government rules behind the two companies' policies", SUB),
            p("The MSMED Act 2006 is the law that protects micro and small suppliers from late payment, which is the problem DealBridge starts "
              "from. The official copy is a scanned gazette with no text in it: its sections 2(b), 15 and 16 were read with DealBridge's own OCR "
              "(the B6 feature) in 43 seconds for 11 pages, and that text is in this folder. The Manual for Procurement of Goods 2024 is the "
              "Government of India's guide for its own buyers (392 pages); private companies are not bound by it, but it is the standard reference."),
            table(LEGAL_ROWS, [62, 44, 68], DEALBRIDGE),
            p("Sources: samadhaan.msme.gov.in (Ministry of Micro, Small and Medium Enterprises) and doe.gov.in (Department of Expenditure, "
              "Ministry of Finance), downloaded on 3 December 2026.", SMALL)]
    build(folder / "04 How DealBridge follows these rules.pdf", DEALBRIDGE, "DB-LAW-01", "1.0", "How DealBridge follows these rules", flow)


def main() -> None:
    products = list(csv.DictReader(open(HERE / "data" / "products.csv", encoding="utf8")))
    buyer = next(r for r in csv.DictReader(open(HERE / "data" / "customers.csv", encoding="utf8")) if r["name"] == "Deccan Tech")
    OUT.mkdir(parents=True, exist_ok=True)
    read_me(OUT, buyer)
    demo_sheet(OUT, buyer)
    seller_docs(OUT / "1 Sahyadri Systems (seller)", products)
    buyer_docs(OUT / f"2 {buyer['name']} (buyer)", buyer)
    deal_docs(OUT / "3 One deal from start to end", buyer)
    contract_docs(OUT / "4 Contracts", buyer)
    law_docs(OUT / "5 Real laws and government rules")
    files = sorted(x for x in OUT.rglob("*") if x.is_file())
    print(f"{len(files)} files, {sum(x.stat().st_size for x in files) / 1e6:.1f} MB, in {OUT}")
    for x in files:
        print(f"  {x.relative_to(OUT)}  ({x.stat().st_size / 1000:.0f} KB)")


if __name__ == "__main__":
    main()
