from decimal import Decimal

from conftest import requires_bird

from t2s.golden.retriever import GoldenRetriever, text_similarity
from t2s.golden.store import get_golden_store
from t2s.verify.verifier import bird_match, results_match


def test_results_match_rules():
    assert results_match([(4495.5052,)], [(Decimal("4495.51"),)])
    assert results_match([("a", 1), ("b", 2)], [("b", 2), ("a", 1)])
    assert not results_match([("a", 1), ("b", 2)], [("b", 2), ("a", 1)], order_matters=True)
    assert results_match([(1, "x")], [("x", 1)])  # column order ignored
    assert not results_match([(1,)], [(2,)])
    assert not results_match([(1,)], [(1,), (1,)])
    assert results_match([(None,)], [(None,)])


def test_bird_match_is_set_equality():
    assert bird_match([(1,), (1,)], [(1,)])
    assert not bird_match([(1,)], [(2,)])


def test_golden_store_loaded():
    gs = get_golden_store()
    if __import__('conftest').HAS_BIRD:
        assert len(gs.filter(source="bird")) == 1534
    assert len(gs.filter(source="custom")) >= 20
    assert len({q.id for q in gs.queries}) == len(gs.queries)


def test_retriever_finds_similar_and_exact():
    r = GoldenRetriever(get_golden_store())
    hits = r.similar("top customers by order value", "tpch", k=3)
    assert hits and hits[0].query.id == "tpch-013"
    m = r.best_match("how many orders were placed in 1995", "tpch")
    assert m and m.query.id == "tpch-002"
    assert r.best_match("What is the weather on Mars?", "tpch") is None
    assert r.similar("anything", "tpch", exclude_ids={q.id for q in get_golden_store().for_db("tpch")}) == []


def test_text_similarity_bounds():
    assert text_similarity("a b c", "a b c") == 1.0
    assert text_similarity("customers", "planets") < 0.5
