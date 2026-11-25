"""Tests for the Power BI export (synthetic data).

The core idea: DAX can't run here, so every measure in powerbi/measures.dax is
re-implemented in pandas using ONLY the exported tables, and checked against
expected_values.csv (which comes from SQL and analysis/). If these pass, the
exports contain everything the DAX needs to reproduce the numbers.

Run from the repo root:  python -m pytest powerbi/tests -q
"""
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from analysis import config as acfg
from analysis import data
from powerbi import export

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def built():
    if not acfg.DB_PATH.exists() or not (acfg.MEMBER_OUTPUT_DIR / "uplift_scores.parquet").exists():
        pytest.skip("run `python -m sql.build` and `python -m analysis.run_all` first")
    con = data.connect()
    tables = export.build_tables(con)
    expected = export.expected_values(con, tables)
    yield con, tables, expected
    con.close()


OUTSIDE = "outside analysis window: must be BLANK"


def exp(expected, measure, period=None, scenario=None):
    e = expected[expected["measure"] == measure]
    if scenario != OUTSIDE:
        e = e[e["scenario"] != OUTSIDE]       # Jan 2026 rows are checked separately
    if period is not None:
        e = e[e["period"] == period]
    if scenario is not None:
        e = e[e["scenario"] == scenario]
    return e.set_index("period")["value"] if scenario is None and period is None else e["value"].iloc[0]


# --- Structure -------------------------------------------------------------------------

@pytest.mark.parametrize("table,sql", [
    ("fct_beeeuro_ledger", "fct_beeeuro_ledger"), ("fct_partner_transaction", "fct_partner_transaction"),
    ("fct_product_opening", "fct_product_opening"), ("fct_member_month", "fct_member_month"),
    ("fct_campaign_assignment", "fct_campaign_assignment"), ("dim_customer", "dim_customer"),
    ("dim_date", "dim_date"),
])
def test_row_counts_match_the_warehouse(built, table, sql):
    con, t, _ = built
    assert len(t[table]) == con.execute(f"SELECT count(*) FROM {sql}").fetchone()[0]


def test_dim_month_has_the_18_analysis_months_plus_january_2026(built):
    con, t, e = built
    m = t["dim_month"]
    inside = m[m["in_analysis_window"]]
    assert len(inside) == con.execute("SELECT count(*) FROM dim_month").fetchone()[0] == 18
    late = m[~m["in_analysis_window"]]
    assert list(late["year_month"]) == ["2026-01"]
    # every incomplete-window flag is false for it, and it's clearly labelled
    assert not late[[c for c in m.columns if c.endswith("_complete")]].any(axis=None)
    assert "late credits only" in late["mae_status"].iloc[0]
    # every dim_date row now has a month
    assert set(t["dim_date"]["year_month"]) <= set(m["year_month"])
    # the only data in Jan 2026 is late credits: no actions, purchases or member-months
    led = t["fct_beeeuro_ledger"]
    assert (led["action_month"] == "2026-01").sum() == 0 and (led["credited_month"] == "2026-01").sum() > 0
    assert (t["fct_member_month"]["year_month"] == "2026-01").sum() == 0
    # expected values say month-based measures must be BLANK for it
    blanks = e[e["scenario"] == OUTSIDE]
    assert set(blanks["period"]) == {"2026-01"} and blanks["value"].isna().all()
    assert {"MAE", "Liability closing", "Roll-forward earns"} <= set(blanks["measure"])


def test_month_based_dax_measures_ignore_months_outside_the_window():
    dax = (ROOT / "powerbi" / "measures.dax").read_text(encoding="utf-8")
    blocks = dict(re.findall(r"^([A-Za-z][^=\n/]*?) =\s*\n?(.*?)(?=^\S[^\n]* =\s*$|^\S[^\n]* =\s|\Z)", dax, flags=re.M | re.S))
    month_based = ["MAE", "MAE restated", "Registered members", "MAE rate", "Gross issued BE€", "Reversals BE€",
                   "Net issued BE€", "Unrecovered refunds BE€", "Redeemed BE€", "Converted BE€",
                   "Liability closing BE€", "Liability opening BE€", "RF earns BE€", "RF goodwill BE€",
                   "RF redemptions BE€", "RF reversals BE€", "RF conversions BE€", "RF check (must be 0)", "Repeat-earn rate"]
    for name in month_based:
        assert "[In analysis window]" in blocks[name], name
    for name in ["RF earns BE€", "RF goodwill BE€", "RF redemptions BE€", "RF reversals BE€", "RF conversions BE€"]:
        assert "DATE ( 2025, 12, 31 )" in blocks[name], name          # credit-date lines stop at the data end
    assert "[Data end]" in blocks["Liability closing BE€"]


