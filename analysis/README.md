# Analyses (Phase 3): synthetic data

> **Synthetic data.** Bee Bank and BeeEuro (BE€) are fictional. 1 BE€ = €1.

```powershell
python -m sql.build                    # warehouse (Phase 2)
python -m analysis.run_all             # all analyses -> analysis/results/
python -m data_gen.validate --analysis # compare with the ground truth -> analysis/results/truth_gaps.md
python -m pytest analysis/tests -q
```

The analyses read **only the DuckDB warehouse**. The ground truth is never touched here (a test enforces this).
Small result tables are in `analysis/results/` (CSV + `results.json`); per-member outputs (segments, uplift scores) are in
`data/processed/analysis/` (git-ignored). Charts follow in Phase 5.

| Module | What it does |
|---|---|
| `data.py` | Loads warehouse tables and KPI views (sorted, so results are reproducible) |
| `features.py` | Member features **as of a date**, using only events known before it. Never-earners get 0 + `never_earned = 1` |
| `funnel.py` | Funnel stages and monthly cohort retention (cells after Dec 2025 left empty) |
| `segmentation.py` | KMeans (k = 4) on behavioural features, silhouette check k = 2–8, rule-based segment names |
| `campaign.py` | Naive vs incremental, Newcombe 95% CIs, cost per incremental account, T-learner uplift model, targeting curve |
| `run_all.py` | Runs everything and writes the results |
| `config.py` | Settings and the labelled assumption `ASSUMED_VALUE_NEW_SAVINGS_ACCOUNT_EUR = 100` |

## 1. Funnel: where members drop out

| Stage | Count | Rate |
|---|---|---|
| Customers | 40,000 | |
| Eligible (adult main holder of a current account) | 35,733 | 89% of customers |
| Registered | 23,258 | 65% of eligible |
| Registered by 31 Aug 2025 (120-day window complete) | 21,538 | |
| **First earn within 120 days** | **3,644** | **16.9%**: the leak |
| First earn by 31 Dec 2025 | 13,905 | 64.6% |
| Redeemed in the app at least once | 9,970 | 71.7% of earners |
| Repeat earner (2+ active months) | 12,167 | 87.5% of earners |

The leak is the **wait for a first earn**: only 1 in 6 members earns within 4 months (median 168 days), even though almost two thirds get there eventually.
Once members earn, most keep earning. Cohort retention is in `results/cohort_retention.csv`.

## 2. Campaign: did "50 BE€ for a savings account" work?

| | Value |
|---|---|
| Opening rate, treatment vs holdout | 7.37% vs 4.24% |
| **Uplift** | **+3.13pp** (95% CI 2.13 to 4.02) |
| Naive view: "737 accounts opened with the offer" | 50 € per account |
| **Incremental view: ~313 extra accounts** (CI 214–403) | **117.73 € per incremental account** (CI 91.55–172.60 €) |
| Payouts to people who would have opened anyway | 57.5% |
| Campaign incremental share | 42.5% |

**Cost per incremental account: one definition.** All 50 BE€ payouts ÷ extra accounts caused in the treatment group.
Phase 1 reported 132.08 € "in this sample": that's the **true** value, using the extra accounts the generator knows (279). This analysis **estimates** the extra accounts from the holdout (313).
The definition is the same; the gap is holdout sampling noise, and the true value lies inside the estimate's CI. `ground_truth.json` now names the fields `true_cost_per_incremental_account_eur` (132.08) and `expected_cost_per_incremental_account_eur_population` (126.92).

**Uplift by segment, using only pre-campaign data.** Segments for this cut come from features before 1 Apr 2025, so the campaign can't affect who is in which segment.
Recovered product collectors show the largest uplift (6.7pp, CI 1.6–10.5) and recovered sleepers the smallest (1.3pp, CI 0.0–2.4). The CIs of the middle segments overlap.

## 3. Uplift model: who is persuadable?

T-learner (one classifier for treatment, one for holdout) with 5-fold cross-fitting, so every score is out-of-sample. Only features known before 1 Apr 2025 are used (a test checks this).

| Model | Qini coefficient | Top-20% observed uplift | Top-20% cost per incremental account |
|---|---|---|---|
| **Logistic regression (chosen: higher Qini)** | 0.00286 | **6.12pp** (vs 3.13pp overall) | **85.44 €** |
| Gradient boosting | 0.00196 | 4.31pp | 117.79 € |

**Targeting curve** (`results/uplift_by_depth_logistic.csv`): cost per incremental account by targeting depth (5%–100%).
- **Top 20%:** 85.44 € per incremental account, against 117.73 € for everyone.
- **Break-even** at the assumed account value of 100 € (`ASSUMED_VALUE_NEW_SAVINGS_ACCOUNT_EUR`, an assumption): **20%** is the deepest depth where the average cost stays ≤ 100 €.
- With logistic targeting of the top 20%, the share of payouts that go to people who would have opened anyway falls from 57.5% to about 41.5%.
- **Caution: this is fragile.** Each depth step adds only about 120 holdout members, so the curve is noisy. With the other model or another fold split, the break-even moves (35% for gradient boosting).
- More important: gradient boosting also finds a top 20% with higher uplift (4.31pp), but its cost there doesn't improve (117.79 €). Members with high uplift often also have a high baseline opening rate, so many of them would have opened anyway.
- **Uplift alone doesn't guarantee a cheaper incremental account.** The cost depends on uplift *relative to* the baseline rate.

## 4. Segments: who are our members?

KMeans with k = 4. The silhouette is highest at k = 4 (0.51, vs 0.48–0.50 for k = 2, 3 and 5). Full-window profile (`results/segment_profiles.csv`):

| Segment | Share | Signature |
|---|---|---|
| Sleepers | 40% | 99% never earned |
| Partner shoppers | 29% | 4.5 partner earns per active month, redeem 68% of BE€ in the app |
| Cash-out hoarders | 16% | convert 95% of BE€ at year end, redeem almost nothing |
| Product collectors | 15% | 1.4 product rewards each, mixed redeem / convert |

## 5. Gaps against the ground truth

Full report: `results/truth_gaps.md` (generated). Summary: **9 of 10 checks pass**.
- Funnel, campaign uplift and cost (truth inside the CI), beat-random (top 20% and Qini) and the ranking of collectors (highest) and sleepers (lowest) all pass.
- The uplift model **under-predicts** product collectors' uplift (5.05pp predicted vs 10.07pp true) and over-predicts sleepers' (1.47pp vs 0.34pp). The model shrinks towards the average, but the ranking holds.
- The order of hoarders vs partner shoppers is reported, not tested: partner shoppers come out higher, while the truth has hoarders slightly higher, a difference within the CIs.
- **Segmentation accuracy is 73.6% (threshold 80%): FAIL, open.** About 12.6% of members can't be separated by behaviour. Non-sleepers who registered too late to earn look like sleepers, and sleepers who woke up look like light earners. The rest of the gap is hoarder / shopper / collector confusion.
