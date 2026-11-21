"""Build the DuckDB warehouse from the synthetic raw files.

Runs every .sql file in sql/<layer>/ in file-name order, layer by layer:
    staging -> core -> dq -> kpi
(dq comes before kpi because cost per MAE uses the unrecovered-refunds check.)
`{raw}` inside the SQL is replaced with the folder of raw Parquet files.
Staging, core and dq are tables; kpi are views on top of them.

Usage (from the repo root):
    python -m sql.build                       # data/raw -> data/processed/bee_bank.duckdb
    python -m sql.build --db path/to/other.duckdb --raw path/to/raw

SYNTHETIC DATA: Bee Bank and BeeEuro are fictional.
"""
import argparse
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
SQL_DIR = Path(__file__).resolve().parent
LAYERS = ["staging", "core", "dq", "kpi"]


def sql_files() -> list[Path]:
    files = []
    for layer in LAYERS:
        folder = SQL_DIR / layer
        if folder.exists():
            files += sorted(folder.glob("*.sql"))
    return files


def build(db_path: Path, raw_dir: Path, verbose: bool = True) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    raw = raw_dir.resolve().as_posix()
    with duckdb.connect(str(db_path)) as con:
        for f in sql_files():
            t0 = time.time()
            con.execute(f.read_text(encoding="utf-8").replace("{raw}", raw))
            if verbose:
                print(f"  {f.parent.name}/{f.name:<38} {time.time() - t0:5.1f}s")


def main() -> None:
    p = argparse.ArgumentParser(description="Build the Bee Bank DuckDB warehouse (synthetic data).")
    p.add_argument("--db", type=Path, default=ROOT / "data" / "processed" / "bee_bank.duckdb")
    p.add_argument("--raw", type=Path, default=ROOT / "data" / "raw")
    args = p.parse_args()
    t0 = time.time()
    build(args.db, args.raw)
    print(f"Built {args.db} in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
