# Eval report: tpch with ollama/qwen2.5-coder:7b

Run `eval-20261222-141327-7a4c91`, 2026-12-22T14:41:58. Hints on.

| Metric | Value |
|---|---|
| Questions scored | 26 (skipped 0 with failing trusted SQL) |
| **Execution accuracy** | **76.9%** |
| Total cost | $0.0000 |
| Cost per query (avg / p95) | $0.00000 / $0.00000 |
| Latency (avg / p95) | 65.71s / 217.35s |
| Tokens in / out | 96,303 / 2,077 |
| Avg attempts per question | 1.15 |

## By difficulty

| Difficulty | Questions | Accuracy |
|---|---:|---:|
| challenging | 6 | 16.7% |
| moderate | 11 | 90.9% |
| simple | 9 | 100.0% |

## By database

| Database | Questions | Accuracy |
|---|---:|---:|
| tpch | 26 | 76.9% |

## Failure types

| Failure | Count |
|---|---:|
| wrong_result | 5 |
| schema_error | 1 |

## First failures

**tpch-020** (tpch, moderate, schema_error): What is the average number of days between order date and ship date?

- Agent SQL: `SELECT AVG(DATE_PART('day', l_shipdate - o_orderdate)) AS avg_days_between_order_and_ship FROM orders JOIN lineitem ON o_orderkey = l_orderkey`
- Trusted SQL: `SELECT ROUND(AVG(l_shipdate - o_orderdate), 2) AS avg_days_to_ship FROM lineitem JOIN orders ON l_orderkey = o_orderkey`
- Error: Binder Error: No function matches the given name and argument types 'date_part(STRING_LITERAL, BIGINT)'. You might need to add explicit type casts.
	Candidate functions:
	date_part(part_list VARCHAR[], ts DATE) -> STRUCT
	date_part(part_list VARCHAR[], ts INTERVAL) -> STRUCT
	date_part(part_list VAR

**tpch-022** (tpch, challenging, wrong_result): Which 10 unshipped orders in the BUILDING segment have the highest revenue, for orders placed before 1995-03-15 with line items shipped after that date?

- Agent SQL: `SELECT      o_orderkey,      o_totalprice AS revenue,      o_orderdate,      l_shipdate,      c_mktsegment FROM      orders o JOIN      lineitem l ON o.o_orderkey = l.l_orderkey JOIN      customer c ON o.o_custkey = c.c_custkey WHERE      o_orderdate < DATE '1995-03-15'      AND l_linenumber = 1      AND l_shipdate > DATE '1995-03-15'      AND c_mktsegment = 'BUILDING' ORDER BY      revenue DESC L`
- Trusted SQL: `SELECT l_orderkey, ROUND(SUM(l_extendedprice * (1 - l_discount)), 2) AS revenue, o_orderdate, o_shippriority FROM customer JOIN orders ON c_custkey = o_custkey JOIN lineitem ON l_orderkey = o_orderkey WHERE c_mktsegment = 'BUILDING'   AND o_orderdate < DATE '1995-03-15'   AND l_shipdate > DATE '1995-03-15' GROUP BY l_orderkey, o_orderdate, o_shippriority ORDER BY revenue DESC, o_orderdate LIMIT 10`

**tpch-023** (tpch, challenging, wrong_result): What was the revenue of each Asian nation in 1994, from customers and suppliers in the same nation?

- Agent SQL: `SELECT n_name, ROUND(SUM(l_extendedprice * (1 - l_discount)), 2) AS revenue FROM lineitem JOIN orders ON l_orderkey = o_orderkey JOIN customer ON o_custkey = c_custkey JOIN supplier ON l_suppkey = s_suppkey JOIN nation ON c_nationkey = n_nationkey AND s_nationkey = n_nationkey JOIN region ON n_regionkey = r_regionkey WHERE r_name = 'ASIA' AND l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '`
- Trusted SQL: `SELECT n_name, ROUND(SUM(l_extendedprice * (1 - l_discount)), 2) AS revenue FROM customer JOIN orders ON c_custkey = o_custkey JOIN lineitem ON l_orderkey = o_orderkey JOIN supplier ON l_suppkey = s_suppkey AND c_nationkey = s_nationkey JOIN nation ON s_nationkey = n_nationkey JOIN region ON n_regionkey = r_regionkey WHERE r_name = 'ASIA'   AND o_orderdate >= DATE '1994-01-01' AND o_orderdate < DA`

**tpch-024** (tpch, challenging, wrong_result): How much extra revenue would have come in 1994 from line items with a discount between 0.05 and 0.07 and quantity under 24, if those discounts had not been given?

- Agent SQL: `SELECT SUM(l_extendedprice * l_discount) AS extra_revenue FROM lineitem WHERE l_discount BETWEEN 0.05 AND 0.07   AND l_quantity < 24   AND l_shipdate < DATE '1994-01-01' LIMIT 100001`
- Trusted SQL: `SELECT ROUND(SUM(l_extendedprice * l_discount), 2) AS revenue FROM lineitem WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01'   AND l_discount BETWEEN 0.05 AND 0.07   AND l_quantity < 24`

**tpch-025** (tpch, challenging, wrong_result): Which supplier nation earned the most revenue in 1996, and how much?

- Agent SQL: `SELECT n_name, ROUND(SUM(l_extendedprice * (1 - l_discount)), 2) AS revenue FROM customer JOIN orders ON c_custkey = o_custkey JOIN lineitem ON l_orderkey = o_orderkey JOIN supplier ON l_suppkey = s_suppkey AND c_nationkey = s_nationkey JOIN nation ON s_nationkey = n_nationkey JOIN region ON n_regionkey = r_regionkey WHERE r_name = 'EUROPE'   AND o_orderdate >= DATE '1996-01-01' AND o_orderdate < `
- Trusted SQL: `SELECT n_name, ROUND(SUM(l_extendedprice * (1 - l_discount)), 2) AS revenue FROM lineitem JOIN supplier ON l_suppkey = s_suppkey JOIN nation ON s_nationkey = n_nationkey WHERE l_shipdate >= DATE '1996-01-01' AND l_shipdate < DATE '1997-01-01' GROUP BY n_name ORDER BY revenue DESC LIMIT 1`

**tpch-026** (tpch, challenging, wrong_result): What is the month-over-month growth in order count during 1997?

- Agent SQL: `WITH monthly_orders AS (     SELECT          EXTRACT(YEAR FROM o_orderdate) AS year,         EXTRACT(MONTH FROM o_orderdate) AS month,         COUNT(*) AS order_count     FROM orders     WHERE EXTRACT(YEAR FROM o_orderdate) = 1997     GROUP BY year, month ) SELECT      month,     order_count,     LAG(order_count) OVER (ORDER BY month) AS prev_month_count,     ROUND(((order_count - LAG(order_count)`
- Trusted SQL: `WITH m AS (   SELECT MONTH(o_orderdate) AS month, COUNT(*) AS orders   FROM orders   WHERE o_orderdate >= DATE '1997-01-01' AND o_orderdate < DATE '1998-01-01'   GROUP BY month ) SELECT month, orders,        ROUND(100.0 * (orders - LAG(orders) OVER (ORDER BY month)) / LAG(orders) OVER (ORDER BY month), 2) AS growth_pct FROM m ORDER BY month`
