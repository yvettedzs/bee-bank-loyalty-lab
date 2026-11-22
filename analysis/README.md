# Analyses (Phase 3): synthetic data

> **Synthetic data.** Bee Bank and BeeEuro (BE€) are fictional. 1 BE€ = €1.

**Business question: where should the next BeeEuro go?** Bee Bank gives out ~€1.8M a year in BeeEuros (2025: 1.77M BE€ issued gross).
Which customers, actions and offers should that money go to, so that each BeeEuro produces behaviour the bank wouldn't have got without it?
MAE measures engagement; **incremental profit** and **return per BeeEuro** (section 6) measure whether it pays.

```powershell
python -m sql.build                    # warehouse (Phase 2)
python -m analysis.run_all             # all analyses -> analysis/results/
python -m data_gen.validate --analysis # compare with the ground truth -> analysis/results/truth_gaps.md
python -m pytest analysis/tests -q
```

The analyses read **only the DuckDB warehouse**; the ground truth is never touched here (a test enforces this).
Small result tables are in `analysis/results/` (CSV + `results.json`); per-member outputs are in `data/processed/analysis/` (git-ignored). Charts follow in Phase 5.

| Module | What it does |
|---|---|
| `data.py` | Loads warehouse tables and KPI views (sorted, so results are reproducible) |
| `features.py` | Member features **as of a date**, using only events known before it. Never-earners get 0 + `never_earned = 1` |
| `funnel.py` | Funnel stages and monthly cohort retention (cells after Dec 2025 left empty) |
| `segmentation.py` | KMeans (k = 4) on behavioural features, silhouette check k = 2–8, rule-based segment names |
| `campaign.py` | Naive vs incremental, Newcombe 95% CIs, cost per incremental account, T-learner uplift model, targeting curve |
| `profit.py` | Incremental profit and return per BeeEuro: campaign (causal) and programme level (correlational) |
| `run_all.py` | Runs everything and writes the results |
| `config.py` | Settings and the **labelled value assumptions** (reasons in `docs/calibration_sources.md`) |

## 1. Funnel: where members drop out

| Stage | Count | Rate |
|---|---|---|
| Customers | 40,000 | |
| Eligible (adult main holder of a current account) | 35,733 | 89% of customers |
| Registered | 23,258 | 65% of eligible |
| Registered by 31 Aug 2025 (120-day window complete) | 21,538 | |
| **First earn within 120 days** | **3,644** | **16.9%**: the leak |
| First earn by 31 Dec 2025 (members registered by 31 Aug 2025) | 13,905 | 64.6% |
| Redeemed in the app at least once | 9,970 | 71.7% of earners |
| Repeat earner (2+ active months) | 12,167 | 87.5% of earners |

The leak is the **wait for a first earn**: only 1 in 6 members earns within 4 months (median 168 days).

**"Ever earned": one definition, two bases.** The headline is **60.2% of all 23,258 members** (it matches the ground truth).
The funnel row above shows 64.6% because its base is only members who registered by 31 Aug 2025: they had at least 4 months to earn, while later registrants had less.
`results.json` gives both, each with its base named.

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
Phase 1's 132.08 € is the **true** value, using the 279 extra accounts only the generator knows. This analysis **estimates** them from the holdout (313).
Same definition; the gap is holdout sampling noise, and the true value lies inside the CI.

**Uplift by segment uses pre-campaign data only.** Segments for this cut come from features before 1 Apr 2025, so the campaign can't affect who is in which segment.
Recovered product collectors show the largest uplift (6.7pp, CI 1.6–10.5) and sleepers the smallest (1.3pp, CI 0.0–2.4). The middle segments' CIs overlap.

## 3. Uplift model: who is persuadable?

T-learner (one classifier for treatment, one for holdout) with 5-fold cross-fitting, so every score is out-of-sample. Only features known before 1 Apr 2025 are used (a test checks this).

**Model choice.** Logistic regression is the primary model because it is the simpler baseline. We fixed this choice after the first run,
so the comparison with gradient boosting is shown for transparency, not as a selection. Results for the top 20% are always quoted as a **range across both models**.

