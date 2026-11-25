"""Export the star schema, KPI helpers and profit tables for Power BI (synthetic data).

    python -m powerbi.export            # -> powerbi/data/*.csv (git-ignored) + powerbi/expected_values.csv
                                        #    + powerbi/measures.tmdl and tmdl_names.md (from measures.dax)

Reads the DuckDB warehouse and the Phase 3 outputs. Never reads the ground truth.
"""
import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd

from analysis import config as acfg
from analysis import data, profit
from powerbi import tmdl

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "powerbi" / "data"
EXPECTED = ROOT / "powerbi" / "expected_values.csv"

LABEL_DESCRIPTIVE = ("modelled: descriptive only, not for targeting individuals "
                     "(matched accuracy 66.3% on members who have ever earned; see analysis/README.md)")
LABEL_PRECAMPAIGN = "modelled: segments from features before 1 Apr 2025, used for the campaign cuts"
LABEL_UPLIFT = "modelled: T-learner uplift score, out-of-sample (see analysis/README.md)"
LABEL_ASSUMPTION = "assumption-based: see docs/calibration_sources.md"

SQL = {
    "dim_date": """
        SELECT date_key, date, year, month, year_month, month_start, month_end, weekday,
               year * 100 + month AS year_month_sort
        FROM dim_date""",
    "dim_partner": "SELECT * FROM dim_partner",
    "dim_product": "SELECT * FROM dim_product",
    "dim_offer": "SELECT * FROM dim_offer",
    "dim_campaign": "SELECT * FROM dim_campaign",
    "fct_beeeuro_ledger": """
        SELECT l.ledger_id, l.member_id, l.entry_type, l.is_earn, CAST(l.amount_be AS DOUBLE) AS amount_be,
               l.action_ts, l.action_date_key, l.action_month,
               l.credited_ts, CAST(strftime(l.credited_date, '%Y%m%d') AS INTEGER) AS credited_date_key, l.credited_month,
               l.source_type, l.source_id, l.reverses_ledger_id, l.offer_id, l.campaign_id,
               l.is_unrecovered_void,
               -- For reversals: the type of the earn they reverse (so cashback can be netted)
               CASE WHEN l.entry_type = 'reversal' THEN e.entry_type ELSE l.entry_type END AS earn_category,
               coalesce(q.is_qualifying_published, FALSE) AS is_qualifying_published,
               coalesce(q.is_qualifying_restated, FALSE)  AS is_qualifying_restated,
               q.member_on_action_date
        FROM fct_beeeuro_ledger AS l
        LEFT JOIN fct_beeeuro_ledger AS e ON e.ledger_id = l.reverses_ledger_id
        LEFT JOIN kpi_qualifying_earns AS q ON q.ledger_id = l.ledger_id""",
    "fct_product_opening": """
        SELECT *, CAST(strftime(opened_date, '%Y%m%d') AS INTEGER) AS opened_date_key FROM fct_product_opening""",
    "fct_member_month": """
        WITH active AS (
            SELECT member_id, action_month AS year_month,
                   bool_or(is_qualifying_published) AS is_active_published,
                   bool_or(is_qualifying_restated)  AS is_active_restated
            FROM kpi_qualifying_earns GROUP BY ALL)
        SELECT m.*, CAST(strftime(m.month_end, '%Y%m%d') AS INTEGER) AS month_end_date_key,
               coalesce(a.is_active_published, FALSE) AS is_active_published,
               coalesce(a.is_active_restated, FALSE)  AS is_active_restated,
               coalesce(n.is_active_published, FALSE) AS is_active_next_month_published
        FROM fct_member_month AS m
        LEFT JOIN active AS a USING (member_id, year_month)
        LEFT JOIN (SELECT a2.*, d.month_index - 1 AS prev_index FROM active a2 JOIN dim_month d USING (year_month)) AS n
               ON n.member_id = m.member_id AND n.prev_index = m.month_index""",
    "kpi_liability_rollforward": "SELECT * FROM kpi_liability_rollforward",
}


