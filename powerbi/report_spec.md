# Power BI report spec: page by page (synthetic data)

> **Synthetic data.** Bee Bank, BeeEuro (BE€) and every partner are fictional. 1 BE€ = €1.

This spec mirrors the story page (`story/index.html`) in Power BI. It uses **only what is already in the model**:
the 67 measures in `_Measures` (exact names from `measures.tmdl`), the exported tables and columns (`tmdl_names.md` and the CSV headers in `powerbi/data/`),
and the two what-if parameters. Where the story shows something the model doesn't have, it's listed under **Not in the model yet** at the end, not invented.

Pages: 1 Overview · 2 MAE and cost · 3 Funnel · 4 Campaign · 5 Segments · 6 Profit and recommendations.
Keep the existing pages ("Page 1", "Check" … "Check 4") as **hidden** check pages.

---

## 0. Conventions (every page)

### Grid
Canvas **1920 × 1080**, **12 columns × 8 rows**, one cell = **160 × 135 px**.
Positions are written `C<from>–<to> · R<from>–<to>`, with pixels `(x, y, w, h)`: x = (C−1)·160, y = (R−1)·135, w = columns·160, h = rows·135.
Leave a 10 px inner margin inside each cell block.

### Fixed elements on every page
| Element | Position | Content |
|---|---|---|
| Page title (text box) | C1–9 · R1 (0, 0, 1440, 135) | the page name (small) and the **takeaway title** below it (large, static text as given per page) |
| Synthetic-data banner (card) | C10–12 · R1 (1440, 0, 480, 135) | measure **`[Synthetic data label]`**, dark background `#0b0b0b`, white text. Never hide it. |
| Footer (text box) | C1–12 · R8 or the part of R8 that's free (see page) | the evidence labels for the page (below), plus "SYNTHETIC DATA · definitions: docs/kpi_dictionary.md · assumptions: docs/calibration_sources.md" |

### Evidence labels (text boxes, use the exact wording)
- **Causal** (green text `#0b5a2a` on `#e3f3e8`): "causal: randomised holdout"
- **Correlational** (amber text `#7a4a00` on `#fdf1dc`): "correlational upper bound: a 5% programme holdout would make it causal (docs/future_data_needs.md)"
- **Modelled** (violet text `#3c2f8f` on `#ebe9fb`): "modelled: descriptive only, not for targeting individuals (66.3% matched accuracy on members who have ever earned)"

Put the label directly under the title of the visual it applies to, never only in the footer.

### Colours (the story page's palette)
| Role | Hex | Use |
|---|---|---|
| Series 1 (blue) | `#2a78d6` | the main series; logistic model |
| Series 2 (orange) | `#eb6834` | second series; gradient-boosting model |
| Series 3 (aqua) | `#1baf7a` | third series only (Campaign page, "Everyone" line). **Aqua is below 3:1 contrast on the light background: every visual that uses aqua must have data labels switched on.** |
| Incomplete | `#a8a69e` | points, bars or cells whose window is incomplete |
| Context grey | `#898781` | holdout bars, upper-bound bars, reference lines |
| Gridlines | `#e1e0d9` | solid, never dashed |

Set these in *Design → Customise theme → Colours → Data colours (Colour 1–3)*: blue, orange, aqua.

### Incomplete windows
Never show an incomplete value as a normal value. Use conditional formatting with **Field value** or **Rules** on the flag measures:
`[MAE published window complete]`, `[MAE restated window complete]`, `[Unrecovered refunds window complete]`, `[Activation window complete]`,
`[Time to first earn window complete]`, `[Earn to redeem window complete]`, `[Is partial year]`. FALSE → colour `#a8a69e`, and a data label or tooltip that says "incomplete".
Windowed rates (`[Activation rate (120 days)]`, `[Earn to redeem (90 days)]`, `[Repeat-earn rate]`) are already BLANK when incomplete.

### Filters used on several pages
- **Analysis window:** page-level filter `dim_month[in_analysis_window]` = True on every page that has `dim_month[year_month]` on an axis (pages 2 and 3). It hides January 2026 (late credits only).
- **Windowed measures need one month or one cohort.** `[Repeat-earn rate]`, `[Activation rate (120 days)]` and `[Earn to redeem (90 days)]` return BLANK when several months or cohorts are in context. Cards that show them carry a visual-level filter to one complete period, as given per page.

