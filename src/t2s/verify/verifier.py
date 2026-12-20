"""Verifier: compares the agent's result with a trusted query's result.

Comparison ignores row order (unless the trusted query says order matters),
treats numbers that differ only by rounding as equal, and ignores column names.
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from t2s.db.base import Database, QueryError, QueryResult
from t2s.golden.retriever import GoldenRetriever
from t2s.golden.store import GoldenQuery


class VerifyStatus(str, Enum):
    VERIFIED = "verified"  # matches a trusted query's result
    DIFFERS = "differs"  # a trusted query exists and its result is different
    UNVERIFIED = "unverified"  # no trusted query asks this question


@dataclass
class Verification:
    status: VerifyStatus
    golden_id: str | None = None
    golden_question: str | None = None
    golden_sql: str | None = None
    similarity: float | None = None
    detail: str = ""

    def to_dict(self) -> dict:
        return {
            "status": self.status.value,
            "golden_id": self.golden_id,
            "golden_question": self.golden_question,
            "golden_sql": self.golden_sql,
            "similarity": None if self.similarity is None else round(self.similarity, 3),
            "detail": self.detail,
        }


def _norm(v):
    """Numbers become floats, dates become ISO text, everything else text."""
    if v is None:
        return None
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float, Decimal)):
        f = float(v)
        return "NaN" if math.isnan(f) else f
    if isinstance(v, (dt.date, dt.datetime, dt.time)):
        return v.isoformat()
    if isinstance(v, bytes):
        return v.hex()
    s = str(v).strip()
    try:  # a number stored as text on one side and as a number on the other
        return float(s)
    except ValueError:
        return s


def _sort_key(v):
    if v is None:
        return (0, "")
    if isinstance(v, float):
        return (1, f"{v:.2f}")
    return (2, str(v))


def _values_equal(a, b, rel_tol: float, abs_tol: float) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=rel_tol, abs_tol=abs_tol)
    return a == b


def results_match(
    a_rows: list[tuple],
    b_rows: list[tuple],
    order_matters: bool = False,
    ignore_column_order: bool = True,
    rel_tol: float = 1e-6,
    abs_tol: float = 0.005,
) -> bool:
    """True if two result sets hold the same data.

    Numbers match when they are equal after rounding to 2 decimals (abs_tol) or
    within a tiny relative difference (rel_tol), so ROUND(x, 2) vs x still matches.
    """
    if len(a_rows) != len(b_rows):
        return False

    def norm_row(r):
        vals = [_norm(v) for v in r]
        return sorted(vals, key=_sort_key) if ignore_column_order else vals

    a = [norm_row(r) for r in a_rows]
    b = [norm_row(r) for r in b_rows]
    if not order_matters:
        a.sort(key=lambda r: [_sort_key(v) for v in r])
        b.sort(key=lambda r: [_sort_key(v) for v in r])
    for ra, rb in zip(a, b):
        if len(ra) != len(rb):
            return False
        if not all(_values_equal(x, y, rel_tol, abs_tol) for x, y in zip(ra, rb)):
            return False
    return True


def bird_match(pred_rows: list[tuple], gold_rows: list[tuple]) -> bool:
    """BIRD's official rule: the two results are equal as sets of rows."""
    return set(map(tuple, pred_rows)) == set(map(tuple, gold_rows))


class Verifier:
    def __init__(self, retriever: GoldenRetriever, threshold: float = 0.85, max_rows: int = 100_000):
        self.retriever = retriever
        self.threshold = threshold
        self.max_rows = max_rows

    def find_trusted(self, question: str, db_id: str, exclude_ids: set[str] | None = None) -> GoldenQuery | None:
        hit = self.retriever.best_match(question, db_id, self.threshold, exclude_ids)
        return hit.query if hit else None

    def verify(
        self, question: str, db: Database, result: QueryResult, exclude_ids: set[str] | None = None
    ) -> Verification:
        hit = self.retriever.best_match(question, db.name, self.threshold, exclude_ids)
        if hit is None:
            return Verification(VerifyStatus.UNVERIFIED, detail="No trusted query matches this question.")
        g = hit.query
        base = dict(golden_id=g.id, golden_question=g.question, golden_sql=g.sql, similarity=hit.score)
        try:
            gold = db.execute(g.sql, max_rows=self.max_rows)
        except QueryError as e:
            return Verification(VerifyStatus.UNVERIFIED, detail=f"Trusted query failed: {e}", **base)
        if result.truncated or gold.truncated:
            return Verification(VerifyStatus.UNVERIFIED, detail="Result too large to compare.", **base)
        if results_match(result.rows, gold.rows, order_matters=g.order_matters):
            return Verification(VerifyStatus.VERIFIED, detail="Same result as the trusted query.", **base)
        return Verification(
            VerifyStatus.DIFFERS,
            detail=f"Trusted query returned {len(gold.rows)} rows; this answer returned {len(result.rows)}.",
            **base,
        )
