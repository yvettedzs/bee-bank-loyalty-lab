"""The BeeEuro ledger: earns, reversals, goodwill, redemptions and year-end conversion.

Amounts are kept as integer cents internally (1 BE€ = €1 = 100 cents).
Earn and reversal credits arrive 0-48h after the action. Redemptions and
year-end conversions are instant and only happen in the app.
"""
import numpy as np
import pandas as pd

from data_gen import config
from data_gen.utils import (MONTH_END_DAY, MONTH_START_DAY, N_MONTHS, START_TS,
                            credit_lags, ids, stream)


def earn_rows(people, tx, holdings, campaign_groups, offers) -> pd.DataFrame:
    """Earn rows (partner, product, campaign) plus reversals and goodwill.

    `key` is a temporary integer id; reversals point to their earn via `reverses_key`.
    """
    rng = stream("ledger_earns")
    member_idx = people["registered"].to_numpy()

    # Partner cashback: % of spend, credited to the main account holder.
    partner = pd.DataFrame({
        "member_idx": tx["beneficiary_idx"].to_numpy(),
        "entry_type": "earn_partner",
        # spend (cents) x rate, rounded half up to whole cents
        "amount_cents": np.floor(tx["amount_cents"].to_numpy() * tx["cashback_rate"].to_numpy() + 0.5).astype(np.int64),
        "action_ts": tx["txn_ts"].to_numpy(),
        "source_type": "partner_txn",
        "source_id": tx["txn_id"].to_numpy(),
        "offer_id": None,
        "campaign_id": None,
        "reversal_action_ts": tx["refund_ts"].to_numpy(),
    })
    partner = partner[partner["amount_cents"] > 0]

    # Product rewards: only NEW products opened by a member inside an offer period.
    # The savings offer pays only the campaign treatment group.
    h = holdings[holdings["source"] != "pre_programme"].copy()
    reg_ts = people["reg_ts"].to_numpy()[h["cust_idx"]]
    h = h[member_idx[h["cust_idx"]] & (h["opened_at"].to_numpy() >= reg_ts)]
    opened = h["opened_at"].dt.normalize()
    rows = []
    for o in offers.itertuples():
        m = (h["product_code"] == o.product_code) & (opened >= pd.Timestamp(o.start_date)) & (opened <= pd.Timestamp(o.end_date))
        if o.is_campaign_offer:
            treated = campaign_groups.get("treatment", set())
            m &= h["cust_idx"].isin(treated)
        sel = h[m]
        rows.append(pd.DataFrame({
            "member_idx": sel["cust_idx"].to_numpy(),
            "entry_type": "earn_campaign" if o.is_campaign_offer else "earn_product",
            "amount_cents": o.reward_be * 100,
            "action_ts": sel["opened_at"].to_numpy(),
            "source_type": "product_holding",
            "source_id": sel["holding_id"].to_numpy(),
            "offer_id": o.offer_id,
            "campaign_id": config.CAMPAIGN_ID if o.is_campaign_offer else None,
            "reversal_action_ts": sel["closed_at"].to_numpy(),   # cancelled product
        }))
    products = pd.concat(rows, ignore_index=True)

    # Manual goodwill credits (do not count as earns for MAE).
    members = np.flatnonzero(member_idx & people["opt_out_ts"].isna().to_numpy())
    g_idx = rng.choice(members, size=min(config.N_GOODWILL_CREDITS, len(members)), replace=False)
    g_reg = pd.Series(people["reg_ts"].to_numpy()[g_idx])
    end_ts = pd.Timestamp(config.END) + pd.Timedelta(hours=23)
    g_ts = g_reg + (end_ts - g_reg) * rng.random(len(g_idx))
    goodwill = pd.DataFrame({
        "member_idx": g_idx, "entry_type": "goodwill",
        "amount_cents": rng.choice(config.GOODWILL_AMOUNTS, len(g_idx)) * 100,
        "action_ts": g_ts.dt.floor("s").to_numpy(), "source_type": "manual",
        "source_id": ids("GW", len(g_idx), 4), "offer_id": None, "campaign_id": None,
        "reversal_action_ts": pd.NaT,
    })

    earns = pd.concat([partner, products, goodwill], ignore_index=True)
    earns["credited_ts"] = (earns["action_ts"] + credit_lags(len(earns), rng)).to_numpy()
    earns["key"] = np.arange(len(earns))
    earns["reverses_key"] = -1

    # Reversals (refunded purchase / cancelled product)
    rev_src = earns[earns["reversal_action_ts"].notna()]
    reversals = pd.DataFrame({
        "member_idx": rev_src["member_idx"].to_numpy(),
        "entry_type": "reversal",
        "amount_cents": -rev_src["amount_cents"].to_numpy(),
        "action_ts": rev_src["reversal_action_ts"].to_numpy(),
        "source_type": rev_src["source_type"].to_numpy(),
        "source_id": rev_src["source_id"].to_numpy(),
        "offer_id": rev_src["offer_id"].to_numpy(),
        "campaign_id": rev_src["campaign_id"].to_numpy(),
        "reverses_key": rev_src["key"].to_numpy(),
    })
    reversals["credited_ts"] = (reversals["action_ts"] + credit_lags(len(reversals), rng)).to_numpy()
    reversals["key"] = np.arange(len(earns), len(earns) + len(reversals))
    out = pd.concat([earns.drop(columns="reversal_action_ts"), reversals], ignore_index=True)
    return out


