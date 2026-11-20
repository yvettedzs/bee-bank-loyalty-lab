# Data generator (Phase 1): synthetic data

This generator builds a **synthetic** data set for the fictional Bee Bank and its loyalty coin, BeeEuro (BE€, 1 BE€ = €1).
It covers 40,000 customers over 18 months (1 Jul 2024 – 31 Dec 2025) and uses a fixed seed, so every run produces the same data.

```powershell
python -m data_gen.generate          # writes data/raw/*.parquet + data_gen/ground_truth*
python -m data_gen.generate --csv    # also writes CSV copies
python -m data_gen.validate          # checks row counts, ranges, rules and planted effects
python -m pytest data_gen/tests -q   # fast tests on 3,000 customers (determinism + structure)
```

A full run takes about 1.5 minutes, and validation takes about 2 minutes.

## Tables in `data/raw/`

| Table | Grain | Rows (full run) |
|---|---|---|
| `customers` | customer | 40,000 |
| `current_accounts` | personal EUR current account (8% joint) | ~36,000 |
| `programme_registrations` | registered member (opt-in, `opted_out_at`) | ~23,300 |
| `products`, `product_offers` | catalogue; offer periods with BE€ reward | 5; 8 |
| `product_holdings` | product held/opened (incl. pre-programme) | ~54,000 |
| `partners` | fictional partner, category, cashback rate | 24 |
| `partner_transactions` | purchase at a partner (refunds flagged) | ~458,000 |
| `beeeuro_ledger` | BE€ movement: `earn_partner`, `earn_product`, `earn_campaign`, `reversal`, `goodwill`, `redeem`, `year_end_conversion` | ~529,000 |
| `campaigns`, `campaign_assignment` | savings campaign; treatment / holdout per member | 1; ~12,500 |
| `app_sessions` | app session (with `action` for register / redeem / conversion) | ~2.6M |

Amounts are stored as `DECIMAL(12,2)`. Every Parquet file carries the metadata tag `synthetic_data=true`.

## Planted effects (what Phase 3 must recover)

- **Campaign:** "50 BE€ for opening a savings account" (Apr–May 2025). It's randomized 80/20 into treatment and holdout among members registered before 1 Apr 2025 who had no savings account. The true average uplift is +3pp. Uplift is heterogeneous: it varies by segment and is higher for younger members.
- **Four hidden segments:** cash-out hoarders 20%, partner shoppers 25%, product collectors 15%, sleepers 40%.
- **Funnel leak:** only about 17% of members earn within 120 days of registering, but about 60% earn by the end of the window.

## Planted data-quality issues

- **Duplicates:** about 1.5% of earn rows are re-sent with a new `ledger_id`, and about 1% of partner transactions are loaded twice (exact duplicate rows).
- **Late credits:** credits arrive 0–48h after the action, so some cross a month end (and a year end).
- **Reversals:** refunds and cancelled products are reversed, mostly within 30 days but some after. A refund that lands after the year-end conversion of that earn is waived: there's no reversal row, and the transaction still shows as refunded.
- **Joint accounts:** purchases by the second holder are credited to the main holder.
- **Other traps:** manual goodwill credits (which are not earns), a few opt-outs, customers who turn 18 during the window, and customers without a current account.

## Ground truth

`ground_truth.json` and `ground_truth_segments.parquet` hold the true values: segment of each member, true uplift by segment with the expected 95% CI widths, cost per incremental account, funnel rates and counts of every planted issue.
**Only `validate.py` reads them.** The SQL models and analyses must not.

## Modules

`config.py` (all parameters) → `customers.py` → `products.py` (offers, campaign, holdings) → `partners.py` → `ledger.py` → `sessions.py` → `noise.py` (duplicates) → `ground_truth.py`, orchestrated by `generate.py`. `utils.py` holds the small shared helpers.
