-- KPI layer: North Star, Monthly Active Earners (synthetic data).
-- Definitions: docs/kpi_dictionary.md, KPIs 1 and 2.

CREATE OR REPLACE VIEW kpi_mae_monthly AS
WITH mae AS (
    SELECT
        action_month AS year_month,
        count(DISTINCT member_id) FILTER (WHERE is_qualifying_published) AS mae_published,
        count(DISTINCT member_id) FILTER (WHERE is_qualifying_restated)  AS mae_restated
    FROM kpi_qualifying_earns
    GROUP BY action_month
),
members AS (
    SELECT year_month, count(*) FILTER (WHERE registered_at_month_end) AS registered_members
    FROM fct_member_month
    GROUP BY year_month
)
SELECT
    m.year_month,
    m.month_index,
    coalesce(a.mae_published, 0)                                          AS mae,
    coalesce(a.mae_restated, 0)                                           AS mae_restated,
    coalesce(a.mae_restated, 0) - coalesce(a.mae_published, 0)            AS restatement_gap,
    r.registered_members,
    round(coalesce(a.mae_published, 0) / r.registered_members, 4)         AS mae_rate,
    round(coalesce(a.mae_restated, 0) / r.registered_members, 4)          AS mae_rate_restated,
    m.month_end + s.close_days <= s.data_end                              AS published_window_complete,
    m.month_end + s.void_window_days <= s.data_end                        AS restated_window_complete,
    CASE
        WHEN m.month_end + s.close_days > s.data_end
            THEN 'incomplete: close (M+3) runs past data end'
        WHEN m.month_end + s.void_window_days > s.data_end
            THEN 'published final; restated incomplete (30-day window runs past data end)'
        ELSE 'final'
    END                                                                   AS status
FROM dim_month AS m
LEFT JOIN mae     AS a USING (year_month)
LEFT JOIN members AS r USING (year_month)
CROSS JOIN kpi_settings AS s
ORDER BY m.month_index;

-- Why the close rule matters: two naive counts next to the published MAE.
--   naive_by_credit_month : members with an earn CREDITED in the month (no void rule)
--   naive_closed_at_month_end : by action month, but only earns credited by month end
CREATE OR REPLACE VIEW kpi_mae_close_check AS
WITH naive_credit AS (
    SELECT strftime(credited_ts, '%Y-%m') AS year_month, count(DISTINCT member_id) AS naive_by_credit_month
    FROM kpi_qualifying_earns
    GROUP BY 1
),
naive_month_end AS (
    SELECT q.action_month AS year_month, count(DISTINCT q.member_id) AS naive_closed_at_month_end
    FROM kpi_qualifying_earns AS q
    JOIN dim_month AS m ON m.year_month = q.action_month
    WHERE q.credited_ts < m.month_end + INTERVAL 1 DAY
      AND NOT (q.voided_within_30d AND coalesce(q.void_known_ts < m.month_end + INTERVAL 1 DAY, FALSE))
    GROUP BY 1
)
SELECT
    k.year_month,
    k.mae                                                     AS mae_published,
    c.naive_by_credit_month,
    c.naive_by_credit_month - k.mae                           AS diff_by_credit_month,
    e.naive_closed_at_month_end,
    e.naive_closed_at_month_end - k.mae                       AS diff_closed_at_month_end,
    k.published_window_complete
FROM kpi_mae_monthly AS k
LEFT JOIN naive_credit    AS c USING (year_month)
LEFT JOIN naive_month_end AS e USING (year_month)
ORDER BY k.month_index;
