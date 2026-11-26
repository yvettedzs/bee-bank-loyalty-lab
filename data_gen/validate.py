"""Check the generated data: row counts, value ranges, business rules and planted effects.

Usage (from the repo root):
    python -m data_gen.validate                  # full checks on data/raw
    python -m data_gen.validate --structure-only # skip statistical checks (small test runs)
    python -m data_gen.validate --sql            # check the DuckDB warehouse (run sql.build first)
    python -m data_gen.validate --analysis       # check the Phase 3 results (run analysis.run_all first)

This is the ONLY code allowed to read ground_truth.json and ground_truth_segments.parquet.
Exits with code 1 if any check fails.
"""
import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from data_gen import config

ROOT = Path(__file__).resolve().parent.parent
TABLES = ["customers", "current_accounts", "programme_registrations", "products", "product_offers",
          "product_holdings", "partners", "partner_transactions", "beeeuro_ledger", "campaigns",
          "campaign_assignment", "app_sessions"]
AMOUNT_COLS = {"beeeuro_ledger": "amount_be", "partner_transactions": "amount_eur"}
EARN_TYPES = ["earn_partner", "earn_product", "earn_campaign"]
KNOWN_ENTRIES_AFTER_OPT_OUT = 13   # control failure documented in docs/data_quality.md


# Failures that were reviewed and accepted by the project owner. A failing check
# with one of these keys is shown as "ACCEPTED FAILURE" and doesn't fail the run.
# Only this one check may ever be accepted; any other key raises an error.
ACCEPTED_FAILURES = {
    "segmentation_accuracy_ever_earned": "ACCEPTED FAILURE: see analysis/README.md",
}


@dataclass
class Check:
    group: str
    name: str
    passed: bool
    detail: str = ""
    accepted_key: str | None = None

    @property
    def accepted(self) -> bool:
        return not self.passed and self.accepted_key in ACCEPTED_FAILURES

    @property
    def status(self) -> str:
        if self.passed:
            return "PASS"
        return ACCEPTED_FAILURES[self.accepted_key] if self.accepted else "FAIL"


class Report:
    def __init__(self):
        self.checks: list[Check] = []

    def add(self, group, name, passed, detail="", accepted_key=None):
        if accepted_key is not None and accepted_key not in ACCEPTED_FAILURES:
            raise ValueError(f"{accepted_key!r} is not an accepted failure")
        self.checks.append(Check(group, name, bool(passed), detail, accepted_key))

    @property
    def ok(self) -> bool:
        return all(c.passed or c.accepted for c in self.checks)

    def print(self):
        group = None
        for c in self.checks:
            if c.group != group:
                group = c.group
                print(f"\n== {group} ==")
            print(f"  [{c.status}] {c.name}" + (f"  ({c.detail})" if c.detail else ""))
        n_pass = sum(c.passed for c in self.checks)
        n_acc = sum(c.accepted for c in self.checks)
        print(f"\n{n_pass}/{len(self.checks)} checks passed" + (f", {n_acc} accepted failure(s)." if n_acc else "."))


# --- Loading -------------------------------------------------------------------------

def load(raw: Path) -> dict[str, pd.DataFrame]:
    """Load every table with DuckDB. Amounts become integer cents (exact)."""
    con = duckdb.connect()
    data = {}
    for t in TABLES:
        path = (raw / f"{t}.parquet").as_posix()
        if t in AMOUNT_COLS:
            col = AMOUNT_COLS[t]
            q = f"SELECT * EXCLUDE ({col}), CAST({col} * 100 AS BIGINT) AS cents FROM read_parquet('{path}')"
        else:
            q = f"SELECT * FROM read_parquet('{path}')"
        data[t] = con.sql(q).df()
    return data


def dedupe_ledger(ledger: pd.DataFrame) -> pd.DataFrame:
    """Drop re-sent earns: same content, different ledger_id (keep the first id)."""
    key = ["member_id", "entry_type", "source_id", "action_ts", "cents"]
    is_earn = ledger["entry_type"].isin(EARN_TYPES)
    earns = ledger[is_earn].sort_values("ledger_id").drop_duplicates(key)
    return pd.concat([earns, ledger[~is_earn]]).sort_values(["credited_ts", "ledger_id"]).reset_index(drop=True)


def earns_with_voids(ledger: pd.DataFrame, tx: pd.DataFrame, holdings: pd.DataFrame) -> pd.DataFrame:
    """Earn rows with their void time: the earlier of the reversal of the ledger
    entry and the refund (purchase) or cancellation (product) behind it."""
    earns = ledger[ledger["entry_type"].isin(EARN_TYPES)]
    rev = ledger.loc[ledger["entry_type"] == "reversal", ["reverses_ledger_id", "action_ts"]]
    rev = rev.rename(columns={"reverses_ledger_id": "ledger_id", "action_ts": "reversed_ts"})
    earns = earns.merge(rev, on="ledger_id", how="left")
    refund = tx.drop_duplicates("txn_id").set_index("txn_id")["refund_ts"]
    cancel = holdings.set_index("holding_id")["closed_at"]
    is_partner = earns["entry_type"] == "earn_partner"
    earns["underlying_void_ts"] = earns["source_id"].map(refund).where(is_partner, earns["source_id"].map(cancel))
    earns["void_ts"] = earns[["reversed_ts", "underlying_void_ts"]].min(axis=1)
    return earns


