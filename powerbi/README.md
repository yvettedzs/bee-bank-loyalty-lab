# Power BI prep (Phase 4): synthetic data

> **Synthetic data.** Bee Bank and BeeEuro (BE€) are fictional. 1 BE€ = €1. Every report page must show the
> `[Synthetic data label]` measure (for example in a card in the page footer).

```powershell
python -m powerbi.export     # -> powerbi/data/*.csv (git-ignored), expected_values.csv, measures.tmdl, tmdl_names.md
python -m pytest powerbi/tests -q
```

**Open the finished project:** run `python -m pipeline` first (the CSVs in `powerbi/data/` are git-ignored), open `BeeBankLoyalty.pbip`, set the `DataFolder` parameter (Home → Transform data → Edit parameters) to your copy of `powerbi/data/`, and refresh.

| File | What it is | In git? |
|---|---|---|
| `data/*.csv` | Star schema, KPI helpers and profit tables (UTF-8, ISO dates, decimal point) | no (rebuild with the command above) |
| `measures.dax` | All 67 DAX measures: the **readable reference** | yes |
| `measures.tmdl` | The same 67 measures as TMDL measure blocks, to paste in TMDL view. **Generated** from `measures.dax`; don't edit by hand | yes |
| `tmdl_names.md` | Every table, column and what-if parameter the measures use: check them before clicking Apply | yes |
| `expected_values.csv` | The numbers your report must reproduce (from SQL and `analysis/`) | yes |
| `README.md` | This model guide | yes |

## 1. Save as a Power BI Project (.pbip), not .pbix

Use **File → Save as → Power BI project (*.pbip)**. A .pbip project is a folder of text files, so it can be reviewed and versioned in git; a .pbix is a binary.
Save it in this folder as `powerbi/BeeBankLoyalty.pbip`.

**Commit these:**
- `BeeBankLoyalty.pbip`
- `BeeBankLoyalty.Report/`: `definition.pbir` and the report definition (`report.json`, or the `definition/` folder if you use the enhanced report format), plus `StaticResources/` if present
- `BeeBankLoyalty.SemanticModel/`: `definition.pbism`, the model definition (`definition/*.tmdl` if TMDL is switched on, otherwise `model.bim`) and `diagramLayout.json`

**Don't commit** (Power BI Desktop writes a `.gitignore` for these; check that it's there):
- `**/.pbi/localSettings.json`: your local settings
- `**/.pbi/cache.abf`: the cached data, which can be large and is rebuilt from the CSVs

Tip: in Power Query, create a text parameter `DataFolder` that holds the path to `powerbi/data/`, and build every source from it.
That way the project doesn't carry your local path and works on another machine after changing one parameter.

## 2. Load the tables

Load every CSV in `data/` (Get data → Text/CSV, or Folder). In Power Query, set:
- `*_date_key` and `month_index` → Whole number
- `amount_*`, `*_be`, `*_eur`, rates and scores → Decimal number
- `*_ts` → Date/Time; `date`, `month_start`, `month_end`, `*_date` → Date
- `is_*`, `*_complete`, `opened_savings_in_window`, `received_payout` → True/False
- `treated` → Whole number (1 = treatment, 0 = holdout)
- Locale: English (decimal point)

Hide key columns in report view. Mark `dim_date` as the date table (column `date`).
Sort `dim_month[year_month]` by `month_index`, and `dim_date[year_month]` by `year_month_sort`.

## 3. Relationships (star schema)

