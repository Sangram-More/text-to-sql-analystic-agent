# Eval report: tpch with ollama/qwen2.5:7b

Run `eval-20261221-151153-69ab3a`, 2026-12-21T15:51:51. Hints on.

| Metric | Value |
|---|---|
| Questions scored | 26 (skipped 0 with failing trusted SQL) |
| **Execution accuracy** | **76.9%** |
| Total cost | $0.0000 |
| Cost per query (avg / p95) | $0.00000 / $0.00000 |
| Latency (avg / p95) | 92.07s / 189.91s |
| Tokens in / out | 98,851 / 1,982 |
| Avg attempts per question | 1.19 |

## By difficulty

| Difficulty | Questions | Accuracy |
|---|---:|---:|
| challenging | 6 | 33.3% |
| moderate | 11 | 81.8% |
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

**tpch-013** (tpch, moderate, schema_error): Who are the top 10 customers by total order value?

- Agent SQL: `SELECT c.cust_name, ROUND(SUM(o.o_totalprice), 2) AS total_order_value FROM customer c JOIN orders o ON c.custkey = o.o_custkey GROUP BY c.cust_name ORDER BY total_order_value DESC LIMIT 10`
- Trusted SQL: `SELECT c_name, ROUND(SUM(o_totalprice), 2) AS order_value FROM orders JOIN customer ON o_custkey = c_custkey GROUP BY c_name ORDER BY order_value DESC LIMIT 10`
- Error: Binder Error: Table "c" does not have a column named "custkey"

Candidate bindings: : "c_custkey"

LINE 3: JOIN orders o ON c.custkey = o.o_custkey
                         ^^^^^^^^^

**tpch-018** (tpch, moderate, wrong_result): Which 5 part brands have the highest total revenue?

- Agent SQL: `SELECT p_brand, ROUND(SUM(l_extendedprice * (1 - l_discount)), 2) AS total_revenue FROM lineitem JOIN partsupp ON l_suppkey = ps_suppkey JOIN part ON p_partkey = ps_partkey GROUP BY p_brand ORDER BY total_revenue DESC LIMIT 5`
- Trusted SQL: `SELECT p_brand, ROUND(SUM(l_extendedprice * (1 - l_discount)), 2) AS revenue FROM lineitem JOIN part ON l_partkey = p_partkey GROUP BY p_brand ORDER BY revenue DESC LIMIT 5`

**tpch-022** (tpch, challenging, wrong_result): Which 10 unshipped orders in the BUILDING segment have the highest revenue, for orders placed before 1995-03-15 with line items shipped after that date?

- Agent SQL: `SELECT o.o_orderkey, o.o_totalprice AS revenue FROM orders o JOIN lineitem l ON o.o_orderkey = l.l_orderkey WHERE o.o_orderstatus = 'O'   AND o.o_orderdate < '1995-03-15'   AND l.l_linestatus = 'F' ORDER BY o.o_totalprice DESC LIMIT 10`
- Trusted SQL: `SELECT l_orderkey, ROUND(SUM(l_extendedprice * (1 - l_discount)), 2) AS revenue, o_orderdate, o_shippriority FROM customer JOIN orders ON c_custkey = o_custkey JOIN lineitem ON l_orderkey = o_orderkey WHERE c_mktsegment = 'BUILDING'   AND o_orderdate < DATE '1995-03-15'   AND l_shipdate > DATE '1995-03-15' GROUP BY l_orderkey, o_orderdate, o_shippriority ORDER BY revenue DESC, o_orderdate LIMIT 10`

**tpch-023** (tpch, challenging, wrong_result): What was the revenue of each Asian nation in 1994, from customers and suppliers in the same nation?

- Agent SQL: `SELECT n_name, SUM(l_extendedprice * (1 - l_discount)) AS revenue FROM lineitem JOIN orders ON l_orderkey = o_orderkey JOIN customer ON o_custkey = c_custkey JOIN supplier ON l_suppkey = s_suppkey JOIN nation ON c_nationkey = s_nationkey AND c_nationkey = n_nationkey WHERE o_orderdate >= DATE '1994-01-01' AND o_orderdate < DATE '1995-01-01' GROUP BY n_name ORDER BY revenue DESC LIMIT 100001`
- Trusted SQL: `SELECT n_name, ROUND(SUM(l_extendedprice * (1 - l_discount)), 2) AS revenue FROM customer JOIN orders ON c_custkey = o_custkey JOIN lineitem ON l_orderkey = o_orderkey JOIN supplier ON l_suppkey = s_suppkey AND c_nationkey = s_nationkey JOIN nation ON s_nationkey = n_nationkey JOIN region ON n_regionkey = r_regionkey WHERE r_name = 'ASIA'   AND o_orderdate >= DATE '1994-01-01' AND o_orderdate < DA`

**tpch-025** (tpch, challenging, wrong_result): Which supplier nation earned the most revenue in 1996, and how much?

- Agent SQL: `SELECT n_name AS supplier_nation, SUM(l_extendedprice * (1 - l_discount)) AS total_revenue FROM supplier JOIN lineitem ON l_suppkey = s_suppkey JOIN orders ON l_orderkey = o_orderkey JOIN customer ON o_custkey = c_custkey JOIN nation ON s_nationkey = n_nationkey WHERE o_orderdate >= DATE '1996-01-01' AND o_orderdate < DATE '1997-01-01' GROUP BY n_name ORDER BY total_revenue DESC LIMIT 1`
- Trusted SQL: `SELECT n_name, ROUND(SUM(l_extendedprice * (1 - l_discount)), 2) AS revenue FROM lineitem JOIN supplier ON l_suppkey = s_suppkey JOIN nation ON s_nationkey = n_nationkey WHERE l_shipdate >= DATE '1996-01-01' AND l_shipdate < DATE '1997-01-01' GROUP BY n_name ORDER BY revenue DESC LIMIT 1`

**tpch-026** (tpch, challenging, wrong_result): What is the month-over-month growth in order count during 1997?

- Agent SQL: `SELECT      DATE_TRUNC('month', o_orderdate) AS month,      COUNT(*) AS order_count,      LAG(COUNT(*)) OVER (ORDER BY DATE_TRUNC('month', o_orderdate)) AS prev_month_order_count,      (COUNT(*) - LAG(COUNT(*)) OVER (ORDER BY DATE_TRUNC('month', o_orderdate))) * 100.0 / LAG(COUNT(*)) OVER (ORDER BY DATE_TRUNC('month', o_orderdate)) AS month_over_month_growth_percentage FROM      orders WHERE      `
- Trusted SQL: `WITH m AS (   SELECT MONTH(o_orderdate) AS month, COUNT(*) AS orders   FROM orders   WHERE o_orderdate >= DATE '1997-01-01' AND o_orderdate < DATE '1998-01-01'   GROUP BY month ) SELECT month, orders,        ROUND(100.0 * (orders - LAG(orders) OVER (ORDER BY month)) / LAG(orders) OVER (ORDER BY month), 2) AS growth_pct FROM m ORDER BY month`
