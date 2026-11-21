"""Member features, computed "as of" a date (synthetic data).

Everything here only uses events known before `as_of`:
ledger entries credited before it, purchases, product openings and app
sessions before it. That makes the same code usable for
  * the full-window segmentation (as_of = day after data end), and
  * the uplift model and pre-campaign segments (as_of = campaign start),
without post-treatment information leaking in.

Never-earners: ratio features (per active month, shares of earned BE€) are set
to 0 and flagged with never_earned = 1, never left as NaN.
"""
import numpy as np
import pandas as pd

EARN_TYPES = ["earn_partner", "earn_product", "earn_campaign"]
PRODUCTS = ["CREDIT_CARD", "INVESTMENT", "HOME_INS", "TRAVEL_INS", "SAVINGS"]

# Behavioural features used to find segments
SEGMENT_FEATURES = [
    "never_earned", "active_share", "partner_earns_per_active_month", "product_earns",
    "partner_share_of_earned", "redeem_share_of_earned", "convert_share_of_earned", "sessions_per_month",
]


def _safe_ratio(num: pd.Series, den: pd.Series) -> pd.Series:
    """num / den, and 0 where den is 0 (never-earners)."""
    return (num / den.where(den > 0)).fillna(0.0)


def member_features(frames: dict[str, pd.DataFrame], as_of) -> pd.DataFrame:
    """One row per member registered before `as_of`, indexed by member_id."""
    as_of = pd.Timestamp(as_of)
    m = frames["members"]
    m = m[m["registered_at"] < as_of].set_index("member_id")
    idx = m.index

    out = pd.DataFrame(index=idx)
    # --- Profile (known at as_of) ---
    out["age"] = m["age_at_programme_start"].astype(float)
    out["tenure_years"] = (as_of - pd.to_datetime(m["customer_since"])).dt.days / 365.25
    out["is_joint_account"] = m["is_joint_account"].astype(int)
    out["months_member"] = ((as_of - m["registered_at"]).dt.days / 30.44).clip(lower=1 / 30.44)
    for region in sorted(frames["members"]["region"].unique()):
        out[f"region_{region}"] = (m["region"] == region).astype(int)

    # --- Ledger: only entries credited before as_of ---
    led = frames["ledger"]
    led = led[(led["credited_ts"] < as_of) & led["member_id"].isin(idx)]
    earns = led[led["entry_type"].isin(EARN_TYPES)]
    by = lambda df: df.groupby("member_id")
    count = lambda df: by(df).size().reindex(idx, fill_value=0)
    total = lambda df: by(df)["amount_be"].sum().reindex(idx, fill_value=0.0)

    out["partner_earns"] = count(earns[earns["entry_type"] == "earn_partner"])
    out["product_earns"] = count(earns[earns["entry_type"] != "earn_partner"])
    earn_months = earns.assign(month=earns["action_ts"].dt.to_period("M")).drop_duplicates(["member_id", "month"])
    out["active_months"] = count(earn_months)
    out["never_earned"] = (out["active_months"] == 0).astype(int)
    out["active_share"] = (out["active_months"] / np.ceil(out["months_member"])).clip(upper=1.0)
    out["partner_earns_per_active_month"] = _safe_ratio(out["partner_earns"], out["active_months"])
    out["product_earns_per_active_month"] = _safe_ratio(out["product_earns"], out["active_months"])

    earned = (total(earns) + total(led[led["entry_type"] == "goodwill"])
              + total(led[led["entry_type"] == "reversal"]))          # reversals are negative
    out["earned_be"] = earned.clip(lower=0)
    out["partner_share_of_earned"] = _safe_ratio(total(earns[earns["entry_type"] == "earn_partner"]), out["earned_be"]).clip(0, 1)
    out["redeemed_be"] = -total(led[led["entry_type"] == "redeem"])
    out["converted_be"] = -total(led[led["entry_type"] == "year_end_conversion"])
    out["redeem_share_of_earned"] = _safe_ratio(out["redeemed_be"], out["earned_be"]).clip(0, 1)
    out["convert_share_of_earned"] = _safe_ratio(out["converted_be"], out["earned_be"]).clip(0, 1)
    out["n_redemptions"] = count(led[led["entry_type"] == "redeem"])
    out["has_converted"] = (out["converted_be"] > 0).astype(int)
    out["balance_be"] = total(led)

    # --- Partner spend before as_of ---
    tx = frames["partner_txns"]
    tx = tx[(tx["txn_ts"] < as_of) & tx["member_id"].isin(idx)]
    out["partner_spend_eur"] = tx.groupby("member_id")["amount_eur"].sum().reindex(idx, fill_value=0.0)

    # --- App sessions while a member, before as_of ---
    s = frames["sessions"]
    s = s[(s["session_start"] < as_of) & s["member_id"].isin(idx)]
    s = s[s["session_start"] >= s["member_id"].map(m["registered_at"])]
    out["sessions_per_month"] = s.groupby("member_id").size().reindex(idx, fill_value=0) / out["months_member"]
    out["hub_views_per_month"] = s[s["viewed_beeeuro_hub"]].groupby("member_id").size().reindex(idx, fill_value=0) / out["months_member"]
    recent = s[s["session_start"] >= as_of - pd.Timedelta(days=90)]
    out["sessions_last_90d"] = recent.groupby("member_id").size().reindex(idx, fill_value=0)

    # --- Products held at as_of (opened before, not closed before) ---
    h = frames["holdings"]
    h = h[(h["opened_at"] < as_of) & h["member_id"].isin(idx)]
    h = h[h["closed_at"].isna() | (h["closed_at"] >= as_of)]
    for p in PRODUCTS:
        out[f"has_{p.lower()}"] = h[h["product_code"] == p].groupby("member_id").size().reindex(idx, fill_value=0).clip(upper=1)
    out["n_products"] = out[[f"has_{p.lower()}" for p in PRODUCTS]].sum(axis=1)

    assert not out.isna().any().any(), "features must not contain NaN"
    return out.sort_index()
