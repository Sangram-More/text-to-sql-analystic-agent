"""The failure categories reported by the dashboard and evals."""
from __future__ import annotations

from enum import Enum


class FailureType(str, Enum):
    NONE = "none"
    LLM_ERROR = "llm_error"  # provider unreachable, auth, rate limit
    REFUSAL = "refusal"  # model declined
    NO_SQL = "no_sql"  # reply had no SQL in it
    GUARD_REJECTED = "guard_rejected"  # not a single read-only SELECT
    SYNTAX_ERROR = "syntax_error"
    SCHEMA_ERROR = "schema_error"  # unknown table or column
    EXECUTION_ERROR = "execution_error"  # other runtime errors (types, functions, ...)
    TIMEOUT = "timeout"
    EMPTY_RESULT = "empty_result"  # ran, but returned nothing
    WRONG_RESULT = "wrong_result"  # ran, but differs from the trusted answer


DESCRIPTIONS = {
    FailureType.LLM_ERROR: "The model provider could not be reached or returned an error.",
    FailureType.REFUSAL: "The model declined to answer.",
    FailureType.NO_SQL: "The model's reply did not contain SQL.",
    FailureType.GUARD_REJECTED: "The SQL guard blocked the query (not a single read-only SELECT).",
    FailureType.SYNTAX_ERROR: "The SQL could not be parsed by the database.",
    FailureType.SCHEMA_ERROR: "The SQL used a table or column that does not exist.",
    FailureType.EXECUTION_ERROR: "The SQL failed while running.",
    FailureType.TIMEOUT: "The query ran longer than the time limit.",
    FailureType.EMPTY_RESULT: "The query returned no rows.",
    FailureType.WRONG_RESULT: "The result differs from the trusted query's result.",
}

_SCHEMA_HINTS = (
    "no such column", "no such table", "does not exist", "not found in from clause",
    "referenced column", "table with name", "column with name", "binder error",
    "catalog error", "ambiguous column", "unknown table",
)


def classify_query_error(kind: str, message: str) -> FailureType:
    """Map a QueryError kind + message to a FailureType."""
    if kind == "guard_rejected":
        return FailureType.GUARD_REJECTED
    if kind == "timeout":
        return FailureType.TIMEOUT
    if kind == "syntax_error":
        return FailureType.SYNTAX_ERROR
    m = message.lower()
    if any(h in m for h in _SCHEMA_HINTS):
        return FailureType.SCHEMA_ERROR
    if "syntax error" in m or "parser error" in m:
        return FailureType.SYNTAX_ERROR
    return FailureType.EXECUTION_ERROR
