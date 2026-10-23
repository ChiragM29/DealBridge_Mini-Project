"""Human seats: how a person (or a stand-in for one) plays the seller or the buyer.

A human move is a dict shaped exactly like the LLM's JSON reply, so it goes through the same rule gate:
    {"action": "offer" | "accept" | "walk_away", "discount_percent": .., "advance_percent": ..,
     "payment_days": .., "freebies_cost": .., "message": ".."}
Returning None, or {"command": "ai"}, means "Let AI continue".
"""
from dataclasses import dataclass, field

from agents import fmt_offer
from scenarios import Scenario
from tools import Offer


@dataclass
class HumanContext:
    side: str  # seller or buyer
    scenario: Scenario
    round_no: int
    max_rounds: int
    incoming: Offer | None  # the other side's latest offer
    history: list = field(default_factory=list)
    problems: list = field(default_factory=list)  # why the previous attempt was rejected
    suggestion: Offer | None = None  # the closest offer that passes the rules


def move_from_offer(o: Offer, message: str = "") -> dict:
    return {"action": "offer", "discount_percent": o.discount_percent, "advance_percent": o.advance_percent,
            "payment_days": o.payment_days, "freebies_cost": o.freebies_cost, "message": message}


def auto_human(ctx: HumanContext) -> dict | None:
    """A cooperative stand-in for a person: accept what is acceptable, otherwise make the closest allowed offer."""
    if ctx.suggestion is None:
        return {"action": "walk_away", "message": "I cannot find terms that work for us. Thank you for your time."}
    if ctx.incoming is not None and ctx.suggestion == ctx.incoming:
        return {"action": "accept", "message": "That works for us. We accept."}
    return move_from_offer(ctx.suggestion, "This is the best I can do within our terms.")


class ScriptedHuman:
    """Plays a fixed list of moves, then hands over to the AI. Used in tests."""

    def __init__(self, *moves):
        self.moves = list(moves)
        self.contexts: list[HumanContext] = []

    def __call__(self, ctx: HumanContext):
        self.contexts.append(ctx)
        return self.moves.pop(0) if self.moves else None


def _ask_number(prompt: str, default):
    raw = input(f"  {prompt} [{default:g}]: ").strip()
    return float(raw) if raw else float(default)


def terminal_human(ctx: HumanContext) -> dict | None:
    """Interactive prompt for a person in the terminal."""
    s = ctx.scenario
    print(f"\n--- Your move as the {ctx.side.upper()} (round {ctx.round_no} of {ctx.max_rounds}) ---")
    print(f"Deal: {s.qty} x {s.product_name}, list price Rs {s.list_price:,.0f}.")
    if ctx.incoming is not None:
        print(f"Their latest offer: {fmt_offer(ctx.incoming)}")
    for p in ctx.problems:
        print(f"  Not allowed: {p}")
    if ctx.suggestion is not None:
        print(f"Closest allowed offer: {fmt_offer(ctx.suggestion)}")
    while True:
        cmd = input("[Enter]=use closest allowed offer   o=type an offer   a=accept   w=walk away   ai=Let AI continue > ").strip().lower()
        if cmd == "":
            return auto_human(ctx)
        if cmd == "ai":
            return None
        if cmd == "a":
            return {"action": "accept", "message": input("  Message (optional): ").strip()}
        if cmd == "w":
            return {"action": "walk_away", "message": input("  Message (optional): ").strip()}
        if cmd == "o":
            base = ctx.suggestion or ctx.incoming
            d = _ask_number("Discount %", base.discount_percent if base else 5)
            a = _ask_number("Advance %", base.advance_percent if base else 0)
            n = _ask_number("Payment days", base.payment_days if base else 30)
            f = _ask_number("Free extras (Rs)", base.freebies_cost if base else 0)
            return {"action": "offer", "discount_percent": d, "advance_percent": a, "payment_days": n,
                    "freebies_cost": f, "message": input("  Message (optional): ").strip()}
        print("  Please type Enter, o, a, w or ai.")
