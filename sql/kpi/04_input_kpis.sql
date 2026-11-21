-- KPI layer: input KPIs (synthetic data).
-- Definitions: docs/kpi_dictionary.md, KPIs 7-10.
-- Rates whose window runs past data end are NULL (unknown, not poor performance);
-- the *_to_date column shows what has been observed so far.

-- First qualifying earn (restated) per member.
CREATE OR REPLACE VIEW kpi_member_first_earn AS
WITH first AS (
    SELECT member_id, min(action_date) AS first_earn_date
    FROM kpi_qualifying_earns
    WHERE is_qualifying_restated
    GROUP BY member_id
)
SELECT
    c.customer_id                                                   AS member_id,
    c.registration_date,
    strftime(c.registration_date, '%Y-%m')                          AS registration_month,
    f.first_earn_date,
    date_diff('day', c.registration_date, f.first_earn_date)        AS days_to_first_earn
FROM dim_customer AS c
LEFT JOIN first AS f ON f.member_id = c.customer_id
WHERE c.is_member;

-- 7 + 8. Activation rate (first earn within 120 days) and time to first earn.
CREATE OR REPLACE VIEW kpi_activation AS
WITH cohorts AS (
    SELECT
        f.registration_month,
        count(*)                                                                AS cohort_size,
        count(*) FILTER (WHERE f.days_to_first_earn <= s.activation_window_days) AS earned_within_120d,
        count(f.first_earn_date)                                                AS ever_earned,
        quantile_cont(f.days_to_first_earn, 0.5)                                AS median_days,
        quantile_cont(f.days_to_first_earn, 0.75)                               AS p75_days
    FROM kpi_member_first_earn AS f
    CROSS JOIN kpi_settings AS s
    GROUP BY f.registration_month
)
SELECT
    c.registration_month,
    c.cohort_size,
    m.month_end + s.activation_window_days <= s.data_end                      AS window_complete,
    CASE WHEN m.month_end + s.activation_window_days <= s.data_end
         THEN round(c.earned_within_120d / c.cohort_size, 4) END              AS activation_rate,
    round(c.earned_within_120d / c.cohort_size, 4)                            AS activation_rate_to_date,
    round(c.ever_earned / c.cohort_size, 4)                                   AS ever_earned_share_to_date,
    m.month_end + s.ttfe_followup_days <= s.data_end                          AS ttfe_window_complete,
    c.median_days                                                             AS median_days_to_first_earn,
    c.p75_days                                                                AS p75_days_to_first_earn,
    CASE WHEN m.month_end + s.activation_window_days > s.data_end
         THEN 'incomplete: 120-day window runs past data end'
         WHEN m.month_end + s.ttfe_followup_days > s.data_end
         THEN 'activation final; time to first earn still censored (<365 days follow-up)'
         ELSE 'final' END                                                     AS status
FROM cohorts AS c
JOIN dim_month AS m ON m.year_month = c.registration_month
CROSS JOIN kpi_settings AS s
ORDER BY c.registration_month;

-- 9. Earn -> redeem conversion: in-app redemption within 90 days of the first earn.
CREATE OR REPLACE VIEW kpi_earn_to_redeem AS
WITH first_redeem AS (
    SELECT f.member_id, f.first_earn_date, min(l.action_date) AS first_redeem_date
    FROM kpi_member_first_earn AS f
    LEFT JOIN fct_beeeuro_ledger AS l
           ON l.member_id = f.member_id AND l.entry_type = 'redeem' AND l.action_date >= f.first_earn_date
    WHERE f.first_earn_date IS NOT NULL
    GROUP BY ALL
),
cohorts AS (
    SELECT
        strftime(first_earn_date, '%Y-%m')                                          AS first_earn_month,
        count(*)                                                                    AS earners,
        count(*) FILTER (WHERE date_diff('day', first_earn_date, first_redeem_date) <= s.redeem_window_days)
                                                                                    AS redeemed_within_90d
    FROM first_redeem CROSS JOIN kpi_settings AS s
    GROUP BY 1
)
SELECT
    c.first_earn_month,
    c.earners,
    m.month_end + s.redeem_window_days <= s.data_end                          AS window_complete,
    CASE WHEN m.month_end + s.redeem_window_days <= s.data_end
         THEN round(c.redeemed_within_90d / c.earners, 4) END                 AS earn_to_redeem_rate,
    round(c.redeemed_within_90d / c.earners, 4)                               AS earn_to_redeem_rate_to_date,
    CASE WHEN m.month_end + s.redeem_window_days <= s.data_end THEN 'final'
         ELSE 'incomplete: 90-day window runs past data end' END              AS status
FROM cohorts AS c
JOIN dim_month AS m ON m.year_month = c.first_earn_month
CROSS JOIN kpi_settings AS s
ORDER BY c.first_earn_month;

-- 10. Repeat-earn rate: share of month M's MAE also in MAE in month M+1.
CREATE OR REPLACE VIEW kpi_repeat_earn AS
WITH active AS (
    SELECT DISTINCT q.member_id, m.month_index
    FROM kpi_qualifying_earns AS q
    JOIN dim_month AS m ON m.year_month = q.action_month
    WHERE q.is_qualifying_published
)
SELECT
    m.year_month,
    m.month_index,
    count(a.member_id)                                                        AS mae,
    count(nxt.member_id)                                                      AS also_active_next_month,
    m.month_index < (SELECT max(month_index) FROM dim_month)                  AS window_complete,
    CASE WHEN m.month_index < (SELECT max(month_index) FROM dim_month)
         THEN round(count(nxt.member_id) / count(a.member_id), 4) END         AS repeat_earn_rate,
    CASE WHEN m.month_index < (SELECT max(month_index) FROM dim_month) THEN 'final'
         ELSE 'incomplete: next month is past data end' END                   AS status
FROM dim_month AS m
LEFT JOIN active AS a   ON a.month_index = m.month_index
LEFT JOIN active AS nxt ON nxt.member_id = a.member_id AND nxt.month_index = m.month_index + 1
GROUP BY m.year_month, m.month_index
ORDER BY m.month_index;
