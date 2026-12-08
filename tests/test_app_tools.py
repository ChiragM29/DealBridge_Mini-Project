"""The Quote reader and Contract check pages, driven like a user would (Streamlit's own test runner, no browser)."""
import json
from pathlib import Path

import pytest
import streamlit as st

import generate_contracts as gc
import generate_quotes as gq
import llm
import ocr
from tests.test_app import by_label, goto, logged_in, new_app, web  # noqa: F401  (web is a fixture)

SAMPLES = Path(__file__).resolve().parent.parent / "data" / "samples"
BUDGET = "Your budget for this purchase in rupees (private; 0 means no budget)"


@pytest.fixture(autouse=True)
def fresh_caches():
    st.cache_data.clear()
    yield
    st.cache_data.clear()


def key_of(name: str) -> dict:
    """The answer key written beside a sample file (a scan shares the key of its PDF)."""
    stem = Path(name).stem
    for suffix in ("_clean", "_phone", "_poor"):
        stem = stem.removesuffix(suffix)
    return json.loads((SAMPLES / ("quotes" if name.startswith("quote") else "contracts") / f"{stem}.json").read_text(encoding="utf8"))


def sample_quote_with_hidden_fees(n: int = 1) -> list[str]:
    found = [p.name for p in sorted((SAMPLES / "quotes").glob("quote_3*.pdf")) if any(f["hidden"] for f in key_of(p.name)["fees"])]
    assert len(found) >= n
    return found[:n]


def money(x: float) -> str:
    return f"Rs {x:,.0f}"


# ------------------------------------------------------------------ who sees what

def test_the_buyer_side_sees_the_quote_reader_and_everyone_sees_the_contract_check(web):
    options = lambda user: list(logged_in(web, user).sidebar.radio[0].options)
    assert "Quote reader" in options("procure") and "Quote reader" in options("finance")
    assert "Quote reader" not in options("sales") and "Quote reader" not in options("salesmgr")  # the page asks for a private budget
    assert all("Contract check" in options(u) for u in ("sales", "salesmgr", "procure", "finance"))


def test_the_sample_files_are_there_and_belong_to_the_evaluation_seeds():
    assert len(list((SAMPLES / "quotes").glob("quote_3*.pdf"))) == 15 and len(list((SAMPLES / "contracts").glob("contract_3*.txt"))) == 10
    assert [key_of(f"quote_{s}.pdf")["layout"] for s in range(300, 305)] == ["table", "letter", "proforma", "plain", "ledger"] and gc.make_contract(300)[0] == (SAMPLES / "contracts" / "contract_300.txt").read_text(encoding="utf8")


# ------------------------------------------------------------------ quote reader

def test_the_quote_reader_starts_empty_and_asks_for_a_quotation(web):
    at = goto(logged_in(web, "procure"), "Quote reader")
    assert not at.exception and at.header[0].value == "Quote reader"
    assert any("Add one or more quotations" in i.value for i in at.info)


def test_one_sample_quote_shows_its_total_cost_and_the_fees_the_vendors_total_leaves_out(web):
    name = sample_quote_with_hidden_fees()[0]
    key = key_of(name)
    at = goto(logged_in(web, "procure"), "Quote reader")
    at.multiselect[0].select(name).run()
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Total cost"] == money(key["true_total"])
    assert metrics["Vendor's own total"] == money(key["headline_total"])
    assert metrics["Hidden fees"] == money(key["true_total"] - key["headline_total"])
    assert any("leaves out" in w.value for w in at.warning)
    fees = at.dataframe[-1].value
    assert list(fees["In the vendor's total?"]).count("No: hidden") == sum(f["hidden"] for f in key["fees"])
    assert any("pdf text" in str(c.value) or "text of the PDF" in str(c.value) for c in at.caption)


def test_two_sample_quotes_are_compared_on_total_cost_and_the_budget_is_checked(web):
    names = [p.name for p in sorted((SAMPLES / "quotes").glob("quote_3*.pdf"))][:2]
    keys = [key_of(n) for n in names]
    at = goto(logged_in(web, "procure"), "Quote reader")
    at.multiselect[0].select(names[0]).run()
    at.multiselect[0].select(names[1]).run()
    assert not at.exception
    table = at.dataframe[0].value
    assert all(abs(a - b) < 1 for a, b in zip(table["Total cost (Rs)"], sorted(k["true_total"] for k in keys)))  # cheapest first
    assert len(table) == 2 and "Within budget" not in table.columns
    by_label(at.number_input, BUDGET).set_value(1000).run()
    assert "Within budget" in at.dataframe[0].value.columns
    assert any("over your budget" in e.value for e in at.error)
    cheapest = min(k["true_total"] for k in keys)
    by_label(at.number_input, BUDGET).set_value(int(cheapest) + 1).run()
    assert any("within your budget" in s.value for s in at.success)


