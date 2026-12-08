import json
from pathlib import Path

import pytest

import generate_quotes as gq
import ocr
import quotes
import tools
from quotes import compare, headline_misleads, merge_wrapped, normalize, parse_number, read_quote

# A table-style quotation worked out by hand: 55 x 34,500 less 3% = 18,40,575; fees 12,000 + 5,800 are in the vendor's
# total; the set-up fee (2,700) and the support contract (14,000 a year for 3 years) are only in the terms.
TABLE = """Sri Lakshmi Computers
QUOTATION
Quote no: Q-6465 Date: 25/07/2026 Valid for 15 days
Sl  Description  Qty  Rate  Disc %  Amount
1  CCTV camera kit 8 channel  55  34,500  3  18,40,575
Additional charges  Amount (Rs)
Installation & commissioning  12,000
Training for two staff  5,800
Sub total  18,58,375
GST @ 18%  3,34,507.50
Grand total  21,92,882.50
Terms and conditions
1. Payment terms: 10% advance with the order, balance within 15 days of delivery.
2. A one-time set-up and configuration fee of Rs 2,700 applies.
3. Support and maintenance at Rs 14,000 per year for 3 years will be billed separately.
4. GST @ 18% is extra as applicable.
5. Goods once sold will not be taken back. Subject to Mysuru jurisdiction.""".splitlines()


# ------------------------------------------------------------------ numbers and text clean-up

@pytest.mark.parametrize("text, value", [
    ("18,40,575", 1840575), ("1,352,520", 1352520), ("5,800", 5800), ("12.5", 12.5), ("0.5", 0.5), ("570027", 570027),
    ("1,595,973.60", 1595973.6),
    ("3.34.507.50", 334507.5),  # OCR read the commas as points
    ("34.500", 34500), ("18.58.375", 1858375), ("21.92.882.50", 2192882.5),
])
def test_amounts_are_read_whatever_the_separators(text, value):
    assert parse_number(text) == pytest.approx(value)


@pytest.mark.parametrize("text", ["25.07.2026", "1234.5678", "12,3456", "1,2,3"])
def test_things_that_are_not_amounts_are_refused(text):
    assert parse_number(text) is None


def test_normalize_unifies_rupee_signs_and_repairs_digits_read_as_letters():
    assert normalize("Total ₹5,000") == "Total Rs 5,000"
    assert normalize("INR 5000 and Rs. 6,000") == "Rs 5000 and Rs 6,000"
    assert normalize("fee of Rs 2.7o0 applies") == "fee of Rs 2.700 applies"
    assert normalize("Rs 14,00o per year") == "Rs 14,000 per year"
    assert normalize("to the Rome office") == "to the Rome office"  # real words are left alone
    assert normalize("Add: AMC at Rs.  74,400") == "Add: AMC at Rs  74,400"  # a wide gap between table cells stays


def test_wrapped_sentences_are_joined_and_numbered_terms_are_not():
    units = merge_wrapped(["We offer 33 nos Desktop computer at Rs 42,000 per unit, with a discount of 3% and", "free delivery to your office.",
                           "1. Payment terms: within 30 days of delivery.", "2. Goods once sold will not be taken back."])
    assert units[0].endswith("free delivery to your office.") and len(units) == 3
    assert merge_wrapped(["Total  Rs 5,000", "Sub total  Rs 4,000"]) == ["Total  Rs 5,000", "Sub total  Rs 4,000"]
    assert merge_wrapped(["Support and maintenance for 3 years at Rs 14,000 per", "month."]) == ["Support and maintenance for 3 years at Rs 14,000 per month."]
    assert merge_wrapped(["The following charges are included in our total: Installation Rs 9,000; Training for two staff", "Rs 7,300."]) == [
        "The following charges are included in our total: Installation Rs 9,000", "Training for two staff Rs 7,300."]  # also split at ";"


def test_a_table_cell_that_wrapped_is_put_back_together():
    units = merge_wrapped(["Add: Annual maintenance contract (2 years at Rs  74,400", "3,100 per month)", "Taxable value  76,86,660"])
    assert units[0] == "Add: Annual maintenance contract (2 years at Rs 3,100 per month)  74,400"


# ------------------------------------------------------------------ one quotation, by hand

