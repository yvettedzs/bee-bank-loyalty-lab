-- KPI layer: settings and the qualifying-earn rule (synthetic data).
-- Definitions: docs/kpi_dictionary.md ("Shared definitions", "Incomplete windows").

-- All windows in one place. data_end: last day with actions, refunds and cancellations.
CREATE OR REPLACE VIEW kpi_settings AS
SELECT
    DATE '2025-12-31' AS data_end,
    3                 AS close_days,            -- month closes at month end + 3 days
    30                AS void_window_days,      -- earn voided within 30 days -> not qualifying
    60                AS refund_window_days,    -- refunds can come up to 60 days after a purchase
    120               AS activation_window_days,
    365               AS ttfe_followup_days,
    90                AS redeem_window_days;

-- One row per earn credit, with both versions of the MAE rule.
--   both     : the member was registered and not opted out on the action date
--   published: credited by the close, and not voided within 30 days by a void KNOWN at close
--   restated : not voided within 30 days, using all data
CREATE OR REPLACE VIEW kpi_qualifying_earns AS
WITH earns AS (
    SELECT
        l.ledger_id,
        l.member_id,
        l.entry_type,
        l.amount_be,
        l.action_ts,
        l.action_date,
        l.action_month,
        l.credited_ts,
        l.void_ts,
        l.void_known_ts,
        m.close_cutoff,
        coalesce(l.days_to_void <= s.void_window_days, FALSE)                    AS voided_within_30d,
        l.credited_ts < m.close_cutoff                                           AS credited_by_close,
        coalesce(l.void_known_ts < m.close_cutoff, FALSE)                        AS void_known_at_close,
        c.registration_date <= l.action_date
            AND (c.opted_out_at IS NULL OR l.action_date < CAST(c.opted_out_at AS DATE))
                                                                                 AS member_on_action_date
    FROM fct_beeeuro_ledger AS l
    JOIN dim_month AS m ON m.year_month = l.action_month
    JOIN dim_customer AS c ON c.customer_id = l.member_id
    CROSS JOIN kpi_settings AS s
    WHERE l.is_earn
)
SELECT
    *,
    member_on_action_date AND credited_by_close
        AND NOT (voided_within_30d AND void_known_at_close)                      AS is_qualifying_published,
    member_on_action_date AND NOT voided_within_30d                              AS is_qualifying_restated
FROM earns;
