"""'Explain this deal': a short plain-language summary for the manager who must decide.

All figures come from code (tools.py and scoring.py). The LLM may only put them into words, and an explanation
that contains any number not found in the facts is thrown away in favour of the fixed template. Each side gets
its own explanation: the seller's version may show profit margin, the buyer's version may show the budget,
and neither ever sees the other's private figures.
"""
import re

import llm as llm_module
import tools
from rules import SellerPolicy, seller_policy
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
        rate = seller_policy().cost_of_capital_percent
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


# ------------------------------------------------------------------------------------ Kannada and Hindi (A6)
# The fixed explanation is written out in each language from the same facts, so it is always correct: every number comes from code and the
# words are fixed sentences. The LLM may translate the English explanation instead, but its answer is kept only if it uses the target script and
# no number that is not in the facts; otherwise the fixed text is used. Product and customer names stay as they are.
LANGUAGES = {"en": "English", "hi": "Hindi", "kn": "Kannada"}
SCRIPT = {"hi": (0x0900, 0x097F), "kn": (0x0C80, 0x0CFF)}
DIGITS = {**{chr(0x0966 + i): str(i) for i in range(10)}, **{chr(0x0CE6 + i): str(i) for i in range(10)}}  # Devanagari and Kannada digits
WORDS = {
    "hi": {
        "deal": "सौदा: {qty} x {product}। छूट {discount:g}%, अग्रिम {advance:g}%, भुगतान {days} दिन में, मुफ़्त सामान {free} का।",
        "customer": "ग्राहक: {name}, जोखिम स्तर {risk}।", "value": "छूट के बाद सौदे का मूल्य: {value}।",
        "margin": "मुनाफ़ा मार्जिन (छूट, मुफ़्त सामान और भुगतान के इंतज़ार की लागत के बाद): {margin:.1f}%।", "unpaid": "अग्रिम के बाद बकाया राशि: {unpaid}।",
        "vendor": "विक्रेता का जोखिम स्तर: {risk}।", "total": "कुल देय: {total}; स्वीकृत बजट {budget} ({within})।",
        "within": "बजट के भीतर", "over": "बजट से अधिक", "health": "स्थिति: {word}।",
        "words": {"green": "सुरक्षित", "yellow": "सीमा पर", "red": "जोखिम भरा"}, "risk": {"low": "कम", "medium": "मध्यम", "high": "अधिक"},
        "auto": "निर्णय की ज़रूरत नहीं। सौदा अपने आप स्वीकृत है।", "manager": "{approver} को स्वीकृत या अस्वीकृत करना होगा।",
        "blocked": "निर्णय की ज़रूरत नहीं। नियम टूटने के कारण सौदा रोका गया है।",
        "approver": {"Sales Manager": "सेल्स मैनेजर", "Finance Head": "फ़ाइनेंस हेड"},
    },
    "kn": {
        "deal": "ಒಪ್ಪಂದ: {qty} x {product}. ರಿಯಾಯಿತಿ {discount:g}%, ಮುಂಗಡ {advance:g}%, ಪಾವತಿ {days} ದಿನಗಳಲ್ಲಿ, ಉಚಿತ ಹೆಚ್ಚುವರಿ {free} ಮೌಲ್ಯದ್ದು.",
        "customer": "ಗ್ರಾಹಕ: {name}, ಅಪಾಯ ಮಟ್ಟ {risk}.", "value": "ರಿಯಾಯಿತಿಯ ನಂತರ ಒಪ್ಪಂದದ ಮೌಲ್ಯ: {value}.",
        "margin": "ಲಾಭದ ಮಾರ್ಜಿನ್ (ರಿಯಾಯಿತಿ, ಉಚಿತ ಹೆಚ್ಚುವರಿ ಮತ್ತು ಪಾವತಿಗಾಗಿ ಕಾಯುವ ವೆಚ್ಚದ ನಂತರ): {margin:.1f}%.", "unpaid": "ಮುಂಗಡದ ನಂತರ ಬಾಕಿ ಮೊತ್ತ: {unpaid}.",
        "vendor": "ಮಾರಾಟಗಾರರ ಅಪಾಯ ಮಟ್ಟ: {risk}.", "total": "ಒಟ್ಟು ಪಾವತಿ: {total}; ಅನುಮೋದಿತ ಬಜೆಟ್ {budget} ({within}).",
        "within": "ಬಜೆಟ್ ಒಳಗೆ", "over": "ಬಜೆಟ್ ಮೀರಿದೆ", "health": "ಸ್ಥಿತಿ: {word}.",
        "words": {"green": "ಸುರಕ್ಷಿತ", "yellow": "ಗಡಿರೇಖೆ", "red": "ಅಪಾಯಕಾರಿ"}, "risk": {"low": "ಕಡಿಮೆ", "medium": "ಮಧ್ಯಮ", "high": "ಹೆಚ್ಚು"},
        "auto": "ನಿರ್ಧಾರ ಬೇಕಿಲ್ಲ. ಒಪ್ಪಂದ ತಾನಾಗಿಯೇ ಅನುಮೋದನೆಯಾಗಿದೆ.", "manager": "{approver} ಅನುಮೋದಿಸಬೇಕು ಅಥವಾ ತಿರಸ್ಕರಿಸಬೇಕು.",
        "blocked": "ನಿರ್ಧಾರ ಬೇಕಿಲ್ಲ. ನಿಯಮ ಮುರಿಯುವುದರಿಂದ ಒಪ್ಪಂದ ತಡೆಹಿಡಿಯಲಾಗಿದೆ.",
        "approver": {"Sales Manager": "ಸೇಲ್ಸ್ ಮ್ಯಾನೇಜರ್", "Finance Head": "ಫೈನಾನ್ಸ್ ಹೆಡ್"},
    },
}


