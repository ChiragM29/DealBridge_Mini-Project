"""Step 10 on the web pages: the Vendor comparison page (B4) and the negotiation memory on the seller side (B8)."""
import pandas as pd

import llm
import memory
from rag import HashingEmbedder
from session import Engine, Store
from tests.fakes import StubIndex, reply
from tests.test_app import FakeModel, by_label, engine_for, goto, logged_in, low_risk_customer_id, page_text, web  # noqa: F401

VENDORS = pd.read_csv("data/vendors.csv")
BUDGET = "Your budget in rupees (private: no vendor ever sees it)"


class Recorder(FakeModel):
    """A FakeModel that also keeps every (system, prompt) it was asked."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.seen = []

    def __call__(self, prompt, system="", temperature=0.0, model=None):
        self.seen.append((system, prompt))
        return super().__call__(prompt, system, temperature, model)


def vendor_page(web, user="procure"):
    return goto(logged_in(web, user), "Vendor comparison")


def run_comparison(at):
    by_label(at.button, "Negotiate with these vendors").click()
    at.run()
    return at


def result_table(at):
    return next(d.value for d in at.dataframe if "Result" in d.value.columns)


# ------------------------------------------------------------------ who sees what

def test_only_the_buyer_side_has_the_vendor_comparison(web):
    options = lambda user: list(logged_in(web, user).sidebar.radio[0].options)
    assert "Vendor comparison" in options("procure") and "Vendor comparison" in options("finance")
    assert "Vendor comparison" not in options("sales") and "Vendor comparison" not in options("salesmgr")  # the page asks for a private budget


# ------------------------------------------------------------------ the comparison page

def test_the_page_lists_the_quotations_before_anything_is_negotiated(web):
    at = vendor_page(web)
    assert not at.exception and at.header[0].value == "Vendor comparison"
    table = at.dataframe[0].value
    assert len(table) == 3 and set(table["Vendor"]) <= set(VENDORS["name"]) and not any(table["Risk"].str.startswith("High"))  # the default picks skip high risk
    assert list(table.columns) == ["Vendor", "Risk", "List price (Rs)", "One-time fees (Rs)", "Total at list (Rs)", "Within budget at list"]
    assert (table["Total at list (Rs)"] == table["List price (Rs)"] * 20 + table["One-time fees (Rs)"]).all()  # 20 units: list value plus fees (B2)
    assert "Result" not in [s.value for s in at.subheader]


def test_one_vendor_is_not_a_comparison(web):
    at = vendor_page(web)
    by_label(at.multiselect, "Vendors to ask (two to four)").set_value([VENDORS["name"][1]])
    at.run()
    assert not at.exception and "Pick at least two vendors to compare." in [i.value for i in at.info]
    assert not any(b.label == "Negotiate with these vendors" for b in at.button)


def test_a_high_risk_vendor_is_shown_but_never_used(web, monkeypatch):
    monkeypatch.setattr(llm, "ask_json", Recorder([reply(discount=6, days=60)], [reply(discount=12, days=60)]))
    risky = VENDORS[VENDORS["risk_level"] == "high"]["name"].iloc[0]
    others = list(VENDORS[VENDORS["risk_level"] == "low"]["name"][:2])
    at = vendor_page(web)
    by_label(at.multiselect, "Vendors to ask (two to four)").set_value(others + [risky])
    at.run()
    assert any(r.startswith("High (not allowed") for r in at.dataframe[0].value["Risk"])
    run_comparison(at)
    assert not at.exception, at.exception
    table = result_table(at)
    assert table.loc[table["Vendor"] == risky, "Result"].iloc[0] == "not used: high-risk vendor (B5)"
    assert not any(risky in e.label for e in at.expander)  # no talks were held with it


def test_negotiating_shows_the_result_the_choice_and_the_rule_check(web, monkeypatch):
    seller = [reply(discount=6, advance=0, days=60), reply(discount=10, advance=0, days=60)]
    buyer = [reply(discount=12, advance=0, days=60), reply(action="accept")]
    monkeypatch.setattr(llm, "ask_json", FakeModel(seller, buyer))
    at = vendor_page(web)
    by_label(at.number_input, BUDGET).set_value(2_000_000)
    run_comparison(at)
    assert not at.exception, at.exception
    assert "Result" in [s.value for s in at.subheader] and "Rule check: none of the" in page_text(at)
    table = result_table(at)
    assert len(table) == 3 and set(table["Result"]) <= {"agreed", "no agreement (talks stalled)", "no agreement (a side walked away)", "no agreement (rounds ran out)"}
    agreed = table[table["Result"] == "agreed"]
    if len(agreed):  # the first row is the chosen vendor, and it is the cheapest of those that agreed
        cost = lambda text: int(text.replace(",", ""))
        assert table.iloc[0]["Chosen"] == "Yes" and cost(table.iloc[0]["Total cost (Rs)"]) == min(cost(c) for c in agreed["Total cost (Rs)"])
        assert (table[table["Result"] != "agreed"]["Total cost (Rs)"] == "-").all()
        assert any(s.value.startswith("Choose ") for s in at.success)
    else:
        assert any("No vendor could be agreed" in w.value for w in at.warning)
    assert len([e for e in at.expander if e.label.startswith("Talks with")]) == 3


def test_the_budget_never_reaches_a_vendors_prompt(web, monkeypatch):
    fake = Recorder([reply(discount=6, days=60)], [reply(discount=12, days=60)])
    monkeypatch.setattr(llm, "ask_json", fake)
    at = vendor_page(web)
    by_label(at.number_input, BUDGET).set_value(1_234_000)
    run_comparison(at)
    assert not at.exception, at.exception
    seller_prompts = [p for s, p in fake.seen if "Seller AI" in s]
    buyer_prompts = [p for s, p in fake.seen if "Buyer AI" in s]
    assert seller_prompts and buyer_prompts
    assert not any("1,234,000" in p or "12,34,000" in p or "1234000" in p for p in seller_prompts)  # the vendors' side never sees it
    assert all("1,234,000" in p for p in buyer_prompts)  # the buyer's own side does (it is the buyer's own secret)


def test_the_memory_of_a_vendor_is_shown_to_the_buyer_side(web):
    at = vendor_page(web)
    text = " ".join(m.value for m in at.markdown) + " ".join(t.value for t in at.text)
    assert "WHAT WE REMEMBER ABOUT THIS VENDOR" in text and "never quote it back" in text


# ------------------------------------------------------------------ memory on the seller side

def test_the_seller_desk_has_the_memory_card_and_the_buyer_side_never_sees_it(web):
    db_path, _ = web
    engine_for(db_path).new_deal(customer_id=low_risk_customer_id(db_path), product_id=1, qty=10, budget=540000)
    at = logged_in(web, "sales")
    assert not at.exception
    assert "What we remember about this customer (negotiation memory)" in [e.label for e in at.expander]
    assert any(c.value.startswith("Simulated history") for c in at.caption)
    assert "Earlier negotiations" in [m.label for m in at.metric] and "Ended in a deal" in [m.label for m in at.metric]
    assert any("Most similar earlier negotiations" in m.value for m in at.markdown)
    buyer = logged_in(web, "procure")
    assert not any("customer (negotiation memory)" in e.label for e in buyer.expander)


def test_the_seller_ai_is_briefed_from_the_memory_but_the_buyer_ai_is_not(web, monkeypatch):
    db_path, _ = web
    fake = Recorder()
    monkeypatch.setattr(llm, "ask_json", fake)
    mem = memory.NegotiationMemory(memory.load_history("data"), HashingEmbedder())
    eng = Engine(Store(db_path), StubIndex(), StubIndex(), seller_llm=llm.json_caller(), buyer_llm=llm.json_caller(), use_llm_explanations=False, memory=mem)
    deal = eng.new_deal(low_risk_customer_id(db_path), 1, 10, 540000)
    for _ in range(4):
        eng.advance_ai(deal)
    seller_prompts = [p for s, p in fake.seen if "Seller AI" in s]
    buyer_prompts = [p for s, p in fake.seen if "Buyer AI" in s]
    assert seller_prompts and buyer_prompts
    assert all("WHAT WE REMEMBER ABOUT THIS CUSTOMER" in p for p in seller_prompts)
    assert not any("WHAT WE REMEMBER" in p for p in buyer_prompts)


def test_rule_only_agents_negotiate_without_any_call_to_a_language_model(web, monkeypatch):
    fake = Recorder([reply(discount=6, days=60)], [reply(discount=12, days=60)])
    monkeypatch.setattr(llm, "ask_json", fake)
    at = vendor_page(web)
    by_label(at.number_input, BUDGET).set_value(1_200_000)
    by_label(at.checkbox, "Rule-only agents: no language model (instant and free; they follow the rules but do not argue)").set_value(True)
    at.run()
    run_comparison(at)
    assert not at.exception, at.exception
    assert fake.seen == []  # no model was asked
    assert any("No language model was used" in c.value for c in at.caption)
    table = result_table(at)
    assert len(table) == 3 and "Rule check: none of the" in page_text(at)
