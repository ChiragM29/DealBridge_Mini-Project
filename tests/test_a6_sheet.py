"""The reader sheet for the Hindi and Kannada explanations (A6): its ten deals cover every outcome on both sides, and with no
model it shows the fixed sentences, which use only the facts' numbers."""
import explain
import make_a6_sheet


def test_the_ten_deals_cover_every_outcome_on_both_sides():
    rows = make_a6_sheet.build(use_model=False)
    assert len(rows) == 10
    seen = {(r["side"], r["outcome"]) for r in rows}
    assert seen == {(side, outcome) for side in ("seller", "buyer") for outcome in make_a6_sheet.OUTCOME.values()}
    assert {r["approver"] for r in rows if r["approver"]} == {"Sales Manager", "Finance Head"}


def test_without_the_model_each_language_shows_the_fixed_sentences_in_its_script():
    for r in make_a6_sheet.build(use_model=False):
        for lang in ("hi", "kn"):
            assert r[lang]["model"] is None and explain.in_script(r[lang]["fixed"], lang, 0.5)


def test_the_page_has_a_part_for_each_language_and_a_box_for_each_text(tmp_path):
    rows = make_a6_sheet.build(use_model=False)
    page = make_a6_sheet.page(rows, used_model=False)
    assert "Part A: Hindi" in page and "Part B: Kannada" in page
    assert page.count("Wrong or misleading<br>") == 20  # 10 deals x 2 languages, fixed sentences only
