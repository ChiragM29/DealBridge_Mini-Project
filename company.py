"""The letterhead of the selling company, printed on the documents the system makes (quotation, purchase order, tax invoice) and
used by make_company_docs.py for the company handbooks.

The company is FICTIONAL. It was made up for this academic project; the registration numbers are samples in the right format, not
real numbers, and the address is invented. The buying companies are the made-up customers in data/customers.csv.
"""
from xml.sax.saxutils import escape

SELLER = {
    "name": "Sahyadri Systems Pvt. Ltd.",
    "short": "Sahyadri Systems",
    "line": "IT hardware reseller and systems integrator",
    "address": "Unit 4, Sample Tech Park, Peenya, Bengaluru 560058, Karnataka (fictional address)",
    "gstin": "29AABCS1234X1Z5 (sample)",
    "cin": "U72900KA2016PTC000000 (sample)",
    "phone": "+91 80 4000 0000 (sample)",
    "email": "sales@sahyadri-systems.example",
    "bank": "Sample Bank, Peenya branch, account 000000000000, IFSC SMPL0000000 (samples)",
}

GST_PERCENT = 18.0  # GST on computers, printers and IT hardware in India (CGST 9% + SGST 9% inside Karnataka)
HSN = {"Business laptop": "8471", "Desktop computer": "8471", "Office printer": "8443", "Network switch": "8517", "Server rack unit": "8471",
       "UPS 2kVA": "8504", "Tablet": "8471", "Projector": "8528"}  # the 4-digit HSN code printed on a GST invoice

FICTION_NOTE = ("Fictional company created for the DealBridge academic project (VVCE, CSE AI & ML). It is not a real company; "
                "numbers marked (sample) only show the format.")


DEFAULT_SELLER = dict(SELLER)  # the built-in letterhead; the Admin page can put a company's own in force (use_seller)
DEFAULT_HSN = dict(HSN)
BUYER: dict = {}  # the buying company's own details for its documents, from the Admin page (use_buyer); empty: none given


def use_seller(details: dict | None) -> None:
    """Put the selling company's own letterhead on every document from now on; None puts the built-in one back."""
    new = {**DEFAULT_SELLER, **{k: v for k, v in (details or {}).items() if k in DEFAULT_SELLER}}
    SELLER.clear()
    SELLER.update(new)


def use_buyer(details: dict | None) -> None:
    """The buying company's name, address and GSTIN for its purchase orders and the invoices it receives; None: none given."""
    BUYER.clear()
    BUYER.update(details or {})


def use_hsn(codes: dict | None) -> None:
    """HSN codes for products added on the Admin page, on top of the built-in ones."""
    HSN.clear()
    HSN.update({**DEFAULT_HSN, **(codes or {})})


def fiction_note() -> str:
    """The note printed on documents while the built-in fictional company is in use; empty once a company has its own name."""
    return FICTION_NOTE if SELLER["name"] == DEFAULT_SELLER["name"] else ""


def buyer_address(city: str, name: str = "") -> str:
    """The buyer's address for a document, as reportlab markup. The buying company's own address and GSTIN when it gave them on the
    Admin page; otherwise only the city is on file (the made-up customers have no street address)."""
    if name and BUYER.get("name") == name and BUYER.get("address", "").strip():
        out = escape(BUYER["address"].strip()).replace("\n", "<br/>")
        return out + (f"<br/>GSTIN {escape(BUYER['gstin'].strip())}" if BUYER.get("gstin", "").strip() else "")
    return f"{escape(city)} (fictional address)"
