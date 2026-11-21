# Data quality: BeeEuro warehouse

> **Synthetic data.** Bee Bank and BeeEuro (BE€) are fictional. 1 BE€ = €1.

The generator plants realistic data-quality issues in the raw files. This page lists each one, shows how the warehouse finds it,
and explains how the models deal with it. Every check is a table in `sql/dq/01_dq_checks.sql`, and all of them are collected in **`dq_summary`**.
`python -m data_gen.validate --sql` compares `dq_summary` with the generator's ground truth. The SQL itself never reads that ground truth.

## Summary (full run, 40,000 customers)

| # | Check (`dq_summary.check_name`) | Found | BE€ / € impact | How the model handles it | Matches ground truth |
|---|---|---|---|---|---|
| 1 | `duplicate_ledger_earns`: earns re-sent with a new `ledger_id` | 6,955 rows | 30,241.59 BE€ would be double-counted | Removed in `stg_beeeuro_ledger`: same member, type, source, action time and amount → keep the lowest `ledger_id` | ✅ |
| 2 | `duplicate_partner_txns`: transactions loaded twice | 4,673 rows | – | Removed in `stg_partner_transactions` (`SELECT DISTINCT`) | ✅ |
| 3 | `late_credits_next_month`: earn credited in a later month than the action | 14,061 earns | 59,416.24 BE€ | MAE uses the **action date** and closes at month end + 3 days, so these land in the right month | ✅ |
| 4 | `late_credits_next_year`: credited in the next year | 1,701 earns | – | As above. They also arrive after that year's cash-out, so they sit in next year's balance | ✅ |
| 5 | `credit_lag_over_48h` (sanity) | 0 | – | – | ✅ |
| 6 | `reversals_within_30d` | 11,763 | – | The earn is excluded from MAE | ✅ |
| 7 | `reversals_after_30d` | 1,185 | – | The earn still counts for MAE. The reversal still reduces net issued | ✅ |
| 8 | **`unrecovered_refunds`**: see below | **107** | **468.58 €** | A cost to the bank; see below | ✅ |
| 9 | `goodwill_credits`: manual credits | 300 | 3,050.00 BE€ | Not an earn, so excluded from MAE. Included in BE€ issued (cost) | ✅ |
| 10 | `joint_accounts` | 2,878 accounts | – | BE€ and MAE go to the main holder (`fct_partner_transaction.member_id`) | ✅ |
| 11 | `second_holder_purchases`: paid by the second holder | 16,673 | 63,832.17 BE€ | Credited to and counted for the main holder, once | ✅ |
| 12 | `opt_outs` | 416 members | – | Not counted as registered from the opt-out on | ✅ |
| 13 | `entries_after_opt_out`: control failure found by validation | **13** | 120.00 BE€ credited | Earns excluded from MAE; validation expects exactly 13; see below | ✅ |
| 14 | `negative_balances` (sanity) | 0 | – | – | ✅ |

## Unrecovered refunds: a cost to the bank

**What happens.** A member earns cashback on a purchase, and at year end converts their whole BE€ balance to EUR. Then the purchase is refunded, or the product cancelled.
The clawback (a reversal) is waived, because the BE€ have already been paid out. The bank has paid cashback on a sale that didn't happen.

**How we find it.** `fct_beeeuro_ledger.is_unrecovered_void`: an earn whose purchase was refunded, or product cancelled, but which has no reversal row. Details are in `dq_unrecovered_refunds`.

| Refund month | Refunded purchases | Cancelled products | Total € | Of which within 30 days of the earn |
|---|---|---|---|---|
| Dec 2024 (after the 31 Dec cash-out) | 4 (12.22 €) | 1 (40.00 €) | 52.22 | 5 |
| Jan 2025 | 81 (259.12 €) | 2 (80.00 €) | 339.12 | 69 |
| Feb 2025 | 11 (25.80 €) | – | 25.80 | 0 |
| Dec 2025 (after the 31 Dec cash-out) | 8 (51.44 €) | – | 51.44 | 6 |
| **Total** | **104 (348.58 €)** | **3 (120.00 €)** | **468.58 €** | **80** |

**How the KPIs treat it.**
- **MAE:** 80 of the 107 were refunded or cancelled within 30 days of the earn. Under the exclusion rule they **don't count** for MAE, even though no reversal exists. The other 27 were refunded later, so they still count, like any earn reversed after 30 days.
- **Cost per MAE:** these earns were never reversed, so they're **already inside net BE€ issued**. `kpi_cost_per_mae` shows them as an *of which* line in the month of the earn. They're never added on top.
- **Incomplete window:** refunds in Jan–Feb 2026 aren't in the data yet, so the line for Nov–Dec 2025 is flagged `unrecovered_window_complete = false`. More unrecovered refunds from the Dec 2025 cash-out are likely.

**Business note.** These refunds are small (about 0.02% of the ~1.96M BE€ issued gross) but they will keep coming every year, after every year-end cash-out. One option is to hold back from the cash-out any BE€ earned in the last 30 days of the year.

## Control failure found by validation: BE€ credited after opt-out

This was **not planted on purpose**. Validation found it: the sanity check `entries_after_opt_out` was expected to be 0 and returned 13.

**What happened.** 4 opted-out members were credited 120 BE€ (4 × 30 BE€ product rewards for opening a credit card during an offer, after they had opted out). After the opt-out there followed 7 redemptions and 2 year-end conversions, 13 entries in all.
Two of the 7 redemptions were made by a fifth opted-out member, whose own 30 BE€ reward came *before* the opt-out.

| Entries after opt-out | Count | Members |
|---|---|---|
| `earn_product` (credited to opted-out members) | 4 (120.00 BE€) | 4 |
| `redeem` | 7 | 3 |
| `year_end_conversion` | 2 | 2 |
| **Total** | **13** | **5** |

**Root cause.** The reward rule checked that the customer had registered, but not that they were still in the programme. In a real bank this would be a control gap in the offer engine.

**How the model handles it.**
- **MAE:** an earn counts only if the member was registered and not opted out on the action date (`kpi_qualifying_earns.member_on_action_date`). The 4 earns are excluded from MAE, activation and every other earn-based KPI.
- **Cost:** the 120 BE€ were really issued, so they stay in gross and net issued.
- **Validation:** `validate.py --sql` expects **exactly 13**, so any change is noticed, whether a fix or a new case. The ground truth records the same count (`data_quality.entries_after_opt_out`).
- **Open policy question:** what happens to a balance on opt-out (pay out, forfeit or freeze)? See `docs/future_data_needs.md`.

## Re-running the checks

```powershell
python -m sql.build                    # builds data/processed/bee_bank.duckdb, incl. dq_* tables
python -m data_gen.validate --sql      # compares dq_summary and key KPIs with the ground truth
```