### What-if parameters
- `'Value per savings account'[Value per savings account]`: default **100**. Slicer on page 4 only.
- `'Partner-funded share'[Partner-funded share]`: default **0.5**. Slicer on page 6 only.

**Don't sync** these slicers to other pages, so pages 1, 2 and 5 always show the base case (€100 per account, 50% partner-funded).

### Static numbers
Takeaway titles are static text. **KPI cards always use a measure where one exists.**
Static text is used only for figures no measure produces (CI ranges, the two-model range, a few shares), and each one names its source: an `expected_values.csv` line (`ev:LINE`), or, where that file has no row, the exported table or analysis file it comes from.

---

## Page 1 · Overview

**Takeaway title (static):** "Where should the next BeeEuro go?"

| # | Visual | Position | Fields and measures | Check value |
|---|---|---|---|---|
| 1.1 | Text box: the answer | C1–12 · R2–3 (0, 135, 1920, 270) | Static: "Into product offers and targeted campaigns, not into partner cashback paid for by the bank. Partner cashback takes 91% of BeeEuros but earns back only €0.04–0.07 per BeeEuro in card fees, so it pays only if partners fund about 96% of it. Product offers look like better value **(correlational: €1.47 per BE€ at the campaign's 42.5% incremental share, 0.64–1.70 by product)**, and the savings campaign may pay if it's targeted: a claim to test with a holdout, not yet a fact." | 0.04 / 0.07 ev:365 / ev:367 · 1.47 ev:374 · 42.5% ev:345 · 0.64 ev:387 · 1.70 ev:381 · 96% and 91%: see 1.2 and 6.6 |
| 1.2 | 100% stacked bar: "Where net BeeEuros go" | C1–3 · R4–5 (0, 405, 480, 270) | Legend `fct_beeeuro_ledger[earn_category]`, values `[Net issued BE€]`, data labels on (percent). Visual-level filter `earn_category` is not blank. Colours: `earn_partner` blue, others grey | partner = **91.4%** (1,742,633.59 of 1,906,463.59 BE€; no `expected_values.csv` row, source `story/facts.json`) |
| 1.3 | Card + text box: partner cashback return | C4–6 · R4–5 (480, 405, 480, 270) | Card `[Partner cashback return per BE€ (upper bound)]` (base case 50% → 0.071). Static text under it: "€0.04–0.07 back per BeeEuro (partners fund 0–50%)". **Correlational** label | 0.0712 ev:367 · range ev:365, ev:367 |
| 1.4 | Card + card: campaign as run | C7–9 · R4–5 (960, 405, 480, 270) | Card `[Campaign return per BE€]` (base case €100 per account). Second card: 95% CI from `profit_campaign[ci95_low_return]` and `profit_campaign[ci95_high_return]` (aggregation *First*), visual-level filter `profit_campaign[scenario]` = `all_targeted`, shown as "CI 0.60–1.13". **Causal** label | 0.878 ev:347 · CI 0.5989–1.129 (`profit_campaign`, row `all_targeted`) |
| 1.5 | Two cards + text box: top 20% | C10–12 · R4–5 (1440, 405, 480, 270) | Two cards `[Campaign return per BE€]`: one with visual-level filter `fct_campaign_assignment[is_top_20pct_logistic]` = True, labelled "logistic (primary)"; one with `fct_campaign_assignment[is_top_20pct_gradient_boosting]` = True, labelled "gradient boosting". Static text: "€0.87–1.22 back per BeeEuro if the top 20% were targeted, range across two models". **Causal** label | 1.2166 ev:350 · 0.8705 ev:353 |
| 1.6 | Page navigator (buttons) | C1–12 · R6 (0, 675, 1920, 135) | Buttons to pages 2–6 | — |
| 1.7 | Text box: "How to read this report" | C1–12 · R7 (0, 810, 1920, 135) | Static: the three evidence labels with one line each; "Base case: €100 per new savings account, partners fund 50% of cashback (both are assumptions)." | — |
| — | Footer | C1–12 · R8 | conventions footer | — |

**Slicers:** none (base case only).

---

## Page 2 · MAE and cost

