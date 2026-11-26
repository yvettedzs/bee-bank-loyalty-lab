# KPI dictionary: BeeEuro loyalty programme

> **Synthetic data.** Bee Bank and BeeEuro (BE€) are fictional. 1 BE€ = €1.

This dictionary defines each KPI once, before any KPI SQL is written. The SQL in `sql/kpi/`
follows these definitions exactly. If the two ever disagree, the dictionary wins and the SQL is a bug.

## Shared definitions

| Term | Definition |
|---|---|
| **Member** | A customer with a row in `programme_registrations`. Only adult main holders of a personal current account can register. |
| **Registered at month end** | `registered_at` ≤ month end, and not opted out by month end (`opted_out_at` is empty or later). |
| **Earn credit** | A ledger entry of type `earn_partner`, `earn_product` or `earn_campaign`, after removing re-sent duplicates. |
| **Action date** | The day the customer acted (purchase, product opening). Credits arrive 0–48h later. |
| **Void** | The earn was undone. Either its ledger entry is reversed, or the underlying purchase was refunded or the product cancelled. The void date is the earlier of the reversal's action date and the refund or cancellation date. Voids can happen without a reversal row: refunds that came after the earn was cashed out at year end were not clawed back. |
| **Voided within 30 days** | void date − action date ≤ 30 calendar days. |
| **Month close** | The end of the 3rd day after month end. For example, January closes at 23:59:59 on 3 February. Anything credited or recorded by then is "known at close". |
| **Member on the action date** | Registered on or before the action date, and not opted out: no opt-out, or an opt-out date later than the action date. Earns credited to opted-out members are a control failure (see `docs/data_quality.md`) and never count. |
| **Qualifying earn (published)** | An earn credit by a member on the action date, with an action date in the month, credited by the close, and **not** voided within 30 days by a void known at close. |
| **Qualifying earn (restated)** | An earn credit by a member on the action date that is not voided within 30 days, using all data. This is final once 30 days have passed since the action date. |
| **Joint accounts** | BE€ always go to the main holder. A second holder's purchase counts for the main holder, once. |
| **Data end** | Actions, refunds and cancellations run to **31 Dec 2025**. Credits run to 2 Jan 2026. Anything after 31 Dec 2025 is unknown. |

## Incomplete windows (censoring)

Many KPIs wait for something to happen within a window: 30 days for a void, 120 days for a first earn, 90 days for a first redemption. If that window runs past data end, the result is **not yet known**. It isn't poor performance.

- Every KPI view that has a window carries a **`window_complete`** column. It is `false` when the window ends after 31 Dec 2025.
- Rows with `window_complete = false` are still shown, but marked *incomplete*. They are left out of headline averages, trend lines and targets.
- In the views, a **headline rate** with an incomplete window is **NULL**. A `*_to_date` column shows what has been observed so far, for information only. Counts such as MAE keep their value but carry the flag. Every view also has a plain-language **`status`** column (for example *final*, or *incomplete: 120-day window runs past data end*) for use in charts and Power BI.
- Charts and Power BI must show these rows as incomplete (for example hatched or greyed out), never as a drop.

| KPI | Window | Complete when | Incomplete rows in this data |
|---|---|---|---|
| MAE (published) | close at M + 3 days | close date ≤ 31 Dec 2025 + data for voids known by close | Dec 2025 (voids known 1–3 Jan 2026 are missing) |
| MAE (restated) | 30 days after the last action in the month | month end + 30 days ≤ 31 Dec 2025 | Dec 2025 |
| Cost per MAE: *unrecovered refunds* line | refunds can come up to 60 days after the purchase | month end + 60 days ≤ 31 Dec 2025 | Nov and Dec 2025 (the other lines are flows by their own date and are complete) |
| Activation rate (120 days) | registration + 120 days | registration month end + 120 days ≤ 31 Dec 2025 | cohorts from Sep 2025 |
| Time to first earn | follow-up of 365 days | registration month end + 365 days ≤ 31 Dec 2025 | cohorts from Jan 2025. Recent cohorts can only show short times, so their median is biased low |
| Earn → redeem (90 days) | first earn + 90 days | first-earn month end + 90 days ≤ 31 Dec 2025 | first-earn months from Oct 2025 |
| Repeat-earn rate | the following month | month M + 1 ≤ Dec 2025 | Dec 2025 |
| In-app redemption rate | a calendar year | the year is fully inside the window | **2024 is a partial year** (Jul–Dec, `is_partial_year = true`) |

BE€ liability (a balance at a point in time) and campaign incremental share (its window closed in May 2025) have no incomplete rows.

---

## Success measure: incremental profit

The business question is *where should the next BeeEuro go?* MAE measures engagement. These two measure whether it pays.

