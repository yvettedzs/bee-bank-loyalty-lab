"""Mobile app sessions: everyday banking plus BeeEuro activity.

Every account holder uses the app for banking. Members who earn use it more,
and every registration, redemption and year-end conversion has its own session
(these actions are only possible in the app).
"""
import numpy as np
import pandas as pd

from data_gen import config
from data_gen.utils import MONTH_END_DAY, MONTH_START_DAY, N_MONTHS, START_TS, ids, stream


def sessions(people: pd.DataFrame, ledger: pd.DataFrame) -> pd.DataFrame:
    rng = stream("sessions")
    users = people[people["has_account"]]
    n_users = len(users)

    # Expected sessions per (user, month)
    cust = np.repeat(users.index.to_numpy(), N_MONTHS)
    month = np.tile(np.arange(N_MONTHS), n_users)
    engagement = people["engagement"].to_numpy()[cust]
    act_month = people["act_month"].to_numpy()[cust]
    until = people["active_until_month"].to_numpy()[cust]
    active = (act_month >= 0) & (month >= act_month) & (month < until)
    seg = people["segment"].to_numpy()[cust]
    extra = np.array([config.EXTRA_SESSIONS_ACTIVE_MEMBER.get(s, 0) if s else 0 for s in seg])
    lam = engagement * (config.BASE_SESSIONS_PER_MONTH + np.where(active, extra, 0))
    counts = rng.poisson(lam)

    rep = np.repeat(np.arange(len(cust)), counts)
    m = month[rep]
    day = MONTH_START_DAY[m] + rng.random(len(rep)) * (MONTH_END_DAY[m] - MONTH_START_DAY[m])
    start = START_TS + pd.to_timedelta(np.floor(day * 86400), unit="s")
    s = pd.DataFrame({"cust_idx": cust[rep], "session_start": start, "active": active[rep], "action": None})

    # BeeEuro hub views: only members (registered and not opted out at that time)
    reg_ts = people["reg_ts"].to_numpy()[s["cust_idx"]]
    opt_ts = people["opt_out_ts"].to_numpy()[s["cust_idx"]]
    is_member = (s["session_start"].to_numpy() >= reg_ts) & ~(s["session_start"].to_numpy() >= opt_ts)
    p_view = np.where(s["active"], config.VIEW_BEEEURO_PROB_ACTIVE, config.VIEW_BEEEURO_PROB_INACTIVE_MEMBER)
    s["viewed_beeeuro_hub"] = is_member & (rng.random(len(s)) < p_view)

    # Sessions for in-app BeeEuro actions
    members = people[people["registered"]]
    reg = pd.DataFrame({"cust_idx": members.index.to_numpy(),
                        "session_start": members["reg_ts"] - pd.to_timedelta(rng.integers(60, 300, len(members)), unit="s"),
                        "action": "register"})
    spend = ledger[ledger["entry_type"].isin(["redeem", "year_end_conversion"])]
    act = pd.DataFrame({"cust_idx": spend["member_idx"].to_numpy(),
                        "session_start": spend["action_ts"] - pd.to_timedelta(rng.integers(30, 180, len(spend)), unit="s"),
                        "action": np.where(spend["entry_type"] == "redeem", "redeem", "year_end_conversion")})
    events = pd.concat([reg, act], ignore_index=True)
    events["viewed_beeeuro_hub"] = True

    out = pd.concat([s.drop(columns="active"), events], ignore_index=True)
    dur = rng.lognormal(np.log(90), 0.8, len(out))
    out["duration_sec"] = np.where(out["action"].notna(), np.maximum(dur, 60), np.maximum(dur, 5)).astype(int)
    out["customer_id"] = people["customer_id"].to_numpy()[out["cust_idx"]]
    out = out.sort_values(["session_start", "customer_id"], kind="stable").reset_index(drop=True)
    out["session_id"] = ids("S", len(out), 8)
    return out[["session_id", "customer_id", "session_start", "duration_sec", "viewed_beeeuro_hub", "action"]]
