"""The negotiation loop: seller and buyer take turns, up to max_rounds rounds.

Step 2 uses a plain loop. Step 3 moves this into a LangGraph orchestrator and adds the
AI/human modes, take-over and approvals.
"""
import random
from dataclasses import dataclass, field

import rules
import scoring
import tools
from agents import BuyerAgent, SellerAgent, Turn, fmt_offer
from scenarios import MultiScenario, Scenario, VendorQuote
from tools import Offer


@dataclass
class Result:
    scenario: Scenario
    outcome: str  # accepted, walked_away or max_rounds
    final_offer: Offer | None
    turns: list[Turn] = field(default_factory=list)
    rounds_used: int = 0
    zone_exists: bool = True  # could any offer satisfy both policies?
    approvals: dict = field(default_factory=dict)  # side -> scoring.Approval, for accepted deals
    explanations: dict = field(default_factory=dict)  # side -> "Explain this deal" text
    events: list = field(default_factory=list)  # mode switches and manager decisions
    status: str = ""  # approved_automatically, approved_by_manager, waiting_for_manager, ... or the outcome

    @property
    def fallbacks(self) -> int:
        return sum(1 for t in self.turns if t.used_fallback)

    @property
    def rejected_attempts(self) -> int:
        return sum(t.rejected_attempts for t in self.turns)

    @property
    def llm_turns(self) -> int:
        return sum(1 for t in self.turns if t.attempts)


def agreement_exists(s: Scenario) -> Offer | None:
    """Search a grid of terms for any offer that passes BOTH sides' rules; None if none exists."""
    for d2 in range(0, 25):
        for adv in range(0, 41, 5):
            for days in range(45, 61, 5):
                o = Offer(s.qty, s.list_price, d2 / 2, float(adv), days, 0.0)
                if (not rules.check_seller_offer(o, s.unit_cost, s.customer_risk)
                        and not rules.check_buyer_offer(o, s.budget, s.vendor_risk, s.one_time_fees)):
                    return o
    return None


def negotiate(s: Scenario, seller: SellerAgent, buyer: BuyerAgent, max_rounds: int = 5) -> Result:
    turns: list[Turn] = []
    buyer_offer: Offer | None = None
    result = Result(s, "max_rounds", None, turns, 0, agreement_exists(s) is not None)
    for r in range(1, max_rounds + 1):
        result.rounds_used = r
        st = seller.respond(r, max_rounds, buyer_offer, turns)
        turns.append(st)
        if st.action == "accept":
            result.outcome, result.final_offer = "accepted", st.offer
            return result
        if st.action == "walk_away":
            result.outcome = "walked_away"
            return result
        bt = buyer.respond(r, max_rounds, st.offer, turns)
        turns.append(bt)
        if bt.action == "accept":
            result.outcome, result.final_offer = "accepted", st.offer
            return result
        if bt.action == "walk_away":
            result.outcome = "walked_away"
            return result
        buyer_offer = bt.offer
    return result


def audit(result: Result) -> list[str]:
    """Every offer that was sent must pass its sender's rules, and a final deal must pass both sides' rules.

    An empty list means zero rule violations. This check is independent of the agents' own gates.
    """
    s, found = result.scenario, []
    for t in result.turns:
        if t.offer is None or t.action == "accept":
            continue
        bad = (rules.check_seller_offer(t.offer, s.unit_cost, s.customer_risk) if t.side == "seller"
               else rules.check_buyer_offer(t.offer, s.budget, s.vendor_risk, s.one_time_fees))
        found += [f"round {t.round} {t.side}: {v.rule}" for v in bad]
    if result.outcome == "accepted" and result.final_offer is not None:
        approved_by_manager = any(e.get("event") == "escalated_to_manager" and e.get("approved") for e in result.events)
        for v in rules.check_seller_offer(result.final_offer, s.unit_cost, s.customer_risk):
            if approved_by_manager and v.rule in ("max_discount", "max_freebies"):
                continue  # S9: the Sales Manager may approve a deal that only breaks S2 or S3
            found.append(f"final deal (seller rules): {v.rule}")
        found += [f"final deal (buyer rules): {v.rule}"
                  for v in rules.check_buyer_offer(result.final_offer, s.budget, s.vendor_risk, s.one_time_fees)]
    return found


