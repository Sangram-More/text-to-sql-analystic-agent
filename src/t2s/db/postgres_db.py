"""Optional Postgres backend. Install with `pip install -e .[postgres]` and set POSTGRES_DSN.

Use a database user that only has SELECT rights. On top of that, every session
is set read-only with a statement timeout.
"""
from __future__ import annotations

from t2s.db.base import Column, Database, ForeignKey, QueryError, TableInfo


class PostgresDatabase(Database):
    dialect = "postgres"

    def __init__(self, dsn: str, name: str = "postgres", schema: str = "public", description: str = "", **kw):
        super().__init__(**kw)
        try:
            import psycopg  # noqa: F401
        except ImportError as e:  # pragma: no cover
            raise ImportError("Postgres support needs: pip install -e .[postgres]") from e
        self.dsn, self.name, self.schema, self.description = dsn, name, schema, description

    def _connect(self, timeout_s: float):
        import psycopg

        con = psycopg.connect(self.dsn, autocommit=False)
        con.read_only = True  # every transaction is READ ONLY
        with con.cursor() as cur:
            cur.execute(f"SET statement_timeout = {int(timeout_s * 1000)}")
        return con

    def list_tables(self) -> list[str]:
        with self._connect(self.timeout_s) as con, con.cursor() as cur:
            cur.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema=%s ORDER BY 1",
                [self.schema],
            )
            return [r[0] for r in cur.fetchall()]

    def describe_table(self, table: str, sample_values: int = 3) -> TableInfo:
        if table not in self.list_tables():
            raise QueryError(f"Unknown table: {table}")
        with self._connect(self.timeout_s) as con, con.cursor() as cur:
            cur.execute(
                "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
                "WHERE table_schema=%s AND table_name=%s ORDER BY ordinal_position",
                [self.schema, table],
            )
            cols = [Column(n, t, False, nl == "YES") for n, t, nl in cur.fetchall()]
            cur.execute(
                """SELECT kcu.column_name, ccu.table_name, ccu.column_name
                   FROM information_schema.table_constraints tc
                   JOIN information_schema.key_column_usage kcu ON tc.constraint_name = kcu.constraint_name
                   JOIN information_schema.constraint_column_usage ccu ON tc.constraint_name = ccu.constraint_name
                   WHERE tc.constraint_type='FOREIGN KEY' AND tc.table_name=%s""",
                [table],
            )
            fks = [ForeignKey(*r) for r in cur.fetchall()]
            for c in cols if sample_values else []:
                cur.execute(
                    f'SELECT DISTINCT "{c.name}" FROM "{self.schema}"."{table}" '
                    f'WHERE "{c.name}" IS NOT NULL LIMIT {int(sample_values)}'
                )
                c.samples = [r[0] for r in cur.fetchall()]
            cur.execute(f'SELECT COUNT(*) FROM "{self.schema}"."{table}"')
            count = cur.fetchone()[0]
        return TableInfo(table, cols, count, fks)

    def _execute_raw(self, sql, fetch, timeout_s):
        import psycopg

        try:
            with self._connect(timeout_s) as con, con.cursor() as cur:
                cur.execute(sql)
                cols = [d.name for d in cur.description] if cur.description else []
                rows = cur.fetchmany(fetch)
                con.rollback()
                return cols, [tuple(r) for r in rows]
        except psycopg.errors.QueryCanceled as e:
            raise QueryError(f"Query timed out after {timeout_s:.0f}s.", kind="timeout") from e
        except psycopg.errors.SyntaxError as e:
            raise QueryError(str(e), kind="syntax_error") from e
        except psycopg.Error as e:
            raise QueryError(str(e)) from e
