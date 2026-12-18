"""Persistent negotiation sessions for the web app.

The Step 3 orchestrator runs a whole negotiation in one call. A website needs the opposite: state kept in the
database, one move at a time, so a person can reply from another browser (or another computer) whenever they like.

  Store   saves each negotiation (its turns, modes and approvals) in SQLite.
  Engine  moves it forward: AI turns, human moves, Take over / Let AI continue, manager decisions.

The same rules apply as everywhere else: every move, from an AI or a person, goes through the rule gate, and
permissions are checked here, not only in the screens. A side never receives the other side's private figures.
"""
import json
import time
from dataclasses import asdict, dataclass, field
from datetime import date

import auditlog
import auth
import authority
import db
import explain
import humanlike
import scoring
import strategy
from agents import Turn
from orchestrator import Orchestrator, deal_status
from rag import PolicyIndex
from rules import SellerPolicy, seller_policy
from scenarios import Scenario
from scoring import Approval, Health
from tools import Offer, margin_percent

SIDES = ("seller", "buyer")
OTHER = {"seller": "buyer", "buyer": "seller"}
NEGOTIATING_ROLE = {"seller": "salesperson", "buyer": "procurement_officer"}
# Before the AIs negotiate, the seller accepts the purchase request and then the buyer confirms it (the handshake): who may do it
ACCEPT_ROLES = {"seller": ("salesperson", "sales_manager"), "buyer": ("requester", "procurement_officer")}
SENDER = {("ai", "seller"): "seller_ai", ("ai", "buyer"): "buyer_ai", ("human", "seller"): "salesperson",
          ("human", "buyer"): "procurement_officer", ("manager", "seller"): "manager", ("manager", "buyer"): "manager"}


# ---------------------------------------------------------------------- data

@dataclass
class Session:
    deal_id: int
    scenario: Scenario
    modes: dict  # {"seller": "ai" | "human", "buyer": "ai" | "human"}
    max_rounds: int = 5
    escalate_borderline: bool = True
    round: int = 1
    next_side: str = "seller"
    turns: list = field(default_factory=list)
    events: list = field(default_factory=list)
    pending: dict | None = None  # a borderline offer waiting for the Sales Manager
    declined: list = field(default_factory=list)  # borderline offers the manager rejected
    outcome: str = "open"  # open, accepted, walked_away, max_rounds or stalled
    final_offer: Offer | None = None
    approvals: dict = field(default_factory=dict)  # side -> approval summary
    explanations: dict = field(default_factory=dict)
    decisions: dict = field(default_factory=dict)  # side -> True / False / None (no decision yet)
    status: str = "open"
    created_by: str = ""
    version: int = 0
    extra_used: int = 0  # rounds added beyond the agreed number because the AI side wanted one more (strategy.EXTRA_ROUNDS at most)
    workflow: bool = False  # the companies' paperwork: sign-offs by authority, then orders, invoice, goods received, payment (authority.py)
    signoffs: dict = field(default_factory=dict)  # side -> the sign-offs that side's authority rules ask for, in order
    fulfilment: dict = field(default_factory=dict)  # step key -> {"number", "by", "at", "note"} once that step is done
    requisition: dict | None = None  # {"id", "number"} when the purchase request came from an approved requisition
    seller_id: int | None = None  # the selling company (the sellers table); None: the main one
    handshake: dict | None = None  # side -> None (waiting) or {"accepted", "by", "at", "note"}; None for deals made without one


@dataclass
class HumanResult:
    ok: bool
    problems: list = field(default_factory=list)
    suggestion: Offer | None = None


def _offer(d):
    return Offer(**d) if d else None


def _turn_to_dict(t: Turn) -> dict:
    return asdict(t)


def _turn_from_dict(d: dict) -> Turn:
    d = dict(d)
    d["offer"] = _offer(d.get("offer"))
    return Turn(**d)


def _approval_to_dict(a: Approval) -> dict:
    return {"side": a.side, "status": a.status, "color": a.health.color, "approver": a.health.approver,
            "reasons": list(a.health.reasons), "suggestion": asdict(a.suggestion) if a.suggestion else None}


