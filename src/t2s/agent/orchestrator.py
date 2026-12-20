"""The agent: runs the steps from question to verified answer, in order.

1. Schema context builder  - map of the tables and columns
2. Golden retriever        - similar trusted questions as examples
3. SQL generator           - the LLM writes SQL; on an error it gets the error back and retries
4. Safety layer + execute  - guard, then a read-only connection with a timeout
5. Verifier                - compare with a trusted query when one asks the same thing
6. Answer synthesizer      - turn the rows into a plain-English sentence
7. Metrics recorder        - tokens, cost, latency, success, failure type
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from t2s.config import Settings, get_settings
from t2s.db.base import Database, QueryError, QueryResult
from t2s.db.registry import get_database
from t2s.golden.retriever import GoldenRetriever
from t2s.golden.store import GoldenStore, get_golden_store
from t2s.llm import prompts
from t2s.llm.base import LLMError, LLMProvider, LLMRefusal
from t2s.llm.factory import get_provider
from t2s.metrics.cost import cost_usd
from t2s.metrics.failure_types import FailureType, classify_query_error
from t2s.metrics.store import MetricsStore, get_metrics_store
from t2s.schema.context import build_schema_context
from t2s.verify.verifier import Verification, Verifier, VerifyStatus

log = logging.getLogger(__name__)


@dataclass
class Attempt:
    sql: str | None
    error: str | None = None
    failure_type: str | None = None


@dataclass
class AgentResult:
    question: str
    db_id: str
    answer: str
    sql: str | None
    columns: list[str] = field(default_factory=list)
    rows: list[tuple] = field(default_factory=list)
    truncated: bool = False
    success: bool = False
    failure_type: FailureType = FailureType.NONE
    error: str | None = None
    verification: Verification | None = None
    attempts: list[Attempt] = field(default_factory=list)
    examples_used: list[str] = field(default_factory=list)
    provider: str = ""
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    run_id: str | None = None

    def to_dict(self, max_rows: int = 200) -> dict:
        from t2s.db.base import _jsonable

        return {
            "question": self.question,
            "db_id": self.db_id,
            "answer": self.answer,
            "sql": self.sql,
            "columns": self.columns,
            "rows": [[_jsonable(v) for v in r] for r in self.rows[:max_rows]],
            "row_count": len(self.rows),
            "truncated": self.truncated,
            "success": self.success,
            "failure_type": self.failure_type.value,
            "error": self.error,
            "verification": self.verification.to_dict() if self.verification else None,
            "attempts": [a.__dict__ for a in self.attempts],
            "examples_used": self.examples_used,
            "provider": self.provider,
            "model": self.model,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": round(self.cost_usd, 6),
            "latency_ms": round(self.latency_ms, 1),
            "run_id": self.run_id,
        }


class Agent:
    def __init__(
        self,
        llm: LLMProvider | None = None,
        golden: GoldenStore | None = None,
        metrics: MetricsStore | None = None,
        settings: Settings | None = None,
    ):
        self.settings = settings or get_settings()
        self._llm = llm
        self.golden = golden or get_golden_store()
        self.retriever = GoldenRetriever(self.golden)
        self.verifier = Verifier(self.retriever, self.settings.verify_match_threshold)
        self._metrics = metrics

    @property
    def metrics(self) -> MetricsStore:
        if self._metrics is None:
            self._metrics = get_metrics_store()
        return self._metrics

    def _llm_for(self, provider: str | None, model: str | None) -> LLMProvider:
        if provider or model:
            return get_provider(provider, model, self.settings)
        if self._llm is None:
            self._llm = get_provider(settings=self.settings)
        return self._llm

    # ------------------------------------------------------------------ main entry
    def ask(
        self,
        question: str,
        db_id: str | None = None,
        evidence: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        synthesize: bool = True,
        verify: bool = True,
        record: bool = True,
        source: str = "api",
        exclude_golden_ids: set[str] | None = None,
        max_rows: int | None = None,
    ) -> AgentResult:
        s = self.settings
        start = time.perf_counter()
        db_id = db_id or s.default_db
        res = AgentResult(question=question, db_id=db_id, answer="", sql=None)

        try:
            llm = self._llm_for(provider, model)
            res.provider, res.model = llm.name, llm.model
            db = get_database(db_id, s)
        except (LLMError, KeyError, FileNotFoundError) as e:
            res.failure_type = FailureType.LLM_ERROR if isinstance(e, LLMError) else FailureType.EXECUTION_ERROR
            res.error = str(e)
            res.answer = f"Could not start: {e}"
            res.latency_ms = (time.perf_counter() - start) * 1000
            return self._finish(res, record, source)

        # 1-2: context
        schema = build_schema_context(db)
        hits = self.retriever.similar(question, db_id, k=s.num_examples, exclude_ids=exclude_golden_ids)
        res.examples_used = [h.query.id for h in hits]
        system = prompts.SQL_SYSTEM.format(dialect=db.dialect, schema=schema)
        hint = f"\nHint: {evidence}" if evidence else ""
        messages = [
            {
                "role": "user",
                "content": prompts.SQL_USER.format(
                    examples=prompts.format_examples([h.query for h in hits]), question=question, hint=hint
                ),
            }
        ]

        # 3-4: generate, guard, execute, retry on error
        result = self._generate_and_run(llm, db, system, messages, res, max_rows)

        # 5: verify
        if result is not None and verify:
            res.verification = self.verifier.verify(question, db, result, exclude_ids=exclude_golden_ids)
            if res.verification.status == VerifyStatus.DIFFERS:
                res.failure_type = FailureType.WRONG_RESULT

        # 6: answer
        if result is not None:
            if synthesize:
                res.answer = self._synthesize(llm, question, result, res)
            else:
                res.answer = f"{len(result.rows)} row(s) returned."
        elif not res.answer:
            res.answer = f"Sorry, I could not answer that. {res.error or ''}".strip()

        res.latency_ms = (time.perf_counter() - start) * 1000
        return self._finish(res, record, source)

    # ------------------------------------------------------------------ steps
    def _call_llm(self, llm: LLMProvider, system: str, messages: list[dict], res: AgentResult, max_tokens=None):
        r = llm.generate(system, messages, max_tokens=max_tokens)
        res.input_tokens += r.input_tokens
        res.output_tokens += r.output_tokens
        res.cost_usd += cost_usd(r.model, r.input_tokens, r.output_tokens)
        return r

    def _generate_and_run(self, llm, db: Database, system, messages, res: AgentResult, max_rows) -> QueryResult | None:
        last_ok: QueryResult | None = None  # most recent query that ran
        for _ in range(self.settings.max_sql_attempts):
            try:
                reply = self._call_llm(llm, system, messages, res)
            except LLMRefusal as e:
                res.failure_type, res.error = FailureType.REFUSAL, str(e)
                break
            except Exception as e:  # LLMError, or anything unexpected from a provider SDK
                res.failure_type, res.error = FailureType.LLM_ERROR, str(e)
                break

            messages.append({"role": "assistant", "content": reply.text or "(empty reply)"})
            sql = prompts.extract_sql(reply.text)
            if not sql:
                res.attempts.append(Attempt(None, "No SQL in the reply.", FailureType.NO_SQL.value))
                res.failure_type, res.error = FailureType.NO_SQL, "The model's reply did not contain SQL."
                messages.append({"role": "user", "content": prompts.FIX_USER.format(error="Your reply had no SQL code block.")})
                continue
            res.sql = sql
            try:
                result = db.execute(sql, max_rows=max_rows)
            except QueryError as e:
                ft = classify_query_error(e.kind, str(e))
                res.attempts.append(Attempt(sql, str(e), ft.value))
                res.failure_type, res.error = ft, str(e)
                messages.append({"role": "user", "content": prompts.FIX_USER.format(error=str(e)[:1500])})
                continue

            if result.rows or last_ok is not None:
                # Rows came back, or this is already the second look after an empty result.
                res.attempts.append(Attempt(result.sql, None if result.rows else "Returned no rows."))
                last_ok = result
                break
            # Empty results are often a wrong filter value: give the model one more look.
            res.attempts.append(Attempt(result.sql, "Returned no rows.", FailureType.EMPTY_RESULT.value))
            messages.append({"role": "user", "content": prompts.EMPTY_USER})
            last_ok = result

        if last_ok is None:
            res.success = False
            return None
        res.sql = last_ok.sql
        res.columns, res.rows, res.truncated = last_ok.columns, last_ok.rows, last_ok.truncated
        res.success, res.error = True, None
        res.failure_type = FailureType.NONE if last_ok.rows else FailureType.EMPTY_RESULT
        return last_ok

    def _synthesize(self, llm, question: str, result: QueryResult, res: AgentResult) -> str:
        if not result.rows:
            return "The query ran but found no matching data."
        if len(result.columns) == 1 and len(result.rows) == 1:
            fallback = f"{result.columns[0]}: {result.rows[0][0]}"
        else:
            fallback = f"{len(result.rows)} row(s) returned."
        msg = prompts.ANSWER_USER.format(
            question=question,
            sql=result.sql,
            n_rows=len(result.rows),
            truncated=", truncated" if result.truncated else "",
            table=prompts.format_table(result.columns, result.rows),
        )
        try:
            r = self._call_llm(llm, prompts.ANSWER_SYSTEM, [{"role": "user", "content": msg}], res, max_tokens=4000)
            return r.text.strip() or fallback
        except LLMError as e:
            log.warning("Answer synthesis failed: %s", e)
            return fallback

    def _finish(self, res: AgentResult, record: bool, source: str) -> AgentResult:
        if record:
            v = res.verification
            correct = None
            if v is not None and v.status != VerifyStatus.UNVERIFIED:
                correct = int(v.status == VerifyStatus.VERIFIED)
            try:
                res.run_id = self.metrics.record(
                    source=source,
                    db_id=res.db_id,
                    question=res.question,
                    sql=res.sql,
                    provider=res.provider,
                    model=res.model,
                    success=int(res.success),
                    correct=correct,
                    verification=v.status.value if v else None,
                    golden_id=v.golden_id if v else None,
                    failure_type=res.failure_type.value,
                    error=res.error,
                    attempts=len(res.attempts),
                    input_tokens=res.input_tokens,
                    output_tokens=res.output_tokens,
                    cost_usd=res.cost_usd,
                    latency_ms=res.latency_ms,
                    row_count=len(res.rows),
                )
            except Exception as e:  # metrics must never break an answer
                log.warning("Could not record metrics: %s", e)
        return res


_agent: Agent | None = None


def get_agent() -> Agent:
    global _agent
    if _agent is None:
        _agent = Agent()
    return _agent
