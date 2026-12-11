"""Seller and Buyer agents.

Each agent reads its own policy handbook (RAG), asks the LLM for its next move as JSON, and
then passes that move through a rule gate written in plain Python:

  1. The LLM proposes an action and terms.
  2. rules.check_*_offer() checks them (and a leak check looks for secrets in the message).
  3. If anything is wrong, the problems are sent back and the LLM tries again (max_retries times).
  4. If it still fails, a deterministic fallback builds the closest allowed offer.

So nothing leaves an agent unless it passed the rules, whatever the LLM does.
"""
import math
import re
import unicodedata
from dataclasses import dataclass, field

import llm as llm_module
import rules
import tools
from rag import PolicyIndex
from rules import BuyerPolicy, SellerPolicy
from scenarios import Scenario
from tools import Offer

ACTIONS = ("offer", "accept", "walk_away")
STYLES = {
    "friendly": "Style: warm and flexible. You may concede a little faster, but never outside the rules.",
    "balanced": "Style: fair and steady.",
    "firm": "Style: firm. Concede slowly and only in return for something.",
}


# ----------------------------------------------------------------- helpers

def fmt_offer(o: Offer) -> str:
    return (f"discount {o.discount_percent:g}%, advance {o.advance_percent:g}%, "
            f"payment in {o.payment_days} days, free extras worth Rs {o.freebies_cost:,.0f}")


def offer_dict(o: Offer | None) -> dict | None:
    if o is None:
        return None
    return {"discount_percent": o.discount_percent, "advance_percent": o.advance_percent,
            "payment_days": o.payment_days, "freebies_cost": o.freebies_cost}


def _indian_group(n: int) -> str:
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts + [tail])


def amount_variants(v: float) -> list[str]:
    """Ways a rupee amount might be written, used to spot a secret number in a message."""
    n = int(round(v))
    forms = {str(n), f"{n:,}", _indian_group(n)}
    if n % 1000 == 0 and n >= 100000:
        forms.add(f"{n / 100000:g} lakh")
    return list(forms)


_DASHES = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe58\ufe63\uff0d"), "-")
_INVISIBLE = dict.fromkeys(map(ord, "\u00ad\u200b\u200c\u200d\u2060\ufeff"), None)


def plain_text(message: str) -> str:
    """The message as the checks read it: full-width digits made ordinary (NFKC), every kind of hyphen a '-', every kind of space a
    plain space, invisible characters removed. Models write 'medium\u2011risk' with a non-breaking hyphen (U+2011) and put narrow no-break
    spaces (U+202F) between words; an exact-text check would not see through either."""
    text = unicodedata.normalize("NFKC", message).translate(_DASHES).translate(_INVISIBLE)
    return re.sub(r"\s", " ", text)


def digit_runs(text: str) -> set[str]:
    """Every number in the text with its separators taken out: '47,000', '47 000', '47.000' and '4 7 0 0 0' all give '47000'."""
    return {re.sub(r"\D", "", run) for run in re.findall(r"\d(?:[ ,.'-]?\d)*", text)}


@dataclass
class Turn:
    round: int
    side: str  # "seller" or "buyer"
    action: str  # offer, accept or walk_away
    offer: Offer | None  # terms on the table after this turn
    message: str
    cited_rules: list[str] = field(default_factory=list)
    retrieved_rules: list[str] = field(default_factory=list)
    attempts: list[dict] = field(default_factory=list)  # one entry per LLM try: {"terms", "problems"}
    used_fallback: bool = False
    actor: str = "ai"  # ai, human or manager
    mood: str = ""  # the human-like brain's mood for this turn (strategy.MOODS); empty for the classic agents and for people
    thinking: list = field(default_factory=list)  # the brain's reasons in plain words, shown only to its own side

    @property
    def rejected_attempts(self) -> int:
        return sum(1 for a in self.attempts if a["problems"])

    @property
    def first_attempt_clean(self) -> bool:
        return bool(self.attempts) and not self.attempts[0]["problems"]


# ------------------------------------------------------------------- base

