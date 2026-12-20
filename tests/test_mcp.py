import asyncio
import json

from starlette.testclient import TestClient

from t2s.mcp_server import server as srv


def call(name, args):
    res = asyncio.run(srv.server.call_tool(name, args))
    return res


def test_tools_listed():
    tools = asyncio.run(srv.server.list_tools())
    names = {t.name for t in tools}
    assert {"ask", "run_sql", "list_tables", "describe_table", "list_golden_queries", "list_databases"} <= names


def test_run_sql_tool_is_guarded():
    assert srv.run_sql("SELECT COUNT(*) AS n FROM region")["rows"] == [[5]]
    bad = srv.run_sql("DELETE FROM region")
    assert bad["kind"] == "guard_rejected"


def test_schema_tools():
    assert any(t["table"] == "lineitem" for t in srv.list_tables("tpch"))
    d = srv.describe_table("orders", "tpch")
    assert any(c["name"] == "o_totalprice" for c in d["columns"])
    assert srv.list_golden_queries("tpch", 2)[0]["id"].startswith("tpch-")


def test_call_tool_through_server():
    res = call("run_sql", {"sql": "SELECT r_name FROM region ORDER BY 1", "db_id": "tpch"})
    text = res.content[0].text
    assert json.loads(text)["rows"][0] == ["AFRICA"]


def test_http_requires_bearer_key():
    async def ok_app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    c = TestClient(srv.BearerAuth(ok_app, "k123"))
    assert c.get("/mcp").status_code == 401
    assert c.get("/mcp", headers={"Authorization": "Bearer k123"}).status_code == 200