@pytest.mark.parametrize("table,key", [
    ("dim_date", "date_key"), ("dim_month", "year_month"), ("dim_customer", "customer_id"),
    ("dim_partner", "partner_id"), ("dim_product", "product_code"), ("fct_beeeuro_ledger", "ledger_id"),
    ("fct_partner_transaction", "txn_id"), ("fct_campaign_assignment", "member_id"),
])
def test_keys_unique(built, table, key):
    assert built[1][table][key].is_unique


def test_relationships_resolve(built):
    t = built[1]
    dates, months, cust = set(t["dim_date"]["date_key"]), set(t["dim_month"]["year_month"]), set(t["dim_customer"]["customer_id"])
    led = t["fct_beeeuro_ledger"]
    assert set(led["action_date_key"]) <= dates and set(led["credited_date_key"]) <= dates
    assert set(led["member_id"]) <= cust
    assert set(t["fct_member_month"]["year_month"]) <= months
    assert set(t["fct_partner_transaction"]["txn_date_key"]) <= dates
    assert set(t["fct_partner_transaction"]["partner_id"]) <= set(t["dim_partner"]["partner_id"])
    in_window = set(t["dim_month"].loc[t["dim_month"]["in_analysis_window"], "year_month"])
    assert set(t["kpi_liability_rollforward"]["year_month"]) == in_window


def test_no_ground_truth_in_the_export(built):
    t = built[1]
    for name, df in t.items():
        assert not any("ground_truth" in str(c) for c in df.columns), name
    seg_cols = [c for c in t["dim_customer"].columns if "segment" in c]
    assert seg_cols == ["segment_descriptive", "segment_precampaign"]
    assert "ground_truth" not in Path(export.__file__).read_text(encoding="utf-8").replace("never reads the ground truth", "")


def test_modelled_and_assumption_columns_are_labelled(built):
    labels = built[1]["column_labels"].set_index(["table", "column"])["label"]
    assert "descriptive only, not for targeting individuals" in labels[("dim_customer", "segment_descriptive")]
    assert "modelled" in labels[("dim_customer", "segment_precampaign")]
    for col in ["uplift_score_logistic", "uplift_score_gradient_boosting", "uplift_decile_primary",
                "is_top_20pct_logistic", "is_top_20pct_gradient_boosting"]:
        assert labels[("fct_campaign_assignment", col)].startswith("modelled")
    assert "assumption" in labels[("fct_partner_transaction", "interchange_eur")]


def test_descriptive_label_quotes_the_validated_accuracy():
    gaps = (acfg.RESULTS_DIR / "truth_gaps.md").read_text(encoding="utf-8")
    tested = re.search(r"\| full window, ever earned \(tested\) \| [\d,]+ \| ([\d.]+)% \|", gaps).group(1)
    assert f"{tested}%" in export.LABEL_DESCRIPTIVE


def test_correlational_rows_point_to_the_holdout(built):
    t = built[1]
    for name in ["profit_by_earn_type", "profit_product_rewards", "profit_partner_cashback", "profit_by_segment"]:
        for ev in t[name]["evidence"]:
            if ev.startswith("correlational"):
                assert "5%" in ev and "docs/future_data_needs.md" in ev, name


def test_synthetic_label_present(built):
    assert built[1]["about_this_dataset"]["label"].iloc[0] == "SYNTHETIC DATA"


def test_top_20pct_flags(built):
    c = built[1]["fct_campaign_assignment"]
    for model in acfg.UPLIFT_MODELS:
        assert c[f"is_top_20pct_{model}"].sum() == round(acfg.TOP_SHARE * len(c))
    assert set(c["uplift_decile_primary"]) == set(range(1, 11))


# --- DAX logic re-implemented on the exported tables --------------------------------------

def test_mae_registered_and_rate(built):
    _, t, e = built
    led, mm = t["fct_beeeuro_ledger"], t["fct_member_month"]
    mae = led[led["is_qualifying_published"]].groupby("action_month")["member_id"].nunique()
    mae_r = led[led["is_qualifying_restated"]].groupby("action_month")["member_id"].nunique()
    reg = mm[mm["registered_at_month_end"]].groupby("year_month").size()
    pd.testing.assert_series_equal(mae.astype(float), exp(e, "MAE").astype(float), check_names=False)
    pd.testing.assert_series_equal(mae_r.astype(float), exp(e, "MAE restated").astype(float), check_names=False)
    pd.testing.assert_series_equal(reg.astype(float), exp(e, "Registered members").astype(float), check_names=False)
    assert np.allclose((mae / reg).round(4), exp(e, "MAE rate"))


