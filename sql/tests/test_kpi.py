"""Tests for the KPI layer (synthetic data).

The key test recomputes MAE (published and restated) in pandas, straight from
the raw files, and checks that the SQL gives the same number in every month.
These tests never read the ground truth.

Run from the repo root:  python -m pytest sql/tests -q
"""
import numpy as np
import pandas as pd
import pytest

from sql.tests.conftest import RAW

EARN_TYPES = ["earn_partner", "earn_product", "earn_campaign"]


def one(con, sql):
    return con.execute(sql).fetchone()[0]


def df(con, sql):
    return con.execute(sql).df()


@pytest.fixture(scope="module")
def mae_pandas():
    """MAE per month, computed independently in pandas from data/raw."""
    led = pd.read_parquet(RAW / "beeeuro_ledger.parquet")
    tx = pd.read_parquet(RAW / "partner_transactions.parquet").drop_duplicates()
    holdings = pd.read_parquet(RAW / "product_holdings.parquet")

    # Remove re-sent earns (keep the lowest ledger_id)
    led = led.sort_values("ledger_id")
    key = ["member_id", "entry_type", "source_id", "action_ts", "amount_be"]
    is_earn = led["entry_type"].isin(EARN_TYPES)
    led = pd.concat([led[is_earn].drop_duplicates(key), led[~is_earn]])

    earns = led[led["entry_type"].isin(EARN_TYPES)].copy()
    rev = led[led["entry_type"] == "reversal"].set_index("reverses_ledger_id")
    earns["rev_action"] = earns["ledger_id"].map(rev["action_ts"])
    earns["rev_credit"] = earns["ledger_id"].map(rev["credited_ts"])
    refund = tx.set_index("txn_id")["refund_ts"]
    cancel = holdings.set_index("holding_id")["closed_at"]
    earns["underlying"] = earns["source_id"].map(refund).where(
        earns["entry_type"] == "earn_partner", earns["source_id"].map(cancel))

    void_ts = earns[["rev_action", "underlying"]].min(axis=1)
    void_known = earns[["rev_credit", "underlying"]].min(axis=1)
    days_to_void = (void_ts.dt.normalize() - earns["action_ts"].dt.normalize()).dt.days
    voided_30 = days_to_void.le(30).fillna(False).astype(bool)

    # Registered and not opted out on the action date
    reg = pd.read_parquet(RAW / "programme_registrations.parquet").set_index("customer_id")
    action_day = earns["action_ts"].dt.normalize()
    opted_out_day = earns["member_id"].map(reg["opted_out_at"]).dt.normalize()
    member = (earns["member_id"].map(reg["registered_at"]).dt.normalize() <= action_day) & \
             (opted_out_day.isna() | (action_day < opted_out_day))

    month = earns["action_ts"].dt.to_period("M")
    cutoff = (month.dt.end_time.dt.normalize() + pd.Timedelta(days=4))   # end of day 3 after month end
    published = member & (earns["credited_ts"] < cutoff) & \
        ~(voided_30 & void_known.lt(cutoff).fillna(False).astype(bool))

    earns["year_month"] = month.astype(str)
    return pd.DataFrame({
        "mae": earns[published].groupby("year_month")["member_id"].nunique(),
        "mae_restated": earns[member & ~voided_30].groupby("year_month")["member_id"].nunique(),
    })


def test_mae_matches_independent_pandas_count(con, mae_pandas):
    sql = df(con, "SELECT year_month, mae, mae_restated FROM kpi_mae_monthly").set_index("year_month")
    joined = sql.join(mae_pandas.add_suffix("_pandas"))
    assert len(joined) == 18
    assert (joined["mae"] == joined["mae_pandas"]).all(), joined
    assert (joined["mae_restated"] == joined["mae_restated_pandas"]).all(), joined


def test_earns_after_opt_out_never_qualify(con):
    assert one(con, """SELECT count(*) FROM kpi_qualifying_earns q
                       JOIN dim_customer c ON c.customer_id = q.member_id
                       WHERE q.action_date >= CAST(c.opted_out_at AS DATE)
                         AND (q.is_qualifying_published OR q.is_qualifying_restated)""") == 0
    assert one(con, "SELECT count(*) FROM kpi_qualifying_earns WHERE NOT member_on_action_date") == 4


def test_restated_mae_never_above_published(con):
    assert one(con, "SELECT max(restatement_gap) FROM kpi_mae_monthly") <= 0


def test_mae_rate_is_mae_over_registered(con):
    assert one(con, """SELECT count(*) FROM kpi_mae_monthly
                       WHERE abs(mae_rate - mae / registered_members) > 0.00005""") == 0


# --- Incomplete windows are flagged, and headline rates are NULL -----------------

def test_window_flags_on_mae(con):
    flags = df(con, """SELECT year_month, published_window_complete AS pub, restated_window_complete AS rest
                       FROM kpi_mae_monthly""").set_index("year_month")
    assert not flags.loc["2025-12", "pub"] and not flags.loc["2025-12", "rest"]
    assert flags.loc["2025-11", "pub"] and flags.loc["2025-11", "rest"]
    assert flags.drop("2025-12").all().all()


