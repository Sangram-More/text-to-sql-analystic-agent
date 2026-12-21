import pytest

from t2s.config import get_settings
from t2s.db.registry import available_databases

# The BIRD databases (1.4 GB) are not in git. Tests that need them are skipped when they
# are missing, e.g. in CI, which only builds TPC-H with scripts/make_tpch.py.
HAS_BIRD = "california_schools" in available_databases() and (get_settings().bird_dir / "dev.json").exists()
requires_bird = pytest.mark.skipif(not HAS_BIRD, reason="BIRD dev set not downloaded")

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
