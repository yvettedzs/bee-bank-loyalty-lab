"""Fast tests for the generator on a small population (synthetic data).

Run from the repo root:  python -m pytest data_gen/tests -q
The full-size statistical checks are run with:  python -m data_gen.validate
"""
import numpy as np
import pandas as pd
import pytest

from data_gen import config, generate, validate

N_SMALL = 3000


@pytest.fixture(scope="module")
def small_run(tmp_path_factory):
    raw = tmp_path_factory.mktemp("raw")
    truth = tmp_path_factory.mktemp("truth")
    result = generate.build(N_SMALL)
    generate.write(result, raw, truth)
    return result, raw, truth


def test_same_seed_gives_identical_tables(small_run):
    first, _, _ = small_run
    second = generate.build(N_SMALL)
    assert first["public"].keys() == second["public"].keys()
    for name in first["public"]:
        pd.testing.assert_frame_equal(first["public"][name], second["public"][name], obj=name)


def test_structural_checks_pass(small_run):
    _, raw, truth = small_run
    report = validate.run(raw, truth, structure_only=True)
    failed = [f"{c.group}: {c.name} {c.detail}" for c in report.checks if not c.passed]
    assert not failed, "\n".join(failed)


def test_true_campaign_uplift_is_exactly_3pp(small_run):
    result, _, _ = small_run
    assert result["campaign"]["uplift"].mean() == pytest.approx(config.TRUE_AVG_UPLIFT, abs=1e-12)


def test_offer_never_stops_an_opening(small_run):
    """Potential outcomes are monotone: anyone who opens without the offer also opens with it."""
    c = small_run[0]["campaign"]
    assert not (c["y0"] & ~c["y1"]).any()


def test_holdout_is_exactly_20_percent(small_run):
    c = small_run[0]["campaign"]
    assert (c["group"] == "holdout").sum() == round(config.HOLDOUT_SHARE * len(c))


def test_ground_truth_files_written(small_run):
    _, _, truth = small_run
    assert (truth / "ground_truth.json").exists()
    seg = pd.read_parquet(truth / "ground_truth_segments.parquet")
    assert set(seg["segment"]) == set(config.SEGMENTS)
    assert seg["customer_id"].is_unique


def test_amounts_have_whole_cents(small_run):
    _, raw, _ = small_run
    led = pd.read_parquet(raw / "beeeuro_ledger.parquet")
    cents = led["amount_be"].map(lambda d: d.as_tuple().exponent)
    assert (cents == -2).all()
