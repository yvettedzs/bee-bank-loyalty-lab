# Memo: where should the next BeeEuro go?

> **SYNTHETIC DATA.** Bee Bank, BeeEuro (BE€) and every partner are fictional. Period: Jul 2024 – Dec 2025.

**To:** Bee Bank management · **From:** Loyalty analytics · **Re:** BeeEuro budget allocation

**The question.** Bee Bank gives out ~€1.8M a year in BeeEuros. Which customers, actions and offers should that money go to, so that each BeeEuro produces behaviour the bank wouldn't have got without it?

**The answer.** Into product offers and targeted campaigns, not into partner cashback.

- **Partner cashback is where most of the money goes and the least comes back.** It takes 91% of all BeeEuros, but the bank gets back only 4–7 cents per €1 in card fees. It pays only if partners cover about 96% of the cost. *(Estimate.)*
- **Product offers give the best value we can see:** about €1.47 back per €1, though some products do better than others (0.64–1.70 by product, at the campaign's 42.5% incremental share). *(Estimate.)*
- **The savings campaign worked, but didn't pay.** It created about 313 extra accounts, yet returned €0.88 per €1, roughly a €4,350 loss *(measured)*. Sending it only to the most persuadable 20% might make it pay (0.87–1.22), but the two models disagree, so that needs a test *(to be tested)*.

**Next step: renegotiate partner funding, and test targeted offers with a holdout group.**

*Measured = proven by a randomized holdout. Estimate = based on patterns in the data; a holdout would make it proof.*

## Recommendations

1. **Renegotiate partner funding first; test any rate cut against a holdout.** Partner cashback is 91% of net BeeEuros issued. Card fees cover only 4% of it, so it returns €0.04–0.07 per BeeEuro and pays only if partners fund ≥96%. It drives most earning, so a blind cut could reduce engagement. *(Correlational upper bound.)*
2. **Don't repeat the savings campaign untargeted; test the top 20% with a holdout.** As run it returned €0.88 per BeeEuro (95% CI 0.60–1.13) at €100 per account, because 57.5% of payouts went to people who would have opened anyway. Targeting the top 20% gives 0.87–1.22 across two models: worth a test, not a rollout. *(Causal.)*
3. **Set up a permanent 5% programme holdout** (~2,000 customers who never receive offers). Every programme-level result is correlational today: product offers, for example, return €1.47 per BeeEuro if they caused as many openings as the savings campaign did, and up to €3.47 only if they caused every one.
4. **Resize the travel insurance reward.** 10 BE€ against an assumed €15 first-year margin returns 0.64 at the campaign's incremental share (break-even margin €24). Small money: 13,990 BE€ in 18 months. *(Correlational.)*

## Main assumptions and caveats

- **Assumed values:** first-year margin per new product (savings €100, credit card €120, investment €150, home insurance €60, travel insurance €15); card fees 0.2% debit / 0.3% credit (EU caps); partners fund 50% of cashback (0% and 100% also shown).
- **Evidence:** only the savings campaign is causal (randomized 80/20 holdout: +3.13pp, CI 2.13–4.02). Programme-level returns are upper bounds until a programme holdout exists.
- **Not modelled:** main-account, deposit and retention benefits of the programme.
- **Engagement:** only 16.9% of members earn within 4 months of joining; 60.2% have ever earned. Customer segments are descriptive only (66.3% accuracy on earners).

Full story, charts and checks: `story/index.html`.
