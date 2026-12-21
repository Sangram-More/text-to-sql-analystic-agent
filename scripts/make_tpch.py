"""Create data/tpch.duckdb with DuckDB's built-in TPC-H generator.

Used by Docker builds and CI, where the 270 MB file is not in git.
  python scripts/make_tpch.py            # scale factor 1 (6M line items, ~30-60 s)
  python scripts/make_tpch.py --sf 0.1   # smaller, for quick experiments
"""
import argparse
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sf", type=float, default=1.0, help="TPC-H scale factor (golden answers assume 1)")
    ap.add_argument("--out", default=str(ROOT / "data" / "tpch.duckdb"))
    ap.add_argument("--force", action="store_true", help="rebuild even if the file exists")
    args = ap.parse_args()
    out = Path(args.out)
    if out.exists() and not args.force:
        print(f"{out} already exists; use --force to rebuild")
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    con = duckdb.connect(str(out))
    con.execute("INSTALL tpch")
    con.execute("LOAD tpch")
    con.execute(f"CALL dbgen(sf={args.sf})")
    n = con.execute("SELECT COUNT(*) FROM lineitem").fetchone()[0]
    con.close()
    print(f"Wrote {out} with {n:,} line items")


if __name__ == "__main__":
    main()