def _dim_month(con) -> pd.DataFrame:
    """Months with every incomplete-window flag (see docs/kpi_dictionary.md).

    The 18 analysis months, plus January 2026 so that every dim_date row has a
    month. Jan 2026 holds only late credits (for Dec 2025 actions):
    in_analysis_window = false, and every month-based measure ignores it.
    (Added here, not in the SQL dim_month, which drives the KPI views.)
    """
    months = con.execute("""
        SELECT m.year_month, m.month_index, m.month_start, m.month_end,
               CAST(strftime(m.month_end, '%Y%m%d') AS INTEGER) AS month_end_date_key,
               year(m.month_start) AS year,
               k.published_window_complete, k.restated_window_complete,
               c.unrecovered_window_complete,
               a.window_complete      AS activation_window_complete,
               a.ttfe_window_complete AS ttfe_window_complete,
               m.month_end + s.redeem_window_days <= s.data_end AS earn_to_redeem_window_complete,
               r.window_complete      AS repeat_earn_window_complete,
               year(m.month_start) = 2024 AS is_partial_year,
               k.status AS mae_status
        FROM dim_month m
        CROSS JOIN kpi_settings s
        JOIN kpi_mae_monthly k USING (year_month)
        JOIN kpi_cost_per_mae c USING (year_month)
        JOIN kpi_activation a ON a.registration_month = m.year_month
        JOIN kpi_repeat_earn r USING (year_month)
        ORDER BY m.month_index""").df()
    months.insert(1, "in_analysis_window", True)
    flags = [c for c in months.columns if c.endswith("_complete")]
    late = {"year_month": "2026-01", "in_analysis_window": False,
            "month_index": int(months["month_index"].max()) + 1,
            "month_start": pd.Timestamp("2026-01-01"), "month_end": pd.Timestamp("2026-01-31"),
            "month_end_date_key": 20260131, "year": 2026, "is_partial_year": True,
            "mae_status": "late credits only: outside the analysis window", **{c: False for c in flags}}
    return pd.concat([months, pd.DataFrame([late])], ignore_index=True)


def _dim_customer(con) -> pd.DataFrame:
    cust = con.execute("""
        WITH first_redeem AS (
            SELECT f.member_id, min(l.action_date) AS first_redeem_date
            FROM kpi_member_first_earn f
            JOIN fct_beeeuro_ledger l ON l.member_id = f.member_id AND l.entry_type = 'redeem'
                                     AND l.action_date >= f.first_earn_date
            GROUP BY 1)
        SELECT c.*, strftime(c.registration_date, '%Y-%m') AS registration_month,
               f.first_earn_date, f.days_to_first_earn, strftime(f.first_earn_date, '%Y-%m') AS first_earn_month,
               r.first_redeem_date, date_diff('day', f.first_earn_date, r.first_redeem_date) AS days_first_earn_to_redeem
        FROM dim_customer c
        LEFT JOIN kpi_member_first_earn f ON f.member_id = c.customer_id
        LEFT JOIN first_redeem r ON r.member_id = c.customer_id
        ORDER BY c.customer_id""").df()
    seg = pd.read_parquet(acfg.MEMBER_OUTPUT_DIR / "member_segments.parquet").set_index("member_id")
    cust["segment_descriptive"] = cust["customer_id"].map(seg["segment_full_window"])
    cust["segment_precampaign"] = cust["customer_id"].map(seg["segment_pre_campaign"])
    return cust


def _fct_partner_transaction(con, frames) -> pd.DataFrame:
    tx = con.execute("""SELECT *, CAST(strftime(txn_date, '%Y%m%d') AS INTEGER) AS txn_date_key
                        FROM fct_partner_transaction ORDER BY txn_id""").df()
    kept = frames["partner_txns"][~frames["partner_txns"]["is_refunded"].astype(bool)]
    inter = profit.interchange_per_txn(frames, kept)
    tx["interchange_eur"] = tx["txn_id"].map(pd.Series(inter.to_numpy(), index=kept["txn_id"].to_numpy())).fillna(0.0)
    return tx


def _fct_campaign(con, frames) -> pd.DataFrame:
    c = con.execute("SELECT * FROM fct_campaign_assignment ORDER BY member_id").df().set_index("member_id")
    c["net_paid_be"] = profit.net_campaign_paid(frames).reindex(c.index).fillna(0.0)
    scores = pd.read_parquet(acfg.MEMBER_OUTPUT_DIR / "uplift_scores.parquet").set_index("member_id")
    for model in acfg.UPLIFT_MODELS:
        c[f"uplift_score_{model}"] = scores[model].reindex(c.index)
        top = profit.top_share(c, scores[model])            # same top-20% as analysis/profit.py
        c[f"is_top_20pct_{model}"] = c.index.isin(top.index)
    primary = c[f"uplift_score_{acfg.PRIMARY_UPLIFT_MODEL}"]
    c["uplift_decile_primary"] = 10 - pd.qcut(primary.rank(method="first"), 10, labels=False)   # 1 = highest uplift
    c["treated"] = (c["assignment_group"] == "treatment").astype(int)
    return c.reset_index()


def _profit_tables() -> dict[str, pd.DataFrame]:
    names = ["profit_campaign", "profit_campaign_value_sensitivity", "profit_by_earn_type", "profit_product_rewards",
             "profit_partner_cashback", "profit_by_segment", "profit_assumptions"]
    return {n: pd.read_csv(acfg.RESULTS_DIR / f"{n}.csv") for n in names}