def test_an_uploaded_quotation_is_read_like_a_sample(web):
    name = sample_quote_with_hidden_fees()[0]
    data = (SAMPLES / "quotes" / name).read_bytes()
    at = goto(logged_in(web, "finance"), "Quote reader")
    at.file_uploader[0].set_value((name, data, "application/pdf")).run()
    assert not at.exception
    assert {m.label: m.value for m in at.metric}["Total cost"] == money(key_of(name)["true_total"])


def test_each_chosen_file_is_read_as_itself_even_with_the_same_name(web):
    """Before, files were kept by name: a second Quotation.pdf replaced the first, and a sample replaced an upload of the same name."""
    a, b = (SAMPLES / "quotes" / "quote_demo_a.pdf").read_bytes(), (SAMPLES / "quotes" / "quote_demo_b.pdf").read_bytes()
    at = goto(logged_in(web, "procure"), "Quote reader")
    at.file_uploader[0].set_value([("Quotation.pdf", a, "application/pdf"), ("Quotation.pdf", b, "application/pdf")]).run()
    assert not at.exception
    rows = at.dataframe[0].value
    assert sorted(zip(rows["Quotation"], rows["Vendor"])) == [("Quotation (2).pdf", "Cauvery Business Systems"), ("Quotation.pdf", "Hoysala Tech Supplies")]
    at.file_uploader[0].set_value([("quote_300.pdf", a, "application/pdf")]).run()
    at.multiselect[0].select("quote_300.pdf").run()
    rows = at.dataframe[0].value
    assert sorted(zip(rows["Quotation"], rows["Vendor"])) == [("quote_300 (2).pdf", key_of("quote_300.pdf")["vendor"]), ("quote_300.pdf", "Hoysala Tech Supplies")]


def test_a_file_that_cannot_be_read_gives_a_message_and_not_a_crash(web):
    at = goto(logged_in(web, "procure"), "Quote reader")
    at.file_uploader[0].set_value(("broken.pdf", b"this is not really a PDF file", "application/pdf")).run()
    assert not at.exception and any("broken.pdf" in e.value for e in at.error)


@pytest.mark.skipif(not ocr.ocr_available(), reason="RapidOCR is not installed")
def test_a_scanned_sample_is_read_with_ocr_and_says_how(web):
    scan = sorted((SAMPLES / "quotes").glob("quote_301_clean.jpg"))[0].name
    at = goto(logged_in(web, "procure"), "Quote reader")
    at.multiselect[0].select(scan).run()
    assert not at.exception
    assert any("read by OCR" in str(c.value) for c in at.caption)
    assert {m.label: m.value for m in at.metric}["Total cost"] == money(key_of(scan)["true_total"])


def test_payment_terms_that_break_the_buyer_handbook_are_called_out(web):
    quote = ["Vikram Supplies", "Laptop  10  10,000  1,00,000", "Grand total  1,00,000", "Payment terms: 50% advance, balance within 15 days of delivery.", "GST @ 18% extra"]
    at = goto(logged_in(web, "procure"), "Quote reader")
    at.file_uploader[0].set_value(("terms.txt", "\n".join(quote).encode(), "text/plain")).run()
    warnings = " ".join(w.value for w in at.warning)
    assert "B3" in warnings and "B4" in warnings


def test_a_quotation_attached_to_a_purchase_request_puts_its_one_time_fees_into_the_deal(web):
    import session
    db_path, _ = web
    name = sample_quote_with_hidden_fees()[0]
    key = key_of(name)
    one_time = sum(f["amount"] for f in key["fees"] if not f["recurring"])
    hidden = sum(f["amount"] for f in key["fees"] if not f["recurring"] and f["hidden"])
    at = goto(logged_in(web, "procure"), "My purchases")
    at.file_uploader[0].set_value((name, (SAMPLES / "quotes" / name).read_bytes(), "application/pdf"))
    by_label(at.button, "Send request").click().run()
    assert not at.exception
    message = " ".join(s.value for s in at.success)
    assert "one-time fees" in message and money(one_time) in message and money(hidden) in message
    deal = session.Store(db_path).load(session.Store(db_path).list_ids()[-1])
    assert deal.scenario.one_time_fees == pytest.approx(one_time)


