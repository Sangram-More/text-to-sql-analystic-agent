import pytest
from conftest import sql_reply
from fastapi.testclient import TestClient

import t2s.agent.orchestrator as orch
from t2s.agent.orchestrator import Agent
from t2s.api.main import app
from t2s.llm.fake import FakeProvider


@pytest.fixture
def client(metrics, monkeypatch):
    agent = Agent(llm=FakeProvider(lambda s, m: sql_reply("SELECT r_name FROM region") if "Question" in m[0]["content"] else "Five regions."), metrics=metrics)
    monkeypatch.setattr(orch, "_agent", agent)
    monkeypatch.setattr("t2s.api.main.get_metrics_store", lambda: metrics)
    return TestClient(app)


def test_health(client):
    r = client.get("/health").json()
    assert r["status"] == "ok" and "tpch" in r["databases"]


def test_ask(client):
    r = client.post("/ask", json={"question": "List all regions.", "db_id": "tpch"})
    assert r.status_code == 200
    body = r.json()
    assert body["rows"][0] == ["AFRICA"] and body["verification"]["status"] == "verified"
    assert body["sql"].startswith("SELECT r_name FROM region")


def test_ask_validates_input(client):
    assert client.post("/ask", json={"question": ""}).status_code == 422


def test_sql_endpoint_guarded(client):
    ok = client.post("/sql", json={"sql": "SELECT COUNT(*) AS n FROM nation"})
    assert ok.json()["rows"] == [[25]]
    bad = client.post("/sql", json={"sql": "DROP TABLE nation"})
    assert bad.status_code == 400 and bad.json()["detail"]["kind"] == "guard_rejected"


def test_schema_and_metrics(client):
    s = client.get("/schema", params={"db_id": "tpch", "samples": False}).json()
    assert {t["name"] for t in s["tables"]} >= {"orders", "lineitem"}
    client.post("/ask", json={"question": "List all regions."})
    m = client.get("/metrics").json()
    assert m["queries"] == 1 and m["execution_accuracy"] == 1.0
    assert client.get("/schema", params={"db_id": "nope"}).status_code == 404


def test_api_key(client, monkeypatch):
    from t2s.config import get_settings

    monkeypatch.setattr(get_settings(), "api_key", "secret")
    assert client.get("/databases").status_code == 401
    assert client.get("/databases", headers={"X-API-Key": "secret"}).status_code == 200


def test_rate_limit(client, monkeypatch):
    from t2s.api import main
    from t2s.config import get_settings

    monkeypatch.setattr(get_settings(), "rate_limit_per_minute", 2)
    main._hits.clear()
    codes = [client.post("/sql", json={"sql": "SELECT 1"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    main._hits.clear()
