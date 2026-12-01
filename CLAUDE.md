# Bee Bank Loyalty Lab

> **The business question: where should the next BeeEuro go?**
> Bee Bank gives out ~€1.8M a year in BeeEuros. Which customers, actions and offers
> should that money go to, so that each BeeEuro produces behaviour the bank wouldn't
> have got without it?

A portfolio project that shows the core skills of a loyalty-programme data analyst:
KPI design, funnel and journey analysis, campaign measurement against a control group,
segmentation, and turning the findings into recommendations for management.

## Working rules for Claude Code in this repo

1. **Plan first.** For every task, start by reading the relevant files and writing a
   plan: what you will change, which files, and how you will test it.
2. **Ask for approval.** End the plan with a clear question and stop. Do not create,
   edit or delete any file until I reply with explicit approval (e.g. "approved" or "go").
3. **Build only what was approved.** If you find that the plan needs to change while
   building, stop and ask again.
4. **Report back.** After building, list every file changed, show the test results,
   and flag anything uncertain. Also suggest a git commit message.
5. **Never** commit, push or delete files unless I ask for it.

### Before every commit

Run the full test suite with `python -m pytest -q -rs` (no file filters) and report the
number passed, skipped and failed. The count should only go up unless a test was removed
on purpose; if it drops, say why before committing. Never commit with failing tests.
The render tests need Microsoft Edge.

### Also
- Build in phases (see below). Finish and check one phase before starting the next.
- Keep things simple and readable. This is a portfolio piece: code and SQL are part of
  the story, so prefer clear names and short comments over clever tricks.
- If a requirement here is unclear or conflicts with another, ask before guessing.

## Ground rules

- **Everything is synthetic.** Bee Bank and BeeEuro are fictional. Label every dataset,
  chart and page as "synthetic data".
- Never use the name, logo, colours or brand look of any real bank.
- Fix the random seed so every run gives the same data.
- **British English** in all prose: docs, READMEs, the story page and memo (including chart
  titles, alt text, tooltips and badges), code comments and docstrings, and any human-readable
  text written into exported tables or returned by measures (randomised, analyse, behaviour,
  modelled, labelled, programme, colour, centre, organisation, towards). Use -ise, never -ize.
  **Don't change:** code identifiers, function, variable, file and folder names, table, column
  and measure names, CSS/HTML and library property names (e.g. `color`), library names, and
  quoted external names or UI labels (e.g. "Best Customer Loyalty Program", Power BI's
  "Modeling" tab, "Customize current theme", "Color"). Software stays a computer program.
  `tests/test_british_spelling.py` checks this.

## The fictional setting

- **Bee Bank:** a retail bank with a mobile banking app and personal EUR current accounts.
- **BeeEuro (BE€):** the loyalty coin customers collect. **1 BeeEuro = €1**, fixed.
- **Who can join:** customers aged 18+ with a Bee Bank personal current account. They
  register in the app (opt-in).
