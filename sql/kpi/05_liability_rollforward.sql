-- KPI layer: monthly BeeEuro liability roll-forward (synthetic data).
-- Definition: docs/kpi_dictionary.md, KPI 6b.
--
--   opening + earns + goodwill - redemptions - reversals - conversions = closing
--
-- By CREDIT date, like the liability itself (an accounting balance).
-- Credits for late-December 2025 actions that land on 1-2 Jan 2026 are outside
-- December's closing; they're shown as "in transit" for information.

CREATE OR REPLACE VIEW kpi_liability_rollforward AS
WITH flows AS (
    SELECT
        credited_month                                                         AS year_month,
        sum(amount_be) FILTER (WHERE is_earn)                                  AS earns_be,
        sum(amount_be) FILTER (WHERE entry_type = 'goodwill')                  AS goodwill_be,
        -sum(amount_be) FILTER (WHERE entry_type = 'redeem')                   AS redemptions_be,
        -sum(amount_be) FILTER (WHERE entry_type = 'reversal')                 AS reversals_be,
        -sum(amount_be) FILTER (WHERE entry_type = 'year_end_conversion')      AS conversions_be
    FROM fct_beeeuro_ledger
    GROUP BY credited_month
),
months AS (
    SELECT
        m.year_month,
        m.month_index,
        coalesce(f.earns_be, 0)        AS earns_be,
        coalesce(f.goodwill_be, 0)     AS goodwill_be,
        coalesce(f.redemptions_be, 0)  AS redemptions_be,
        coalesce(f.reversals_be, 0)    AS reversals_be,
        coalesce(f.conversions_be, 0)  AS conversions_be
    FROM dim_month AS m
    LEFT JOIN flows AS f USING (year_month)
),
rolled AS (
    SELECT
        *,
        earns_be + goodwill_be - redemptions_be - reversals_be - conversions_be AS net_change_be,
        sum(earns_be + goodwill_be - redemptions_be - reversals_be - conversions_be)
            OVER (ORDER BY month_index)                                        AS closing_be
    FROM months
)
SELECT
    year_month,
    month_index,
    closing_be - net_change_be                                                 AS opening_be,
    earns_be,
    goodwill_be,
    redemptions_be,
    reversals_be,
    conversions_be,
    net_change_be,
    closing_be,
    CASE WHEN year_month = '2025-12'
         THEN (SELECT coalesce(sum(amount_be), 0) FROM fct_beeeuro_ledger WHERE credited_date > DATE '2025-12-31')
         ELSE 0 END                                                            AS in_transit_after_month_end_be
FROM rolled
ORDER BY month_index;
