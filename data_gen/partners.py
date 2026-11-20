"""Fictional partners and the purchases members make with them."""
import numpy as np
import pandas as pd

from data_gen import config
from data_gen.utils import (MONTH_END_DAY, MONTH_START_DAY, N_DAYS, N_MONTHS, START_TS,
                            day_to_ts, ids, stream, to_cents)

# Invented, bee-themed partner names (no real brands).
PARTNER_NAMES = {
    "groceries": ["Hive Grocers", "Meadow Market", "Daily Basket"],
    "fuel": ["Pollen Fuel", "RoadBee Energy"],
    "fashion": ["Thread & Wax", "Comb Couture", "Stripe Street", "Nectar Wear"],
    "electronics": ["Buzzwire Electronics", "Circuit Hive"],
    "travel": ["Swarm Travel", "Flight of Bees", "Waggle Getaways"],
    "dining": ["The Honey Pot", "Queen's Kitchen", "Waggle Diner", "Drone Burger"],
    "home": ["Hexa Home", "Comb & Nest"],
    "health_beauty": ["Royal Jelly Care", "Bloom Pharmacy"],
    "entertainment": ["Hum Cinema", "Buzz Games"],
}


def partners_table() -> pd.DataFrame:
    rows = []
    for cat, (rate, _, _, n_partners) in config.PARTNER_CATEGORIES.items():
        names = PARTNER_NAMES[cat]
        assert len(names) == n_partners, cat
        for name in names:
            rows.append((name, cat, rate))
    df = pd.DataFrame(rows, columns=["partner_name", "category", "cashback_rate"])
    df.insert(0, "partner_id", ids("P", len(df), 3))
    return df


def _active_months(people: pd.DataFrame) -> pd.DataFrame:
    """One row per (member, month) in which the member is active after their first earn."""
    act = people[people["act_day"].notna()]
    first = act["act_month"].to_numpy()
    last = np.minimum(act["active_until_month"].to_numpy(), N_MONTHS)   # exclusive
    n_months = last - first
    cust_idx = np.repeat(act.index.to_numpy(), n_months)
    month = np.concatenate([np.arange(a, b) for a, b in zip(first, last)]) if len(act) else np.array([], int)
    act_day = np.repeat(act["act_day"].to_numpy(), n_months)
    start = np.maximum(MONTH_START_DAY[month], act_day)
    end = MONTH_END_DAY[month]
    return pd.DataFrame({"cust_idx": cust_idx, "month": month, "start": start, "end": end,
                         "covered": (end - start) / (MONTH_END_DAY[month] - MONTH_START_DAY[month])})


def transactions(people: pd.DataFrame, partners: pd.DataFrame) -> pd.DataFrame:
    """Partner purchases after each member's first earn, plus joint-account spend."""
    rng = stream("partner_txns")
    months = _active_months(people)
    seg = people["segment"].to_numpy()[months["cust_idx"]]
    rate = np.array([config.PARTNER_TXN_PER_MONTH[s] for s in seg])
    lam = rate * people["engagement"].to_numpy()[months["cust_idx"]] * months["covered"].to_numpy()

    parts = []
    # Main holder purchases (beneficiary = actor).
    counts = rng.poisson(lam)
    parts.append(_draw_days(months, counts, rng).assign(actor="main"))

    # Second holders on joint accounts: same months, BeeEuros go to the main holder.
    second = people["second_holder_idx"].to_numpy()[months["cust_idx"]]
    lam2 = np.where(second >= 0, lam * config.SECOND_HOLDER_TXN_RATIO, 0)
    parts.append(_draw_days(months, rng.poisson(lam2), rng).assign(actor="second"))

    # The first earn: a purchase on the planned first-earn day.
    act = people[people["act_day"].notna()]
    parts.append(pd.DataFrame({"cust_idx": act.index.to_numpy(),
                               "day": act["act_day"].to_numpy().astype(int), "actor": "main"}))
    tx = pd.concat(parts, ignore_index=True)

    tx["beneficiary_idx"] = tx["cust_idx"]
    is_second = (tx["actor"] == "second").to_numpy()
    tx.loc[is_second, "cust_idx"] = people["second_holder_idx"].to_numpy()[tx.loc[is_second, "beneficiary_idx"]]

    # Partner and amount
    cats = list(config.PARTNER_CATEGORIES)
    shares = np.array([config.PARTNER_CATEGORIES[c][2] for c in cats])
    cat_i = rng.choice(len(cats), size=len(tx), p=shares / shares.sum())
    partner_ids = []
    for i, c in enumerate(cats):
        partner_ids.append(partners.loc[partners["category"] == c, "partner_id"].to_numpy())
    pick = rng.random(len(tx))
    tx["partner_id"] = [partner_ids[c][int(p * len(partner_ids[c]))] for c, p in zip(cat_i, pick)]
    mean_spend = np.array([config.PARTNER_CATEGORIES[c][1] for c in cats])[cat_i]
    sigma = config.SPEND_LOGNORMAL_SIGMA
    amount = rng.lognormal(np.log(mean_spend) - sigma ** 2 / 2, sigma)
    tx["amount_cents"] = np.maximum(to_cents(amount), 100)   # at least €1
    tx["cashback_rate"] = partners.set_index("partner_id").loc[tx["partner_id"], "cashback_rate"].to_numpy()
    tx["txn_ts"] = day_to_ts(tx["day"].to_numpy(), rng, 7, 23).to_numpy()

    # Refunds: most within 30 days, some later (31-60 days). At least 3 days
    # after the purchase, so the reversal is always credited after the earn.
    refunded = rng.random(len(tx)) < config.REFUND_PROB
    late = rng.random(len(tx)) < config.REFUND_LATE_SHARE
    lag_days = np.where(late, rng.integers(31, 61, len(tx)), rng.integers(3, 30, len(tx)))
    refund_ts = tx["txn_ts"] + pd.to_timedelta(lag_days, unit="D") + pd.to_timedelta(rng.integers(0, 6 * 3600, len(tx)), unit="s")
    in_window = refund_ts < START_TS + pd.Timedelta(days=N_DAYS)
    tx["refund_ts"] = refund_ts.where(refunded & in_window)

    tx = tx.sort_values(["txn_ts", "cust_idx"], kind="stable").reset_index(drop=True)
    tx["txn_id"] = ids("T", len(tx), 7)
    return tx


def _draw_days(months: pd.DataFrame, counts: np.ndarray, rng: np.random.Generator) -> pd.DataFrame:
    """Spread each (member, month) count uniformly over the covered days."""
    rep = np.repeat(np.arange(len(months)), counts)
    start = months["start"].to_numpy()[rep]
    end = months["end"].to_numpy()[rep]
    day = np.floor(start + rng.random(len(rep)) * (end - start)).astype(int)
    return pd.DataFrame({"cust_idx": months["cust_idx"].to_numpy()[rep], "day": np.minimum(day, N_DAYS - 1)})


def public_table(tx: pd.DataFrame, people: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "txn_id": tx["txn_id"],
        "customer_id": people["customer_id"].to_numpy()[tx["cust_idx"]],
        "account_id": people["account_id"].to_numpy()[tx["cust_idx"]],
        "partner_id": tx["partner_id"],
        "txn_ts": tx["txn_ts"],
        "amount_cents": tx["amount_cents"],
        "status": np.where(tx["refund_ts"].notna(), "refunded", "completed"),
        "refund_ts": tx["refund_ts"],
    })