| | Logistic (primary) | Gradient boosting |
|---|---|---|
| Qini coefficient (> 0 beats random) | 0.00286 | 0.00196 |
| Top-20% observed uplift (overall 3.13pp) | 6.12pp | 4.31pp |
| Top-20% cost per incremental account (overall 117.73 €) | 85.44 € | 117.79 € |
| Break-even depth at 100 € per account | 20% | 35% |

- **Top 20%: 85–118 € per incremental account** across the two models, against 117.73 € for everyone.
- Both models beat random targeting. Only the logistic model also makes the accounts clearly cheaper.
- Gradient boosting finds members with higher uplift, but they also have a higher baseline opening rate, so many would have opened anyway. **Uplift alone doesn't make an incremental account cheaper; uplift relative to the baseline does.**
- **The targeting curve is noisy.** Each 5% step adds only about 120 holdout members, so the break-even depth (20% vs 35%) is not robust. See `results/uplift_by_depth_*.csv`.

## 4. Segments: who are our members?

KMeans with k = 4. The silhouette is highest at k = 4 (0.51, vs 0.48–0.50 for k = 2, 3 and 5). Full-window profile (`results/segment_profiles.csv`):

| Segment | Share | Signature |
|---|---|---|
| Sleepers | 40% | 99% never earned |
| Partner shoppers | 29% | 4.5 partner earns per active month, redeem 68% of BE€ in the app |
| Cash-out hoarders | 16% | convert 95% of BE€ at year end, redeem almost nothing |
| Product collectors | 15% | 1.4 product rewards each, mixed redeem / convert |

**Accuracy against the ground truth (no tuning against the truth):**

| Population | Matched accuracy |
|---|---|
| Members who have ever earned (**tested**, minimum 80%) | **66.3%: ACCEPTED FAILURE** |
| All members (reported) | 73.6% |
| Ceiling for all members | 87.2% |

*Note:* the 80% bar was set before the ceiling was known. About 13% of members (2,968) can't be told apart by behaviour, by design.
Non-sleepers who registered too late to earn look like sleepers, and sleepers who woke up look like light earners.
Among earners, the errors are mostly hoarders, partner shoppers and collectors mixed up with each other.
Features were **not** tuned against the truth to close this gap. The segments are good enough to describe the member base (section 6 uses them), but not to target individuals.

**Status: accepted failure.** The project owner reviewed and accepted this result; the threshold was **not** lowered.
`validate.py --analysis` still runs and reports the check, labelled `ACCEPTED FAILURE: see analysis/README.md`, so the run exits 0.
This is the only check allowed to have that status (`ACCEPTED_FAILURES` in `validate.py`, enforced by `data_gen/tests/test_validate.py`).

## 5. Gaps against the ground truth

Full report: `results/truth_gaps.md` (generated). **9 of 10 checks pass; 1 accepted failure** (segmentation, below).
- Pass: funnel, campaign uplift and cost (truth inside the CI), beat-random (top 20% and Qini), and the ranking of collectors (highest) and sleepers (lowest).
- The uplift model shrinks towards the average: it predicts 5.05pp for collectors (true 10.07pp) and 1.47pp for sleepers (true 0.34pp). The ranking holds.
- Hoarders vs partner shoppers (reported, not tested): partner shoppers come out higher, while the truth has hoarders slightly higher, within the CIs.
- Campaign return per BE€ at 100 € per account: estimated 0.88 (CI 0.60–1.13), true 0.78, inside the CI.
- **Accepted failure: segmentation accuracy on ever-earners, 66.3% vs 80%** (ceiling 87.2%; section 4).

## 6. Profit: where should the next BeeEuro go?

**Success measure.** Incremental profit = margin from behaviour the programme caused − net BeeEuros paid.
Return per BeeEuro = margin caused ÷ net BE€ paid (above 1.0 = profitable).
All margins, interchange rates and the partner-funded share are **labelled assumptions**: see `docs/calibration_sources.md`.

