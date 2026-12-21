import pytest

from t2s.db.base import QueryError
from t2s.db.registry import get_database


@pytest.fixture(scope="module")
def tpch():
    return get_database("tpch")


@pytest.fixture(scope="module")
def schools():
    if not __import__('conftest').HAS_BIRD:
        pytest.skip('BIRD dev set not downloaded')
    return get_database("california_schools")


def test_tpch_tables(tpch):
    assert tpch.list_tables() == ["customer", "lineitem", "nation", "orders", "part", "partsupp", "region", "supplier"]


def test_execute_and_truncate(tpch):
    r = tpch.execute("SELECT n_name FROM nation", max_rows=10)
    assert len(r.rows) == 10 and r.truncated and r.columns == ["n_name"]


def test_guard_runs_before_db(tpch):
    with pytest.raises(QueryError) as e:
        tpch.execute("DELETE FROM nation")
    assert e.value.kind == "guard_rejected"


def test_duckdb_connection_itself_is_read_only(tpch):
    # Skip the guard and go straight to the connection: the database must still refuse.
    for sql in ["DELETE FROM nation", "CREATE TABLE z(a INT)", "SELECT * FROM read_csv('data/README.md')"]:
        with pytest.raises(QueryError):
            tpch._execute_raw(sql, 5, 5)
    assert tpch.execute("SELECT COUNT(*) FROM nation").rows == [(25,)]


def test_duckdb_timeout(tpch):
    with pytest.raises(QueryError) as e:
        tpch.execute("SELECT COUNT(*) FROM lineitem a, lineitem b", timeout_s=0.5)
    assert e.value.kind == "timeout"


def test_sqlite_read_only_and_authorizer(schools):
    for sql in ["DELETE FROM frpm", "ATTACH 'x.db' AS y", "PRAGMA writable_schema=1"]:
        with pytest.raises(QueryError):
            schools._execute_raw(sql, 5, 5)


def test_sqlite_uses_sqlite_semantics(schools):
    # Integer division stays integer in SQLite (DuckDB would return 2.5).
    assert schools.execute("SELECT 5 / 2").rows == [(2,)]


def test_describe_has_bird_descriptions(schools):
    info = schools.describe_table("frpm")
    assert info.row_count > 0
    assert any(c.description for c in info.columns)


def test_unknown_db():
    with pytest.raises(KeyError):
        get_database("nope")
