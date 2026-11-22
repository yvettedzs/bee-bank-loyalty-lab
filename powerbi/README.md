# Power BI prep (Phase 4): synthetic data

> **Synthetic data.** Bee Bank and BeeEuro (BE€) are fictional. 1 BE€ = €1. Every report page must show the
> `[Synthetic data label]` measure (for example in a card in the page footer).

```powershell
python -m powerbi.export     # -> powerbi/data/*.csv (git-ignored) + powerbi/expected_values.csv
python -m pytest powerbi/tests -q
```

| File | What it is | In git? |
|---|---|---|
| `data/*.csv` | Star schema, KPI helpers and profit tables (UTF-8, ISO dates, decimal point) | no (rebuild with the command above) |
| `measures.dax` | All DAX measures | yes |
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
| **Value per savings account** | 50 to 200, step 10 | 100 | `[Campaign return per BE€]`, `[Campaign incremental profit EUR]` |
| **Partner-funded share** | 0 to 1, step 0.05 (format as %) | 0.5 | `[Partner cashback return per BE€ (upper bound)]`. This is the assumption that decides whether partner cashback can pay; the break-even is `[Partner-funded share needed to break even]` (~96%) |

Name them exactly as above, so the `SELECTEDVALUE` calls in `measures.dax` find them.

## 5. Measures

Create a table `_Measures` and paste the measures from `measures.dax`. They follow `docs/kpi_dictionary.md`:
- North Star: `MAE`, `MAE restated`, `Restatement gap`, `Registered members`, `MAE rate`
- Cost: `Gross issued BE€`, `Reversals BE€`, `Net issued BE€`, `Unrecovered refunds BE€` (an *of which* line, never added on top), `Cost per MAE`
- Guardrails: `Campaign incremental share`, `In-app redemption rate` (+ `Is partial year`), `Liability closing BE€` and the `RF …` roll-forward lines with `RF check (must be 0)`
- Input KPIs: `Activation rate (120 days)`, `Median days to first earn`, `Earn to redeem (90 days)`, `Repeat-earn rate`
- Success measure: `Campaign return per BE€`, `Campaign incremental profit EUR`, `Campaign break-even value EUR`, `Partner cashback return per BE€ (upper bound)`, `Partner cashback incremental profit EUR (upper bound)`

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
