"""Planted data-quality issues that are added on top of the clean data.

Late credits, reversals and joint-account crediting are part of the simulation
itself; this module adds the duplicates, which a pipeline must remove:
- ledger: an earn re-sent by the source system -> same source_id and entry_type,
  same timestamps and amount, but a NEW ledger_id;
- partner transactions: exact duplicate rows (same txn_id) from a double load.
"""
import numpy as np
import pandas as pd

from data_gen import config
from data_gen.utils import ids, stream


def duplicate_ledger_earns(ledger: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    rng = stream("noise_ledger")
    is_earn = ledger["entry_type"].str.startswith("earn_").to_numpy()
    picks = is_earn & (rng.random(len(ledger)) < config.LEDGER_DUPLICATE_SHARE)
    dups = ledger[picks].copy()
    dups["ledger_id"] = ids("L", len(dups), 7, start=len(ledger) + 1)
    out = pd.concat([ledger, dups], ignore_index=True)
    out = out.sort_values(["credited_ts", "ledger_id"], kind="stable").reset_index(drop=True)
    return out, len(dups)


def duplicate_partner_txns(txns: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    rng = stream("noise_txns")
    picks = rng.random(len(txns)) < config.PARTNER_TXN_DUPLICATE_SHARE
    out = pd.concat([txns, txns[picks]], ignore_index=True)
    out = out.sort_values(["txn_ts", "txn_id"], kind="stable").reset_index(drop=True)
    return out, int(picks.sum())
