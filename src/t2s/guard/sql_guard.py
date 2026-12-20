"""SQL guard: the first of two safety walls.

Every query passes through `check_sql` before it reaches a database, whether it
came from the agent or straight from an MCP `run_sql` call. It allows exactly
one read-only statement (SELECT, WITH ... SELECT, or UNION/INTERSECT/EXCEPT of
selects), blocks functions that touch files or the network, and adds a LIMIT
when there is none.

The second wall is the read-only connection in `t2s.db`: even if something
slipped past this parser, the database itself refuses writes.
"""
from __future__ import annotations

from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

# Roots we accept. A WITH clause hangs off the Select/Union in sqlglot.
_ALLOWED_ROOTS = (exp.Select, exp.Union, exp.Intersect, exp.Except, exp.Subquery)

# Statement types that must never appear anywhere in the tree.
_FORBIDDEN_NODES = tuple(
    getattr(exp, name)
    for name in (
        "Insert", "Update", "Delete", "Drop", "Create", "Alter", "AlterTable",
        "Merge", "TruncateTable", "Command", "Copy", "Attach", "Detach",
        "Pragma", "Set", "Use", "Grant", "Revoke", "Transaction", "Commit",
        "Rollback", "Install", "Load", "Export", "Into",
    )
    if hasattr(exp, name)
)

# Functions that read files, reach the network, change state or stall the server.
_FORBIDDEN_FUNCS = {
    # DuckDB file / network readers
    "read_csv", "read_csv_auto", "read_parquet", "read_json", "read_json_auto",
    "read_json_objects", "read_ndjson", "read_ndjson_auto", "read_text", "read_blob",
    "read_xlsx", "glob", "parquet_scan", "parquet_metadata", "parquet_schema",
    "sqlite_scan", "sqlite_attach", "postgres_scan", "postgres_attach", "mysql_scan",
    "iceberg_scan", "delta_scan", "query", "query_table", "httpfs",
    "readcsv", "readparquet", "readjson",
    # SQLite
    "load_extension", "readfile", "writefile", "edit", "fts3_tokenizer",
    # Postgres
    "pg_read_file", "pg_read_binary_file", "pg_ls_dir", "pg_stat_file",
    "lo_import", "lo_export", "pg_sleep", "dblink", "dblink_exec",
    "pg_terminate_backend", "pg_cancel_backend", "set_config",
}


@dataclass
class GuardResult:
    ok: bool
    sql: str  # the SQL to execute (with a LIMIT added if needed)
    reason: str | None = None
    limit_added: bool = False


def _func_name(node: exp.Expression) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.name).lower()
    return node.sql_name().lower() if hasattr(node, "sql_name") else type(node).__name__.lower()


def check_sql(sql: str, dialect: str = "duckdb", max_rows: int | None = 1000) -> GuardResult:
    """Validate one SQL string. Returns ok=False with a plain reason when rejected."""
    if not sql or not sql.strip():
        return GuardResult(False, sql, "Empty query.")

    text = sql.strip()
    try:
        statements = [s for s in sqlglot.parse(text, read=dialect) if s is not None]
    except ParseError as e:
        return GuardResult(False, sql, f"Could not parse SQL: {str(e).splitlines()[0]}")
    except Exception as e:  # sqlglot can raise TokenError and friends
        return GuardResult(False, sql, f"Could not parse SQL: {e}")

    if len(statements) != 1:
        return GuardResult(False, sql, f"Only one statement is allowed, got {len(statements)}.")
    tree = statements[0]

    if not isinstance(tree, _ALLOWED_ROOTS):
        return GuardResult(
            False, sql, f"Only SELECT queries are allowed, got {type(tree).__name__.upper()}."
        )

    for node in tree.walk():
        if isinstance(node, _FORBIDDEN_NODES):
            return GuardResult(False, sql, f"{type(node).__name__.upper()} is not allowed.")
        if isinstance(node, exp.Func):
            name = _func_name(node)
            if name in _FORBIDDEN_FUNCS or name.startswith(("read_", "pg_read", "pg_ls")):
                return GuardResult(False, sql, f"Function {name}() is not allowed.")
        if isinstance(node, exp.Table):
            # DuckDB lets you query a file directly: SELECT * FROM 'x.csv'
            ident = node.this
            raw = ident.name if ident is not None else ""
            if isinstance(ident, exp.Literal) or any(c in raw for c in ("/", "\\", "://")) or raw.lower().endswith(
                (".csv", ".parquet", ".json", ".db", ".duckdb", ".sqlite", ".xlsx", ".txt")
            ):
                return GuardResult(False, sql, f"Reading files ({raw!r}) is not allowed.")

    # Strip one trailing semicolon so a LIMIT can be appended.
    body = text[:-1].rstrip() if text.endswith(";") else text
    if max_rows is not None and tree.args.get("limit") is None:
        # Newline first, in case the query ends with a -- comment.
        return GuardResult(True, f"{body}\nLIMIT {int(max_rows)}", limit_added=True)
    return GuardResult(True, body)