def qualifying_earns(ledger: pd.DataFrame, tx: pd.DataFrame, holdings: pd.DataFrame,
                     registrations: pd.DataFrame) -> pd.DataFrame:
    """MAE earns: product/partner/campaign earns made while the member was registered
    and not opted out (on the action date), and not voided (reversed, refunded or
    cancelled) within 30 days of the action date."""
    earns = earns_with_voids(ledger, tx, holdings)
    days = (earns["void_ts"].dt.normalize() - earns["action_ts"].dt.normalize()).dt.days
    reg = registrations.set_index("customer_id")
    action = earns["action_ts"].dt.normalize()
    registered = earns["member_id"].map(reg["registered_at"]).dt.normalize() <= action
    opted_out = earns["member_id"].map(reg["opted_out_at"]).dt.normalize()
    member = registered & (opted_out.isna() | (action < opted_out))
    return earns[~(earns["void_ts"].notna() & (days <= 30)) & member]


# --- Checks ----------------------------------------------------------------------------

def check_files(r: Report, raw: Path, truth_dir: Path):
    g = "Files and synthetic labels"
    for t in TABLES + ["ground_truth_segments"]:
        path = (truth_dir if t == "ground_truth_segments" else raw) / f"{t}.parquet"
        meta = pq.read_schema(path).metadata or {}
        r.add(g, f"{t} tagged synthetic_data=true", meta.get(b"synthetic_data") == b"true")
    r.add(g, "data/raw/README.md labels the data as synthetic",
          "SYNTHETIC" in (raw / "README.md").read_text(encoding="utf-8"))
    for t, col in AMOUNT_COLS.items():
        typ = pq.read_schema(raw / f"{t}.parquet").field(col).type
        r.add(g, f"{t}.{col} stored as decimal(12,2)", str(typ) == "decimal128(12, 2)", str(typ))


def check_row_counts(r: Report, d: dict):
    g = "Row counts (full run)"
    for t, (lo, hi) in config.EXPECTED_ROWS.items():
        n = len(d[t])
        r.add(g, f"{t}: {n:,}", lo <= n <= hi, f"expected {lo:,}-{hi:,}")


def check_keys(r: Report, d: dict, truth: dict):
    g = "Keys and referential integrity"
    for t, k in [("customers", "customer_id"), ("current_accounts", "account_id"),
                 ("programme_registrations", "customer_id"), ("product_holdings", "holding_id"),
                 ("partners", "partner_id"), ("app_sessions", "session_id"), ("beeeuro_ledger", "ledger_id"),
                 ("campaign_assignment", "customer_id")]:
        r.add(g, f"{t}.{k} unique", d[t][k].is_unique)

    tx = d["partner_transactions"]
    n_dup_tx = int(tx.duplicated().sum())
    r.add(g, "partner_transactions: exact duplicate rows match ground truth", n_dup_tx == truth["data_quality"]["partner_txn_duplicate_rows"],
          f"{n_dup_tx:,} duplicates")
    r.add(g, "partner_transactions: txn_id unique after removing exact duplicates", tx.drop_duplicates()["txn_id"].is_unique)

    led = d["beeeuro_ledger"]
    n_dup_led = len(led) - len(dedupe_ledger(led))
    r.add(g, "beeeuro_ledger: re-sent earns match ground truth", n_dup_led == truth["data_quality"]["ledger_duplicate_rows"],
          f"{n_dup_led:,} duplicates")

    cust = set(d["customers"]["customer_id"])
    members = set(d["programme_registrations"]["customer_id"])
    fks = [
        ("current_accounts.main_holder_id", set(d["current_accounts"]["main_holder_id"]), cust),
        ("programme_registrations.customer_id", members, cust),
        ("beeeuro_ledger.member_id", set(led["member_id"]), members),
        ("partner_transactions.partner_id", set(tx["partner_id"]), set(d["partners"]["partner_id"])),
        ("partner_transactions.account_id", set(tx["account_id"]), set(d["current_accounts"]["account_id"])),
        ("product_holdings.product_code", set(d["product_holdings"]["product_code"]), set(d["products"]["product_code"])),
        ("campaign_assignment.customer_id", set(d["campaign_assignment"]["customer_id"]), members),
        ("beeeuro_ledger.reverses_ledger_id", set(led["reverses_ledger_id"].dropna()), set(led["ledger_id"])),
        ("app_sessions.customer_id", set(d["app_sessions"]["customer_id"]), cust),
    ]
    for name, child, parent in fks:
        missing = len(child - parent)
        r.add(g, f"{name} -> parent exists", missing == 0, f"{missing} missing" if missing else "")