def test_cost_lines(built):
    _, t, e = built
    led = t["fct_beeeuro_ledger"]
    by = led.groupby("action_month")
    gross = led[led["entry_type"].isin(["earn_partner", "earn_product", "earn_campaign", "goodwill"])].groupby("action_month")["amount_be"].sum()
    rev = -led[led["entry_type"] == "reversal"].groupby("action_month")["amount_be"].sum()
    unrec = led[led["is_unrecovered_void"]].groupby("action_month")["amount_be"].sum().reindex(gross.index, fill_value=0)
    mae = led[led["is_qualifying_published"]].groupby("action_month")["member_id"].nunique()
    assert np.allclose(gross, exp(e, "Gross issued BE€"), atol=0.005)
    assert np.allclose(rev.reindex(gross.index, fill_value=0), exp(e, "Reversals BE€"), atol=0.005)
    assert np.allclose(gross - rev.reindex(gross.index, fill_value=0), exp(e, "Net issued BE€"), atol=0.005)
    assert np.allclose(unrec, exp(e, "Unrecovered refunds BE€"), atol=0.005)
    assert np.allclose(((gross - rev.reindex(gross.index, fill_value=0)) / mae).round(2), exp(e, "Cost per MAE"), atol=0.005)
    del by


def test_liability_and_rollforward_by_credit_date(built):
    _, t, e = built
    led = t["fct_beeeuro_ledger"]
    months = t["dim_month"][t["dim_month"]["in_analysis_window"]]     # [In analysis window]
    end_keys = months.set_index("year_month")["month_end_date_key"]
    closing = end_keys.map(lambda k: led.loc[led["credited_date_key"] <= k, "amount_be"].sum())
    assert np.allclose(closing, exp(e, "Liability closing"), atol=0.005)
    rf = led.groupby(["credited_month", "entry_type"])["amount_be"].sum().unstack(fill_value=0).reindex(months["year_month"], fill_value=0)
    earns = rf[["earn_partner", "earn_product", "earn_campaign"]].sum(axis=1)
    assert np.allclose(earns, exp(e, "Roll-forward earns"), atol=0.005)
    assert np.allclose(-rf["year_end_conversion"], exp(e, "Roll-forward conversions"), atol=0.005)
    opening = closing.shift(1, fill_value=0.0)
    check = opening + earns + rf["goodwill"] + rf["redeem"] + rf["reversal"] + rf["year_end_conversion"] - closing
    assert np.allclose(check, 0, atol=0.005)     # RF check (must be 0)


def test_redemption_rate_by_year(built):
    _, t, e = built
    led = t["fct_beeeuro_ledger"]
    year = pd.to_datetime(led["action_ts"]).dt.year
    red = -led[led["entry_type"] == "redeem"].groupby(year)["amount_be"].sum()
    conv = -led[led["entry_type"] == "year_end_conversion"].groupby(year)["amount_be"].sum()
    rate = (red / (red + conv)).round(4)
    exp_rate = exp(e, "In-app redemption rate")
    assert np.allclose(rate.to_numpy(), exp_rate.to_numpy())


def test_cohort_kpis_respect_blanks_and_windows(built):
    _, t, e = built
    c = t["dim_customer"]
    m = c[c["is_member"]]
    flags = t["dim_month"].set_index("year_month")
    size = m.groupby("registration_month").size()
    # NOT ISBLANK(days) && days <= 120: NaN must not count (the DAX BLANK trap)
    within = m[m["days_to_first_earn"].notna() & (m["days_to_first_earn"] <= 120)].groupby("registration_month").size()
    rate = (within / size).round(4)
    rate = rate[flags.loc[rate.index, "activation_window_complete"].to_numpy()]
    assert np.allclose(rate, exp(e, "Activation rate (120 days)").loc[rate.index])
    earners = c[c["first_earn_date"].notna()]
    n = earners.groupby("first_earn_month").size()
    r90 = earners[earners["days_first_earn_to_redeem"].notna() & (earners["days_first_earn_to_redeem"] <= 90)].groupby("first_earn_month").size()
    e2r = (r90 / n).round(4)
    e2r = e2r[flags.loc[e2r.index, "earn_to_redeem_window_complete"].to_numpy()]
    assert np.allclose(e2r, exp(e, "Earn to redeem (90 days)").loc[e2r.index])