### S1. Incremental profit
- **Formula:** margin from behaviour the programme **caused** − **net** BE€ paid by the bank.
- **Margin:** first-year margin per new product, and interchange on partner spend. All values are labelled assumptions: see `docs/calibration_sources.md`.
- **Net BE€ paid:** BE€ paid minus reversals. For partner cashback it's only the bank-funded part: cashback × (1 − partner-funded share).
- **Evidence:** *causal* only where a randomised holdout exists (the savings campaign). Everything at programme level is *correlational*: an upper bound that assumes all behaviour was caused by the programme. The fix is a permanent 5% programme holdout (`docs/future_data_needs.md`, section 1).
- **SQL / code:** `analysis/profit.py`.

### S2. Return per BeeEuro
- **Formula:** margin caused ÷ net BE€ paid. Above 1.0 means the BeeEuros pay for themselves.
- **Break-even value:** the margin per action at which return = 1.0, which is net BE€ paid ÷ extra actions caused. For the savings campaign this is the net version of the cost per incremental account.
- **Always shown with:** its 95% CI (causal results) or its scenario range (correlational results).

---

## North Star

### 1. Monthly Active Earners (MAE)
- **Question it answers:** How many members are actually using the programme to earn each month?
- **Definition:** The number of distinct members with at least one qualifying earn (published) whose action date falls in the calendar month.
- **Formula:** `COUNT(DISTINCT member_id)` over qualifying earns (published), grouped by action month.
- **Grain:** calendar month.
- **Includes:** earns from bank products, partner purchases and campaigns.
- **Excludes:**
  - redemptions, year-end conversions and goodwill credits
  - earns voided within 30 days that are known at close
  - earns made when the member wasn't registered or had opted out
  - re-sent duplicate entries
- **Date logic:** by action date, not credit date. Published at month close (M + 3 days).
- **Companion columns:**
  - `mae_restated`: the same count using the restated qualifying earns
  - `restatement_gap = mae_restated − mae_published`: ≤ 0. The restated count removes every void within 30 days, and every credit lands before the close (lag ≤ 48h), so restating can only remove earners
  - `published_window_complete` and `restated_window_complete` (see *Incomplete windows*)
- **SQL:** `kpi_mae_monthly`. `kpi_mae_close_check` adds a naive count by credit date at month end, to show why the close rule matters.

### 2. MAE rate
- **Question it answers:** What share of the member base is active?
- **Formula:** MAE (published) ÷ members registered at month end.
- **Grain:** calendar month.
- **Note:** A member who earns and then opts out in the same month counts in MAE but not in the denominator. This is rare: in this data only never-earners opt out.
- **SQL:** `kpi_mae_monthly.mae_rate`.

---

## Guardrails (MAE must not be bought with cheap giveaways)

### 3. Cost per MAE
- **Question it answers:** What does one active earner cost us in BE€ each month?
- **Formula:** net BE€ issued ÷ MAE (published).
- **Lines shown** (each as BE€ = €, by month):

  | Line | Definition |
  |---|---|
  | Gross issued | all earn credits + goodwill, by action date in the month |
  | − Reversals | reversal entries, by reversal action date in the month |
  | **= Net issued** | gross issued − reversals |
  | *of which unrecovered refunds* | earn credits issued in the month (by action date) whose purchase was later refunded, or product cancelled, with no reversal, because the earn had already been cashed out at year end. These are **already inside net issued**, never added on top. |
  | **Cost per MAE** | net issued ÷ MAE |

- **Excludes:** redemptions and conversions. They spend BE€ that were already issued, so they don't issue new ones.
- **Incomplete windows:** `unrecovered_window_complete` (Nov–Dec 2025 = false). Cost per MAE itself also carries `published_window_complete` from MAE.
- **SQL:** `kpi_cost_per_mae`.

### 4. Campaign incremental share
- **Question it answers:** How much of what the campaign paid out did it actually cause?
- **Definition:** For the savings campaign, the share of savings openings in the treatment group that happened because of the offer.
- **Formula:** (treatment opening rate − holdout opening rate) ÷ treatment opening rate.
- **Companion columns:** opening rates per group, incremental accounts = n_treatment × (rate difference), payouts.
- **Grain:** campaign.
- **Note:** This is campaign-level only. There is no programme-level holdout, so the share of *all* earns that the programme causes can't be measured yet. See `docs/future_data_needs.md`. Confidence intervals and the cost per incremental account come in Phase 3.
- **Cost per incremental savings account** (Phase 3): all 50 BE€ payouts, gross and before cancellations, ÷ the extra accounts the campaign caused in the treatment group. The extra accounts are **estimated** from the holdout as n_treatment × (treatment rate − holdout rate), with a 95% CI. The generator's ground truth uses the same definition, but with the *true* number of extra accounts, which only a simulation can know. The two differ by holdout sampling noise: in this data 117.73 € is estimated (CI 91.55–172.60 €) and 132.08 € is true.
- **SQL:** `kpi_campaign_incremental_share`.