def check_ranges(r: Report, d: dict):
    g = "Value ranges"
    start = pd.Timestamp(config.START)
    end = pd.Timestamp(config.END) + pd.Timedelta(days=1)
    led = d["beeeuro_ledger"]
    tx = d["partner_transactions"]

    r.add(g, "ledger action_ts inside the 18-month window", led["action_ts"].between(start, end, inclusive="left").all())
    r.add(g, "partner txn_ts inside the window", tx["txn_ts"].between(start, end, inclusive="left").all())
    r.add(g, "partner amounts > 0", (tx["cents"] > 0).all())
    rate = d["partners"]["cashback_rate"]
    r.add(g, "partner cashback rates between 1% and 15%", rate.between(0.01, 0.15).all())

    sign_ok = (
        (led.loc[led["entry_type"].isin(EARN_TYPES + ["goodwill"]), "cents"] > 0).all()
        and (led.loc[led["entry_type"].isin(["redeem", "year_end_conversion", "reversal"]), "cents"] < 0).all()
    )
    r.add(g, "ledger signs: earns/goodwill > 0; redeem/conversion/reversal < 0", sign_ok)

    lag_h = (led["credited_ts"] - led["action_ts"]).dt.total_seconds() / 3600
    delayed = led["entry_type"].isin(EARN_TYPES + ["reversal", "goodwill"])
    r.add(g, "credit lag of earns/reversals between 0 and 48h",
          lag_h[delayed].between(0, config.MAX_CREDIT_LAG_HOURS).all(), f"max {lag_h[delayed].max():.2f}h")
    r.add(g, "redemptions and conversions are instant", (lag_h[~delayed] == 0).all())

    # Partner cashback = spend x rate, rounded to cents
    p = led[led["entry_type"] == "earn_partner"].merge(
        tx.drop_duplicates()[["txn_id", "partner_id", "cents"]].rename(columns={"txn_id": "source_id", "cents": "spend"}),
        on="source_id").merge(d["partners"][["partner_id", "cashback_rate"]], on="partner_id")
    expected = np.floor(p["spend"] * p["cashback_rate"] + 0.5).astype(int)
    r.add(g, "partner earn = spend x cashback rate (to the cent)", (expected == p["cents"]).all())

    # Members: adults at registration, main holders only
    reg = d["programme_registrations"].merge(d["customers"], on="customer_id")
    age = (reg["registered_at"] - pd.to_datetime(reg["birth_date"])).dt.days / 365.25
    r.add(g, "all members aged 18+ at registration", (age >= 18).all(), f"youngest {age.min():.2f}")
    second = set(d["current_accounts"]["second_holder_id"].dropna())
    r.add(g, "joint-account second holders never registered", not (second & set(reg["customer_id"])))


def check_rules(r: Report, d: dict):
    g = "Business rules"
    led = dedupe_ledger(d["beeeuro_ledger"])

    # Running balance per member, credits before debits at equal timestamps
    led = led.assign(order=(led["cents"] < 0).astype(int)).sort_values(["member_id", "credited_ts", "order", "ledger_id"])
    led["balance"] = led.groupby("member_id")["cents"].cumsum()
    r.add(g, "balances never go negative", (led["balance"] >= 0).all(), f"min {led['balance'].min() / 100:.2f}")

    conv = led[led["entry_type"] == "year_end_conversion"]
    r.add(g, "year-end conversion takes the whole balance (balance after = 0)", (conv["balance"] == 0).all(),
          f"{len(conv):,} conversions")
    dates = conv["action_ts"].dt.strftime("%m-%d")
    r.add(g, "conversions only on 31 December", (dates == "12-31").all())

    # Product rewards: new product, opened during the offer, by a registered member
    h = d["product_holdings"]
    pe = led[led["entry_type"].isin(["earn_product", "earn_campaign"])].merge(
        h.rename(columns={"holding_id": "source_id"}), on="source_id").merge(d["product_offers"], on=["offer_id", "product_code"])
    opened = pe["opened_at"].dt.normalize()
    in_offer = (opened >= pd.to_datetime(pe["start_date"])) & (opened <= pd.to_datetime(pe["end_date"]))
    r.add(g, "product earns only inside the offer period", in_offer.all(), f"{len(pe):,} product/campaign earns")
    earlier = h.merge(pe[["customer_id", "product_code", "opened_at"]], on=["customer_id", "product_code"], suffixes=("", "_earn"))
    r.add(g, "product earns only for products not held before", not (earlier["opened_at"] < earlier["opened_at_earn"]).any())
    reg = pe.merge(d["programme_registrations"], left_on="member_id", right_on="customer_id", suffixes=("", "_r"))
    r.add(g, "product earns only after registration", (reg["registered_at"] <= reg["opened_at"]).all())
    camp = led[led["entry_type"] == "earn_campaign"].merge(d["campaign_assignment"], left_on="member_id", right_on="customer_id")
    r.add(g, "campaign payouts only to the treatment group", (camp["group"] == "treatment").all() and len(camp) > 0,
          f"{len(camp):,} payouts of {config.CAMPAIGN_REWARD} BE€")

    # Redemptions happen in the app: a 'redeem' session just before each one
    s = d["app_sessions"]
    rs = s[s["action"] == "redeem"]
    red = led[led["entry_type"] == "redeem"]
    r.add(g, "every redemption has an in-app 'redeem' session", len(rs) == len(red), f"{len(red):,} redemptions")

    # Joint accounts: second holders' purchases credit the main holder
    tx = d["partner_transactions"].drop_duplicates()
    acc = d["current_accounts"]
    j = tx.merge(acc, on="account_id")
    j = j[j["customer_id"] == j["second_holder_id"]]
    credited = led[led["entry_type"] == "earn_partner"].merge(j[["txn_id", "main_holder_id"]], left_on="source_id", right_on="txn_id")
    r.add(g, "joint accounts: second holder's earns go to the main holder",
          len(credited) > 0 and (credited["member_id"] == credited["main_holder_id"]).all(), f"{len(credited):,} earns")


