"""Product catalogue, offer periods, the savings campaign and product holdings."""
import numpy as np
import pandas as pd

from data_gen import config
from data_gen.utils import N_DAYS, START_TS, day_to_ts, ids, stream, MONTH_START_DAY


def _day(d) -> int:
    return (pd.Timestamp(d) - START_TS).days


def catalogue() -> dict[str, pd.DataFrame]:
    products = pd.DataFrame(
        [(code, name, tier) for code, (name, tier, _, _) in config.PRODUCTS.items()],
        columns=["product_code", "product_name", "value_tier"],
    )
    offers = pd.DataFrame(
        [(oid, p, s, e, r, oid == config.CAMPAIGN_OFFER_ID) for oid, (p, s, e, r) in config.OFFERS.items()],
        columns=["offer_id", "product_code", "start_date", "end_date", "reward_be", "is_campaign_offer"],
    )
    campaigns = pd.DataFrame([{
        "campaign_id": config.CAMPAIGN_ID,
        "campaign_name": f"{config.CAMPAIGN_REWARD} BE€ for opening a savings account",
        "offer_id": config.CAMPAIGN_OFFER_ID,
        "start_date": config.CAMPAIGN_START,
        "end_date": config.CAMPAIGN_END,
        "holdout_share": config.HOLDOUT_SHARE,
        "eligibility": "registered member before start, no savings account at start",
    }])
    return {"products": products, "product_offers": offers, "campaigns": campaigns}


def initial_holdings(people: pd.DataFrame) -> pd.DataFrame:
    """Products held before the programme starts (these never earn)."""
    rng = stream("initial_holdings")
    rows = []
    since_day = (people["customer_since"] - START_TS).dt.days.to_numpy()
    for code, (_, _, share, _) in config.PRODUCTS.items():
        holds = rng.random(len(people)) < share
        if code == "SAVINGS":   # customers without a current account are savings-only
            holds |= ~people["has_account"].to_numpy()
        idx = np.flatnonzero(holds)
        open_day = rng.integers(since_day[idx], 0)   # between customer_since and START
        rows.append(pd.DataFrame({"cust_idx": idx, "product_code": code, "open_day": open_day,
                                  "source": "pre_programme"}))
    return pd.concat(rows, ignore_index=True)