### 5. In-app redemption rate
- **Question it answers:** Do members spend BE€ in the app, or hoard them for year-end cash?
- **Formula:** for calendar year Y, BE€ redeemed in the app during Y ÷ (BE€ redeemed in the app during Y + BE€ converted at the year-end of Y).
- **Grain:** calendar year. A monthly running version shows redemptions year to date.
- **Incomplete windows:** `is_partial_year`. 2024 covers only Jul–Dec, from programme launch. Its rate is shown, but must not be compared with 2025 as like-for-like.
- **SQL:** `kpi_redemption_rate`.

### 6. BeeEuro liability
- **Question it answers:** How much do we owe members in unspent BE€?
- **Definition:** The sum of all members' balances at month end, in €.
- **Formula:** the sum of all ledger entries (after removing duplicates) credited by month end.
- **Date logic:** by **credit** date, because this is an accounting balance. Late credits land in the month they arrive.
- **Expected shape:** it builds up during the year and drops sharply after each 31 Dec conversion.
- **Note on Dec 2024:** month-end liability rises slightly (74.6k € → 76.8k €) even though 49,954 € was converted on 31 Dec. This is real, not a bug. Liability grew about 50k € during December, peaking at 125.2k € on 30 Dec. In 2024 most balances belonged to partner shoppers (55% of BE€), and only 15% of them converted. The daily balance drops from 125.2k € to 76.8k € on 31 Dec.
- **SQL:** `kpi_liability_monthly`.

### 6b. BeeEuro liability roll-forward
- **Question it answers:** Why did the liability move this month?
- **Formula:** opening + earns + goodwill − redemptions − reversals − conversions = closing. Opening = the previous month's closing; July 2024 opens at 0.
- **Date logic:** every line is by **credit** date, like the liability. Closing always equals KPI 6.
- **In transit:** credits for late-December 2025 actions that land on 1–2 Jan 2026 fall outside December's closing. They're shown in `in_transit_after_month_end_be`, for information.
- **SQL:** `kpi_liability_rollforward`.

---

## Input KPIs (they drive MAE)

### 7. Activation rate
- **Question it answers:** Do new members get to a first earn?
- **Definition:** The share of a registration-month cohort with a first qualifying earn (restated) within 120 days of registering.
- **Formula:** members with (first earn date − registration date) ≤ 120 ÷ cohort size.
- **Grain:** registration month.
- **Incomplete windows:** `window_complete` = registration month end + 120 days ≤ 31 Dec 2025. Only complete cohorts count towards the headline; cohorts from Sep 2025 are shown as incomplete.
- **Companion columns:** ever-earned share to date.
- **SQL:** `kpi_activation`.

### 8. Time to first earn
- **Question it answers:** How long do members take to start earning?
- **Formula:** median and 75th-percentile days from registration to first qualifying earn (restated), among members who have earned.
- **Grain:** registration month.
- **Incomplete windows:** `ttfe_window_complete` = registration month end + 365 days ≤ 31 Dec 2025 (cohorts up to Dec 2024). Later cohorts haven't had time to show long waits, so their median looks shorter than it will be.
- **SQL:** `kpi_activation.median_days_to_first_earn`.

### 9. Earn → redeem conversion
- **Question it answers:** Do earners discover that they can spend BE€?
- **Definition:** The share of members who make an in-app redemption within 90 days of their first qualifying earn (restated).
- **Grain:** first-earn month.
- **Incomplete windows:** `window_complete` = first-earn month end + 90 days ≤ 31 Dec 2025. Only complete cohorts count towards the headline; first-earn months from Oct 2025 are shown as incomplete.
- **SQL:** `kpi_earn_to_redeem`.

### 10. Repeat-earn rate
- **Question it answers:** Do active earners stay active?
- **Definition:** Of the members in MAE in month M, the share who are also in MAE in month M + 1. Both months use the published qualifying earns.
- **Grain:** month M (Jul 2024 – Dec 2025).
- **Incomplete windows:** `window_complete = false` for Dec 2025, because Jan 2026 isn't in the data. Its rate is left empty, not shown as 0.
- **SQL:** `kpi_repeat_earn`.

---

## Data-quality line used in the KPIs

### 11. Unrecovered refunds
- **Question it answers:** How much money do refunds after year-end cash-out cost us?
- **Definition:** Refunded partner purchases, or cancelled products, whose earn was never reversed, because it had already been converted to EUR at year end.
- **Formula:** count and € of earn credits with a refunded purchase or cancelled product and no reversal entry.
- **Grain:** by the earn's action month, so the line sits inside that month's net issued. By refund month in `docs/data_quality.md`.
- **SQL:** `dq_unrecovered_refunds`, which feeds the *of which* line in `kpi_cost_per_mae`.