def spend_and_cash_out(people: pd.DataFrame, rows: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Walk through each member's credits in time order and add redemptions and
    year-end conversions.

    - Redemptions use the *available* balance: credited amounts minus earns that
      will later be reversed (held), so balances never go negative.
    - Year-end conversion takes the WHOLE balance. A reversal of an earn that was
      already converted is waived (dropped), again so balances never go negative.
    Returns (new rows, ids of waived reversal keys, stats).
    """
    rng = stream("spend")
    seg_of = people["segment"].to_numpy()
    reg_ns = _ns(people["reg_ts"])
    not_held = np.iinfo(np.int64).min     # earns that are never reversed are never held

    # Credit time of each earn's reversal (if any): that earn is "held" until then.
    rev_credit = rows.loc[rows["reverses_key"] >= 0].set_index("reverses_key")["credited_ts"]
    rows = rows.assign(hold_until=rows["key"].map(rev_credit))
    rows = rows.sort_values(["member_idx", "credited_ts", "key"], kind="stable")

    # Plain numpy arrays (nanoseconds) for a fast walk per member
    mem = rows["member_idx"].to_numpy()
    t_all = _ns(rows["credited_ts"])
    amt_all = rows["amount_cents"].to_numpy()
    key_all = rows["key"].to_numpy()
    rev_all = rows["reverses_key"].to_numpy()
    hold_all = np.where(rows["hold_until"].isna(), not_held, _ns(rows["hold_until"].fillna(START_TS)))
    month_start = _ns(START_TS + pd.to_timedelta(MONTH_START_DAY, unit="D"))
    month_end = _ns(START_TS + pd.to_timedelta(MONTH_END_DAY, unit="D"))
    year_end = _ns(pd.Series([pd.Timestamp(d) + pd.Timedelta(hours=20) for d in config.YEAR_ENDS]))
    sec = 1_000_000_000
    min_redeem = int(config.MIN_REDEEM_EUR * 100)

    bounds = np.flatnonzero(np.diff(mem)) + 1
    new_rows, waived = [], []
    for s, e in zip(np.r_[0, bounds], np.r_[bounds, len(mem)]):
        m_idx = mem[s]
        seg = seg_of[m_idx]
        tt, aa, kk, rr, hu = t_all[s:e], amt_all[s:e], key_all[s:e], rev_all[s:e], hold_all[s:e]

        # Decision moments: a possible redemption each month from the first
        # credit on, and a possible year-end conversion each year.
        fm = np.searchsorted(month_start, tt[0], side="right") - 1
        lo = np.maximum(month_start[fm:], tt[0])
        when = lo + ((month_end[fm:] - lo) * rng.random(N_MONTHS - fm)).astype(np.int64)
        picks = rng.random(N_MONTHS - fm) < config.MONTHLY_REDEEM_PROB[seg]
        decisions = [(int(w - w % sec), 0) for w in when[picks]]
        for ye in year_end:
            if reg_ns[m_idx] < ye and rng.random() < config.YEAR_END_CONVERT_PROB[seg]:
                decisions.append((int(ye + rng.integers(0, 3 * 3600) * sec), 1))
        if not decisions:
            continue
        decisions.sort()

        position = {k: i for i, k in enumerate(kk)}
        converted = np.zeros(len(tt), bool)   # earns already paid out at year end
        balance, i = 0, 0
        for when_ns, kind in decisions:
            while i < len(tt) and tt[i] <= when_ns:
                if rr[i] >= 0 and converted[position[rr[i]]]:
                    waived.append(kk[i])        # reversal of a converted earn: waived
                else:
                    balance += aa[i]
                i += 1
            held_mask = (hu[:i] > when_ns) & ~converted[:i]
            if kind == 0:                        # in-app redemption
                available = balance - aa[:i][held_mask].sum()
                if available >= min_redeem:
                    share = rng.uniform(*config.REDEEM_SHARE_OF_BALANCE)
                    amount = max(int(available * share), min_redeem)
                    balance -= amount
                    new_rows.append((m_idx, "redeem", -amount, when_ns))
            elif balance > 0:                    # year-end: the whole balance
                new_rows.append((m_idx, "year_end_conversion", -balance, when_ns))
                balance = 0
                converted[:i] |= held_mask
        for j in range(i, len(tt)):              # remaining reversals of converted earns
            if rr[j] >= 0 and converted[position[rr[j]]]:
                waived.append(kk[j])

    spend = pd.DataFrame(new_rows, columns=["member_idx", "entry_type", "amount_cents", "action_ts"])
    spend["action_ts"] = pd.to_datetime(spend["action_ts"].astype(np.int64), unit="ns")
    spend["credited_ts"] = spend["action_ts"]
    spend["source_type"] = np.where(spend["entry_type"] == "redeem", "app_redemption", "year_end_conversion")
    spend["source_id"] = None
    spend["offer_id"] = None
    spend["campaign_id"] = None
    spend["reverses_key"] = -1
    spend["key"] = np.arange(rows["key"].max() + 1, rows["key"].max() + 1 + len(spend))
    spend["source_id"] = np.where(spend["entry_type"] == "redeem",
                                  ids("R", len(spend), 6), ids("YE", len(spend), 6))
    return spend, pd.Series(waived, dtype=int), {"reversals_waived_after_conversion": len(waived)}


def _ns(ts) -> np.ndarray:
    """Timestamps as int64 nanoseconds (NaT becomes the minimum int64)."""
    return pd.Series(ts).to_numpy().astype("datetime64[ns]").astype(np.int64)


def finalize(people: pd.DataFrame, rows: pd.DataFrame) -> pd.DataFrame:
    """Sort, assign readable ledger ids and map reversal links to them."""
    rows = rows.sort_values(["credited_ts", "key"], kind="stable").reset_index(drop=True)
    rows["ledger_id"] = ids("L", len(rows), 7)
    key_to_id = pd.Series(rows["ledger_id"].to_numpy(), index=rows["key"].to_numpy())
    rows["reverses_ledger_id"] = rows["reverses_key"].map(key_to_id)
    rows["member_id"] = people["customer_id"].to_numpy()[rows["member_idx"]]
    return rows


def public_table(rows: pd.DataFrame) -> pd.DataFrame:
    return rows[["ledger_id", "member_id", "entry_type", "amount_cents", "action_ts", "credited_ts",
                 "source_type", "source_id", "reverses_ledger_id", "offer_id", "campaign_id"]].copy()