def template_in(lang: str, side: str, offer: Offer, s: Scenario, ap: Approval) -> str:
    """The fixed explanation in Hindi ('hi') or Kannada ('kn'); 'en' gives the English template. Numbers are the same as in the English facts."""
    if lang == "en":
        return template_explanation(side, offer, s, ap)
    w = WORDS[lang]
    lines = [w["deal"].format(qty=offer.qty, product=s.product_name, discount=offer.discount_percent, advance=offer.advance_percent,
                              days=offer.payment_days, free=_inr(offer.freebies_cost))]
    if side == "seller":
        rate = seller_policy().cost_of_capital_percent
        lines += [w["customer"].format(name=s.customer_name, risk=w["risk"][s.customer_risk]), w["value"].format(value=_inr(tools.revenue(offer))),
                  w["margin"].format(margin=tools.margin_percent(offer, s.unit_cost, rate)), w["unpaid"].format(unpaid=_inr(tools.credit_exposure(offer)))]
    else:
        total = tools.revenue(offer) + s.one_time_fees
        lines += [w["vendor"].format(risk=w["risk"][s.vendor_risk]),
                  w["total"].format(total=_inr(total), budget=_inr(s.budget), within=w["within"] if total <= s.budget else w["over"])]
    lines.append(w["health"].format(word=w["words"][ap.health.color]))
    if ap.status == "auto_approved":
        lines.append(w["auto"])
    elif ap.status == "needs_manager":
        lines.append(w["manager"].format(approver=w["approver"][ap.health.approver]))
    else:
        lines.append(w["blocked"])
    return "\n".join(lines)


def _plain_digits(text: str) -> str:
    return "".join(DIGITS.get(ch, ch) for ch in text)


def in_script(text: str, lang: str, share: float = 0.3) -> bool:
    """True if at least `share` of the letters are in the language's own script (so an English answer is not accepted as a translation)."""
    lo, hi = SCRIPT[lang]
    letters = [ch for ch in text if ch.isalpha()]
    return bool(letters) and sum(lo <= ord(ch) <= hi for ch in letters) / len(letters) >= share


def explain_in(lang: str, side: str, offer: Offer, s: Scenario, ap: Approval, llm=None, use_llm: bool = True) -> str:
    """The explanation in a language. With a model, it translates the English facts; its text is used only if it is in the right script and
    every number in it is one of the facts' numbers. Otherwise the fixed text is used, so the answer is always correct."""
    if lang not in LANGUAGES:
        raise ValueError(f"language must be one of {list(LANGUAGES)}")
    if lang == "en":
        return explain_deal(side, offer, s, ap, llm=llm) if use_llm else template_explanation(side, offer, s, ap)
    fixed = template_in(lang, side, offer, s, ap)
    if not use_llm:
        return fixed
    fact_lines = facts(side, offer, s, ap)
    prompt = (f"Write 3 or 4 short sentences in {LANGUAGES[lang]} (in {LANGUAGES[lang]} script) explaining this deal to a manager. Use ONLY the facts below. "
              "Do not use any number that is not in the facts. Keep product and customer names as they are.\n\nFACTS\n" + "\n".join(fact_lines))
    ask = llm or (lambda p, system: llm_module.ask(p, system=system, temperature=0.2))
    try:
        text = str(ask(prompt, f"You explain business deals in plain {LANGUAGES[lang]}, accurately and briefly.")).strip()
    except Exception:
        return fixed
    if not text or not in_script(text, lang) or not is_grounded(_plain_digits(text), fact_lines):
        return fixed
    return text