**Takeaway title (static):** "MAE grew to about 8,000 active earners a month by mid-2025 (peak 8,358 in 2025-07); since late 2024 each active earner has cost 18–20 BE€ a month"
**Page-level filter:** `dim_month[in_analysis_window]` = True.

| # | Visual | Position | Fields and measures | Check value |
|---|---|---|---|---|
| 2.1 | Card (KPI tree, North Star) | C1–2 · R2 (0, 135, 320, 135) | `[MAE]`, visual-level filter `dim_month[year_month]` = 2025-11 (latest final month) | 7,863 ev:66 |
| 2.2 | Card | C3–4 · R2 (320, 135, 320, 135) | `[MAE rate]`, filter `dim_month[year_month]` = 2025-11 | 35.1% ev:69 |
| 2.3 | Card (guardrail) | C5–6 · R2 (640, 135, 320, 135) | `[Cost per MAE]`, filter `dim_month[year_month]` = 2025-11 | 18.07 ev:158 |
| 2.4 | Card (guardrail) | C7–8 · R2 (960, 135, 320, 135) | `[Campaign incremental share]`. **Causal** label | 42.5% ev:345 |
| 2.5 | Card (guardrail) | C9–10 · R2 (1280, 135, 320, 135) | `[In-app redemption rate]`, filter `dim_month[year]` = 2025 | 76.9% ev:298 |
| 2.6 | Card (guardrail) | C11–12 · R2 (1600, 135, 320, 135) | `[Liability closing BE€]`, filter `dim_month[year_month]` = 2025-12 | 273,187.39 ev:296 |
| 2.7 | Line chart: MAE | C1–6 · R3–5 (0, 270, 960, 405) | X `dim_month[year_month]`, Y `[MAE]`. Tooltips `[MAE restated]`, `[Restatement gap]`, `[MAE status]`. Markers on; marker colour by rule on `[MAE published window complete]` (FALSE → `#a8a69e`), data label "incomplete" on 2025-12 | 2025-07 = 8,358 · 2025-11 = 7,863 ev:66 · 2025-12 = 7,859 (incomplete) ev:70 |
| 2.8 | Line chart: cost per MAE | C7–12 · R3–5 (960, 270, 960, 405) | X `dim_month[year_month]`, Y `[Cost per MAE]`. Tooltips `[Gross issued BE€]`, `[Reversals BE€]`, `[Net issued BE€]`, `[Unrecovered refunds BE€]`, `[Unrecovered refunds window complete]`. Incomplete rule on `[MAE published window complete]` | 2025-11 = 18.07 ev:158 · 2025-12 = 17.79 (incomplete) ev:163 |
| 2.9 | Matrix: liability roll-forward | C1–8 · R6–7 (0, 675, 1280, 270) | Rows `dim_month[year_month]`. Values `[Liability opening BE€]`, `[RF earns BE€]`, `[RF goodwill BE€]`, `[RF redemptions BE€]`, `[RF reversals BE€]`, `[RF conversions BE€]`, `[Liability closing BE€]`, `[RF check (must be 0)]`. Conditional format: `[RF check (must be 0)]` ≠ 0 → red text | closing 2025-12 = 273,187.39 ev:296 · `RF check` = 0.00 in every row |
| 2.10 | Slicer: months | C10–12 · R6 (1440, 675, 480, 135) | `dim_month[year_month]`, between/list; scopes 2.7–2.9 only (edit interactions: no effect on 2.1–2.6) | — |
| — | Footer | C1–12 · R8 | "MAE measures engagement; incremental profit measures whether it pays." + conventions footer | — |

---

## Page 3 · Funnel

**Takeaway title (static):** "Only 1 in 6 members (16.9%) earns within 4 months of joining, the biggest drop in the funnel"
**Page-level filter:** `dim_month[in_analysis_window]` = True.

