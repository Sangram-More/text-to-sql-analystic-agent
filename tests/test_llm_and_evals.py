import pytest
from conftest import sql_reply

from t2s import evals_cli
from t2s.llm.base import LLMError
from t2s.llm.factory import get_provider
from t2s.llm.prompts import extract_sql
from t2s.metrics.cost import cost_usd
from t2s.metrics.failure_types import FailureType, classify_query_error


def test_unknown_provider():
    with pytest.raises(LLMError):
        get_provider("nonsense")


def test_cost_table():
    assert cost_usd("claude-opus-5-5", 1_000_000, 1_000_000) == pytest.approx(24.0)
    assert cost_usd("ollama/llama3.1", 10_000, 10_000) == 0.0


def test_extract_sql():
    assert extract_sql("Here:\n```sql\nSELECT 1\n```") == "SELECT 1"
    assert extract_sql("```\nSELECT 2\n```") == "SELECT 2"
    assert extract_sql("sure: SELECT 3") == "SELECT 3"
    assert extract_sql("no idea") is None


def test_classify_errors():
    assert classify_query_error("execution_error", "Catalog Error: Table with name x does not exist") == FailureType.SCHEMA_ERROR
    assert classify_query_error("execution_error", "no such column: foo") == FailureType.SCHEMA_ERROR
    assert classify_query_error("timeout", "") == FailureType.TIMEOUT


def test_check_gold_tpch(tmp_path, monkeypatch):
    from t2s.config import get_settings

    monkeypatch.setattr(get_settings(), "reports_dir", tmp_path)
    assert evals_cli.main(["--suite", "tpch", "--check-gold", "--no-record"]) == 0
    md = next(tmp_path.glob("*.md")).read_text(encoding="utf-8")
    assert "100.0%" in md


def test_eval_scoring_with_fake_model(tmp_path, monkeypatch, make_agent):
    from t2s.config import get_settings

    monkeypatch.setattr(get_settings(), "reports_dir", tmp_path)
    golden = {q.question: q.sql for q in __import__("t2s.golden.store", fromlist=["x"]).get_golden_store().for_db("tpch")}

    # A "model" that is right on every question except the ones about revenue.
    def reply(system, messages):
        q = messages[0]["content"].split("Question: ")[-1].split("\nHint:")[0]
        return sql_reply("SELECT 42" if "revenue" in q.lower() else golden[q])

    agent = make_agent(reply)
    monkeypatch.setattr("t2s.agent.orchestrator._agent", agent)
    monkeypatch.setattr("t2s.llm.factory._cache", {(get_settings().llm_provider, get_settings().llm_model): agent._llm})
    assert evals_cli.main(["--suite", "tpch", "--no-record", "--workers", "2"]) == 0
    import json

    data = json.loads(next(tmp_path.glob("*.json")).read_text(encoding="utf-8"))
    s = data["summary"]
    assert 0.5 < s["execution_accuracy"] < 1.0
    assert s["failure_types"] == {"wrong_result": s["scored"] - round(s["execution_accuracy"] * s["scored"])}
