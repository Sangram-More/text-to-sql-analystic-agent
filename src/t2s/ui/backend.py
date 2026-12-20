"""How the UI reaches the agent: through FastAPI when it is running, otherwise in-process."""
from __future__ import annotations

import httpx

from t2s.config import get_settings


class Backend:
    def __init__(self):
        s = get_settings()
        self.url = (s.ui_api_url or "").rstrip("/")
        self.headers = {"X-API-Key": s.api_key} if s.api_key else {}
        self.mode = "in-process"
        if self.url:
            try:
                httpx.get(f"{self.url}/health", timeout=2).raise_for_status()
                self.mode = "api"
            except Exception:
                pass

    def _get(self, path, **params):
        r = httpx.get(f"{self.url}{path}", params=params, headers=self.headers, timeout=60)
        r.raise_for_status()
        return r.json()

    def databases(self) -> list[dict]:
        if self.mode == "api":
            return self._get("/databases")
        from t2s.db.registry import available_databases

        return [{"db_id": k, "description": v} for k, v in available_databases().items()]

    def ask(self, question: str, db_id: str, evidence: str | None, provider: str | None, model: str | None) -> dict:
        if self.mode == "api":
            body = {"question": question, "db_id": db_id, "evidence": evidence or None,
                    "provider": provider or None, "model": model or None}
            r = httpx.post(f"{self.url}/ask", json=body, headers=self.headers, timeout=600)
            if r.status_code >= 400:
                raise RuntimeError(r.json().get("detail", r.text))
            return r.json()
        from t2s.agent.orchestrator import get_agent

        return get_agent().ask(question, db_id, evidence=evidence or None, provider=provider or None,
                               model=model or None, source="ui").to_dict()

    def golden(self, db_id: str, limit: int = 30) -> list[dict]:
        if self.mode == "api":
            return self._get("/golden", db_id=db_id, limit=limit)
        from t2s.golden.store import get_golden_store

        return [q.to_dict() for q in get_golden_store().for_db(db_id)[:limit]]

    def metrics(self, hours: float | None = None, source: str | None = None) -> dict:
        if self.mode == "api":
            params = {k: v for k, v in {"hours": hours, "source": source}.items() if v}
            return self._get("/metrics", **params)
        from t2s.metrics.store import get_metrics_store
        import time

        return get_metrics_store().summary(since_ts=time.time() - hours * 3600 if hours else None, source=source)

    def runs(self, limit: int = 500) -> list[dict]:
        if self.mode == "api":
            return self._get("/metrics/runs", limit=limit)
        from t2s.metrics.store import get_metrics_store

        return get_metrics_store().rows(limit=limit)

    def eval_runs(self) -> list[dict]:
        if self.mode == "api":
            return self._get("/metrics/evals")
        from t2s.metrics.store import get_metrics_store

        return get_metrics_store().eval_runs()