- **How customers earn:**
  - by taking up a *new* Bee Bank product during an offer period (products they already
    hold don't earn). Rewards are whole amounts sized to the product's value to the bank,
    e.g. **50 BE€ for opening a savings account**, less for lighter actions.
  - by buying from partners: cashback as a percentage of the spend.
  - BeeEuros are usually credited within ~48 hours of the action.
- **How customers spend:** as in-app cash back. The customer pays full price, chooses to
  redeem, and BeeEuros are credited back as EUR. Redemption happens only in the app.
- **Expiry and cash-out:** BeeEuros never expire. At year end the customer can convert
  the **whole** balance to EUR; partial conversion isn't allowed.
- **Joint accounts:** coins go to the main account holder, who alone can redeem them.
- Balances are kept to 2 decimals (cents).

## Success measure: incremental profit

- **Incremental profit** = margin from behaviour the programme caused − net BeeEuros paid.
- **Return per BeeEuro** = margin caused ÷ net BeeEuros paid. Above 1.0 means the BeeEuros pay for themselves.
- Margins, interchange rates and the partner-funded share of cashback are **labelled
  assumptions** (`analysis/config.py`, reasons in `docs/calibration_sources.md`).
- "Caused" needs a control group. The savings campaign has one (causal). Everything
  at programme level is **correlational** (an upper bound) until there is a permanent
  5% programme holdout (`docs/future_data_needs.md`).
- MAE stays the North Star for **engagement**; incremental profit says whether that
  engagement is worth what it costs.

## North Star: Monthly Active Earners (MAE)

**Definition:** the number of distinct registered BeeEuro members with at least one
qualifying earn event in a calendar month.

**Rules**
- Counts: any BeeEuro credit from a bank product, partner purchase or campaign, but only
  if the member was registered and not opted out on the action date.
- Excludes: redemptions, year-end conversion to EUR, manual goodwill credits, and
  earns where, within 30 days of the action date, **either** the ledger entry is
  reversed **or** the underlying purchase or product is refunded or cancelled. The
  second part also covers refunds that weren't clawed back because the earn had
  already been cashed out at year end.
- Date: the customer's action date, not the credit date (credits can arrive ~48h late).
- Month close: the figure is published at month end + 3 days, so late credits land. It
  uses the reversals, refunds and cancellations known at that moment. A **restated**
  MAE applies the full 30-day rule once it has passed, and the gap between the two
  is reported.
- Joint accounts: counted once, for the main account holder (who receives the coins).

**Companion ratio:** MAE rate = MAE ÷ registered members at month end.

**Guardrails** (MAE must not be pushed up with cheap giveaways):
- Cost per MAE = net BeeEuros issued ÷ MAE, where net issued = all earn credits
  (product, partner, campaign) + goodwill − reversals. Gross issued (before
  reversals) is shown alongside.
  Unrecovered refunds are already inside net issued (those earns were never
  reversed), so they're shown as a separate line within the cost, not added on top.
- Campaign incremental share = share of campaign earns caused by the campaign,
  measured against the campaign holdout. There is no programme-level holdout yet;
  `docs/future_data_needs.md` recommends a permanent 5% one that never receives offers.
- In-app redemption rate = BeeEuros spent in the app vs. left for year-end cash-out
- BeeEuro liability = outstanding unspent balance in €

**Input KPIs:** activation rate (registered → first earn), time to first earn,
earn → redeem conversion, repeat-earn rate.

## Synthetic data spec

- 40,000 customers, 18 months of activity (1 Jul 2024 – 31 Dec 2025).
- Tables (at minimum): customers, programme registrations, products held / opened,
  partners, partner transactions, BeeEuro ledger (earn, redeem, reversal, goodwill,
  year-end conversion), campaign assignment, app sessions.
- **Planted effects** (the analysis must recover these). The true values live in
  `data_gen/ground_truth.json` and, for the segment of each member,
  `data_gen/ground_truth_segments.parquet` next to it. **Both are read only by
  `data_gen/validate.py`**, never by the SQL or analysis code.
  - **Campaign:** "50 BE€ for opening a savings account". Randomised 80/20
    (treatment/holdout). True uplift +3 percentage points on the savings-account
    opening rate. The ground truth also records the expected 95% CI width of the
    uplift for each segment.
  - **4 hidden behavioural segments:** cash-out hoarders 20%, partner shoppers 25%,
    product collectors 15%, sleepers 40% of registered members. Each has its own
    earn, redeem and cash-out patterns.
  - **A funnel leak:** a clear drop between registration and first earn. About 17%
    of members earn within 120 days of registering, and about 60% have ever earned
    by the end of the 18 months. The sleeper share roughly equals the never-earn
    share (`validate.py` checks they're within 3pp).
- **Realistic noise and data-quality issues to plant:** duplicate events, late credits
  (up to ~48h, some across month end), reversed earns, joint accounts.
- **Calibrate to public benchmarks** and note them in `docs/calibration_sources.md`:
  about 17% of programme triers go on to earn within ~4 months (Erste Moneyback,
  Hungary, 2022), applied as "earn within 120 days of registration"; about 6% average
  cashback at partners (NatWest MyRewards, UK, 2022).

## Phases

All five phases are built (see *Status* below).

1. **Data generator** (`data_gen/`). Output: Parquet files in `data/raw/` (CSV copies
   with `--csv`), `ground_truth.json` and `ground_truth_segments.parquet`. Check: row
   counts, value ranges, business rules, planted effects present (`python -m data_gen.validate`).
2. **SQL models + KPI dictionary** (`sql/`, `docs/`). DuckDB, built by `python -m sql.build`
   in this order: staging → star schema (core) → data-quality checks (dq) → KPI views (kpi).
   dq runs before kpi because cost per MAE uses the unrecovered-refunds check. MAE first.
   Write `docs/kpi_dictionary.md` **before** the KPI SQL.
   Add `docs/data_quality.md` with checks for the planted issues. The checks must
   count the refunds that weren't clawed back because the earn had already been
   cashed out at year end, and treat them as a cost to the bank: a separate line
   within cost per MAE, which is already part of net issued.
   - Every KPI with a time window carries `window_complete` (and a `status` text);
     incomplete windows are shown as incomplete, never as poor performance.
   - Also built: the monthly BeeEuro liability roll-forward (`kpi_liability_rollforward`).
   - Validation found one control failure that wasn't planted: 13 ledger entries after
     opt-out (4 opted-out members credited 120 BE€). Documented in `docs/data_quality.md`;
     `validate.py --sql` expects exactly 13.
3. **Analyses** (`analysis/`, run with `python -m analysis.run_all`):
   - funnel and monthly cohort retention
   - campaign: naive vs. incremental conversion against the holdout, confidence
     intervals, **cost per incremental savings account** (all 50 BE€ payouts ÷ extra
     accounts the campaign caused), uplift model to find persuadable customers.
     The uplift model uses plain scikit-learn with a two-model (T-learner) approach:
     one model for treatment, one for holdout, uplift = difference in predicted
     probability. No scikit-uplift or causalml. **Logistic regression is the primary
     model** (the simpler baseline, fixed after the first run); gradient boosting is
     shown alongside, and top-20% results are always quoted as a range across both.
     Features come only from before the campaign start (1 Apr 2025).
   - segmentation: recover the 4 behavioural segments. A full-window segmentation
     describes members; a pre-campaign one is used for the campaign cuts.
   - profit framework (`analysis/profit.py`): incremental profit and return per
     BeeEuro, causal for the campaign, correlational (upper bound) at programme level.
   - check every result against the ground truth and report the gap. The analyses
     write their results to `analysis/results/` (and per-member files to
     `data/processed/analysis/`), and `validate.py --analysis` compares them with
     `ground_truth.json` / `ground_truth_segments.parquet`, writing `truth_gaps.md`.
4. **Power BI prep** (`powerbi/`, `python -m powerbi.export`). Star-schema CSVs (in
   `powerbi/data/`, git-ignored), DAX measures for MAE, MAE rate, the guardrails, the
   liability roll-forward and the profit measures (with two what-if parameters: value
   per savings account and partner-funded share), a model guide and
   `expected_values.csv` to check the report against. `dim_month` also holds Jan 2026
   (late credits only, `in_analysis_window = false`), which every month-based measure
   ignores. I build the report myself and save it as a **Power BI Project (.pbip)**.
5. **Story page** (`story/`, `python -m story.build`). A single self-contained HTML page
   (`story/index.html`), answer first, with 5 chapters, each ending with
   "What this means for the next BeeEuro":
   1. What does success look like? (KPI tree, MAE)
   2. Where do customers drop out? (funnel, cohorts)
   3. Did the campaign work? (holdout, uplift, cost per incremental account)
   4. Who are our customers? (segments)
   5. So what should we do? (4 recommendations)

   Plus `story/management_memo.md`: a one-page memo with the 4 recommendations.
   Every number comes from `analysis/results/` and the warehouse, never the ground truth.

## Rebuild and test

- `python -m pipeline` rebuilds everything from scratch and stops at the first failure:
  generate → validate → sql.build → validate --sql → analysis.run_all →
  validate --analysis → powerbi.export → story.build.
- `python -m pytest -q` runs every test (data generator, SQL, analyses, Power BI export, story,
  British spelling).

## Status

- **All five phases built.** Validation: raw data 90/90, warehouse vs truth 21/21,
  analyses vs truth 9/10 plus **one accepted failure**: segmentation matched accuracy
  on members who have ever earned is 66.3% against an 80% bar (ceiling 87.2%, because
  ~13% of members can't be told apart by design). It's reported as
  `ACCEPTED FAILURE: see analysis/README.md`; no other check may have that status.
- **Headline results:**
  - Funnel leak: 16.9% of members earn within 120 days; 60.2% have ever earned.
  - Campaign: +3.13pp (95% CI 2.13–4.02); 57.5% of payouts went to people who
    would have opened anyway; return per BE€ 0.88 (CI 0.60–1.13) at €100 per
    account; top 20% 0.87–1.22 across the two models.
  - Partner cashback is 91% of net BeeEuros issued; card fees cover ~4% of it, so it
    pays only if partners fund ≥96% (correlational).
  - Product offers: 1.47 per BE€ at the campaign's 42.5% incremental share
    (0.64–1.70 by product); 3.47 only as the all-caused upper bound (correlational).
- **Recommendations (story page and memo):** 1) renegotiate partner funding first, test
  any rate cut against a holdout; 2) don't repeat the savings campaign untargeted, test
  the top 20% with a holdout; 3) set up a permanent 5% programme holdout; 4) resize
  the travel insurance reward.
