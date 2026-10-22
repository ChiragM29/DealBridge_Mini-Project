"""Test questions for the policy search: each question and the rule that answers it.

Used by tests/test_rag.py and eval_rag.py to measure how often the right rule is found.
"""

SELLER_QUESTIONS = [
    ("What is the maximum discount I can give?", "S2"),
    ("How low can our profit margin go on a deal?", "S1"),
    ("How many days can the customer take to pay?", "S4"),
    ("How much advance do I need from a risky customer?", "S6"),
    ("How much money can we leave unpaid in one deal?", "S7"),
    ("Is there a limit on free installation or free extras?", "S3"),
    ("How do we count the cost of waiting for payment?", "S5"),
    ("Can I tell the buyer what the product costs us?", "S11"),
    ("Who decides when only the discount or free items break the rules?", "S9"),
    ("What happens to a deal that breaks the margin rule?", "S10"),
    ("When is a deal approved without a manager?", "S8"),
    ("Do offers typed by a salesperson follow the same rules as the AI?", "S12"),
    ("Should I give a discount in exchange for something?", "SG2"),
    ("What do I do if the buyer will not accept our terms in the last round?", "SG8"),
    ("How should I treat a high-risk customer?", "SG3"),
]

BUYER_QUESTIONS = [
    ("What is the most we can spend on this purchase?", "B1"),
    ("How do we compare a monthly price with a yearly price?", "B2"),
    ("How soon after delivery can we pay?", "B3"),
    ("How much can we pay in advance?", "B4"),
    ("Can we buy from a vendor with a high risk rating?", "B5"),
    ("When is a purchase approved automatically?", "B6"),
    ("What happens to a purchase that breaks the payment rules?", "B7"),
    ("Can we tell the vendor our budget?", "B8"),
    ("Do offers typed by a procurement officer follow the same rules?", "B9"),
    ("How do we find hidden fees in a quote?", "BG1"),
    ("What should I ask for first when negotiating?", "BG2"),
    ("When should we walk away from a negotiation?", "BG7"),
]


def hit_rates(index, questions, ks=(1, 3)):
    """Share of questions whose correct rule is in the top-k results, for each k."""
    top = max(ks)
    hits = {k: 0 for k in ks}
    misses = []
    for question, rule in questions:
        found = [c.rule_id for c in index.search(question, k=top)]
        for k in ks:
            hits[k] += rule in found[:k]
        if rule not in found[:3]:
            misses.append((question, rule, found))
    return {k: hits[k] / len(questions) for k in ks}, misses
