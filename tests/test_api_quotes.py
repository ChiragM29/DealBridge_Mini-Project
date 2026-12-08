"""The Quotations page reads exactly the quotations chosen: each one once, in the order chosen, every result labelled with its
place in that order and its file, and nothing swapped, dropped or added on the way."""
import json
from pathlib import Path

import pytest

import api
import ocr
from tests.test_api import client, login  # noqa: F401
from tests.test_app import web  # noqa: F401

QUOTES = Path(__file__).parent.parent / "data" / "samples" / "quotes"
A, B = (QUOTES / "quote_demo_a.pdf").read_bytes(), (QUOTES / "quote_demo_b.pdf").read_bytes()  # Hoysala Tech Supplies, Cauvery Business Systems


def key(name: str) -> dict:
    """The answer key that came with a sample quotation."""
    stem = Path(name).stem.removesuffix("_clean").removesuffix("_phone")
    return json.loads((QUOTES / f"{stem}.json").read_text(encoding="utf8"))


def read(client, uploads=(), **form):  # noqa: F811
    files = [("files", (name, data, "application/pdf")) for name, data in uploads]
    return client.post("/api/quotes/read", files=files or None, data=form)


@pytest.mark.parametrize("name", ["quote_305.pdf", "quote_demo_b.pdf", "quote_311.pdf"])
def test_the_one_sample_chosen_is_the_only_one_read(client, name):  # noqa: F811
    login(client, "procure")
    r = read(client, samples=name).json()
    assert r["chosen"] == [{"position": 1, "name": name, "file": name, "source": "sample", "size": (QUOTES / name).stat().st_size}]
    [q] = r["quotes"]
    assert (q["position"], q["name"], q["file"], q["source"]) == (1, name, name, "sample")
    assert q["vendor"] == key(name)["vendor"] and q["total"] == pytest.approx(key(name)["true_total"], abs=1.0)
    assert r["compare"] == [] and r["errors"] == []


def test_results_come_back_in_the_order_chosen_with_their_own_files(client):  # noqa: F811
    login(client, "procure")
    r = read(client, [("from Hoysala.pdf", A)], samples="quote_demo_b.pdf,quote_300.pdf", order="sample,file,sample", budget="900000").json()
    assert [(c["position"], c["name"], c["source"]) for c in r["chosen"]] == [
        (1, "quote_demo_b.pdf", "sample"), (2, "from Hoysala.pdf", "file"), (3, "quote_300.pdf", "sample")]
    assert [c["size"] for c in r["chosen"]] == [len(B), len(A), (QUOTES / "quote_300.pdf").stat().st_size]  # the page checks these against its list
    assert [(q["position"], q["name"], q["vendor"]) for q in r["quotes"]] == [
        (1, "quote_demo_b.pdf", "Cauvery Business Systems"), (2, "from Hoysala.pdf", "Hoysala Tech Supplies"), (3, "quote_300.pdf", "Tunga Systems")]
    assert {row["quote"]: row["position"] for row in r["compare"]} == {"quote_demo_b.pdf": 1, "from Hoysala.pdf": 2, "quote_300.pdf": 3}
    assert {row["quote"]: row["vendor"] for row in r["compare"]} == {q["name"]: q["vendor"] for q in r["quotes"]}


def test_two_files_with_the_same_name_are_both_read(client):  # noqa: F811
    """Two vendors' files are often both called Quotation.pdf: before, only the second one was read."""
    login(client, "procure")
    r = read(client, [("Quotation.pdf", A), ("Quotation.pdf", B)], budget="900000").json()
    assert [(q["name"], q["file"], q["vendor"]) for q in r["quotes"]] == [
        ("Quotation.pdf", "Quotation.pdf", "Hoysala Tech Supplies"), ("Quotation (2).pdf", "Quotation.pdf", "Cauvery Business Systems")]
    assert len(r["compare"]) == 2 and r["misleading"]  # the demo pair: the cheaper-looking quote is not the cheaper one


def test_an_uploaded_file_is_never_swapped_for_a_sample_with_the_same_name(client):  # noqa: F811
    """Before, a file the person uploaded as quote_300.pdf was replaced by the sample of that name, and the sample was read."""
    login(client, "procure")
    r = read(client, [("quote_300.pdf", A)], samples="quote_300.pdf", order="file,sample").json()
    assert [(q["name"], q["source"], q["vendor"]) for q in r["quotes"]] == [
        ("quote_300.pdf", "file", "Hoysala Tech Supplies"), ("quote_300 (2).pdf", "sample", "Tunga Systems")]


@pytest.mark.parametrize("form, message", [
    ({"samples": "quote_999.pdf"}, "There is no sample quotation called quote_999.pdf"),  # before: skipped without a word
    ({"samples": "../dealbridge.db"}, "There is no sample quotation called ../dealbridge.db"),
    ({"samples": "quote_300.json"}, "There is no sample quotation called quote_300.json"),  # the answer key is not a quotation
    ({"samples": "quote_300.pdf,quote_300.pdf"}, "chosen twice"),
    ({}, "Choose at least one quotation"),
    ({"samples": "quote_300.pdf", "order": "sample,sample"}, "did not arrive as they were chosen"),
    ({"samples": "quote_300.pdf", "order": "file"}, "did not arrive as they were chosen"),
    ({"samples": "quote_300.pdf", "order": "sample,photo"}, "did not arrive as they were chosen"),
])
def test_a_choice_that_cannot_be_read_as_made_is_refused_not_quietly_changed(client, form, message):  # noqa: F811
    login(client, "procure")
    r = read(client, **form)
    assert r.status_code == 400 and message in r.json()["detail"]


