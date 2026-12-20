"""Finds the databases on disk and hands out one shared instance per name."""
from __future__ import annotations

import threading

from t2s.config import Settings, get_settings
from t2s.db.base import Database

BIRD_TOPICS = {
    "california_schools": "California schools, SAT scores and free meal stats",
    "card_games": "Magic: The Gathering cards, sets and rulings",
    "codebase_community": "A Stack Exchange site: posts, users, votes, badges",
    "debit_card_specializing": "Gas station customers and card transactions",
    "european_football_2": "European soccer matches, teams and player ratings",
    "financial": "A Czech bank: accounts, loans, transactions",
    "formula_1": "Formula 1 races, drivers, lap times and results",
    "student_club": "A student club's events, members and budget",
    "superhero": "Superheroes, powers and publishers",
    "thrombosis_prediction": "Patient lab results (medical)",
    "toxicology": "Molecules, atoms and chemical bonds",
}

_cache: dict[str, Database] = {}
_lock = threading.Lock()


def available_databases(settings: Settings | None = None) -> dict[str, str]:
    """{name: one-line description} for every database found on disk."""
    s = settings or get_settings()
    out: dict[str, str] = {}
    if s.tpch_path.exists():
        out["tpch"] = "TPC-H wholesale supplier: customers, orders, line items, parts, suppliers (1992-1998)"
    db_root = s.bird_dir / "dev_databases"
    if db_root.is_dir():
        for d in sorted(db_root.iterdir()):
            if (d / f"{d.name}.sqlite").exists():
                out[d.name] = BIRD_TOPICS.get(d.name, "BIRD dev database")
    if s.postgres_dsn:
        out["postgres"] = "Postgres database from POSTGRES_DSN"
    return out


def get_database(name: str | None = None, settings: Settings | None = None) -> Database:
    s = settings or get_settings()
    name = name or s.default_db
    with _lock:
        if name in _cache:
            return _cache[name]
        kw = dict(max_rows=s.max_rows, timeout_s=s.query_timeout_s)
        dbs = available_databases(s)
        if name not in dbs:
            raise KeyError(f"Unknown database '{name}'. Available: {', '.join(dbs) or 'none'}")
        if name == "tpch":
            from t2s.db.duckdb_db import DuckDBDatabase

            db: Database = DuckDBDatabase(s.tpch_path, "tpch", dbs[name], **kw)
        elif name == "postgres":
            from t2s.db.postgres_db import PostgresDatabase

            db = PostgresDatabase(s.postgres_dsn, "postgres", description=dbs[name], **kw)
        else:
            from t2s.db.sqlite_db import SQLiteDatabase

            path = s.bird_dir / "dev_databases" / name / f"{name}.sqlite"
            db = SQLiteDatabase(path, name, dbs[name], **kw)
        _cache[name] = db
        return db
