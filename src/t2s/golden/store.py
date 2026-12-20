"""Golden store: every trusted question + SQL pair.

Two sources:
- golden/queries.yaml: hand-written TPC-H queries (yours to extend)
- BIRD dev.json: 1,534 human-written pairs over 11 databases
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from t2s.config import get_settings


@dataclass(frozen=True)
class GoldenQuery:
    id: str
    db_id: str
    question: str
    sql: str
    evidence: str = ""  # hint text (BIRD calls it evidence)
    difficulty: str = "simple"
    source: str = "custom"  # custom | bird
    order_matters: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def load_yaml_golden(path: str | Path) -> list[GoldenQuery]:
    p = Path(path)
    if not p.exists():
        return []
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    out = []
    for item in data.get("queries", []):
        out.append(
            GoldenQuery(
                id=str(item["id"]),
                db_id=item.get("db_id", "tpch"),
                question=item["question"].strip(),
                sql=item["sql"].strip(),
                evidence=(item.get("evidence") or "").strip(),
                difficulty=item.get("difficulty", "simple"),
                source="custom",
                order_matters=bool(item.get("order_matters", False)),
            )
        )
    return out


def load_bird_golden(bird_dir: str | Path) -> list[GoldenQuery]:
    p = Path(bird_dir) / "dev.json"
    if not p.exists():
        return []
    items = json.loads(p.read_text(encoding="utf-8"))
    return [
        GoldenQuery(
            id=f"bird-{it['question_id']}",
            db_id=it["db_id"],
            question=it["question"].strip(),
            sql=it["SQL"].strip(),
            evidence=(it.get("evidence") or "").strip(),
            difficulty=it.get("difficulty", "simple"),
            source="bird",
        )
        for it in items
    ]


class GoldenStore:
    def __init__(self, queries: list[GoldenQuery]):
        self.queries = queries
        self._by_id = {q.id: q for q in queries}

    def get(self, qid: str) -> GoldenQuery | None:
        return self._by_id.get(qid)

    def for_db(self, db_id: str) -> list[GoldenQuery]:
        return [q for q in self.queries if q.db_id == db_id]

    def filter(self, source: str | None = None, db_id: str | None = None, difficulty: str | None = None):
        return [
            q
            for q in self.queries
            if (source is None or q.source == source)
            and (db_id is None or q.db_id == db_id)
            and (difficulty is None or q.difficulty == difficulty)
        ]

    def __len__(self) -> int:
        return len(self.queries)


@lru_cache
def get_golden_store() -> GoldenStore:
    s = get_settings()
    return GoldenStore(load_yaml_golden(s.golden_path) + load_bird_golden(s.bird_dir))
