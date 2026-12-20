"""Prompt text. Kept plain so it works the same on any provider."""
from __future__ import annotations

import re

SQL_SYSTEM = """You are an expert data analyst who writes {dialect} SQL.
You answer questions about one database by writing a single read-only query.

Rules:
- Write exactly one SELECT statement (a WITH clause is fine). Never modify data.
- Use only tables and columns that appear in the schema below. Quote names that contain spaces or symbols.
- Return only the columns the question asks for, plus labels that make the result readable.
- If the question asks for "top N" or a single best item, use ORDER BY with LIMIT.
- If a hint is given, follow it: it defines the business terms.
- Reply with the SQL inside one ```sql code block and nothing else.

{schema}"""

SQL_USER = """{examples}Question: {question}{hint}"""

EXAMPLE_BLOCK = """Here are trusted examples of questions and SQL for this database:

{items}

"""

FIX_USER = """That query failed with this error:
{error}

Write a corrected query. Reply with the SQL inside one ```sql code block and nothing else."""

EMPTY_USER = """That query ran but returned no rows. If that is the right answer, repeat the same query.
Otherwise check the filter values against the sample values in the schema and write a corrected query.
Reply with the SQL inside one ```sql code block and nothing else."""

ANSWER_SYSTEM = """You turn SQL query results into a short, plain-English answer.
Use only the numbers in the result. Do not invent data. Format large numbers with
thousands separators and round money to 2 decimals. One to three sentences.
If the result is empty, say that no matching data was found."""

ANSWER_USER = """Question: {question}

SQL that was run:
{sql}

Result ({n_rows} rows{truncated}):
{table}"""


def format_examples(examples) -> str:
    if not examples:
        return ""
    items = []
    for ex in examples:
        hint = f"\nHint: {ex.evidence}" if ex.evidence else ""
        items.append(f"Question: {ex.question}{hint}\n```sql\n{ex.sql}\n```")
    return EXAMPLE_BLOCK.format(items="\n\n".join(items))


def format_table(columns: list[str], rows: list, max_rows: int = 30) -> str:
    if not columns:
        return "(no columns)"
    lines = [" | ".join(columns)]
    for r in rows[:max_rows]:
        lines.append(" | ".join("NULL" if v is None else str(v) for v in r))
    if len(rows) > max_rows:
        lines.append(f"... {len(rows) - max_rows} more rows")
    return "\n".join(lines)


_SQL_BLOCK = re.compile(r"```(?:sql|SQL|sqlite|duckdb|postgres(?:ql)?)?\s*\n?(.*?)```", re.DOTALL)


def extract_sql(text: str) -> str | None:
    """Pull the SQL out of a model reply. Prefers a ```sql block; falls back to a bare SELECT/WITH."""
    if not text:
        return None
    blocks = [b.strip() for b in _SQL_BLOCK.findall(text) if b.strip()]
    if blocks:
        return blocks[-1]
    m = re.search(r"\b(WITH|SELECT)\b.*", text, re.DOTALL | re.IGNORECASE)
    return m.group(0).strip() if m else None
