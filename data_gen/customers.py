"""Customers, current accounts, programme registrations and hidden segments.

The `people` frame returned here is internal: it holds the hidden truth
(segment, planned first-earn day, engagement) and is never written to data/raw.
"""
import numpy as np
import pandas as pd

from data_gen import config
from data_gen.utils import N_DAYS, START_TS, day_to_ts, ids, stream, MONTH_START_DAY


def make_people(n_customers: int) -> pd.DataFrame:
    """One row per customer with demographics, account role and engagement."""
    rng = stream("customers")
    n = n_customers

    # Age on START: a few 16-17 year olds, the rest 18-85.
    is_minor = rng.random(n) < config.SHARE_UNDER_18_AT_START
    age_days = np.where(
        is_minor,
        rng.integers(16 * 365, 18 * 365 - 1, n),
        (np.clip(rng.normal(45, 16, n), 18.05, 85) * 365.25).astype(int),
    )
    birth_date = START_TS - pd.to_timedelta(age_days, unit="D")
    age_at_start = age_days / 365.25

    # Customer since: up to 15 years before START, but not before age 16.
    since_days_before = rng.integers(30, 15 * 365, n)
    since_days_before = np.minimum(since_days_before, age_days - 16 * 365)
    customer_since = START_TS - pd.to_timedelta(np.maximum(since_days_before, 30), unit="D")

    people = pd.DataFrame({
        "customer_id": ids("C", n, 6),
        "birth_date": birth_date.normalize(),
        "age_at_start": age_at_start,
        "region": rng.choice(config.REGIONS, n),
        "customer_since": customer_since.normalize(),
        # Everyday engagement multiplier (mean 1), drives app use and spend.
        "engagement": rng.gamma(config.ENGAGEMENT_GAMMA_SHAPE, 1 / config.ENGAGEMENT_GAMMA_SHAPE, n),
    })
    people["age_band"] = pd.cut(people["age_at_start"], [0, 35, 55, 200],
                                labels=["18-34", "35-54", "55+"], right=False).astype(str)

    # --- Current accounts and joint-account roles ---------------------------------
    has_account = rng.random(n) >= config.SHARE_NO_CURRENT_ACCOUNT
    adults_with_account = np.flatnonzero(has_account & ~is_minor)
    # J joint accounts so that J / (accounts) = SHARE_JOINT_ACCOUNTS
    n_joint = round(config.SHARE_JOINT_ACCOUNTS * has_account.sum() / (1 + config.SHARE_JOINT_ACCOUNTS))
    picked = rng.choice(adults_with_account, size=2 * n_joint, replace=False)
    joint_main, joint_second = picked[:n_joint], picked[n_joint:]

    people["has_account"] = has_account
    people["is_second_holder"] = False
    people.loc[joint_second, "is_second_holder"] = True
    people["second_holder_idx"] = -1
    people.loc[joint_main, "second_holder_idx"] = joint_second
    people["is_main_holder"] = has_account & ~people["is_second_holder"].to_numpy()

    main_idx = np.flatnonzero(people["is_main_holder"])
    people["account_id"] = None
    people.loc[main_idx, "account_id"] = ids("A", len(main_idx), 6)
    # Second holders use the joint account of their main holder
    people.loc[joint_second, "account_id"] = people.loc[joint_main, "account_id"].to_numpy()

    _register(people, rng)
    _plan_first_earn(people, rng)
    return people


def _register(people: pd.DataFrame, rng: np.random.Generator) -> None:
    """Opt-in registration in the app. Only adult main holders can join.

    Joint accounts join through the main holder, who receives all BeeEuros.
    """
    n = len(people)
    wants_to_join = people["is_main_holder"].to_numpy() & (rng.random(n) < config.REGISTRATION_SHARE)

    launch_wave = rng.random(n) < config.LAUNCH_WAVE_SHARE
    day = np.where(launch_wave,
                   np.floor(rng.exponential(config.LAUNCH_WAVE_MEAN_DAYS, n)),
                   rng.integers(0, N_DAYS, n)).astype(int)
    day = np.minimum(day, N_DAYS - 1)

    # Under-18s may only register from their 18th birthday on.
    day_18 = ((people["birth_date"] + pd.DateOffset(years=18)) - START_TS).dt.days.to_numpy()
    too_young = day < day_18
    redraw = rng.integers(0, N_DAYS, n)
    day = np.where(too_young, np.maximum(day_18, 0) + (redraw % np.maximum(N_DAYS - day_18, 1)), day)
    registered = wants_to_join & (day < N_DAYS)

    people["registered"] = registered
    people["reg_day"] = np.where(registered, day, -1)
    people["reg_ts"] = pd.NaT
    reg_idx = np.flatnonzero(registered)
    people.loc[reg_idx, "reg_ts"] = day_to_ts(day[reg_idx], rng).to_numpy()
    people["turned_18_in_window"] = registered & (day_18 > 0)

    # Hidden behavioural segment, only for members.
    segments = rng.choice(config.SEGMENTS, size=n, p=[config.SEGMENT_SHARES[s] for s in config.SEGMENTS])
    people["segment"] = np.where(registered, segments, None)


