import pytest

import contracts
import eval_contracts
import generate_contracts as gc
from contracts import check_contract, check_llm_review, load_playbook, sentences, split_clauses

PB = load_playbook()

# A complete contract in which every clause is safe: the checker must have nothing to say about it.
SAFE = """SUPPLY AGREEMENT

1. Parties and Purpose
This Agreement is made on 6 March 2026 between Hoysala Tech Supplies, Mysuru (the "Supplier") and Vijaya Hospitals, Mangaluru (the "Customer").

2. Price
The prices for the goods are set out in Schedule A. The prices stay fixed for the whole term of this Agreement and can be changed only by a written amendment signed by both parties.

3. Charges and Taxes
Apart from GST, the Customer pays only the prices in Schedule A, which are all-inclusive.

4. Payment
The Customer shall pay each invoice within 45 days of the invoice date. An advance of 10% of the order value is payable with the purchase order.

5. Late Payment
If the Customer does not pay an invoice by its due date, interest at 1.5% per month is payable on the overdue amount from the due date until the date of payment.

6. Term and Renewal
This Agreement runs for 12 months and does not renew automatically at the end of that term.

7. Termination
Either party may terminate this Agreement for convenience by giving 30 days' written notice to the other party.

8. Warranty
The Supplier warrants that the goods will be free from defects for 12 months from delivery and will repair or replace any defective goods free of charge.

9. Limitation of Liability
Nothing in this Agreement limits liability for fraud or for death caused by negligence, but all other liability of either party shall not exceed the value of the order concerned.

10. Indemnity
Each party shall indemnify the other against third-party claims caused by its own negligence.

11. Governing Law and Disputes
This Agreement is governed by the laws of India. Any dispute shall be settled by arbitration in Mysuru.
"""


def with_clause(heading_number: int, new_text: str, base: str = SAFE) -> str:
    """The safe contract with one clause's text replaced."""
    parts = base.split("\n\n")
    for i, part in enumerate(parts):
        if part.startswith(f"{heading_number}. "):
            parts[i] = part.split("\n")[0] + "\n" + new_text
    return "\n\n".join(parts)


def risks_of(report, side=None):
    return {(f.risk, f.clause) for f in report.findings}


# ------------------------------------------------------------------ the playbook and the clauses

def test_the_playbook_has_all_twelve_risks_with_severity_exposure_reason_and_fix():
    assert sorted(PB, key=lambda k: int(k[1:])) == [f"K{i}" for i in range(1, 13)]
    assert PB["K1"].severity == "high" and PB["K12"].severity == "low" and PB["K4"].exposes == "seller" and PB["K7"].exposes == "both"
    assert PB["K3"].exposes == "buyer" and PB["K5"].exposes == "both"
    assert all(e.why and e.fix and e.title for e in PB.values())


def test_a_contract_is_split_into_its_numbered_clauses():
    clauses = split_clauses(SAFE)
    assert [c.number for c in clauses] == list(range(0, 12))
    assert clauses[0].heading == "Preamble" and clauses[2].heading == "Price" and "stay fixed" in clauses[2].text
    inline = split_clauses("1. Term and Renewal. This Agreement runs for twelve months and then ends unless both sides agree otherwise.\n2. Price. The prices are fixed for the term of this Agreement and may change only in writing.")
    assert [(c.number, c.heading) for c in inline if c.number] == [(1, "Term and Renewal"), (2, "Price")]
    assert sentences("One is first. Two is second; Three is third.") == ["One is first.", "Two is second;", "Three is third."]


def test_the_safe_contract_raises_nothing():
    report = check_contract(SAFE)
    assert report.findings == (), [(f.risk, f.clause, f.excerpt) for f in report.findings]


# ------------------------------------------------------------------ each risk, with a risky wording and a safe one that looks alike

