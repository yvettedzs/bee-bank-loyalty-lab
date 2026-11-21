"""Write the true values planted in the data.

ground_truth.json and ground_truth_segments.parquet are read ONLY by
data_gen/validate.py (and, in Phase 3, by the final 'check against truth'
step). The SQL models and analyses must never read them.
"""
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from data_gen import config
from data_gen.utils import write_table

Z95 = 1.959964


def _days_between(later, earlier) -> np.ndarray:
    """Whole calendar days between two timestamp columns (by date)."""
    return (pd.Series(later).dt.normalize() - pd.Series(earlier).dt.normalize()).dt.days.to_numpy()


def earns_with_voids(ledger: pd.DataFrame, tx: pd.DataFrame, holdings: pd.DataFrame) -> pd.DataFrame:
    """Earn rows with the moment they were voided (if ever).

    An earn is voided by the EARLIER of: the reversal of its ledger entry, or the
    refund of the purchase / cancellation of the product behind it. A refund can
    exist without a reversal when the earn had already been cashed out at year end.
    """
    earns = ledger[ledger["entry_type"].str.startswith("earn_")]
    rev = ledger[ledger["entry_type"] == "reversal"][["reverses_key", "action_ts"]]
    rev = rev.rename(columns={"reverses_key": "key", "action_ts": "reversed_ts"})
    earns = earns.merge(rev, on="key", how="left")

    refund = pd.Series(tx["refund_ts"].to_numpy(), index=tx["txn_id"].to_numpy())
    cancel = pd.Series(holdings["closed_at"].to_numpy(), index=holdings["holding_id"].to_numpy())
    is_partner = earns["entry_type"] == "earn_partner"
    earns["underlying_void_ts"] = earns["source_id"].map(refund).where(is_partner, earns["source_id"].map(cancel))
    earns["void_ts"] = earns[["reversed_ts", "underlying_void_ts"]].min(axis=1)
    return earns


def qualifying_earns(ledger: pd.DataFrame, tx: pd.DataFrame, holdings: pd.DataFrame,
                     people: pd.DataFrame) -> pd.DataFrame:
    """Earns that count for MAE: product, partner or campaign earns made while the
    member was registered and not opted out (on the action date), and not voided
    (reversed, refunded or cancelled) within 30 days of the action date.
    Goodwill does not count."""
    earns = earns_with_voids(ledger, tx, holdings)
    voided_30 = earns["void_ts"].notna() & (_days_between(earns["void_ts"], earns["action_ts"]) <= 30)
    return earns[~voided_30.to_numpy() & _member_on_action_date(earns, people)]


def _member_on_action_date(earns: pd.DataFrame, people: pd.DataFrame) -> np.ndarray:
    action = earns["action_ts"].dt.normalize()
    reg = pd.Series(people["reg_ts"].to_numpy()[earns["member_idx"]], index=earns.index).dt.normalize()
    opt = pd.Series(people["opt_out_ts"].to_numpy()[earns["member_idx"]], index=earns.index).dt.normalize()
    return ((reg <= action) & (opt.isna() | (action < opt))).to_numpy()


def funnel_truth(people: pd.DataFrame, ledger: pd.DataFrame, tx: pd.DataFrame, holdings: pd.DataFrame) -> dict:
    members = people[people["registered"]]
    q = qualifying_earns(ledger, tx, holdings, people)
    first = q.groupby("member_idx")["action_ts"].min()
    first_earn = members.index.to_series().map(first)
    days_to_first = _days_between(first_earn, members["reg_ts"])

    end = pd.Timestamp(config.END)
    mature = (end - members["reg_ts"].dt.normalize()).dt.days.to_numpy() >= 120
    within_120 = (days_to_first <= 120) & ~np.isnan(days_to_first.astype(float))
    ever = first_earn.notna().to_numpy()
    sleeper = (members["segment"] == "sleeper").to_numpy()
    return {
        "definition": "first qualifying earn (product/partner/campaign, made while registered and not opted out, "
                      "not reversed, refunded or cancelled within 30 days of the action date), by action date",
        "registered_members": int(len(members)),
        "members_with_120d_exposure": int(mature.sum()),
        "earn_within_120d_share": round(float(within_120[mature].mean()), 4),
        "target_earn_within_120d_share": config.TARGET_EARN_WITHIN_120D,
        "ever_earn_share": round(float(ever.mean()), 4),
        "target_ever_earn_share": config.TARGET_EVER_EARN,
        "never_earn_share": round(float(1 - ever.mean()), 4),
        "sleeper_share": round(float(sleeper.mean()), 4),
        "sleeper_minus_never_earn_pp": round(float(sleeper.mean() - (1 - ever.mean())) * 100, 2),
        "never_earn_share_by_segment": {
            s: round(float(1 - ever[(members["segment"] == s).to_numpy()].mean()), 4) for s in config.SEGMENTS},
        "median_days_to_first_earn": float(np.nanmedian(days_to_first)),
    }