def test_the_table_quotation_is_read_field_by_field():
    q = read_quote(TABLE)
    assert q.vendor == "Sri Lakshmi Computers"
    assert [(i.qty, i.list_price, i.net_amount) for i in q.items] == [(55, 34500, 1840575)]
    assert (q.discount_percent, q.tax_percent, q.tax_included) == (3.0, 18.0, False)
    assert (q.advance_percent, q.payment_days, q.years) == (10.0, 15, 3.0)
    assert q.stated_total == pytest.approx(2192882.50)
    assert not q.warnings
    listed = {f.category: f for f in q.fees if not f.hidden}
    hidden = {f.category: f for f in q.fees if f.hidden}
    assert {c: f.amount for c, f in listed.items()} == {"installation": 12000, "training": 5800}
    assert {c: f.amount for c, f in hidden.items()} == {"setup": 2700, "support": 14000}
    assert hidden["support"].recurring and hidden["support"].billing == "yearly" and not hidden["setup"].recurring


def test_total_cost_is_tools_total_cost_with_every_fee_counted():
    q = read_quote(TABLE)
    assert q.total_cost() == pytest.approx(tools.total_cost(1840575, 1, 12000 + 5800 + 2700, 14000, "yearly", 3, 18))
    assert q.total_cost() == pytest.approx(2245628.50)  # (18,40,575 + 20,500 + 42,000) x 1.18, by hand
    assert q.headline_total == pytest.approx(2192882.50)  # the vendor's own total, reproduced from what it includes
    assert q.headline_total == pytest.approx(q.stated_total)
    assert q.hidden_cost == pytest.approx(2245628.50 - 2192882.50)
    assert len(q.hidden_fees) == 2


def test_the_vendors_printed_total_is_reproduced_so_no_warning_is_raised():
    assert read_quote(TABLE).warnings == ()


# ------------------------------------------------------------------ hidden or not: words, place and arithmetic

def test_arithmetic_beats_wording_when_a_fee_after_the_total_is_actually_in_it():
    lines = ["Vikram Supplies", "Laptop  10  10,000  1,00,000", "Grand total  1,23,900",
             "Installation  5,000", "Delivery charges extra  2,000"]
    # (1,00,000 + 5,000) x 1.18 = 1,23,900, so the installation line below the total is part of it and delivery is not
    q = read_quote(lines + ["GST @ 18% extra"])
    by = {f.category: f for f in q.fees}
    assert not by["installation"].hidden and by["delivery"].hidden
    assert "adds up" in by["installation"].why
    assert q.total_cost() == pytest.approx((100000 + 5000 + 2000) * 1.18)


def test_a_fee_the_total_does_not_add_up_without_is_flagged_even_with_no_wording():
    lines = ["Vikram Supplies", "Laptop  10  10,000  1,00,000", "Installation  5,000", "Delivery  2,000", "Grand total  1,02,000"]
    q = read_quote(lines)  # the total equals items + delivery only, although installation sits above it
    by = {f.category: f for f in q.fees}
    assert by["installation"].hidden and not by["delivery"].hidden


def test_when_the_total_cannot_be_reproduced_the_quote_says_so():
    q = read_quote(["Vikram Supplies", "Laptop  10  10,000  1,00,000", "Installation  5,000", "Grand total  1,23,456"])
    assert any("could not be reproduced" in w for w in q.warnings)


def test_a_fee_with_no_amount_is_reported_and_cannot_be_added():
    q = read_quote(["Vikram Supplies", "Laptop  10  10,000  1,00,000", "Grand total  1,00,000", "Installation will be charged extra at actuals."])
    fee = q.fees[0]
    assert fee.category == "installation" and fee.amount is None and fee.hidden
    assert any("gives no amount" in w for w in q.warnings)
    assert q.total_cost() == pytest.approx(100000)


def test_payment_and_tax_phrases():
    q = read_quote(["Vikram Supplies", "Laptop  10  10,000  1,00,000", "Payment: Net 45 days from the invoice date.", "Prices are inclusive of GST @ 12%."])
    assert (q.payment_days, q.advance_percent, q.tax_included, q.tax_percent) == (45, None, True, 12.0)
    assert q.total_cost() == pytest.approx(100000)  # tax already inside the prices is not added again
    q = read_quote(["V", "Laptop  10  10,000  1,00,000", "100% advance payment is required before dispatch.", "CGST @ 9%  9,000", "SGST @ 9%  9,000"])
    assert (q.advance_percent, q.payment_days, q.tax_percent) == (100.0, 0, 18.0)


def test_a_quote_without_any_tax_statement_warns():
    q = read_quote(["V", "Laptop  10  10,000  1,00,000"])
    assert any("No GST rate" in w for w in q.warnings)