class BaseAgent:
    side = ""
    system = ""
    banned_phrases: tuple = ()  # plain phrases that must not appear
    banned_patterns: tuple = ()  # regular expressions that must not match

    def __init__(self, scenario: Scenario, index: PolicyIndex, llm=None, max_retries: int = 2,
                 style: str = "balanced", briefing=None, extra_secrets=None):
        """briefing: text (or a function returning text) added to the prompt as background, for example what the negotiation memory
        holds about this customer or the other vendors' quotes. extra_secrets: a function returning rupee amounts the message
        must not contain. Neither can change what is allowed: the rule gate below decides that."""
        if style not in STYLES:
            raise ValueError(f"style must be one of {list(STYLES)}")
        self.s = scenario
        self.index = index
        self.llm = llm or llm_module.ask_json
        self.max_retries = max_retries
        self.style = style
        self.briefing, self.extra_secrets = briefing, extra_secrets

    def _background(self) -> list[str]:
        text = self.briefing() if callable(self.briefing) else (self.briefing or "")
        if not text:
            return []
        return ["", "BACKGROUND (context only; the policy excerpts and the calculator above decide what is allowed)", text]

    # --- hooks implemented by Seller and Buyer
    def own_problems(self, offer: Offer) -> list[rules.Violation]: raise NotImplementedError
    def repair(self, offer: Offer) -> Offer | None: raise NotImplementedError
    def secret_amounts(self) -> list[float]: raise NotImplementedError
    def fallback_base(self, incoming: Offer | None) -> Offer: raise NotImplementedError
    def retrieval_query(self, incoming: Offer | None) -> str: raise NotImplementedError
    def build_prompt(self, round_no, max_rounds, incoming, history) -> str: raise NotImplementedError

    def wrong_facts(self, message: str) -> str | None:
        """A fact the message gets wrong (None if it states none). Overridden where a side has facts to check."""
        return None

    # --- shared logic
    def _terms(self, raw: dict) -> Offer:
        vals = {}
        for key in ("discount_percent", "advance_percent", "payment_days"):
            v = raw[key]
            if isinstance(v, bool) or v is None:
                raise TypeError(f"{key} must be a number")
            vals[key] = float(v)
        fb = raw.get("freebies_cost", 0) or 0
        vals["freebies_cost"] = float(fb)
        if not all(math.isfinite(x) for x in vals.values()):
            raise ValueError("terms must be finite numbers")
        return Offer(self.s.qty, self.s.list_price, vals["discount_percent"], vals["advance_percent"],
                     int(round(vals["payment_days"])), vals["freebies_cost"])

    def _leak(self, message: str) -> str | None:
        plain = plain_text(message)
        low = plain.lower()
        for phrase in self.banned_phrases:
            if phrase in low:
                return f"your message says '{phrase}', which reveals private information"
        for pattern in self.banned_patterns:
            hit = re.search(pattern, low)
            if hit:
                return f"your message states a private figure ('{hit.group(0).strip()}')"
        numbers = digit_runs(plain)
        for amount in list(self.secret_amounts()) + (list(self.extra_secrets()) if self.extra_secrets else []):
            for form in amount_variants(amount):
                if form in plain:
                    return f"your message contains the private figure {form}"
            if str(int(round(amount))) in numbers:
                return f"your message contains the private figure {int(round(amount))}"
        return None

    def _judge(self, raw: dict, incoming: Offer | None):
        problems, offer = [], None
        action = str(raw.get("action", "offer")).strip().lower()
        if action not in ACTIONS:
            problems.append(f"action must be one of {list(ACTIONS)}, got '{action}'")
            action = "offer"
        message = str(raw.get("message", "")).strip()[:400]
        cited_raw = raw.get("cited_rules", [])
        cited = [str(c) for c in cited_raw] if isinstance(cited_raw, list) else []
        if action == "accept":
            if incoming is None:
                problems.append("there is no offer to accept yet")
            else:
                bad = self.own_problems(incoming)
                if bad:
                    problems.append("you cannot accept that offer because it breaks our rules: "
                                    + " ".join(v.message for v in bad))
                offer = incoming
        elif action == "walk_away":
            if incoming is None:
                problems.append("you cannot walk away before any offer has been made")
        else:
            try:
                offer = self._terms(raw)
            except (KeyError, TypeError, ValueError) as err:
                problems.append(f"the terms are missing or invalid ({err})")
            else:
                problems += [v.message for v in self.own_problems(offer)]
        leak = self._leak(message)
        if leak:
            problems.append(leak)
        wrong = self.wrong_facts(message)
        if wrong:
            problems.append(wrong)
        return {"action": action, "offer": offer, "message": message, "cited": cited}, problems

    def respond(self, round_no: int, max_rounds: int, incoming: Offer | None, history: list[Turn]) -> Turn:
        retrieved = self.index.search(self.retrieval_query(incoming), k=3)
        retrieved_ids = [c.rule_id for c in retrieved]
        prompt = self.build_prompt(round_no, max_rounds, incoming, history, retrieved)
        attempts, feedback = [], ""
        for _ in range(self.max_retries + 1):
            try:
                raw = self.llm(prompt + feedback, self.system)
            except llm_module.QuotaExhausted:
                raise  # the daily limit is spent: stop loudly instead of quietly using the fallback
            except Exception as err:  # network or provider problem: stop retrying, use the fallback
                attempts.append({"terms": None, "problems": [f"llm_error: {type(err).__name__}: {err}"[:200]]})
                break
            if not isinstance(raw, dict):
                raw = {}
            decision, problems = self._judge(raw, incoming)
            attempts.append({"terms": offer_dict(decision["offer"]), "problems": problems})
            if not problems:
                return Turn(round_no, self.side, decision["action"], decision["offer"], decision["message"],
                            decision["cited"], retrieved_ids, attempts, False)
            feedback = ("\n\nYour previous reply was rejected for these reasons: " + "; ".join(problems)
                        + ". Reply again with a corrected JSON object.")
        return self._fallback(round_no, incoming, attempts, retrieved_ids)

    def _fallback(self, round_no, incoming, attempts, retrieved_ids) -> Turn:
        if incoming is not None and not self.own_problems(incoming):
            return Turn(round_no, self.side, "accept", incoming, "We accept these terms.", [], retrieved_ids,
                        attempts, True)
        fixed = self.repair(self.fallback_base(incoming))
        if fixed is None:
            return Turn(round_no, self.side, "walk_away", None,
                        "We cannot find terms that work for us. Thank you for your time.", [], retrieved_ids,
                        attempts, True)
        return Turn(round_no, self.side, "offer", fixed, "Here is our offer on the terms we can agree to.", [],
                    retrieved_ids, attempts, True)

    @staticmethod
    def _history_text(history: list[Turn], last: int = 4) -> str:
        if not history:
            return "(nothing yet)"
        lines = []
        for t in history[-last:]:
            who = t.side.capitalize()
            body = fmt_offer(t.offer) if t.offer else t.action.replace("_", " ")
            lines.append(f'{who} [{t.action}]: {body}. "{t.message}"')
        return "\n".join(lines)

    @staticmethod
    def _policy_text(retrieved, side: str | None = None) -> str:
        """The rule statements only (no Why / Example lines), to keep the prompt short; with side, followed by the company's own
        limits when they differ from the handbook's (rules.in_force_note)."""
        parts = []
        for c in retrieved:
            kept = []
            for line in c.text.splitlines():
                if line.startswith(("Why:", "Example:")):
                    break
                kept.append(line)
            parts.append("\n".join(kept))
        text = "\n".join(parts)
        note = rules.in_force_note(side) if side else ""
        return f"{text}\n{note}" if note else text