def format_transcript(result: Result) -> str:
    s = result.scenario
    lines = [f"Deal: {s.qty} x {s.product_name} for {s.customer_name} (customer risk: {s.customer_risk}). "
             f"Policies can agree: {'yes' if result.zone_exists else 'NO'}"]
    for t in result.turns:
        body = fmt_offer(t.offer) if t.offer else t.action.replace("_", " ")
        flag = " [fallback]" if t.used_fallback else (f" [retried x{t.rejected_attempts}]" if t.rejected_attempts else "")
        who = {"ai": "AI", "human": "HUMAN", "manager": "MANAGER"}.get(t.actor, t.actor)
        lines.append(f"  R{t.round} {t.side.upper():6} ({who:7}) {t.action:9} {body}{flag}")
        if t.message:
            lines.append(f"           \"{t.message}\"")
    end = f"Result: {result.outcome.replace('_', ' ')}"
    if result.final_offer:
        end += f" at {fmt_offer(result.final_offer)}"
    lines.append(end)
    return "\n".join(lines)


def stalled(turns: list) -> bool:
    """True when both sides just repeated the offers they made in the previous round."""
    if len(turns) < 4:
        return False
    prev_seller, prev_buyer, seller, buyer = turns[-4:]
    offers = (prev_seller.offer, prev_buyer.offer, seller.offer, buyer.offer)
    return all(o is not None for o in offers) and prev_seller.offer == seller.offer and prev_buyer.offer == buyer.offer


# ======================================================================== several vendors at once (B4)
# One purchase is quoted by several vendors. The Buyer AI negotiates with each vendor's Seller AI, round by round, and may mention that it
# holds a lower quote (never whose, never the figures). When the rounds are over, plain code, not an AI, picks the vendor: the lowest total
# cost (B2) among the vendors that agreed inside the buyer's rules.

def total_payable(offer: Offer, s: Scenario) -> float:
    """What the buyer pays in all (B1, B2): the price after the discount plus the vendor's one-time fees."""
    return tools.revenue(offer) + s.one_time_fees


def best_possible(s: Scenario) -> Offer | None:
    """The offer the buyer would like best among those both sides' rules allow: the lowest total cost, then the longest payment period, then
    the smallest advance. None when no offer passes both policies (including a high-risk vendor, B5). It searches a grid of terms, so it is
    the yardstick for what a negotiation could at best have reached."""
    best, best_key = None, None
    for d2 in range(0, 25):
        for adv in range(0, 41, 5):
            for days in range(45, 61, 5):
                o = Offer(s.qty, s.list_price, d2 / 2, float(adv), days, 0.0)
                if rules.check_seller_offer(o, s.unit_cost, s.customer_risk) or rules.check_buyer_offer(o, s.budget, s.vendor_risk, s.one_time_fees):
                    continue
                key = (round(total_payable(o, s), 2), -days, adv)
                if best_key is None or key < best_key:
                    best, best_key = o, key
    return best


RISK_RANK = {"low": 0, "medium": 1, "high": 2}


