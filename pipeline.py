"""Rebuild everything from scratch (synthetic data).

    python -m pipeline

Runs, in order, and stops at the first failure:
  1. data_gen.generate         synthetic raw data + ground truth
  2. data_gen.validate         checks on the raw data
  3. sql.build                 DuckDB warehouse
  4. data_gen.validate --sql   warehouse vs ground truth
  5. analysis.run_all          Phase 3 analyses
  6. data_gen.validate --analysis   results vs ground truth (one accepted failure)
  7. powerbi.export            Power BI tables + expected values
  8. story.build               story page + management memo
"""
import subprocess
import sys
import time

STEPS = [
    ["data_gen.generate"],
    ["data_gen.validate"],
    ["sql.build"],
    ["data_gen.validate", "--sql"],
    ["analysis.run_all"],
    ["data_gen.validate", "--analysis"],
    ["powerbi.export"],
    ["story.build"],
]


def main() -> None:
    t0 = time.time()
    for i, step in enumerate(STEPS, 1):
        print(f"\n=== [{i}/{len(STEPS)}] python -m {' '.join(step)} ===", flush=True)
        t = time.time()
        result = subprocess.run([sys.executable, "-m", *step])
        if result.returncode != 0:
            print(f"\nPipeline stopped: step {i} (python -m {' '.join(step)}) failed.")
            sys.exit(result.returncode)
        print(f"--- done in {time.time() - t:.0f}s", flush=True)
    print(f"\nPipeline finished in {(time.time() - t0) / 60:.1f} min.")


if __name__ == "__main__":
    main()
