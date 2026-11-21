"""Shared fixture: build one fresh warehouse from data/raw for all SQL tests (synthetic data)."""
from pathlib import Path

import duckdb
import pytest

from sql.build import build

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"


@pytest.fixture(scope="session")
def con(tmp_path_factory):
    if not (RAW / "beeeuro_ledger.parquet").exists():
        pytest.skip("data/raw is empty: run `python -m data_gen.generate` first")
    db = tmp_path_factory.mktemp("db") / "test.duckdb"
    build(db, RAW, verbose=False)
    c = duckdb.connect(str(db), read_only=True)
    yield c
    c.close()
