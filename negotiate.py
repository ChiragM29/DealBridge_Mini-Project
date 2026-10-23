"""The negotiation loop: seller and buyer take turns, up to max_rounds rounds.

Step 2 uses a plain loop. Step 3 moves this into a LangGraph orchestrator and adds the
AI/human modes, take-over and approvals.
"""
from dataclasses import dataclass, field

import rules
from agents import BuyerAgent, SellerAgent, Turn, fmt_offer
from scenarios import Scenario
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