def run_campaign(people: pd.DataFrame, held: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Randomise the savings campaign and simulate both potential outcomes.

    Each eligible member gets an opening probability without the offer (p0) and
    an individual uplift u. One uniform draw decides both outcomes, so
    Y1 >= Y0 for everyone (the offer never stops someone from opening).
    """
    rng = stream("campaign")
    start_day = _day(config.CAMPAIGN_START)
    end_day = _day(config.CAMPAIGN_END)

    has_savings = np.zeros(len(people), bool)
    sav = held[(held["product_code"] == "SAVINGS") & (held["open_day"] < start_day)]
    has_savings[sav["cust_idx"].to_numpy()] = True
    opted_out_before = people["opt_out_ts"].notna() & (people["opt_out_ts"] < pd.Timestamp(config.CAMPAIGN_START))
    eligible = (people["registered"] & (people["reg_day"] < start_day) & ~opted_out_before).to_numpy() & ~has_savings
    idx = np.flatnonzero(eligible)

    # Exactly HOLDOUT_SHARE of eligible members go to the holdout.
    order = rng.permutation(idx)
    n_holdout = round(config.HOLDOUT_SHARE * len(idx))
    holdout = set(order[:n_holdout].tolist())
    group = np.array(["holdout" if i in holdout else "treatment" for i in idx])

    seg = people["segment"].to_numpy()[idx]
    age_band = people["age_band"].to_numpy()[idx]
    p0 = np.array([config.CAMPAIGN_BASELINE_RATE[s] for s in seg])

    # Uplift: segment weight x age multiplier (age normalised to mean 1 within
    # each segment), then scaled so the average over all eligible = 3pp exactly.
    age_mult = np.array([config.UPLIFT_AGE_MULTIPLIER[a] for a in age_band])
    for s in config.SEGMENTS:
        m = seg == s
        if m.any():
            age_mult[m] = age_mult[m] / age_mult[m].mean()
    weight = np.array([config.CAMPAIGN_UPLIFT_WEIGHT[s] for s in seg])
    scale = config.TRUE_AVG_UPLIFT / np.mean(weight * age_mult)
    uplift = scale * weight * age_mult

    u = rng.random(len(idx))
    y0 = u < p0
    y1 = u < p0 + uplift
    opened = np.where(group == "treatment", y1, y0)
    open_day = rng.integers(start_day, end_day + 1, len(idx))

    outcomes = pd.DataFrame({
        "cust_idx": idx, "group": group, "segment": seg, "age_band": age_band,
        "p0": p0, "uplift": uplift, "y0": y0, "y1": y1, "opened": opened, "open_day": open_day,
    })
    truth = {"uplift_scale": scale}
    return outcomes, truth


def window_holdings(people: pd.DataFrame, held: pd.DataFrame, campaign: pd.DataFrame) -> pd.DataFrame:
    """New products opened during the window: base openings, offer take-up, campaign."""
    rng = stream("window_holdings")
    n = len(people)
    rows = []

    # 1) Offer take-up by members who already earn and are not dormant.
    act_day = people["act_day"].to_numpy()
    until_month = people["active_until_month"].to_numpy()
    month_bounds = np.append(MONTH_START_DAY, N_DAYS)
    act_until_day = np.where(until_month >= 0,
                             month_bounds[np.clip(until_month, 0, len(MONTH_START_DAY))], -1)
    seg = people["segment"].to_numpy()
    take_up_p = np.array([config.OFFER_TAKE_UP_PROB.get(s, 0) if s else 0 for s in seg])
    taken = {}   # (cust_idx, product) -> open_day
    for oid, (code, s, e, _) in config.OFFERS.items():
        if oid == config.CAMPAIGN_OFFER_ID:
            continue
        s_day, e_day = _day(s), _day(e)
        holds = np.zeros(n, bool)
        h = held[(held["product_code"] == code) & (held["open_day"] < s_day)]
        holds[h["cust_idx"].to_numpy()] = True
        for (ci, p), d in taken.items():
            if p == code:
                holds[ci] = True
        can = (~np.isnan(act_day)) & (act_day <= e_day) & (act_until_day > s_day) & ~holds
        takes = can & (rng.random(n) < take_up_p)
        for ci in np.flatnonzero(takes):
            first = max(s_day, int(act_day[ci]))
            d = int(rng.integers(first, e_day + 1))
            taken[(ci, code)] = d
            rows.append((ci, code, d, "offer_take_up"))

    # 2) Campaign savings openings (both groups; only treatment will earn).
    for r in campaign[campaign["opened"]].itertuples():
        taken[(r.cust_idx, "SAVINGS")] = r.open_day
        rows.append((r.cust_idx, "SAVINGS", r.open_day, "campaign_window"))

    # 3) Base openings at a low yearly rate, by anyone with a current account,
    #    for products not already held. Eligible campaign members had no
    #    savings account at the start, and their savings behaviour up to the
    #    campaign end is covered by step 2, so their base savings openings
    #    up to that day are skipped.
    campaign_members = set(campaign["cust_idx"].tolist())
    c_end = _day(config.CAMPAIGN_END)
    for code, (_, _, _, yearly_rate) in config.PRODUCTS.items():
        holds = np.zeros(n, bool)
        holds[held.loc[held["product_code"] == code, "cust_idx"].to_numpy()] = True
        p_window = 1 - np.exp(-yearly_rate * N_DAYS / 365)
        opens = people["has_account"].to_numpy() & ~holds & (rng.random(n) < p_window)
        days = rng.integers(0, N_DAYS, n)
        for ci in np.flatnonzero(opens):
            d = int(days[ci])
            if code == "SAVINGS" and ci in campaign_members and d <= c_end:
                continue
            prev = taken.get((ci, code))
            if prev is not None:
                continue    # one new opening per product per customer
            taken[(ci, code)] = d
            rows.append((ci, code, d, "base"))

    out = pd.DataFrame(rows, columns=["cust_idx", "product_code", "open_day", "source"])
    # Offer-driven and campaign openings: some are cancelled within 30 days.
    cancel = (out["source"] != "base").to_numpy() & (rng.random(len(out)) < config.PRODUCT_CANCEL_30D_PROB)
    close_day = np.where(cancel, out["open_day"] + rng.integers(3, 30, len(out)), -1)
    out["close_day"] = np.where(close_day < N_DAYS, close_day, -1)
    return out


def holdings_table(people: pd.DataFrame, held: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    """Combine pre-programme and window holdings into product_holdings."""
    rng = stream("holdings_ts")
    held = held.assign(close_day=-1)
    allh = pd.concat([held, new], ignore_index=True)
    allh["opened_at"] = day_to_ts(allh["open_day"].to_numpy(), rng, 9, 20).to_numpy()
    closed = allh["close_day"] >= 0
    allh["closed_at"] = pd.NaT
    allh.loc[closed, "closed_at"] = day_to_ts(allh.loc[closed, "close_day"].to_numpy(), rng, 9, 20).to_numpy()
    allh["customer_id"] = people["customer_id"].to_numpy()[allh["cust_idx"]]
    allh = allh.sort_values(["opened_at", "customer_id", "product_code"], kind="stable").reset_index(drop=True)
    allh["holding_id"] = ids("H", len(allh), 7)
    return allh


def campaign_assignment(people: pd.DataFrame, campaign: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame({
        "campaign_id": config.CAMPAIGN_ID,
        "customer_id": people["customer_id"].to_numpy()[campaign["cust_idx"]],
        "group": campaign["group"].to_numpy(),
        "assigned_at": pd.Timestamp(config.CAMPAIGN_START) + pd.Timedelta(hours=6),
    })
    return out.sort_values("customer_id").reset_index(drop=True)