def _approval_from_dict(d: dict) -> Approval:
    return Approval(d["side"], Health(d["color"], tuple(d["reasons"]), d["approver"]), d["status"], _offer(d["suggestion"]))


def state_to_json(s: Session) -> str:
    return json.dumps({
        "modes": s.modes, "max_rounds": s.max_rounds, "escalate_borderline": s.escalate_borderline, "round": s.round,
        "next_side": s.next_side, "turns": [_turn_to_dict(t) for t in s.turns], "events": s.events,
        "pending": s.pending, "declined": s.declined, "outcome": s.outcome,
        "final_offer": asdict(s.final_offer) if s.final_offer else None, "approvals": s.approvals,
        "explanations": s.explanations, "decisions": s.decisions, "status": s.status, "extra_used": s.extra_used,
        "workflow": s.workflow, "signoffs": s.signoffs, "fulfilment": s.fulfilment, "requisition": s.requisition,
        "handshake": s.handshake, "seller_id": s.seller_id,
    })


def state_from_json(deal_id: int, scenario: Scenario, text: str, version: int, created_by: str) -> Session:
    d = json.loads(text)
    d["turns"] = [_turn_from_dict(t) for t in d["turns"]]
    d["final_offer"] = _offer(d["final_offer"])
    return Session(deal_id=deal_id, scenario=scenario, version=version, created_by=created_by or "", **d)


# --------------------------------------------------------------------- storage