- **Not yet verified:** the DAX measures have only been checked through a pandas mirror
  of their logic; the first real Power BI build is the test.

## Repo structure

```
bee-bank-loyalty-lab/
├── CLAUDE.md
├── README.md
├── pipeline.py      # python -m pipeline: rebuild everything
├── pytest.ini       # test markers
├── .gitattributes   # leave line endings of the vendored JS and the story page alone
├── data_gen/   # Python: generator, validate.py, ground_truth.json + ground_truth_segments.parquet
├── data/       # raw/ and processed/ (git-ignored; rebuilt by the pipeline)
├── sql/        # DuckDB: staging → core (star schema) → dq (data-quality checks) → kpi (views)
├── analysis/   # funnel, cohorts, campaign + uplift, segmentation, profit; results/ = outputs
├── powerbi/    # export.py, DAX measures, model guide, expected_values.csv (data/ git-ignored)
├── story/      # build.py + facts.py → index.html (story page) + management_memo.md; vendor/ = Plotly bundle
├── tests/      # project-wide checks: British spelling in prose, exports and comments
└── docs/       # KPI dictionary, data quality, calibration sources and value assumptions, future data needs
```

## Tech stack

- Python 3.11+ (the venv runs 3.13), pandas or polars, numpy, DuckDB, scikit-learn,
  statsmodels. The uplift model is plain scikit-learn (T-learner); no scikit-uplift or causalml.
- Charts: Plotly. The story page inlines the Plotly basic partial bundle (plotly.js 4.1.1,
  vendored in `story/vendor/` with its MIT licence; it matches the pinned Python plotly 7.1.0).
  The cohort heatmap is an HTML table, so no other chart types are needed.
- Use a virtual environment and keep `requirements.txt` up to date (every package pinned;
  DuckDB is pinned exactly at 2.0.1 because 2.x changed the Python API).
