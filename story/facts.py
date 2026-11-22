"""Every number the story page and the memo quote, computed in one place (synthetic data).

Sources: analysis/results/ (Phase 3 outputs), the DuckDB warehouse KPI views, and
analysis/results/validation_summary.json (check counts only). Never the ground truth.
"""
import json

import numpy as np
import pandas as pd
from statsmodels.stats.proportion import proportion_confint

from analysis import config as acfg
from analysis import data, profit

RES = acfg.RESULTS_DIR


def _csv(name: str) -> pd.DataFrame:
    return pd.read_csv(RES / f"{name}.csv")


def compute() -> dict:
    con = data.connect()
    frames = data.load_frames(con)
    res = json.loads((RES / "results.json").read_text(encoding="utf-8"))
    f: dict = {"results": res}

    # --- Chapter 1: MAE and cost ----------------------------------------------------------
    f["mae"] = con.execute("SELECT * FROM kpi_mae_monthly ORDER BY month_index").df()
    f["cost"] = con.execute("SELECT * FROM kpi_cost_per_mae ORDER BY month_index").df()
    final = f["mae"][f["mae"]["published_window_complete"]].iloc[-1]
    f["mae_latest_final"] = {"month": final["year_month"], "mae": int(final["mae"]), "rate": float(final["mae_rate"])}
    f["mae_peak"] = {"month": f["mae"].loc[f["mae"]["mae"].idxmax(), "year_month"], "mae": int(f["mae"]["mae"].max())}
    f["max_restatement_gap"] = int(-f["mae"]["restatement_gap"].min())
    c25 = f["cost"][f["cost"]["year_month"].str.startswith("2025") & f["cost"]["published_window_complete"]]
    f["cost_per_mae_2025_range"] = [float(c25["cost_per_mae_be"].min()), float(c25["cost_per_mae_be"].max())]
    f["redemption"] = con.execute("SELECT * FROM kpi_redemption_rate").df()
    f["liability"] = con.execute("SELECT * FROM kpi_liability_rollforward ORDER BY month_index").df()
    rep = con.execute("SELECT * FROM kpi_repeat_earn WHERE window_complete AND year_month LIKE '2025%'").df()
    f["repeat_earn_2025"] = float(rep["also_active_next_month"].sum() / rep["mae"].sum())
    e2r = con.execute("SELECT * FROM kpi_earn_to_redeem WHERE window_complete").df()
    f["earn_to_redeem"] = float((e2r["earn_to_redeem_rate"] * e2r["earners"]).sum() / e2r["earners"].sum())

    # --- Chapter 2: funnel and cohorts ------------------------------------------------------
    f["funnel"] = _csv("funnel")
    f["cohorts"] = pd.read_csv(RES / "cohort_retention.csv", index_col=0)
    plateau = f["cohorts"].drop(columns="cohort_size").loc[:"2025-02", ["9", "10"]]
    f["cohort_plateau_range"] = [float(plateau.min().min()), float(plateau.max().max())]
    f["funnel_headline"] = res["funnel"]

    # --- Chapter 3: campaign ---------------------------------------------------------------------
    camp = frames["campaign"].set_index("member_id")
    df = pd.DataFrame({"treated": (camp["assignment_group"] == "treatment").astype(int),
                       "opened": camp["opened_savings_in_window"].astype(int),
                       "payout_be": camp["payout_be"]})
    df["net_paid_be"] = profit.net_campaign_paid(frames).reindex(df.index).fillna(0.0)
    rates = {}
    for g, name in [(1, "treatment"), (0, "holdout")]:
        sub = df[df["treated"] == g]
        lo, hi = proportion_confint(sub["opened"].sum(), len(sub), method="wilson")
        rates[name] = {"rate": float(sub["opened"].mean()), "ci": [float(lo), float(hi)], "n": len(sub),
                       "openers": int(sub["opened"].sum())}
    f["campaign_rates"] = rates
    f["campaign"] = res["campaign"]
    f["campaign_profit"] = res["profit"]["campaign"]
    scores = pd.read_parquet(acfg.MEMBER_OUTPUT_DIR / "uplift_scores.parquet").set_index("member_id")
    value = acfg.ASSUMED_FIRST_YEAR_MARGIN_EUR["SAVINGS"]
    depth_rows = []
    for model in acfg.UPLIFT_MODELS:
        for depth in acfg.TARGETING_DEPTHS:
            p = profit.campaign_profit(profit.top_share(df, scores[model], depth), value)
            depth_rows.append({"model": model, "depth": depth, "return_per_be": p["return_per_be"]})
    f["return_by_depth"] = pd.DataFrame(depth_rows)
    f["value_sensitivity"] = _csv("profit_campaign_value_sensitivity")
    all_t = f["campaign_profit"]["all_targeted"]
    f["value_ci_band"] = pd.DataFrame([{
        "value": v,
        "low": v * all_t["incremental_accounts_ci95"][0] / all_t["net_paid_be"],
        "high": v * all_t["incremental_accounts_ci95"][1] / all_t["net_paid_be"],
    } for v in acfg.SAVINGS_VALUE_SENSITIVITY_EUR])
    tops = [f["campaign_profit"][f"top_20pct_{m}"] for m in acfg.UPLIFT_MODELS]
    f["top20_return_range"] = [min(t["return_per_be"] for t in tops), max(t["return_per_be"] for t in tops)]
    f["top20_cost_range"] = res["uplift_model"]["top_20pct_cost_per_incremental_range_eur"]
    f["top20_break_even_range"] = [min(t["break_even_value_per_account_eur"] for t in tops),
                                   max(t["break_even_value_per_account_eur"] for t in tops)]

    # --- Chapter 4: segments ------------------------------------------------------------------
    f["segments"] = pd.read_csv(RES / "segment_profiles.csv")
    f["segment_profit"] = _csv("profit_by_segment")
    f["segment_uplift"] = _csv("uplift_by_pre_campaign_segment")
    sp = f["segment_profit"]
    f["shopper_share_of_bank_paid"] = float(sp.loc[sp["segment"] == "partner_shopper", "bank_paid_be"].sum() / sp["bank_paid_be"].sum())

    # --- Chapter 5: where the BeeEuros go and what they return ------------------------------------
    led = frames["ledger"]
    earn_ids = led.loc[led["entry_type"].str.startswith("earn_"), ["ledger_id", "entry_type"]].set_index("ledger_id")["entry_type"]
    cat = led["entry_type"].where(led["entry_type"] != "reversal", led["reverses_ledger_id"].map(earn_ids))
    issued = led[led["entry_type"].str.startswith("earn_") | led["entry_type"].isin(["goodwill", "reversal"])]
    net_by_cat = issued.groupby(cat.loc[issued.index])["amount_be"].sum()
    f["net_issued_total_be"] = float(net_by_cat.sum())
    f["partner_share_of_net_issued"] = float(net_by_cat["earn_partner"] / net_by_cat.sum())
    f["by_earn_type"] = _csv("profit_by_earn_type")
    f["partner"] = _csv("profit_partner_cashback")
    f["finding"] = res["profit"]["finding_interchange_vs_cashback"]
    pc = f["partner"]
    f["partner_return_range"] = [float(pc.loc[pc["partner_funded_share"] == 0.0, "return_per_be_upper_bound"].iloc[0]),
                                 float(pc.loc[pc["partner_funded_share"] == 0.5, "return_per_be_upper_bound"].iloc[0])]
    f["interchange_eur"] = float(pc["interchange_eur"].iloc[0])
    f["cashback_net_be"] = float(pc["cashback_net_be"].iloc[0])
    f["products"] = _csv("profit_product_rewards")
    # Product offers. Lead with the incremental-share-adjusted basis (the campaign's measured
    # 42.5% applied to product openings); "every opening caused" is only the upper bound.
    bt = f["by_earn_type"]
    f["product_return_adjusted"] = float(bt.loc[bt["earn_type"].str.contains("borrowed"), "return_per_be"].iloc[0])   # all products pooled
    f["product_return_upper"] = float(bt.loc[bt["earn_type"].str.contains("upper bound"), "return_per_be"].iloc[0])    # pooled, all caused
    base = f["products"][f["products"]["is_base_margin"]]
    adj = base[base["incrementality_case"] == "borrowed_campaign_share"]
    up = base[base["incrementality_case"] == "upper_bound"]
    f["product_adjusted_by_product"] = [float(adj["return_per_be"].min()), float(adj["return_per_be"].max())]
    f["product_upper_by_product"] = [float(up["return_per_be"].min()), float(up["return_per_be"].max())]
    f["campaign_incremental_share"] = float(res["campaign"]["campaign_incremental_share"])
    travel = f["products"][(f["products"]["product_code"] == "TRAVEL_INS") & f["products"]["is_base_margin"]].set_index("incrementality_case")
    f["travel"] = {"return_borrowed": float(travel.loc["borrowed_campaign_share", "return_per_be"]),
                   "return_upper": float(travel.loc["upper_bound", "return_per_be"]),
                   "break_even_margin": float(travel.loc["borrowed_campaign_share", "break_even_margin_eur"]),
                   "net_paid": float(travel.loc["upper_bound", "net_reward_paid_be"]),
                   "reward": 10, "margin": acfg.ASSUMED_FIRST_YEAR_MARGIN_EUR["TRAVEL_INS"]}
    f["assumptions"] = _csv("profit_assumptions")
    f["validation"] = json.loads((RES / "validation_summary.json").read_text(encoding="utf-8"))
    f["holdout_size"] = int(round(0.05 * 40_000))
    con.close()
    return f