RISKY = [
    (9, "K1", "The liability of the Supplier under this Agreement is unlimited."),
    (9, "K1", "The Supplier shall be liable for all losses, damages and costs of the other party arising from this Agreement, without any limit."),
    (10, "K2", "The Customer shall indemnify and hold harmless the Supplier against any and all claims, losses and expenses of any kind."),
    (6, "K3", "This Agreement runs for 12 months and shall then renew automatically for successive periods of 12 months, unless a party gives 30 days' written notice before the end of the current term."),
    (7, "K5", "The Supplier may terminate this Agreement at any time without cause or notice. The Customer has no right to terminate before the end of the term."),
    (7, "K5", "Only the Customer may terminate this Agreement for convenience; the Supplier may terminate only with the Customer's written consent."),
    (2, "K6", "Prices are those in Schedule A, but the Supplier may change them from time to time without notice."),
    (3, "K9", "The prices in Schedule A cover the goods only. The Supplier may add charges for delivery, handling and any other services at the rates it decides from time to time."),
    (8, "K10", "The goods are supplied as is, and the Supplier gives no warranty of any kind."),
    (8, "K10", "The Supplier disclaims all warranties, express or implied."),
    (11, "K12", "This Agreement is governed by the laws of England, and the courts of London shall have exclusive jurisdiction."),
    (11, "K12", "Any dispute shall be resolved by arbitration in Singapore."),
    (5, "K4", "The Supplier shall not charge interest or any penalty on late payments."),
    (5, "K4", "No late fee, interest or other penalty applies if the Customer pays after the due date."),
]


@pytest.mark.parametrize("clause, risk, text", RISKY)
def test_a_risky_clause_is_flagged_in_its_own_clause(clause, risk, text):
    report = check_contract(with_clause(clause, text))
    assert (risk, clause) in risks_of(report), [(f.risk, f.clause) for f in report.findings]
    finding = next(f for f in report.findings if f.risk == risk)
    assert finding.excerpt and finding.fix and finding.why and finding.heading


def test_a_missing_exclusivity_clause_is_not_a_finding_but_a_one_sided_commitment_is():
    base = SAFE + "\n12. Exclusivity\nThis Agreement is non-exclusive. The Customer may buy similar goods from other suppliers, and no minimum quantity is required.\n"
    assert check_contract(base).findings == ()
    risky = SAFE + "\n12. Exclusivity\nThe Customer shall buy all its requirements of the goods exclusively from the Supplier during the term of this Agreement.\n"
    assert ("K8", 12) in risks_of(check_contract(risky))
    commitment = SAFE + "\n12. Exclusivity\nThe Customer commits to a minimum purchase of 500 units each year whether or not it orders them.\n"
    assert ("K8", 12) in risks_of(check_contract(commitment))
    jurisdiction = with_clause(11, "Indian law applies to this Agreement and the courts at Mysuru have exclusive jurisdiction.")
    assert check_contract(jurisdiction).findings == ()  # "exclusive jurisdiction" is not exclusivity of supply


@pytest.mark.parametrize("clause, text", [
    (9, "The total liability of either party under this Agreement shall not exceed the total fees paid under it in the twelve months before the claim."),
    (9, "Each party's aggregate liability for all claims is limited to the value of the purchase order to which the claim relates."),
    (6, "This Agreement does not renew automatically at the end of its 12 month term."),
    (6, "The initial term is 12 months. After that the Agreement ends, unless both parties agree in writing to extend it."),
    (7, "Each party may end this Agreement at any time, without giving a reason, by 45 days' written notice to the other."),
    (2, "No increase in price takes effect unless the Customer has agreed to it in writing."),
    (8, "Goods carry a warranty of 12 months against defects in materials and workmanship; defective goods are repaired or replaced at the Supplier's cost."),
    (10, "A party that is sued by a third party because of the other party's negligence shall be reimbursed by that other party for the damages awarded."),
    (11, "Indian law applies to this Agreement and the courts at Bengaluru have exclusive jurisdiction."),
    (5, "Overdue invoices carry a late-payment charge of 2% per month, calculated from the due date."),
])
def test_a_safe_clause_that_shares_words_with_a_risky_one_is_left_alone(clause, text):
    assert check_contract(with_clause(clause, text)).findings == ()


def test_auto_renewal_is_high_only_when_the_notice_or_the_term_is_long():
    wording = "This Agreement shall renew automatically for successive periods of {m} months, unless a party gives {n} days' written notice before the end of the current term."
    severity = lambda m, n: next(f.severity for f in check_contract(with_clause(6, wording.format(m=m, n=n))).findings if f.risk == "K3")
    assert severity(12, 30) == "medium" and severity(12, 60) == "medium"
    assert severity(12, 90) == "high" and severity(24, 30) == "high" and severity(36, 180) == "high"


