-- Staging: BeeEuro ledger (synthetic data).
--
-- Planted issue: some earns were re-sent by the source system. A re-sent earn has
-- the same member, type, source, action time and amount, but a new ledger_id.
-- We keep the copy with the lowest ledger_id. Only earn rows can be re-sent.

CREATE OR REPLACE TABLE stg_beeeuro_ledger AS
WITH numbered AS (
    SELECT
        *,
        row_number() OVER (
            PARTITION BY member_id, entry_type, source_id, action_ts, amount_be
            ORDER BY ledger_id
        ) AS copy_number
    FROM read_parquet('{raw}/beeeuro_ledger.parquet')
)
SELECT
    ledger_id,
    member_id,                      -- always the main account holder
    entry_type,                     -- earn_partner | earn_product | earn_campaign | reversal
                                    -- | goodwill | redeem | year_end_conversion
    amount_be,                      -- signed: credits > 0, debits < 0
    action_ts,
    CAST(action_ts AS DATE)   AS action_date,
    credited_ts,
    CAST(credited_ts AS DATE) AS credited_date,
    date_diff('second', action_ts, credited_ts) / 3600.0 AS credit_lag_hours,
    date_trunc('month', credited_ts) > date_trunc('month', action_ts) AS credited_in_later_month,
    source_type,
    source_id,
    reverses_ledger_id,             -- set on reversal rows only
    offer_id,
    campaign_id
FROM numbered
WHERE entry_type NOT LIKE 'earn_%' OR copy_number = 1;
