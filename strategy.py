"""The negotiation brain: how a careful person bargains, written as plain code. No language model is used in this file.

Each turn it works out what a human negotiator would do next:
  * how much to give: big steps early and small steps late (a time-dependent concession curve, after Faratin, Sierra and
    Jennings, 1998), less when the other side gave little (reciprocity), firmer or softer with the mood;
  * what to ask for in return: every offer is a package of discount, advance, payment days and free extras, and the brain looks
    for packages worth the same to itself that come closest to what the other side asked for (a trade-off, after Faratin, Sierra
    and Jennings, 2002), so it can say "if you pay more up front, I can take more off";
  * how it feels about the talks: pleased, hopeful, impatient, frustrated, worried or relieved;
  * whether to accept, and whether one or two more rounds are worth it when both sides are close and still moving.

It returns a Plan: the move, two other packages worth about the same, the mood, and the reasons in plain words. The reasons hold no
private figures (no cost, margin or budget), so they can be shown to the language model. Every package passes the side's own rules,
and the rule gate in agents.py checks it again.
"""
from dataclasses import dataclass, field

import rules
import tools
from rules import BuyerPolicy, SellerPolicy
from scenarios import Scenario
from tools import Offer

EXTRA_ROUNDS = 2  # at most this many rounds beyond the agreed number, and only when both sides want them
FLOOR = 0.05  # until the last round, keep this share of the room in hand
BAND = 0.03  # packages within this much of the target count as worth the same
BUYER_RATE_PERCENT = 18.0  # what money costs the buyer a year; above the seller's 12%, so paying later is worth more to the buyer
EXTRAS_WORTH = 1.5  # a rupee of free extras (installation, training) is worth this much to the buyer
STYLE_BETA = {"friendly": 2.0, "balanced": 1.4, "firm": 0.8}  # above 1: bigger steps early, smaller later; below 1: holds out

MOODS = {  # mood: (emoji, how the message should sound)
    "neutral": ("\U0001F642", "calm, friendly and professional"),
    "pleased": ("\U0001F60A", "warm and appreciative: they just made a real step"),
    "hopeful": ("\U0001F91E", "upbeat: the two of you are close now"),
    "impatient": ("\U0001F610", "a little impatient: you moved and they hardly did"),
    "frustrated": ("\U0001F624", "frustrated but polite: they are not moving, so say plainly that you may have to step back"),
    "worried": ("\U0001F61F", "worried: you are near your limit and still apart, so ask them to meet you"),
    "relieved": ("\U0001F60C", "relieved and warm: you have a deal"),
}

DISCOUNTS = tuple(d / 2 for d in range(0, 61))  # 0% to 30%, in half points
ADVANCES = tuple(float(a) for a in range(0, 51, 5))  # 0% to 50%
DAYS = (30, 45, 60, 75, 90)
EXTRAS = (0.0, 0.005, 0.01, 0.015, 0.02)  # free extras as a share of the deal value at list price
ISSUES = ("discount", "advance", "days", "extras")
STEPS = {"discount": 4.0, "advance": 10.0, "days": 15, "extras": 0.01}  # the most a person moves on one term in one round


def gradual(o: Offer, last: Offer, s: Scenario) -> bool:
    """True when no term moves further from our last offer than a person would move it in one round."""
    return (abs(o.discount_percent - last.discount_percent) <= STEPS["discount"]
            and abs(o.advance_percent - last.advance_percent) <= STEPS["advance"]
            and abs(o.payment_days - last.payment_days) <= STEPS["days"]
            and abs(o.freebies_cost - last.freebies_cost) <= STEPS["extras"] * s.list_value + 0.01)


def terms(o: Offer) -> str:
    """The public terms of an offer in words (no private figures)."""
    text = f"{o.discount_percent:g}% off, {o.advance_percent:g}% advance, {o.payment_days} days to pay"
    return text + (f", free extras worth Rs {o.freebies_cost:,.0f}" if o.freebies_cost else "")


def buyer_cost(o: Offer, s: Scenario) -> float:
    """What the purchase really costs the buyer: the price and fees, less what it saves by paying the balance later, less what the
    free extras are worth to it."""
    revenue = tools.revenue(o)
    saved = revenue * (1 - o.advance_percent / 100) * BUYER_RATE_PERCENT / 100 * o.payment_days / 365
    return revenue + s.one_time_fees - saved - EXTRAS_WORTH * o.freebies_cost


