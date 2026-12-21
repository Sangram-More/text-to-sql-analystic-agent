"""Metrics store: one row per question answered, in a small SQLite file.

This is the app's own writable file (metrics/metrics.sqlite). It is separate
from the datasets, which are only ever opened read-only.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path

from t2s.config import get_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id              TEXT PRIMARY KEY,
    ts              REAL NOT NULL,          -- unix time
    source          TEXT NOT NULL,          -- ui | api | mcp | eval | cli
    eval_run_id     TEXT,                   -- groups rows from one eval run
    db_id           TEXT NOT NULL,
    question        TEXT NOT NULL,
    sql             TEXT,
    provider        TEXT,
    model           TEXT,
    success         INTEGER NOT NULL,       -- SQL ran without error
    correct         INTEGER,                -- matched trusted result (NULL = unknown)
    verification    TEXT,                   -- verified | differs | unverified
    golden_id       TEXT,
    failure_type    TEXT NOT NULL,
    error           TEXT,
    attempts        INTEGER,
    input_tokens    INTEGER,
    output_tokens   INTEGER,
    cost_usd        REAL,
    latency_ms      REAL,
    row_count       INTEGER,
    difficulty      TEXT,
    extra           TEXT
);
CREATE INDEX IF NOT EXISTS runs_ts ON runs(ts);
CREATE INDEX IF NOT EXISTS runs_eval ON runs(eval_run_id);
"""

COLUMNS = [
    "id", "ts", "source", "eval_run_id", "db_id", "question", "sql", "provider", "model",
    "success", "correct", "verification", "golden_id", "failure_type", "error", "attempts",
    "input_tokens", "output_tokens", "cost_usd", "latency_ms", "row_count", "difficulty", "extra",
]


class MetricsStore:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path or get_settings().metrics_db)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._connect() as con:
            con.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        con.row_factory = sqlite3.Row
        return con

    def record(self, **row) -> str:
        row.setdefault("id", uuid.uuid4().hex)
        row.setdefault("ts", time.time())
        if isinstance(row.get("extra"), (dict, list)):
            row["extra"] = json.dumps(row["extra"], default=str)
        values = [row.get(c) for c in COLUMNS]
        with self._lock, self._connect() as con:
            con.execute(f"INSERT INTO runs ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})", values)
        return row["id"]

    def rows(self, where: str = "1=1", params: tuple = (), limit: int | None = None) -> list[dict]:
        sql = f"SELECT * FROM runs WHERE {where} ORDER BY ts DESC" + (f" LIMIT {int(limit)}" if limit else "")
        with self._connect() as con:
            return [dict(r) for r in con.execute(sql, params)]

    def summary(self, since_ts: float | None = None, eval_run_id: str | None = None, source: str | None = None) -> dict:
        """Headline numbers: accuracy, cost per query, latency and failure breakdown."""
        where, params = ["1=1"], []
        if since_ts:
            where.append("ts >= ?"), params.append(since_ts)
        if eval_run_id:
            where.append("eval_run_id = ?"), params.append(eval_run_id)
        if source:
            where.append("source = ?"), params.append(source)
        w = " AND ".join(where)
        with self._connect() as con:
            r = con.execute(
                f"""SELECT COUNT(*) n, SUM(success) ok, SUM(correct) correct, COUNT(correct) judged,
                           SUM(cost_usd) cost, AVG(cost_usd) avg_cost, AVG(latency_ms) avg_latency,
                           SUM(input_tokens) in_tok, SUM(output_tokens) out_tok
                    FROM runs WHERE {w}""",
                params,
            ).fetchone()
            lat = [x[0] for x in con.execute(f"SELECT latency_ms FROM runs WHERE {w} AND latency_ms IS NOT NULL ORDER BY latency_ms", params)]
            costs = [x[0] for x in con.execute(f"SELECT cost_usd FROM runs WHERE {w} AND cost_usd IS NOT NULL ORDER BY cost_usd", params)]
            failures = {
                row[0]: row[1]
                for row in con.execute(
                    f"SELECT failure_type, COUNT(*) FROM runs WHERE {w} AND failure_type != 'none' GROUP BY 1 ORDER BY 2 DESC",
                    params,
                )
            }
            verif = {
                row[0]: row[1]
                for row in con.execute(f"SELECT verification, COUNT(*) FROM runs WHERE {w} GROUP BY 1", params)
                if row[0]
            }
            by_model = [
                dict(row)
                for row in con.execute(
                    f"""SELECT provider, model, COUNT(*) n, AVG(success) success_rate,
                               AVG(correct) accuracy, AVG(cost_usd) avg_cost, AVG(latency_ms) avg_latency
                        FROM runs WHERE {w} GROUP BY provider, model ORDER BY n DESC""",
                    params,
                )
            ]
        n = r["n"] or 0

        def p95(xs):
            return xs[min(len(xs) - 1, int(round(0.95 * (len(xs) - 1))))] if xs else None

        return {
            "queries": n,
            "execution_success_rate": (r["ok"] or 0) / n if n else None,
            "execution_accuracy": (r["correct"] or 0) / r["judged"] if r["judged"] else None,
            "judged_queries": r["judged"] or 0,
            "total_cost_usd": round(r["cost"] or 0.0, 6),
            "avg_cost_usd": r["avg_cost"],
            "p95_cost_usd": p95(costs),
            "avg_latency_ms": r["avg_latency"],
            "p95_latency_ms": p95(lat),
            "input_tokens": r["in_tok"] or 0,
            "output_tokens": r["out_tok"] or 0,
            "failure_types": failures,
            "verification": verif,
            "by_model": by_model,
        }

    def eval_runs(self) -> list[dict]:
        with self._connect() as con:
            return [
                dict(r)
                for r in con.execute(
                    """SELECT eval_run_id, MIN(ts) started, COUNT(*) n, AVG(correct) accuracy,
                              SUM(cost_usd) cost, AVG(latency_ms) avg_latency, MAX(model) model, MAX(provider) provider
                       FROM runs WHERE eval_run_id IS NOT NULL GROUP BY eval_run_id ORDER BY started DESC"""
                )
            ]


_store: MetricsStore | None = None


def get_metrics_store() -> MetricsStore:
    global _store
    if _store is None:
        _store = MetricsStore()
    return _store
