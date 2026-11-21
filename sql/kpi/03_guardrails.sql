-- KPI layer: guardrails (synthetic data).
-- Definitions: docs/kpi_dictionary.md, KPIs 3-6.

-- 3. Cost per MAE: net BE€ issued / MAE, with the cost lines next to it.
--    net issued = all earn credits + goodwill - reversals (each by its own action month).
--    Unrecovered refunds are an "of which" line inside net issued, never added on top.
CREATE OR REPLACE VIEW kpi_cost_per_mae AS
WITH issued AS (
    SELECT
        action_month AS year_month,
        sum(amount_be) FILTER (WHERE is_earn OR entry_type = 'goodwill')      AS gross_issued_be,
        sum(amount_be) FILTER (WHERE entry_type = 'goodwill')                  AS goodwill_be,
        -sum(amount_be) FILTER (WHERE entry_type = 'reversal')                 AS reversals_be
    FROM fct_beeeuro_ledger
    GROUP BY action_month
),
unrecovered AS (
    SELECT action_month AS year_month, count(*) AS unrecovered_refunds, sum(amount_be) AS unrecovered_refunds_be
    FROM dq_unrecovered_refunds
    GROUP BY action_month
)
SELECT
    k.year_month,
    k.month_index,
    coalesce(i.gross_issued_be, 0)                                             AS gross_issued_be,
    coalesce(i.goodwill_be, 0)                                                 AS of_which_goodwill_be,
    coalesce(i.reversals_be, 0)                                                AS reversals_be,
    coalesce(i.gross_issued_be, 0) - coalesce(i.reversals_be, 0)               AS net_issued_be,
    coalesce(u.unrecovered_refunds, 0)                                         AS unrecovered_refunds,
    coalesce(u.unrecovered_refunds_be, 0)                                      AS of_which_unrecovered_refunds_be,
    k.mae,
    round((coalesce(i.gross_issued_be, 0) - coalesce(i.reversals_be, 0)) / nullif(k.mae, 0), 2)
                                                                               AS cost_per_mae_be,
    round(coalesce(i.gross_issued_be, 0) / nullif(k.mae, 0), 2)                AS gross_cost_per_mae_be,
    k.published_window_complete,
    m.month_end + s.refund_window_days <= s.data_end                           AS unrecovered_window_complete
FROM kpi_mae_monthly AS k
JOIN dim_month AS m USING (year_month)
LEFT JOIN issued      AS i USING (year_month)
LEFT JOIN unrecovered AS u USING (year_month)
CROSS JOIN kpi_settings AS s
ORDER BY k.month_index;

-- 4. Campaign incremental share: share of treatment openings caused by the campaign.
CREATE OR REPLACE VIEW kpi_campaign_incremental_share AS
WITH g AS (
    SELECT
        campaign_id,
        count(*) FILTER (WHERE assignment_group = 'treatment')                                  AS n_treatment,
        count(*) FILTER (WHERE assignment_group = 'holdout')                                    AS n_holdout,
        avg(opened_savings_in_window::INT) FILTER (WHERE assignment_group = 'treatment')        AS rate_treatment,
        avg(opened_savings_in_window::INT) FILTER (WHERE assignment_group = 'holdout')          AS rate_holdout,
        count(*) FILTER (WHERE received_payout)                                                 AS payouts,
        sum(payout_be)                                                                          AS payouts_be
    FROM fct_campaign_assignment
    GROUP BY campaign_id
)
SELECT
    campaign_id,
    n_treatment,
    n_holdout,
    round(rate_treatment, 4)                                       AS rate_treatment,
    round(rate_holdout, 4)                                         AS rate_holdout,
    round((rate_treatment - rate_holdout) * 100, 2)                AS uplift_pp,
    round(n_treatment * (rate_treatment - rate_holdout), 1)        AS incremental_accounts,
    payouts,
    payouts_be,
    round((rate_treatment - rate_holdout) / rate_treatment, 4)     AS campaign_incremental_share,
    TRUE                                                           AS window_complete
FROM g;

-- 5. In-app redemption rate: BE€ redeemed in the app vs. converted at year end.
CREATE OR REPLACE VIEW kpi_redemption_rate AS
WITH y AS (
    SELECT
        year(action_date)                                                      AS year,
        -sum(amount_be) FILTER (WHERE entry_type = 'redeem')                   AS redeemed_be,
        -sum(amount_be) FILTER (WHERE entry_type = 'year_end_conversion')      AS converted_be
    FROM fct_beeeuro_ledger
    WHERE entry_type IN ('redeem', 'year_end_conversion')
    GROUP BY 1
),
months AS (SELECT year(month_start) AS year, min(month_start) AS first_month FROM dim_month GROUP BY 1)
SELECT
    y.year,
    y.redeemed_be,
    y.converted_be,
    round(y.redeemed_be / (y.redeemed_be + y.converted_be), 4)                 AS in_app_redemption_rate,
    month(m.first_month) <> 1                                                  AS is_partial_year,
    CASE WHEN month(m.first_month) <> 1
         THEN 'partial year: ' || strftime(m.first_month, '%b') || '-Dec only, not like-for-like'
         ELSE 'full year' END                                                  AS status
FROM y JOIN months AS m USING (year)
ORDER BY y.year;

-- 5b. Monthly running version: redemptions year to date.
CREATE OR REPLACE VIEW kpi_redemption_monthly AS
SELECT
    year_month,
    month_index,
    year(month_start)                                                          AS year,
    sum(redeemed_be)                                                           AS redeemed_be,
    sum(converted_be)                                                          AS converted_be,
    sum(sum(redeemed_be)) OVER (PARTITION BY year(month_start) ORDER BY month_index) AS redeemed_ytd_be
FROM fct_member_month
GROUP BY year_month, month_index, month_start
ORDER BY month_index;

-- 6. BeeEuro liability: outstanding balance at month end (by credit date).
CREATE OR REPLACE VIEW kpi_liability_monthly AS
SELECT
    year_month,
    month_index,
    sum(balance_end_be)                                                        AS liability_eur,
    count(*) FILTER (WHERE balance_end_be > 0)                                 AS members_with_balance,
    round(avg(balance_end_be) FILTER (WHERE balance_end_be > 0), 2)            AS avg_balance_eur
FROM fct_member_month
GROUP BY year_month, month_index
ORDER BY month_index;