@dataclass
class VendorOutcome:
    quote: VendorQuote
    result: Result | None  # None when the vendor was not negotiated with, because the buyer's policy forbids it (B5)
    approval: scoring.Approval | None = None  # the buyer's view of the agreed deal (a medium-risk vendor needs the Finance Head)

    @property
    def scenario(self) -> Scenario:
        return self.quote.scenario

    @property
    def blocked(self) -> bool:
        return self.result is None

    @property
    def final_offer(self) -> Offer | None:
        return self.result.final_offer if self.result and self.result.outcome == "accepted" else None

    @property
    def total_cost(self) -> float | None:
        return total_payable(self.final_offer, self.scenario) if self.final_offer else None

    @property
    def eligible(self) -> bool:
        """Agreed, and the agreed terms pass every buyer rule."""
        s, o = self.scenario, self.final_offer
        return o is not None and not rules.check_buyer_offer(o, s.budget, s.vendor_risk, s.one_time_fees)

    @property
    def status(self) -> str:
        if self.blocked:
            return "not used: high-risk vendor (B5)"
        if self.result.outcome == "accepted":
            return "agreed" if self.eligible else "agreed, but breaks a buyer rule"
        return {"walked_away": "no agreement (a side walked away)", "stalled": "no agreement (talks stalled)",
                "max_rounds": "no agreement (rounds ran out)"}.get(self.result.outcome, self.result.outcome)

    def sort_key(self) -> tuple:
        o = self.final_offer
        return (round(self.total_cost, 2), -o.payment_days, o.advance_percent, RISK_RANK[self.scenario.vendor_risk], self.quote.vendor_id)


@dataclass
class MultiResult:
    multi: MultiScenario
    outcomes: list  # of VendorOutcome, in the order of multi.quotes
    rounds_used: int = 0

    @property
    def ranking(self) -> list:
        """The vendors that agreed inside the buyer's rules, best value (lowest total cost) first."""
        return sorted((o for o in self.outcomes if o.eligible), key=VendorOutcome.sort_key)

    @property
    def winner(self) -> VendorOutcome | None:
        ranked = self.ranking
        return ranked[0] if ranked else None

    @property
    def turns(self) -> int:
        return sum(len(o.result.turns) for o in self.outcomes if o.result)

    @property
    def fallbacks(self) -> int:
        return sum(o.result.fallbacks for o in self.outcomes if o.result)

    @property
    def llm_turns(self) -> int:
        return sum(o.result.llm_turns for o in self.outcomes if o.result)


def allowed_quotes(multi: MultiScenario) -> list:
    """The vendors the buyer's policy lets it buy from (B5 forbids high risk)."""
    return [q for q in multi.quotes if q.scenario.vendor_risk not in rules.buyer_policy().blocked_vendor_risk]


def headline_pick(multi: MultiScenario) -> VendorQuote | None:
    """What comparing list prices alone would choose: the allowed vendor with the lowest list price."""
    pool = allowed_quotes(multi)
    return min(pool, key=lambda q: (q.scenario.list_price, q.vendor_id)) if pool else None


def quote_pick(multi: MultiScenario) -> VendorQuote | None:
    """What comparing the quotations on total cost without negotiating would choose (B2): list value plus one-time fees."""
    pool = allowed_quotes(multi)
    return min(pool, key=lambda q: (q.total_at_list, q.vendor_id)) if pool else None


def oracle_pick(multi: MultiScenario) -> tuple:
    """(vendor, best possible offer, its total cost) for the vendor with the lowest total cost that could at best be reached, or (None, None, None)."""
    best = None
    for q in multi.quotes:
        o = best_possible(q.scenario)
        if o is None:
            continue
        key = (round(total_payable(o, q.scenario), 2), -o.payment_days, o.advance_percent, q.vendor_id)
        if best is None or key < best[0]:
            best = (key, q, o)
    return (best[1], best[2], best[0][0]) if best else (None, None, None)


def random_pick(multi: MultiScenario, rng: random.Random) -> VendorQuote | None:
    pool = allowed_quotes(multi)
    return rng.choice(pool) if pool else None


