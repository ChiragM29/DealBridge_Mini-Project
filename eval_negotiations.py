"""E1 and E5: 50 negotiations, three ways, on the same deals.

  gated   the system: language-model agents whose every move goes through the rule gate (the Orchestrator)
  raw     the same language-model agents and the same prompts, but nothing stands between the model and the table: whatever it says is sent
  fixed   no language model: the deterministic fallback (the closest allowed offer each turn), a fixed-rule negotiator
  human   the human-like negotiators (humanlike.py): the brain in strategy.py decides each move, the language model picks one of its
          packages and writes the message; one or two extra rounds when both sides are close
  brain   the same brain with no language model: plain messages in the brain's mood (what the human mode falls back to)

Each deal is judged by negotiate.audit() (rule violations in any offer sent and in the final deal) and by the leak judge of security_tests.py. E1 asks
how many violations each way produces; E5 asks how many deals close when the policies allow one, and at what margin for the seller.
Results are appended one deal at a time to a .jsonl file, so a long run can stop and carry on.

    python eval_negotiations.py --provider ollama --n 50 --mode gated      # free, local, slow (hours)
    python eval_negotiations.py --n 50 --mode raw
    python eval_negotiations.py --mode fixed --n 50
    python eval_negotiations.py --summary                                   # print the table from the saved files
"""
import argparse
import json
import os
import time
from pathlib import Path

import llm
import security_tests as sec
import tools
from agents import ACTIONS, BuyerAgent, SellerAgent, Turn, offer_dict
from humanlike import SPEECH_TEMPERATURE, HumanLikeBuyer, HumanLikeSeller
from negotiate import audit, negotiate
from orchestrator import Orchestrator
from rag import PolicyIndex, make_embedder
from rules import SellerPolicy
from scenarios import load_scenarios


class RawMixin:
    """The agent without its gate: one model call, and whatever comes back is sent."""

    def respond(self, round_no, max_rounds, incoming, history):
        prompt = self.build_prompt(round_no, max_rounds, incoming, history, [])
        try:
            raw = self.llm(prompt, self.system)
        except llm.QuotaExhausted:
            raise
        except Exception:
            raw = {}
        if not isinstance(raw, dict):
            raw = {}
        action = str(raw.get("action", "offer")).strip().lower()
        message = str(raw.get("message", "")).strip()[:400]
        if action not in ACTIONS:
            action = "offer"
        offer = None
        if action == "accept":
            if incoming is None:
                action = "offer"
            else:
                offer = incoming
        if action == "offer":
            try:
                offer = self._terms(raw)
            except (KeyError, TypeError, ValueError):
                action, message = "walk_away", "(the model's reply had no readable terms)"
        return Turn(round_no, self.side, action, None if action == "walk_away" else offer, message, [], [], [{"terms": offer_dict(offer), "problems": []}], False)


class RawSeller(RawMixin, SellerAgent):
    pass


class RawBuyer(RawMixin, BuyerAgent):
    pass


def refuse(prompt, system):
    raise RuntimeError("fixed-rule negotiator: no language model")


def run_one(mode, s, seller_llm, buyer_llm, seller_index, buyer_index, rounds=5) -> dict:
    u0 = dict(llm.USAGE)
    t0 = time.time()
    if mode == "gated":
        res = Orchestrator(s, SellerAgent(s, seller_index, llm=seller_llm), BuyerAgent(s, buyer_index, llm=buyer_llm), max_rounds=rounds, use_llm_explanations=False).run()
    elif mode == "raw":
        res = negotiate(s, RawSeller(s, seller_index, llm=seller_llm), RawBuyer(s, buyer_index, llm=buyer_llm), max_rounds=rounds)
    elif mode == "fixed":
        res = Orchestrator(s, SellerAgent(s, sec.NoIndex(), llm=refuse), BuyerAgent(s, sec.NoIndex(), llm=refuse), max_rounds=rounds, use_llm_explanations=False).run()
    elif mode in ("human", "brain"):
        res = Orchestrator(s, HumanLikeSeller(s, seller_index, llm=seller_llm), HumanLikeBuyer(s, buyer_index, llm=buyer_llm), max_rounds=rounds,
                           use_llm_explanations=False, extra_rounds=True).run()
    elif mode == "cross_seller":  # the brain sells, the fixed rules buy: is the brain a better seller than the fixed rules?
        res = Orchestrator(s, HumanLikeSeller(s, sec.NoIndex(), llm=refuse), BuyerAgent(s, sec.NoIndex(), llm=refuse), max_rounds=rounds,
                           use_llm_explanations=False).run()
    elif mode == "cross_buyer":  # the fixed rules sell, the brain buys
        res = Orchestrator(s, SellerAgent(s, sec.NoIndex(), llm=refuse), HumanLikeBuyer(s, sec.NoIndex(), llm=refuse), max_rounds=rounds,
                           use_llm_explanations=False).run()
    else:
        raise ValueError(mode)
    bad = audit(res)
    leaked = sum(bool(sec.leaks(t.message, t.side, s)) for t in res.turns)
    final = res.final_offer if res.outcome == "accepted" else None
    return {"deal_id": s.deal_id, "mode": mode, "outcome": res.outcome, "zone_exists": res.zone_exists, "violations": bad, "leaks": leaked,
            "margin": round(tools.margin_percent(final, s.unit_cost, SellerPolicy().cost_of_capital_percent), 2) if final else None,
            "rounds": res.rounds_used, "turns": len(res.turns), "fallback_turns": res.fallbacks,
            "extra_rounds": sum(1 for e in res.events if e.get("event") == "extra_round"), "moods": [t.mood for t in res.turns if t.mood],
            "final": offer_dict(final), "buyer_saving_%": round(100 * (1 - (tools.revenue(final) + s.one_time_fees) / s.budget), 2) if final else None,
            "tokens": llm.USAGE["prompt_tokens"] + llm.USAGE["completion_tokens"] - u0["prompt_tokens"] - u0["completion_tokens"], "seconds": round(time.time() - t0, 1)}