def check_effects(r: Report, d: dict, truth: dict, segments: pd.DataFrame):
    g = "Planted effects and calibration"
    led = dedupe_ledger(d["beeeuro_ledger"])
    reg = d["programme_registrations"]

    # Funnel: recomputed from raw data
    q = qualifying_earns(led, d["partner_transactions"], d["product_holdings"], reg)
    first = q.groupby("member_id")["action_ts"].min().rename("first_earn")
    m = reg.merge(first, left_on="customer_id", right_index=True, how="left")
    days = (m["first_earn"].dt.normalize() - m["registered_at"].dt.normalize()).dt.days
    mature = (pd.Timestamp(config.END) - m["registered_at"].dt.normalize()).dt.days >= 120
    w120 = float((days[mature] <= 120).mean())
    ever = float(m["first_earn"].notna().mean())
    r.add(g, f"earn within 120 days of registration: {w120:.1%}", abs(w120 - config.TARGET_EARN_WITHIN_120D) <= 0.015,
          f"target {config.TARGET_EARN_WITHIN_120D:.0%} +/-1.5pp")
    r.add(g, f"ever earned by end of window: {ever:.1%}", abs(ever - config.TARGET_EVER_EARN) <= 0.02,
          f"target {config.TARGET_EVER_EARN:.0%} +/-2pp")
    r.add(g, "funnel matches ground truth", abs(w120 - truth["funnel"]["earn_within_120d_share"]) < 0.001
          and abs(ever - truth["funnel"]["ever_earn_share"]) < 0.001)

    # Consistency: sleeper share ~ never-earn share
    sleeper = float((segments["segment"] == "sleeper").mean())
    gap = (sleeper - (1 - ever)) * 100
    r.add(g, f"sleeper share {sleeper:.1%} ~ never-earn share {1 - ever:.1%}", abs(gap) <= 3, f"gap {gap:+.1f}pp, limit 3pp")

    # Segments: shares
    shares = segments["segment"].value_counts(normalize=True)
    for s, target in config.SEGMENT_SHARES.items():
        r.add(g, f"segment {s}: {shares.get(s, 0):.1%}", abs(shares.get(s, 0) - target) <= 0.015, f"target {target:.0%}")

    # Segments: behaviour profiles differ in the planted direction
    seg = segments.set_index("customer_id")["segment"]
    led_s = led.assign(segment=led["member_id"].map(seg))
    n_members = segments["segment"].value_counts()
    per_member = lambda mask: led_s[mask].groupby("segment").size() / n_members
    partner_rate = per_member(led_s["entry_type"] == "earn_partner")
    product_rate = per_member(led_s["entry_type"].isin(["earn_product", "earn_campaign"]))
    earned = led_s[led_s["entry_type"].isin(EARN_TYPES + ["goodwill"])].groupby("segment")["cents"].sum()
    converted = -led_s[led_s["entry_type"] == "year_end_conversion"].groupby("segment")["cents"].sum()
    redeemed = -led_s[led_s["entry_type"] == "redeem"].groupby("segment")["cents"].sum()
    never = 1 - m.assign(segment=m["customer_id"].map(seg)).groupby("segment")["first_earn"].apply(lambda x: x.notna().mean())
    r.add(g, "partner shoppers make the most partner earns per member", partner_rate.idxmax() == "partner_shopper",
          ", ".join(f"{k} {v:.1f}" for k, v in partner_rate.items()))
    r.add(g, "product collectors earn most from products per member", product_rate.idxmax() == "product_collector")
    r.add(g, "cash-out hoarders convert the largest share of earned BE€", (converted / earned).idxmax() == "cash_out_hoarder",
          ", ".join(f"{k} {v:.0%}" for k, v in (converted / earned).items()))
    r.add(g, "partner shoppers redeem the largest share in the app", (redeemed / earned).idxmax() == "partner_shopper",
          ", ".join(f"{k} {v:.0%}" for k, v in (redeemed / earned).items()))
    r.add(g, "sleepers have the highest never-earn share", never.idxmax() == "sleeper")

    # Campaign: randomised 80/20, observed uplift close to +3pp
    ca = d["campaign_assignment"]
    holdout = float((ca["group"] == "holdout").mean())
    r.add(g, f"campaign holdout share {holdout:.1%}", abs(holdout - config.HOLDOUT_SHARE) <= 0.005)
    h = d["product_holdings"]
    start, end = pd.Timestamp(config.CAMPAIGN_START), pd.Timestamp(config.CAMPAIGN_END) + pd.Timedelta(days=1)
    sav = h[(h["product_code"] == "SAVINGS") & (h["opened_at"] >= start) & (h["opened_at"] < end)]
    ca = ca.assign(opened=ca["customer_id"].isin(set(sav["customer_id"])))
    rates = ca.groupby("group")["opened"].mean()
    diff = (rates["treatment"] - rates["holdout"]) * 100
    c = truth["campaign"]["overall"]
    r.add(g, f"campaign: observed uplift {diff:.2f}pp vs true {config.TRUE_AVG_UPLIFT * 100:.0f}pp",
          abs(diff - config.TRUE_AVG_UPLIFT * 100) <= c["expected_ci95_half_width_pp"],
          f"within the expected 95% CI half-width {c['expected_ci95_half_width_pp']:.2f}pp")
    r.add(g, "campaign observed rates match ground truth", abs(diff - c["observed_diff_pp"]) < 0.01)
    widths = {s: v["expected_ci95_width_pp"] for s, v in truth["campaign"]["by_segment"].items()}
    r.add(g, "ground truth has a CI width for every segment", set(widths) == set(config.SEGMENTS) and all(w > 0 for w in widths.values()),
          ", ".join(f"{k} {v:.1f}pp" for k, v in widths.items()))

    # Partner cashback calibration
    tx = d["partner_transactions"].drop_duplicates()
    avg = led.loc[led["entry_type"] == "earn_partner", "cents"].sum() / tx["cents"].sum()
    r.add(g, f"average partner cashback {avg:.2%}", abs(avg - config.TARGET_AVG_CASHBACK) <= 0.005, "target ~6% +/-0.5pp")

    # Planted data-quality issues are present
    dq = truth["data_quality"]
    earns = led[led["entry_type"].isin(EARN_TYPES)]
    late = int((earns["action_ts"].dt.to_period("M") != earns["credited_ts"].dt.to_period("M")).sum())
    r.add(g, f"late credits crossing month end: {late:,}", late > 0 and late == dq["earns_credited_in_later_month"])
    rev = led[led["entry_type"] == "reversal"].merge(led[["ledger_id", "action_ts"]], left_on="reverses_ledger_id",
                                                    right_on="ledger_id", suffixes=("", "_earn"))
    rdays = (rev["action_ts"].dt.normalize() - rev["action_ts_earn"].dt.normalize()).dt.days
    r.add(g, f"reversals within 30 days: {(rdays <= 30).sum():,}, after 30 days: {(rdays > 30).sum():,}",
          (rdays <= 30).sum() == dq["reversals_within_30d"] and (rdays > 30).sum() == dq["reversals_after_30d"] > 0)
    voids = earns_with_voids(led, d["partner_transactions"], d["product_holdings"])
    unrec = voids[voids["underlying_void_ts"].notna() & voids["reversed_ts"].isna()]
    r.add(g, f"unrecovered refunds/cancellations: {len(unrec)} ({unrec['cents'].sum() / 100:,.2f} BE€)",
          len(unrec) > 0 and len(unrec) == dq["unrecovered_refunds"]["count"]
          and abs(unrec["cents"].sum() / 100 - dq["unrecovered_refunds"]["be"]) < 0.005)
    r.add(g, f"goodwill credits: {(led['entry_type'] == 'goodwill').sum()}", (led["entry_type"] == "goodwill").sum() == dq["goodwill_credits"])
    joint = float(d["current_accounts"]["is_joint"].mean())
    r.add(g, f"joint accounts: {joint:.1%} of current accounts", abs(joint - config.SHARE_JOINT_ACCOUNTS) <= 0.005)