| From (many) | To (one) | Active | Notes |
|---|---|---|---|
| `dim_date[year_month]` | `dim_month[year_month]` | yes | month attributes and incomplete-window flags reach dates. Filter by **dim_month** fields. Every date has a month: `dim_month` also holds **Jan 2026** (see below) |
| `fct_beeeuro_ledger[action_date_key]` | `dim_date[date_key]` | **yes** | MAE, issued, cost: by **action** date |
| `fct_beeeuro_ledger[credited_date_key]` | `dim_date[date_key]` | **no** | liability and roll-forward: by **credit** date, via `USERELATIONSHIP` in the measures |
| `fct_beeeuro_ledger[member_id]` | `dim_customer[customer_id]` | yes | |
| `fct_member_month[year_month]` | `dim_month[year_month]` | yes | registered members, repeat-earn |
| `fct_member_month[member_id]` | `dim_customer[customer_id]` | yes | |
| `fct_partner_transaction[txn_date_key]` | `dim_date[date_key]` | yes | |
| `fct_partner_transaction[member_id]` | `dim_customer[customer_id]` | yes | the main holder, also for joint-account purchases |
| `fct_partner_transaction[partner_id]` | `dim_partner[partner_id]` | yes | |
| `fct_product_opening[opened_date_key]` | `dim_date[date_key]` | yes | pre-programme openings have no matching date (expected) |
| `fct_product_opening[customer_id]` | `dim_customer[customer_id]` | yes | |
| `fct_product_opening[product_code]` | `dim_product[product_code]` | yes | |
| `fct_campaign_assignment[member_id]` | `dim_customer[customer_id]` | yes | |
| `fct_campaign_assignment[campaign_id]` | `dim_campaign[campaign_id]` | yes | |
| `kpi_liability_rollforward[year_month]` | `dim_month[year_month]` | yes | reference table, used to check the RF measures |

All relationships are single-direction (one → many). The `profit_*` tables, `column_labels` and `about_this_dataset` stay **disconnected**.

**Cohort KPIs** (activation, time to first earn, earn → redeem) use `dim_customer[registration_month]` or `dim_customer[first_earn_month]` as the axis.
No extra relationship is needed: the measures look up the incomplete-window flag in `dim_month`.

## 4. Two what-if parameters (Modeling → New parameter → Numeric range)

| Parameter | Range | Default | Drives |
|---|---|---|---|
| **Value per savings account** | 50 to 200, step 10 | 100 | `[Selected value per savings account]` → `[Campaign return per BE€]`, `[Campaign incremental profit EUR]` |
| **Partner-funded share** | 0 to 1, step 0.01 (format as %) | 0.5 | `[Selected partner-funded share]` → `[Partner cashback return per BE€ (upper bound)]`. This is the assumption that decides whether partner cashback can pay; the break-even is `[Partner-funded share needed to break even]` (~96%) |

Name them **exactly** as above. Each one creates a table and a column with that name (for example `'Value per savings account'[Value per savings account]`), which the `SELECTEDVALUE` calls in the measures read.
Power BI also adds its own measure to each parameter table (for example `Value per savings account Value`); leave it alone.
Our measures are called **`Selected value per savings account`** and **`Selected partner-funded share`**, so their names never clash with the parameter tables or columns.

## 5. Measures: paste them in TMDL view

TMDL view can't read plain DAX, so use `measures.tmdl`: it holds only measure blocks (no header), so you can paste the whole file.

**Before you click Apply,** these must already exist in the model, with exactly these names (the full list is in `tmdl_names.md`):
- every CSV table from `powerbi/data/` that the measures use, with its original file name as table name and its original column names
  - **Check the one-row tables:** Power Query may not promote the header row of a file with a single data row, leaving `Column1`, `Column2`, …
    `about_this_dataset` must have the columns `label`, `text`, `data_window` and `currency` (fix: Power Query → *Transform → Use first row as headers*), otherwise `[Synthetic data label]` fails on Apply.
- the **two what-if parameters** from section 4: `Value per savings account` and `Partner-funded share`

**Steps** (for a `_Measures` table created with **Home → Enter data**, which has `Column1`, a partition and an annotation):
1. Open **TMDL view** and drag the `_Measures` table from the Data pane into the editor. Power BI scripts it like this:
   ```
   createOrReplace

   	table _Measures
   		lineageTag: …

   		column Column1
   			…

   		partition _Measures = m
   			…

   		annotation PBI_ResultType = Table
   ```