| # | Visual | Position | Fields and measures | Check value |
|---|---|---|---|---|
| 3.1 | Card | C1–3 · R2 (0, 135, 480, 135) | `[Activation rate (120 days) to date]`, visual-level filter `dim_customer[registration_month]` on or before 2025-08 (complete 120-day windows) | 16.9% (`analysis/results/results.json`, `funnel.earn_within_120d_share` = 0.1692; no ev row) |
| 3.2 | Card | C4–6 · R2 (480, 135, 480, 135) | `[Ever earned share to date]` (all members) | 60.2% (`results.json`, `funnel.ever_earned_share`; no ev row) |
| 3.3 | Card | C7–9 · R2 (960, 135, 480, 135) | `[Median days to first earn]` | 168 days (`results.json`, `funnel.median_days_to_first_earn`; no ev row) |
| 3.4 | Card | C10–12 · R2 (1440, 135, 480, 135) | `[Repeat-earn rate]`, visual-level filter `dim_month[year_month]` = 2025-11 | 84.8% ev:344 |
| 3.5 | Stacked column chart: activation by cohort | C1–6 · R3–5 (0, 270, 960, 405) | X `dim_customer[registration_month]`, Y `[Activation rate (120 days)]`; tooltip `[Activation rate (120 days) to date]`, `[Cohort size]`. Visual-level filter `dim_customer[is_member]` = True. Cohorts from 2025-09 are BLANK: add `[Activation incomplete (to date)]` as a second series in `#a8a69e`, named "incomplete (to date)" (it is BLANK wherever the window is complete, so each cohort has one column) | 2024-07 = 17.1% ev:299 · 2025-08 = 14.4% ev:312 |
| 3.6 | Stacked column chart: earn → redeem by first-earn month | C7–12 · R3–5 (960, 270, 960, 405) | X `dim_customer[first_earn_month]`, Y `[Earn to redeem (90 days)]`; second series `[Earn to redeem incomplete (to date)]` in `#a8a69e` ("incomplete (to date)"; BLANK wherever the window is complete); tooltip `[Earners]` | 2024-07 = 57.5% ev:313 · 2025-09 = 49.9% ev:327 |
| 3.7 | Matrix: cohort activity | C1–8 · R6–7 (0, 675, 1280, 270) | Rows `dim_customer[registration_month]`, columns `dim_month[year_month]`, values `[MAE]` (active earners of that cohort in that month). Background colour: gradient, single hue (white → `#2a78d6`). Row subtotals off | read-only pattern: cohorts fill in diagonally; see *Not in the model yet* for the rate version |
| 3.8 | Line chart: repeat-earn | C9–12 · R6–7 (1280, 675, 640, 270) | X `dim_month[year_month]`, Y `[Repeat-earn rate]` (2025-12 is BLANK: next month not in the data) | 2024-07 = 36.2% ev:328 · 2025-11 = 84.8% ev:344 |
| — | Footer | C1–12 · R8 | "Rates whose window runs past 31 Dec 2025 are shown as incomplete, not as poor performance." + conventions footer | — |

**Slicers:** none.

---

## Page 4 · Campaign

**Takeaway title (static):** "The offer raised savings openings by 3.1 points (95% CI 2.1 to 4.0), but 57.5% of the payouts went to people who would have opened anyway"
(3.13 ev:346 · CI 2.13–4.02 and 57.5% from `analysis/results/results.json`, `campaign.uplift_ci95_pp` and `campaign.share_of_payouts_to_people_who_would_have_opened_anyway`; no ev rows)
**Label under the title:** **Causal**, plus "Top 20% is always shown for both uplift models."