@pytest.mark.parametrize("text, rule, exposes", [
    ("The Customer shall pay each invoice within 15 days of the invoice date.", "B3", "buyer"),
    ("Payment is due 30 days after delivery of the goods.", "B3", "buyer"),
    ("The Customer shall pay each invoice within 90 days of the invoice date.", "S4", "seller"),
    ("Payment is due 120 days after delivery of the goods.", "S4", "seller"),
    ("The Customer shall pay each invoice within 45 days of the invoice date. The Customer shall pay 50% of the price in advance and the balance on the due date.", "B4", "buyer"),
    ("Payment is due 60 days after delivery. An advance of 100% of the order value is payable with the purchase order.", "B4", "buyer"),
])
def test_payment_terms_are_checked_against_the_buyer_and_seller_handbooks(text, rule, exposes):
    report = check_contract(with_clause(4, text))
    finding = next(f for f in report.findings if f.risk == "K7")
    assert (finding.rule, finding.exposes, finding.clause) == (rule, exposes, 4)
    assert rule in finding.why


@pytest.mark.parametrize("text", ["The Customer shall pay each invoice within 45 days of the invoice date.", "Payment is due 60 days after delivery.",
                                  "The Customer shall pay each invoice within 50 days of the invoice date. An advance of 20% of the order value is payable with the purchase order."])
def test_payment_terms_inside_both_handbooks_are_fine(text):
    assert check_contract(with_clause(4, text)).findings == ()


def test_the_two_missing_clauses_are_reported_without_a_clause_number():
    no_late = SAFE.replace("5. Late Payment\nIf the Customer does not pay an invoice by its due date, interest at 1.5% per month is payable on the overdue amount from the due date until the date of payment.\n\n", "")
    report = check_contract(no_late)
    assert [(f.risk, f.clause, f.missing, f.exposes) for f in report.findings] == [("K4", None, True, "seller")]
    no_cap = with_clause(9, "The Supplier will perform its obligations with reasonable care.")
    report = check_contract(no_cap)
    assert [(f.risk, f.clause, f.missing, f.exposes) for f in report.findings] == [("K11", None, True, "both")]
    assert "limits" in report.findings[0].excerpt


def test_an_unlimited_liability_is_reported_once_and_not_also_as_a_missing_cap():
    report = check_contract(with_clause(9, "The liability of the Supplier under this Agreement is unlimited."))
    assert [f.risk for f in report.findings] == ["K1"]


def test_findings_are_sorted_by_severity_and_can_be_limited_to_one_side():
    text = with_clause(2, "Prices may be changed by the Supplier from time to time without notice.")
    text = with_clause(7, "The Supplier may terminate this Agreement at any time without cause or notice. The Customer has no right to terminate.", text)
    text = with_clause(8, "The goods are supplied as is, and the Supplier gives no warranty of any kind.", text)
    text = with_clause(5, "The Supplier shall not charge interest or any penalty on late payments.", text)
    report = check_contract(text)
    assert [f.severity for f in report.findings] == sorted((f.severity for f in report.findings), key=contracts.SEVERITY_ORDER.get)
    assert {f.risk for f in report.for_side("buyer")} == {"K5", "K6", "K10"}  # K4 exposes only the seller
    assert {f.risk for f in report.for_side("seller")} == {"K5", "K4"}


# ------------------------------------------------------------------ the language model's reading is checked before it is used

def stub(**answer):
    base = {"findings": [], "late_payment_clause": 5, "liability_cap_clause": 9, "payment": None, "renewal": None}
    base.update(answer)
    return lambda prompt, system: base


UNUSUAL = ("The Supplier reserves the right to alter the rates in Schedule A whenever it considers it necessary, "
           "and the new rates bind the Customer once communicated.")


def test_a_finding_whose_words_are_in_the_clause_is_accepted_and_filled_in_from_the_playbook():
    text = with_clause(2, UNUSUAL)
    assert check_contract(text).findings == ()  # the keyword checks do not know this wording
    report = check_contract(text, llm=stub(findings=[{"risk": "K6", "clause": 2, "quote": "The Supplier reserves the right to alter the rates in Schedule A whenever it considers it necessary"}]))
    (finding,) = report.findings
    assert (finding.risk, finding.clause, finding.severity, finding.exposes, finding.source) == ("K6", 2, "high", "buyer", "language model")
    assert finding.why == PB["K6"].why and finding.fix == PB["K6"].fix and "reserves the right" in finding.excerpt
    assert report.used_model and report.notes == ()


def test_made_up_quotes_wrong_clauses_and_unknown_risks_are_dropped():
    text = with_clause(2, UNUSUAL)
    raw = {"findings": [{"risk": "K6", "clause": 2, "quote": "The Supplier may double the price whenever it likes"},  # not in the clause
                        {"risk": "K6", "clause": 99, "quote": UNUSUAL},  # no such clause
                        {"risk": "K6", "clause": 3, "quote": UNUSUAL},  # a different clause
                        {"risk": "K99", "clause": 2, "quote": UNUSUAL},  # not a risk
                        {"risk": "K7", "clause": 2, "quote": UNUSUAL},  # payment limits are applied by the code, not claimed by the model
                        {"risk": "K6", "clause": 2, "quote": "rates"}]}  # far too short to check
    report = check_contract(text, llm=stub(**raw))
    assert report.findings == ()
    assert any("6 suggestion" in n for n in report.notes)