class Market:
    """What the Buyer AI may know about the other vendors while it negotiates with one: the lowest total cost they have quoted so far.
    Never a name and never their terms, and the buyer's message is checked so that none of these amounts leaves in it."""

    def __init__(self, n: int):
        self.latest: list[float | None] = [None] * n

    def best_other(self, i: int) -> float | None:
        others = [v for j, v in enumerate(self.latest) if j != i and v is not None]
        return min(others) if others else None

    def briefing(self, i: int) -> str:
        best = self.best_other(i)
        if best is None:
            return ""
        own = self.latest[i]
        compared = ""
        if own is not None:
            compared = (f" This vendor's latest quote is Rs {own:,.0f}, which is "
                        + ("higher" if own > best else "lower or equal") + ".")
        return (f"The same purchase is being quoted by other vendors. The lowest total cost any of them has quoted so far, with every fee counted, "
                f"is Rs {best:,.0f}.{compared} You may tell this vendor that you hold a quote that is lower (or not higher), but never name "
                "the other vendor and never state its figures.")

    def secrets(self, i: int) -> list[float]:
        return [v for j, v in enumerate(self.latest) if j != i and v is not None]


def make_agents(multi: MultiScenario, seller_index, buyer_index, seller_llm=None, buyer_llm=None, style: str = "balanced",
                memory=None) -> list:
    """One (SellerAgent, BuyerAgent) pair per vendor that the buyer may use. memory (memory.NegotiationMemory) is optional: when given, the
    seller is briefed on its past negotiations with this customer and the buyer on its past purchases from this vendor."""
    pairs = []
    for q in multi.quotes:
        if q.scenario.vendor_risk in rules.buyer_policy().blocked_vendor_risk:
            pairs.append(None)
            continue
        s_brief = (lambda q=q: memory.seller_briefing(q.scenario.customer_name, q.scenario.product_name)) if memory else None
        b_brief = (lambda q=q: memory.buyer_briefing(q.vendor_id, q.scenario.product_name)) if memory else None
        pairs.append((SellerAgent(q.scenario, seller_index, llm=seller_llm, style=style, briefing=s_brief),
                      BuyerAgent(q.scenario, buyer_index, llm=buyer_llm, style=style, briefing=b_brief)))
    return pairs


def negotiate_multi(multi: MultiScenario, agents: list, max_rounds: int = 5, share_prices: bool = True) -> MultiResult:
    """Negotiate with every allowed vendor at once, one round at a time. agents: from make_agents (None for a vendor the buyer may not use).

    Within a round each vendor's seller speaks and then the buyer answers it; later in the round, and in later rounds, the buyer can use the
    lowest total cost the other vendors have quoted. A vendor drops out when it accepts, someone walks away or the talks stall."""
    n = len(multi.quotes)
    market = Market(n)
    state = []
    for i, (q, pair) in enumerate(zip(multi.quotes, agents)):
        if pair is None:
            state.append(None)
            continue
        seller, buyer = pair
        if share_prices:
            base_brief, base_secrets = buyer.briefing, buyer.extra_secrets
            buyer.briefing = (lambda i=i, base=base_brief: "\n".join(t for t in (market.briefing(i), base() if callable(base) else (base or "")) if t))
            buyer.extra_secrets = lambda i=i, base=base_secrets: market.secrets(i) + (base() if base else [])
        state.append({"seller": seller, "buyer": buyer, "turns": [], "buyer_offer": None, "active": True, "outcome": "max_rounds", "final": None,
                      "result": Result(q.scenario, "max_rounds", None, [], 0, agreement_exists(q.scenario) is not None)})
    used = 0
    for r in range(1, max_rounds + 1):
        if not any(st and st["active"] for st in state):
            break
        used = r
        for i, st in enumerate(state):
            if not st or not st["active"]:
                continue
            res = st["result"]
            res.rounds_used = r
            s_turn = st["seller"].respond(r, max_rounds, st["buyer_offer"], st["turns"])
            st["turns"].append(s_turn)
            if s_turn.offer is not None:
                market.latest[i] = total_payable(s_turn.offer, multi.quotes[i].scenario)
            if s_turn.action == "accept":
                res.outcome, res.final_offer, st["active"] = "accepted", s_turn.offer, False
                continue
            if s_turn.action == "walk_away":
                res.outcome, st["active"] = "walked_away", False
                continue
            b_turn = st["buyer"].respond(r, max_rounds, s_turn.offer, st["turns"])
            st["turns"].append(b_turn)
            if b_turn.action == "accept":
                res.outcome, res.final_offer, st["active"] = "accepted", s_turn.offer, False
            elif b_turn.action == "walk_away":
                res.outcome, st["active"] = "walked_away", False
            else:
                st["buyer_offer"] = b_turn.offer
                if stalled(st["turns"]):
                    res.outcome, st["active"] = "stalled", False
    outcomes = []
    for q, st in zip(multi.quotes, state):
        if st is None:
            outcomes.append(VendorOutcome(q, None))
            continue
        st["result"].turns = st["turns"]
        ap = scoring.approval("buyer", st["result"].final_offer, q.scenario) if st["result"].outcome == "accepted" else None
        outcomes.append(VendorOutcome(q, st["result"], ap))
    return MultiResult(multi, outcomes, used)


