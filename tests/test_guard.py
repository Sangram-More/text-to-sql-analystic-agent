import pytest

from t2s.guard.sql_guard import check_sql

ALLOWED = [
    "SELECT 1",
    "select r_name from region",
    "WITH a AS (SELECT 1 AS x) SELECT x FROM a",
    "SELECT 1 UNION ALL SELECT 2",
    "SELECT * FROM t LIMIT 5;",
    "SELECT `Free Meal Count (K-12)` FROM frpm",
]
BLOCKED = [
    ("DROP TABLE region", "DROP"),
    ("DELETE FROM region", "DELETE"),
    ("UPDATE region SET r_name='x'", "UPDATE"),
    ("INSERT INTO region VALUES (9,'x','y')", "INSERT"),
    ("CREATE TABLE x AS SELECT 1", "CREATE"),
    ("SELECT 1; DROP TABLE region", "one statement"),
    ("ATTACH 'evil.db' AS e", "ATTACH"),
    ("COPY region TO 'out.csv'", "COPY"),
    ("PRAGMA table_info(region)", "PRAGMA"),
    ("SET threads=1", "SET"),
    ("SELECT * FROM read_csv('secrets.csv')", "not allowed"),
    ("SELECT * FROM 'data/secrets.csv'", "files"),
    ("SELECT read_text('C:/x.txt')", "not allowed"),
    ("SELECT * FROM glob('*')", "not allowed"),
    ("SELECT load_extension('x')", "not allowed"),
    ("", "Empty"),
]


@pytest.mark.parametrize("sql", ALLOWED)
def test_allowed(sql):
    assert check_sql(sql, "sqlite" if "`" in sql else "duckdb").ok


@pytest.mark.parametrize("sql,why", BLOCKED)
def test_blocked(sql, why):
    r = check_sql(sql, "duckdb")
    assert not r.ok
    assert why.lower() in r.reason.lower()


def test_limit_added_only_when_missing():
    r = check_sql("SELECT * FROM region -- comment", max_rows=10)
    assert r.limit_added and r.sql.endswith("\nLIMIT 10")
    r = check_sql("SELECT * FROM region LIMIT 3;", max_rows=10)
    assert not r.limit_added and r.sql == "SELECT * FROM region LIMIT 3"


def test_sqlite_dialect_for_bird():
    assert check_sql("SELECT CAST(a AS REAL) / b FROM t WHERE c LIKE 'x%'", "sqlite").ok