def check_sql(r: Report, db: Path, truth: dict):
    """Compare the DuckDB warehouse (Phase 2) with the ground truth.

    The SQL never reads the ground truth; this is where the two meet.
    """
    con = duckdb.connect(str(db), read_only=True)
    one = lambda sql: con.execute(sql).fetchone()[0]
    dq = truth["data_quality"]

    g = "SQL data-quality checks vs ground truth"
    summary = {row[0]: (row[1], row[2]) for row in
               con.execute("SELECT check_name, rows_affected, be_impact FROM dq_summary").fetchall()}
    expected = {
        "duplicate_ledger_earns": dq["ledger_duplicate_rows"],
        "duplicate_partner_txns": dq["partner_txn_duplicate_rows"],
        "late_credits_next_month": dq["earns_credited_in_later_month"],
        "late_credits_next_year": dq["earns_credited_in_later_year"],
        "reversals_within_30d": dq["reversals_within_30d"],
        "reversals_after_30d": dq["reversals_after_30d"],
        "unrecovered_refunds": dq["unrecovered_refunds"]["count"],
        "goodwill_credits": dq["goodwill_credits"],
        "joint_accounts": dq["joint_accounts"],
        "second_holder_purchases": dq["partner_txns_by_second_holder"],
        "opt_outs": dq["members_opted_out"],
        "credit_lag_over_48h": 0,
        "negative_balances": 0,
        # Known control failure found by validation (docs/data_quality.md): 4 opted-out
        # members were credited 120 BE€, then 7 redemptions and 2 conversions followed.
        # Expect exactly 13 so any change (better or worse) is noticed.
        "entries_after_opt_out": KNOWN_ENTRIES_AFTER_OPT_OUT,
    }
    r.add(g, "ground truth agrees on entries after opt-out",
          dq["entries_after_opt_out"]["total"] == KNOWN_ENTRIES_AFTER_OPT_OUT,
          f"ground truth {dq['entries_after_opt_out']['total']}")
    for name, exp in expected.items():
        found = summary.get(name, (None, None))[0]
        r.add(g, f"{name}: {found}", found == exp, f"expected {exp}")
    unrec_be = float(summary["unrecovered_refunds"][1])
    r.add(g, f"unrecovered refunds cost: {unrec_be:,.2f} BE€", abs(unrec_be - dq["unrecovered_refunds"]["be"]) < 0.005,
          f"expected {dq['unrecovered_refunds']['be']:,.2f}")

    g = "SQL KPIs vs ground truth"
    # Funnel on the same population as the ground truth: members with >= 120 days in the window
    w120 = one("""SELECT avg((days_to_first_earn IS NOT NULL AND days_to_first_earn <= 120)::INT)
                  FROM kpi_member_first_earn WHERE date_diff('day', registration_date, DATE '2025-12-31') >= 120""")
    ever = one("SELECT avg((first_earn_date IS NOT NULL)::INT) FROM kpi_member_first_earn")
    r.add(g, f"earn within 120 days (SQL): {w120:.2%}", abs(w120 - truth["funnel"]["earn_within_120d_share"]) < 0.0005,
          f"truth {truth['funnel']['earn_within_120d_share']:.2%}")
    r.add(g, f"ever earned (SQL): {ever:.2%}", abs(ever - truth["funnel"]["ever_earn_share"]) < 0.0005,
          f"truth {truth['funnel']['ever_earn_share']:.2%}")
    c = truth["campaign"]["overall"]
    n_t, n_h, uplift = con.execute("SELECT n_treatment, n_holdout, uplift_pp FROM kpi_campaign_incremental_share").fetchone()
    r.add(g, f"campaign groups (SQL): {n_t:,} treatment / {n_h:,} holdout",
          (n_t, n_h) == (c["n_treatment"], c["n_holdout"]))
    r.add(g, f"campaign observed uplift (SQL): {uplift:.2f}pp", abs(uplift - c["observed_diff_pp"]) < 0.01,
          f"truth observed {c['observed_diff_pp']:.2f}pp, true {c['true_uplift_pp']:.2f}pp")
    payouts = one("SELECT payouts FROM kpi_campaign_incremental_share")
    r.add(g, f"campaign payouts (SQL): {payouts}", payouts == truth["campaign"]["payouts_count"])
    con.close()