def test_a_monthly_fee_is_turned_into_a_yearly_amount_over_the_contract_period():
    q = read_quote(["V", "Laptop  10  10,000  1,00,000", "Support & maintenance for 2 years at Rs 1,500 per month", "GST @ 18% extra"])
    fee = q.fees[0]
    assert fee.recurring and fee.billing == "monthly" and q.years == 2
    assert q.total_cost() == pytest.approx(tools.total_cost(100000, 1, 0, 1500 * 12, "yearly", 2, 18))
    assert q.total_cost() == pytest.approx((100000 + 36000) * 1.18)


def test_ocr_style_slips_do_not_change_the_answer():
    noisy = [line.replace("34,500", "34.500").replace("5,800", "5.800").replace("18,58,375", "18.58.375")
             .replace("Rs 2,700", "Rs 2.7o0").replace("Rs 14,000", "Rs 14,00o").replace("3,34,507.50", "3.34.507.50") for line in TABLE]
    assert read_quote(noisy).total_cost() == pytest.approx(read_quote(TABLE).total_cost())


# ------------------------------------------------------------------ comparing quotes (B2) and the budget (B1)

def test_the_cheaper_headline_is_not_the_cheaper_quote_once_hidden_fees_are_counted():
    cheap_headline = read_quote(["A Traders", "Laptop  10  60,000  6,00,000", "Grand total  6,00,000", "Installation will be charged extra at Rs 80,000."])
    honest = read_quote(["B Traders", "Laptop  10  65,000  6,50,000", "Grand total  6,50,000"])
    rows = compare({"A": cheap_headline, "B": honest}, budget=680000)
    assert [r["quote"] for r in rows] == ["B", "A"]
    assert rows[0]["total"] == pytest.approx(650000) and rows[1]["total"] == pytest.approx(680000)
    assert rows[1]["hidden"] == pytest.approx(80000) and rows[1]["rank_by_headline"] == 1 and rows[1]["rank_by_total"] == 2
    assert [r["within_budget"] for r in rows] == [True, True]
    assert headline_misleads(rows)
    assert [r["within_budget"] for r in compare({"A": cheap_headline, "B": honest}, budget=660000)] == [True, False]
    assert not headline_misleads(compare({"B": honest}))


# ------------------------------------------------------------------ the 10 sample quotes (evidence for C2)

SAMPLE_SEEDS = range(200, 210)


@pytest.fixture(scope="module")
def sample_folder(tmp_path_factory):
    folder = tmp_path_factory.mktemp("quotes")
    for seed in SAMPLE_SEEDS:
        gq.write_sample(folder, seed, scans=())
    return folder


def test_total_cost_with_hidden_fees_equals_tools_on_ten_sample_quotes(sample_folder):
    hidden_seen = 0
    for seed in SAMPLE_SEEDS:
        key = json.loads((sample_folder / f"quote_{seed}.json").read_text(encoding="utf8"))
        q = read_quote(ocr.read_lines(sample_folder / f"quote_{seed}.pdf").lines)
        assert q.total_cost() == pytest.approx(key["true_total"], abs=1.0), (seed, key["layout"])
        assert q.headline_total == pytest.approx(key["headline_total"], abs=1.0), (seed, key["layout"])
        hidden_seen += len(q.hidden_fees)
        assert len(q.hidden_fees) == sum(f["hidden"] for f in key["fees"])
    assert hidden_seen > 0  # the sample set really contains hidden fees


def test_the_answer_key_is_worked_out_with_tools_total_cost():
    spec = gq.make_spec(7, "table")
    key = gq.answer_key(spec)
    gross = sum(q * p for _, q, p in spec.items)
    net = gross * (1 - spec.discount_percent / 100)
    one_time = sum(f.amount for f in spec.fees if not f.recurring)
    recurring = sum(tools.annualize(f.amount, f.billing) for f in spec.fees if f.recurring)
    tax = 0 if spec.tax_included else spec.tax_percent
    assert key["true_total"] == pytest.approx(tools.total_cost(net, 1, one_time, recurring, "yearly", spec.years, tax), abs=0.01)


def test_generated_quotes_are_repeatable_and_vary():
    assert gq.make_spec(11) == gq.make_spec(11)
    assert len({gq.make_spec(s).layout for s in range(40)}) == len(gq.LAYOUTS)
    assert gq.HELD_OUT_LAYOUT not in {gq.make_spec(s).layout for s in range(200)}  # the held-out layout is only made on request
    assert gq.fmt_number(1840575, "indian") == "18,40,575" and gq.fmt_number(1840575, "western") == "1,840,575"
    assert gq.fmt_number(334507.5, "indian") == "3,34,507.50" and gq.fmt_number(5800, "indian") == "5,800"
    with pytest.raises(ValueError):
        gq.make_spec(1, "nonsense")


