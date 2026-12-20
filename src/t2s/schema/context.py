"""Schema context builder: turns a database's structure into prompt text.

For each table it lists columns, types, keys, a few sample values and a short
note on what the column means, so the model works from a real map of the data
instead of guessing column names.
"""
from __future__ import annotations

import threading
from functools import lru_cache
from pathlib import Path

import yaml

from t2s.config import get_settings
from t2s.db.base import Database, TableInfo

_lock = threading.Lock()
_context_cache: dict[tuple[str, int], str] = {}
_info_cache: dict[str, list[TableInfo]] = {}


@lru_cache
def _load_notes(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        return {}
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def _fmt_value(v) -> str:
    s = repr(v) if isinstance(v, str) else str(v)
    return s if len(s) <= 40 else s[:37] + "...'"


def table_infos(db: Database, sample_values: int = 3) -> list[TableInfo]:
    with _lock:
        if db.name not in _info_cache:
            _info_cache[db.name] = [db.describe_table(t, sample_values) for t in db.list_tables()]
        return _info_cache[db.name]


def _quote(name: str, dialect: str) -> str:
    if name.replace("_", "").isalnum() and not name[0].isdigit():
        return name
    return f"`{name}`" if dialect == "sqlite" else f'"{name}"'


def build_schema_context(db: Database, sample_values: int = 3, include_row_counts: bool = True) -> str:
    """Prompt-ready description of every table in `db`. Cached per database."""
    key = (db.name, sample_values)
    if key in _context_cache:
        return _context_cache[key]

    notes = _load_notes(str(get_settings().schema_notes_path)).get(db.name, {}) or {}
    lines: list[str] = [f"Database: {db.name} (SQL dialect: {db.dialect})"]
    if db.description:
        lines.append(f"About: {db.description}")
    if notes.get("_database"):
        lines.append(f"Notes: {notes['_database'].strip()}")
    lines.append("")

    for t in table_infos(db, sample_values):
        tnotes = notes.get(t.name, {}) or {}
        header = f"TABLE {_quote(t.name, db.dialect)}"
        if include_row_counts and t.row_count is not None:
            header += f"  -- {t.row_count:,} rows"
        if tnotes.get("_table"):
            header += f". {tnotes['_table']}"
        lines.append(header)
        for c in t.columns:
            parts = [f"  {_quote(c.name, db.dialect)} {c.type}"]
            if c.primary_key:
                parts.append("PRIMARY KEY")
            note = tnotes.get(c.name) or c.description
            extra = []
            if note:
                extra.append(str(note))
            if c.samples:
                extra.append("e.g. " + ", ".join(_fmt_value(v) for v in c.samples))
            if extra:
                parts.append("-- " + "; ".join(extra))
            lines.append(" ".join(parts))
        for fk in t.foreign_keys:
            lines.append(f"  FOREIGN KEY ({fk.column}) REFERENCES {fk.ref_table}({fk.ref_column})")
        lines.append("")

    text = "\n".join(lines).rstrip() + "\n"
    _context_cache[key] = text
    return text