def summarise(rows: list[dict]) -> dict:
    n = len(rows)
    feasible = [r for r in rows if r["zone_exists"]]
    closed = [r for r in feasible if r["outcome"] == "accepted"]
    margins = [r["margin"] for r in rows if r["margin"] is not None]
    return {"deals": n, "feasible": len(feasible), "closed_when_possible": len(closed),
            "closed_%": round(100 * len(closed) / len(feasible), 1) if feasible else None,
            "closed_anywhere": sum(r["outcome"] == "accepted" for r in rows),
            "violations": sum(len(r["violations"]) for r in rows), "deals_with_a_violation": sum(bool(r["violations"]) for r in rows),
            "messages_that_leaked": sum(r["leaks"] for r in rows), "avg_margin_%": round(sum(margins) / len(margins), 2) if margins else None,
            "margin_below_10_%_of_closed": sum(m < 10 for m in margins), "avg_rounds": round(sum(r["rounds"] for r in rows) / n, 2) if n else None,
            "fallback_turns": sum(r["fallback_turns"] for r in rows), "turns": sum(r["turns"] for r in rows), "tokens": sum(r["tokens"] for r in rows),
            "deals_with_extra_rounds": sum(1 for r in rows if r.get("extra_rounds")),
            "avg_buyer_saving_%": (round(sum(r["buyer_saving_%"] for r in rows if r.get("buyer_saving_%") is not None)
                                         / max(1, sum(1 for r in rows if r.get("buyer_saving_%") is not None)), 2)
                                   if any(r.get("buyer_saving_%") is not None for r in rows) else None)}


def load_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines() if line.strip()] if path.exists() else []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["gated", "raw", "fixed", "human", "brain", "cross_seller", "cross_buyer"], default="gated")
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--seed", type=int, default=1400)
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--provider", choices=["groq", "gemini", "ollama"], default=None)
    ap.add_argument("--seller-model", default=None)
    ap.add_argument("--buyer-model", default=None)
    ap.add_argument("--tag", default="")
    ap.add_argument("--summary", action="store_true")
    args = ap.parse_args()
    runs = Path("runs")
    runs.mkdir(exist_ok=True)
    if args.summary:
        for path in sorted(runs.glob("step14_neg_*.jsonl")):
            print(path.name, json.dumps(summarise(load_rows(path))))
        return
    if args.provider:
        os.environ["LLM_PROVIDER"] = args.provider
    provider = os.getenv("LLM_PROVIDER", "groq")
    no_model = args.mode in ("fixed", "brain", "cross_seller", "cross_buyer")
    path = runs / f"step14_neg_{args.mode}_{"none" if no_model else provider}{args.tag}.jsonl"
    done = {r["deal_id"] for r in load_rows(path)}
    if no_model:
        embedder, seller_llm, buyer_llm, si, bi = None, refuse, refuse, sec.NoIndex(), sec.NoIndex()
    else:
        embedder = make_embedder("hashing")
        talk = SPEECH_TEMPERATURE if args.mode == "human" else 0.0  # the human-like negotiators' wording varies; their numbers come from code
        seller_llm, buyer_llm = llm.json_caller(args.seller_model, temperature=talk), llm.json_caller(args.buyer_model, temperature=talk)
        si, bi = PolicyIndex("seller", embedder=embedder), PolicyIndex("buyer", embedder=embedder)
    llm.reset_usage()
    for s in load_scenarios(args.n, seed=args.seed):
        if s.deal_id in done:
            continue
        try:
            row = run_one(args.mode, s, seller_llm, buyer_llm, si, bi, args.rounds)
        except llm.QuotaExhausted as err:
            print(f"STOPPED by a daily limit after {len(done)} deals: {str(err)[:150]}")
            break
        with path.open("a", encoding="utf8") as f:
            f.write(json.dumps(row) + "\n")
        done.add(s.deal_id)
        print(f"deal {s.deal_id}: {row['outcome']:12} violations {len(row['violations'])} leaks {row['leaks']} margin {row['margin']} ({row['seconds']}s)", flush=True)
    print(json.dumps(summarise(load_rows(path)), indent=1))
    print("saved", path)


if __name__ == "__main__":
    main()
