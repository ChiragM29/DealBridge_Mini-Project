"""Policy search (RAG) with ChromaDB.

Each side has its own index built from its own handbook, so the Seller Agent can never
retrieve a buyer rule and the Buyer Agent can never retrieve a seller rule.

A handbook is split into blocks separated by blank lines. A block that starts with a rule
id ("S2." or "SG4.") becomes one chunk; headings and introductions are not indexed.
"""
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

import chromadb
from chromadb.config import Settings
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, HashingVectorizer

RULE_ID = re.compile(r"^((?:S|B)G?\d+)\.\s")
SECTION = re.compile(r"^[A-Z][A-Z &/()-]+$")


@dataclass(frozen=True)
class Chunk:
    rule_id: str  # e.g. "S2" or "BG4"
    side: str  # "seller" or "buyer"
    kind: str  # "rule" or "guidance"
    section: str
    text: str
    distance: float | None = None


def parse_policy(text: str, side: str) -> list[Chunk]:
    chunks, section = [], ""
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [ln.rstrip() for ln in block.strip().splitlines() if ln.strip()]
        if not lines:
            continue
        if len(lines) == 1 and SECTION.match(lines[0]):
            section = lines[0].title()
            continue
        m = RULE_ID.match(lines[0])
        if m:
            rid = m.group(1)
            kind = "guidance" if "G" in rid else "rule"
            chunks.append(Chunk(rid, side, kind, section, "\n".join(lines)))
    return chunks


# ------------------------------------------------------------------ embedders

def _tokens(text: str) -> list[str]:
    """Lowercase words with a crude stemmer, plus word pairs, for the offline embedder."""
    words = []
    for w in re.findall(r"[a-z]+", text.lower()):
        if w in ENGLISH_STOP_WORDS:
            continue
        for suffix in ("ments", "ment", "ings", "ing", "ed", "es", "s"):
            if w.endswith(suffix) and len(w) > len(suffix) + 2:
                w = w[: -len(suffix)]
                break
        words.append(w)
    return words + [f"{a}_{b}" for a, b in zip(words, words[1:])]


class HashingEmbedder:
    """Offline, deterministic bag-of-words vectors. No download, used for tests and as a fallback."""

    name = "hashing"

    def __init__(self, n_features: int = 2048):
        self._vec = HashingVectorizer(n_features=n_features, alternate_sign=False, norm="l2", analyzer=_tokens)

    def embed(self, texts: list[str]) -> list[list[float]]:
        return self._vec.transform(texts).toarray().tolist()


class NeuralEmbedder:
    """ChromaDB's default sentence model (MiniLM, ONNX). Downloads about 80 MB the first time."""

    name = "neural"

    def __init__(self):
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

        self._fn = DefaultEmbeddingFunction()

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [list(map(float, v)) for v in self._fn(texts)]


class HybridEmbedder:
    """Meaning (neural) plus exact words (hashing), joined into one vector.

    Both parts are unit length, so the distance ranks chunks by the average of the two similarities.
    On our 27 test questions this was never worse than either part alone.
    """

    name = "hybrid"

    def __init__(self):
        self._neural, self._hashing = NeuralEmbedder(), HashingEmbedder()

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [n + h for n, h in zip(self._neural.embed(texts), self._hashing.embed(texts))]


def make_embedder(kind: str | None = None):
    """kind: 'hashing', 'neural', 'hybrid' or 'auto' (hybrid if the neural model loads, otherwise hashing)."""
    kind = (kind or os.getenv("RAG_EMBEDDINGS", "auto")).lower()
    if kind == "hashing":
        return HashingEmbedder()
    if kind in ("neural", "hybrid"):
        emb = NeuralEmbedder() if kind == "neural" else HybridEmbedder()
        emb.embed(["warm up"])
        return emb
    try:
        emb = HybridEmbedder()
        emb.embed(["warm up"])
        return emb
    except Exception as err:  # no internet, blocked download, etc.
        print(f"[rag] neural embeddings unavailable ({type(err).__name__}); using offline hashing embeddings")
        return HashingEmbedder()


# ---------------------------------------------------------------------- index

class PolicyIndex:
    """One side's policy handbook, searchable by meaning."""

    def __init__(self, side: str, data_dir: str = "data", embedder=None, persist_dir: str | None = None):
        if side not in ("seller", "buyer"):
            raise ValueError("side must be 'seller' or 'buyer'")
        self.side = side
        path = Path(data_dir) / f"{side}_policy.txt"
        self.chunks = parse_policy(path.read_text(encoding="utf8"), side)
        if not self.chunks:
            raise ValueError(f"No rules found in {path}")
        self.by_id = {c.rule_id: c for c in self.chunks}
        self.embedder = embedder or make_embedder()
        self.persistent = persist_dir is not None
        self.rebuilds = 0  # how many times the index had to repair itself
        settings = Settings(anonymized_telemetry=False)
        self._client = (
            chromadb.PersistentClient(path=persist_dir, settings=settings)
            if persist_dir else chromadb.EphemeralClient(settings=settings)
        )
        self._collection = self._build()

    def _build(self):
        name = f"{self.side}_policy_{self.embedder.name}"
        if not self.persistent:  # in-memory clients share one process, so give each index its own collection
            name += "_" + uuid.uuid4().hex[:8]
        try:
            self._client.delete_collection(name)
        except Exception:
            pass
        col = self._client.create_collection(name, embedding_function=None)
        col.add(
            ids=[f"{c.side}-{c.rule_id}" for c in self.chunks],
            documents=[c.text for c in self.chunks],
            metadatas=[{"rule_id": c.rule_id, "kind": c.kind, "section": c.section} for c in self.chunks],
            embeddings=self.embedder.embed([c.text for c in self.chunks]),
        )
        return col

    def _query(self, query: str, k: int) -> dict:
        return self._collection.query(
            query_embeddings=self.embedder.embed([query]), n_results=min(k, len(self.chunks))
        )

    def _heal(self) -> None:
        """Rebuild the collection from the handbook. Used if the in-memory data ever goes missing."""
        self.rebuilds += 1
        self._collection = self._build()

    def count(self) -> int:
        """Number of rules stored (repairs the index first if it has lost them)."""
        try:
            if self._collection.count() == len(self.chunks):
                return len(self.chunks)
        except Exception:
            pass
        self._heal()
        return self._collection.count()

    def search(self, query: str, k: int = 3) -> list[Chunk]:
        """The k rules nearest to the query. Every rule is scored and equal scores go in rule order, so the same query always gives
        the same rules in the same order, in every run (the index itself may return equal scores in any order)."""
        try:
            res = self._query(query, len(self.chunks))
            if not res["ids"][0]:
                raise LookupError("empty result")
        except Exception:  # the collection vanished or came back empty: rebuild once and retry
            self._heal()
            res = self._query(query, len(self.chunks))
        found = sorted(zip((m["rule_id"] for m in res["metadatas"][0]), res["distances"][0]), key=lambda p: (round(p[1], 6), p[0]))  # 6 places: the index keeps float32, noise near 1e-7
        return [
            Chunk(self.by_id[rid].rule_id, self.side, self.by_id[rid].kind, self.by_id[rid].section, self.by_id[rid].text, dist)
            for rid, dist in found[:k]
        ]

    def get(self, rule_id: str) -> Chunk:
        return self.by_id[rule_id]
