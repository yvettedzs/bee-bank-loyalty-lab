-- Core star schema: member-month snapshot (synthetic data).
--
-- One row per member per month, from the registration month to Dec 2025.
-- Flows (earned, redeemed, ...) are by ACTION month; the balance is by CREDIT
-- date (an accounting balance: what the member could see at month end).

CREATE OR REPLACE TABLE fct_member_month AS
WITH grid AS (
    SELECT c.customer_id AS member_id, c.registered_at, c.opted_out_at,
           m.year_month, m.month_start, m.month_end, m.month_index
    FROM dim_customer AS c
    JOIN dim_month AS m ON m.month_end >= c.registration_date
    WHERE c.is_member
),
flows AS (
    SELECT
        member_id,
        action_month AS year_month,
        count(*)            FILTER (WHERE is_earn)                              AS earn_credits,
        sum(amount_be)      FILTER (WHERE is_earn)                              AS earned_be,
        sum(amount_be)      FILTER (WHERE entry_type = 'goodwill')              AS goodwill_be,
        -sum(amount_be)     FILTER (WHERE entry_type = 'reversal')              AS reversed_be,
        -sum(amount_be)     FILTER (WHERE entry_type = 'redeem')                AS redeemed_be,
        -sum(amount_be)     FILTER (WHERE entry_type = 'year_end_conversion')   AS converted_be
    FROM fct_beeeuro_ledger
    GROUP BY ALL
),
credited AS (
    SELECT member_id, credited_month AS year_month, sum(amount_be) AS net_credited_be
    FROM fct_beeeuro_ledger
    GROUP BY ALL
),
sessions AS (   -- app use per member-month (the session-level table stays out of Power BI)
    SELECT customer_id AS member_id, strftime(session_date, '%Y-%m') AS year_month,
           count(*) AS app_sessions,
           count(*) FILTER (WHERE viewed_beeeuro_hub) AS beeeuro_hub_views
    FROM fct_app_session
    GROUP BY ALL
)
SELECT
    g.member_id,
    g.year_month,
    g.month_start,
    g.month_end,
    g.month_index,
    g.registered_at < g.month_end + INTERVAL 1 DAY
        AND (g.opted_out_at IS NULL OR g.opted_out_at >= g.month_end + INTERVAL 1 DAY)  AS registered_at_month_end,
    coalesce(f.earn_credits, 0)                                                         AS earn_credits,
    coalesce(f.earned_be, 0)                                                            AS earned_be,
    coalesce(f.goodwill_be, 0)                                                          AS goodwill_be,
    coalesce(f.reversed_be, 0)                                                          AS reversed_be,
    coalesce(f.redeemed_be, 0)                                                          AS redeemed_be,
    coalesce(f.converted_be, 0)                                                         AS converted_be,
    sum(coalesce(c.net_credited_be, 0)) OVER (
        PARTITION BY g.member_id ORDER BY g.month_index
    )                                                                                   AS balance_end_be,
    coalesce(s.app_sessions, 0)                                                         AS app_sessions,
    coalesce(s.beeeuro_hub_views, 0)                                                    AS beeeuro_hub_views
FROM grid AS g
LEFT JOIN flows    AS f USING (member_id, year_month)
LEFT JOIN credited AS c USING (member_id, year_month)
LEFT JOIN sessions AS s USING (member_id, year_month);
