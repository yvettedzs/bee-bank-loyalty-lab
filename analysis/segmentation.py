"""Behavioural segmentation of members (synthetic data).

KMeans on standardised behavioural features, k = 4, with a silhouette check
for k = 2..8. Clusters are named by simple rules on their centres, strongest
signal first:
  1. highest never-earned share               -> sleeper
  2. of the rest, most product earns          -> product_collector
  3. of the rest, highest converted share     -> cash_out_hoarder
  4. the remaining cluster                    -> partner_shopper
"""
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from analysis import config
from analysis.features import SEGMENT_FEATURES


def _prepare(features: pd.DataFrame) -> np.ndarray:
    X = features[SEGMENT_FEATURES].copy()
    # Heavy-tailed counts: log scale so a few very active members don't dominate
    for col in ["partner_earns_per_active_month", "product_earns", "sessions_per_month"]:
        X[col] = np.log1p(X[col])
    return StandardScaler().fit_transform(X)


def name_clusters(profile: pd.DataFrame) -> dict[int, str]:
    """Map cluster number -> segment name, using the rules in the module docstring."""
    names, left = {}, list(profile.index)
    for name, col in [("sleeper", "never_earned"), ("product_collector", "product_earns"),
                      ("cash_out_hoarder", "convert_share_of_earned")]:
        best = profile.loc[left, col].idxmax()
        names[best] = name
        left.remove(best)
    names[left[0]] = "partner_shopper"
    return names


def segment(features: pd.DataFrame, k: int = config.N_SEGMENTS) -> tuple[pd.Series, pd.DataFrame]:
    """Return (segment name per member, profile table per segment)."""
    X = _prepare(features)
    km = KMeans(n_clusters=k, n_init=20, random_state=config.RANDOM_STATE).fit(X)
    cluster = pd.Series(km.labels_, index=features.index, name="cluster")
    profile = features[SEGMENT_FEATURES].groupby(cluster).mean()
    names = name_clusters(profile)
    labels = cluster.map(names).rename("segment")

    describe = features.groupby(labels).agg(
        members=("never_earned", "size"),
        never_earned=("never_earned", "mean"),
        active_share=("active_share", "mean"),
        partner_earns_per_active_month=("partner_earns_per_active_month", "mean"),
        product_earns=("product_earns", "mean"),
        partner_share_of_earned=("partner_share_of_earned", "mean"),
        redeem_share_of_earned=("redeem_share_of_earned", "mean"),
        convert_share_of_earned=("convert_share_of_earned", "mean"),
        sessions_per_month=("sessions_per_month", "mean"),
        earned_be=("earned_be", "mean"),
    )
    describe.insert(1, "share", describe["members"] / describe["members"].sum())
    return labels, describe.round(4)


def silhouette_by_k(features: pd.DataFrame) -> pd.DataFrame:
    """Silhouette score for k = 2..8 (on a fixed random sample, for speed)."""
    X = _prepare(features)
    rows = []
    for k in config.K_RANGE:
        labels = KMeans(n_clusters=k, n_init=10, random_state=config.RANDOM_STATE).fit_predict(X)
        score = silhouette_score(X, labels, sample_size=min(config.SILHOUETTE_SAMPLE, len(X)),
                                 random_state=config.RANDOM_STATE)
        rows.append({"k": k, "silhouette": round(float(score), 4)})
    return pd.DataFrame(rows)