def _ci_half_width(p_t: float, n_t: int, p_h: float, n_h: int) -> float:
    se = np.sqrt(p_t * (1 - p_t) / n_t + p_h * (1 - p_h) / n_h)
    return float(Z95 * se)


def campaign_truth(campaign: pd.DataFrame, ledger: pd.DataFrame, extra: dict) -> dict:
    t = campaign[campaign["group"] == "treatment"]
    h = campaign[campaign["group"] == "holdout"]

    def block(c_all: pd.DataFrame) -> dict:
        ct, ch = c_all[c_all["group"] == "treatment"], c_all[c_all["group"] == "holdout"]
        p_h = float(c_all["p0"].mean())
        uplift = float(c_all["uplift"].mean())
        p_t = p_h + uplift
        hw = _ci_half_width(p_t, len(ct), p_h, len(ch))
        return {
            "n_eligible": int(len(c_all)), "n_treatment": int(len(ct)), "n_holdout": int(len(ch)),
            "baseline_rate": round(p_h, 4),
            "true_uplift_pp": round(uplift * 100, 3),
            "expected_treatment_rate": round(p_t, 4),
            "realized_uplift_pp_potential_outcomes": round(float((c_all["y1"].astype(int) - c_all["y0"].astype(int)).mean()) * 100, 3),
            "observed_rate_treatment": round(float(ct["opened"].mean()), 4),
            "observed_rate_holdout": round(float(ch["opened"].mean()), 4),
            "observed_diff_pp": round(float(ct["opened"].mean() - ch["opened"].mean()) * 100, 3),
            "expected_ci95_half_width_pp": round(hw * 100, 3),
            "expected_ci95_width_pp": round(2 * hw * 100, 3),
        }

    by_segment = {s: block(campaign[campaign["segment"] == s]) for s in config.SEGMENTS}
    payouts = ledger[ledger["entry_type"] == "earn_campaign"]
    payouts_reversed = ledger[(ledger["entry_type"] == "reversal") & (ledger["campaign_id"] == config.CAMPAIGN_ID)]
    incremental_treated = int((t["y1"].astype(int) - t["y0"].astype(int)).sum())
    exp_cost = config.CAMPAIGN_REWARD * (t["p0"] + t["uplift"]).mean() / t["uplift"].mean()
    return {
        "campaign_id": config.CAMPAIGN_ID,
        "design": "randomized, 80/20 treatment/holdout, eligible = members registered before start without a savings account",
        "target_avg_uplift_pp": config.TRUE_AVG_UPLIFT * 100,
        "holdout_share_realized": round(len(h) / len(campaign), 4),
        "overall": block(campaign),
        "by_segment": by_segment,
        "true_uplift_pp_by_age_band": {
            a: round(float(campaign.loc[campaign["age_band"] == a, "uplift"].mean()) * 100, 3)
            for a in sorted(campaign["age_band"].unique())},
        "uplift_scale_factor": round(extra["uplift_scale"], 6),
        "ci_note": "expected 95% CI for (treatment rate - holdout rate) using true rates and realized group sizes; "
                   "segment differences smaller than these widths are not distinguishable from noise",
        "payouts_count": int(len(payouts)),
        "payouts_be": int(payouts["amount_cents"].sum() // 100),
        "payouts_reversed_count": int(len(payouts_reversed)),
        "incremental_accounts_in_treatment_true": incremental_treated,
        "true_uplift_in_treatment_pp": round(incremental_treated / len(t) * 100, 3),
        "true_cost_per_incremental_account_eur": round(float(payouts["amount_cents"].sum() / 100 / max(incremental_treated, 1)), 2),
        "expected_cost_per_incremental_account_eur_population": round(float(exp_cost), 2),
        "cost_definition": "all 50 BE€ payouts (gross, before cancellations) / extra accounts the campaign caused "
                           "in the treatment group",
        "cost_note": "true_cost uses the TRUE extra accounts in this sample (sum of Y1 - Y0 over the treatment group, "
                     "known only to the generator). An analysis must ESTIMATE the extra accounts from the holdout: "
                     "n_treatment x (treatment rate - holdout rate). Same definition; the estimate differs from the "
                     "true value by holdout sampling noise, so the true value should fall inside the estimate's 95% CI. "
                     "expected_cost_..._population uses the true opening probabilities instead of realized outcomes.",
    }


def dq_truth(people, ledger, tx, holdings, waived_count, n_ledger_dups, n_txn_dups) -> dict:
    earns = ledger[ledger["entry_type"].str.startswith("earn_")]
    voids = earns_with_voids(ledger, tx, holdings)
    unrecovered = voids[voids["underlying_void_ts"].notna() & voids["reversed_ts"].isna()]
    unrecovered_partner = unrecovered["entry_type"] == "earn_partner"
    action_month = earns["action_ts"].dt.to_period("M")
    credit_month = earns["credited_ts"].dt.to_period("M")
    late = action_month != credit_month
    lag_h = (ledger["credited_ts"] - ledger["action_ts"]).dt.total_seconds() / 3600

    rev = ledger[ledger["entry_type"] == "reversal"].merge(
        ledger[["key", "action_ts"]].rename(columns={"key": "reverses_key", "action_ts": "earn_action_ts"}),
        on="reverses_key")
    rev_days = _days_between(rev["action_ts"], rev["earn_action_ts"])
    goodwill = ledger[ledger["entry_type"] == "goodwill"]
    return {
        "ledger_duplicate_rows": n_ledger_dups,
        "ledger_duplicate_rule": "same entry_type + source_id + member_id + action_ts + amount, different ledger_id",
        "partner_txn_duplicate_rows": n_txn_dups,
        "partner_txn_duplicate_rule": "exact duplicate rows (same txn_id)",
        "earns_credited_in_later_month": int(late.sum()),
        "earns_credited_in_later_year": int((earns["credited_ts"].dt.year != earns["action_ts"].dt.year).sum()),
        "max_credit_lag_hours": round(float(lag_h.max()), 2),
        "reversals_total": int(len(rev)),
        "reversals_within_30d": int((rev_days <= 30).sum()),
        "reversals_after_30d": int((rev_days > 30).sum()),
        "reversals_waived_after_year_end_conversion": int(waived_count),
        "unrecovered_refunds": {
            "rule": "earn whose purchase was refunded or product cancelled, with no reversal "
                    "(already cashed out at year end); a cost to the bank",
            "count": int(len(unrecovered)),
            "be": round(float(unrecovered["amount_cents"].sum()) / 100, 2),
            "refunded_purchases": int(unrecovered_partner.sum()),
            "refunded_purchases_be": round(float(unrecovered.loc[unrecovered_partner, "amount_cents"].sum()) / 100, 2),
            "cancelled_products": int((~unrecovered_partner).sum()),
            "cancelled_products_be": round(float(unrecovered.loc[~unrecovered_partner, "amount_cents"].sum()) / 100, 2),
        },
        "refunded_partner_txns": int(tx["refund_ts"].notna().sum()),
        "goodwill_credits": int(len(goodwill)),
        "goodwill_be": int(goodwill["amount_cents"].sum() // 100),
        "joint_accounts": int((people["second_holder_idx"] >= 0).sum()),
        "partner_txns_by_second_holder": int((tx["cust_idx"] != tx["beneficiary_idx"]).sum()),
        "customers_without_current_account": int((~people["has_account"]).sum()),
        "customers_under_18_at_start": int((people["age_at_start"] < 18).sum()),
        "members_registered_after_turning_18_in_window": int(people["turned_18_in_window"].sum()),
        "members_opted_out": int(people["opt_out_ts"].notna().sum()),
        "entries_after_opt_out": _entries_after_opt_out(people, ledger),
        "entries_after_opt_out_note": "control failure found by validation (not planted on purpose): "
                                      "product rewards credited to opted-out members, then spent",
    }


def _entries_after_opt_out(people: pd.DataFrame, ledger: pd.DataFrame) -> dict:
    opt = pd.Series(people["opt_out_ts"].to_numpy()[ledger["member_idx"]], index=ledger.index)
    after = ledger[opt.notna() & (ledger["action_ts"] >= opt)]
    earns = after[after["entry_type"].str.startswith("earn_")]
    return {
        "total": int(len(after)),
        "earns": int(len(earns)),
        "earns_be": round(float(earns["amount_cents"].sum()) / 100, 2),
        "members_credited": int(earns["member_idx"].nunique()),
        "redemptions": int((after["entry_type"] == "redeem").sum()),
        "conversions": int((after["entry_type"] == "year_end_conversion").sum()),
        "members_with_any_entry": int(after["member_idx"].nunique()),
    }


def segment_truth(people: pd.DataFrame) -> dict:
    members = people[people["registered"]]
    counts = members["segment"].value_counts()
    return {
        "target_shares": config.SEGMENT_SHARES,
        "counts": {s: int(counts.get(s, 0)) for s in config.SEGMENTS},
        "realized_shares": {s: round(float(counts.get(s, 0) / len(members)), 4) for s in config.SEGMENTS},
        "behaviour": {s: {
            "partner_txn_per_active_month": config.PARTNER_TXN_PER_MONTH[s],
            "monthly_redeem_prob": config.MONTHLY_REDEEM_PROB[s],
            "year_end_convert_prob": config.YEAR_END_CONVERT_PROB[s],
            "offer_take_up_prob": config.OFFER_TAKE_UP_PROB[s],
            "monthly_lapse_prob": config.MONTHLY_LAPSE_PROB[s],
        } for s in config.SEGMENTS},
        "file": "data_gen/ground_truth_segments.parquet",
    }


def _jsonable(x):
    if isinstance(x, dict):
        return {k: _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, date):
        return x.isoformat()
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating,)):
        return float(x)
    return x