class Store:
    """Saves negotiations in the SQLite file. Opens a fresh connection per call, so it is safe across threads."""

    def __init__(self, path: str):
        self.path = path

    def _con(self):
        return db.connect(self.path)

    def create(self, scenario: Scenario, customer_id: int, product_id: int, modes: dict, created_by: str = "",
               max_rounds: int = 5, escalate_borderline: bool = True, workflow: bool = False, requisition: dict | None = None,
               handshake: bool = False, seller_id: int | None = None) -> int:
        con = self._con()
        try:
            cur = con.execute(
                "INSERT INTO deals (customer_id, product_id, created, qty, list_price, unit_cost, discount_percent, "
                "advance_percent, payment_days, freebies_cost, margin_percent, status, days_late, seller_id) "
                "VALUES (?, ?, ?, ?, ?, ?, 0, 0, 0, 0, NULL, 'negotiating', NULL, ?)",
                (customer_id, product_id, date.today().isoformat(), scenario.qty, scenario.list_price, scenario.unit_cost, seller_id))
            deal_id = cur.lastrowid
            scenario = Scenario(**{**asdict(scenario), "deal_id": deal_id})
            session = Session(deal_id, scenario, dict(modes), max_rounds, escalate_borderline, created_by=created_by, workflow=workflow,
                              requisition=requisition, handshake={"seller": None, "buyer": None} if handshake else None, seller_id=seller_id)
            con.execute("INSERT INTO negotiations (deal_id, scenario_json, state_json, version, created_by) "
                        "VALUES (?, ?, ?, 0, ?)", (deal_id, json.dumps(asdict(scenario)), state_to_json(session), created_by))
            con.commit()
            return deal_id
        finally:
            con.close()

    def load(self, deal_id: int) -> Session:
        con = self._con()
        try:
            row = con.execute("SELECT * FROM negotiations WHERE deal_id = ?", (deal_id,)).fetchone()
        finally:
            con.close()
        if row is None:
            raise KeyError(f"No negotiation with deal id {deal_id}")
        return state_from_json(deal_id, Scenario(**json.loads(row["scenario_json"])), row["state_json"], row["version"],
                               row["created_by"])

    def save(self, s: Session, expected_version: int) -> bool:
        """Write the session if nobody else changed it meanwhile. Also mirrors new turns into the messages table."""
        con = self._con()
        try:
            cur = con.execute(
                "UPDATE negotiations SET state_json = ?, version = version + 1, busy_until = 0, updated = CURRENT_TIMESTAMP "
                "WHERE deal_id = ? AND version = ?", (state_to_json(s), s.deal_id, expected_version))
            if cur.rowcount != 1:
                con.rollback()
                return False
            have = con.execute("SELECT COUNT(*) FROM messages WHERE deal_id = ?", (s.deal_id,)).fetchone()[0]
            for t in s.turns[have:]:
                con.execute("INSERT INTO messages (deal_id, round, sender, mode, offer_json, text) VALUES (?, ?, ?, ?, ?, ?)",
                            (s.deal_id, t.round, SENDER[(t.actor, t.side)], t.actor,
                             json.dumps(asdict(t.offer)) if t.offer else None, t.message))
            self._sync_deal_row(con, s)
            con.commit()
            s.version = expected_version + 1
            return True
        finally:
            con.close()

    @staticmethod
    def _sync_deal_row(con, s: Session) -> None:
        """Keep the deals table in step, so finished deals feed customer history later."""
        if s.outcome == "open":
            return
        status = "lost" if s.outcome != "accepted" else {
            "approved_automatically": "won", "approved_by_manager": "won", "approved_after_signoffs": "won", "rejected_by_manager": "lost",
            "rejected_in_signoff": "lost"}.get(s.status, "negotiating")
        if s.final_offer is not None:
            o, rate = s.final_offer, seller_policy().cost_of_capital_percent
            con.execute("UPDATE deals SET discount_percent=?, advance_percent=?, payment_days=?, freebies_cost=?, "
                        "margin_percent=?, status=? WHERE deal_id=?",
                        (o.discount_percent, o.advance_percent, o.payment_days, o.freebies_cost,
                         round(margin_percent(o, s.scenario.unit_cost, rate), 2), status, s.deal_id))
        else:
            con.execute("UPDATE deals SET status=? WHERE deal_id=?", (status, s.deal_id))

    def claim(self, deal_id: int, version: int, seconds: float, now: float | None = None) -> bool:
        """Reserve the right to run the AI's turn, so two browsers do not both call the LLM."""
        now = time.time() if now is None else now
        con = self._con()
        try:
            cur = con.execute("UPDATE negotiations SET busy_until = ? WHERE deal_id = ? AND version = ? AND busy_until < ?",
                              (now + seconds, deal_id, version, now))
            con.commit()
            return cur.rowcount == 1
        finally:
            con.close()

    def release(self, deal_id: int) -> None:
        con = self._con()
        try:
            con.execute("UPDATE negotiations SET busy_until = 0 WHERE deal_id = ?", (deal_id,))
            con.commit()
        finally:
            con.close()

    def is_busy(self, deal_id: int, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        con = self._con()
        try:
            row = con.execute("SELECT busy_until FROM negotiations WHERE deal_id = ?", (deal_id,)).fetchone()
        finally:
            con.close()
        return bool(row) and row["busy_until"] > now

    def list_ids(self, main_seller_only: bool = False) -> list[int]:
        """Every negotiated deal, the newest first. main_seller_only: leave out the other selling companies' (the older app, app.py)."""
        con = self._con()
        try:
            if main_seller_only:
                return [r[0] for r in con.execute("SELECT n.deal_id FROM negotiations n JOIN deals d USING (deal_id) WHERE d.seller_id IS NULL "
                                                  "ORDER BY n.deal_id DESC")]
            return [r[0] for r in con.execute("SELECT deal_id FROM negotiations ORDER BY deal_id DESC")]
        finally:
            con.close()

    def lookup(self, table: str, id_col: str, value: int) -> dict:
        con = self._con()
        try:
            row = con.execute(f"SELECT * FROM {table} WHERE {id_col} = ?", (value,)).fetchone()
        finally:
            con.close()
        if row is None:
            raise KeyError(f"No row in {table} with {id_col} = {value}")
        return dict(row)


# ---------------------------------------------------------------------- engine

def incoming_offer(s: Session, side: str) -> Offer | None:
    """The other side's latest offer."""
    for t in reversed(s.turns):
        if t.side == OTHER[side] and t.action == "offer" and t.offer is not None:
            return t.offer
    return None


def waiting_for(s: Session) -> tuple | None:
    """Who must act next: ("accept", side) before the negotiation, ("ai", side), ("human", side), ("manager", side), ("signoff", side),
    or None when everything is settled."""
    if s.outcome == "open" and s.handshake is not None:
        for side in SIDES:  # the seller accepts the request first, then the buyer confirms it
            if s.handshake.get(side) is None:
                return ("accept", side)
    if s.outcome == "open":
        if s.pending:
            return ("manager", s.pending["side"])
        return (s.modes[s.next_side], s.next_side)
    waiting = [side for side, d in s.decisions.items() if d is None]
    if waiting:
        return ("manager", waiting[0])
    if s.workflow and s.status == "waiting_for_signoffs":
        for side in SIDES:
            if authority.next_signoff(s.signoffs.get(side, [])):
                return ("signoff", side)
    return None


APPROVED = ("approved_automatically", "approved_by_manager", "approved_after_signoffs")


def overall_status(s: Session, approvals: dict) -> str:
    """The deal's status: the managers' decisions first (deal_status), then, with the paperwork on, each company's sign-offs."""
    base = deal_status(approvals, s.decisions)
    if not s.workflow or base not in ("approved_automatically", "approved_by_manager"):
        return base
    states = [authority.chain_state(s.signoffs.get(side, [])) for side in SIDES]
    if "rejected" in states:
        return "rejected_in_signoff"
    if "waiting" in states:
        return "waiting_for_signoffs"
    return base if all(st == "none" for st in states) else "approved_after_signoffs"


class Engine:
    def __init__(self, store: Store, seller_index: PolicyIndex, buyer_index: PolicyIndex, seller_llm=None, buyer_llm=None,
                 explain_llm=None, use_llm_explanations: bool = True, claim_seconds: float = 180, memory=None, brain: str = "classic",
                 max_retries: int = 2, workflow: bool = False, clock=None, handshake: bool = False):
        """memory: a memory.NegotiationMemory. When given, the Seller AI is briefed on its earlier negotiations with the customer (B8).
        brain: "human" for the human-like negotiators (strategy.py decides, the model speaks, one or two extra rounds when close),
        "classic" for the original agents (the model decides, the gate checks).
        max_retries: how often an AI may rewrite a refused message before the safe fallback is sent (the demo uses 1).
        workflow: new deals carry the companies' paperwork (authority.py): sign-offs by authority after the managers, then the orders,
        the invoice, the goods received and the payment. clock: today's date for that paperwork (the website passes the demo clock)."""
        if brain not in ("human", "classic"):
            raise ValueError("brain must be 'human' or 'classic'")
        self.memory, self.brain, self.max_retries = memory, brain, max_retries
        self.workflow, self.clock, self.handshake = workflow, clock or date.today, handshake
        self.store, self.seller_index, self.buyer_index = store, seller_index, buyer_index
        self.seller_llm, self.buyer_llm, self.explain_llm = seller_llm, buyer_llm, explain_llm
        self.use_llm_explanations, self.claim_seconds = use_llm_explanations, claim_seconds

    # ---- creating a deal
    def new_deal(self, customer_id: int, product_id: int, qty: int, budget: float, buyer_mode: str = "ai",
                 seller_mode: str = "ai", created_by: str = "", max_rounds: int = 5, escalate_borderline: bool = True,
                 one_time_fees: float = 0.0, requisition: dict | None = None, seller_id: int | None = None) -> int:
        """Start a deal. one_time_fees: installation, delivery and similar fees the buyer will pay on top of the price (from the vendor's
        quotation); they count against the buyer's budget (B1). seller_id: the selling company asked (None: the main one)."""
        if qty <= 0 or budget <= 0 or one_time_fees < 0:
            raise ValueError("quantity and budget must be positive and fees cannot be negative")
        customer = self.store.lookup("customers", "customer_id", customer_id)
        product = self.store.lookup("products", "product_id", product_id)
        if seller_id is not None:
            self.store.lookup("sellers", "seller_id", seller_id)
        scenario = Scenario(customer["name"], customer["risk_level"], product["name"], int(qty), float(product["list_price"]),
                            float(product["unit_cost"]), float(budget), one_time_fees=float(one_time_fees))
        return self.store.create(scenario, customer_id, product_id, {"seller": seller_mode, "buyer": buyer_mode},
                                 created_by, max_rounds, escalate_borderline, workflow=self.workflow, requisition=requisition,
                                 handshake=self.handshake, seller_id=seller_id)

    # ---- the handshake: the seller accepts the purchase request, then the buyer confirms it, and only then do the AIs negotiate
    def respond_request(self, deal_id: int, role: str, accept: bool, by: str = "", note: str = "") -> bool:
        """The seller accepts or declines the purchase request; then the buyer confirms or withdraws it. A refusal ends the deal before
        any negotiation. False when it is not this side's turn to answer."""
        side = auth.ROLE_SIDE.get(role)
        self._require(role, side, ACCEPT_ROLES.get(side, ()), "answer the purchase request", deal_id)
        s = self.store.load(deal_id)
        if waiting_for(s) != ("accept", side):
            return False
        version = s.version
        s.handshake[side] = {"accepted": bool(accept), "by": by or auth.ROLE_LABEL[role], "role": role, "at": self.clock().isoformat(),
                             "note": " ".join(note.split())[:300]}
        s.events.append({"round": s.round, "side": "both", "event": "request_answer", "who": side, "accepted": bool(accept)})
        if not accept:
            s.outcome, s.status = "declined", "declined"
        saved = self.store.save(s, version)
        if saved:
            auditlog.record(self.store.path, "request_decision", role, deal_id, {"side": side, "accepted": bool(accept)})
        return saved

    # ---- helpers
    def _agent(self, s: Session, side: str):
        if side == "seller":
            sc = s.scenario
            memory = self.memory if s.seller_id is None else None  # the memory is the main selling company's own history, private to it
            brief = (lambda: memory.seller_briefing(sc.customer_name, sc.product_name, sc.qty)) if memory else None
            return humanlike.make_agent("seller", sc, self.seller_index, llm=self.seller_llm, brain=self.brain, briefing=brief,
                                        max_retries=self.max_retries)
        return humanlike.make_agent("buyer", s.scenario, self.buyer_index, llm=self.buyer_llm, brain=self.brain, max_retries=self.max_retries)

    def _extra_round(self, s: Session) -> dict | None:
        """After the last agreed round: one more when the AI seats are human-like and every one of them wants it (people may always
        accept or walk away instead). None when not."""
        if self.brain != "human" or s.extra_used >= strategy.EXTRA_ROUNDS:
            return None
        ai_sides = [side for side in SIDES if s.modes[side] == "ai"]
        if not ai_sides:
            return None
        reasons = {}
        for side in ai_sides:
            ok, why = self._agent(s, side).wants_more_rounds(s.turns)
            if not ok:
                return None
            reasons[side] = why
        return {"round": s.round, "side": "both", "event": "extra_round", "reasons": reasons}

    def _explain_for(self, s: Session, side: str, offer: Offer, ap: Approval) -> str:
        if not self.use_llm_explanations:
            return explain.template_explanation(side, offer, s.scenario, ap)
        return explain.explain_deal(side, offer, s.scenario, ap, llm=self.explain_llm)

    def _finish(self, s: Session, outcome: str, final: Offer | None = None) -> None:
        s.outcome, s.final_offer, s.pending = outcome, final, None
        if outcome != "accepted":
            s.status = outcome
            return
        approvals = {side: scoring.approval(side, final, s.scenario) for side in SIDES}
        s.approvals = {side: _approval_to_dict(a) for side, a in approvals.items()}
        s.explanations = {side: self._explain_for(s, side, final, a) for side, a in approvals.items()}
        approved_earlier = any(e["event"] == "escalated_to_manager" and e["approved"] for e in s.events)
        s.decisions = {}
        for side, a in approvals.items():
            if a.status == "needs_manager":
                s.decisions[side] = True if (side == "seller" and approved_earlier) else None
        if s.workflow:
            s.signoffs = {"seller": authority.seller_signoffs(final, s.scenario),
                          "buyer": authority.buyer_signoffs(final, s.scenario, finance_head_decided=approvals["buyer"].status == "needs_manager")}
        s.status = overall_status(s, approvals)
        self._on_approved(s)

    def _on_approved(self, s: Session) -> None:
        """Once both companies have signed off, the purchase order and the sales order get their numbers (the first two steps)."""
        if not s.workflow or s.status not in APPROVED or s.fulfilment:
            return
        today = self.clock()
        for key in ("purchase_order", "sales_order"):
            step = authority.STEP[key]
            s.fulfilment[key] = {"number": authority.doc_number(step.prefix, s.deal_id, today), "by": "system", "at": today.isoformat(), "note": ""}
        s.events.append({"round": s.round, "side": "both", "event": "orders_issued"})

    def _check_escalation(self, s: Session) -> None:
        """S9: a seller-side offer that only breaks S2 or S3 waits for the Sales Manager."""
        if s.outcome != "open" or s.pending or not s.escalate_borderline or s.next_side != "seller":
            return
        offer = incoming_offer(s, "seller")
        if offer is None or asdict(offer) in s.declined or not scoring.is_borderline_for_seller(offer, s.scenario):
            return
        ap = scoring.approval("seller", offer, s.scenario)
        s.pending = {"side": "seller", "offer": asdict(offer), "round": s.round,
                     "explanation": self._explain_for(s, "seller", offer, ap)}

    def _apply_turn(self, s: Session, turn: Turn) -> None:
        s.turns.append(turn)
        if turn.action == "accept":
            self._finish(s, "accepted", turn.offer)
        elif turn.action == "walk_away":
            self._finish(s, "walked_away")
        elif turn.side == "seller":
            s.next_side = "buyer"
        elif Orchestrator._stalled(s.turns):
            self._finish(s, "stalled")
        elif s.round >= s.max_rounds and (extra := self._extra_round(s)) is not None:
            s.events.append(extra)
            s.max_rounds += 1
            s.extra_used += 1
            s.round += 1
            s.next_side = "seller"
        elif s.round >= s.max_rounds:
            self._finish(s, "max_rounds")
        else:
            s.round += 1
            s.next_side = "seller"
        self._check_escalation(s)

    def _require(self, role: str, side: str, roles, what: str = "", deal_id: int | None = None) -> None:
        if role not in auth.ROLES or auth.ROLE_SIDE[role] != side or role not in roles:
            auditlog.record(self.store.path, "permission_denied", role, deal_id, {"tried": what, "side": side})
            raise PermissionError(f"A {auth.ROLE_LABEL.get(role, role)} may not do this for the {side} side.")

    def _audit_turn(self, deal_id: int, turn: Turn) -> None:
        """Write down what the rule gate stopped on the way to this AI move."""
        for a in turn.attempts:
            if a["problems"]:
                auditlog.record(self.store.path, "blocked_ai_move", f"{turn.side}_ai", deal_id, {"round": turn.round, "problems": a["problems"], "terms": a["terms"]})
        if turn.used_fallback:
            auditlog.record(self.store.path, "fallback_used", f"{turn.side}_ai", deal_id, {"round": turn.round})

    # ---- the AI's turn
    def advance_ai(self, deal_id: int) -> Turn | None:
        """Run the AI's turn if it is an AI seat's turn. Safe to call from several browsers at once."""
        s = self.store.load(deal_id)
        who = waiting_for(s)
        if not who or who[0] != "ai":
            return None
        side = who[1]
        if not self.store.claim(deal_id, s.version, self.claim_seconds):
            return None  # another browser is already running it
        version = s.version
        try:
            turn = self._agent(s, side).respond(s.round, s.max_rounds, incoming_offer(s, side), s.turns)
            turn.actor = "ai"
            self._audit_turn(deal_id, turn)
        except Exception:
            self.store.release(deal_id)  # for example a spent daily quota: let someone try again later
            raise
        self._apply_turn(s, turn)
        if not self.store.save(s, version):
            self.store.release(deal_id)  # the deal changed while the AI was thinking; drop this move
            return None
        return turn

    # ---- a person's move
    def submit_human(self, deal_id: int, role: str, move: dict) -> HumanResult:
        side = auth.ROLE_SIDE.get(role)
        self._require(role, side, (NEGOTIATING_ROLE.get(side),), "submit a move", deal_id)
        s = self.store.load(deal_id)
        if waiting_for(s) != ("human", side):
            return HumanResult(False, ["It is not your turn."])
        agent, incoming = self._agent(s, side), incoming_offer(s, side)
        suggestion = agent.repair(incoming if incoming is not None else agent.fallback_base(None))
        decision, problems = agent._judge(move, incoming)
        if problems:
            auditlog.record(self.store.path, "blocked_human_move", role, deal_id, {"round": s.round, "problems": problems})
            return HumanResult(False, problems, suggestion)
        turn = Turn(s.round, side, decision["action"], decision["offer"], decision["message"], decision["cited"], [],
                    [{"terms": asdict(decision["offer"]) if decision["offer"] else None, "problems": []}], False, actor="human")
        version = s.version
        self._apply_turn(s, turn)
        if not self.store.save(s, version):
            return HumanResult(False, ["The deal changed while you were typing. Please look again and retry."])
        return HumanResult(True)

    def set_mode(self, deal_id: int, role: str, mode: str) -> bool:
        """Take over (mode 'human') or Let AI continue (mode 'ai') for your own side."""
        side = auth.ROLE_SIDE.get(role)
        self._require(role, side, (NEGOTIATING_ROLE.get(side),), "change the seat", deal_id)
        if mode not in ("ai", "human"):
            raise ValueError("mode must be 'ai' or 'human'")
        s = self.store.load(deal_id)
        if s.outcome != "open" or s.modes[side] == mode:
            return False
        version = s.version
        s.modes[side] = mode
        s.events.append({"round": s.round, "side": side, "event": "take_over" if mode == "human" else "let_ai_continue"})
        return self.store.save(s, version)

    # ---- a manager's decision
    def manager_decide(self, deal_id: int, role: str, approve: bool) -> bool:
        side = auth.ROLE_SIDE.get(role)
        self._require(role, side, (auth.MANAGER_FOR_SIDE.get(side),), "decide on a deal", deal_id)
        s = self.store.load(deal_id)
        version = s.version
        if s.outcome == "open" and s.pending and s.pending["side"] == side:  # a borderline offer, mid-negotiation
            offer = _offer(s.pending["offer"])
            s.events.append({"round": s.round, "side": side, "event": "escalated_to_manager", "approved": bool(approve)})
            if approve:
                turn = Turn(s.round, "seller", "accept", offer, "Approved by the Sales Manager.", actor="manager")
                s.pending = None
                self._apply_turn(s, turn)
            else:
                s.declined.append(s.pending["offer"])
                s.pending = None
            return self._decided(s, version, role, approve)
        if s.outcome == "accepted" and s.decisions.get(side, False) is None:  # the final approval of a yellow deal
            s.decisions[side] = bool(approve)
            s.events.append({"round": s.round, "side": side, "event": "final_approval", "approved": bool(approve)})
            approvals = {k: _approval_from_dict(v) for k, v in s.approvals.items()}
            s.status = overall_status(s, approvals)
            self._on_approved(s)
            return self._decided(s, version, role, approve)
        return False

    # ---- the companies' paperwork (authority.py)
    def signoff(self, deal_id: int, role: str, approve: bool, by: str = "", note: str = "") -> bool:
        """The next person in a company's sign-off chain approves or refuses the agreed deal. False when it is not their turn."""
        side = auth.ROLE_SIDE.get(role)
        self._require(role, side, authority.SIGNOFF_ROLES.get(side, ()), "sign off a deal", deal_id)
        s = self.store.load(deal_id)
        if not s.workflow or s.status != "waiting_for_signoffs":
            return False
        step = authority.next_signoff(s.signoffs.get(side, []))
        if step is None or step["role"] != role:
            return False
        version = s.version
        step.update(status="approved" if approve else "rejected", by=by or auth.ROLE_LABEL[role], at=self.clock().isoformat(),
                    note=" ".join(note.split())[:300])
        s.events.append({"round": s.round, "side": side, "event": "signoff", "role": role, "approved": bool(approve)})
        s.status = overall_status(s, {k: _approval_from_dict(v) for k, v in s.approvals.items()})
        self._on_approved(s)
        saved = self.store.save(s, version)
        if saved:
            auditlog.record(self.store.path, "signoff_decision", role, deal_id, {"approved": bool(approve), "rule": step["rule"], "status": s.status})
        return saved

    def fulfil(self, deal_id: int, role: str, step_key: str, by: str = "", note: str = "") -> dict:
        """Do one step after the deal is signed off (invoice, goods received, payment). Raises ValueError when it cannot be done yet."""
        step = authority.STEP.get(step_key)
        if step is None or step.role is None:
            raise ValueError(f"No step called {step_key!r}.")
        side = auth.ROLE_SIDE.get(role)
        self._require(role, side, (step.role,), f"do the step '{step.label}'", deal_id)
        s = self.store.load(deal_id)
        if not s.workflow or s.status not in APPROVED:
            raise ValueError("The deal is not signed off yet.")
        if step_key in s.fulfilment:
            raise ValueError(f"{step.label}: already done.")
        missing = [authority.STEP[n].label for n in step.needs if n not in s.fulfilment]
        if missing:
            raise ValueError("First: " + "; ".join(missing) + ".")
        version, today = s.version, self.clock()
        entry = {"number": authority.doc_number(step.prefix, deal_id, today), "by": by or auth.ROLE_LABEL[role], "at": today.isoformat(),
                 "note": " ".join(note.split())[:300]}
        s.fulfilment[step_key] = entry
        s.events.append({"round": s.round, "side": "both", "event": "fulfilment", "step": step_key})
        if not self.store.save(s, version):
            raise ValueError("The deal changed meanwhile. Look again and retry.")
        auditlog.record(self.store.path, "fulfilment_step", role, deal_id, {"step": step_key, "number": entry["number"]})
        return entry

    def _decided(self, s: Session, version: int, role: str, approve: bool) -> bool:
        saved = self.store.save(s, version)
        if saved:
            auditlog.record(self.store.path, "manager_decision", role, s.deal_id, {"approved": bool(approve), "status": s.status})
        return saved

    # ---- what each side may see
    @staticmethod
    def view_for(s: Session, side: str) -> dict:
        """Everything a side may see. The other side's private figures are never included."""
        sc = s.scenario
        public = {"deal_id": s.deal_id, "customer": sc.customer_name, "product": sc.product_name, "qty": sc.qty,
                  "list_price": sc.list_price}
        private = ({"unit_cost": sc.unit_cost, "customer_risk": sc.customer_risk} if side == "seller"
                   else {"budget": sc.budget, "vendor_risk": sc.vendor_risk, "one_time_fees": sc.one_time_fees})
        turns = []
        for t in s.turns:
            row = {"round": t.round, "side": t.side, "action": t.action, "actor": t.actor, "message": t.message,
                   "offer": asdict(t.offer) if t.offer else None, "mood": t.mood}  # the mood shows in the message, as a person's would
            if t.side == side:  # your own side's internals, never the other side's
                row.update(cited_rules=t.cited_rules, used_fallback=t.used_fallback,
                           rejected_attempts=t.rejected_attempts, thinking=list(t.thinking))
            turns.append(row)
        pending = None
        if s.pending and s.pending["side"] == side:
            pending = s.pending
        return {"public": public, "private": private, "modes": dict(s.modes), "round": s.round, "max_rounds": s.max_rounds,
                "outcome": s.outcome, "status": s.status, "turns": turns, "events": [e for e in s.events if e["side"] in (side, "both")],
                "final_offer": asdict(s.final_offer) if s.final_offer else None,
                "approval": s.approvals.get(side), "explanation": s.explanations.get(side), "decision": s.decisions.get(side),
                "pending": pending, "workflow": s.workflow,
                "signoffs": [dict(step) for step in s.signoffs.get(side, [])],  # a company's internal approvals stay inside it
                "fulfilment": {k: dict(v) for k, v in s.fulfilment.items()},  # orders, invoice and payment are shared paperwork
                "requisition": s.requisition if side == "buyer" else None}
