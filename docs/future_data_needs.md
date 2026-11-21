# Future data needs

> **Synthetic data.** Bee Bank and BeeEuro are fictional.

This file lists data the programme doesn't collect yet, but would need to measure itself properly.

## 1. A permanent programme-level holdout (recommended: 5%)

**Gap.** Today the only control group is the savings campaign's holdout. That tells us what *one* offer caused.
It can't tell us how much of *all* earning and banking activity the programme causes: the "incremental share" guardrail at programme level.
Without that, a rising MAE could just be customers who would have used Bee Bank and its partners anyway.

**Recommendation.** Randomly set aside **5% of eligible customers as a permanent holdout** that never receives programme offers or campaigns.
- Assign at random, once, before registration is offered, and keep the group fixed. New eligible customers are assigned at the same rate when they join.
- Compare treatment and holdout on outcomes that exist for both groups: partner spend, product take-up, app use, balances and attrition. BE€ earned can't be compared, because the holdout doesn't earn.
- Programme incremental share = (outcome in the programme group − outcome in the holdout) ÷ outcome in the programme group.
- With about 40,000 customers, 5% is about 2,000 people. That's enough to detect differences of a few percentage points in yearly product take-up, and it keeps the revenue held back small.
- Review the holdout once a year (fairness, complaints), but don't rotate members out without re-randomizing.

## 2. Opt-out balance policy

**Policy needed: what happens to a member's balance on opt-out (pay out, forfeit or freeze)?**
Today the data has no rule. Validation found opted-out members who were still credited BE€ and then spent them (see `docs/data_quality.md`).
The policy decides how the liability is treated on opt-out, and which entries after an opt-out are allowed at all.

## 3. Others to add later

- **Offer exposure:** which members saw which offer, and when. Today's data has assignment only, not impressions.
- **Partner margin:** commission received from each partner, so cashback cost can be set against revenue.
- **Customer value:** monthly product revenue per customer, so the programme's ROI can be measured.
