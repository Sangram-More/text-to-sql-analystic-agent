"""DuckDB backend (TPC-H). Opened read-only with file and network access turned off."""
from __future__ import annotations

import threading
from pathlib import Path

import duckdb

from t2s.db.base import Column, Database, ForeignKey, QueryError, TableInfo

# TPC-H ships without declared keys, so we describe the joins here.
TPCH_FOREIGN_KEYS: dict[str, list[tuple[str, str, str]]] = {
    "nation": [("n_regionkey", "region", "r_regionkey")],
    "customer": [("c_nationkey", "nation", "n_nationkey")],
    "supplier": [("s_nationkey", "nation", "n_nationkey")],
    "partsupp": [("ps_partkey", "part", "p_partkey"), ("ps_suppkey", "supplier", "s_suppkey")],
    "orders": [("o_custkey", "customer", "c_custkey")],
    "lineitem": [
        ("l_orderkey", "orders", "o_orderkey"),
        ("l_partkey", "part", "p_partkey"),
        ("l_suppkey", "supplier", "s_suppkey"),
    ],
}
TPCH_PRIMARY_KEYS = {
    "region": {"r_regionkey"}, "nation": {"n_nationkey"}, "customer": {"c_custkey"},
    "supplier": {"s_suppkey"}, "part": {"p_partkey"}, "orders": {"o_orderkey"},
    "partsupp": {"ps_partkey", "ps_suppkey"}, "lineitem": {"l_orderkey", "l_linenumber"},
}


def _classify(e: Exception) -> str:
    msg = str(e)
    if isinstance(e, duckdb.InterruptException) or "INTERRUPT" in msg.upper():
        return "timeout"
    if isinstance(e, duckdb.ParserException):
        return "syntax_error"
    return "execution_error"


class DuckDBDatabase(Database):
    dialect = "duckdb"

    def __init__(self, path: str | Path, name: str = "tpch", description: str = "", **kw):
        super().__init__(**kw)
        self.path = Path(path)
        self.name = name
        self.description = description
        if not self.path.exists():
            raise FileNotFoundError(f"DuckDB file not found: {self.path}")
        # Wall 2: read_only + no file/network access + config can't be changed back.
        self._con = duckdb.connect(
            str(self.path),
            read_only=True,
            config={"enable_external_access": False, "lock_configuration": True},
        )
        self._lock = threading.Lock()
        self._is_tpch = name == "tpch"

    def _cursor(self):
        with self._lock:  # creating cursors is not thread-safe; using them is
            return self._con.cursor()

    def list_tables(self) -> list[str]:
        rows = self._cursor().execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'main' ORDER BY table_name"
        ).fetchall()
        return [r[0] for r in rows]

    def describe_table(self, table: str, sample_values: int = 3) -> TableInfo:
        if table not in self.list_tables():
            raise QueryError(f"Unknown table: {table}")
        cur = self._cursor()
        info = cur.execute(
            "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
            "WHERE table_schema='main' AND table_name = ? ORDER BY ordinal_position",
            [table],
        ).fetchall()
        pks = TPCH_PRIMARY_KEYS.get(table, set()) if self._is_tpch else set()
        cols = [Column(n, t, n in pks, nullable == "YES") for n, t, nullable in info]
        if sample_values:
            for c in cols:
                vals = cur.execute(
                    f'SELECT DISTINCT "{c.name}" FROM "{table}" WHERE "{c.name}" IS NOT NULL LIMIT {int(sample_values)}'
                ).fetchall()
                c.samples = [v[0] for v in vals]
        count = cur.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        fks = [ForeignKey(*fk) for fk in TPCH_FOREIGN_KEYS.get(table, [])] if self._is_tpch else []
        return TableInfo(table, cols, count, fks)

    def _execute_raw(self, sql, fetch, timeout_s):
        cur = self._cursor()
        timer = threading.Timer(timeout_s, cur.interrupt)
        timer.start()
        try:
            cur.execute(sql)
            cols = [d[0] for d in cur.description] if cur.description else []
            rows = cur.fetchmany(fetch)
            return cols, [tuple(r) for r in rows]
        except duckdb.Error as e:
            kind = _classify(e)
            msg = f"Query timed out after {timeout_s:.0f}s." if kind == "timeout" else str(e)
            raise QueryError(msg, kind=kind) from e
        finally:
            timer.cancel()
            try:
                cur.close()
            except Exception:
                pass

    def close(self):
        self._con.close()
