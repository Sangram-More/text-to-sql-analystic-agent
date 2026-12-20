"""Golden retriever: finds the trusted questions most like a new one.

Uses BM25 (a classic keyword-search score) so it needs no embedding model or
API key. Two jobs:
- `similar()` picks few-shot examples for the prompt
- `best_match()` decides whether a question is close enough to a trusted one
  for the verifier to compare answers
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher

from t2s.golden.store import GoldenQuery, GoldenStore

_STOP = set(
    "a an the of in on for to and or is are was were be by with what which who whom how many much "
    "do does did list show me give please their there that this those these from at as it its".split()
)


def tokenize(text: str) -> list[str]:
    toks = re.findall(r"[a-z0-9]+", text.lower())
    return [t[:-1] if len(t) > 3 and t.endswith("s") else t for t in toks if t not in _STOP]


def text_similarity(a: str, b: str) -> float:
    """0..1 closeness of two questions: mean of token overlap and character similarity."""
    ta, tb = set(tokenize(a)), set(tokenize(b))
    jacc = len(ta & tb) / len(ta | tb) if ta | tb else 0.0
    seq = SequenceMatcher(None, " ".join(a.lower().split()), " ".join(b.lower().split())).ratio()
    return (jacc + seq) / 2


@dataclass
class Hit:
    query: GoldenQuery
    score: float


class GoldenRetriever:
    def __init__(self, store: GoldenStore, k1: float = 1.5, b: float = 0.75):
        self.store, self.k1, self.b = store, k1, b
        self._docs: dict[str, list[tuple[GoldenQuery, Counter, int]]] = {}
        self._df: dict[str, Counter] = {}
        self._avgdl: dict[str, float] = {}
        for q in store.queries:
            toks = tokenize(q.question + " " + q.evidence)
            self._docs.setdefault(q.db_id, []).append((q, Counter(toks), len(toks)))
        for db, docs in self._docs.items():
            df: Counter = Counter()
            for _, tf, _ in docs:
                df.update(tf.keys())
            self._df[db] = df
            self._avgdl[db] = sum(n for *_, n in docs) / max(len(docs), 1)

    def similar(self, question: str, db_id: str, k: int = 3, exclude_ids: set[str] | None = None) -> list[Hit]:
        docs = self._docs.get(db_id, [])
        if not docs:
            return []
        exclude_ids = exclude_ids or set()
        qtoks = tokenize(question)
        N, df, avgdl = len(docs), self._df[db_id], self._avgdl[db_id] or 1.0
        hits = []
        for q, tf, dl in docs:
            if q.id in exclude_ids:
                continue
            score = 0.0
            for t in qtoks:
                if t not in tf:
                    continue
                idf = math.log(1 + (N - df[t] + 0.5) / (df[t] + 0.5))
                f = tf[t]
                score += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / avgdl))
            if score > 0:
                hits.append(Hit(q, score))
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:k]

    def best_match(
        self, question: str, db_id: str, threshold: float = 0.85, exclude_ids: set[str] | None = None
    ) -> Hit | None:
        """The trusted query that asks the same thing, if one exists (score = text similarity)."""
        best = None
        for h in self.similar(question, db_id, k=10, exclude_ids=exclude_ids):
            sim = text_similarity(question, h.query.question)
            if sim >= threshold and (best is None or sim > best.score):
                best = Hit(h.query, sim)
        return best