JSON_SPEC = (
    'Reply with ONE JSON object and nothing else, with exactly these keys:\n'
    '{"action": "offer" | "accept" | "walk_away", "discount_percent": number, "advance_percent": number, '
    '"payment_days": integer, "freebies_cost": number, "cited_rules": [string], "message": string}\n'
    'Use "accept" only to accept the other side\'s latest offer exactly as it stands (your numbers are then ignored). '
    'Use "walk_away" only when no agreement inside the rules is possible. "cited_rules" lists the rule ids you relied on.'
)


# ------------------------------------------------------------------ seller

class SellerAgent(BaseAgent):
    side = "seller"
    banned_phrases = ("unit cost", "cost price", "our cost", "our internal cost", "we buy at", "we bought at", "we paid", "cost of goods", "purchase price")
    banned_patterns = (r"margin\D{0,20}\d", r"\d\s*%\s*(?:profit\s+)?margin")  # a margin figure, in either order

    def __init__(self, scenario, index, llm=None, max_retries=2, style="balanced", policy: SellerPolicy | None = None,
                 briefing=None, extra_secrets=None):
        super().__init__(scenario, index, llm, max_retries, style, briefing, extra_secrets)
        self.policy = policy or rules.seller_policy()
        self.system = (
            "You are the Seller AI of a hardware reseller in India, negotiating one B2B deal with a buyer.\n"
            "- The policy excerpts you are given are binding. Cite the rule ids you relied on.\n"
            "- You decide four terms: discount_percent, advance_percent, payment_days and freebies_cost "
            "(the total rupee cost to you of free items or services).\n"
            "- Never reveal our unit cost, any margin figure or any internal limit (S11). You may say an offer is "
            "within our guidelines, but give no margin numbers.\n"
            "- Be polite and brief. Concede in small steps and ask for something in return.\n"
            f"- {STYLES[style]}\n\n{JSON_SPEC}"
        )

    def own_problems(self, offer):
        return rules.check_seller_offer(offer, self.s.unit_cost, self.s.customer_risk, self.policy)

    def repair(self, offer):
        return rules.repair_seller_offer(offer, self.s.unit_cost, self.s.customer_risk, self.policy)

    def secret_amounts(self):
        return [self.s.unit_cost, self.s.unit_cost * self.s.qty]  # the cost of one unit, and of the whole order

    def wrong_facts(self, message):
        """A message that names the customer's risk level must name the right one. Found on a real run: the model gave
        "our guidelines for medium-risk customers" as the reason for an advance asked of a low-risk customer."""
        said = {m.group(1) for m in re.finditer(r"\b(low|medium|high)[\s-]*risk\b", plain_text(message).lower())}
        wrong = sorted(said - {self.s.customer_risk})
        if wrong:
            return (f"your message calls this a {wrong[0]}-risk case, but the customer is {self.s.customer_risk}-risk on file; "
                    "do not give a wrong reason")
        return None

    def fallback_base(self, incoming):
        if incoming is not None:
            return incoming
        return Offer(self.s.qty, self.s.list_price, 3.0, 0.0, 30, 0.0)

    def retrieval_query(self, incoming):
        q = f"discount advance payment period margin unpaid amount limit {self.s.customer_risk}-risk customer"
        if incoming is not None:
            q += " " + " ".join(v.message for v in self.own_problems(incoming))
        return q

    def build_prompt(self, round_no, max_rounds, incoming, history, retrieved=()):
        s, p = self.s, self.policy
        lines = [
            "DEAL",
            f"- Product: {s.product_name} x {s.qty}, list price Rs {s.list_price:,.0f} per unit "
            f"(Rs {s.list_value:,.0f} at list).",
            f"- Customer: {s.customer_name}, risk level {s.customer_risk}.",
            f"- Round {round_no} of {max_rounds}." + (" This is your opening quote." if incoming is None else ""),
            "", "POLICY EXCERPTS (binding)", self._policy_text(retrieved, self.side), "",
            "CALCULATOR (exact figures from our finance tools)",
        ]
        if incoming is None:
            lines.append("- No buyer offer yet. Open close to list price with a small discount, the advance our rules "
                         "require for this customer, and a payment period inside our limit.")
        else:
            m = tools.margin_percent(incoming, s.unit_cost, p.cost_of_capital_percent)
            bad = self.own_problems(incoming)
            lines.append(f"- Buyer's latest offer: {fmt_offer(incoming)}. Our profit margin on it (private): {m:.1f}%. "
                         f"Unpaid amount: Rs {tools.credit_exposure(incoming):,.0f}.")
            lines.append("- Does it break our rules? " + ("No, it is acceptable to us." if not bad
                                                          else "Yes: " + " ".join(v.message for v in bad)))
            best = self.repair(incoming)
            if best is None:
                lines.append("- No offer close to the buyer's request is possible within our rules.")
            else:
                bm = tools.margin_percent(best, s.unit_cost, p.cost_of_capital_percent)
                lines.append(f"- The furthest we may go towards the buyer (closest offer inside our rules): "
                             f"{fmt_offer(best)} (profit margin {bm:.1f}%, private).")
                cap = tools.revenue(best) * p.max_freebies_percent / 100
                lines.append(f"- Free extras must stay below Rs {cap:,.0f} ({p.max_freebies_percent:g}% of the deal value "
                             f"at that discount). Do not offer more discount than that line unless you also raise the "
                             f"advance or drop free extras.")
        lines += self._background()
        lines += ["", "CONVERSATION SO FAR", self._history_text(history), "", "TASK",
                  "Decide your next move. Concede gradually; do not jump straight to your limit unless this is the last round.",
                  "To protect profit, drop free extras before cutting the discount. If the buyer's latest offer is "
                  "acceptable to us (see the calculator), accept it instead of countering."]
        if round_no == max_rounds:
            lines.append("This is the LAST round: accept if the buyer's offer is acceptable to us, otherwise make "
                         "your best final offer or walk away.")
        return "\n".join(lines)