class Space:
    """Every package one side may offer on a coarse grid, and what each is worth to it (0 = its own limit, 1 = its opening)."""

    def __init__(self, side: str, s: Scenario, policy):
        self.side, self.s, self.policy = side, s, policy
        self.offers = [o for o in self._grid() if not self.problems(o)]
        self.anchor = self._anchor()
        values = [self.value(o) for o in self.offers]
        self.low = min(values) if values else 0.0
        top = self.value(self.anchor) if self.anchor else self.low + 1.0
        self.span = top - self.low if top - self.low > 1e-9 else 1.0
        self.scored = [(o, self.utility(o)) for o in self.offers]

    def _grid(self):
        s = self.s
        for d in DISCOUNTS:
            for a in ADVANCES:
                for n in DAYS:
                    for x in EXTRAS:
                        yield Offer(s.qty, s.list_price, d, a, n, round(x * s.list_value, 2))

    def problems(self, o: Offer) -> list:
        s = self.s
        if self.side == "seller":
            return rules.check_seller_offer(o, s.unit_cost, s.customer_risk, self.policy)
        return rules.check_buyer_offer(o, s.budget, s.vendor_risk, s.one_time_fees, self.policy)

    def value(self, o: Offer) -> float:
        if self.side == "seller":
            return tools.profit(o, self.s.unit_cost, self.policy.cost_of_capital_percent)
        return -buyer_cost(o, self.s)

    def utility(self, o: Offer) -> float:
        return (self.value(o) - self.low) / self.span

    def nearest(self, target: Offer, among=None) -> Offer | None:
        among = self.offers if among is None else among
        return min(among, key=lambda o: distance(o, target, self.s)) if among else None

    def _anchor(self) -> Offer | None:
        """The opening a sensible person would make: the seller near list price with some advance; the buyer with a firm ask."""
        s = self.s
        if self.side == "seller":
            need = self.policy.required_advance_percent[s.customer_risk]
            return self.nearest(Offer(s.qty, s.list_price, 2.0, max(need, 20.0), 30, 0.0))
        fit = 100 * (1 - (s.budget - s.one_time_fees) / s.list_value) if s.list_value else 0.0
        ask = min(30.0, max(10.0, round(2 * (fit + 6)) / 2))
        return self.nearest(Offer(s.qty, s.list_price, ask, 0.0, 60, round(0.01 * s.list_value, 2)))


_SPACES: dict = {}


def space(side: str, s: Scenario, policy=None) -> Space:
    policy = policy if policy is not None else (rules.seller_policy() if side == "seller" else rules.buyer_policy())
    key = (side, s, repr(policy))
    if key not in _SPACES:
        if len(_SPACES) > 200:
            _SPACES.clear()
        _SPACES[key] = Space(side, s, policy)
    return _SPACES[key]


def distance(a: Offer, b: Offer, s: Scenario, weights: dict | None = None) -> float:
    """How far apart two packages are, issue by issue, with the issues the other side holds on to counting more."""
    w = weights or {}
    extras_unit = max(0.01 * s.list_value, 1.0)
    return (w.get("discount", 1.0) * abs(a.discount_percent - b.discount_percent) / 10
            + w.get("advance", 1.0) * abs(a.advance_percent - b.advance_percent) / 20
            + w.get("days", 1.0) * abs(a.payment_days - b.payment_days) / 30
            + w.get("extras", 1.0) * abs(a.freebies_cost - b.freebies_cost) / extras_unit)


def _issue(o: Offer, name: str) -> float:
    return {"discount": o.discount_percent, "advance": o.advance_percent, "days": o.payment_days, "extras": o.freebies_cost}[name]


def held_issues(offers: list[Offer]) -> list[str]:
    """Issues the other side has not moved on across its offers: those matter to it."""
    if len(offers) < 2:
        return []
    return [n for n in ISSUES if len({_issue(o, n) for o in offers}) == 1 and (n != "extras" or offers[-1].freebies_cost > 0)]


ISSUE_WORDS = {"discount": "the discount", "advance": "the advance", "days": "the payment period", "extras": "the free extras"}


@dataclass
class Plan:
    action: str  # offer, accept or walk_away
    offer: Offer | None  # the move: the package offered, or their offer when accepting
    options: dict = field(default_factory=dict)  # "A" (the brain's pick), "B" and "C": packages worth about the same to us
    mood: str = "neutral"
    notes: list = field(default_factory=list)  # why, in plain words, with no private figures
    target: float = 1.0  # what the move is worth to us: 0 = our limit, 1 = our opening

    @property
    def emoji(self) -> str:
        return MOODS[self.mood][0]

    @property
    def tone(self) -> str:
        return MOODS[self.mood][1]


