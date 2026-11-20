-- Staging: partners and partner transactions (synthetic data).

CREATE OR REPLACE TABLE stg_partners AS
SELECT partner_id, partner_name, category, cashback_rate
FROM read_parquet('{raw}/partners.parquet');

-- Planted issue: some transactions were loaded twice (exact duplicate rows).
-- SELECT DISTINCT keeps one copy of each.
CREATE OR REPLACE TABLE stg_partner_transactions AS
SELECT DISTINCT
    txn_id,
    customer_id,                    -- who paid: main or second holder of the account
    account_id,
    partner_id,
    txn_ts,
    amount_eur,
    status,                         -- 'completed' or 'refunded'
    refund_ts
FROM read_parquet('{raw}/partner_transactions.parquet');
