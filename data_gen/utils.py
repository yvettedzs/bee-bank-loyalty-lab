"""Small shared helpers: random streams, day/timestamp conversion, cents, writing files."""
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from data_gen import config

START_TS = pd.Timestamp(config.START)
N_DAYS = (config.END - config.START).days + 1          # 549 days in the window

# Month boundaries as day offsets from START (index 0 = Jul 2024 ... 17 = Dec 2025)
MONTH_STARTS = pd.date_range(config.START, config.END, freq="MS")
MONTH_START_DAY = np.array([(m - START_TS).days for m in MONTH_STARTS])
MONTH_END_DAY = np.append(MONTH_START_DAY[1:], N_DAYS)  # exclusive
N_MONTHS = len(MONTH_STARTS)

SYNTHETIC_METADATA = {
    b"synthetic_data": b"true",
    b"description": b"SYNTHETIC DATA - Bee Bank and BeeEuro are fictional.",
}


def stream(name: str) -> np.random.Generator:
    """An independent random stream per module, all derived from config.SEED.

    Changing how one module draws numbers does not shift the others.
    """
    key = sum((i + 1) * ord(c) for i, c in enumerate(name))
    return np.random.default_rng([config.SEED, key])


def day_to_ts(day, rng: np.random.Generator, first_hour=7, last_hour=23) -> pd.Series:
    """Turn day offsets (from START) into timestamps at a random time of day."""
    day = np.asarray(day)
    seconds = rng.integers(first_hour * 3600, last_hour * 3600, size=day.shape)
    return pd.Series(START_TS + pd.to_timedelta(day, unit="D") + pd.to_timedelta(seconds, unit="s"))


def ts_to_day(ts) -> np.ndarray:
    """Day offset (from START) of a timestamp column."""
    return ((pd.Series(ts) - START_TS).dt.days).to_numpy()


def to_cents(euros) -> np.ndarray:
    """Round euro amounts to whole cents (half up), as int64."""
    return np.floor(np.asarray(euros) * 100 + 0.5).astype(np.int64)


def credit_lags(n: int, rng: np.random.Generator) -> pd.Series:
    """Credit delay after the action: 0-24h for most, 24-48h for the rest (never > 48h)."""
    within_day = rng.random(n) < config.SHARE_CREDITED_WITHIN_24H
    hours = np.where(within_day, rng.uniform(0, 24, n), rng.uniform(24, config.MAX_CREDIT_LAG_HOURS, n))
    return pd.Series(pd.to_timedelta(np.floor(hours * 3600), unit="s"))


def ids(prefix: str, n: int, width: int, start: int = 1) -> np.ndarray:
    """Readable ids such as C000001."""
    numbers = pd.Series(np.arange(start, start + n)).astype(str).str.zfill(width)
    return (prefix + numbers).to_numpy(dtype=object)


def _cents_to_decimal_array(cents: pd.Series) -> pa.Array:
    """Integer cents -> exact DECIMAL(12,2) euros (no floating point on the way)."""
    as_int = pa.array(cents.astype("Int64"), type=pa.int64()).cast(pa.decimal128(19, 0))
    euros = pc.multiply(as_int, pa.scalar(Decimal("0.01"), pa.decimal128(3, 2)))
    return euros.cast(pa.decimal128(12, 2))


def _cents_to_text(cents: pd.Series) -> pd.Series:
    c = cents.astype("Int64")
    sign = np.where(c < 0, "-", "")
    a = c.abs()
    text = sign + (a // 100).astype(str) + "." + (a % 100).astype(str).str.zfill(2)
    return text.where(c.notna(), "")


def write_table(df: pd.DataFrame, name: str, out_dir: Path, write_csv: bool = False,
                cents_cols: dict | None = None) -> None:
    """Write a table as Parquet (tagged synthetic_data=true) and optionally as CSV.

    cents_cols maps internal integer-cent columns to output column names, which
    are stored as DECIMAL(12,2) euros / BeeEuros.
    """
    cents_cols = cents_cols or {}
    out_dir.mkdir(parents=True, exist_ok=True)

    table = pa.Table.from_pandas(df.drop(columns=list(cents_cols)), preserve_index=False)
    for cents_col, out_col in cents_cols.items():
        position = list(df.columns).index(cents_col)
        table = table.add_column(position, out_col, _cents_to_decimal_array(df[cents_col]))
    table = table.replace_schema_metadata({**(table.schema.metadata or {}), **SYNTHETIC_METADATA})
    pq.write_table(table, out_dir / f"{name}.parquet")

    if write_csv:
        csv_df = df.copy()
        for cents_col, out_col in cents_cols.items():
            csv_df[cents_col] = _cents_to_text(csv_df[cents_col])
            csv_df = csv_df.rename(columns={cents_col: out_col})
        csv_df.to_csv(out_dir / f"{name}.csv", index=False)