def audit_multi(mr: MultiResult) -> list[str]:
    """Rule violations anywhere in a multi-vendor negotiation (an empty list means none), plus a check of the choice itself: the winner must
    pass every buyer rule and cost no more than any other vendor that agreed inside the rules."""
    found = []
    for o in mr.outcomes:
        if o.result is not None:
            found += [f"{o.quote.vendor_name}: {p}" for p in audit(o.result)]
        elif o.scenario.vendor_risk not in rules.buyer_policy().blocked_vendor_risk:
            found.append(f"{o.quote.vendor_name}: an allowed vendor was skipped")
    win = mr.winner
    if win is not None:
        if rules.check_buyer_offer(win.final_offer, win.scenario.budget, win.scenario.vendor_risk, win.scenario.one_time_fees):
            found.append("the chosen vendor's deal breaks a buyer rule")
        cheaper = [o for o in mr.outcomes if o.eligible and o.total_cost < win.total_cost - 0.005]
        if cheaper:
            found.append("a cheaper eligible vendor exists but was not chosen")
    return found


def explain_choice(mr: MultiResult) -> str:
    """The choice in plain words, with the figures that matter. Written by code from the agreed deals, so every number can be checked."""
    ranked, win = mr.ranking, mr.winner
    names = {o.quote.vendor_id: o.quote.vendor_name for o in mr.outcomes}
    if win is None:
        why = "; ".join(f"{o.quote.vendor_name}: {o.status}" for o in mr.outcomes)
        return f"No vendor could be agreed with inside our rules ({why}). Nothing is chosen."
    o = win.final_offer
    parts = [f"Choose {win.quote.vendor_name}: total cost Rs {win.total_cost:,.0f} (price after discount Rs {tools.revenue(o):,.0f} plus fees "
             f"Rs {win.scenario.one_time_fees:,.0f}), with {o.discount_percent:g}% discount, {o.advance_percent:g}% advance and payment in "
             f"{o.payment_days} days."]
    if len(ranked) > 1:
        nxt = ranked[1]
        parts.append(f"The next best, {nxt.quote.vendor_name}, costs Rs {nxt.total_cost - win.total_cost:,.0f} more.")
    head = headline_pick(mr.multi)
    if head is not None and head.vendor_id != win.quote.vendor_id:
        h = next(x for x in mr.outcomes if x.quote.vendor_id == head.vendor_id)
        if h.total_cost is not None:
            parts.append(f"The lowest list price belongs to {names[head.vendor_id]}, but its total cost is Rs {h.total_cost - win.total_cost:,.0f} higher "
                         "once its fees and the negotiated discount are counted (B2).")
        else:
            parts.append(f"The lowest list price belongs to {names[head.vendor_id]}, which did not reach an agreement ({h.status}).")
    if win.approval is not None and win.approval.status == "needs_manager":
        parts.append("This vendor has medium risk, so the Finance Head must approve the purchase (B5).")
    skipped = [x for x in mr.outcomes if x.blocked]
    if skipped:
        parts.append("Not used because of vendor risk (B5): " + ", ".join(x.quote.vendor_name for x in skipped) + ".")
    return " ".join(parts)
