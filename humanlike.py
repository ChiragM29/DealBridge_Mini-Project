"""Human-like negotiators: the brain in strategy.py decides the move, and the language model says it in its own words.

Each turn the brain works out what a careful person would do: how much to give, what to ask for in return, how it feels, whether
to accept, and whether one or two more rounds are worth it. It gives the language model three packages worth about the same to us.
The model picks the one that best answers what the other side just said, and writes the message as a named negotiator (Meera for
the seller, Rohan for the buyer), in the brain's mood and with no fixed format.

The model never sets a number: only the package it picks is used, every package passes our rules, and the rule gate
(BaseAgent._judge) still checks the move and the message: no secret figure, no wrong risk level, and the numbers in the message must
match the package. If the model fails, the brain's own move is sent with a plain message in its mood.
"""
import re

import llm as llm_module
import strategy
from agents import BuyerAgent, SellerAgent, Turn, offer_dict, plain_text

PERSONAS = {"seller": ("Meera", "the sales lead of a hardware reseller in Bengaluru"),
            "buyer": ("Rohan", "the procurement manager of the buying company")}
SPEECH_TEMPERATURE = 0.7  # varied wording; the numbers never come from the model
REPEAT_WORDS = 6  # a message may not reuse this many words in a row from the same negotiator's earlier messages
ANGLES = ("open with a short reaction to their last point", "ask them one direct question", "give one concrete reason (order size, cash flow, "
          "a long relationship, timing)", "keep it to one or two short, direct sentences", "acknowledge their position, then hold yours",
          "put it as an if-then: what you give and what you want back")
STOCK_PHRASES = ("meet you halfway", "aligns with", "let me know if that works", "does that work for you", "looking forward to")
STYLE_WORDS = {"friendly": "warm and flexible", "balanced": "fair and steady",
               "firm": "firm: you give slowly, and only for something in return"}
HUMAN_JSON = ('Reply with ONE JSON object and nothing else: {"choice": "A" | "B" | "C", "message": string, "cited_rules": [string]}. '
              'When you are told to accept or to walk away, "choice" is ignored.')
_PCT = r"(\d+(?:\.\d+)?)\s*(?:%|per\s*cent|percent)"


def system_prompt(side: str, style: str = "balanced") -> str:
    name, role = PERSONAS[side]
    other = "buyer" if side == "seller" else "vendor"
    secrets = ("our cost, our margins or any internal limit, or how much room we have left" if side == "seller"
               else "our budget, whether an offer fits it, or how much room we have left")
    return (f"You are {name}, {role}, negotiating one B2B deal with a {other} on a business chat. You are an AI assistant acting "
            "for the company, and you write like an experienced human negotiator.\n"
            "How you write:\n"
            "- Like a real person on chat: natural and varied, usually 1 to 3 short sentences. No lists, no headings, no fixed format.\n"
            "- React to what they just said: thank them, push back, ask a question, or show impatience, worry or relief, as your mood says.\n"
            "- Say what changes in your offer; you need not repeat terms that stay the same (the offer card shows them all).\n"
            "- Never reuse a phrase from your earlier messages, and avoid stock phrases such as "
            + ", ".join(f"'{p}'" for p in STOCK_PHRASES) + ".\n"
            "- When you name a discount, an advance or a payment period, use exactly the numbers of the package you pick.\n"
            "What you never do:\n"
            f"- reveal {secrets}; state a number you were not given; mention a risk level other than the one on file;\n"
            "- invent facts you were not given: stock, other customers, deadlines, prices from elsewhere, approvals or colleagues.\n"
            f"- Style: {STYLE_WORDS.get(style, STYLE_WORDS['balanced'])}.\n\n{HUMAN_JSON}")


def repeated_phrase(message: str, earlier: list[str], n: int = REPEAT_WORDS) -> str | None:
    """The first run of n words that the message copies from an earlier message, or None. A run that holds a number restates
    the terms ("keep the 10% advance and 45 days"), which people do all the time, so only runs of plain words count."""
    def words(text):
        return re.findall(r"[a-z0-9%]+", plain_text(text).lower())

    def runs(w):
        return (tuple(w[i:i + n]) for i in range(len(w) - n + 1) if not any(any(ch.isdigit() for ch in x) for x in w[i:i + n]))

    seen = set()
    for old in earlier:
        seen.update(runs(words(old)))
    for run in runs(words(message)):
        if run in seen:
            return " ".join(run)
    return None


