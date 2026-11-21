"""Savings campaign: naive vs incremental, confidence intervals, cost per
incremental account, and a T-learner uplift model (synthetic data).

Cost per incremental savings account
------------------------------------
    all 50 BE€ payouts (gross)  /  extra accounts the campaign caused in the treatment group
The extra accounts can't be counted directly: we estimate them from the holdout,
    n_treatment x (treatment opening rate - holdout opening rate).
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from statsmodels.stats.proportion import confint_proportions_2indep

from analysis import config


# --- Rates and confidence intervals ----------------------------------------------------

def diff_ci(x_t: int, n_t: int, x_h: int, n_h: int, alpha: float = 0.05) -> tuple[float, float, float]:
    """Treatment minus holdout rate, with a Newcombe (hybrid score) 95% CI."""
    lo, hi = confint_proportions_2indep(x_t, n_t, x_h, n_h, method="newcomb", compare="diff", alpha=alpha)
    return x_t / n_t - x_h / n_h, float(lo), float(hi)


def uplift_table(df: pd.DataFrame, by: str | None = None) -> pd.DataFrame:
    """Opening rates per group, uplift with CI, optionally per subgroup."""
    groups = [("all", df)] if by is None else list(df.groupby(by))
    rows = []
    for key, g in groups:
        t, h = g[g["treated"] == 1], g[g["treated"] == 0]
        if len(t) == 0 or len(h) == 0:
            continue
        d, lo, hi = diff_ci(int(t["opened"].sum()), len(t), int(h["opened"].sum()), len(h))
        rows.append({"group": key, "n_treatment": len(t), "n_holdout": len(h),
                     "rate_treatment": t["opened"].mean(), "rate_holdout": h["opened"].mean(),
                     "uplift_pp": d * 100, "ci_low_pp": lo * 100, "ci_high_pp": hi * 100,
                     "ci_width_pp": (hi - lo) * 100})
    return pd.DataFrame(rows).round(4)


def headline(df: pd.DataFrame) -> dict:
    """Naive vs incremental view, and cost per incremental account with its CI."""
    t, h = df[df["treated"] == 1], df[df["treated"] == 0]
    x_t, n_t, x_h, n_h = int(t["opened"].sum()), len(t), int(h["opened"].sum()), len(h)
    d, lo, hi = diff_ci(x_t, n_t, x_h, n_h)
    payouts_be = float(t["payout_be"].sum())
    incremental = n_t * d
    return {
        "n_treatment": n_t, "n_holdout": n_h,
        "openers_treatment": x_t, "openers_holdout": x_h,
        "rate_treatment": round(x_t / n_t, 4), "rate_holdout": round(x_h / n_h, 4),
        # Naive: every treatment opener is credited to the campaign
        "naive_accounts_attributed": x_t,
        "naive_cost_per_account_eur": round(payouts_be / x_t, 2),
        # Incremental: against the holdout
        "uplift_pp": round(d * 100, 3), "uplift_ci95_pp": [round(lo * 100, 3), round(hi * 100, 3)],
        "incremental_accounts": round(incremental, 1),
        "incremental_accounts_ci95": [round(n_t * lo, 1), round(n_t * hi, 1)],
        "share_of_payouts_to_people_who_would_have_opened_anyway": round(1 - incremental / x_t, 4),
        "campaign_incremental_share": round(d / (x_t / n_t), 4),
        "payouts_be": payouts_be,
        "cost_per_incremental_account_eur": round(payouts_be / incremental, 2),
        # A larger uplift means a lower cost, so the bounds swap
        "cost_per_incremental_account_ci95_eur": [round(payouts_be / (n_t * hi), 2),
                                                  round(payouts_be / (n_t * lo), 2) if lo > 0 else float("inf")],
    }


# --- T-learner uplift model ------------------------------------------------------------

def _models():
    return {
        "gradient_boosting": lambda: HistGradientBoostingClassifier(
            max_depth=3, learning_rate=0.05, max_iter=200, min_samples_leaf=50, l2_regularization=1.0,
            random_state=config.RANDOM_STATE),
        "logistic": lambda: make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=2000)),
    }


def t_learner_scores(X: pd.DataFrame, treated: pd.Series, opened: pd.Series, model: str) -> pd.Series:
    """Out-of-sample uplift scores with 5-fold cross-fitting.

    In every fold: fit one model on treated members and one on holdout members
    (training part only), then score the held-out part:
        uplift = P(open | treated) - P(open | holdout).
    """
    make = _models()[model]
    strata = treated.astype(int) * 2 + opened.astype(int)       # keep group x outcome balanced per fold
    folds = StratifiedKFold(n_splits=config.CV_FOLDS, shuffle=True, random_state=config.RANDOM_STATE)
    scores = pd.Series(np.nan, index=X.index)
    for train, test in folds.split(X, strata):
        tr = X.index[train]
        m_t = make().fit(X.loc[tr][treated.loc[tr] == 1], opened.loc[tr][treated.loc[tr] == 1])
        m_h = make().fit(X.loc[tr][treated.loc[tr] == 0], opened.loc[tr][treated.loc[tr] == 0])
        te = X.index[test]
        scores.loc[te] = m_t.predict_proba(X.loc[te])[:, 1] - m_h.predict_proba(X.loc[te])[:, 1]
    return scores


def by_depth(df: pd.DataFrame, score: str) -> pd.DataFrame:
    """Targeting the top d% by predicted uplift: observed uplift, Qini value, cost.

    Everything is measured on out-of-sample scores, with the real treatment /
    holdout outcomes inside each slice.
      qini_incremental  = openers_T - openers_H x n_T / n_H  (extra accounts in the slice's treated)
      random_incremental = d x qini_incremental at 100%      (targeting at random)
      cost_per_incremental = 50 x openers_T / qini_incremental
    """
    d = df.sort_values(score, ascending=False).reset_index(drop=True)
    n = len(d)
    total = None
    rows = []
    for depth in sorted(config.TARGETING_DEPTHS):
        s = d.iloc[: int(round(depth * n))]
        t, h = s[s["treated"] == 1], s[s["treated"] == 0]
        incr = t["opened"].sum() - h["opened"].sum() * len(t) / len(h)
        payouts = config.CAMPAIGN_REWARD_BE * t["opened"].sum()
        rows.append({"depth": depth, "members": len(s), "n_treatment": len(t), "n_holdout": len(h),
                     "rate_treatment": t["opened"].mean(), "rate_holdout": h["opened"].mean(),
                     "observed_uplift_pp": (t["opened"].mean() - h["opened"].mean()) * 100,
                     "qini_incremental": incr, "payouts_be": payouts,
                     "cost_per_incremental_eur": payouts / incr if incr > 0 else np.inf})
    out = pd.DataFrame(rows)
    total = out["qini_incremental"].iloc[-1]
    out["random_incremental"] = out["depth"] * total
    # Marginal cost: extra payouts / extra incremental accounts versus the previous depth
    d_pay = out["payouts_be"].diff().fillna(out["payouts_be"])
    d_inc = out["qini_incremental"].diff().fillna(out["qini_incremental"])
    out["marginal_cost_per_incremental_eur"] = np.where(d_inc > 0, d_pay / d_inc, np.inf)
    out["is_top_20pct"] = np.isclose(out["depth"], config.TOP_SHARE)
    # Break-even depth: the DEEPEST depth at which the average cost per incremental
    # account is still within the assumed value of a new savings account.
    affordable = out["cost_per_incremental_eur"] <= config.ASSUMED_VALUE_NEW_SAVINGS_ACCOUNT_EUR
    out["within_assumed_value"] = affordable
    out["is_break_even_depth"] = False
    if affordable.any():
        out.loc[affordable[affordable].index.max(), "is_break_even_depth"] = True
    return out.round(4)


def qini_coefficient(curve: pd.DataFrame) -> float:
    """Area between the Qini curve and random targeting, as a share of all eligible members."""
    x = np.r_[0.0, curve["depth"].to_numpy()]
    q = np.r_[0.0, curve["qini_incremental"].to_numpy()]
    r = np.r_[0.0, curve["random_incremental"].to_numpy()]
    return float(np.trapezoid(q - r, x) / curve["members"].iloc[-1])
