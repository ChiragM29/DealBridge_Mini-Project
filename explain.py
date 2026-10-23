"""'Explain this deal': a short plain-language summary for the manager who must decide.

All figures come from code (tools.py and scoring.py). The LLM may only put them into words, and an explanation
that contains any number not found in the facts is thrown away in favour of the fixed template. Each side gets
its own explanation: the seller's version may show profit margin, the buyer's version may show the budget,
and neither ever sees the other's private figures.
"""
import re

import llm as llm_module
import tools
from rules import SellerPolicy
from scenarios import Scenario
from scoring import Approval
from tools import Offer

COLOR_WORD = {"green": "safe", "yellow": "borderline", "red": "risky"}
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _inr(x: float) -> str:
    return f"Rs {x:,.0f}"


def facts(side: str, offer: Offer, s: Scenario, ap: Approval) -> list[str]:
    """The facts a manager needs, one per line. Numbers here are the only ones an explanation may use."""
    terms = (f"Deal: {offer.qty} x {s.product_name}. Discount {offer.discount_percent:g}%, "
             f"advance {offer.advance_percent:g}%, payment in {offer.payment_days} days, "
             f"free extras worth {_inr(offer.freebies_cost)}.")
    if side == "seller":
        rate = SellerPolicy().cost_of_capital_percent
        lines = [
            terms, f"Customer: {s.customer_name}, risk level {s.customer_risk}.",
            f"Deal value after discount: {_inr(tools.revenue(offer))}.",
            f"Profit margin after discount, free extras and the cost of waiting for payment: "
            f"{tools.margin_percent(offer, s.unit_cost, rate):.1f}%.",
            f"Amount still unpaid after the advance: {_inr(tools.credit_exposure(offer))}.",
        ]
    else:
        total = tools.revenue(offer) + s.one_time_fees
        lines = [
            terms, f"Vendor risk level: {s.vendor_risk}.",
            f"Total payable: {_inr(total)}; approved budget {_inr(s.budget)} "
            f"({'within' if total <= s.budget else 'OVER'} the budget).",
        ]
    lines.append(f"Health: {ap.health.color} ({COLOR_WORD[ap.health.color]}). " + " ".join(ap.health.reasons))
    if ap.status == "auto_approved":
        lines.append("Decision needed: none. The deal is approved automatically.")
    elif ap.status == "needs_manager":
        lines.append(f"Decision needed: the {ap.health.approver} must approve or reject.")
    else:
        extra = f" A safer offer: {_describe(ap.suggestion)}." if ap.suggestion else ""
        lines.append("Decision needed: none. The deal is blocked because it breaks the rules." + extra)
    return lines


def _describe(o: Offer) -> str:
    return (f"discount {o.discount_percent:g}%, advance {o.advance_percent:g}%, payment in {o.payment_days} days, "
            f"free extras worth {_inr(o.freebies_cost)}")


def template_explanation(side: str, offer: Offer, s: Scenario, ap: Approval) -> str:
    """The fixed, always-correct explanation."""
    return "\n".join(facts(side, offer, s, ap))


def _numbers(text: str) -> set[float]:
    out = set()
    for token in NUMBER.findall(text):
        try:
            out.add(round(float(token.replace(",", "").rstrip(".")), 2))
        except ValueError:
            pass
    return out


def is_grounded(text: str, fact_lines: list[str]) -> bool:
    """True if every number in the text also appears in the facts (small counting words like 1 to 3 are allowed)."""
    allowed = _numbers(" ".join(fact_lines)) | {1.0, 2.0, 3.0}
    return _numbers(text) <= allowed


def explain_deal(side: str, offer: Offer, s: Scenario, ap: Approval, llm=None) -> str:
    """A 3 to 4 sentence explanation. Uses the LLM if one is available and falls back to the template."""
    fact_lines = facts(side, offer, s, ap)
    manager = "Sales Manager" if side == "seller" else "Finance Head"
    prompt = (
        f"Write 3 or 4 short sentences for the {manager} about this deal: what it is, whether it is safe, and what "
        f"they must decide. Use ONLY the facts below. Do not use any number that is not in the facts.\n\nFACTS\n"
        + "\n".join(fact_lines)
    )
    ask = llm or (lambda p, system: llm_module.ask(p, system=system, temperature=0.2))
    try:
        text = str(ask(prompt, "You explain business deals in plain English, accurately and briefly.")).strip()
    except Exception:
        return template_explanation(side, offer, s, ap)
    if not text or not is_grounded(text, fact_lines):
        return template_explanation(side, offer, s, ap)
    return text