def _mood(d_them: float | None, d_me: float | None, gap: float | None, u_last: float | None, stuck: bool) -> str:
    """How a person would feel about the last exchange: moved backwards or stuck (frustrated), barely moved while we gave
    (impatient), close (hopeful), near our limit and still apart (worried), a bigger step than ours (pleased)."""
    if d_them is None:
        return "neutral"
    if d_them < -0.005 or stuck:
        return "frustrated"
    if d_them < 0.01 or (d_me is not None and d_me > 0.02 and d_them < 0.35 * d_me):
        return "impatient"
    if gap is not None and gap <= 0.2:
        return "hopeful"
    if u_last is not None and u_last <= 0.3 and gap is not None and gap > 0.25:
        return "worried"
    if d_them >= max(1.2 * (d_me or 0.0), 0.12):
        return "pleased"
    return "neutral"


def plan_move(side: str, s: Scenario, round_no: int, limit: int, incoming: Offer | None, history: list, style: str = "balanced",
              policy=None) -> Plan:
    """What a careful person on this side would do now. history: the turns so far (objects with side and offer)."""
    sp = space(side, s, policy)
    if sp.anchor is None:
        return Plan("walk_away", None, mood="worried", notes=["No offer we could make passes our rules here, so I step away politely."],
                    target=0.0)
    mine = [t.offer for t in history if t.side == side and t.offer is not None]
    theirs = [t.offer for t in history if t.side != side and t.offer is not None]
    if incoming is None:
        a = sp.anchor
        opening = "near list price" if side == "seller" else "with a firm ask"
        return Plan("offer", a, _options(sp, 1.0, a, None, []), "neutral",
                    [f"I open {opening} ({terms(a)}), to leave room to move."], 1.0)

    beta = STYLE_BETA.get(style, 1.0)
    final = round_no >= limit
    tau = 1.0 if limit <= 1 else min(1.0, (round_no - 1) / (limit - 1))
    u_clock = 0.0 if final else 1 - (1 - FLOOR) * tau ** (1 / beta)
    u_last = sp.utility(mine[-1]) if mine else 1.0
    u_in = sp.utility(incoming)
    allowed_in = not sp.problems(incoming)
    d_them = sp.utility(theirs[-1]) - sp.utility(theirs[-2]) if len(theirs) >= 2 else None
    d_me = sp.utility(mine[-2]) - sp.utility(mine[-1]) if len(mine) >= 2 else None
    stuck = len(theirs) >= 3 and theirs[-1] == theirs[-2] == theirs[-3]
    gap = u_last - u_in
    mood = _mood(d_them, d_me, gap, u_last, stuck)
    notes = []
    if len(theirs) >= 2:
        if d_them > 0.01:
            notes.append(f"They moved from {terms(theirs[-2])} to {terms(theirs[-1])}: a real step towards us.")
        elif d_them < -0.005:
            notes.append("Their new offer is worse for us than their last one.")
        else:
            notes.append("They have hardly moved since their last offer.")
    else:
        notes.append(f"Their first offer: {terms(incoming)}.")

    # how much to give this round
    step = max(0.0, u_last - u_clock)
    if d_them is None:
        factor = 1.0
    elif d_them <= 0.005:
        factor = 0.35
        notes.append("I'll hold firm and give only a little until they move.")
    else:
        factor = min(1.25, 0.5 + 0.5 * d_them / max(step, 1e-6))
        notes.append("I'll give back about as much as they gave." if factor >= 0.9 else "They gave a little, so I give a little.")
    factor *= {"pleased": 1.1, "frustrated": 0.6, "worried": 0.8}.get(mood, 1.0)
    give = step * factor
    if final and u_in < u_last:
        give = max(give, (u_last - max(u_in, 0.0)) / 2)
        notes.append("This is the last round: I'll meet them part of the way, inside our limits.")
    target = max(0.0 if final else FLOOR, u_last - give)

    # accept when their offer is as good as what we would ask now, or at the end when it is inside our rules
    if allowed_in and (u_in >= target - 1e-9 or (final and u_in >= 0)):
        why = ("Their offer is inside our rules and as good as what I would ask next, so I accept." if u_in >= target - 1e-9
               else "Last round, and their offer is inside our rules: a fair deal is better than none.")
        return Plan("accept", incoming, {}, "relieved", notes + [why], u_in)

    if not mine:  # our first offer: open with what we would like, as people do, and bargain from there
        a = sp.anchor
        return Plan("offer", a, _options(sp, 1.0, None, None, []), mood,
                    notes + [f"I open with what we would like ({terms(a)}), to leave room to move."], 1.0)
    held = held_issues(theirs)
    if held:
        notes.append(f"They keep holding on to {' and '.join(ISSUE_WORDS[n] for n in held)}, so I give on that and ask for something "
                     "else in return.")
    weights = {n: (2.5 if n in held else 1.0) for n in ISSUES}
    options = _options(sp, target, incoming, weights, mine)
    pick = options["A"]
    if gap <= 0.15:
        notes.append("We are close now.")
    notes.append(f"My move: {terms(pick)}.")
    return Plan("offer", pick, options, mood, notes, sp.utility(pick))