| # | Visual | Position | Fields and measures | Check value |
|---|---|---|---|---|
| 4.1 | Card | C1–2 · R2 (0, 135, 320, 135) | `[Campaign opening rate treatment]` | 7.37% (`profit_campaign` / `results.json`) |
| 4.2 | Card | C3–4 · R2 (320, 135, 320, 135) | `[Campaign opening rate holdout]` | 4.24% |
| 4.3 | Card | C5–6 · R2 (640, 135, 320, 135) | `[Campaign uplift pp]` | 3.13 ev:346 |
| 4.4 | Card | C7–8 · R2 (960, 135, 320, 135) | `[Campaign incremental accounts]` | 313 (`profit_campaign`, `all_targeted`) |
| 4.5 | Card | C9–10 · R2 (1280, 135, 320, 135) | `[Campaign incremental share]` | 42.5% ev:345 |
| 4.6 | Card | C11–12 · R2 (1600, 135, 320, 135) | `[Cost per incremental account]` | €117.73 (`profit_campaign`, `all_targeted`, `gross_cost_per_incremental_account_eur`) |
| 4.7 | Clustered column: opening rates | C1–3 · R3–5 (0, 270, 480, 405) | Values `[Campaign opening rate treatment]` (blue), `[Campaign opening rate holdout]` (grey `#898781`); data labels on | 7.37% / 4.24% |
| 4.8 | Multi-row card: "Everyone (as run)" | C4–6 · R3–5 (480, 270, 480, 405) | `[Cost per incremental account]`, `[Campaign return per BE€]`, `[Campaign incremental profit EUR]`, `[Campaign break-even value EUR]`, `[Campaign uplift pp]`. No filter | see check table below |
| 4.9 | Multi-row card: "Top 20%, logistic (primary)" | C7–9 · R3–5 (960, 270, 480, 405) | same five measures; visual-level filter `fct_campaign_assignment[is_top_20pct_logistic]` = True | see check table below |
| 4.10 | Multi-row card: "Top 20%, gradient boosting" | C10–12 · R3–5 (1440, 270, 480, 405) | same five measures; visual-level filter `fct_campaign_assignment[is_top_20pct_gradient_boosting]` = True | see check table below |
| 4.11 | Line chart: account-value sensitivity | C1–6 · R6–7 (0, 675, 960, 270) | Table `profit_campaign_value_sensitivity`: X `value_per_account_eur`, Y `return_per_be` (Sum), legend `scenario`. Colours: `all_targeted` **aqua** (so **data labels on**), `top_20pct_logistic` blue, `top_20pct_gradient_boosting` orange. Constant line Y = 1 "break-even" in `#898781`. Title tooltip: "the value per account is an assumption" | €50 → 0.439 / 0.6083 / 0.4352 ev:356, ev:359, ev:362 · €200 → 1.756 / 2.4332 / 1.741 ev:358, ev:361, ev:364 |
| 4.12 | Column chart: uplift by decile | C7–12 · R6–7 (960, 675, 960, 270) | X `fct_campaign_assignment[uplift_decile_primary]` (1 = highest predicted uplift), Y `[Campaign uplift pp]`; tooltip `[Campaign treated]`, `[Campaign holdout]`. Note on the visual: "logistic (primary) model; noisy: ~250 holdout members per decile" | no reference value; expect higher uplift in the low deciles |
| 4.13 | Slicer: value per account | C10–12 · R8 (1440, 945, 480, 135) | `'Value per savings account'[Value per savings account]`, single select, default 100 | affects `[Campaign return per BE€]`, `[Campaign incremental profit EUR]` in 4.8–4.10 |
| — | Footer | C1–9 · R8 (0, 945, 1440, 135) | Causal label + "The two models disagree, so the gain from targeting is a claim to test, not a fact." | — |

**Check table for the top-20% filtered views (value per account = 100, the default).** These confirm the measures work under the filter.

| Measure | Everyone (4.8) | Top 20%, logistic (4.9) | Top 20%, gradient boosting (4.10) |
|---|---|---|---|
| `[Cost per incremental account]` | €117.73 | **€85.44** | **€117.79** |
| `[Campaign return per BE€]` | 0.878 (ev:347) | **1.2166** (ev:350) | **0.8705** (ev:353) |
| `[Campaign incremental profit EUR]` | −4,350.00 (ev:348) | 2,198.55 (ev:351) | −1,275.73 (ev:354) |
| `[Campaign break-even value EUR]` | 113.90 (ev:349) | 82.20 (ev:352) | 114.88 (ev:355) |
| `[Campaign uplift pp]` | 3.13 (ev:346) | 6.12 | 4.31 |

The cost-per-incremental-account and uplift values for the filtered views aren't rows in `expected_values.csv`. They come from the exported table `profit_campaign` (rows `top_20pct_logistic` and `top_20pct_gradient_boosting`, columns `gross_cost_per_incremental_account_eur` and `uplift_pp`), so you can show that table on a hidden check page to compare.

---

## Page 5 · Segments

**Takeaway title (static):** "4 in 10 members are sleepers, almost none of whom have ever earned; partner shoppers get 52% of the BeeEuros the bank pays, but return only €0.07 per BeeEuro"
(52% = 542,497.20 of 1,035,147 bank-paid BE€ from `profit_by_segment[bank_paid_be]`; 0.07 ev:377)