def test_a_request_without_a_quotation_has_no_fees_and_a_bad_quotation_does_not_stop_the_request(web):
    import session
    db_path, _ = web
    at = goto(logged_in(web, "procure"), "My purchases")
    by_label(at.button, "Send request").click().run()
    assert session.Store(db_path).load(session.Store(db_path).list_ids()[-1]).scenario.one_time_fees == 0
    at.file_uploader[0].set_value(("broken.pdf", b"not a pdf", "application/pdf"))
    by_label(at.button, "Send request").click().run()
    assert any("could not be read" in w.value for w in at.warning) and any("Request" in s.value for s in at.success)
    assert session.Store(db_path).load(session.Store(db_path).list_ids()[-1]).scenario.one_time_fees == 0


# ------------------------------------------------------------------ contract check

def by_start(elements, start):
    found = [e for e in elements if str(getattr(e, "label", "")).startswith(start)]
    assert found, f"nothing starts with {start!r}; have {[getattr(e, 'label', None) for e in elements]}"
    return found[0]


def run_check(at, name=None, both=False, model=False):
    by_label(at.radio, "The contract").set_value("Try a sample contract").run()
    if name:
        at.selectbox[0].select(name).run()
    if both:
        by_start(at.checkbox, "Also show the risks").check().run()
    if model:
        by_start(at.checkbox, "Also ask the language model").check().run()
    by_label(at.button, "Check the contract").click().run()
    return at


def listed_risks(at) -> set[str]:
    table = [d.value for d in at.dataframe]
    return {row.split()[0] for t in table for row in t["Risk"]} if table else set()


def test_the_contract_check_shows_what_a_buyer_should_worry_about_and_nothing_more_until_asked(web):
    name = "contract_300.txt"
    key = json.loads((SAMPLES / "contracts" / "contract_300.json").read_text(encoding="utf8"))
    at = run_check(goto(logged_in(web, "procure"), "Contract check"), name)
    assert not at.exception
    planted_buyer = {p["risk"] for p in key["planted"] if p["exposes"] in ("buyer", "both")}
    assert listed_risks(at) == planted_buyer
    at = run_check(goto(logged_in(web, "procure"), "Contract check"), name, both=True)
    assert listed_risks(at) == {p["risk"] for p in key["planted"]}


def test_a_seller_sees_the_risks_that_expose_the_seller(web):
    name = next(n for n in (p.name for p in sorted((SAMPLES / "contracts").glob("contract_30*.txt")))
                if any(p["exposes"] == "seller" for p in json.loads((SAMPLES / "contracts" / n.replace(".txt", ".json")).read_text(encoding="utf8"))["planted"]))
    key = json.loads((SAMPLES / "contracts" / name.replace(".txt", ".json")).read_text(encoding="utf8"))
    at = run_check(goto(logged_in(web, "sales"), "Contract check"), name)
    assert listed_risks(at) == {p["risk"] for p in key["planted"] if p["exposes"] in ("seller", "both")}
    assert not at.exception and at.metric[0].label == "High risk"


def test_each_finding_can_be_opened_to_see_why_and_what_to_do(web):
    at = run_check(goto(logged_in(web, "procure"), "Contract check"), "contract_300.txt")
    assert len(at.expander) >= 2
    text = " ".join(m.value for e in at.expander for m in e.markdown)
    assert "What the contract says:" in text and "Why it matters:" in text and "Safer wording:" in text


def test_a_pasted_contract_is_checked_and_an_empty_one_is_refused(web):
    at = goto(logged_in(web, "procure"), "Contract check")
    by_label(at.radio, "The contract").set_value("Paste the text").run()
    by_label(at.button, "Check the contract").click().run()
    assert any("Add the contract first" in i.value for i in at.info)
    at.text_area[0].set_value("1. Price\nThe Supplier may change the prices at any time at its sole discretion.\n\n2. Payment\nPayment within 10 days.").run()
    by_label(at.button, "Check the contract").click().run()
    assert not at.exception and {"K6", "K7"} <= listed_risks(at)


def test_text_with_no_numbered_clauses_is_warned_about(web):
    at = goto(logged_in(web, "procure"), "Contract check")
    by_label(at.radio, "The contract").set_value("Paste the text").run()
    at.text_area[0].set_value("The Supplier shall supply laptops to the Customer.").run()
    by_label(at.button, "Check the contract").click().run()
    assert any("No numbered clauses" in w.value for w in at.warning)