# ------------------------------------------------------------------ reading files and scans

def test_a_digital_pdf_is_read_from_its_text_layer_without_ocr(sample_folder):
    reading = ocr.read_lines(sample_folder / "quote_200.pdf")
    assert reading.method == "pdf text" and reading.confidence is None and reading.pages == 1
    assert any("Quote no" in line for line in reading.lines)
    with open(sample_folder / "quote_200.pdf", "rb") as f:  # an uploaded file arrives as bytes plus a name
        assert ocr.read_lines(f.read(), name="upload.pdf").lines == reading.lines


def test_plain_text_and_unknown_files(tmp_path):
    assert ocr.read_lines(b"Total  Rs 5,000\n\nGST @ 18%", name="quote.txt").lines == ("Total  Rs 5,000", "GST @ 18%")
    with pytest.raises(ValueError):
        ocr.read_lines(b"x", name="quote.docx")


def test_boxes_on_the_same_row_are_joined_even_when_the_page_is_slightly_tilted():
    def box(text, x0, y0, w=80, h=20):
        return ocr.Box(text, x0, y0, x0 + w, y0 + h)

    boxes = [box("Rack server", 50, 100), box("27", 300, 103), box("127,000", 420, 106), box("3,429,000", 560, 109),  # a row drifting down
             box("Surge protector", 50, 140), box("27", 300, 143), box("1,400", 420, 146), box("37,800", 560, 149)]
    lines = ocr.group_lines(boxes)
    assert lines == ["Rack server  27  127,000  3,429,000", "Surge protector  27  1,400  37,800"]
    assert ocr.group_lines([]) == []


def test_boxes_stacked_above_each_other_are_never_merged_into_one_row():
    a, b = ocr.Box("Installation charges", 50, 100, 250, 120), ocr.Box("Delivery charges", 52, 112, 230, 132)  # half-way overlapping rows
    assert len(ocr.group_lines([a, b])) == 2


def test_the_tilt_of_a_page_is_found_from_the_text_boxes():
    import math

    import numpy as np
    angle = math.radians(2.0)
    rows = []
    for k in range(6):
        corners = np.array([[0, 0], [300, 0], [300, 20], [0, 20]], dtype=float) + [50, 80 + 40 * k]
        rot = np.array([[math.cos(angle), -math.sin(angle)], [math.sin(angle), math.cos(angle)]])
        rows.append(corners @ rot.T)
    assert ocr.skew_angle(rows) == pytest.approx(angle, abs=0.002)
    assert ocr.skew_angle([]) == 0.0


ocr_missing = pytest.mark.skipif(not ocr.ocr_available(), reason="RapidOCR is not installed")


@ocr_missing
def test_a_clean_scan_is_read_and_gives_the_same_total_as_the_pdf(tmp_path):
    key = gq.write_sample(tmp_path, 301, "table", scans=("clean",))
    scan = ocr.read_lines(tmp_path / "quote_301_clean.jpg")
    assert scan.method == "ocr" and 0.8 < scan.confidence <= 1.0 and scan.seconds < 60
    assert read_quote(scan.lines).total_cost() == pytest.approx(key["true_total"], abs=1.0)


@ocr_missing
def test_a_blank_picture_gives_no_lines_and_no_crash():
    from PIL import Image
    boxes, confidence = ocr.ocr_boxes(Image.new("RGB", (600, 400), "white"))
    assert boxes == [] and confidence is None


def test_prices_and_fees_are_read_even_when_ocr_dropped_the_rupee_sign():
    lines = ["Vijaya Office Mart", "Dear Sir / Madam,",
             "10 nos Wi-Fi 6 access point at 10,500 per unit. A discount of 6% is allowed, which brings the price to 9,870 per unit, that is 98,700 for the 10 units.",
             "The following charges are included in our total: Configuration charges 3,700; User training 5,000.",
             "Total value of the order: 107,400 plus GST @ 18% = 126,732.",
             "Cartage 2,400 to be paid by the purchaser."]
    q = read_quote(lines)
    assert [(i.qty, i.list_price, i.net_amount) for i in q.items] == [(10, 10500, 98700)]
    assert {f.category: (f.amount, f.hidden) for f in q.fees} == {"setup": (3700, False), "training": (5000, False), "other": (2400, True)}
    assert q.total_cost() == pytest.approx((107400 + 2400) * 1.18) and q.headline_total == pytest.approx(126732)


