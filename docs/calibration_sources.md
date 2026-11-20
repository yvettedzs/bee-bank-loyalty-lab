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

All parameters are in [`data_gen/config.py`](../data_gen/config.py). The values actually reached are recorded in `data_gen/ground_truth.json` and checked by `python -m data_gen.validate`.
