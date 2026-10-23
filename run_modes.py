"""Try the three negotiation modes in the terminal, with the real LLM.

    python run_modes.py --mode ai-ai                      # both sides are AI
    python run_modes.py --mode ai-human                   # AI seller, YOU are the buyer (type your moves)
    python run_modes.py --mode human-ai                   # YOU are the seller, AI buyer
    python run_modes.py --mode ai-human --auto-human      # a cooperative stand-in plays the human (no typing)
    python run_modes.py --mode ai-ai --take-over buyer:2  # the buyer is taken over by a human at round 2
    python run_modes.py --manager approve                 # a borderline offer is approved by the manager

Free plans cap the tokens per day for each model, so pick models with --seller-model / --buyer-model if one is used up.
"""
import argparse
import os

import llm
from agents import BuyerAgent, SellerAgent
from humans import auto_human, terminal_human
from negotiate import audit, format_transcript
from orchestrator import Orchestrator
from rag import PolicyIndex, make_embedder
from scenarios import load_scenarios


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["ai-ai", "ai-human", "human-ai"], default="ai-ai")
    ap.add_argument("--n", type=int, default=1)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--auto-human", action="store_true", help="a cooperative stand-in plays the human")
    ap.add_argument("--take-over", default="", help="e.g. buyer:2 means a human takes over the buyer at round 2")
    ap.add_argument("--manager", choices=["none", "approve", "reject", "ask"], default="none")
    ap.add_argument("--embeddings", default="hashing", help="hashing (fast), neural or hybrid")
    ap.add_argument("--provider", choices=["groq", "gemini", "ollama"], default=None,
                    help="which LLM provider to use (default: LLM_PROVIDER in .env)")
    ap.add_argument("--seller-model", default=os.getenv("GROQ_MODEL_SELLER") or None)
    ap.add_argument("--buyer-model", default=os.getenv("GROQ_MODEL_BUYER") or None)
    ap.add_argument("--explain-model", default=os.getenv("GROQ_MODEL_EXPLAIN") or None)
    ap.add_argument("--template-explanations", action="store_true", help="skip the LLM for Explain this deal")
    args = ap.parse_args()
    if args.provider:
        os.environ["LLM_PROVIDER"] = args.provider

    for model in dict.fromkeys([args.seller_model, args.buyer_model]):
        try:
            llm.ask("Reply with the single word OK.", temperature=0, model=model)
        except Exception as err:
            raise SystemExit(f"The LLM is not available ({type(err).__name__}: {str(err)[:200]}). "
                             "Run setup_env.py, or choose another model with --seller-model / --buyer-model.")

    human = auto_human if args.auto_human else terminal_human
    seller_mode, buyer_mode = args.mode.split("-")
    takeover = None
    if args.take_over:
        side, rnd = args.take_over.split(":")
        takeover = (side, int(rnd))

    def controller(side, round_no, mode, history):
        return "take_over" if takeover == (side, round_no) and mode == "ai" else None

    def manager(side, offer, note):
        who = "Sales Manager" if side == "seller" else "Finance Head"
        print(f"\n[{who}] is asked to decide:\n{note}")
        if args.manager == "approve":
            return True
        if args.manager == "reject":
            return False
        if args.manager == "ask":
            return input(f"[{who}] approve? (y/n) > ").strip().lower().startswith("y")
        return None

    embedder = make_embedder(args.embeddings)
    seller_idx, buyer_idx = PolicyIndex("seller", embedder=embedder), PolicyIndex("buyer", embedder=embedder)
    llm.reset_usage()
    for s in load_scenarios(args.n, seed=args.seed):
        try:
            result = Orchestrator(
                s, SellerAgent(s, seller_idx, llm=llm.json_caller(args.seller_model)),
                BuyerAgent(s, buyer_idx, llm=llm.json_caller(args.buyer_model)), seller_mode, buyer_mode, human, human,
                max_rounds=args.rounds, controller=controller if takeover else None,
                manager=manager if args.manager != "none" else None,
                explain_llm=llm.text_caller(args.explain_model or args.buyer_model),
                use_llm_explanations=not args.template_explanations,
            ).run()
        except llm.QuotaExhausted as err:
            raise SystemExit(f"STOPPED: a daily limit ran out. {str(err)[:200]}")
        print("\n" + format_transcript(result))
        for e in result.events:
            print(f"  event: round {e['round']} {e['side']} {e['event']}")
        print(f"Status: {result.status}")
        for side, ap_ in result.approvals.items():
            print(f"  {side}: health {ap_.health.color.upper()} -> {ap_.status}")
            print("    " + result.explanations[side].replace("\n", "\n    "))
        problems = audit(result)
        print("Audit: " + ("0 rule violations" if not problems else f"VIOLATIONS {problems}"))
    u = llm.USAGE
    print(f"\nLLM use: {u['calls']} calls, {u['prompt_tokens'] + u['completion_tokens']:,} tokens")


if __name__ == "__main__":
    main()
