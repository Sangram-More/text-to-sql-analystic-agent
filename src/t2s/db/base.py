"""The common interface every database backend implements.

The agent, API and MCP server only ever talk to `Database`, so adding a backend
(Postgres, Snowflake, ...) means writing one new subclass.
"""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from t2s.guard.sql_guard import check_sql


class QueryError(Exception):
    """The query was rejected by the guard or failed in the database."""

    def __init__(self, message: str, kind: str = "execution_error"):
        super().__init__(message)
        self.kind = kind  # guard_rejected | syntax_error | execution_error | timeout


@dataclass
class Column:
    name: str
    type: str
    primary_key: bool = False
    nullable: bool = True
    description: str | None = None
    samples: list[Any] = field(default_factory=list)


@dataclass
class ForeignKey:
    column: str
    ref_table: str
    ref_column: str


@dataclass
class TableInfo:
    name: str
    columns: list[Column]
    row_count: int | None = None
    foreign_keys: list[ForeignKey] = field(default_factory=list)
    description: str | None = None


@dataclass
class QueryResult:
    sql: str  # the SQL that actually ran (after the guard)
    columns: list[str]
    rows: list[tuple]
    elapsed_ms: float
    truncated: bool = False  # more rows existed than were returned

    def to_dict(self, max_rows: int | None = None) -> dict:
        rows = self.rows if max_rows is None else self.rows[:max_rows]
        return {
            "sql": self.sql,
            "columns": self.columns,
            "rows": [[_jsonable(v) for v in r] for r in rows],
            "row_count": len(self.rows),
            "truncated": self.truncated,
            "elapsed_ms": round(self.elapsed_ms, 1),
        }


def _jsonable(v: Any) -> Any:
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, bytes):
        return v.hex()
    try:
        return float(v)  # Decimal
    except (TypeError, ValueError):
        return str(v)  # dates, times, UUIDs, ...


class Database(ABC):
    """A read-only database. Subclasses must open connections read-only."""

    name: str
    dialect: str  # sqlglot dialect name: duckdb | sqlite | postgres
    description: str = ""

    def __init__(self, max_rows: int = 1000, timeout_s: float = 30.0):
        self.max_rows = max_rows
        self.timeout_s = timeout_s

    # ---- schema --------------------------------------------------------------
    @abstractmethod
    def list_tables(self) -> list[str]: ...

    @abstractmethod
    def describe_table(self, table: str, sample_values: int = 3) -> TableInfo: ...

    # ---- execution -----------------------------------------------------------
    @abstractmethod
    def _execute_raw(self, sql: str, fetch: int, timeout_s: float) -> tuple[list[str], list[tuple]]:
        """Run already-guarded SQL on a read-only connection; fetch at most `fetch` rows."""

    def execute(self, sql: str, max_rows: int | None = None, timeout_s: float | None = None) -> QueryResult:
        """Guard, then run. Raises QueryError on rejection, failure or timeout."""
        limit = self.max_rows if max_rows is None else max_rows
        # The guard adds LIMIT limit+1 when there is none, so we can tell if rows were cut off.
        guard = check_sql(sql, dialect=self.dialect, max_rows=limit + 1)
        if not guard.ok:
            raise QueryError(guard.reason or "Rejected by SQL guard.", kind="guard_rejected")
        start = time.perf_counter()
        cols, rows = self._execute_raw(guard.sql, limit + 1, timeout_s or self.timeout_s)
        elapsed = (time.perf_counter() - start) * 1000
        truncated = len(rows) > limit
        return QueryResult(guard.sql, cols, rows[:limit], elapsed, truncated)

    def close(self) -> None:  # pragma: no cover - optional
        pass