def headline_numbers(f: dict) -> dict:
    """The numbers quoted in text (rounded as shown), for the tests to compare."""
    c = f["campaign_profit"]["all_targeted"]
    return {
        "partner_share_of_net_issued_pct": round(f["partner_share_of_net_issued"] * 100),
        "partner_return_low": round(f["partner_return_range"][0], 2),
        "partner_return_high": round(f["partner_return_range"][1], 2),
        "partner_break_even_share_pct": round(f["finding"]["partner_funded_share_needed_to_break_even"] * 100),
        "interchange_covers_pct": round(f["finding"]["interchange_covers_share_of_cashback"] * 100),
        "campaign_return": round(c["return_per_be"], 2),
        "campaign_return_ci": [round(x, 2) for x in c["return_per_be_ci95"]],
        "top20_return_low": round(f["top20_return_range"][0], 2),
        "top20_return_high": round(f["top20_return_range"][1], 2),
        "uplift_pp": round(f["campaign"]["uplift_pp"], 2),
        "uplift_ci": [round(x, 2) for x in f["campaign"]["uplift_ci95_pp"]],
        "wasted_payout_pct": round(f["campaign"]["share_of_payouts_to_people_who_would_have_opened_anyway"] * 100, 1),
        "break_even_value_all": round(c["break_even_value_per_account_eur"]),
        "earn_within_120d_pct": round(f["funnel_headline"]["earn_within_120d_share"] * 100, 1),
        "ever_earned_pct": round(f["funnel_headline"]["ever_earned_share"] * 100, 1),
        # Product offers: adjusted basis first (pooled, and by product); all-caused only as upper bound
        "product_return_adjusted": round(f["product_return_adjusted"], 2),
        "product_adjusted_low": round(f["product_adjusted_by_product"][0], 2),
        "product_adjusted_high": round(f["product_adjusted_by_product"][1], 2),
        "product_return_upper": round(f["product_return_upper"], 2),
        "campaign_incremental_share_pct": round(f["campaign_incremental_share"] * 100, 1),
        "travel_return_borrowed": round(f["travel"]["return_borrowed"], 2),
    }


def _np(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    raise TypeError(type(o))
