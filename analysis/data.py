"""Load what the analyses need from the DuckDB warehouse (synthetic data).

Only warehouse tables and KPI views are read here, never the ground truth.
Amounts come back as floats in € / BE€.
"""
from pathlib import Path

import duckdb
import pandas as pd

from analysis import config

QUERIES = {
    "members": """
        SELECT customer_id AS member_id, birth_date, age_at_programme_start, age_band, region,
               customer_since, is_joint_account, registered_at, registration_date, opted_out_at
        FROM dim_customer WHERE is_member""",
    "customers": """
        SELECT customer_id, birth_date, account_role, is_member, registration_date FROM dim_customer""",
    "ledger": """
        SELECT l.ledger_id, l.member_id, l.entry_type, CAST(l.amount_be AS DOUBLE) AS amount_be,
               l.action_ts, l.credited_ts, l.source_id, l.reverses_ledger_id,
               q.is_qualifying_published, q.is_qualifying_restated
        FROM fct_beeeuro_ledger AS l
        LEFT JOIN kpi_qualifying_earns AS q USING (ledger_id)""",
    "partner_txns": """
        SELECT txn_id, member_id, txn_ts, CAST(amount_eur AS DOUBLE) AS amount_eur, is_refunded, refund_ts
        FROM fct_partner_transaction""",
    "holdings": """
        SELECT holding_id, customer_id AS member_id, product_code, opened_at, closed_at FROM fct_product_opening""",
    "sessions": """
        SELECT s.customer_id AS member_id, s.session_start, s.viewed_beeeuro_hub
        FROM fct_app_session AS s JOIN dim_customer AS c ON c.customer_id = s.customer_id
        WHERE c.is_member""",
    "campaign": """
        SELECT member_id, assignment_group, opened_savings_in_window, received_payout,
               CAST(payout_be AS DOUBLE) AS payout_be
        FROM fct_campaign_assignment""",
    "first_earn": "SELECT * FROM kpi_member_first_earn",
}

# Timestamp column of each event table: used to cut the data at a date.
EVENT_TIME = {"ledger": "credited_ts", "partner_txns": "txn_ts", "holdings": "opened_at", "sessions": "session_start"}


def connect(db_path: Path = config.DB_PATH) -> duckdb.DuckDBPyConnection:
    if not Path(db_path).exists():
        raise FileNotFoundError(f"{db_path} not found: run `python -m sql.build` first")
    return duckdb.connect(str(db_path), read_only=True)


SORT_KEYS = {
    "members": "member_id", "customers": "customer_id", "ledger": "ledger_id",
    "partner_txns": "member_id, txn_ts, txn_id", "holdings": "member_id, product_code, opened_at",
    "sessions": "member_id, session_start", "campaign": "member_id", "first_earn": "member_id",
}


def load_frames(con: duckdb.DuckDBPyConnection) -> dict[str, pd.DataFrame]:
    """Every query is sorted: DuckDB's row order is not fixed otherwise, and the
    cross-validation folds and KMeans depend on row order."""
    return {name: con.execute(f"SELECT * FROM ({sql}) ORDER BY {SORT_KEYS[name]}").df()
            for name, sql in QUERIES.items()}


def truncate(frames: dict[str, pd.DataFrame], as_of: pd.Timestamp) -> dict[str, pd.DataFrame]:
    """The data as it would have looked at `as_of`: drop every event at or after it.

    Used by the leakage test: features built "as of" a date must not change
    when everything after that date is removed.
    """
    out = dict(frames)
    for name, col in EVENT_TIME.items():
        out[name] = frames[name][frames[name][col] < as_of]
    out["members"] = frames["members"][frames["members"]["registered_at"] < as_of]
    return out
