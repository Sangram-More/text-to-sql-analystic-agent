"""MCP server: the same capabilities as the API, exposed as tools for AI agents.

Any MCP client (Claude Desktop/Code, Cursor, VS Code, ChatGPT, Gemini CLI, ...) can use it.

  Local (stdio):  python -m t2s.mcp_server.server
  Remote (HTTP):  python -m t2s.mcp_server.server --http      -> http://127.0.0.1:8765/mcp
                  set MCP_API_KEY to require "Authorization: Bearer <key>"

Every query, including `run_sql`, goes through the SQL guard and a read-only connection.
"""
from __future__ import annotations

import argparse
import json
import sys

from mcp.server.mcpserver import MCPServer

from t2s.config import get_settings
from t2s.db.base import QueryError
from t2s.db.registry import available_databases, get_database
from t2s.golden.store import get_golden_store
from t2s.schema.context import build_schema_context, table_infos

server = MCPServer(
    name="text-to-sql",
    instructions=(
        "Read-only analytics over SQL databases. Start with list_databases and list_tables, "
        "use describe_table to see columns, then either call ask (the full agent: writes SQL, "
        "runs it, verifies it against trusted queries) or write SQL yourself with run_sql. "
        "Only single SELECT queries are allowed."
    ),
)


@server.tool(description="List the databases you can query, with a one-line description of each.")
def list_databases() -> list[dict]:
    return [{"db_id": k, "description": v} for k, v in available_databases().items()]


@server.tool(description="List the tables in a database with their row counts.")
def list_tables(db_id: str = "tpch") -> list[dict]:
    db = get_database(db_id)
    return [{"table": t.name, "rows": t.row_count, "columns": len(t.columns)} for t in table_infos(db)]


@server.tool(description="Show a table's columns, types, keys, sample values and column notes.")
def describe_table(table: str, db_id: str = "tpch") -> dict:
    db = get_database(db_id)
    infos = {t.name: t for t in table_infos(db)}
    if table not in infos:
        raise ValueError(f"Unknown table '{table}'. Tables: {', '.join(infos)}")
    t = infos[table]
    return {
        "table": t.name,
        "rows": t.row_count,
        "columns": [
            {"name": c.name, "type": c.type, "primary_key": c.primary_key, "description": c.description,
             "samples": [str(v) for v in c.samples]}
            for c in t.columns
        ],
        "foreign_keys": [fk.__dict__ for fk in t.foreign_keys],
    }


@server.tool(description="The whole schema of a database as compact text, ready to write SQL from.")
def get_schema(db_id: str = "tpch") -> str:
    return build_schema_context(get_database(db_id))


@server.tool(
    description=(
        "Run one read-only SQL query (a single SELECT or WITH ... SELECT) and return the rows. "
        "Writes, multiple statements and file access are rejected. A LIMIT is added if missing."
    )
)
def run_sql(sql: str, db_id: str = "tpch", max_rows: int = 200) -> dict:
    db = get_database(db_id)
    try:
        return db.execute(sql, max_rows=max(1, min(max_rows, 5000))).to_dict()
    except QueryError as e:
        return {"error": str(e), "kind": e.kind, "sql": sql}


@server.tool(
    description=(
        "Answer a plain-English question with the full agent: it writes SQL, runs it read-only, "
        "checks the result against trusted queries and explains it. Returns the answer, SQL, rows "
        "and a verification status (verified, differs or unverified)."
    )
)
def ask(question: str, db_id: str = "tpch", evidence: str | None = None) -> dict:
    from t2s.agent.orchestrator import get_agent

    r = get_agent().ask(question, db_id, evidence=evidence, source="mcp")
    return r.to_dict(max_rows=100)


@server.tool(description="List trusted (golden) questions and their SQL for a database, as examples.")
def list_golden_queries(db_id: str = "tpch", limit: int = 20) -> list[dict]:
    qs = get_golden_store().for_db(db_id)[: max(1, min(limit, 200))]
    return [{"id": q.id, "question": q.question, "sql": q.sql, "evidence": q.evidence, "difficulty": q.difficulty} for q in qs]


@server.resource("schema://{db_id}", description="Schema text for a database.")
def schema_resource(db_id: str) -> str:
    return build_schema_context(get_database(db_id))


# ---------------------------------------------------------------- HTTP with an API key
class BearerAuth:
    """Tiny ASGI middleware: require 'Authorization: Bearer <key>' on HTTP requests."""

    def __init__(self, app, key: str):
        self.app, self.key = app, key

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = dict(scope.get("headers") or [])
            if headers.get(b"authorization", b"").decode() != f"Bearer {self.key}":
                body = json.dumps({"error": "unauthorized"}).encode()
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"application/json")]})
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)


def build_http_app():
    s = get_settings()
    app = server.streamable_http_app(host=s.mcp_host)
    return BearerAuth(app, s.mcp_api_key) if s.mcp_api_key else app


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Text-to-SQL MCP server")
    ap.add_argument("--http", action="store_true", help="serve over streamable HTTP instead of stdio")
    ap.add_argument("--host")
    ap.add_argument("--port", type=int)
    args = ap.parse_args(argv)
    s = get_settings()
    if not args.http:
        server.run("stdio")
        return
    import uvicorn

    host, port = args.host or s.mcp_host, args.port or s.mcp_port
    if host not in ("127.0.0.1", "localhost") and not s.mcp_api_key:
        print("Refusing to listen on a public address without MCP_API_KEY set.", file=sys.stderr)
        sys.exit(2)
    uvicorn.run(build_http_app(), host=host, port=port)


if __name__ == "__main__":
    main()
