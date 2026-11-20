"""Tests for the DuckDB staging and core layers (synthetic data).

Builds a fresh warehouse from data/raw into a temp folder, then checks
de-duplication, keys, links between facts and dimensions, and balances.
These tests never read the ground truth: that is validate.py's job.

Run from the repo root:  python -m pytest sql/tests -q
"""
from pathlib import Path

import duckdb
import pytest

from sql.build import build

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    if not (RAW / "beeeuro_ledger.parquet").exists():
        pytest.skip("data/raw is empty: run `python -m data_gen.generate` first")
    db = tmp_path_factory.mktemp("db") / "test.duckdb"
    build(db, RAW, verbose=False)
    c = duckdb.connect(str(db), read_only=True)
    yield c
    c.close()


def one(con, sql):
    return con.execute(sql).fetchone()[0]


def raw(name):
    return f"read_parquet('{(RAW / name).as_posix()}.parquet')"


# --- Staging: duplicates removed, nothing else lost --------------------------------

def test_partner_transactions_exact_duplicates_removed(con):
    distinct_raw = one(con, f"SELECT count(*) FROM (SELECT DISTINCT * FROM {raw('partner_transactions')})")
    assert one(con, "SELECT count(*) FROM stg_partner_transactions") == distinct_raw
    assert one(con, "SELECT count(DISTINCT txn_id) = count(*) FROM stg_partner_transactions")


def test_ledger_resent_earns_removed(con):
    raw_rows = one(con, f"SELECT count(*) FROM {raw('beeeuro_ledger')}")
    resent = one(con, f"""
        SELECT count(*) - count(DISTINCT (member_id, entry_type, source_id, action_ts, amount_be))
        FROM {raw('beeeuro_ledger')} WHERE entry_type LIKE 'earn_%'""")
    assert resent > 0
    assert one(con, "SELECT count(*) FROM stg_beeeuro_ledger") == raw_rows - resent


@pytest.mark.parametrize("table", ["customers", "current_accounts", "programme_registrations",
                                   "product_holdings", "partners", "campaign_assignment", "app_sessions"])
def test_other_staging_tables_keep_every_row(con, table):
    assert one(con, f"SELECT count(*) FROM stg_{table}") == one(con, f"SELECT count(*) FROM {raw(table)}")


# --- Core: keys are unique ------------------------------------------------------

@pytest.mark.parametrize("table,key", [
    ("dim_date", "date_key"), ("dim_month", "year_month"), ("dim_customer", "customer_id"),
    ("dim_partner", "partner_id"), ("dim_product", "product_code"), ("dim_offer", "offer_id"),
    ("dim_campaign", "campaign_id"), ("fct_partner_transaction", "txn_id"),
    ("fct_product_opening", "holding_id"), ("fct_beeeuro_ledger", "ledger_id"),
    ("fct_app_session", "session_id"), ("fct_member_month", "(member_id, year_month)"),
    ("fct_campaign_assignment", "(campaign_id, member_id)"),
])
def test_keys_unique(con, table, key):
    assert one(con, f"SELECT count(*) = count(DISTINCT {key}) FROM {table}")


# --- Core: facts link to dimensions ----------------------------------------------

@pytest.mark.parametrize("child,col,parent,pcol", [
    ("fct_beeeuro_ledger", "member_id", "(SELECT * FROM dim_customer WHERE is_member)", "customer_id"),
    ("fct_beeeuro_ledger", "action_date_key", "dim_date", "date_key"),
    ("fct_partner_transaction", "member_id", "(SELECT * FROM dim_customer WHERE is_member)", "customer_id"),
    ("fct_partner_transaction", "partner_id", "dim_partner", "partner_id"),
    ("fct_product_opening", "product_code", "dim_product", "product_code"),
    ("fct_product_opening", "customer_id", "dim_customer", "customer_id"),
    ("fct_campaign_assignment", "member_id", "(SELECT * FROM dim_customer WHERE is_member)", "customer_id"),
    ("fct_app_session", "customer_id", "dim_customer", "customer_id"),
    ("fct_app_session", "session_date_key", "dim_date", "date_key"),
])
def test_foreign_keys(con, child, col, parent, pcol):
    missing = one(con, f"SELECT count(*) FROM {child} c ANTI JOIN {parent} p ON c.{col} = p.{pcol}")
    assert missing == 0


def test_every_reversal_points_to_an_earn(con):
    assert one(con, """
        SELECT count(*) FROM fct_beeeuro_ledger r
        ANTI JOIN (SELECT ledger_id FROM fct_beeeuro_ledger WHERE is_earn) e ON e.ledger_id = r.reverses_ledger_id
        WHERE r.entry_type = 'reversal'""") == 0


# --- Core: business facts --------------------------------------------------------

def test_void_facts_are_consistent(con):
    # Any earn with a reversal or a refund/cancellation has a void time ...
    assert one(con, """SELECT count(*) FROM fct_beeeuro_ledger
                       WHERE is_earn AND (reversal_ledger_id IS NOT NULL OR underlying_void_ts IS NOT NULL)
                         AND void_ts IS NULL""") == 0
    # ... and the bank never learns about a void before it happens.
    assert one(con, "SELECT count(*) FROM fct_beeeuro_ledger WHERE void_known_ts < void_ts") == 0
    # Unrecovered voids exist and never have a reversal.
    assert one(con, "SELECT count(*) FROM fct_beeeuro_ledger WHERE is_unrecovered_void") > 0
    assert one(con, "SELECT count(*) FROM fct_beeeuro_ledger WHERE is_unrecovered_void AND reversal_ledger_id IS NOT NULL") == 0


def test_joint_account_purchases_credit_the_main_holder(con):
    assert one(con, "SELECT count(*) FROM fct_partner_transaction WHERE paid_by_second_holder") > 0
    assert one(con, """
        SELECT count(*) FROM fct_partner_transaction t
        JOIN dim_customer c ON c.customer_id = t.member_id
        WHERE t.paid_by_second_holder AND c.account_role <> 'main holder'""") == 0


def test_balances_never_negative_and_match_the_ledger(con):
    assert one(con, "SELECT min(balance_end_be) FROM fct_member_month") >= 0
    mismatches = one(con, """
        WITH ledger AS (
            SELECT member_id, sum(amount_be) AS balance
            FROM fct_beeeuro_ledger WHERE credited_date <= DATE '2025-12-31' GROUP BY member_id)
        SELECT count(*) FROM fct_member_month m
        LEFT JOIN ledger l USING (member_id)
        WHERE m.year_month = '2025-12' AND m.balance_end_be <> coalesce(l.balance, 0)""")
    assert mismatches == 0


def test_member_month_grid_is_complete(con):
    # Each member has one row per month from the registration month to Dec 2025.
    assert one(con, """
        SELECT count(*) FROM (
            SELECT c.customer_id, count(m.year_month) AS n,
                   date_diff('month', date_trunc('month', c.registration_date), DATE '2025-12-01') + 1 AS expected
            FROM dim_customer c JOIN fct_member_month m ON m.member_id = c.customer_id
            GROUP BY ALL HAVING n <> expected)""") == 0