def test_a_quote_may_differ_in_case_spacing_and_end_punctuation():
    assert contracts._verbatim("the supplier  reserves the right to ALTER the rates in schedule a", UNUSUAL).startswith("The Supplier reserves")
    assert contracts._verbatim("Prices are fixed for the whole term", UNUSUAL) is None
    assert contracts._verbatim("short", UNUSUAL) is None


def test_payment_limits_are_applied_by_the_code_to_the_numbers_the_model_read():
    text = with_clause(4, "Invoices are settled a fortnight after receipt of the goods.")
    assert check_contract(text).findings == ()
    report = check_contract(text, llm=stub(payment={"clause": 4, "days": 14, "advance_percent": 30}))
    assert [(f.risk, f.rule, f.exposes) for f in report.findings] == [("K7", "B3", "buyer"), ("K7", "B4", "buyer")]
    assert check_contract(text, llm=stub(payment={"clause": 4, "days": 45, "advance_percent": None})).findings == ()
    assert check_contract(text, llm=stub(payment={"clause": 4, "days": 75, "advance_percent": None})).findings[0].rule == "S4"
    assert check_contract(text, llm=stub(payment={"clause": 40, "days": 5, "advance_percent": None})).findings == ()  # no such clause


def test_the_model_can_show_that_a_clause_the_keywords_missed_is_present():
    no_words = SAFE.replace("If the Customer does not pay an invoice by its due date, interest at 1.5% per month is payable on the overdue amount from the due date until the date of payment.",
                            "For each month of delay in settling an invoice the Customer shall pay 2% of the unpaid amount to the Supplier.")
    no_words = no_words.replace("Nothing in this Agreement limits liability for fraud or for death caused by negligence, but all other liability of either party shall not exceed the value of the order concerned.",
                                "Neither party's total liability to the other under this Agreement shall be more than the contract value.")
    report = check_contract(no_words)
    assert {f.risk for f in report.findings} == {"K4", "K11"} and all(f.missing for f in report.findings)  # false alarms from keywords alone
    report = check_contract(no_words, llm=stub(late_payment_clause=5, liability_cap_clause=9))
    assert report.findings == ()
    wrong = check_contract(no_words, llm=stub(late_payment_clause=2, liability_cap_clause=1))  # the named clauses say nothing about it
    assert {f.risk for f in wrong.findings} == {"K4", "K11"}


def test_the_model_alone_reports_what_it_found_and_checks_the_same_way():
    text = with_clause(2, UNUSUAL)
    quote = {"risk": "K6", "clause": 2, "quote": UNUSUAL}
    alone = check_contract(text, llm=stub(findings=[quote]), rules=False)
    assert [(f.risk, f.source) for f in alone.findings] == [("K6", "language model")]
    both = check_contract(with_clause(2, "Prices may be changed by the Supplier from time to time without notice."),
                          llm=stub(findings=[{"risk": "K6", "clause": 2, "quote": "Prices may be changed by the Supplier from time to time without notice."}]))
    assert [(f.risk, f.source) for f in both.findings] == [("K6", "both")]  # the same finding twice is shown once


def test_if_the_model_cannot_be_used_the_keyword_checks_still_run_and_the_user_is_told():
    def broken(prompt, system):
        raise RuntimeError("daily limit reached")

    text = with_clause(8, "The goods are supplied as is, and the Supplier gives no warranty of any kind.")
    for rules in (True, False):
        report = check_contract(text, llm=broken, rules=rules)
        assert [f.risk for f in report.findings] == ["K10"] and not report.used_model
        assert any("RuntimeError" in n for n in report.notes)
    odd = check_contract(text, llm=lambda p, s: {"findings": "not a list", "payment": "x"})
    assert [f.risk for f in odd.findings] == ["K10"]


def test_the_prompt_gives_the_numbered_clauses_and_asks_for_quotes():
    prompt = contracts.llm_prompt(split_clauses(SAFE))
    assert "K12:" in prompt and "9. Limitation of Liability" in prompt and "exactly as it is written" in prompt
    assert "K7" not in prompt.split("CONTRACT")[0].split("RISKS")[1].split("Also answer")[0]  # payment limits are not left to the model


