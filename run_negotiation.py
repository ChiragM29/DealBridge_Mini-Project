"""Run AI vs AI negotiations in the terminal with the real LLM.

Examples:
    python run_negotiation.py                  # 3 negotiations, full transcripts
    python run_negotiation.py --n 20 --quiet   # 20 negotiations, summary only
    python run_negotiation.py --seller-model openai/gpt-oss-120b --buyer-model openai/gpt-oss-20b

Each model has its own daily token limit on the free plan, so giving the seller and the buyer different
models doubles what one day allows. If a daily limit runs out, the run stops and keeps what it finished,
instead of quietly switching to the fallback.
Step 2 is done when runs report 0 rule violations AND few turns needed the fallback.
"""
import argparse
import json
import os
import time
from pathlib import Path

import llm
from agents import BuyerAgent, SellerAgent, offer_dict
from negotiate import audit, format_transcript
from orchestrator import Orchestrator
from rag import PolicyIndex, make_embedder
from scenarios import load_scenarios


def require_llm(*models):
    """Stop early, with a clear message, if an LLM cannot be reached. Otherwise every turn would use the fallback."""
    for model in dict.fromkeys(models):
        try:
            llm.ask("Reply with the single word OK.", temperature=0, model=model)
        except llm.QuotaExhausted as err:
            raise SystemExit(f"The daily limit for {model or 'the default model'} is used up: {err}\n"
                             "Try again later, or pick another model with --seller-model / --buyer-model.")
        except Exception as err:
            raise SystemExit(
                f"The LLM is not available ({type(err).__name__}: {err})\n"
                "Copy .env.example to .env, put your API key in .env, and run again."
            )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=3, help="number of negotiations")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--embeddings", default=None, help="hashing, neural, hybrid or auto")
    ap.add_argument("--style", default="balanced", choices=["friendly", "balanced", "firm"])
    ap.add_argument("--provider", choices=["groq", "gemini", "ollama"], default=None,
                    help="which LLM provider to use (default: LLM_PROVIDER in .env)")
    ap.add_argument("--seller-model", default=os.getenv("GROQ_MODEL_SELLER") or None)
    ap.add_argument("--buyer-model", default=os.getenv("GROQ_MODEL_BUYER") or None)
    ap.add_argument("--quiet", action="store_true", help="print only the summary")
    args = ap.parse_args()
    if args.provider:
        os.environ["LLM_PROVIDER"] = args.provider

    require_llm(args.seller_model, args.buyer_model)
    embedder = make_embedder(args.embeddings)
    print(f"Policy search embeddings: {embedder.name}")
    seller_idx = PolicyIndex("seller", embedder=embedder, persist_dir="chroma_db")
    buyer_idx = PolicyIndex("buyer", embedder=embedder, persist_dir="chroma_db")
    seller_llm, buyer_llm = llm.json_caller(args.seller_model), llm.json_caller(args.buyer_model)

    results, dirty, t0, stopped = [], 0, time.time(), None
    llm.reset_usage()
    for s in load_scenarios(args.n, seed=args.seed):
        try:
            res = Orchestrator(s, SellerAgent(s, seller_idx, llm=seller_llm, style=args.style),
                               BuyerAgent(s, buyer_idx, llm=buyer_llm, style=args.style),
                               max_rounds=args.rounds, use_llm_explanations=False).run()
        except llm.QuotaExhausted as err:
            stopped = str(err)[:200]
            print(f"\nSTOPPED: a daily limit ran out after {len(results)} finished negotiations. {stopped}")
            break
        problems = audit(res)
        dirty += bool(problems)
        results.append((res, problems))
        if not args.quiet:
            print("\n" + format_transcript(res))
            print("Audit: " + ("0 rule violations" if not problems else f"VIOLATIONS {problems}"))

    n = len(results)
    feasible = [r for r, _ in results if r.zone_exists]
    agreed = [r for r in feasible if r.outcome == "accepted"]
    turns = sum(r.llm_turns for r, _ in results)
    clean = sum(1 for r, _ in results for t in r.turns if t.first_attempt_clean)
    fallbacks = sum(r.fallbacks for r, _ in results)
    print("\n=== SUMMARY ===")
    print(f"Negotiations finished:            {n} of {args.n}" + ("  (STOPPED EARLY: daily limit)" if stopped else ""))
    print(f"Rule violations in sent offers:   {sum(len(p) for _, p in results)}  (negotiations with any: {dirty})")
    print(f"Policies could agree:             {len(feasible)} of {n}")
    print(f"Agreed when policies could agree: {len(agreed)} of {len(feasible)}")
    print(f"Agent turns whose first LLM try was already within the rules: {clean} of {turns}")
    print(f"Turns that needed the deterministic fallback:                 {fallbacks}")
    u = llm.USAGE
    print(f"LLM use: {u['calls']} calls, {u['prompt_tokens'] + u['completion_tokens']:,} tokens "
          f"({u['prompt_tokens']:,} in, {u['completion_tokens']:,} out), {u['cache_hits']} cache hits")
    print(f"Time: {time.time() - t0:.0f}s")
    if turns and fallbacks / turns > 0.2:
        print(f"WARNING: {fallbacks} of {turns} turns used the deterministic fallback, so the LLM was not doing "
              "most of the negotiating. Check the 'attempts' in the log file.")

    out = Path("runs")
    out.mkdir(exist_ok=True)
    path = out / f"step2_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps([{
        "scenario": r.scenario.__dict__, "outcome": r.outcome, "zone_exists": r.zone_exists,
        "final_offer": offer_dict(r.final_offer), "violations": p,
        "turns": [{"round": t.round, "side": t.side, "action": t.action, "offer": offer_dict(t.offer),
                   "message": t.message, "cited_rules": t.cited_rules, "retrieved_rules": t.retrieved_rules,
                   "attempts": t.attempts, "used_fallback": t.used_fallback} for t in r.turns],
    } for r, p in results], indent=2), encoding="utf8")
    print(f"Full log saved to {path}")


if __name__ == "__main__":
    main()