def test_repeat_earn(built):
    _, t, e = built
    mm = t["fct_member_month"]
    a = mm[mm["is_active_published"]].groupby("year_month").size()
    b = mm[mm["is_active_published"] & mm["is_active_next_month_published"]].groupby("year_month").size()
    rate = (b / a).round(4)
    complete = t["dim_month"].set_index("year_month")["repeat_earn_window_complete"]
    rate = rate[complete.loc[rate.index].to_numpy()]
    assert np.allclose(rate, exp(e, "Repeat-earn rate").loc[rate.index])


def _campaign(c: pd.DataFrame, value: float) -> dict:
    t, h = c[c["treated"] == 1], c[c["treated"] == 0]
    rt, rh = t["opened_savings_in_window"].mean(), h["opened_savings_in_window"].mean()
    incr = len(t) * (rt - rh)
    net = t["net_paid_be"].sum()
    return {"share": (rt - rh) / rt, "uplift_pp": (rt - rh) * 100, "return": value * incr / net,
            "profit": value * incr - net, "break_even": net / incr}


def test_campaign_measures_and_what_if_value(built):
    _, t, e = built
    c = t["fct_campaign_assignment"]
    all_ = _campaign(c, 100)
    assert all_["share"] == pytest.approx(exp(e, "Campaign incremental share", "campaign"), abs=1e-4)
    assert all_["uplift_pp"] == pytest.approx(exp(e, "Campaign uplift pp", "campaign"), abs=1e-2)
    scen = {"all_targeted": c}
    for model in acfg.UPLIFT_MODELS:
        scen[f"top_20pct_{model}"] = c[c[f"is_top_20pct_{model}"]]
    for name, sub in scen.items():
        for value in [50, 100, 150, 200]:
            label = f"{name}, value {value} EUR"
            assert _campaign(sub, value)["return"] == pytest.approx(
                exp(e, "Campaign return per BE€", "campaign", label), abs=1e-3), label
        assert _campaign(sub, 100)["profit"] == pytest.approx(
            exp(e, "Campaign incremental profit EUR", "campaign", f"{name}, value 100 EUR"), abs=0.05)
        assert _campaign(sub, 100)["break_even"] == pytest.approx(
            exp(e, "Campaign break-even value EUR", "campaign", name), abs=0.01)


def test_partner_cashback_with_what_if_share(built):
    _, t, e = built
    inter = t["fct_partner_transaction"]["interchange_eur"].sum()
    led = t["fct_beeeuro_ledger"]
    cashback = led.loc[led["earn_category"] == "earn_partner", "amount_be"].sum()
    for share in [0.0, 0.5, 1.0]:
        bank = cashback * (1 - share)
        ret = inter / bank if bank > 0 else None
        expected_ret = exp(e, "Partner cashback return per BE€ (upper bound)", "all", f"partner-funded share {share:.0%}")
        if ret is None:
            assert pd.isna(expected_ret)
        else:
            assert ret == pytest.approx(expected_ret, abs=1e-4)
        assert inter - bank == pytest.approx(
            exp(e, "Partner cashback incremental profit EUR (upper bound)", "all", f"partner-funded share {share:.0%}"), abs=0.05)


def test_dax_file_defines_every_measure_the_readme_lists():
    dax = (ROOT / "powerbi" / "measures.dax").read_text(encoding="utf-8")
    defined = set(re.findall(r"^([A-Za-z][^=\n/]*?) =", dax, flags=re.M))
    readme = (ROOT / "powerbi" / "README.md").read_text(encoding="utf-8")
    section = readme.split("## 5. Measures")[1].split("## 6.")[0]
    measure_list = section.split("The measures follow `docs/kpi_dictionary.md`:")[1]   # the bullet list of measures
    listed = set(re.findall(r"`([^`]+)`", measure_list)) - {"RF …"}
    missing = {m for m in listed if m not in defined}
    assert not missing, missing


def test_expected_values_file_is_current(built):
    on_disk = pd.read_csv(export.EXPECTED)
    fresh = built[2]
    assert len(on_disk) == len(fresh)
    assert np.allclose(on_disk["value"].fillna(-1), fresh["value"].fillna(-1), atol=1e-4)