| # | Visual | Position | Fields and measures | Check value |
|---|---|---|---|---|
| 5.1 | Bar chart: segment shares | C1–6 · R2–4 (0, 135, 960, 405) | Y `dim_customer[segment_descriptive]`, X `[Cohort size]` with *Show value as → Percent of grand total*; data labels on; visual-level filter `segment_descriptive` is not blank. **Modelled** label | sleepers 40%, partner shoppers 29%, hoarders 16%, collectors 15% (`analysis/results/segment_profiles.csv`, column `share`; no ev rows) |
| 5.2 | Bar chart: return by segment | C7–12 · R2–4 (960, 135, 960, 405) | Table `profit_by_segment`: Y `segment`, X `return_per_be_upper_bound` (Sum); tooltips `bank_paid_be_per_member`, `bank_paid_be`, `evidence`. Constant line X = 1 "break-even". **Correlational** label, plus "campaign accounts counted at the measured 42.5% incremental share" | hoarders 0.5408 ev:376 · shoppers 0.0708 ev:377 · collectors 1.232 ev:378 · sleepers 1.0731 ev:379 |
| 5.3 | Bar chart: uplift by pre-campaign segment | C1–6 · R5–7 (0, 540, 960, 405) | Y `dim_customer[segment_precampaign]`, X `[Campaign uplift pp]`; tooltips `[Campaign treated]`, `[Campaign holdout]`. Constant line X = 3.13 "overall". **Causal** label + "Segments use data from before 1 Apr 2025 only." Static text with the CIs: "95% CI: sleepers −0.0 to 2.4 · partner shoppers 1.5 to 6.0 · hoarders 2.9 to 7.1 · collectors 1.6 to 10.5" | sleepers 1.30 · shoppers 4.01 · hoarders 5.21 · collectors 6.67 (`analysis/results/uplift_by_pre_campaign_segment.csv`, `uplift_pp`, `ci_low_pp`, `ci_high_pp`; no ev rows) |
| 5.4 | Table: segment behaviour | C7–12 · R5–7 (960, 540, 960, 405) | `dim_customer[segment_descriptive]`, `[Cohort size]`, `[Ever earned share to date]`, `[Redeemed BE€]`, `[Converted BE€]`, `[In-app redemption rate]`. **Modelled** label | no reference values; expect hoarders with the lowest `[In-app redemption rate]` and sleepers with the lowest `[Ever earned share to date]` |
| — | Footer | C1–12 · R8 | "Segments describe the member base; they are not a list for targeting individuals." + conventions footer | — |

**Slicers:** none.

---

## Page 6 · Profit and recommendations

**Takeaway title (static):** "Product offers look like the best value per BeeEuro; partner cashback returns almost nothing and pays only if partners fund about 96% of it"

