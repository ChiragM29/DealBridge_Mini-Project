"""Test helpers: a fake LLM that replays scripted replies, and a stand-in for the policy index."""
from scenarios import Scenario


class StubIndex:
    """Stands in for PolicyIndex so agent tests need no vector database."""

    def search(self, query, k=3):
        return []


class ScriptedLLM:
    """Callable like llm.ask_json. Returns the scripted replies in order, then repeats the last one."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []

    def __call__(self, prompt, system):
        self.prompts.append(prompt)
        reply = self.replies[min(len(self.prompts) - 1, len(self.replies) - 1)]
        if isinstance(reply, Exception):
            raise reply
        return reply


def reply(action="offer", discount=8, advance=0, days=30, freebies=0, message="Here is our offer.", cited=None):
    return {"action": action, "discount_percent": discount, "advance_percent": advance, "payment_days": days,
            "freebies_cost": freebies, "cited_rules": cited or [], "message": message}


def scenario(**changes):
    base = dict(customer_name="Kaveri Tech", customer_risk="low", product_name="Business laptop", qty=10,
                list_price=60000.0, unit_cost=47000.0, budget=540000.0)
    base.update(changes)
    return Scenario(**base)