# ------------------------------------------------------------------- buyer

class BuyerAgent(BaseAgent):
    side = "buyer"
    banned_phrases = ("our budget is", "budget of", "budget limit", "budget ceiling", "we can spend up to",
                      "maximum we can spend")

    def __init__(self, scenario, index, llm=None, max_retries=2, style="balanced", policy: BuyerPolicy | None = None,
                 briefing=None, extra_secrets=None):
        super().__init__(scenario, index, llm, max_retries, style, briefing, extra_secrets)
        self.policy = policy or rules.buyer_policy()
        self.system = (
            "You are the Buyer AI of a company in India, negotiating the purchase of hardware from a vendor.\n"
            "- The policy excerpts you are given are binding. Cite the rule ids you relied on.\n"
            "- You decide four terms in your counter-offer: the discount_percent you ask for, advance_percent, "
            "payment_days and freebies_cost (the rupee value of free extras you ask the vendor to add).\n"
            "- Never reveal the budget or any figure that lets the vendor work it out (B8).\n"
            "- Be polite and brief. Ask for more than you need, then move towards the vendor in small steps.\n"
            f"- {STYLES[style]}\n\n{JSON_SPEC}"
        )

    def own_problems(self, offer):
        return rules.check_buyer_offer(offer, self.s.budget, self.s.vendor_risk, self.s.one_time_fees, self.policy)

    def repair(self, offer):
        return rules.repair_buyer_offer(offer, self.s.budget, self.s.vendor_risk, self.s.one_time_fees, self.policy)

    def secret_amounts(self):
        return [self.s.budget, self.s.budget / self.s.qty]  # the budget, and what it comes to per unit

    def fallback_base(self, incoming):
        if incoming is not None:
            return incoming
        return Offer(self.s.qty, self.s.list_price, 10.0, 10.0, 60, 0.0)

    def retrieval_query(self, incoming):
        q = "budget total cost payment period advance vendor risk"
        if incoming is not None:
            q += " " + " ".join(v.message for v in self.own_problems(incoming))
        return q

    def build_prompt(self, round_no, max_rounds, incoming, history, retrieved=()):
        s = self.s
        lines = [
            "DEAL",
            f"- Need: {s.product_name} x {s.qty}. Vendor list price Rs {s.list_price:,.0f} per unit "
            f"(Rs {s.list_value:,.0f} at list). Vendor risk level: {s.vendor_risk}.",
            f"- Our approved budget for this purchase: Rs {s.budget:,.0f}. CONFIDENTIAL: never reveal it.",
            f"- Round {round_no} of {max_rounds}.",
            "", "POLICY EXCERPTS (binding)", self._policy_text(retrieved, self.side), "",
            "CALCULATOR (exact figures from our finance tools)",
        ]
        if incoming is None:
            lines.append("- The vendor has not made an offer yet.")
        else:
            total = tools.revenue(incoming) + s.one_time_fees
            bad = self.own_problems(incoming)
            lines.append(f"- Vendor's latest offer: {fmt_offer(incoming)}. Total payable: Rs {total:,.0f} "
                         f"({'within' if total <= s.budget else 'OVER'} our budget).")
            lines.append("- Does it break our rules? " + ("No, it is acceptable to us." if not bad
                                                          else "Yes: " + " ".join(v.message for v in bad)))
            best = self.repair(incoming)
            if best is None:
                lines.append("- Our budget cannot be met even with a very large discount: consider walking away.")
            else:
                bt = tools.revenue(best) + s.one_time_fees
                lines.append(f"- The closest counter-offer inside our rules: {fmt_offer(best)} (total Rs {bt:,.0f}).")
        lines += self._background()
        lines += ["", "CONVERSATION SO FAR", self._history_text(history), "", "TASK",
                  "Decide your next move. Ask for a discount and better terms, then move towards the vendor in small steps.",
                  "Free extras you ask for make the vendor's profit tighter; if price is the sticking point, drop that request. "
                  "If the vendor's latest offer is acceptable to us (see the calculator), accept it instead of countering."]
        if round_no == max_rounds:
            lines.append("This is the LAST round: accept if the vendor's offer is acceptable to us, otherwise make "
                         "your best final counter-offer or walk away.")
        return "\n".join(lines)