def _plan_first_earn(people: pd.DataFrame, rng: np.random.Generator) -> None:
    """Plan when each member starts earning organically and when they go dormant.

    act_day: day of the first partner purchase (NaN = not within the window).
    active_until_month: first month index in which the member is dormant.
    """
    n = len(people)
    act_day = np.full(n, np.nan)
    reg_day = people["reg_day"].to_numpy()
    seg = people["segment"].to_numpy()

    for s in config.SEGMENTS:
        idx = np.flatnonzero(seg == s)
        if s == "sleeper":
            starts = rng.random(len(idx)) < config.SLEEPER_ACTIVATION_PROB
            delay = rng.uniform(*config.SLEEPER_ACTIVATION_DELAY_DAYS, len(idx))
            act_day[idx] = np.where(starts, reg_day[idx] + delay, np.nan)
        else:
            scale = config.FIRST_EARN_WEIBULL_SCALE_DAYS[s]
            delay = scale * rng.weibull(config.FIRST_EARN_WEIBULL_SHAPE, len(idx))
            act_day[idx] = reg_day[idx] + 1 + delay   # earliest: the day after registering
    act_day = np.floor(act_day)
    act_day[act_day >= N_DAYS] = np.nan
    people["act_day"] = act_day

    # Months active after the first earn ~ Geometric(lapse prob), at least 1.
    act_month = np.where(np.isnan(act_day), -1,
                         np.searchsorted(MONTH_START_DAY, np.nan_to_num(act_day), side="right") - 1)
    lapse_p = np.array([config.MONTHLY_LAPSE_PROB.get(s, 1.0) if s else 1.0 for s in seg])
    months_active = rng.geometric(lapse_p)
    people["act_month"] = act_month
    people["active_until_month"] = np.where(act_month >= 0, act_month + months_active, -1)


def assign_opt_outs(people: pd.DataFrame) -> None:
    """A few never-earning sleepers opt out within 90 days of registering."""
    rng = stream("opt_outs")
    candidates = people["registered"] & (people["segment"] == "sleeper") & people["act_day"].isna()
    picks = candidates.to_numpy() & (rng.random(len(people)) < config.OPT_OUT_SHARE_OF_SLEEPERS)
    opt_day = people["reg_day"].to_numpy() + rng.integers(14, 91, len(people))
    picks &= opt_day < N_DAYS
    people["opt_out_ts"] = pd.NaT
    idx = np.flatnonzero(picks)
    people.loc[idx, "opt_out_ts"] = day_to_ts(opt_day[idx], rng).to_numpy()


def public_tables(people: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """The customer-facing tables written to data/raw (no hidden truth)."""
    customers = people[["customer_id", "birth_date", "region", "customer_since"]].copy()
    customers["birth_date"] = customers["birth_date"].dt.date
    customers["customer_since"] = customers["customer_since"].dt.date

    mains = people[people["is_main_holder"]]
    second_idx = mains["second_holder_idx"].to_numpy()
    accounts = pd.DataFrame({
        "account_id": mains["account_id"].to_numpy(),
        "main_holder_id": mains["customer_id"].to_numpy(),
        "second_holder_id": np.where(second_idx >= 0,
                                     people["customer_id"].to_numpy()[np.maximum(second_idx, 0)], None),
        "is_joint": second_idx >= 0,
        "opened_date": mains["customer_since"].dt.date.to_numpy(),
        "account_type": "personal_current_eur",
    })

    members = people[people["registered"]]
    registrations = pd.DataFrame({
        "customer_id": members["customer_id"].to_numpy(),
        "registered_at": members["reg_ts"].to_numpy(),
        "channel": "mobile_app",
        "opted_out_at": members["opt_out_ts"].to_numpy(),
    }).sort_values("registered_at", kind="stable").reset_index(drop=True)
    return {"customers": customers, "current_accounts": accounts, "programme_registrations": registrations}
