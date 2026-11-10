"""The negotiation orchestrator, built as a LangGraph state graph.

    seller turn -> buyer turn -> next round -> seller turn ... -> finish (approvals and explanations)

Each side has a Seat that is either AI or human. A seat can be switched during the deal ("Take over" and
"Let AI continue"). A human's move goes through exactly the same rule gate as the AI's (policy S12 / B9).
A borderline offer for the seller (only S2 or S3 broken) is escalated to the Sales Manager (S9), and every
accepted deal gets a health colour, an approval status and an "Explain this deal" summary for each side.
"""
from typing import Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph

import explain
import scoring
import strategy
from agents import BaseAgent, Turn, offer_dict
from humans import HumanContext
from negotiate import Result, agreement_exists, stalled
from scenarios import Scenario


class State(TypedDict, total=False):
    round: int
    limit: int  # the last round for now: max_rounds, plus any extra rounds both sides agreed to
    turns: list
    events: list
    seller_offer: Any  # the seller's latest offer, the buyer's input
    buyer_offer: Any  # the buyer's latest offer, the seller's input
    done: bool
    outcome: str
    final_offer: Any
    approvals: dict
    explanations: dict
    status: str


class Seat:
    """One side of the table. Mode is 'ai' or 'human'; a human seat needs a provider function."""

    def __init__(self, agent: BaseAgent, mode: str = "ai", human: Callable | None = None, max_attempts: int = 5):
        if mode not in ("ai", "human"):
            raise ValueError("mode must be 'ai' or 'human'")
        if mode == "human" and human is None:
            raise ValueError("a human seat needs a human provider")
        self.agent, self.mode, self.human, self.max_attempts = agent, mode, human, max_attempts

    def take_turn(self, round_no: int, max_rounds: int, incoming, history: list) -> Turn:
        if self.mode == "human":
            turn = self._human_turn(round_no, max_rounds, incoming, history)
            if turn is not None:
                return turn
        turn = self.agent.respond(round_no, max_rounds, incoming, history)
        turn.actor = "ai"
        return turn

    def _human_turn(self, round_no, max_rounds, incoming, history) -> Turn | None:
        """Ask the person for a move and check it against the rules. None means 'Let AI continue'."""
        agent = self.agent
        suggestion = agent.repair(incoming if incoming is not None else agent.fallback_base(None))
        problems: list[str] = []
        attempts: list[dict] = []
        for _ in range(self.max_attempts):
            ctx = HumanContext(agent.side, agent.s, round_no, max_rounds, incoming, history, list(problems), suggestion)
            move = self.human(ctx)
            if move is None or str(move.get("command", "")).lower() == "ai":
                self.mode = "ai"
                return None
            decision, problems = agent._judge(move, incoming)
            attempts.append({"terms": offer_dict(decision["offer"]), "problems": problems})
            if not problems:
                return Turn(round_no, agent.side, decision["action"], decision["offer"], decision["message"],
                            decision["cited"], [], attempts, False, actor="human")
        turn = agent._fallback(round_no, incoming, attempts, [])  # the person could not produce an allowed move
        turn.actor = "human"
        turn.message = "(No allowed move was entered, so the closest allowed offer was applied.) " + turn.message
        return turn


def deal_status(approvals: dict, decisions: dict) -> str:
    """Overall status of an accepted deal from each side's approval and the managers' decisions."""
    if any(a.status == "blocked" for a in approvals.values()):
        return "blocked"
    needs = [side for side, a in approvals.items() if a.status == "needs_manager"]
    if not needs:
        return "approved_automatically"
    verdicts = [decisions.get(side) for side in needs]
    if any(v is False for v in verdicts):
        return "rejected_by_manager"
    if any(v is None for v in verdicts):
        return "waiting_for_manager"
    return "approved_by_manager"


