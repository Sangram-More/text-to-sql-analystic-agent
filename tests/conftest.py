import pytest

from t2s.agent.orchestrator import Agent
from t2s.llm.fake import FakeProvider
from t2s.metrics.store import MetricsStore


def sql_reply(sql: str) -> str:
    return f"```sql\n{sql}\n```"


@pytest.fixture
def metrics(tmp_path):
    return MetricsStore(tmp_path / "metrics.sqlite")


@pytest.fixture
def make_agent(metrics):
    def _make(replies):
        return Agent(llm=FakeProvider(replies), metrics=metrics)

    return _make