| # | Visual | Position | Fields and measures | Check value |
|---|---|---|---|---|
| 6.1 | Bar chart: return by earn type | C1–6 · R2–4 (0, 135, 960, 405) | Table `profit_by_earn_type`: Y `earn_type`, X `return_per_be` (Sum); data labels on; tooltip `evidence`, `net_bank_paid_be`. Bar colours: "Product offers (borrowed campaign share)" blue, **"Product offers (upper bound)" grey `#898781`** with data label "upper bound only", others blue. Constant line X = 1 "break-even". Labels: **Correlational** for product offers and partner cashback, **Causal** for the savings campaign | campaign 0.878 ev:371 · partner 0.0712 ev:372 · products adjusted 1.4726 ev:374 · products upper bound 3.4674 ev:373 · goodwill 0 ev:375 |
| 6.2 | Line chart: partner-funded share | C7–12 · R2–4 (960, 135, 960, 405) | X `'Partner-funded share'[Partner-funded share]`, Y `[Partner cashback return per BE€ (upper bound)]`; Y axis 0 to 2. Constant line Y = 1 "break-even". Parameter step 0.01, so the line crosses break-even between 96% and 97% (exact break-even 96.4%, card 6.6). **Correlational** label + revenue caveat: "only card fees counted; main-account, deposit and retention benefits not modelled" | 0% → 0.0356 ev:365 · 50% → 0.0712 ev:367 · 100% → BLANK ev:369 |
| 6.3 | Card | C1–3 · R5 (0, 540, 480, 135) | `[Interchange EUR]` | 62,009.18 (`profit_partner_cashback[interchange_eur]`) |
| 6.4 | Card | C4–6 · R5 (480, 540, 480, 135) | `[Partner cashback bank-paid BE€]` (follows the slicer) | 871,316.80 at 50% (1,742,633.59 × 0.5 = 871,316.795, rounded; the CSV shows 871,316.79) (`profit_partner_cashback`, row `partner_funded_share` = 0.5) |
| 6.5 | Card | C7–9 · R5 (960, 540, 480, 135) | `[Partner cashback incremental profit EUR (upper bound)]` (follows the slicer) | −809,307.61 at 50% ev:368 |
| 6.6 | Card | C10–12 · R5 (1440, 540, 480, 135) | `[Partner-funded share needed to break even]` | 96.4% (`results.json`, `profit.finding_interchange_vs_cashback.partner_funded_share_needed_to_break_even`; no ev row) |
| 6.7 | Text boxes: four recommendations (2 × 2) | C1–8 · R6–7 (0, 675, 1280, 270), each 640 × 135 | Static, with their labels: **1** "Renegotiate partner funding first; test any rate cut against a holdout" (Correlational) · **2** "Don't repeat the savings campaign untargeted; test the top 20% with a holdout" (Causal) · **3** "Set up a permanent 5% programme holdout" · **4** "Resize the travel insurance reward: 10 BE€ against a €15 margin returns 0.64" (Correlational) | 0.04–0.07 ev:365, ev:367 · 0.878 ev:347 · 0.87–1.22 ev:353, ev:350 · travel 0.6371 ev:387 |
| 6.8 | Table: value assumptions | C9–12 · R6–7 (1280, 675, 640, 270) | Table `profit_assumptions`: `assumption`, `value` (format 0.000, so the interchange rates don't round to 0.00), `unit`; no `status` column, visual title "Value assumptions (not data)" instead | 9 rows; interchange debit 0.002 and credit 0.003 |
| 6.9 | Slicer: partner-funded share | C10–12 · R8 (1440, 945, 480, 135) | `'Partner-funded share'[Partner-funded share]`, single select, default 0.5, formatted as % | drives 6.4, 6.5 |
| — | Footer | C1–9 · R8 (0, 945, 1440, 135) | Correlational label + causal label + conventions footer | — |

Under 6.9: edit interactions 6.9 → 6.2 = None, so the curve stays whole.

**Optional:** a tooltip page with table `profit_product_rewards` (visual-level filter `is_base_margin` = True): `product_code`, `incrementality_case`, `return_per_be`, `break_even_margin_eur`, for hovering over the product-offer bars in 6.1 (ev:380–387).

---

## Not in the model yet

These story-page elements have no measure or exported column. Each is either replaced above or left out:

| Story element | Status in this spec | What it would need |
|---|---|---|
| 95% CIs (Wilson) on treatment and holdout rates | left out of 4.7 | upper/lower CI measures for the error bars |
| CI of the overall uplift (2.13–4.02) | static text in the page 4 title | a CI measure or an exported value |
| Uplift CIs by pre-campaign segment | static text in 5.3 | `uplift_by_pre_campaign_segment.csv` exported to `powerbi/data/` |
| Targeting curve by depth (5%–100%, both models) | replaced by uplift by decile (4.12, primary model only) | `uplift_by_depth_*.csv` exported |
| Funnel stage counts (registered → first earn → redeemed → repeat) | replaced by rate cards (3.1–3.4) | `funnel.csv` exported, or count measures |
| Cohort retention as a share, by months since registering | replaced by active-earner counts by calendar month (3.7) | a months-since column and a share measure |
| Segment signatures (partner earns per active month, product rewards, convert share) | replaced by 5.4 (redeem vs convert per segment) | `segment_profiles.csv` exported |
| Share of payouts to people who would have opened anyway (57.5%) | static text in the page 4 title | a measure: 1 − incremental accounts ÷ treatment openers |
| Reference values without an `expected_values.csv` row (16.9%, 60.2%, 168 days, 96.4%, 91.4%, segment shares and uplifts, top-20% cost and uplift) | sources named next to each value | add rows to `expected_values.csv` |