def test_label_lines_one_under_the_other_are_not_mistaken_for_a_wrapped_sentence():
    lines = ["Training for two staff: Rs 6,100", "Technical support: Rs 18,000 per year for 3 years", "Total payable: Rs 1,141,414"]
    assert merge_wrapped(lines) == lines
    assert merge_wrapped(["Payment terms: 25% advance with the order, balance within 45 days of", "delivery."]) == [
        "Payment terms: 25% advance with the order, balance within 45 days of delivery."]


def test_a_long_scanned_pdf_is_read_only_up_to_the_page_limit(tmp_path):
    import pymupdf
    doc = pymupdf.open()
    for _ in range(ocr.MAX_SCANNED_PAGES + 2):
        doc.new_page()
    doc.save(str(tmp_path / "scan.pdf"))
    assert len(ocr.pdf_images(tmp_path / "scan.pdf")) == ocr.MAX_SCANNED_PAGES


def test_the_ocr_engine_can_be_chosen_and_a_missing_paddleocr_gives_a_clear_message(tmp_path, monkeypatch):
    from PIL import Image
    Image.new("RGB", (300, 200), "white").save(tmp_path / "blank.jpg")
    assert ocr.engine_name("paddle") == "PaddleOCR" and ocr.engine_name("rapidocr").startswith("RapidOCR")
    monkeypatch.setattr(ocr, "PADDLE_PYTHON", str(tmp_path / "no-such-python.exe"))
    assert not ocr.paddle_available()
    with pytest.raises(RuntimeError, match="PaddleOCR is not set up"):
        ocr.read_lines(tmp_path / "blank.jpg", engine="paddle")
    with pytest.raises(ValueError):
        ocr.ocr_boxes(Image.new("RGB", (300, 200), "white"), engine="tesseract")


def test_the_product_name_keeps_its_own_numbers_and_comes_from_the_item_line():
    assert read_quote(TABLE).items[0].description == "CCTV camera kit 8 channel"
    assert read_quote(["V", "Wi-Fi 6 access point  6  10,500  63,000"]).items[0].description == "Wi-Fi 6 access point"
    assert read_quote(["V", "Supply of Business laptop 14 inch, 12 Nos @ 60,000  7,20,000"]).items[0].description == "Business laptop 14 inch"
    plain = read_quote(["V", "Item: Projector 4000 lumen", "Quantity: 9", "Unit price: Rs 53,000", "Item: Carry case", "Quantity: 9", "Unit price: Rs 800"])
    assert [(i.description, i.qty, i.list_price) for i in plain.items] == [("Projector 4000 lumen", 9, 53000), ("Carry case", 9, 800)]


# ------------------------------------------------------------------ DealBridge's own quotation (pdfs.quotation_pdf)

@pytest.mark.parametrize("terms, fees", [
    (dict(qty=20, list_price=18000, discount_percent=12, advance_percent=10, payment_days=45), 0),  # deal 501 in the company documents
    (dict(qty=10, list_price=60000, discount_percent=7.5, advance_percent=0, payment_days=30), 25000),
    (dict(qty=3, list_price=150000, discount_percent=0, advance_percent=100, payment_days=0), 0),
    (dict(qty=55, list_price=12000, discount_percent=4, advance_percent=30, payment_days=60, freebies_cost=9000), 12500),
    (dict(qty=10, list_price=18999, discount_percent=7.5, advance_percent=25, payment_days=15), 0),  # a net price with paise, printed rounded
])
def test_a_quotation_downloaded_from_a_deal_is_read_exactly(terms, fees):
    """The quotation PDF every deal offers can be uploaded on the Quotations page: its payment lines ("Balance, due 45 days after
    delivery  Rs 2,85,120") are not a product or a delivery fee, and "From: ..." is not part of the vendor's name."""
    import company
    import pdfs
    from scenarios import Scenario
    offer = tools.Offer(**terms)
    s = Scenario("Deccan Tech", "low", "Office printer", offer.qty, offer.list_price, 14000, 10_000_000, one_time_fees=fees, deal_id=501)
    reading = ocr.read_lines(pdfs.quotation_pdf(501, offer, s), name="Quotation Q-501.pdf")
    q = read_quote(reading.lines)
    goods = tools.revenue(offer)
    assert q.vendor == company.SELLER["name"]
    assert [(i.description, i.qty, i.list_price) for i in q.items] == [("Office printer", offer.qty, offer.list_price)]
    assert q.net_subtotal == pytest.approx(goods, abs=1.0) and q.discount_percent == pytest.approx(offer.discount_percent)
    assert [(f.category, f.amount, f.hidden) for f in q.fees] == ([("installation", fees, False)] if fees else [])
    assert (q.advance_percent, q.payment_days) == (offer.advance_percent, offer.payment_days)
    assert q.stated_total == pytest.approx(goods + fees, abs=1.0) and q.total_cost() == pytest.approx(goods + fees, abs=1.0) and q.hidden_cost == 0
    assert q.warnings == ("No GST rate is stated; the total is shown without tax.",)  # the quotation says GST is charged as applicable