# ------------------------------------------------------------------ the made-up contracts and their answer keys

def test_generated_contracts_are_repeatable_and_the_key_matches_what_was_planted():
    a, key_a = gc.make_contract(5)
    b, key_b = gc.make_contract(5)
    assert a == b and key_a == key_b
    for seed in range(30):
        text, key = gc.make_contract(seed)
        assert 3 <= len(key["risks_planted"]) <= 6
        assert {p["risk"] for p in key["planted"]} == set(key["risks_planted"])
        clauses = split_clauses(text)
        assert [c.number for c in clauses if c.number] == [c["number"] for c in key["clauses"]]
        for p in key["planted"]:
            if p["missing"]:
                assert p["clause"] is None
            else:
                assert key["clauses"][p["clause"] - 1]["risk"] == p["risk"]


def test_a_clean_contract_has_no_planted_risks_and_the_keyword_checker_finds_nothing_in_it():
    for seed in range(20):
        text, key = gc.make_contract(1000 + seed, risks=())
        assert key["planted"] == [] and check_contract(text).findings == ()


def test_the_unseen_wordings_are_used_only_when_asked_for():
    seen, key_seen = gc.make_contract(21)
    assert not any(c["unseen"] for c in key_seen["clauses"])
    _, key_unseen = gc.make_contract(21, unseen_share=1.0)
    assert any(c["unseen"] for c in key_unseen["clauses"])
    assert set(gc.UNSEEN) == set(gc.SEEN) and all(set(v) == {"safe", "risky"} for v in gc.UNSEEN.values())


def test_ten_sample_contracts_in_the_wordings_the_checker_was_built_around_are_all_found_with_no_false_alarms():
    rows = eval_contracts.evaluate(range(300, 310), verbose=False)
    summary = eval_contracts.summarise(rows)
    assert summary["contracts"] == 10 and summary["planted_risks"] >= 30
    assert summary["recall"] == 1.0 and summary["false_alarms"] == 0 and summary["wrong_side_k7"] == 0 and summary["wrong_severity_k3"] == 0


def test_marking_counts_found_missed_and_false_alarms():
    text, key = gc.make_contract(4)
    report = check_contract(text)
    marked = eval_contracts.mark(report, key)
    assert len(marked["found"]) == len(key["planted"]) and marked["missed"] == [] and marked["false_alarms"] == []
    empty = eval_contracts.mark(contracts.Report((), ()), key)
    assert len(empty["missed"]) == len(key["planted"]) and empty["found"] == []
    extra = eval_contracts.mark(check_contract(text), {**key, "planted": key["planted"][1:]})
    assert len(extra["false_alarms"]) == 1  # a real finding that the key does not list counts against the checker


def test_the_review_checker_ignores_a_reply_that_is_not_a_dict_of_the_expected_shape():
    clauses = split_clauses(SAFE)
    review = check_llm_review({}, clauses, PB)
    assert review.findings == () and not review.late_payment and not review.liability_cap and review.rejected == 0
    review = check_llm_review({"findings": [None and {}], "payment": [1, 2], "renewal": "x"}, clauses, PB)
    assert review.findings == ()


def test_a_long_contract_is_sent_to_the_model_in_pieces_and_the_answers_are_put_together():
    long_text = "SUPPLY AGREEMENT\n\n" + "\n\n".join(
        f"{n}. Clause {n}\n" + ("The parties shall perform this clause with due care and in good faith. " * 20) for n in range(1, 31))
    long_text += "\n\n31. Price\nThe Supplier reserves the right to alter the rates in Schedule A whenever it considers it necessary.\n"
    clauses = split_clauses(long_text)
    groups = contracts.llm_chunks(clauses)
    assert len(groups) > 3 and [c.number for g in groups for c in g] == list(range(1, 32))  # every clause is in exactly one piece
    calls = []

    def ask(prompt, system):
        calls.append(prompt)
        found = "alter the rates" in prompt
        return {"findings": [{"risk": "K6", "clause": 31, "quote": "The Supplier reserves the right to alter the rates in Schedule A whenever it considers it necessary"}] if found else [],
                "late_payment_clause": 5 if "Clause 5" in prompt else None, "liability_cap_clause": None, "payment": None, "renewal": None}

    report = check_contract(long_text, llm=ask)
    assert len(calls) == len(groups) and [f.risk for f in report.findings if f.source != "rules" and not f.missing] == ["K6"]
    assert contracts.merge_reviews([]).findings == ()