def test_the_language_model_is_used_only_when_asked_and_its_answers_are_checked(web, monkeypatch):
    calls = []
    contract = "1. Price\nThe Supplier reserves the right to alter the rates in Schedule A whenever it considers it necessary.\n\n2. Payment\nPayment within 45 days."

    def fake_caller(model=None):
        def ask(prompt, system):
            calls.append(prompt)
            return {"findings": [{"risk": "K6", "clause": 1, "quote": "The Supplier reserves the right to alter the rates in Schedule A whenever it considers it necessary"},
                                 {"risk": "K9", "clause": 1, "quote": "a sentence that is not in the contract at all"}],
                    "late_payment_clause": None, "liability_cap_clause": None, "payment": None, "renewal": None}
        return ask

    monkeypatch.setattr(llm, "json_caller", fake_caller)
    at = goto(logged_in(web, "procure"), "Contract check")
    by_label(at.radio, "The contract").set_value("Paste the text").run()
    at.text_area[0].set_value(contract).run()
    by_label(at.button, "Check the contract").click().run()
    assert calls == [] and "K6" not in listed_risks(at)  # off by default: the keyword checks do not know this wording
    by_start(at.checkbox, "Also ask the language model").check().run()
    by_label(at.button, "Check the contract").click().run()
    assert len(calls) == 1 and "K6" in listed_risks(at)
    assert any("dropped" in i.value for i in at.info)  # the made-up quote was refused, and the user is told
    assert any("language model" in str(d.value["Found by"].tolist()) for d in at.dataframe)


def test_the_contract_report_stays_when_the_other_side_tick_box_is_changed_and_goes_when_the_text_changes(web):
    key = json.loads((SAMPLES / "contracts" / "contract_300.json").read_text(encoding="utf8"))
    at = run_check(goto(logged_in(web, "procure"), "Contract check"), "contract_300.txt")
    before = listed_risks(at)
    by_start(at.checkbox, "Also show the risks").check().run()  # no second press of the button
    assert before < listed_risks(at) == {p["risk"] for p in key["planted"]}
    at.selectbox[0].select("contract_301.txt").run()
    assert listed_risks(at) == set() and not at.metric  # another contract: the old report is not shown against it


def test_paddleocr_is_offered_on_the_quote_reader_only_when_it_is_set_up_and_a_failure_is_shown_as_a_message(web, monkeypatch):
    monkeypatch.setattr(ocr, "paddle_available", lambda: False)
    at = goto(logged_in(web, "procure"), "Quote reader")
    assert not any(r.label == "Reading scans and photos with" for r in at.radio)
    monkeypatch.setattr(ocr, "paddle_available", lambda: True)
    monkeypatch.setattr(ocr, "PADDLE_PYTHON", str(SAMPLES / "no-such-python.exe"))
    at = goto(logged_in(web, "procure"), "Quote reader")
    radio = by_label(at.radio, "Reading scans and photos with")
    assert radio.value.startswith("RapidOCR")  # the fast engine is the default
    radio.set_value(next(o for o in radio.options if o.startswith("PaddleOCR"))).run()
    at.multiselect[0].select("quote_301_clean.jpg").run()
    assert not at.exception and any("quote_301_clean.jpg" in e.value for e in at.error)


def test_a_quote_paid_wholly_in_advance_is_not_warned_about_zero_days_and_the_tables_show_whole_rupees(web):
    name = next(p.name for p in sorted((SAMPLES / "quotes").glob("quote_3*.pdf")) if key_of(p.name)["advance_percent"] == 100)
    other = next(p.name for p in sorted((SAMPLES / "quotes").glob("quote_3*.pdf")) if p.name != name and key_of(p.name)["tax_percent"] != 18)
    at = goto(logged_in(web, "procure"), "Quote reader")
    at.multiselect[0].select(name).run()
    at.multiselect[0].select(other).run()
    warnings = " ".join(w.value for w in at.warning)
    assert "B4" in warnings and "within 0 days" not in warnings
    table = at.dataframe[0].value  # the comparison
    for column in ("Vendor's own total (Rs)", "Hidden fees (Rs)", "Total cost (Rs)"):
        assert all(float(v) == round(float(v)) for v in table[column])


def test_the_demo_pair_shows_that_the_cheaper_vendor_total_is_not_the_cheaper_quotation(web):
    a, b = key_of("quote_demo_a.pdf"), key_of("quote_demo_b.pdf")
    assert a["headline_total"] < b["headline_total"] and a["true_total"] > b["true_total"]  # what the pair is made to show
    assert sum(f["hidden"] for f in a["fees"]) == 3 and sum(f["hidden"] for f in b["fees"]) == 0
    at = goto(logged_in(web, "procure"), "Quote reader")
    at.multiselect[0].select("quote_demo_a.pdf").run()
    at.multiselect[0].select("quote_demo_b.pdf").run()
    assert not at.exception
    table = at.dataframe[0].value
    assert list(table["Quotation"]) == ["quote_demo_b.pdf", "quote_demo_a.pdf"]  # cheapest on total cost first
    assert list(table["Total cost (Rs)"]) == [round(b["true_total"]), round(a["true_total"])]
    assert any("is not the cheapest quotation once hidden fees are counted" in w.value and "quote_demo_a.pdf" in w.value for w in at.warning)
