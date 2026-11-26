"""Funnel and monthly cohort retention (synthetic data).

Censoring: only members whose window is fully inside the data count towards a
rate; cohort-retention cells after Dec 2025 are left empty (unknown), not 0.
"""
import pandas as pd

from analysis import config

DATA_END = pd.Timestamp(config.DATA_END)
# Base: members registered by 31 Aug 2025 (64.6%). The headline "ever earned"
# (60.2%) uses ALL members; see activation_summary(). Same definition, different base.
EVER_STAGE = "First earn by 31 Dec 2025 (members registered by 31 Aug 2025)"


def funnel(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Stages from customer to repeat earner.

    The member stages use members who registered by 31 Aug 2025, so the
    120-day first-earn window is complete for all of them.
    """
    cust = frames["customers"]
    adult_at_end = pd.to_datetime(cust["birth_date"]) + pd.DateOffset(years=18) <= DATA_END
    eligible = cust[(cust["account_role"] == "main holder") & adult_at_end]

    fe = frames["first_earn"]
    mature = fe[pd.to_datetime(fe["registration_date"]) + pd.Timedelta(days=120) <= DATA_END]
    ids = set(mature["member_id"])

    led = frames["ledger"]
    q = led[led["is_qualifying_published"].fillna(False).astype(bool) & led["member_id"].isin(ids)]
    active_months = q.assign(m=q["action_ts"].dt.to_period("M")).groupby("member_id")["m"].nunique()
    redeemers = set(led.loc[(led["entry_type"] == "redeem") & led["member_id"].isin(ids), "member_id"])
    earners = mature[mature["first_earn_date"].notna()]

    # (stage, count, base stage for the rate)
    stages = [
        ("Customers", len(cust), None),
        ("Eligible (adult main holder of a current account)", len(eligible), "Customers"),
        ("Registered (all)", int(cust["is_member"].sum()), "Eligible (adult main holder of a current account)"),
        ("Registered by 31 Aug 2025 (120-day window complete)", len(mature), None),
        ("First earn within 120 days", int((mature["days_to_first_earn"] <= 120).fillna(False).astype(bool).sum()),
         "Registered by 31 Aug 2025 (120-day window complete)"),
        (EVER_STAGE, len(earners), "Registered by 31 Aug 2025 (120-day window complete)"),
        ("Redeemed in the app at least once", len(redeemers & set(earners["member_id"])), EVER_STAGE),
        ("Repeat earner (2+ active months)", int((active_months >= 2).sum()), EVER_STAGE),
    ]
    counts = {stage: count for stage, count, _ in stages}
    rates = [round(count / counts[base], 4) if base else None for _, count, base in stages]
    out = pd.DataFrame(stages, columns=["stage", "count", "rate_base"])
    out["rate"] = rates
    return out


def activation_summary(frames: dict[str, pd.DataFrame]) -> dict:
    """Headline funnel rates on the same population as the KPI dictionary."""
    fe = frames["first_earn"]
    exposure = (DATA_END - pd.to_datetime(fe["registration_date"])).dt.days
    mature = fe[exposure >= 120]
    # Never-earners have no days_to_first_earn: they count as "not within 120 days", not as missing
    within = (mature["days_to_first_earn"] <= 120).fillna(False).astype(bool)
    return {
        "earn_within_120d_share": round(float(within.mean()), 4),
        "earn_within_120d_base": f"members with at least 120 days in the window ({len(mature):,})",
        "ever_earned_share": round(float(fe["first_earn_date"].notna().mean()), 4),
        "ever_earned_base": f"all registered members ({len(fe):,})",
        "ever_earned_share_registered_by_31_aug_2025": round(
            float(fe.loc[pd.to_datetime(fe["registration_date"]) + pd.Timedelta(days=120) <= DATA_END,
                         "first_earn_date"].notna().mean()), 4),
        "median_days_to_first_earn": float(fe["days_to_first_earn"].median()),
        "members_with_120d_exposure": int(len(mature)),
    }


def cohort_retention(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Share of each registration-month cohort in MAE, by months since registration.

    Cells whose calendar month is after Dec 2025 are NaN (not observed yet).
    """
    m = frames["members"][["member_id", "registration_date"]].copy()
    m["cohort"] = pd.to_datetime(m["registration_date"]).dt.to_period("M")
    size = m.groupby("cohort").size()

    led = frames["ledger"]
    q = led[led["is_qualifying_published"].fillna(False).astype(bool)]
    active = q.assign(month=q["action_ts"].dt.to_period("M"))[["member_id", "month"]].drop_duplicates()
    active = active.merge(m[["member_id", "cohort"]], on="member_id")
    active["months_since"] = (active["month"] - active["cohort"]).apply(lambda x: x.n)

    n_months = (pd.Period(DATA_END, "M") - size.index.min()).n + 1
    counts = active.groupby(["cohort", "months_since"]).size().unstack(fill_value=0)
    counts = counts.reindex(columns=range(n_months), fill_value=0)
    table = counts.div(size, axis=0).reindex(size.index)
    last = pd.Period(DATA_END, "M")
    for cohort in table.index:
        for k in table.columns:
            if cohort + k > last:
                table.loc[cohort, k] = float("nan")
            elif pd.isna(table.loc[cohort, k]):
                table.loc[cohort, k] = 0.0
    table.index = table.index.astype(str)
    table.insert(0, "cohort_size", size.to_numpy())
    return table.round(4)
