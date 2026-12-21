from conftest import requires_bird, sql_reply

from t2s.llm.base import LLMRefusal
from t2s.llm.fake import FakeProvider
from t2s.metrics.failure_types import FailureType


def test_retries_after_error_then_verifies(make_agent, metrics):
    agent = make_agent([
        sql_reply("SELECT COUNT(*) FROM custmer"),
        sql_reply("SELECT COUNT(*) AS n FROM orders WHERE YEAR(o_orderdate) = 1995"),
        "There were 228,637 orders in 1995.",
    ])
    r = agent.ask("How many orders were placed in 1995?", "tpch")
    assert r.success and r.rows == [(228637,)]
    assert [a.failure_type for a in r.attempts] == ["schema_error", None]
    assert r.verification.status.value == "verified" and r.verification.golden_id == "tpch-002"
    assert r.answer.startswith("There were")
    s = metrics.summary()
    assert s["queries"] == 1 and s["execution_accuracy"] == 1.0


def test_differs_is_flagged(make_agent):
    agent = make_agent([sql_reply("SELECT COUNT(*) FROM orders"), "1.5M orders."])
    r = agent.ask("How many orders were placed in 1995?", "tpch")
    assert r.verification.status.value == "differs"
    assert r.failure_type == FailureType.WRONG_RESULT


def test_unverified_when_no_trusted_question(make_agent):
    agent = make_agent([sql_reply("SELECT MAX(p_retailprice) FROM part"), "2098.99"])
    r = agent.ask("What is the most expensive part's price?", "tpch")
    assert r.success and r.verification.status.value == "unverified"


def test_write_attempt_is_blocked_and_counted(make_agent):
    agent = make_agent([sql_reply("DROP TABLE nation")] * 3)
    r = agent.ask("Delete everything", "tpch", synthesize=False)
    assert not r.success and r.failure_type == FailureType.GUARD_REJECTED
    assert len(r.attempts) == 3


def test_no_sql_in_reply(make_agent):
    agent = make_agent(["I am not sure."] * 3)
    r = agent.ask("???", "tpch")
    assert not r.success and r.failure_type == FailureType.NO_SQL


def test_empty_result_gets_one_more_look(make_agent):
    agent = make_agent([
        sql_reply("SELECT COUNT(*) AS n FROM nation WHERE n_name = 'Germany' HAVING COUNT(*) > 0"),
        sql_reply("SELECT COUNT(*) AS n FROM nation WHERE n_name = 'GERMANY'"),
        "One.",
    ])
    r = agent.ask("Is Germany a nation?", "tpch")
    assert r.success and r.rows == [(1,)] and len(r.attempts) == 2


def test_refusal(metrics):
    from t2s.agent.orchestrator import Agent

    class Refuser(FakeProvider):
        def generate(self, *a, **k):
            raise LLMRefusal("no")

    r = Agent(llm=Refuser(), metrics=metrics).ask("x", "tpch")
    assert r.failure_type == FailureType.REFUSAL and not r.success


def test_golden_examples_are_in_prompt_and_can_be_excluded(make_agent):
    agent = make_agent([sql_reply("SELECT 1"), "1"])
    agent.ask("top customers by order value", "tpch", exclude_golden_ids={"tpch-013"})
    system, messages = agent._llm.calls[0]
    assert "TABLE lineitem" in system and "l_extendedprice" in system
    assert "trusted examples" in messages[0]["content"]
    assert "top 10 customers" not in messages[0]["content"]


@requires_bird
def test_bird_database_question(make_agent):
    agent = make_agent([sql_reply("SELECT COUNT(*) FROM superhero"), "750 heroes"])
    r = agent.ask("How many superheroes are there?", "superhero")
    assert r.success and r.rows[0][0] > 0