2. Put the cursor on the empty line **right after `table _Measures` and its properties** (`lineageTag` and any other `name: value` lines directly under it), **before `column Column1`**.
3. Paste the whole of `measures.tmdl`. Each block starts with `measure '…' = ` at **the same indent as `column Column1`** (two tabs in TMDL view's script). Leave `Column1`, the partition and the annotation as they are.
4. Check the indent: the `measure` lines must line up exactly with `column Column1`. If your `column` line has a different number of tabs, regenerate the file with `python -m powerbi.tmdl --base-indent N` (N = that number) and paste again.
5. Click **Apply**. You should see 67 measures in `_Measures`, grouped in display folders (Labels and windows, North Star, Cost, Guardrails, Liability, Input KPIs, Profit). You can then hide `Column1`.
6. Check a few values against `expected_values.csv` (section 7).

`measures.dax` holds the same measures as plain DAX with comments: read it to understand a measure, but paste `measures.tmdl`. The measures follow `docs/kpi_dictionary.md`:
- North Star: `MAE`, `MAE restated`, `Restatement gap`, `Registered members`, `MAE rate`
- Cost: `Gross issued BE€`, `Reversals BE€`, `Net issued BE€`, `Unrecovered refunds BE€` (an *of which* line, never added on top), `Cost per MAE`
- Guardrails: `Campaign incremental share`, `In-app redemption rate` (+ `Is partial year`), `Liability closing BE€` and the `RF …` roll-forward lines with `RF check (must be 0)`
- Input KPIs: `Activation rate (120 days)`, `Median days to first earn`, `Earn to redeem (90 days)`, `Repeat-earn rate`
- Success measure: `Selected value per savings account`, `Campaign return per BE€`, `Campaign incremental profit EUR`, `Campaign break-even value EUR`, `Selected partner-funded share`, `Partner cashback return per BE€ (upper bound)`, `Partner cashback incremental profit EUR (upper bound)`

## 6. Rules for the report

- **January 2026 is outside the analysis window.** `dim_month` has 19 rows: the 18 analysis months plus Jan 2026, so that every `dim_date` row has a month.
  Jan 2026 holds only late credits for Dec 2025 actions (4,164.76 BE€ "in transit"): `in_analysis_window = FALSE`, every `…_complete` flag FALSE, and `mae_status` = "late credits only".
  Every month-based measure checks `[In analysis window]` and returns BLANK for it. The credit-date measures (liability, roll-forward) also stop at `[Data end]` (31 Dec 2025), so late credits never leak into a total.
  To hide the row from month axes, add a visual- or page-level filter `dim_month[in_analysis_window] = TRUE`.
- **Incomplete windows are not poor performance.** Windowed rates return BLANK when their window runs past 31 Dec 2025; `… to date` measures show the partial value.
  Use the `… window complete` measures for conditional formatting: grey or transparent bars, plus a legend item "incomplete". Power BI has no native hatching.
  Dec 2025 MAE is shown but flagged (`MAE status`).
- **Top 20% is always a range across both models.** Show the campaign measures for `is_top_20pct_logistic` **and** `is_top_20pct_gradient_boosting`
  (85–118 € per incremental account; return per BE€ 0.87–1.22 at 100 € per account). Never show one model alone.
- **Causal vs correlational.** Only the campaign is causal. Partner-cashback, product and segment profit results are correlational upper bounds.
  Show their `evidence` text, which points to the 5% programme holdout (`docs/future_data_needs.md`) as the way to make them causal.
- **Modelled columns** carry labels (`column_labels.csv`). Show them in tooltips or column descriptions:
  - `dim_customer[segment_descriptive]`: modelled, **descriptive only, not for targeting individuals** (66.3% accuracy on members who have ever earned)
  - `dim_customer[segment_precampaign]`: modelled, segments from features before 1 Apr 2025, used for the campaign cuts
  - `fct_campaign_assignment[uplift_score_*]`, `[uplift_decile_primary]`, `[is_top_20pct_*]`: modelled
  - `fct_partner_transaction[interchange_eur]`, `dim_product[assumed_first_year_margin_eur]`: assumption-based (`docs/calibration_sources.md`)
- **Assumptions** are in the `profit_assumptions` table: show it on the profit page.

## 7. Check your report

`expected_values.csv` lists, for every month, cohort or scenario, the value each measure must show (`measure`, `period`, `scenario`, `value`, `source`).
Profit values are at the what-if defaults (100 € per account, 50% partner-funded) and, for the campaign, also at 50, 150 and 200 €.
`powerbi/tests` recomputes these values from the exported tables, following the logic in `measures.dax`, so any difference in your report points to the model setup, not the data.