def test_too_many_or_too_large_quotations_are_refused(client, monkeypatch):  # noqa: F811
    login(client, "procure")
    names = [n for n in api.sample_quotes() if n.endswith(".pdf")][:api.MAX_QUOTES + 1]
    r = read(client, samples=",".join(names))
    assert r.status_code == 400 and f"at most {api.MAX_QUOTES}" in r.json()["detail"]
    monkeypatch.setattr(api, "MAX_QUOTE_BYTES", 1000)
    r = read(client, [("big.pdf", A)])
    assert r.status_code == 400 and "big.pdf is larger than" in r.json()["detail"]


def test_a_file_that_cannot_be_read_is_reported_under_its_own_name_and_the_rest_are_read(client):  # noqa: F811
    login(client, "procure")
    files = [("files", ("notes.docx", b"not a quotation", "application/octet-stream")), ("files", ("Quotation.pdf", A, "application/pdf"))]
    r = client.post("/api/quotes/read", files=files, data={"samples": ""}).json()
    assert [q["name"] for q in r["quotes"]] == ["Quotation.pdf"] and len(r["errors"]) == 1 and r["errors"][0].startswith("notes.docx: ")


def test_lines_the_ocr_was_unsure_of_are_shown_as_warnings(client, monkeypatch):  # noqa: F811
    login(client, "procure")
    real = ocr.read_lines

    def unsure(data, name=""):
        reading = real(data, name=name)
        return ocr.Reading(reading.lines, "ocr", reading.seconds, 1, "RapidOCR", 0.9, (reading.lines[3],))

    monkeypatch.setattr(ocr, "read_lines", unsure)
    [q] = read(client, samples="quote_300.pdf").json()["quotes"]
    assert any(w.startswith("Check this line on the quotation itself") and q["lines"][3] in w for w in q["warnings"])


def test_a_sample_opens_as_the_very_file_that_was_read(client):  # noqa: F811
    assert client.get("/api/quotes/samples/quote_300.pdf").status_code == 401
    login(client, "sales")
    assert client.get("/api/quotes/samples/quote_300.pdf").status_code == 403  # the seller does not read the buyer's quotations
    login(client, "procure")
    pdf = client.get("/api/quotes/samples/quote_300.pdf")
    assert pdf.status_code == 200 and pdf.content == (QUOTES / "quote_300.pdf").read_bytes()
    assert pdf.headers["content-type"] == "application/pdf" and pdf.headers["content-disposition"].startswith("inline")
    photo = client.get("/api/quotes/samples/quote_302_phone.jpg")
    assert photo.headers["content-type"] == "image/jpeg" and photo.content == (QUOTES / "quote_302_phone.jpg").read_bytes()
    for name in ("quote_999.pdf", "quote_300.json", "..%2Fdealbridge.db"):
        assert client.get(f"/api/quotes/samples/{name}").status_code == 404


def test_each_result_says_how_often_a_fee_is_charged_and_whether_gst_is_added(client):  # noqa: F811
    """So the page can say "each month" and "with 18% GST": the demo quote's hidden fees add up to Rs 27,500 on paper and Rs 32,450 with GST."""
    login(client, "procure")
    r = read(client, samples="quote_305.pdf,quote_demo_a.pdf").json()
    q, a = r["quotes"]
    k = key("quote_305.pdf")
    assert (q["years"], q["tax_percent"], q["tax_included"]) == (k["years"], k["tax_percent"], k["tax_included"])
    assert sorted((f["category"], f["recurring"], f["billing"]) for f in q["fees"]) == sorted((f["category"], f["recurring"], f["billing"]) for f in k["fees"])
    assert sum(f["amount"] for f in a["fees"] if f["hidden"]) == 27_500 and a["tax_percent"] == 18 and not a["tax_included"]
    assert a["hidden"] == pytest.approx(27_500 * 1.18) == pytest.approx(32_450)


def test_a_file_name_with_quote_marks_or_another_script_comes_back_as_chosen(client):  # noqa: F811
    """A browser sends " in a file name as %22 (the HTML rule for form uploads); the result must carry the name the person chose."""
    login(client, "procure")
    files = [("files", ('ಕೋಟೇಶನ್ %22A%22.pdf', A, "application/pdf")), ("files", ('Offer "B".pdf', B, "application/pdf"))]
    r = client.post("/api/quotes/read", files=files, data={"order": "file,file"}).json()
    assert [(c["name"], c["size"]) for c in r["chosen"]] == [('ಕೋಟೇಶನ್ "A".pdf', len(A)), ('Offer "B".pdf', len(B))]
    assert [q["vendor"] for q in r["quotes"]] == ["Hoysala Tech Supplies", "Cauvery Business Systems"]
