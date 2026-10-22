"""Measure how often policy search finds the right rule, for each embedder.

Run:  python eval_rag.py
"""
from rag import HashingEmbedder, HybridEmbedder, NeuralEmbedder, PolicyIndex
from retrieval_questions import BUYER_QUESTIONS, SELLER_QUESTIONS, hit_rates

embedders = [HashingEmbedder()]
try:
    for cls in (NeuralEmbedder, HybridEmbedder):
        emb = cls()
        emb.embed(["warm up"])
        embedders.append(emb)
except Exception as err:
    print(f"(neural embeddings not available: {type(err).__name__}: {err})")

for emb in embedders:
    for side, questions in (("seller", SELLER_QUESTIONS), ("buyer", BUYER_QUESTIONS)):
        index = PolicyIndex(side, embedder=emb)
        rates, misses = hit_rates(index, questions)
        print(f"{emb.name:8} {side:6} top-1 {rates[1]:.0%}   top-3 {rates[3]:.0%}   ({len(questions)} questions)")
        for question, rule, found in misses:
            print(f"           missed top-3: {question!r} wanted {rule}, got {found}")