def test_a_serial_number_ocr_joined_to_the_name_is_not_part_of_the_name():
    head = ["V", "SI Description  Qty  Rate Disc %  Amount"]  # OCR read the "Sl" column heading as "SI"
    assert read_quote(head + ["1 Wi-Fi 6 access point  44  17,000  8  688,160"]).items[0].description == "Wi-Fi 6 access point"
    two = read_quote(head + ["1 Rack server 1U  2  1,50,000  0  3,00,000", "2 UPS 3 kVA online  2  36,000  0  72,000"])
    assert [i.description for i in two.items] == ["Rack server 1U", "UPS 3 kVA online"]
    # a name that itself starts with a number keeps it: the serial number is in its own column, or there is no serial column
    assert read_quote(head + ["1  1 TB hard disk  10  4,000  0  40,000"]).items[0].description == "1 TB hard disk"
    assert read_quote(["V", "Description  Qty  Rate  Amount", "4 port KVM switch  3  9,000  27,000"]).items[0].description == "4 port KVM switch"
    assert read_quote(head + ["1 1 TB hard disk  10  4,000  0  40,000"]).items[0].description == "1 TB hard disk"


def test_lines_that_split_the_payment_are_never_items_or_fees():
    lines = ["Quotation Q-7", "From: Hoysala Tech Supplies", "To: Deccan Tech",
             "Office printer  20  Rs 18,000  12%  Rs 15,840  Rs 3,16,800", "Total payable  Rs 3,16,800",
             "Advance (10% of the goods)  Rs 31,680", "Balance, due 45 days after delivery  Rs 2,85,120"]
    q = read_quote(lines)
    assert q.vendor == "Hoysala Tech Supplies" and len(q.items) == 1 and q.fees == ()
    assert (q.advance_percent, q.payment_days) == (10.0, 45) and q.total_cost() == pytest.approx(316800)
    assert read_quote(["Vendor: Kabini Networks", "Projector  5  Rs 37,500  Rs 1,87,500"]).vendor == "Kabini Networks"


def test_an_item_whose_name_starts_with_advance_or_balance_is_still_an_item():
    """Only a line about paying is skipped: "Advance replacement warranty" and "Balance board" are things being bought."""
    lines = ["Quotation Q-9", "From: Kabini Lab Supplies", "Description  Qty  Rate  Amount",
             "Advance replacement warranty, 3 years  2  7,500  15,000", "Balance board, wooden  4  1,250  5,000", "Total  Rs 20,000",
             "Advance (10% of the goods)  Rs 2,000", "Balance, due 45 days after delivery  Rs 18,000"]
    q = read_quote(lines)
    assert [(i.description, i.qty, i.list_price) for i in q.items] == [("Advance replacement warranty, 3 years", 2, 7500),
                                                                        ("Balance board, wooden", 4, 1250)]
    assert q.fees == () and (q.advance_percent, q.payment_days) == (10.0, 45) and q.total_cost() == pytest.approx(20000)


# ------------------------------------------------------------------ OCR: a line the engine is unsure of is read again on its own

