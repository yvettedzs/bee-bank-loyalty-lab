"""Run every Phase 3 analysis and write the results (synthetic data).

    python -m analysis.run_all

Reads only the DuckDB warehouse. Writes:
  analysis/results/results.json and *.csv      small tables (tracked in git)
  data/processed/analysis/*.parquet             per-member outputs (git-ignored)
`python -m data_gen.validate --analysis` then compares them with the ground truth.
"""
import json
import time

import numpy as np
import pandas as pd

from analysis import campaign, config, data, features, funnel, profit, segmentation


def _jsonable(x):
    if isinstance(x, dict):
        return {k: _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating, float)):
        return None if not np.isfinite(x) else float(x)
    return x


def main() -> None:
    t0 = time.time()
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    config.MEMBER_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    con = data.connect()
    frames = data.load_frames(con)
    results = {"note": "SYNTHETIC DATA. Phase 3 results, computed from the warehouse only."}

    # --- 1. Funnel and cohorts -----------------------------------------------------
    f = funnel.funnel(frames)
    f.to_csv(config.RESULTS_DIR / "funnel.csv", index=False)
    funnel.cohort_retention(frames).to_csv(config.RESULTS_DIR / "cohort_retention.csv")
    results["funnel"] = funnel.activation_summary(frames)
    results["funnel"]["stages"] = f.to_dict(orient="records")

    # --- 2. Segmentation: full window (describe members) -----------------------------
    full = features.member_features(frames, pd.Timestamp(config.DATA_END) + pd.Timedelta(days=1))
    seg_full, profile_full = segmentation.segment(full)
    profile_full.to_csv(config.RESULTS_DIR / "segment_profiles.csv")
    sil = segmentation.silhouette_by_k(full)
    sil.to_csv(config.RESULTS_DIR / "segment_silhouette.csv", index=False)

    # --- 2b. Segmentation: pre-campaign features only (for the campaign cut) ---------
    as_of = pd.Timestamp(config.CAMPAIGN_START)
    pre = features.member_features(frames, as_of)
    seg_pre, profile_pre = segmentation.segment(pre)
    profile_pre.to_csv(config.RESULTS_DIR / "segment_profiles_pre_campaign.csv")
    segments = pd.DataFrame({"segment_full_window": seg_full}).join(seg_pre.rename("segment_pre_campaign"))
    # Ever earned (same rule as MAE, restated): the population for the tested segmentation check
    first_earn = frames["first_earn"].set_index("member_id")["first_earn_date"]
    segments["ever_earned"] = first_earn.reindex(segments.index).notna()
    segments.index.name = "member_id"
    segments.reset_index().to_parquet(config.MEMBER_OUTPUT_DIR / "member_segments.parquet", index=False)
    results["segmentation"] = {
        "features": features.SEGMENT_FEATURES,
        "k": config.N_SEGMENTS,
        "silhouette_by_k": sil.to_dict(orient="records"),
        "best_k_by_silhouette": int(sil.loc[sil["silhouette"].idxmax(), "k"]),
        "full_window_shares": profile_full["share"].to_dict(),
        "pre_campaign_shares": profile_pre["share"].to_dict(),
    }

    # --- 3. Campaign: naive vs incremental ------------------------------------------
    c = frames["campaign"].set_index("member_id")
    df = pd.DataFrame({"treated": (c["assignment_group"] == "treatment").astype(int),
                       "opened": c["opened_savings_in_window"].astype(int),
                       "payout_be": c["payout_be"]})
    results["campaign"] = campaign.headline(df)

    # Uplift by observable age band (age on the campaign start) and by PRE-campaign recovered segment
    birth = pd.to_datetime(frames["members"].set_index("member_id")["birth_date"])
    age = (pd.Timestamp(config.CAMPAIGN_START) - birth).dt.days / 365.25
    age_band = pd.cut(age, [0, 35, 55, 200], labels=["18-34", "35-54", "55+"], right=False).astype(str)
    df = df.join(age_band.rename("age_band")).join(seg_pre.rename("segment_pre_campaign"))
    by_age = campaign.uplift_table(df, "age_band")
    by_seg = campaign.uplift_table(df, "segment_pre_campaign")
    by_age.to_csv(config.RESULTS_DIR / "uplift_by_age_band.csv", index=False)
    by_seg.to_csv(config.RESULTS_DIR / "uplift_by_pre_campaign_segment.csv", index=False)

    # --- 4. T-learner uplift model (out-of-sample, pre-campaign features only) --------
    X = pre.loc[df.index]
    scores = pd.DataFrame(index=df.index)
    model_results = {}
    for model in config.UPLIFT_MODELS:
        scores[model] = campaign.t_learner_scores(X, df["treated"], df["opened"], model)
        curve = campaign.by_depth(df.join(scores[model].rename("score")), "score")
        curve.to_csv(config.RESULTS_DIR / f"uplift_by_depth_{model}.csv", index=False)
        top = curve[curve["is_top_20pct"]].iloc[0]
        be = curve[curve["is_break_even_depth"]]
        model_results[model] = {
            "qini_coefficient": round(campaign.qini_coefficient(curve), 6),
            "top_20pct_observed_uplift_pp": round(float(top["observed_uplift_pp"]), 3),
            "top_20pct_cost_per_incremental_eur": round(float(top["cost_per_incremental_eur"]), 2),
            "break_even_depth": float(be["depth"].iloc[0]) if len(be) else None,
            "break_even_cost_per_incremental_eur": round(float(be["cost_per_incremental_eur"].iloc[0]), 2) if len(be) else None,
        }
    scores.index.name = "member_id"
    scores.reset_index().to_parquet(config.MEMBER_OUTPUT_DIR / "uplift_scores.parquet", index=False)
    top_costs = [model_results[m]["top_20pct_cost_per_incremental_eur"] for m in config.UPLIFT_MODELS]
    top_uplifts = [model_results[m]["top_20pct_observed_uplift_pp"] for m in config.UPLIFT_MODELS]
    results["uplift_model"] = {
        "approach": "T-learner (one classifier per group), 5-fold cross-fitting, features known before 1 Apr 2025",
        "features": list(X.columns),
        "models": model_results,
        "primary_model": config.PRIMARY_UPLIFT_MODEL,
        "primary_model_reason": ("logistic regression is the primary model because it is the simpler baseline. "
                                 "This choice was fixed after the first run, so gradient boosting is shown alongside "
                                 "for transparency, not as a selection."),
        # Always quote the top 20% as a range across both models, never one model alone
        "top_20pct_cost_per_incremental_range_eur": [min(top_costs), max(top_costs)],
        "top_20pct_observed_uplift_range_pp": [min(top_uplifts), max(top_uplifts)],
        "overall_observed_uplift_pp": results["campaign"]["uplift_pp"],
        "assumed_value_new_savings_account_eur": config.ASSUMED_VALUE_NEW_SAVINGS_ACCOUNT_EUR,
    }
    results["uplift_by_age_band"] = by_age.to_dict(orient="records")
    results["uplift_by_pre_campaign_segment"] = by_seg.to_dict(orient="records")

    # --- 5. Profit framework -----------------------------------------------------------
    df["net_paid_be"] = profit.net_campaign_paid(frames).reindex(df.index).fillna(0.0)
    savings_margin = config.ASSUMED_FIRST_YEAR_MARGIN_EUR["SAVINGS"]
    scenarios = profit.campaign_scenarios(df, scores)
    campaign_profit = {name: profit.campaign_profit(d, savings_margin) for name, d in scenarios.items()}
    sens = profit.savings_value_sensitivity(scenarios)
    sens.to_csv(config.RESULTS_DIR / "profit_campaign_value_sensitivity.csv", index=False)
    partner, finding = profit.partner_cashback_economics(frames)
    partner.to_csv(config.RESULTS_DIR / "profit_partner_cashback.csv", index=False)
    products = profit.product_reward_economics(frames, results["campaign"]["campaign_incremental_share"])
    products.to_csv(config.RESULTS_DIR / "profit_product_rewards.csv", index=False)
    by_segment = profit.programme_by_segment(frames, seg_full, results["campaign"]["campaign_incremental_share"])
    by_segment.to_csv(config.RESULTS_DIR / "profit_by_segment.csv", index=False)
    by_earn = profit.returns_by_earn_type(frames, campaign_profit["all_targeted"], partner, products)
    by_earn.to_csv(config.RESULTS_DIR / "profit_by_earn_type.csv", index=False)
    profit.assumptions_table().to_csv(config.RESULTS_DIR / "profit_assumptions.csv", index=False)
    pd.DataFrame([{"scenario": k, **{c: v for c, v in p.items() if not isinstance(v, list)},
                   "ci95_low_return": p["return_per_be_ci95"][0], "ci95_high_return": p["return_per_be_ci95"][1]}
                  for k, p in campaign_profit.items()]).to_csv(config.RESULTS_DIR / "profit_campaign.csv", index=False)
    top_returns = [campaign_profit[f"top_20pct_{m}"]["return_per_be"] for m in config.UPLIFT_MODELS]
    results["profit"] = {
        "business_question": ("Where should the next BeeEuro go? Which customers, actions and offers should the "
                              "BeeEuro budget go to, so that each BeeEuro produces behaviour the bank wouldn't have "
                              "got without it?"),
        "success_measure": "incremental profit = margin from behaviour the programme caused - net BeeEuros paid; "
                           "return per BeeEuro = margin caused / net BeeEuros paid (> 1.0 = profitable)",
        "assumptions": {
            "first_year_margin_eur": config.ASSUMED_FIRST_YEAR_MARGIN_EUR,
            "interchange_debit": config.ASSUMED_INTERCHANGE_DEBIT,
            "interchange_credit": config.ASSUMED_INTERCHANGE_CREDIT,
            "credit_share_for_card_holders": config.ASSUMED_CREDIT_SHARE_FOR_CARD_HOLDERS,
            "partner_funded_share_base": config.ASSUMED_PARTNER_FUNDED_SHARE,
            "source": "labelled assumptions, see docs/calibration_sources.md",
        },
        "campaign": campaign_profit,
        "campaign_top_20pct_return_range": [min(top_returns), max(top_returns)],
        "campaign_break_even_value_per_account_eur": {
            name: p["break_even_value_per_account_eur"] for name, p in campaign_profit.items()},
        "partner_cashback": partner.to_dict(orient="records"),
        "finding_interchange_vs_cashback": finding,
        # Figures the story's opening quotes (the product figure on the ADJUSTED basis)
        "opening": profit.opening_figures(frames, by_earn, products),
    }

    (config.RESULTS_DIR / "results.json").write_text(json.dumps(_jsonable(results), indent=2), encoding="utf-8")
    print(f"Phase 3 results written to {config.RESULTS_DIR} in {time.time() - t0:.0f}s")
    print(f.to_string(index=False))
    c = results["campaign"]
    print(f"Campaign: +{c['uplift_pp']:.2f}pp {c['uplift_ci95_pp']}, cost per incremental account "
          f"{c['cost_per_incremental_account_eur']:.2f} EUR {c['cost_per_incremental_account_ci95_eur']}")
    print(json.dumps(_jsonable(results["uplift_model"]["models"]), indent=2))
    for name, p in campaign_profit.items():
        print(f"Profit {name}: return per BE {p['return_per_be']} {p['return_per_be_ci95']}, "
              f"profit {p['incremental_profit_eur']} EUR, break-even value {p['break_even_value_per_account_eur']} EUR")
    print(finding["text"])
    print(partner[["partner_funded_share", "interchange_eur", "bank_paid_be", "return_per_be_upper_bound"]].to_string(index=False))
    print(products[products["is_base_margin"]][["product_code", "kept_openings", "net_reward_paid_be",
                                                "incrementality_case", "return_per_be", "break_even_margin_eur"]].to_string(index=False))
    print(by_segment.drop(columns="evidence").to_string(index=False))


if __name__ == "__main__":
    main()
