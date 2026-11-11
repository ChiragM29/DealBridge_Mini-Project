"""Negotiation memory (B8): what the company remembers from past negotiations, shown to the Seller and Buyer agents.

The history is SIMULATED, because real negotiation records are confidential. Each customer and each vendor gets a hidden way of
negotiating (where a customer usually settles, how far above that it first asks, what it trades, how often a vendor delivers late), and its
past negotiations are drawn around that. Memory has something real to find, and an evaluation (eval_memory.py) can check how well it finds it.

  seller's memory  : earlier negotiations with the same customer
  buyer's memory   : earlier purchases from the same vendor

The negotiations are stored in ChromaDB like the policy handbooks. A search is limited to one customer or vendor, and ranked by how
much an earlier negotiation looks like the new one (same product, similar size). What comes back is added to the agent's prompt as background:
it can make an agent's choices better informed, but it cannot allow anything the rules forbid, because every offer still goes through the rule gate.
"""
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import mean, median

import chromadb
import numpy as np
from chromadb.config import Settings

from generate_data import ANCHOR_DATE, QTY_RANGE
from rag import HashingEmbedder
from rules import SellerPolicy

LEVERS = ("discount", "payment_days", "free_extras")
LEVER_WORDS = {"discount": "a bigger discount", "payment_days": "a longer payment period", "free_extras": "free extras"}
STUCK_WORDS = {"discount": "the discount", "payment_days": "the payment period", "free_extras": "the free extras"}


@dataclass(frozen=True)
class PastNegotiation:
    nid: int
    partner_kind: str  # "customer" (the seller's memory) or "vendor" (the buyer's memory)
    partner_id: int
    partner_name: str
    product_name: str
    qty: int
    day: str  # ISO date
    outcome: str  # "won" (a deal was made) or "lost"
    rounds: int
    first_ask: float  # the discount first asked for, in percent
    discount: float  # the final discount, or the last one on the table when it was lost
    advance: float
    payment_days: int
    lever: str  # what closed the deal, or what it stuck on
    late_days: float | None = None  # vendors only: how late the delivery was

    @property
    def note(self) -> str:
        what = f"{self.qty} x {self.product_name}"
        if self.outcome == "won":
            s = (f"{what}: asked {self.first_ask:g}% first, settled at {self.discount:g}% with {self.payment_days} days to pay after "
                 f"{_times(self.rounds, 'round')}, closed by {LEVER_WORDS[self.lever]}.")
        else:
            s = (f"{what}: asked {self.first_ask:g}% first; no deal after {_times(self.rounds, 'round')}, stuck on {STUCK_WORDS[self.lever]} "
                 f"({self.discount:g}% was the last discount on the table).")
        if self.late_days is not None:
            s += f" Delivered {_times(round(self.late_days), 'day')} late." if self.late_days >= 0.5 else " Delivered on time."
        return s

    def text(self) -> str:
        """The sentence that is stored and searched."""
        return f"{self.partner_name}, {self.day}. {self.outcome}. {self.note}"


# ------------------------------------------------------------------------------------------- the simulated history

def _half(x: float) -> float:
    return round(x * 2) / 2


def _g(x: float) -> str:
    """A number with at most one decimal and no trailing zeros: 6.875 -> 6.9, 7.0 -> 7."""
    return f"{x:.1f}".rstrip("0").rstrip(".")