class Orchestrator:
    def __init__(self, scenario: Scenario, seller_agent: BaseAgent, buyer_agent: BaseAgent,
                 seller_mode: str = "ai", buyer_mode: str = "ai",
                 seller_human: Callable | None = None, buyer_human: Callable | None = None,
                 max_rounds: int = 5, controller: Callable | None = None, manager: Callable | None = None,
                 explain_llm: Callable | None = None, use_llm_explanations: bool = True,
                 stop_when_repeated: bool = True, extra_rounds: bool = False):
        """
        controller(side, round_no, mode, history) -> "take_over" | "let_ai" | None, called before each turn.
        manager(side, offer, explanation) -> True (approve) / False (reject) / None (no decision yet).
        stop_when_repeated: end the negotiation as "stalled" when both sides repeat their last offers unchanged,
        which saves rounds (and tokens) when no deal is possible.
        extra_rounds: after the last agreed round, play one more (up to strategy.EXTRA_ROUNDS more) when both sides want it, as people
        do when they are close; only agents with a wants_more_rounds method (the human-like ones) can ask for it.
        """
        self.s = scenario
        self.seats = {"seller": Seat(seller_agent, seller_mode, seller_human),
                      "buyer": Seat(buyer_agent, buyer_mode, buyer_human)}
        self.max_rounds = max_rounds
        self.controller, self.manager = controller, manager
        self.explain_llm, self.use_llm_explanations = explain_llm, use_llm_explanations
        self.stop_when_repeated, self.extra_rounds = stop_when_repeated, extra_rounds
        self.graph = self._build()

    # ------------------------------------------------------------------ graph
    def _build(self):
        g = StateGraph(State)
        g.add_node("seller", lambda st: self._turn("seller", st))
        g.add_node("buyer", lambda st: self._turn("buyer", st))
        g.add_node("next_round", self._next_round)
        g.add_node("finish", self._finish)
        g.add_edge(START, "seller")
        g.add_conditional_edges("seller", lambda st: "finish" if st["done"] else "buyer",
                                {"finish": "finish", "buyer": "buyer"})
        g.add_conditional_edges("buyer", lambda st: "finish" if st["done"] else "next_round",
                                {"finish": "finish", "next_round": "next_round"})
        g.add_conditional_edges("next_round", lambda st: "finish" if st["done"] else "seller",
                                {"finish": "finish", "seller": "seller"})
        g.add_edge("finish", END)
        return g.compile()

    def run(self) -> Result:
        out = self.graph.invoke(
            {"round": 1, "limit": self.max_rounds, "turns": [], "events": [], "seller_offer": None, "buyer_offer": None, "done": False,
             "outcome": "max_rounds", "final_offer": None, "approvals": {}, "explanations": {}, "status": ""},
            config={"recursion_limit": max(25, 4 * (self.max_rounds + strategy.EXTRA_ROUNDS) + 10)},
        )
        return Result(self.s, out["outcome"], out["final_offer"], out["turns"], out["round"],
                      agreement_exists(self.s) is not None, out["approvals"], out["explanations"], out["events"],
                      out["status"])

    # ------------------------------------------------------------------ nodes
    def _turn(self, side: str, st: State) -> dict:
        seat, r = self.seats[side], st["round"]
        turns, events = list(st["turns"]), list(st["events"])
        incoming = st["buyer_offer"] if side == "seller" else st["seller_offer"]

        if self.controller:  # "Take over" / "Let AI continue"
            cmd = self.controller(side, r, seat.mode, turns)
            if cmd == "take_over" and seat.mode != "human" and seat.human is not None:
                seat.mode = "human"
                events.append({"round": r, "side": side, "event": "take_over"})
            elif cmd == "let_ai" and seat.mode != "ai":
                seat.mode = "ai"
                events.append({"round": r, "side": side, "event": "let_ai_continue"})

        if side == "seller" and self.manager and incoming is not None and scoring.is_borderline_for_seller(incoming, self.s):
            ap = scoring.approval("seller", incoming, self.s)  # S9: only S2 or S3 broken, so the Sales Manager decides
            note = self._explain("seller", incoming, ap)
            approved = bool(self.manager("seller", incoming, note))
            events.append({"round": r, "side": side, "event": "escalated_to_manager", "approved": approved,
                           "explanation": note})
            if approved:
                turn = Turn(r, "seller", "accept", incoming, "Approved by the Sales Manager.", [], [], [], False, actor="manager")
                turns.append(turn)
                return {"turns": turns, "events": events, "done": True, "outcome": "accepted", "final_offer": incoming}

        before = seat.mode
        turn = seat.take_turn(r, st.get("limit", self.max_rounds), incoming, turns)
        if before == "human" and seat.mode == "ai":
            events.append({"round": r, "side": side, "event": "let_ai_continue"})
        turns.append(turn)

        update: dict = {"turns": turns, "events": events}
        update["seller_offer" if side == "seller" else "buyer_offer"] = turn.offer
        if turn.action == "accept":
            update.update(done=True, outcome="accepted", final_offer=turn.offer)
        elif turn.action == "walk_away":
            update.update(done=True, outcome="walked_away")
        else:
            update["done"] = False
        return update

    @staticmethod
    def _stalled(turns: list) -> bool:
        """True when both sides just repeated the offers they made in the previous round."""
        return stalled(turns)

    def _next_round(self, st: State) -> dict:
        if self.stop_when_repeated and self._stalled(st["turns"]):
            return {"done": True, "outcome": "stalled"}
        limit = st.get("limit", self.max_rounds)
        if st["round"] >= limit:
            wanted, reasons = self._both_want_more(st["turns"], limit)
            if wanted:
                event = {"round": st["round"], "side": "both", "event": "extra_round", "reasons": reasons}
                return {"round": st["round"] + 1, "limit": limit + 1, "events": list(st["events"]) + [event]}
            return {"done": True, "outcome": "max_rounds"}
        return {"round": st["round"] + 1}

    def _both_want_more(self, turns: list, limit: int) -> tuple[bool, dict]:
        """One more round only when extra rounds are on, the cap is not reached, and both AI seats want it."""
        if not self.extra_rounds or limit >= self.max_rounds + strategy.EXTRA_ROUNDS:
            return False, {}
        reasons = {}
        for side, seat in self.seats.items():
            ask = getattr(seat.agent, "wants_more_rounds", None)
            if seat.mode != "ai" or ask is None:
                return False, {}
            ok, why = ask(turns)
            if not ok:
                return False, {}
            reasons[side] = why
        return True, reasons

    def _explain(self, side, offer, ap) -> str:
        if not self.use_llm_explanations:
            return explain.template_explanation(side, offer, self.s, ap)
        return explain.explain_deal(side, offer, self.s, ap, llm=self.explain_llm)

    def _finish(self, st: State) -> dict:
        if st["outcome"] != "accepted":
            return {"status": st["outcome"]}
        final, events = st["final_offer"], list(st["events"])
        approvals = {side: scoring.approval(side, final, self.s) for side in ("seller", "buyer")}
        explanations = {side: self._explain(side, final, approvals[side]) for side in approvals}
        decisions: dict = {}
        for side, ap in approvals.items():
            if ap.status != "needs_manager":
                continue
            already = any(e["event"] == "escalated_to_manager" and e["side"] == side and e["approved"] for e in events)
            if already:
                decisions[side] = True
            elif self.manager:
                decisions[side] = bool(self.manager(side, final, explanations[side]))
                events.append({"round": st["round"], "side": side, "event": "final_approval",
                               "approved": decisions[side]})
            else:
                decisions[side] = None
        return {"approvals": approvals, "explanations": explanations, "events": events,
                "status": deal_status(approvals, decisions)}