def test_an_unsure_line_is_read_again_and_the_surer_reading_is_kept(monkeypatch):
    import numpy as np
    from PIL import Image
    page = Image.new("RGB", (400, 120), "white")
    line = np.array([[10, 10], [300, 10], [300, 40], [10, 40]], dtype=float)
    asked = []

    def recogniser(crop):  # stands in for RapidOCR's recogniser: the line alone is read right
        asked.append(crop.size)
        return "Delivery and freight are charged separately at Rs 4,100.", 0.99

    monkeypatch.setattr(ocr, "_recognise", recogniser)
    texts, scores = ocr._reread_weak(page, [line, line], ["Deli s e es e r e  rt0.", "Kabini Networks"], [0.65, 0.99])
    assert texts == ["Delivery and freight are charged separately at Rs 4,100.", "Kabini Networks"] and scores == [0.99, 0.99]
    assert len(asked) == 3  # only the unsure line, as three crops: trimmed, as detected, trimmed at twice the size
    assert asked[2] == (asked[0][0] * 2, asked[0][1] * 2) and asked[1][1] > asked[0][1]


@pytest.mark.parametrize("first, again, kept", [
    (0.70, 0.60, ("page", 0.70)),  # the second reading is less sure: the first stays
    (0.30, 0.85, ("page", 0.30)),  # left out by the page reading and still not sure enough: stays out (dropped by ocr_boxes)
    (0.30, 0.95, ("alone", 0.95)),  # left out by the page reading, now read with confidence: comes back
    (0.60, 0.70, ("alone", 0.70)),  # kept either way, the surer reading wins
])
def test_a_second_reading_is_used_only_when_the_recogniser_is_surer(monkeypatch, first, again, kept):
    import numpy as np
    from PIL import Image
    monkeypatch.setattr(ocr, "_recognise", lambda crop: ("alone", again))
    line = np.array([[5, 5], [200, 5], [200, 30], [5, 30]], dtype=float)
    texts, scores = ocr._reread_weak(Image.new("RGB", (300, 60), "white"), [line], ["page"], [first])
    assert (texts[0], scores[0]) == kept


def test_lines_still_unsure_after_reading_again_are_listed_for_a_person_to_check(monkeypatch):
    import io
    from PIL import Image
    picture = io.BytesIO()
    Image.new("RGB", (200, 100), "white").save(picture, format="PNG")
    boxes = [ocr.Box("Kabini Networks", 10, 10, 200, 30, 0.99), ocr.Box("Cartage Rs 2,4O0", 10, 50, 120, 70, 0.62),
             ocr.Box("extra", 130, 50, 180, 70, 0.97)]
    monkeypatch.setattr(ocr, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "ocr_boxes", lambda image, engine=None: (boxes, 0.86))
    reading = ocr.read_lines(picture.getvalue(), name="photo.png")
    assert reading.lines == ("Kabini Networks", "Cartage Rs 2,4O0 extra") and reading.unsure == ("Cartage Rs 2,4O0 extra",)
    assert ocr.read_lines(b"Kabini Networks", name="typed.txt").unsure == ()


SAMPLE_QUOTES = Path(__file__).parent.parent / "data" / "samples" / "quotes"


@ocr_missing
@pytest.mark.parametrize("name", sorted(p.name for p in SAMPLE_QUOTES.glob("quote_*") if p.suffix in (".pdf", ".jpg")))
def test_every_sample_on_the_quotations_page_is_read_exactly(name):
    """Each sample the page offers (digital PDFs and photos) against the answer key it was printed from."""
    import eval_quotes
    stem = Path(name).stem.removesuffix("_clean").removesuffix("_phone")
    key = json.loads((SAMPLE_QUOTES / f"{stem}.json").read_text(encoding="utf8"))
    reading = ocr.read_lines((SAMPLE_QUOTES / name).read_bytes(), name=name)
    q = read_quote(reading.lines)
    marked = eval_quotes.mark(q, key)
    assert marked["exact"] and marked["headline_ok"] and marked["extra_fees"] == 0, marked
    assert all(marked["fields"].values()), [k for k, ok in marked["fields"].items() if not ok]
    assert [i.description for i in q.items] == [i["description"] for i in key["items"]]
    assert q.vendor == key["vendor"]


@ocr_missing
def test_reading_one_line_alone_does_not_stop_the_next_page_being_read_whole():
    """RapidOCR keeps the settings of its last call: after the recogniser alone, the next page must still have its lines found."""
    from PIL import Image
    ocr._recognise(Image.new("RGB", (300, 40), "white"))
    reading = ocr.read_lines((SAMPLE_QUOTES / "quote_301_clean.jpg").read_bytes(), name="quote_301_clean.jpg")
    assert len(reading.lines) > 10 and reading.lines[0] == "Gokula Technologies"