> **Causal vs correlational.** Only the savings campaign has a randomized holdout, so only section 6a is **causal**.
> Sections 6b–6d are **correlational upper bounds**: they assume all the behaviour was caused by the programme.
> **To make them causal:** a permanent 5% programme holdout (`docs/future_data_needs.md`, section 1). Every such row in the CSVs carries this note.

### 6a. Savings campaign (causal), at 100 € first-year margin per account

| Who is targeted | Return per BE€ (95% CI) | Incremental profit | Break-even value per account |
|---|---|---|---|
| Everyone (as run) | **0.88** (0.60–1.13) | −4,350 € | 113.90 € |
| Top 20%, both models | **0.87–1.22** | −1,276 € to +2,199 € | 82–115 € |

At 100 € per account the campaign as run **didn't pay**: each BE€ bought about 0.88 € of margin. Targeting the top 20% can make it pay, but only with the logistic model.
**Sensitivity** (`results/profit_campaign_value_sensitivity.csv`, 50–200 € per account, break-even marked): the campaign as run pays for itself if a new savings account is worth more than about 114 € in its first year.

### 6b. Named finding: interchange can't pay for partner cashback (correlational)

Interchange earns about **0.22%** of partner spend; cashback costs about **6.1%**. Even if every euro of partner spend were caused by the programme,
interchange would cover only **4%** of the cashback. Partner cashback can only be profitable for Bee Bank if **partners fund at least ~96%** of it.

| Partner-funded share | Bank-paid BE€ (18 months) | Interchange (18 months) | Return per BE€ (upper bound) |
|---|---|---|---|
| 0% | 1.74M | 62k € | 0.04 |
| 50% (base case) | 0.87M | 62k € | 0.07 |
| 100% | 0 | 62k € | not defined (bank pays nothing) |

*Correlational upper bound; to make it causal: the 5% programme holdout (`docs/future_data_needs.md`).*

> **Revenue caveat.** These returns count **interchange only** as the bank's income from partner spend. Main-account,
> deposit and retention benefits (customers who keep Bee Bank as their main bank because of the programme) aren't
> modelled, because the data to measure them doesn't exist yet: see `docs/future_data_needs.md` (programme holdout,
> retention and churn, customer value). Partner cashback may still pay off through those benefits. This analysis can't show it.

### 6c. Product offers (correlational), base-case first-year margins

| Product | Kept openings | Net reward paid | Return if all openings were caused | Return at the campaign's 42.5% incremental share | Break-even margin at 42.5% |
|---|---|---|---|---|---|
| Credit card (120 €) | 1,122 | 33,660 BE€ | 4.0 | 1.70 | 71 € |
| Investment (150 €) | 1,527 | 61,080 BE€ | 3.75 | 1.59 | 94 € |
| Home insurance (60 €) | 820 | 16,400 BE€ | 3.0 | 1.27 | 47 € |
| Travel insurance (15 €) | 1,399 | 13,990 BE€ | 1.5 | **0.64** | 24 € |

Margin sensitivity from ×0.5 to ×2 for every product is in `results/profit_product_rewards.csv`.
Product rewards look far better value than partner cashback. Travel insurance is the weak spot: its 10 BE€ reward is too large for a 15 € margin unless almost every opening is caused by the offer.
*Correlational; to make it causal: the 5% programme holdout, or a holdout per offer like the savings campaign.*

### 6d. By segment (correlational, base case, recovered full-window segments)

Campaign savings openings count at the **measured campaign incremental share (42.5%)**, not in full. Other product openings and partner spend are still counted in full (upper bound).

| Segment | Bank-paid BE€ per member | Return per BE€ (upper bound) |
|---|---|---|
| Product collectors | 93 | 1.23 |
| Sleepers | 0.3 | 1.07 (tiny amounts) |
| Cash-out hoarders | 45 | 0.54 |
| Partner shoppers | 81 | **0.07** |

The most BeeEuros go to **partner shoppers**, the segment with the lowest return, because their BE€ is almost all partner cashback (finding 6b).
*Correlational upper bound; to make it causal: the 5% programme holdout (`docs/future_data_needs.md`).*
