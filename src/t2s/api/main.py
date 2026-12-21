"""FastAPI app: the web API for apps and people.

Run:  uvicorn t2s.api.main:app --reload     (docs at http://127.0.0.1:8000/docs)
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from t2s.agent.orchestrator import get_agent
from t2s.config import get_settings
from t2s.db.base import QueryError
from t2s.db.registry import available_databases, get_database
from t2s.golden.store import get_golden_store
from t2s.llm.base import LLMError
from t2s.llm.factory import PROVIDERS
from t2s.metrics.store import get_metrics_store
from t2s.schema.context import table_infos

app = FastAPI(
    title="Verified Text-to-SQL Agent",
    version="0.1.0",
    description="Ask questions in plain English. Every answer shows the SQL it ran and whether it matches a trusted query. Read-only.",
)


def require_key(x_api_key: str | None = Header(default=None)):
    key = get_settings().api_key
    if key and x_api_key != key:
        raise HTTPException(status_code=401, detail="Missing or wrong X-API-Key header.")


_hits: dict[str, deque] = defaultdict(deque)
_hits_lock = threading.Lock()


def rate_limit(request: Request):
    """Simple per-client limit for a public demo. Off unless RATE_LIMIT_PER_MINUTE is set."""
    limit = get_settings().rate_limit_per_minute
    if not limit:
        return
    fwd = request.headers.get("x-forwarded-for", "")
    client = fwd.split(",")[0].strip() or (request.client.host if request.client else "unknown")
    now = time.time()
    with _hits_lock:
        q = _hits[client]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, f"Too many requests: limit is {limit} per minute.")
        q.append(now)


# ---------------------------------------------------------------- models
class AskRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=2000, examples=["Which 5 countries' customers placed the most order value?"])
    db_id: str | None = Field(None, examples=["tpch"])
    evidence: str | None = Field(None, description="Optional hint that defines business terms.")
    provider: str | None = Field(None, description=f"Override the LLM provider: {', '.join(PROVIDERS)}")
    model: str | None = Field(None, description="Override the model name.")
    synthesize: bool = True
    verify: bool = True


class SQLRequest(BaseModel):
    sql: str = Field(..., examples=["SELECT r_name FROM region"])
    db_id: str | None = None
    max_rows: int = Field(200, ge=1, le=10_000)


# ---------------------------------------------------------------- routes
@app.get("/health")
def health():
    s = get_settings()
    return {
        "status": "ok",
        "time": time.time(),
        "databases": list(available_databases()),
        "llm_provider": s.llm_provider,
        "llm_model": s.llm_model,
        "golden_queries": len(get_golden_store()),
    }


@app.get("/databases", dependencies=[Depends(require_key)])
def databases():
    return [{"db_id": k, "description": v} for k, v in available_databases().items()]


@app.get("/schema", dependencies=[Depends(require_key)])
def schema(db_id: str | None = Query(None), samples: bool = True):
    try:
        db = get_database(db_id)
    except KeyError as e:
        raise HTTPException(404, str(e))
    infos = table_infos(db)
    return {
        "db_id": db.name,
        "dialect": db.dialect,
        "tables": [
            {
                "name": t.name,
                "row_count": t.row_count,
                "columns": [
                    {
                        "name": c.name,
                        "type": c.type,
                        "primary_key": c.primary_key,
                        "description": c.description,
                        **({"samples": [str(v) for v in c.samples]} if samples else {}),
                    }
                    for c in t.columns
                ],
                "foreign_keys": [fk.__dict__ for fk in t.foreign_keys],
            }
            for t in infos
        ],
    }


@app.post("/ask", dependencies=[Depends(require_key), Depends(rate_limit)])
async def ask(req: AskRequest):
    agent = get_agent()
    try:
        r = await run_in_threadpool(
            agent.ask,
            req.question,
            req.db_id,
            evidence=req.evidence,
            provider=req.provider,
            model=req.model,
            synthesize=req.synthesize,
            verify=req.verify,
            source="api",
        )
    except LLMError as e:
        raise HTTPException(502, str(e))
    return r.to_dict()


@app.post("/sql", dependencies=[Depends(require_key), Depends(rate_limit)])
async def run_sql(req: SQLRequest):
    """Run one SQL query through the same guard and read-only connection the agent uses."""
    try:
        db = get_database(req.db_id)
        result = await run_in_threadpool(db.execute, req.sql, req.max_rows)
    except KeyError as e:
        raise HTTPException(404, str(e))
    except QueryError as e:
        raise HTTPException(400, {"error": str(e), "kind": e.kind})
    return result.to_dict()


@app.get("/golden", dependencies=[Depends(require_key)])
def golden(db_id: str | None = None, source: str | None = None, limit: int = Query(50, le=2000)):
    qs = get_golden_store().filter(source=source, db_id=db_id)[:limit]
    return [q.to_dict() for q in qs]


@app.get("/metrics", dependencies=[Depends(require_key)])
def metrics(hours: float | None = None, source: str | None = None, eval_run_id: str | None = None):
    since = time.time() - hours * 3600 if hours else None
    return get_metrics_store().summary(since_ts=since, eval_run_id=eval_run_id, source=source)


@app.get("/metrics/runs", dependencies=[Depends(require_key)])
def metric_runs(limit: int = Query(100, le=5000)):
    return get_metrics_store().rows(limit=limit)


@app.get("/metrics/evals", dependencies=[Depends(require_key)])
def metric_evals():
    return get_metrics_store().eval_runs()


def run():  # entry point for `t2s-api`
    import uvicorn

    s = get_settings()
    uvicorn.run("t2s.api.main:app", host=s.api_host, port=s.api_port)


if __name__ == "__main__":
    run()
