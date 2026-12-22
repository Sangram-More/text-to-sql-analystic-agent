"""Eval runner: sends trusted questions through the agent and scores the answers.

Examples:
  python evals/run_evals.py --suite tpch
  python evals/run_evals.py --suite bird --limit 100 --seed 7
  python evals/run_evals.py --suite bird --db formula_1 --difficulty simple
  python evals/run_evals.py --suite bird --provider openai --model gpt-5
  python evals/run_evals.py --suite all --check-gold      # no LLM: just runs the trusted SQL

Writes reports/<time>_<suite>_<model>.json and .md and records every question
in the metrics store, so the dashboard can compare runs and models.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
import uuid
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from t2s.config import get_settings
from t2s.db.base import QueryError
from t2s.db.registry import get_database
from t2s.golden.store import GoldenQuery, get_golden_store
from t2s.metrics.failure_types import FailureType
from t2s.verify.verifier import bird_match, results_match

GOLD_MAX_ROWS = 100_000


@dataclass
class EvalItem:
    q: GoldenQuery
    correct: bool | None  # None = trusted SQL itself failed, question skipped
    failure_type: str
    pred_sql: str | None = None
    error: str | None = None
    cost: float = 0.0
    latency_ms: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    attempts: int = 0


def select_queries(args) -> list[GoldenQuery]:
    store = get_golden_store()
    source = {"tpch": "custom", "bird": "bird", "all": None}[args.suite]
    qs = store.filter(source=source, db_id=args.db, difficulty=args.difficulty)
    if args.ids:
        wanted = set(args.ids.split(","))
        qs = [q for q in qs if q.id in wanted]
    if args.limit and len(qs) > args.limit:
        rng = random.Random(args.seed)
        qs = rng.sample(qs, args.limit)
    # Group by database: a local model can reuse the cached schema part of the prompt.
    qs.sort(key=lambda q: (q.db_id, q.id))
    return qs


def compare(q: GoldenQuery, pred_rows, gold_rows) -> bool:
    if q.source == "bird":
        # BIRD's official rule, plus our tolerant check so float noise isn't counted as wrong.
        return bird_match(pred_rows, gold_rows) or results_match(pred_rows, gold_rows, ignore_column_order=False)
    return results_match(pred_rows, gold_rows, order_matters=q.order_matters)


def eval_one(agent, q: GoldenQuery, args) -> EvalItem:
    db = get_database(q.db_id)
    try:
        gold = db.execute(q.sql, max_rows=GOLD_MAX_ROWS, timeout_s=args.timeout)
    except QueryError as e:
        return EvalItem(q, None, "gold_error", error=f"Trusted SQL failed: {e}")

    if args.check_gold:
        return EvalItem(q, True, FailureType.NONE.value, pred_sql=q.sql, latency_ms=gold.elapsed_ms)

    r = agent.ask(
        q.question,
        q.db_id,
        evidence=q.evidence if args.evidence and q.evidence else None,
        provider=args.provider,
        model=args.model,
        synthesize=False,
        verify=False,
        record=False,
        exclude_golden_ids={q.id},  # never show the model the answer it is graded on
        max_rows=GOLD_MAX_ROWS,
    )
    base = dict(
        pred_sql=r.sql, error=r.error, cost=r.cost_usd, latency_ms=r.latency_ms,
        input_tokens=r.input_tokens, output_tokens=r.output_tokens, attempts=len(r.attempts),
    )
    if not r.success:
        return EvalItem(q, False, r.failure_type.value, **base)
    ok = compare(q, r.rows, gold.rows)
    ft = FailureType.NONE.value if ok else FailureType.WRONG_RESULT.value
    return EvalItem(q, ok, ft, **base)


def _pct(x):
    return "n/a" if x is None else f"{100 * x:.1f}%"


def _p95(xs):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(0.95 * (len(xs) - 1))))] if xs else None


def summarize(items: list[EvalItem]) -> dict:
    scored = [i for i in items if i.correct is not None]
    acc = sum(i.correct for i in scored) / len(scored) if scored else None

    def group(key):
        out = {}
        g = defaultdict(list)
        for i in scored:
            g[key(i)].append(i)
        for k, v in sorted(g.items()):
            out[k] = {"n": len(v), "accuracy": sum(x.correct for x in v) / len(v)}
        return out

    costs = [i.cost for i in scored]
    lats = [i.latency_ms for i in scored]
    return {
        "questions": len(items),
        "scored": len(scored),
        "skipped_gold_errors": len(items) - len(scored),
        "execution_accuracy": acc,
        "by_difficulty": group(lambda i: i.q.difficulty),
        "by_database": group(lambda i: i.q.db_id),
        "failure_types": dict(Counter(i.failure_type for i in scored if i.failure_type != "none").most_common()),
        "total_cost_usd": round(sum(costs), 6),
        "avg_cost_usd": sum(costs) / len(costs) if costs else None,
        "p95_cost_usd": _p95(costs),
        "avg_latency_ms": sum(lats) / len(lats) if lats else None,
        "p95_latency_ms": _p95(lats),
        "input_tokens": sum(i.input_tokens for i in scored),
        "output_tokens": sum(i.output_tokens for i in scored),
        "avg_attempts": sum(i.attempts for i in scored) / len(scored) if scored else None,
    }


def _examples_note(n: int | None) -> str:
    if n is None:
        from t2s.config import get_settings

        n = get_settings().num_examples
    if n == 0:
        return " Zero-shot: no trusted examples in the prompt."
    return (f" Up to {n} trusted examples per question, retrieved from other questions on the same database"
            " (the graded question is always excluded).")


def write_reports(run_id, args, model_label, summary, items, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe_model = model_label.replace("/", "_").replace(":", "_")
    base = out_dir / f"{stamp}_{args.suite}_{safe_model}"
    payload = {
        "run_id": run_id,
        "created": datetime.now().isoformat(timespec="seconds"),
        "suite": args.suite,
        "model": model_label,
        "settings": {k: v for k, v in vars(args).items()},
        "summary": summary,
        "items": [
            {
                "id": i.q.id, "db_id": i.q.db_id, "difficulty": i.q.difficulty, "question": i.q.question,
                "correct": i.correct, "failure_type": i.failure_type, "gold_sql": i.q.sql,
                "pred_sql": i.pred_sql, "error": i.error, "cost_usd": i.cost, "latency_ms": i.latency_ms,
                "attempts": i.attempts,
            }
            for i in items
        ],
    }
    json_path = base.with_suffix(".json")
    json_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")

    s = summary
    lines = [
        f"# Eval report: {args.suite} with {model_label}",
        "",
        f"Run `{run_id}`, {payload['created']}. Hints {'on' if args.evidence else 'off'}."
        + (" Trusted-SQL check only (no model)." if args.check_gold else "")
        + ("" if args.check_gold else _examples_note(getattr(args, "examples", None))),
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Questions scored | {s['scored']} (skipped {s['skipped_gold_errors']} with failing trusted SQL) |",
        f"| **Execution accuracy** | **{_pct(s['execution_accuracy'])}** |",
        f"| Total cost | ${s['total_cost_usd']:.4f} |",
        f"| Cost per query (avg / p95) | ${(s['avg_cost_usd'] or 0):.5f} / ${(s['p95_cost_usd'] or 0):.5f} |",
        f"| Latency (avg / p95) | {(s['avg_latency_ms'] or 0) / 1000:.2f}s / {(s['p95_latency_ms'] or 0) / 1000:.2f}s |",
        f"| Tokens in / out | {s['input_tokens']:,} / {s['output_tokens']:,} |",
        f"| Avg attempts per question | {(s['avg_attempts'] or 0):.2f} |",
        "",
        "## By difficulty",
        "",
        "| Difficulty | Questions | Accuracy |",
        "|---|---:|---:|",
        *[f"| {k} | {v['n']} | {_pct(v['accuracy'])} |" for k, v in s["by_difficulty"].items()],
        "",
        "## By database",
        "",
        "| Database | Questions | Accuracy |",
        "|---|---:|---:|",
        *[f"| {k} | {v['n']} | {_pct(v['accuracy'])} |" for k, v in s["by_database"].items()],
        "",
        "## Failure types",
        "",
        "| Failure | Count |",
        "|---|---:|",
        *([f"| {k} | {v} |" for k, v in s["failure_types"].items()] or ["| none | 0 |"]),
        "",
    ]
    wrong = [i for i in items if i.correct is False][:30]
    if wrong:
        lines += ["## First failures", ""]
        for i in wrong:
            lines += [
                f"**{i.q.id}** ({i.q.db_id}, {i.q.difficulty}, {i.failure_type}): {i.q.question}",
                "",
                f"- Agent SQL: `{(i.pred_sql or '-').replace(chr(10), ' ')[:400]}`",
                f"- Trusted SQL: `{i.q.sql.replace(chr(10), ' ')[:400]}`",
                *([f"- Error: {i.error[:300]}"] if i.error else []),
                "",
            ]
    gold_err = [i for i in items if i.correct is None]
    if gold_err:
        lines += ["## Skipped (trusted SQL failed)", ""] + [f"- {i.q.id}: {i.error[:200]}" for i in gold_err[:30]] + [""]
    md_path = base.with_suffix(".md")
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Score the text-to-SQL agent on trusted questions.")
    ap.add_argument("--suite", choices=["tpch", "bird", "all"], default="tpch")
    ap.add_argument("--db", help="only this database (e.g. formula_1)")
    ap.add_argument("--difficulty", choices=["simple", "moderate", "challenging"])
    ap.add_argument("--ids", help="comma-separated golden ids, e.g. tpch-001,bird-12")
    ap.add_argument("--limit", type=int, help="random sample of this many questions")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--provider", help="override LLM_PROVIDER")
    ap.add_argument("--model", help="override LLM_MODEL")
    ap.add_argument("--no-evidence", dest="evidence", action="store_false", help="hide the hints (harder)")
    ap.add_argument("--examples", type=int, default=None,
                    help="trusted examples shown per question (default NUM_EXAMPLES; 0 = zero-shot). "
                         "Examples are other trusted questions on the same database; the graded one is always excluded")
    ap.add_argument("--workers", type=int, default=4, help="questions run in parallel")
    ap.add_argument("--timeout", type=float, default=60.0, help="seconds per trusted query")
    ap.add_argument("--check-gold", action="store_true", help="only run the trusted SQL; no LLM, no cost")
    ap.add_argument("--no-record", dest="record", action="store_false", help="don't write to the metrics store")
    ap.add_argument("--min-accuracy", type=float, default=None,
                    help="exit with code 1 if accuracy is below this (0-1); used by CI as a quality gate")
    args = ap.parse_args(argv)

    s = get_settings()
    qs = select_queries(args)
    if not qs:
        print("No questions match those filters.")
        return 1

    agent = None
    model_label = "trusted-sql"
    if not args.check_gold:
        from t2s.agent.orchestrator import get_agent
        from t2s.llm.factory import get_provider

        agent = get_agent()
        if args.examples is not None:
            agent.settings.num_examples = args.examples
        llm = get_provider(args.provider, args.model)
        model_label = f"{llm.name}/{llm.model}"
    run_id = f"eval-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"
    print(f"{run_id}: {len(qs)} questions, suite={args.suite}, model={model_label}")

    items: list[EvalItem] = []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {pool.submit(eval_one, agent, q, args): q for q in qs}  # submitted in db order
        for n, fut in enumerate(as_completed(futures), 1):
            q = futures[fut]
            try:
                item = fut.result()
            except Exception as e:  # keep going; one crash shouldn't kill a long run
                item = EvalItem(q, False, "crash", error=repr(e))
            items.append(item)
            mark = {True: "ok ", False: "BAD", None: "skp"}[item.correct]
            print(f"[{n:>4}/{len(qs)}] {mark} {q.id:<14} {item.failure_type:<16} ${item.cost:.4f}", flush=True)
            if args.record and not args.check_gold and item.correct is not None:
                from t2s.metrics.store import get_metrics_store

                get_metrics_store().record(
                    source="eval", eval_run_id=run_id, db_id=q.db_id, question=q.question, sql=item.pred_sql,
                    provider=model_label.split("/", 1)[0], model=model_label.split("/", 1)[1],
                    success=int(item.failure_type not in {"llm_error", "refusal", "no_sql", "guard_rejected",
                                                            "syntax_error", "schema_error", "execution_error",
                                                            "timeout", "crash"}),
                    correct=int(bool(item.correct)), verification="verified" if item.correct else "differs",
                    golden_id=q.id, failure_type=item.failure_type, error=item.error, attempts=item.attempts,
                    input_tokens=item.input_tokens, output_tokens=item.output_tokens, cost_usd=item.cost,
                    latency_ms=item.latency_ms, difficulty=q.difficulty,
                )

    items.sort(key=lambda i: i.q.id)
    summary = summarize(items)
    json_path, md_path = write_reports(run_id, args, model_label, summary, items, s.reports_dir)
    print(
        f"\nExecution accuracy: {_pct(summary['execution_accuracy'])} on {summary['scored']} questions "
        f"| cost ${summary['total_cost_usd']:.4f} | {time.time() - t0:.0f}s"
    )
    print(f"Report: {md_path}\nData:   {json_path}")
    summary_file = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_file:  # show the report on the GitHub Actions run page
        with open(summary_file, "a", encoding="utf-8") as fh:
            fh.write(md_path.read_text(encoding="utf-8") + "\n")
    acc = summary["execution_accuracy"]
    if args.min_accuracy is not None and (acc is None or acc < args.min_accuracy):
        print(f"FAILED quality gate: accuracy {_pct(acc)} is below {_pct(args.min_accuracy)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