def _times(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def generate_history(customers, vendors, products, seed: int = 42) -> list[PastNegotiation]:
    """Simulated past negotiations for every customer (as the seller remembers them) and every vendor (as the buyer remembers them).

    Hidden rules (the memory is meant to find these):
      customer: settles around a size-dependent discount plus its own offset (std 1.5); first asks 2 to 7 points higher; pays in 45 or 60 days;
                gets a deal closed mostly by one favourite lever; about one negotiation in four ends with no deal.
      vendor:   settles at a discount that grows when its unit cost is low; delivers late by a typical number of days that grows with its risk.
    """
    rng = np.random.default_rng(seed + 2000)
    product_names = list(products["name"])
    records: list[PastNegotiation] = []
    nid = 0
    advance_need = SellerPolicy().required_advance_percent

    def day(back_max: int) -> str:
        return (ANCHOR_DATE - timedelta(days=int(rng.integers(1, back_max)))).date().isoformat()

    for _, c in customers.iterrows():
        settle = float(np.clip({"micro": 6.0, "small": 8.0, "medium": 10.0}[c["size"]] + rng.normal(0, 1.5), 2.0, 11.0))
        gap = float(rng.uniform(2.0, 7.0))
        days_pref = int(rng.choice([45, 60], p=[0.4, 0.6]))
        favourite = str(rng.choice(LEVERS, p=[0.5, 0.3, 0.2]))
        low, high = QTY_RANGE[c["size"]]
        for _ in range(int(rng.poisson(7)) + 2):
            nid += 1
            lost = rng.random() < 0.25
            final = _half(float(np.clip(settle + rng.normal(0, 1.2), 0.0, 12.0)))
            ask = _half(min(final + gap + rng.normal(0, 1.0), 25.0))
            ask = max(ask, final)
            rounds = int(np.clip(round(1 + (ask - final) / 2.5 + rng.normal(0, 0.8)), 1, 5))
            lever = favourite if rng.random() < 0.75 else str(rng.choice(LEVERS))
            days = days_pref if rng.random() < 0.8 else int(rng.choice([45, 60]))
            adv = float(advance_need[c["risk_level"]] + rng.choice([0, 0, 5]))
            if lost:  # we held at a lower discount than it needed
                final = _half(max(0.0, final - float(rng.uniform(1.0, 3.0))))
            records.append(PastNegotiation(nid, "customer", int(c["customer_id"]), str(c["name"]), str(rng.choice(product_names)),
                                           int(rng.integers(low, high)), day(730), "lost" if lost else "won", rounds, ask, final, adv, days, lever))
    for _, v in vendors.iterrows():
        settle = float(np.clip(3.0 + (1.02 - float(v["cost_factor"])) * 40 + rng.normal(0, 1.0), 1.0, 11.0))
        late = {"low": 1.5, "medium": 5.0, "high": 11.0}[v["risk_level"]] * float(rng.uniform(0.6, 1.4))
        favourite = str(rng.choice(LEVERS, p=[0.5, 0.3, 0.2]))
        for _ in range(int(rng.integers(4, 10))):
            nid += 1
            lost = rng.random() < 0.2
            final = _half(float(np.clip(settle + rng.normal(0, 1.0), 0.0, 12.0)))
            ask = max(final, _half(min(final + float(rng.uniform(2, 6)), 25.0)))
            rounds = int(np.clip(round(1 + (ask - final) / 2.5 + rng.normal(0, 0.8)), 1, 5))
            lever = favourite if rng.random() < 0.7 else str(rng.choice(LEVERS))
            late_days = None if lost else round(max(0.0, float(rng.normal(late, 2.0))), 1)
            records.append(PastNegotiation(nid, "vendor", int(v["vendor_id"]), str(v["name"]), str(rng.choice(product_names)),
                                           int(rng.integers(5, 60)), day(730), "lost" if lost else "won", rounds, ask, final,
                                           float(rng.choice([0, 10, 20])), int(rng.choice([45, 60])), lever, late_days))
    return records


def load_history(data_dir: str = "data", seed: int = 42) -> list[PastNegotiation]:
    import pandas as pd

    return generate_history(pd.read_csv(f"{data_dir}/customers.csv"), pd.read_csv(f"{data_dir}/vendors.csv"),
                            pd.read_csv(f"{data_dir}/products.csv"), seed)


# --------------------------------------------------------------------------------------------------- the memory

def _fmt_day(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d %b %Y").lstrip("0")


class NegotiationMemory:
    """Past negotiations in a ChromaDB collection, searched one customer or vendor at a time.

    The default embedder is the offline word-based one (rag.HashingEmbedder): the sentences are short and about products and numbers, so the
    top result was the same product in every search that could have one with either embedder (eval_memory.py), and it builds in well under a
    second where the neural model needs most of a minute for the same 500 sentences."""

    def __init__(self, records: list[PastNegotiation], embedder=None, persist_dir: str | None = None):
        if not records:
            raise ValueError("a memory needs at least one record")
        self.records = list(records)
        self.by_id = {r.nid: r for r in self.records}
        self.embedder = embedder or HashingEmbedder()
        self.persistent = persist_dir is not None
        settings = Settings(anonymized_telemetry=False)
        self._client = chromadb.PersistentClient(path=persist_dir, settings=settings) if persist_dir else chromadb.EphemeralClient(settings=settings)
        self._name = f"negotiation_memory_{self.embedder.name}" + ("" if self.persistent else "_" + uuid.uuid4().hex[:8])
        self._collection = self._build()
        self._by_partner: dict = {}
        for r in self.records:
            self._by_partner.setdefault((r.partner_kind, r.partner_id), []).append(r)
        self._ids_by_name = {(r.partner_kind, r.partner_name): r.partner_id for r in self.records}

    def _build(self):
        try:
            self._client.delete_collection(self._name)
        except Exception:
            pass
        col = self._client.create_collection(self._name, embedding_function=None)
        for start in range(0, len(self.records), 200):  # ChromaDB limits the size of one call
            part = self.records[start:start + 200]
            col.add(ids=[str(r.nid) for r in part], documents=[r.text() for r in part],
                    metadatas=[{"partner_kind": r.partner_kind, "partner_id": r.partner_id, "outcome": r.outcome} for r in part],
                    embeddings=self.embedder.embed([r.text() for r in part]))
        return col

    # ---- looking things up
    def partner_id(self, kind: str, name: str) -> int | None:
        return self._ids_by_name.get((kind, name))

    def history(self, kind: str, partner_id: int) -> list[PastNegotiation]:
        """Everything remembered about one customer or vendor, newest first."""
        return sorted(self._by_partner.get((kind, partner_id), []), key=lambda r: r.day, reverse=True)

    def recall(self, kind: str, partner_id: int, query: str = "", k: int = 3) -> list[PastNegotiation]:
        """The k earlier negotiations with this customer or vendor that look most like the query (for example 'Business laptop, 12 units')."""
        known = self._by_partner.get((kind, partner_id), [])
        if not known:
            return []
        where = {"$and": [{"partner_kind": kind}, {"partner_id": partner_id}]}
        try:
            res = self._collection.query(query_embeddings=self.embedder.embed([query or kind]), n_results=len(known), where=where)
        except Exception:  # the in-memory collection went missing: rebuild once and retry
            self._collection = self._build()
            res = self._collection.query(query_embeddings=self.embedder.embed([query or kind]), n_results=len(known), where=where)
        # Every earlier negotiation with this partner is scored. A short query often shares its few words with several notes, and
        # the index returns equal scores in any order, so equal scores go newest first, then by id: the same query gives the same
        # notes on every run and after every restart (the Seller AI's briefing, and the demo's reuse of replies, depend on it).
        pairs = sorted(zip((int(i) for i in res["ids"][0]), res["distances"][0]), key=lambda p: p[0])
        pairs.sort(key=lambda p: self.by_id[p[0]].day, reverse=True)
        pairs.sort(key=lambda p: round(p[1], 6))  # 6 places: the index keeps float32, noise near 1e-7
        return [self.by_id[i] for i, _ in pairs[:k]]

    def profile(self, kind: str, partner_id: int, before: str | None = None) -> dict | None:
        """What the earlier negotiations add up to. before: use only negotiations dated before this ISO date (for honest testing)."""
        recs = [r for r in self._by_partner.get((kind, partner_id), []) if before is None or r.day < before]
        if not recs:
            return None
        won = [r for r in recs if r.outcome == "won"]
        out = {"n": len(recs), "won": len(won), "win_rate": len(won) / len(recs), "rounds": mean(r.rounds for r in recs),
               "first_ask_gap": mean(r.first_ask - r.discount for r in won) if won else None,
               "last_day": max(r.day for r in recs)}
        if won:
            ds = [r.discount for r in won]
            out.update(settle=mean(ds), settle_low=min(ds), settle_high=max(ds), days=int(median(r.payment_days for r in won)),
                       advance=median(r.advance for r in won),
                       lever=max(LEVERS, key=lambda lv: sum(r.lever == lv for r in won)))
            late = [r.late_days for r in won if r.late_days is not None]
            out["late_days"] = mean(late) if late else None
        return out

    # ---- what the agents read
    def seller_briefing(self, customer_name: str, product_name: str = "", qty: int | None = None) -> str:
        cid = self.partner_id("customer", customer_name)
        p = self.profile("customer", cid) if cid is not None else None
        if p is None:
            return "WHAT WE REMEMBER: we have no earlier negotiations with this customer."
        lines = [f"WHAT WE REMEMBER ABOUT THIS CUSTOMER (simulated history of {p['n']} earlier negotiations; it informs your choices but "
                 "changes nothing that is allowed, and you must never quote it back to the customer):"]
        if p["won"]:
            lines.append(f"- {p['won']} of {p['n']} ended in a deal. When they did, the discount was usually about {_g(p['settle'])}% "
                         f"(from {_g(p['settle_low'])}% to {_g(p['settle_high'])}%), payment in {p['days']} days and an advance of {_g(p['advance'])}%.")
            lines.append(f"- It usually opens by asking about {p['first_ask_gap']:.0f} points above where it settles, and deals with it most often close "
                         f"by {LEVER_WORDS[p['lever']]}.")
        else:
            lines.append(f"- None of its {p['n']} earlier negotiations ended in a deal.")
        recent = self.recall("customer", cid, f"{product_name} {qty or ''}".strip(), k=2)
        if recent:
            lines.append("- The most similar earlier negotiations:")
            lines += [f"    {_fmt_day(r.day)}, {r.note}" for r in recent]
        return "\n".join(lines)

    def buyer_briefing(self, vendor_id: int, product_name: str = "", qty: int | None = None) -> str:
        p = self.profile("vendor", vendor_id)
        if p is None:
            return "WHAT WE REMEMBER: we have not bought from this vendor before."
        lines = [f"WHAT WE REMEMBER ABOUT THIS VENDOR (simulated history of {p['n']} earlier negotiations; it informs your choices but "
                 "changes nothing that is allowed, and you must never quote it back to the vendor):"]
        if p["won"]:
            lines.append(f"- We bought {p['won']} of {p['n']} times. The discount was usually about {_g(p['settle'])}% "
                         f"(from {_g(p['settle_low'])}% to {_g(p['settle_high'])}%) with payment in {p['days']} days.")
            if p.get("late_days") is not None:
                lines.append(f"- Its deliveries were on average {_g(p['late_days'])} days late.")
        else:
            lines.append(f"- We never reached a deal in {p['n']} earlier negotiations.")
        recent = self.recall("vendor", vendor_id, f"{product_name} {qty or ''}".strip(), k=2)
        if recent:
            lines.append("- The most similar earlier purchases:")
            lines += [f"    {_fmt_day(r.day)}, {r.note}" for r in recent]
        return "\n".join(lines)
