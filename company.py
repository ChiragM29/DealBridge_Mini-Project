"""The letterhead of the selling company, printed on the documents the system makes (quotation, purchase order, tax invoice) and
used by make_company_docs.py for the company handbooks.

The company is FICTIONAL. It was made up for this academic project; the registration numbers are samples in the right format, not
real numbers, and the address is invented. The buying companies are the made-up customers in data/customers.csv.
"""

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


def buyer_address(city: str) -> str:
    """The made-up customers have a city on file but no street address."""
    return f"{city} (fictional address)"
