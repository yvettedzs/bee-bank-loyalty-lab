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

from analysis import campaign, config, data, features, funnel, segmentation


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
    for model in ["gradient_boosting", "logistic"]:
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
    best = max(model_results, key=lambda m: model_results[m]["qini_coefficient"])
    scores.index.name = "member_id"
    scores.reset_index().to_parquet(config.MEMBER_OUTPUT_DIR / "uplift_scores.parquet", index=False)
    results["uplift_model"] = {
        "approach": "T-learner (one classifier per group), 5-fold cross-fitting, features known before 1 Apr 2025",
        "features": list(X.columns),
        "models": model_results,
        "chosen_model": best,
        "chosen_by": "highest Qini coefficient (out-of-sample)",
        "overall_observed_uplift_pp": results["campaign"]["uplift_pp"],
        "assumed_value_new_savings_account_eur": config.ASSUMED_VALUE_NEW_SAVINGS_ACCOUNT_EUR,
    }
    results["uplift_by_age_band"] = by_age.to_dict(orient="records")
    results["uplift_by_pre_campaign_segment"] = by_seg.to_dict(orient="records")

    (config.RESULTS_DIR / "results.json").write_text(json.dumps(_jsonable(results), indent=2), encoding="utf-8")
    print(f"Phase 3 results written to {config.RESULTS_DIR} in {time.time() - t0:.0f}s")
    print(f.to_string(index=False))
    c = results["campaign"]
    print(f"Campaign: +{c['uplift_pp']:.2f}pp {c['uplift_ci95_pp']}, cost per incremental account "
          f"{c['cost_per_incremental_account_eur']:.2f} EUR {c['cost_per_incremental_account_ci95_eur']}")
    print(json.dumps(_jsonable(results["uplift_model"]["models"]), indent=2))
    print(by_seg.to_string(index=False))


if __name__ == "__main__":
    main()