def test_a_name_chosen_twice_gets_a_number_and_never_takes_another_files_name():
    """Two vendors' files are often both called Quotation.pdf; each keeps a name of its own, whatever the case of the letters."""
    taken = set()
    names = [quotes.unique_name(n, taken) for n in ("Quotation.pdf", "Quotation (2).pdf", "quotation.PDF", "Quotation.pdf", "scan", "a:b.v2.pdf", "a:b.v2.pdf")]
    assert names == ["Quotation.pdf", "Quotation (2).pdf", "quotation (3).PDF", "Quotation (4).pdf", "scan", "a:b.v2.pdf", "a:b.v2 (2).pdf"]  # as the page names them


def _key(stem: str) -> dict:
    return json.loads((SAMPLE_QUOTES / f"{stem}.json").read_text(encoding="utf8"))


def _png(image) -> bytes:
    import io
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


def test_a_picture_is_turned_and_put_on_white_paper_as_the_person_sees_it():
    import io
    from PIL import Image
    exif = Image.Exif()
    exif[0x0112] = 6  # EXIF orientation: turn 90 degrees clockwise to show
    buf = io.BytesIO()
    Image.new("RGB", (100, 40), "white").save(buf, "JPEG", exif=exif.tobytes())  # stored on its side: 100 wide, 40 tall
    assert ocr.upright(Image.open(buf)).size == (40, 100)
    assert ocr.upright(Image.new("RGBA", (8, 8), (0, 0, 0, 0))).getpixel((4, 4)) == (255, 255, 255)  # see-through is paper, not black
    assert ocr.upright(Image.new("RGBA", (8, 8), (20, 30, 40, 255))).getpixel((4, 4)) == (20, 30, 40)  # ink stays ink


@ocr_missing
def test_a_phone_photo_stored_on_its_side_is_read_upright():
    """A phone keeps a portrait photo on its side with a note to turn it. Before, the reader ignored the note: 6 lines of nonsense, total Rs 0."""
    import io
    from PIL import Image
    exif = Image.Exif()
    exif[0x0112] = 6
    buf = io.BytesIO()
    Image.open(SAMPLE_QUOTES / "quote_302_phone.jpg").rotate(90, expand=True).save(buf, "JPEG", quality=92, exif=exif.tobytes())
    q = read_quote(ocr.read_lines(buf.getvalue(), name="IMG_2041.jpg").lines)
    assert q.total_cost() == pytest.approx(_key("quote_302")["true_total"], abs=1.0) and q.vendor == _key("quote_302")["vendor"]


@ocr_missing
@pytest.mark.parametrize("palette", [False, True])
def test_a_picture_with_a_see_through_background_is_read(palette):
    """A PNG exported with no paper behind the ink. Before, the background turned black and nothing at all was read."""
    from PIL import Image
    ink = Image.open(SAMPLE_QUOTES / "quote_301_clean.jpg").convert("L")
    picture = Image.merge("RGBA", (Image.new("L", ink.size, 0),) * 3 + (ink.point(lambda v: 255 - v),))
    if palette:
        picture = picture.quantize(colors=64, method=Image.Quantize.FASTOCTREE)
    q = read_quote(ocr.read_lines(_png(picture), name="quotation.png").lines)
    assert q.total_cost() == pytest.approx(_key("quote_301")["true_total"], abs=1.0)


def test_a_list_number_ocr_joined_to_a_percentage_is_not_read_as_part_of_it():
    """OCR read "1. 100% advance payment is required before dispatch." as "1.100% advance ...": that is not a 1.1% advance."""
    head = ["V", "Laptop  10  10,000  1,00,000", "Grand total  1,00,000", "Terms and conditions"]
    q = read_quote(head + ["1.100% advance payment is required before dispatch.", "2. GST @ 18% is extra as applicable.", "3. Goods once sold will not be taken back."])
    assert (q.advance_percent, q.payment_days) == (100, 0)
    alone = read_quote(head + ["12.5% advance with the order, balance within 30 days."])  # no numbered list around it: a real 12.5%
    assert (alone.advance_percent, alone.payment_days) == (12.5, 30)
    listed = ["1. Prices are ex-works Mysuru.", "2. GST @ 18% is extra as applicable.", "3. Goods once sold will not be taken back."]
    above = read_quote(head[:3] + ["2.5% advance with the order, balance within 30 days.", "Terms and conditions"] + listed)
    assert (above.advance_percent, above.payment_days) == (2.5, 30)  # a numbered list further down the page is not its list
    last = read_quote(head + listed[:2] + ["3.100% advance payment is required before", "dispatch."])  # the list's last item, wrapped
    assert (last.advance_percent, last.payment_days) == (100, 0)