def angle(side: str, round_no: int, mood: str) -> str:
    """A different way into each message, as a person varies how they talk; the mood decides at the ends of the talk."""
    if mood == "relieved":
        return "confirm the deal warmly and briefly"
    if mood == "frustrated":
        return "say plainly that you may have to step back unless they move"
    return ANGLES[(2 * round_no + (0 if side == "seller" else 1)) % len(ANGLES)]


def stage(round_no: int, limit: int, opening: bool) -> str:
    """Where the talk is, in the words a negotiator would use; base rounds are 5 everywhere in the app."""
    if opening:
        return "opening: set out what you would like, briefly and confidently"
    if round_no > 5:
        return "an extra round you both agreed to because you are close: push to close it today"
    if round_no >= limit:
        return "the last round: make it clear this is your final position"
    return "bargaining: trade, ask for something back for what you give"


def terms_mismatch(message: str, offer) -> str | None:
    """The message may mention other numbers (what they asked for, what we offered before), but when it names a discount, an
    advance or a payment period, the package's own figure must be among them."""
    text = plain_text(message).lower()
    said_discount = ([float(x) for x in re.findall(_PCT + r"\s*(?:off|discount)", text)]
                     + [float(x) for x in re.findall(r"discount\s*(?:of|to|at)?\s*" + _PCT, text)])
    said_advance = ([float(x) for x in re.findall(_PCT + r"\s*(?:advance|upfront|up front|up-front|down payment)", text)]
                    + [float(x) for x in re.findall(r"advance\s*(?:of|to|at)?\s*" + _PCT, text)])
    said_days = [int(x) for x in re.findall(r"(\d{1,3})[\s-]*days?", text)]
    wrong = []
    if said_discount and offer.discount_percent not in said_discount:
        wrong.append(f"discount {offer.discount_percent:g}%")
    if said_advance and offer.advance_percent not in said_advance:
        wrong.append(f"advance {offer.advance_percent:g}%")
    if said_days and offer.payment_days not in said_days:
        wrong.append(f"{offer.payment_days} days to pay")
    if wrong:
        return "your message must state the terms exactly (" + ", ".join(wrong) + "); the numbers you wrote do not match"
    return None