def write(out_dir: Path, people, ledger, tx, holdings, campaign, campaign_extra, waived_count,
          n_ledger_dups, n_txn_dups) -> dict:
    earn_p = ledger[ledger["entry_type"] == "earn_partner"]
    truth = {
        "note": "SYNTHETIC DATA. True values planted by the generator. Only validate.py may read this file.",
        "seed": config.SEED,
        "window": {"start": config.START, "end": config.END},
        "n_customers": int(len(people)),
        "funnel": funnel_truth(people, ledger, tx, holdings),
        "campaign": campaign_truth(campaign, ledger, campaign_extra),
        "segments": segment_truth(people),
        "partner_cashback": {
            "target_avg_rate": config.TARGET_AVG_CASHBACK,
            "realized_avg_rate_spend_weighted": round(float(earn_p["amount_cents"].sum() / tx.loc[tx["cust_idx"] >= 0, "amount_cents"].sum()), 4),
        },
        "data_quality": dq_truth(people, ledger, tx, holdings, waived_count, n_ledger_dups, n_txn_dups),
        "calibration_sources": {
            "earn_within_120d": "Erste Moneyback, Hungary, 2022: ~17% of programme triers go on to earn (~4 months)",
            "partner_cashback": "NatWest MyRewards, UK, 2022: ~6% average cashback at partners",
        },
    }
    truth = _jsonable(truth)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "ground_truth.json").write_text(json.dumps(truth, indent=2, ensure_ascii=False), encoding="utf-8")

    seg = people.loc[people["registered"], ["customer_id", "segment"]].reset_index(drop=True)
    write_table(seg, "ground_truth_segments", out_dir)
    return truth