def _labels() -> pd.DataFrame:
    rows = [("dim_customer", "segment_descriptive", LABEL_DESCRIPTIVE),
            ("dim_customer", "segment_precampaign", LABEL_PRECAMPAIGN),
            ("fct_campaign_assignment", "uplift_score_logistic", LABEL_UPLIFT + "; primary model"),
            ("fct_campaign_assignment", "uplift_score_gradient_boosting", LABEL_UPLIFT + "; shown alongside"),
            ("fct_campaign_assignment", "uplift_decile_primary", LABEL_UPLIFT + "; decile of the primary model, 1 = highest"),
            ("fct_campaign_assignment", "is_top_20pct_logistic", LABEL_UPLIFT),
            ("fct_campaign_assignment", "is_top_20pct_gradient_boosting", LABEL_UPLIFT),
            ("fct_partner_transaction", "interchange_eur", LABEL_ASSUMPTION),
            ("dim_product", "assumed_first_year_margin_eur", LABEL_ASSUMPTION)]
    for t in ["profit_campaign", "profit_campaign_value_sensitivity", "profit_by_earn_type", "profit_product_rewards",
              "profit_partner_cashback", "profit_by_segment"]:
        rows.append((t, "evidence", "causal or correlational, per row; correlational rows point to the 5% programme holdout"))
    return pd.DataFrame(rows, columns=["table", "column", "label"])


def _about() -> pd.DataFrame:
    return pd.DataFrame([{
        "label": "SYNTHETIC DATA",
        "text": "Bee Bank and BeeEuro (BE€) are fictional. All data is synthetic, generated with a fixed seed.",
        "data_window": "1 Jul 2024 - 31 Dec 2025",
        "currency": "1 BE€ = 1 EUR",
    }])


def build_tables(con) -> dict[str, pd.DataFrame]:
    frames = data.load_frames(con)
    t = {name: con.execute(f"SELECT * FROM ({sql}) ORDER BY 1").df() for name, sql in SQL.items()}
    t["dim_month"] = _dim_month(con)
    t["dim_customer"] = _dim_customer(con)
    t["dim_product"]["assumed_first_year_margin_eur"] = t["dim_product"]["product_code"].map(acfg.ASSUMED_FIRST_YEAR_MARGIN_EUR)
    t["fct_partner_transaction"] = _fct_partner_transaction(con, frames)
    t["fct_campaign_assignment"] = _fct_campaign(con, frames)
    t.update(_profit_tables())
    t["column_labels"] = _labels()
    t["about_this_dataset"] = _about()
    return t


