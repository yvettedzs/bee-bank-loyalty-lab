# Calibration sources

**All data in this project is synthetic.** Bee Bank and BeeEuro (BE€) are fictional.
Two public benchmarks are used to keep the synthetic numbers in a realistic range.
They're calibration targets only: no real customer data is used.

| What we calibrate | Benchmark | Status | How it's used in the generator | Result in the data |
|---|---|---|---|---|
| Registration → first earn | Erste Moneyback (Hungary, 2022): about 150,000 customers tried it in the first ~4 months, and 25,000 of them received cashback, which is **≈16.7%** | ✅ Verified | Since the figure covers about 4 months, it's applied as **17% of registered members earn within 120 days of registering**. Members with fewer than 120 days in the window are left out of this rate. | 16.9% |
| Partner cashback | NatWest MyRewards (UK): **~6% average back** at partner retailers, based on 2022 | ✅ Verified | Partner cashback rates (2–10% by category) are set so that **total partner cashback ÷ total partner spend ≈ 6%**. | 6.1% |

## Sources

1. Bank360, September 2022. *A legtöbbször élelmiszerre, a legtöbbet szállásra adott vissza a MoneyBack.*
   <https://bank360.hu/blog/a-legtobbszor-elelmiszerre-a-legtobbet-szallasra-adott-vissza-a-moneyback>
2. NatWest MyRewards, <https://myrewards.natwest.com/>. The ~6% average back at partner retailers is based on 2022.

## Choices that follow from these benchmarks

- **About 60% ever earn by the end of the 18 months.** This is a project assumption, not a benchmark. Together with the 17% at 120 days, it means first earns are slow but most active members get there eventually. The time to first earn follows a Weibull curve with shape 2.5, which gives a median of about 5–6 months. That slow start is the planted "funnel leak".
- **The sleeper share roughly equals the never-earn share (both about 40%).** Most sleepers never earn. The 17% who do wake up roughly balance out the non-sleepers who registered too late to earn within the window.

## Value assumptions (profit framework)

> ⚠️ **These are assumptions, not data or benchmarks.** They're placeholders used to turn behaviour into €, so that the
> profit framework can be demonstrated. Every result that depends on them shows sensitivity ranges or scenarios.
> All values are in [`analysis/config.py`](../analysis/config.py), in the block marked `VALUE ASSUMPTIONS`.

| Assumption | Value | Why this value |
|---|---|---|
| First-year margin, new **savings account** | 100 € | Set by the project owner. A round, conservative figure for one year of deposit margin on a new account. Sensitivity: 50–200 €. |
| First-year margin, new **credit card** | 120 € | Placeholder. Set slightly above savings, because a card earns interest and fees from year one. Sensitivity: ×0.5 to ×2. |
| First-year margin, new **investment account** | 150 € | Placeholder. The highest, because fees on invested assets are the most valuable of the five products. Sensitivity: ×0.5 to ×2. |
| First-year margin, new **home insurance** | 60 € | Placeholder. Commission on one annual premium, about half the credit card. Sensitivity: ×0.5 to ×2. |
| First-year margin, new **travel insurance** | 15 € | Placeholder. A small, often single-trip premium, so the lowest margin. Sensitivity: ×0.5 to ×2. |
| *All product margins* | first year only | Conservative on purpose. BeeEuro rewards are one-off, so only year-one margin is set against them; later years would only add value. |
| Interchange, **debit** card | 0.2% of spend | The EU cap for consumer debit cards (Interchange Fee Regulation, EU 2015/751). Using the cap gives the bank the most favourable case. |
| Interchange, **credit** card | 0.3% of spend | The EU cap for consumer credit cards (same regulation), also the most favourable case. |
| Card mix | 50% credit for members holding a Bee Bank credit card on the purchase date; 100% debit for everyone else | The data doesn't record which card paid. 50% is a neutral midpoint. Interchange is so small compared with cashback that the mix doesn't change any conclusion. |
| **Partner-funded share** of cashback | 50% base case; 0% and 100% scenarios | No data. 50% is a neutral midpoint, and the 0% / 100% scenarios bracket every possible deal. The partner-cashback finding gives the break-even share (~96%), so the conclusion doesn't depend on the base case. |

All parameters are in [`data_gen/config.py`](../data_gen/config.py). The values actually reached are recorded in `data_gen/ground_truth.json` and checked by `python -m data_gen.validate`.