ANALYSIS_RESULTS = ROOT / "analysis" / "results"
ANALYSIS_MEMBERS = ROOT / "data" / "processed" / "analysis"
MIN_SEGMENT_ACCURACY = 0.80


def _md_table(df: pd.DataFrame) -> str:
    header = "| " + " | ".join([str(df.index.name or "")] + [str(c) for c in df.columns]) + " |"
    rule = "|" + "---|" * (len(df.columns) + 1)
    rows = ["| " + " | ".join([str(i)] + [f"{v:,}" for v in row]) + " |" for i, row in zip(df.index, df.to_numpy())]
    return "\n".join([header, rule] + rows)


def _matched_accuracy(true: pd.Series, pred: pd.Series) -> tuple[float, dict]:
    """Accuracy after the best one-to-one matching of predicted to true labels."""
    from scipy.optimize import linear_sum_assignment
    table = pd.crosstab(pred, true)
    rows, cols = linear_sum_assignment(-table.to_numpy())
    mapping = {table.index[r]: table.columns[c] for r, c in zip(rows, cols)}
    return float(table.to_numpy()[rows, cols].sum() / len(true)), mapping


def check_analysis(r: Report, truth: dict, truth_dir: Path) -> list[str]:
    """Compare the Phase 3 results with the ground truth. Returns markdown lines for the gap report."""
    from sklearn.metrics import adjusted_rand_score
    res = json.loads((ANALYSIS_RESULTS / "results.json").read_text(encoding="utf-8"))
    seg_true = pd.read_parquet(truth_dir / "ground_truth_segments.parquet").set_index("customer_id")["segment"]
    seg_pred = pd.read_parquet(ANALYSIS_MEMBERS / "member_segments.parquet").set_index("member_id")
    scores = pd.read_parquet(ANALYSIS_MEMBERS / "uplift_scores.parquet").set_index("member_id")
    md = ["# Phase 3 results vs ground truth", "",
          "> Synthetic data. Generated by `python -m data_gen.validate --analysis`; do not edit by hand.", ""]

    # --- Funnel ---
    g = "Analysis: funnel"
    f, tf = res["funnel"], truth["funnel"]
    md += ["## Funnel", "", "| Measure | Analysis | Truth | Gap |", "|---|---|---|---|"]
    for key, tkey in [("earn_within_120d_share", "earn_within_120d_share"), ("ever_earned_share", "ever_earn_share")]:
        gap = f[key] - tf[tkey]
        r.add(g, f"{key}: {f[key]:.2%}", abs(gap) < 0.0005, f"truth {tf[tkey]:.2%}")
        md.append(f"| {key} | {f[key]:.2%} | {tf[tkey]:.2%} | {gap * 100:+.2f}pp |")

    # --- Campaign ---
    g = "Analysis: campaign"
    c, tc = res["campaign"], truth["campaign"]
    lo, hi = c["uplift_ci95_pp"]
    true_pp = tc["target_avg_uplift_pp"]
    r.add(g, f"true uplift {true_pp:.2f}pp inside the 95% CI [{lo:.2f}, {hi:.2f}]", lo <= true_pp <= hi,
          f"estimate {c['uplift_pp']:.2f}pp")
    r.add(g, "observed uplift matches the ground truth", abs(c["uplift_pp"] - tc["overall"]["observed_diff_pp"]) < 0.01)
    clo, chi = c["cost_per_incremental_account_ci95_eur"]
    true_cost = tc["true_cost_per_incremental_account_eur"]
    r.add(g, f"true cost per incremental account {true_cost:.2f} EUR inside the 95% CI [{clo:.2f}, {chi:.2f}]",
          clo <= true_cost <= chi, f"estimate {c['cost_per_incremental_account_eur']:.2f} EUR")
    md += ["", "## Campaign", "", "| Measure | Estimate (95% CI) | Truth | Inside CI |", "|---|---|---|---|",
           f"| Uplift (pp) | {c['uplift_pp']:.2f} [{lo:.2f}, {hi:.2f}] | {true_pp:.2f} (population); "
           f"{tc['true_uplift_in_treatment_pp']:.2f} (treatment group, true) | {'yes' if lo <= true_pp <= hi else 'NO'} |",
           f"| Extra accounts | {c['incremental_accounts']:.0f} {c['incremental_accounts_ci95']} | "
           f"{tc['incremental_accounts_in_treatment_true']} | "
           f"{'yes' if c['incremental_accounts_ci95'][0] <= tc['incremental_accounts_in_treatment_true'] <= c['incremental_accounts_ci95'][1] else 'NO'} |",
           f"| Cost per incremental account (EUR) | {c['cost_per_incremental_account_eur']:.2f} [{clo:.2f}, {chi:.2f}] | "
           f"{true_cost:.2f} (true); {tc['expected_cost_per_incremental_account_eur_population']:.2f} (expected) | "
           f"{'yes' if clo <= true_cost <= chi else 'NO'} |",
           "", "Same definition on both sides: all 50 BE€ payouts / extra accounts caused in the treatment group. "
           "The truth counts the extra accounts directly (generator only); the analysis estimates them from the holdout.", ""]

    # --- Uplift model ---
    # Profit (reported): the campaign's true return per BE€ at the base-case savings value
    p = res.get("profit", {}).get("campaign", {}).get("all_targeted")
    if p:
        true_return = p["margin_per_account_eur"] * tc["incremental_accounts_in_treatment_true"] / p["net_paid_be"]
        lo_r, hi_r = p["return_per_be_ci95"]
        md += [f"Profit (reported): return per BE€ at {p['margin_per_account_eur']} EUR per account is estimated at "
               f"{p['return_per_be']:.3f} [{lo_r:.3f}, {hi_r:.3f}]; the true value is {true_return:.3f} "
               f"({'inside' if lo_r <= true_return <= hi_r else 'outside'} the CI).", ""]

    g = "Analysis: uplift model"
    um = res["uplift_model"]
    best = um["primary_model"]
    overall = um["overall_observed_uplift_pp"]
    for model, m in um["models"].items():
        is_best = model == best
        label = f"{model}{' (primary)' if is_best else ''}"
        if is_best:
            r.add(g, f"{label}: top-20% observed uplift {m['top_20pct_observed_uplift_pp']:.2f}pp > overall {overall:.2f}pp",
                  m["top_20pct_observed_uplift_pp"] > overall)
            r.add(g, f"{label}: Qini curve above random (coefficient {m['qini_coefficient']:.5f} > 0)",
                  m["qini_coefficient"] > 0)
    s = scores[[best]].join(seg_true, how="inner")
    by_true = s.groupby("segment")[best].mean() * 100
    r.add(g, "predicted uplift ranks product collectors highest", by_true.idxmax() == "product_collector",
          ", ".join(f"{k} {v:.2f}pp" for k, v in by_true.items()))
    r.add(g, "predicted uplift ranks sleepers lowest", by_true.idxmin() == "sleeper")
    order = "hoarders > partner shoppers" if by_true["cash_out_hoarder"] > by_true["partner_shopper"] else "partner shoppers > hoarders"
    md += ["## Uplift model", "",
           f"Primary model: **{best}** ({um['primary_model_reason']}) Overall observed uplift {overall:.2f}pp. "
           f"Top-20% cost per incremental account across both models: "
           f"{um['top_20pct_cost_per_incremental_range_eur'][0]:.2f}-{um['top_20pct_cost_per_incremental_range_eur'][1]:.2f} EUR.", "",
           "| Model | Qini coefficient | Top-20% observed uplift | Beats overall |", "|---|---|---|---|"]
    md += [f"| {k} | {v['qini_coefficient']:.5f} | {v['top_20pct_observed_uplift_pp']:.2f}pp | "
           f"{'yes' if v['top_20pct_observed_uplift_pp'] > overall else 'no'} |" for k, v in um["models"].items()]
    md += ["", "Mean predicted uplift by TRUE segment vs the true segment uplift:", "",
           "| True segment | Predicted (mean) | True uplift | Gap | Truth CI width |", "|---|---|---|---|---|"]
    for seg_name, v in tc["by_segment"].items():
        md.append(f"| {seg_name} | {by_true[seg_name]:.2f}pp | {v['true_uplift_pp']:.2f}pp | "
                  f"{by_true[seg_name] - v['true_uplift_pp']:+.2f}pp | {v['expected_ci95_width_pp']:.2f}pp |")
    md += ["", f"Hoarders vs partner shoppers (reported, not tested; their true uplifts differ by less than the CI): **{order}**.", ""]

    # --- Segmentation ---
    g = "Analysis: segmentation"
    md += ["## Segmentation", "",
           "Tested: matched accuracy on members who have **ever earned** (minimum 80%). Overall accuracy and the "
           "ceiling are reported. The 80% bar was set before the ceiling was known.", "",
           "| Version | Members | Matched accuracy | Accuracy with our names | Adjusted Rand index |",
           "|---|---|---|---|---|"]
    confusion = []
    full = seg_pred[["segment_full_window", "ever_earned"]].join(seg_true, how="inner")
    # Ceiling: members whose behaviour can't separate them, by design of the data
    # (true non-sleepers who never earned look like sleepers; true sleepers who earned look like earners)
    blind = ((full["segment"] != "sleeper") & ~full["ever_earned"]) | ((full["segment"] == "sleeper") & full["ever_earned"])
    ceiling = 1 - float(blind.mean())
    rows = [("segment_full_window", "full window, ever earned (tested)", full[full["ever_earned"]], True),
            ("segment_full_window", "full window, all members", full, False),
            ("segment_pre_campaign", "pre-campaign, all members",
             seg_pred[["segment_pre_campaign"]].dropna().join(seg_true, how="inner"), False)]
    for col, label, both, test in rows:
        acc, mapping = _matched_accuracy(both["segment"], both[col])
        named = float((both[col] == both["segment"]).mean())
        ari = adjusted_rand_score(both["segment"], both[col])
        if test:
            r.add(g, f"{label}: matched accuracy {acc:.1%}", acc >= MIN_SEGMENT_ACCURACY,
                  f"minimum {MIN_SEGMENT_ACCURACY:.0%}; ceiling {ceiling:.1%}; with our names {named:.1%}; ARI {ari:.3f}",
                  accepted_key="segmentation_accuracy_ever_earned")
        md.append(f"| {label} | {len(both):,} | {acc:.1%} | {named:.1%} | {ari:.3f} |")
        if label == "full window, all members":
            confusion = ["", f"Ceiling for all members: **{ceiling:.1%}**. {blind.sum():,} members ({blind.mean():.1%}) can't "
                         "be told apart by behaviour, by design: non-sleepers who never earned, and sleepers who did earn.", "",
                         "Confusion matrix, full window, all members (rows: recovered, columns: true):", "",
                         _md_table(pd.crosstab(both[col], both["segment"])), ""]
    md += confusion

    # --- Uplift by pre-campaign recovered segment, and by age band (reported) ---
    md += ["## Uplift by pre-campaign recovered segment (reported)", "",
           "Segments here use only features from before 1 Apr 2025, so the campaign can't change who is in which segment.", "",
           "| Recovered segment | Uplift (95% CI) | True uplift of that true segment |", "|---|---|---|"]
    for row in res["uplift_by_pre_campaign_segment"]:
        t_up = tc["by_segment"].get(row["group"], {}).get("true_uplift_pp")
        md.append(f"| {row['group']} | {row['uplift_pp']:.2f}pp [{row['ci_low_pp']:.2f}, {row['ci_high_pp']:.2f}] | "
                  f"{t_up:.2f}pp |")
    md += ["", "## Uplift by age band (reported)", "", "| Age band | Uplift (95% CI) | True uplift | Inside CI |", "|---|---|---|---|"]
    for row in res["uplift_by_age_band"]:
        t_up = tc["true_uplift_pp_by_age_band"][row["group"]]
        inside = row["ci_low_pp"] <= t_up <= row["ci_high_pp"]
        md.append(f"| {row['group']} | {row['uplift_pp']:.2f}pp [{row['ci_low_pp']:.2f}, {row['ci_high_pp']:.2f}] | "
                  f"{t_up:.2f}pp | {'yes' if inside else 'no'} |")
    return md