def expected_values(con, t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Values the Power BI report must reproduce (from SQL and the Phase 3 outputs)."""
    rows = []
    add = lambda measure, period, value, scenario="", source="": rows.append(
        {"measure": measure, "period": period, "scenario": scenario,
         "value": None if value is None or (isinstance(value, float) and not np.isfinite(value)) else round(float(value), 4),
         "source": source})

    for r in con.execute("SELECT * FROM kpi_mae_monthly ORDER BY month_index").df().itertuples():
        add("MAE", r.year_month, r.mae, source="kpi_mae_monthly")
        add("MAE restated", r.year_month, r.mae_restated, source="kpi_mae_monthly")
        add("Registered members", r.year_month, r.registered_members, source="kpi_mae_monthly")
        add("MAE rate", r.year_month, r.mae_rate, source="kpi_mae_monthly")
    for r in con.execute("SELECT * FROM kpi_cost_per_mae ORDER BY month_index").df().itertuples():
        add("Gross issued BE€", r.year_month, r.gross_issued_be, source="kpi_cost_per_mae")
        add("Reversals BE€", r.year_month, r.reversals_be, source="kpi_cost_per_mae")
        add("Net issued BE€", r.year_month, r.net_issued_be, source="kpi_cost_per_mae")
        add("Unrecovered refunds BE€", r.year_month, r.of_which_unrecovered_refunds_be, source="kpi_cost_per_mae")
        add("Cost per MAE", r.year_month, r.cost_per_mae_be, source="kpi_cost_per_mae")
    # Jan 2026 is in dim_month (late credits only) but outside the analysis window:
    # every month-based measure must show BLANK for it.
    for measure in ["MAE", "MAE rate", "Net issued BE€", "Liability opening", "Liability closing",
                    "Roll-forward earns", "Repeat-earn rate"]:
        add(measure, "2026-01", None, scenario="outside analysis window: must be BLANK", source="dim_month (export)")
    for r in t["kpi_liability_rollforward"].itertuples():
        for col, name in [("opening_be", "Liability opening"), ("earns_be", "Roll-forward earns"),
                          ("goodwill_be", "Roll-forward goodwill"), ("redemptions_be", "Roll-forward redemptions"),
                          ("reversals_be", "Roll-forward reversals"), ("conversions_be", "Roll-forward conversions"),
                          ("closing_be", "Liability closing")]:
            add(name, r.year_month, getattr(r, col), source="kpi_liability_rollforward")
    for r in con.execute("SELECT * FROM kpi_redemption_rate").df().itertuples():
        add("In-app redemption rate", str(r.year), r.in_app_redemption_rate,
            scenario="partial year" if r.is_partial_year else "", source="kpi_redemption_rate")
    for r in con.execute("SELECT * FROM kpi_activation WHERE window_complete").df().itertuples():
        add("Activation rate (120 days)", r.registration_month, r.activation_rate, source="kpi_activation")
    for r in con.execute("SELECT * FROM kpi_earn_to_redeem WHERE window_complete").df().itertuples():
        add("Earn to redeem (90 days)", r.first_earn_month, r.earn_to_redeem_rate, source="kpi_earn_to_redeem")
    for r in con.execute("SELECT * FROM kpi_repeat_earn WHERE window_complete").df().itertuples():
        add("Repeat-earn rate", r.year_month, r.repeat_earn_rate, source="kpi_repeat_earn")
    c = con.execute("SELECT * FROM kpi_campaign_incremental_share").df().iloc[0]
    add("Campaign incremental share", "campaign", c["campaign_incremental_share"], source="kpi_campaign_incremental_share")
    add("Campaign uplift pp", "campaign", c["uplift_pp"], source="kpi_campaign_incremental_share")

    # Profit (analysis/profit.py), at the what-if defaults and at sensitivity points
    for r in t["profit_campaign"].itertuples():
        add("Campaign return per BE€", "campaign", r.return_per_be, scenario=f"{r.scenario}, value 100 EUR", source="profit_campaign")
        add("Campaign incremental profit EUR", "campaign", r.incremental_profit_eur, scenario=f"{r.scenario}, value 100 EUR", source="profit_campaign")
        add("Campaign break-even value EUR", "campaign", r.break_even_value_per_account_eur, scenario=r.scenario, source="profit_campaign")
    sens = t["profit_campaign_value_sensitivity"]
    for r in sens[sens["value_per_account_eur"].isin([50, 150, 200])].itertuples():
        add("Campaign return per BE€", "campaign", r.return_per_be, scenario=f"{r.scenario}, value {r.value_per_account_eur} EUR",
            source="profit_campaign_value_sensitivity")
    for r in t["profit_partner_cashback"].itertuples():
        add("Partner cashback return per BE€ (upper bound)", "all", r.return_per_be_upper_bound,
            scenario=f"partner-funded share {r.partner_funded_share:.0%}", source="profit_partner_cashback")
        add("Partner cashback incremental profit EUR (upper bound)", "all", r.incremental_profit_upper_bound_eur,
            scenario=f"partner-funded share {r.partner_funded_share:.0%}", source="profit_partner_cashback")
    for r in t["profit_by_earn_type"].itertuples():
        add("Return per BE€ by earn type", "all", r.return_per_be, scenario=r.earn_type, source="profit_by_earn_type")
    for r in t["profit_by_segment"].itertuples():
        add("Return per BE€ by segment (upper bound)", "all", r.return_per_be_upper_bound, scenario=r.segment,
            source="profit_by_segment")
    base = t["profit_product_rewards"]
    for r in base[base["is_base_margin"]].itertuples():
        add("Return per BE€ by product", "all", r.return_per_be, scenario=f"{r.product_code}, {r.incrementality_case}",
            source="profit_product_rewards")
    return pd.DataFrame(rows)


def main() -> None:
    p = argparse.ArgumentParser(description="Export the Power BI star schema (synthetic data).")
    p.add_argument("--out", type=Path, default=OUT_DIR)
    args = p.parse_args()
    t0 = time.time()
    con = data.connect()
    tables = build_tables(con)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        df.to_csv(args.out / f"{name}.csv", index=False, encoding="utf-8", date_format="%Y-%m-%d %H:%M:%S")
    (args.out / "README.txt").write_text("SYNTHETIC DATA. Bee Bank and BeeEuro are fictional. "
                                         "Rebuild with `python -m powerbi.export`.\n", encoding="utf-8")
    expected_values(con, tables).to_csv(EXPECTED, index=False, encoding="utf-8")
    # measures.tmdl + tmdl_names.md from measures.dax, checked against the exported columns
    tmdl.write({name: set(df.columns) for name, df in tables.items()})
    print(f"Exported {len(tables)} tables to {args.out} and {EXPECTED.name} in {time.time() - t0:.0f}s")
    for name, df in tables.items():
        print(f"  {name:<36}{len(df):>10,} rows")


if __name__ == "__main__":
    main()