class HumanLike:
    """Mixed into SellerAgent and BuyerAgent: the brain decides, the model speaks."""

    brain = "human"

    @property
    def persona(self) -> str:
        return PERSONAS[self.side][0]

    def plan(self, round_no: int, max_rounds: int, incoming, history: list) -> strategy.Plan:
        return strategy.plan_move(self.side, self.s, round_no, max_rounds, incoming, history, self.style, self.policy)

    def wants_more_rounds(self, history: list) -> tuple[bool, str]:
        return strategy.wants_more_rounds(self.side, self.s, history, self.policy)

    def respond(self, round_no: int, max_rounds: int, incoming, history: list) -> Turn:
        plan = self.plan(round_no, max_rounds, incoming, history)
        retrieved = self.index.search(self.retrieval_query(incoming), k=3)
        retrieved_ids = [c.rule_id for c in retrieved]
        opening = not any(t.side == self.side and t.offer is not None for t in history)
        prompt, system = self.speech_prompt(plan, round_no, max_rounds, history, retrieved), system_prompt(self.side, self.style)
        attempts, feedback, refused = [], "", []
        for _ in range(self.max_retries + 1):
            try:
                raw = self.llm(prompt + feedback, system)
            except llm_module.QuotaExhausted:
                raise  # the daily limit is spent: stop loudly, as the classic agents do
            except Exception as err:  # network or provider problem: say the brain's move plainly
                attempts.append({"terms": None, "problems": [f"llm_error: {type(err).__name__}: {err}"[:200]]})
                break
            raw = raw if isinstance(raw, dict) else {}
            choice = str(raw.get("choice", "A")).strip().upper()[:1]
            offer = plan.options.get(choice) or plan.options.get("A") or plan.offer if plan.action == "offer" else plan.offer
            message = str(raw.get("message", "")).strip()
            move = {"action": plan.action, "message": message, "cited_rules": raw.get("cited_rules", [])}
            if plan.action == "offer" and offer is not None:
                move.update(offer_dict(offer))
            decision, problems = self._judge(move, incoming)
            if not message:
                problems.append("the message is empty")
            else:
                mismatch = terms_mismatch(message, decision["offer"]) if decision["offer"] is not None else None
                if mismatch:
                    problems.append(mismatch)
                copied = repeated_phrase(message, [t.message for t in history if t.side == self.side])
                if copied:
                    problems.append(f"you are repeating yourself ('{copied}' is from an earlier message): say it differently")
                stock = [p for p in STOCK_PHRASES if p in plain_text(message).lower()]
                if stock:
                    problems.append(f"'{stock[0]}' is a stock phrase: say it in your own words")
            attempts.append({"terms": offer_dict(decision["offer"]), "problems": problems, "choice": choice})
            if not problems:
                return Turn(round_no, self.side, decision["action"], decision["offer"], decision["message"], decision["cited"],
                            retrieved_ids, attempts, False, mood=plan.mood, thinking=list(plan.notes))
            refused += [p for p in problems if p not in refused]  # every reason so far, so a retry does not fix one and repeat another
            feedback = ("\n\nYour earlier replies were rejected for these reasons: " + "; ".join(refused)
                        + ". Reply again with a corrected JSON object.")
        text = strategy.template_message(plan, self.side, round_no, opening=opening)
        return Turn(round_no, self.side, plan.action, plan.offer, text, [], retrieved_ids, attempts, True, mood=plan.mood,
                    thinking=list(plan.notes))

    # ------------------------------------------------------------------ what the model is told
    def speech_prompt(self, plan: strategy.Plan, round_no: int, limit: int, history: list, retrieved=()) -> str:
        s = self.s
        opening = not any(t.side == self.side and t.offer is not None for t in history)
        mine = [t.message for t in history if t.side == self.side and t.message]
        lines = ["DEAL", f"- {s.qty} x {s.product_name}, list price Rs {s.list_price:,.0f} each (Rs {s.list_value:,.0f} at list).",
                 (f"- Customer: {s.customer_name} (risk level on file: {s.customer_risk})." if self.side == "seller"
                  else f"- You are buying for {s.customer_name}."),
                 f"- Round {round_no} of {limit}. Stage: {stage(round_no, limit, opening)}.",
                 "", "THE CONVERSATION SO FAR (oldest first)", *self._chat(history),
                 "", f"YOUR MOOD: {plan.mood} {plan.emoji}. Sound {plan.tone}. This time, {angle(self.side, round_no, plan.mood)}.",
                 "", "WHAT YOU NOTICED (your own thinking: use it, do not paste it)", *[f"- {n}" for n in plan.notes]]
        if mine:
            lines += ["", "YOUR EARLIER MESSAGES (do not reuse their phrases)", *[f'- "{m}"' for m in mine[-4:]]]
        if plan.action == "accept":
            lines += ["", f"YOUR MOVE: accept their offer ({strategy.terms(plan.offer)}). Say so warmly and confirm the terms."]
        elif plan.action == "walk_away":
            lines += ["", "YOUR MOVE: walk away politely: we cannot make this work within our limits. Give no figures."]
        else:
            lines += ["", "YOUR MOVE: make an offer. Pick ONE package: all three are fine for us and worth about the same, and A is "
                      "the one we lean to. Pick the one that best answers what they asked for or seem to care about."]
            lines += [f"{k}: {strategy.terms(o)}" for k, o in plan.options.items()]
        if retrieved:
            lines += ["", "YOUR COMPANY'S RULES (use them to give a reason; never quote an internal limit)", self._policy_text(retrieved, self.side)]
        lines += self._background()
        return "\n".join(lines)

    def _chat(self, history: list, last: int = 10) -> list[str]:
        if not history:
            return ["(nothing yet: you speak first)"]
        out = []
        for t in history[-last:]:
            who = PERSONAS[t.side][0] if t.actor == "ai" else ("The seller" if t.side == "seller" else "The buyer")
            who += " (you)" if t.side == self.side else ""
            what = f"[{t.action}: {strategy.terms(t.offer)}]" if t.offer else f"[{t.action}]"
            out.append(f'{who} {what}: "{t.message}"')
        return out


class HumanLikeSeller(HumanLike, SellerAgent):
    pass


class HumanLikeBuyer(HumanLike, BuyerAgent):
    # telling the vendor an offer fits the budget gives away room to bargain; a person would never say it (seen on a real run)
    banned_phrases = BuyerAgent.banned_phrases + ("within our budget", "fits our budget", "fits in our budget", "under our budget",
                                                  "below our budget", "room in our budget", "our budget allows", "within budget")


AGENTS = {("seller", "human"): HumanLikeSeller, ("buyer", "human"): HumanLikeBuyer,
          ("seller", "classic"): SellerAgent, ("buyer", "classic"): BuyerAgent}


def make_agent(side: str, scenario, index, llm=None, brain: str = "human", **kw):
    """The agent for one side: brain "human" (strategy.py decides, the model speaks) or "classic" (the model decides, the gate checks)."""
    if (side, brain) not in AGENTS:
        raise ValueError(f"unknown side or brain: {side}, {brain}")
    return AGENTS[(side, brain)](scenario, index, llm=llm, **kw)
