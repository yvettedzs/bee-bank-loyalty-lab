"""Tests for the accepted-failure rule in validate.py (synthetic data).

Exactly one check may be an accepted failure: the segmentation accuracy on
members who have ever earned (see analysis/README.md). Everything else must pass.
"""
import json

import pytest

from data_gen import validate


def test_only_the_segmentation_check_can_be_accepted():
    assert set(validate.ACCEPTED_FAILURES) == {"segmentation_accuracy_ever_earned"}
    assert validate.ACCEPTED_FAILURES["segmentation_accuracy_ever_earned"] == "ACCEPTED FAILURE: see analysis/README.md"


def test_unknown_accepted_key_is_rejected():
    r = validate.Report()
    with pytest.raises(ValueError):
        r.add("g", "some other check", False, accepted_key="anything_else")


def test_accepted_failure_does_not_fail_the_run_but_other_failures_do():
    r = validate.Report()
    r.add("g", "segmentation", False, accepted_key="segmentation_accuracy_ever_earned")
    assert r.ok and r.checks[0].status.startswith("ACCEPTED FAILURE")
    r.add("g", "another failing check", False)
    assert not r.ok and r.checks[1].status == "FAIL"


def test_a_passing_accepted_check_shows_as_pass():
    r = validate.Report()
    r.add("g", "segmentation", True, accepted_key="segmentation_accuracy_ever_earned")
    assert r.ok and r.checks[0].status == "PASS" and not r.checks[0].accepted


def test_in_the_real_report_exactly_one_check_is_accepted():
    if not (validate.ANALYSIS_RESULTS / "results.json").exists():
        pytest.skip("run `python -m analysis.run_all` first")
    truth = json.loads((validate.ROOT / "data_gen" / "ground_truth.json").read_text(encoding="utf-8"))
    r = validate.Report()
    validate.check_analysis(r, truth, validate.ROOT / "data_gen")
    marked = [c for c in r.checks if c.accepted_key is not None]
    assert len(marked) == 1 and marked[0].group == "Analysis: segmentation"
    assert all(c.passed for c in r.checks if c.accepted_key is None)