def test_activation_window(con):
    a = df(con, "SELECT registration_month, window_complete, activation_rate FROM kpi_activation").set_index("registration_month")
    assert a.loc[:"2025-08", "window_complete"].all()
    assert not a.loc["2025-09":, "window_complete"].any()
    assert a.loc["2025-09":, "activation_rate"].isna().all()
    assert a.loc[:"2025-08", "activation_rate"].notna().all()


def test_time_to_first_earn_window(con):
    a = df(con, "SELECT registration_month, ttfe_window_complete FROM kpi_activation").set_index("registration_month")
    assert a.loc[:"2024-12", "ttfe_window_complete"].all()
    assert not a.loc["2025-01":, "ttfe_window_complete"].any()


def test_earn_to_redeem_window(con):
    e = df(con, "SELECT first_earn_month, window_complete, earn_to_redeem_rate FROM kpi_earn_to_redeem").set_index("first_earn_month")
    assert e.loc[:"2025-09", "window_complete"].all()
    assert not e.loc["2025-10":, "window_complete"].any()
    assert e.loc["2025-10":, "earn_to_redeem_rate"].isna().all()


def test_repeat_earn_window(con):
    r = df(con, "SELECT year_month, window_complete, repeat_earn_rate FROM kpi_repeat_earn").set_index("year_month")
    assert not r.loc["2025-12", "window_complete"] and pd.isna(r.loc["2025-12", "repeat_earn_rate"])
    assert r.drop("2025-12")["window_complete"].all()


def test_redemption_rate_flags_2024_as_partial(con):
    y = df(con, "SELECT year, is_partial_year FROM kpi_redemption_rate").set_index("year")
    assert y.loc[2024, "is_partial_year"] and not y.loc[2025, "is_partial_year"]


def test_unrecovered_refund_window(con):
    c = df(con, "SELECT year_month, unrecovered_window_complete AS ok FROM kpi_cost_per_mae").set_index("year_month")
    assert c.loc[:"2025-10", "ok"].all() and not c.loc["2025-11":, "ok"].any()


# --- Guardrails ------------------------------------------------------------------

def test_cost_lines_add_up(con):
    assert one(con, "SELECT count(*) FROM kpi_cost_per_mae WHERE net_issued_be <> gross_issued_be - reversals_be") == 0
    # Unrecovered refunds are a line INSIDE net issued, and all of them are attributed to a month
    assert one(con, "SELECT count(*) FROM kpi_cost_per_mae WHERE of_which_unrecovered_refunds_be > net_issued_be") == 0
    assert one(con, "SELECT sum(of_which_unrecovered_refunds_be) FROM kpi_cost_per_mae") == \
           one(con, "SELECT sum(amount_be) FROM dq_unrecovered_refunds")


def test_liability_equals_credited_ledger_balance(con):
    mismatches = one(con, """
        SELECT count(*) FROM kpi_liability_monthly k
        JOIN dim_month m USING (year_month)
        WHERE k.liability_eur <> (SELECT sum(amount_be) FROM fct_beeeuro_ledger l
                                  WHERE l.credited_date <= m.month_end)""")
    assert mismatches == 0


def test_liability_rollforward_identity(con):
    r = df(con, "SELECT * FROM kpi_liability_rollforward ORDER BY month_index")
    assert r["opening_be"].iloc[0] == 0
    # opening + earns + goodwill - redemptions - reversals - conversions = closing
    # (amounts are exact DECIMALs in SQL; the DataFrame holds floats, so compare to < 1 cent)
    lines = r["opening_be"] + r["earns_be"] + r["goodwill_be"] - r["redemptions_be"] - r["reversals_be"] - r["conversions_be"]
    assert np.allclose(lines, r["closing_be"], atol=0.005)
    # each opening is the previous closing
    assert np.allclose(r["opening_be"].iloc[1:].to_numpy(), r["closing_be"].iloc[:-1].to_numpy(), atol=0.005)
    # closing equals the liability KPI
    liab = df(con, "SELECT liability_eur FROM kpi_liability_monthly ORDER BY month_index")["liability_eur"]
    assert np.allclose(r["closing_be"].to_numpy(), liab.to_numpy(), atol=0.005)
    # what's in transit at data end is exactly what was credited after 31 Dec 2025
    after = float(one(con, "SELECT sum(amount_be) FROM fct_beeeuro_ledger WHERE credited_date > DATE '2025-12-31'"))
    assert after > 0 and r["in_transit_after_month_end_be"].iloc[-1] == pytest.approx(after, abs=0.005)


def test_member_month_sessions_match_session_table(con):
    assert one(con, "SELECT sum(app_sessions) FROM fct_member_month") == one(con, """
        SELECT count(*) FROM fct_app_session s JOIN fct_member_month m
          ON m.member_id = s.customer_id AND m.year_month = strftime(s.session_date, '%Y-%m')""")


def test_liability_drops_after_year_end_2025(con):
    nov, dec = df(con, """SELECT liability_eur FROM kpi_liability_monthly
                          WHERE year_month IN ('2025-11', '2025-12') ORDER BY year_month""")["liability_eur"]
    assert dec < nov


def test_campaign_incremental_share(con):
    rt, rh, share = con.execute("""SELECT rate_treatment, rate_holdout, campaign_incremental_share
                                   FROM kpi_campaign_incremental_share""").fetchone()
    assert rt > rh
    assert share == pytest.approx((rt - rh) / rt, abs=0.0002)