def _options(sp: Space, target: float, toward: Offer | None, weights: dict | None, mine: list) -> dict:
    """Three packages worth about `target` to us: A comes closest to what they asked for; B gives more off for firmer terms;
    C gives less off for easier terms."""
    band = [(o, u) for o, u in sp.scored if target - BAND <= u <= target + 2 * BAND]
    if not band:
        band = sorted(sp.scored, key=lambda ou: abs(ou[1] - target))[:30]
    if mine:  # move a step at a time on each term, as people do, when the band allows it
        band = [ou for ou in band if gradual(ou[0], mine[-1], sp.s)] or band
    if toward is None:
        a = sp.anchor
    else:
        a = min(band, key=lambda ou: (distance(ou[0], toward, sp.s, weights), -ou[1]))[0]
    rest = [o for o, _ in band if o != a] or [a]
    b = max(rest, key=lambda o: (o.discount_percent, o.advance_percent, -o.payment_days))
    c = min([o for o in rest if o != b] or rest, key=lambda o: (o.discount_percent, o.advance_percent, -o.payment_days))
    return {"A": a, "B": b, "C": c}


def wants_more_rounds(side: str, s: Scenario, history: list, policy=None) -> tuple[bool, str]:
    """After the last agreed round: would this side like one more? Yes when the gap is small, the other side is still moving,
    and this side still has room to give."""
    sp = space(side, s, policy)
    mine = [t.offer for t in history if t.side == side and t.offer is not None]
    theirs = [t.offer for t in history if t.side != side and t.offer is not None]
    if not mine or len(theirs) < 2:
        return False, "not enough offers to judge"
    u_me, u_them = sp.utility(mine[-1]), sp.utility(theirs[-1])
    moving = u_them - sp.utility(theirs[-2]) > 0.01
    room = u_me > 0.02
    close = u_me - u_them <= 0.25 and u_them > -0.3
    if moving and room and close:
        return True, "We are close and they are still moving: one more round is worth it."
    return False, ("they have stopped moving" if not moving else "we have no room left" if not room else "we are still far apart")


TEMPLATES = {
    "open_seller": ["Hello, and thank you for the enquiry. For this order we can offer {terms}.",
                    "Hi! Thanks for reaching out. Our offer for this order: {terms}."],
    "open_buyer": ["Hello. Thanks for the quote. To go ahead we would need {terms}.",
                   "Hi, thank you. For this purchase we are looking at {terms}."],
    "neutral": ["Thanks. Our position is {terms}.", "Let's try this: {terms}.", "How about {terms}?"],
    "pleased": ["Thank you, that's a real step. We can meet you at {terms}.", "Appreciate the move. Here is ours: {terms}."],
    "hopeful": ["We're close now. Could you do {terms}?", "I think we can get there: {terms}?"],
    "impatient": ["We have moved and need some movement from your side too. Our offer: {terms}.",
                  "We'd like to see you move a little. We can do {terms}."],
    "frustrated": ["Honestly, we are stuck. {terms} is as far as we can go for now; otherwise we may have to step back.",
                   "We have tried to meet you. {terms} is our position; if that doesn't work, we may have to leave it here."],
    "worried": ["This is very close to our limit. Could you meet us at {terms}?",
                "We're near the edge of what we can do. Please consider {terms}."],
    "accept": ["Done, we have a deal: {terms}. Thank you!", "Great, we accept {terms}. Glad we could make this work."],
    "walk_away": ["I'm afraid we can't make this work within our limits. Thank you for your time.",
                  "We can't go further on this one. Thanks for the talks, and let's stay in touch."],
}


def template_message(plan: Plan, side: str, round_no: int, opening: bool = False) -> str:
    """A plain message in the plan's mood, for when no language model is used (or it failed)."""
    if plan.action == "walk_away":
        key = "walk_away"
    elif plan.action == "accept":
        key = "accept"
    elif opening:
        key = f"open_{side}"
    else:
        key = plan.mood if plan.mood in TEMPLATES else "neutral"
    options = TEMPLATES[key]
    text = options[round_no % len(options)]
    return text.format(terms=terms(plan.offer)) if plan.offer is not None else text
