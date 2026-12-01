# Bee Bank Loyalty Lab

> **Synthetic data.** Bee Bank, BeeEuro (BE€) and every partner are fictional. All data is generated with a fixed seed.

**The business question: where should the next BeeEuro go?** Bee Bank gives out ~€1.8M a year in BeeEuros.
Which customers, actions and offers should that money go to, so that each BeeEuro produces behaviour the bank wouldn't have got without it?

A portfolio project showing the work of a loyalty-programme data analyst:
KPI design (North Star: Monthly Active Earners), funnel and cohort analysis, campaign measurement against a randomised holdout,
uplift modelling, segmentation, a profit framework (return per BeeEuro), and data prepared for Power BI.

**Start here:** read the [story page](https://yvettedzs.github.io/bee-bank-loyalty-lab/story/) online (source: [`story/index.html`](story/index.html)), or read the one-page management memo ([Markdown](story/management_memo.md), [PDF](story/management_memo.pdf)). Power BI report: [PDF export](powerbi/BeeBankLoyalty_report.pdf) (6 pages). Tables that scroll in Power BI (liability roll-forward, cohort heatmap) are cut off in the PDF; the full versions are in the .pbip.

The memo PDF isn't rebuilt by the pipeline: after the memo changes, run `python -m story.memo_pdf` (needs Microsoft Edge; it warns if the memo no longer fits on one page).

## Rebuild everything

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pipeline
```

`python -m pipeline` runs every step in order and stops at the first failure:

| Step | Command | Output |
|---|---|---|
| 1 | `python -m data_gen.generate` | synthetic raw data in `data/raw/`, ground truth in `data_gen/` |
| 2 | `python -m data_gen.validate` | 90 checks on the raw data |
| 3 | `python -m sql.build` | DuckDB warehouse `data/processed/bee_bank.duckdb` |
| 4 | `python -m data_gen.validate --sql` | warehouse vs ground truth |
| 5 | `python -m analysis.run_all` | analyses in `analysis/results/` |
| 6 | `python -m data_gen.validate --analysis` | results vs ground truth (`analysis/results/truth_gaps.md`; one accepted failure) |
| 7 | `python -m powerbi.export` | Power BI tables in `powerbi/data/` + `powerbi/expected_values.csv` |
| 8 | `python -m story.build` | [story page](story/index.html) (one self-contained HTML file) + [management memo](story/management_memo.md) |

Tests: `python -m pytest -q` (data generator, SQL, analyses, Power BI export, story page).

**To open the Power BI project** (`powerbi/BeeBankLoyalty.pbip`): first run `python -m pipeline`, because the CSVs in `powerbi/data/` aren't in the repo. Then, in Power BI Desktop, set the `DataFolder` parameter (Home → Transform data → Edit parameters) to your copy of `powerbi/data/` and refresh.

## Where to look

| Folder | What's in it |
|---|---|
| `data_gen/` | Generator, `validate.py`, ground truth (read only by `validate.py`) |
| `sql/` | DuckDB: staging → star schema → data-quality checks → KPI views |
| `analysis/` | Funnel, cohorts, campaign + uplift model, segmentation, profit framework ([README](analysis/README.md)) |
| `powerbi/` | DAX measures, model guide and expected values ([README](powerbi/README.md)) |
| `docs/` | [KPI dictionary](docs/kpi_dictionary.md), [data quality](docs/data_quality.md), [calibration sources and value assumptions](docs/calibration_sources.md), [future data needs](docs/future_data_needs.md) |
| `story/` | Story page and management memo, built from the analysis results (`build.py`, `facts.py`); Plotly basic bundle vendored in `story/vendor/` (MIT licence) |

## Headline findings (synthetic data)

- **Funnel leak:** only 16.9% of members earn within 120 days of registering; 60.2% of all members have ever earned.
- **Campaign:** "50 BE€ for a savings account" raised openings by +3.13pp (95% CI 2.13 to 4.02), but 57.5% of payouts went to people who would have opened anyway.
  At an assumed €100 first-year margin per account, the campaign returned €0.88 per BE€. Targeting the top 20% by predicted uplift gives €0.87–1.22 per BE€, depending on the model.
- **Partner cashback can't pay through interchange:** interchange (~0.2%) covers only ~4% of cashback (~6%), so partners would have to fund at least ~96% of it.
  This is a correlational result: a permanent 5% programme holdout would make it causal.
