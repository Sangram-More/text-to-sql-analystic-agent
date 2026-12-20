"""SQLite backend (the 11 BIRD databases).

Why not read these through DuckDB? BIRD's trusted SQL is written for SQLite.
DuckDB treats some things differently (for example `/` between two integers is
integer division in SQLite but not in DuckDB), so running BIRD's SQL in DuckDB
would mark correct answers wrong. Python's built-in sqlite3 needs no extra
install and opens the files read-only.
"""
from __future__ import annotations

import csv
import sqlite3
import time
from pathlib import Path

from t2s.db.base import Column, Database, ForeignKey, QueryError, TableInfo

# Defence in depth: the authorizer lets SQLite run only reads.
_ALLOWED_ACTIONS = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    getattr(sqlite3, "SQLITE_RECURSIVE", 33),
}


def _authorizer(action, arg1, arg2, db_name, trigger):
    if action == sqlite3.SQLITE_PRAGMA and arg1 in ("table_info", "foreign_key_list", "table_xinfo"):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_OK if action in _ALLOWED_ACTIONS else sqlite3.SQLITE_DENY


def _read_descriptions(folder: Path) -> dict[str, dict[str, str]]:
    """BIRD ships one CSV per table explaining each column. Returns {table: {column: text}}."""
    out: dict[str, dict[str, str]] = {}
    if not folder.is_dir():
        return out
    for f in folder.glob("*.csv"):
        table = f.stem.lower()
        cols: dict[str, str] = {}
        for enc in ("utf-8-sig", "latin-1"):
            try:
                with f.open(encoding=enc, newline="") as fh:
                    for row in csv.DictReader(fh):
                        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
                        name = row.get("original_column_name", "")
                        parts = [row.get("column_description", ""), row.get("value_description", "")]
                        text = " | ".join(p for p in parts if p and p.lower() != "nan")
                        if name and text:
                            cols[name.lower()] = text[:300]
                break
            except UnicodeDecodeError:
                cols = {}
        out[table] = cols
    return out


class SQLiteDatabase(Database):
    dialect = "sqlite"

    def __init__(self, path: str | Path, name: str | None = None, description: str = "", **kw):
        super().__init__(**kw)
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(f"SQLite file not found: {self.path}")
        self.name = name or self.path.stem
        self.description = description
        self._descriptions = _read_descriptions(self.path.parent / "database_description")

    def _connect(self) -> sqlite3.Connection:
        uri = f"{self.path.resolve().as_uri()}?mode=ro"
        con = sqlite3.connect(uri, uri=True, check_same_thread=False)
        con.text_factory = lambda b: b.decode("utf-8", errors="replace")
        return con

    def list_tables(self) -> list[str]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        return [r[0] for r in rows]

    def describe_table(self, table: str, sample_values: int = 3) -> TableInfo:
        if table not in self.list_tables():
            raise QueryError(f"Unknown table: {table}")
        q = table.replace('"', '""')
        descs = self._descriptions.get(table.lower(), {})
        with self._connect() as con:
            info = con.execute(f'PRAGMA table_info("{q}")').fetchall()
            cols = [
                Column(r[1], r[2] or "ANY", bool(r[5]), not r[3], descs.get(r[1].lower()))
                for r in info
            ]
            if sample_values:
                for c in cols:
                    cq = c.name.replace('"', '""')
                    vals = con.execute(
                        f'SELECT DISTINCT "{cq}" FROM "{q}" WHERE "{cq}" IS NOT NULL LIMIT {int(sample_values)}'
                    ).fetchall()
                    c.samples = [v[0] if not isinstance(v[0], str) else v[0][:60] for v in vals]
            fks = [ForeignKey(r[3], r[2], r[4] or "") for r in con.execute(f'PRAGMA foreign_key_list("{q}")')]
            count = con.execute(f'SELECT COUNT(*) FROM "{q}"').fetchone()[0]
        return TableInfo(table, cols, count, fks)

    def _execute_raw(self, sql, fetch, timeout_s):
        con = self._connect()
        deadline = time.monotonic() + timeout_s
        timed_out = {"v": False}

        def progress():
            if time.monotonic() > deadline:
                timed_out["v"] = True
                return 1  # non-zero aborts the query
            return 0

        con.set_progress_handler(progress, 10_000)
        con.set_authorizer(_authorizer)
        try:
            cur = con.execute(sql)
            cols = [d[0] for d in cur.description] if cur.description else []
            rows = cur.fetchmany(fetch)
            return cols, [tuple(r) for r in rows]
        except sqlite3.Error as e:
            if timed_out["v"]:
                raise QueryError(f"Query timed out after {timeout_s:.0f}s.", kind="timeout") from e
            kind = "syntax_error" if "syntax error" in str(e).lower() else "execution_error"
            raise QueryError(str(e), kind=kind) from e
        finally:
            con.close()
