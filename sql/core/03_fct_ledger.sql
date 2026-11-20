-- Core star schema: BeeEuro ledger fact (synthetic data).
--
-- One row per ledger entry (re-sent duplicates already removed). For every earn,
-- this table carries the facts the KPI layer needs to decide whether the earn
-- qualifies for MAE (see docs/kpi_dictionary.md, "Void"):
--   * the reversal of the entry, if any (reversal action time and credit time)
--   * the underlying refund (partner purchase) or cancellation (product), if any
--   * void_ts       = the earlier of the reversal action time and the refund/cancellation time
--   * void_known_ts = when the bank knew about the void: the earlier of the
--                     reversal credit time and the refund/cancellation time
-- The qualifying-earn rule itself lives in the KPI layer, not here.

CREATE OR REPLACE TABLE fct_beeeuro_ledger AS
WITH reversals AS (
    SELECT
        reverses_ledger_id AS ledger_id,
        ledger_id          AS reversal_ledger_id,
        action_ts          AS reversal_action_ts,
        credited_ts        AS reversal_credited_ts
    FROM stg_beeeuro_ledger
    WHERE entry_type = 'reversal'
),
underlying AS (
    -- partner purchase refunded
    SELECT l.ledger_id, t.refund_ts AS underlying_void_ts, 'refunded purchase' AS underlying_void_reason
    FROM stg_beeeuro_ledger AS l
    JOIN stg_partner_transactions AS t ON t.txn_id = l.source_id
    WHERE l.entry_type = 'earn_partner' AND t.refund_ts IS NOT NULL
    UNION ALL
    -- product (or campaign savings account) cancelled
    SELECT l.ledger_id, h.closed_at, 'cancelled product'
    FROM stg_beeeuro_ledger AS l
    JOIN stg_product_holdings AS h ON h.holding_id = l.source_id
    WHERE l.entry_type IN ('earn_product', 'earn_campaign') AND h.closed_at IS NOT NULL
)
SELECT
    l.ledger_id,
    l.member_id,
    l.entry_type,
    l.entry_type LIKE 'earn_%'                                      AS is_earn,
    l.amount_be,
    l.action_ts,
    l.action_date,
    CAST(strftime(l.action_date, '%Y%m%d') AS INTEGER)              AS action_date_key,
    strftime(l.action_date, '%Y-%m')                                AS action_month,
    l.credited_ts,
    l.credited_date,
    strftime(l.credited_date, '%Y-%m')                              AS credited_month,
    l.credit_lag_hours,
    l.credited_in_later_month,
    l.source_type,
    l.source_id,
    l.reverses_ledger_id,
    l.offer_id,
    l.campaign_id,
    -- Void facts (earn rows only)
    r.reversal_ledger_id,
    r.reversal_action_ts,
    r.reversal_credited_ts,
    u.underlying_void_ts,
    u.underlying_void_reason,
    least(r.reversal_action_ts, u.underlying_void_ts)               AS void_ts,
    least(r.reversal_credited_ts, u.underlying_void_ts)             AS void_known_ts,
    date_diff('day', l.action_date,
              CAST(least(r.reversal_action_ts, u.underlying_void_ts) AS DATE)) AS days_to_void,
    -- Refund/cancellation that never got a reversal (cashed out at year end first)
    l.entry_type LIKE 'earn_%' AND u.underlying_void_ts IS NOT NULL
        AND r.reversal_ledger_id IS NULL                            AS is_unrecovered_void
FROM stg_beeeuro_ledger AS l
LEFT JOIN reversals  AS r ON r.ledger_id = l.ledger_id
LEFT JOIN underlying AS u ON u.ledger_id = l.ledger_id;