def run(raw: Path, truth_dir: Path, structure_only: bool = False) -> Report:
    r = Report()
    truth = json.loads((truth_dir / "ground_truth.json").read_text(encoding="utf-8"))
    segments = pd.read_parquet(truth_dir / "ground_truth_segments.parquet")
    d = load(raw)
    check_files(r, raw, truth_dir)
    if len(d["customers"]) == config.N_CUSTOMERS:
        check_row_counts(r, d)
    check_keys(r, d, truth)
    check_ranges(r, d)
    check_rules(r, d)
    if not structure_only:
        check_effects(r, d, truth, segments)
    return r


def main():
    p = argparse.ArgumentParser(description="Validate the synthetic Bee Bank data.")
    p.add_argument("--raw", type=Path, default=ROOT / "data" / "raw")
    p.add_argument("--truth-dir", type=Path, default=ROOT / "data_gen")
    p.add_argument("--structure-only", action="store_true", help="skip statistical checks")
    p.add_argument("--sql", action="store_true", help="check the DuckDB warehouse instead of the raw files")
    p.add_argument("--db", type=Path, default=ROOT / "data" / "processed" / "bee_bank.duckdb")
    p.add_argument("--analysis", action="store_true",
                   help="compare the Phase 3 results with the ground truth (run analysis.run_all first)")
    args = p.parse_args()
    if args.analysis:
        truth = json.loads((args.truth_dir / "ground_truth.json").read_text(encoding="utf-8"))
        report = Report()
        md = check_analysis(report, truth, args.truth_dir)
        md += ["", "## Checks", ""] + [f"- {c.status}: {c.name}" + (f" ({c.detail})" if c.detail else "")
                                       for c in report.checks]
        (ANALYSIS_RESULTS / "truth_gaps.md").write_text("\n".join(md) + "\n", encoding="utf-8")
        print(f"Gap report written to {ANALYSIS_RESULTS / 'truth_gaps.md'}")
    elif args.sql:
        truth = json.loads((args.truth_dir / "ground_truth.json").read_text(encoding="utf-8"))
        report = Report()
        check_sql(report, args.db, truth)
    else:
        report = run(args.raw, args.truth_dir, args.structure_only)
    report.print()
    if not args.structure_only and args.raw == ROOT / "data" / "raw":
        _write_summary("analysis" if args.analysis else "sql" if args.sql else "raw", report)
    sys.exit(0 if report.ok else 1)


def _write_summary(mode: str, report: Report) -> None:
    """Counts only (no ground-truth values), for the story page's "How the numbers were checked" box."""
    path = ANALYSIS_RESULTS / "validation_summary.json"
    summary = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    summary[mode] = {
        "checks": len(report.checks),
        "passed": sum(c.passed for c in report.checks),
        "accepted_failures": [c.name for c in report.checks if c.accepted],
        "failed": [c.name for c in report.checks if not c.passed and not c.accepted],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
