"""Tests for the Phase 3 analyses (synthetic data).

Run from the repo root:  python -m pytest analysis/tests -q
Tests marked "warehouse" need data/processed/bee_bank.duckdb (`python -m sql.build`).
"""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from analysis import campaign, config, data, features, funnel, segmentation

ANALYSIS_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def frames():
    if not config.DB_PATH.exists():
        pytest.skip("warehouse missing: run `python -m sql.build` first")
    con = data.connect()
    yield data.load_frames(con)
    con.close()


# --- No access to the ground truth ------------------------------------------------

def test_analysis_code_never_mentions_ground_truth():
    offenders = [p.name for p in ANALYSIS_DIR.rglob("*.py")
                 if "tests" not in p.parts and "ground_truth" in p.read_text(encoding="utf-8")]
    assert offenders == []


# --- Statistics ----------------------------------------------------------------------

def test_newcombe_ci_matches_published_example():
    # Newcombe (1998), Statistics in Medicine 17:873-890, example: 56/70 vs 48/80 -> 0.0524 to 0.3339
    d, lo, hi = campaign.diff_ci(56, 70, 48, 80)
    assert d == pytest.approx(0.2)
    assert lo == pytest.approx(0.0524, abs=5e-4)
    assert hi == pytest.approx(0.3339, abs=5e-4)


def _toy_campaign(n=20000, seed=0):
    """Toy experiment: uplift is 10pp when x > 0, else 0; baseline 5%."""
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    treated = rng.random(n) < 0.8
    p = 0.05 + np.where(treated & (x > 0), 0.10, 0.0)
    opened = rng.random(n) < p
    df = pd.DataFrame({"treated": treated.astype(int), "opened": opened.astype(int),
                       "payout_be": np.where(treated & opened, 50.0, 0.0)})
    return df, pd.DataFrame({"x": x, "noise": rng.normal(size=n)})


@pytest.mark.parametrize("model", ["gradient_boosting", "logistic"])
def test_t_learner_recovers_known_uplift(model):
    df, X = _toy_campaign()
    scores = campaign.t_learner_scores(X, df["treated"], df["opened"], model)
    assert scores.notna().all()
    # Members with real uplift (x > 0) must score higher on average ...
    assert scores[X["x"] > 0].mean() - scores[X["x"] <= 0].mean() > 0.05
    # ... and targeting the top 20% must beat the average uplift
    curve = campaign.by_depth(df.join(scores.rename("score")), "score")
    top = curve[curve["is_top_20pct"]].iloc[0]
    assert top["observed_uplift_pp"] > curve.iloc[-1]["observed_uplift_pp"]
    assert campaign.qini_coefficient(curve) > 0


def test_cost_ci_bounds_are_ordered_and_full_depth_equals_headline():
    df, X = _toy_campaign(seed=1)
    h = campaign.headline(df)
    lo, hi = h["cost_per_incremental_account_ci95_eur"]
    assert lo < h["cost_per_incremental_account_eur"] < hi
    curve = campaign.by_depth(df.assign(score=X["x"]), "score")
    assert curve.iloc[-1]["cost_per_incremental_eur"] == pytest.approx(h["cost_per_incremental_account_eur"], abs=0.01)


def test_break_even_is_the_deepest_affordable_depth():
    df, X = _toy_campaign(seed=2)
    curve = campaign.by_depth(df.assign(score=X["x"]), "score")
    marked = curve[curve["is_break_even_depth"]]
    assert len(marked) == 1
    affordable = curve[curve["cost_per_incremental_eur"] <= config.ASSUMED_VALUE_NEW_SAVINGS_ACCOUNT_EUR]
    assert marked["depth"].iloc[0] == affordable["depth"].max()


# --- Features: no leakage, never-earners handled ------------------------------------------

@pytest.mark.warehouse
def test_pre_campaign_features_do_not_use_later_data(frames):
    as_of = pd.Timestamp(config.CAMPAIGN_START)
    with_future = features.member_features(frames, as_of)
    without_future = features.member_features(data.truncate(frames, as_of), as_of)
    pd.testing.assert_frame_equal(with_future, without_future)


@pytest.mark.warehouse
def test_never_earners_get_zero_ratios_and_a_flag(frames):
    f = features.member_features(frames, pd.Timestamp(config.DATA_END) + pd.Timedelta(days=1))
    never = f[f["never_earned"] == 1]
    assert len(never) > 0 and not f.isna().any().any()
    # Ratios over earns / active months: always 0 for never-earners
    assert (never[["partner_earns_per_active_month", "partner_share_of_earned", "active_share"]] == 0).all().all()
    # Shares of BE€ received: 0 when nothing was received. A never-earner can still
    # receive goodwill and spend it, so for them the share is defined (and in 0..1).
    no_be = never[never["earned_be"] == 0]
    assert len(no_be) > 0
    assert (no_be[["redeem_share_of_earned", "convert_share_of_earned"]] == 0).all().all()
    assert never[["redeem_share_of_earned", "convert_share_of_earned"]].stack().between(0, 1).all()


@pytest.mark.warehouse
def test_segmentation_is_deterministic_and_has_four_named_segments(frames):
    f = features.member_features(frames, pd.Timestamp(config.DATA_END) + pd.Timedelta(days=1))
    a, profile = segmentation.segment(f)
    b, _ = segmentation.segment(f)
    assert (a == b).all()
    assert set(profile.index) == {"cash_out_hoarder", "partner_shopper", "product_collector", "sleeper"}


# --- Funnel agrees with the KPI layer --------------------------------------------------

@pytest.mark.warehouse
def test_funnel_matches_kpi_views(frames):
    con = data.connect()
    summary = funnel.activation_summary(frames)
    ever_sql = con.execute("SELECT avg((first_earn_date IS NOT NULL)::INT) FROM kpi_member_first_earn").fetchone()[0]
    members_sql = con.execute("SELECT count(*) FROM dim_customer WHERE is_member").fetchone()[0]
    con.close()
    f = funnel.funnel(frames).set_index("stage")["count"]
    assert summary["ever_earned_share"] == pytest.approx(ever_sql, abs=5e-5)
    assert f["Registered (all)"] == members_sql
    assert f["First earn within 120 days"] < f["First earn by 31 Dec 2025"]


@pytest.mark.warehouse
def test_cohort_retention_leaves_future_cells_empty(frames):
    table = funnel.cohort_retention(frames)
    assert pd.isna(table.loc["2025-12", 1])          # Jan 2026 is not in the data
    assert table.loc["2024-07", 17] >= 0             # Dec 2025 for the first cohort is known
