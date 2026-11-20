-- Core star schema: partner transactions and product openings (synthetic data).

-- One row per partner purchase (duplicates already removed in staging).
-- member_id is the main holder of the account: BeeEuros always go to them,
-- even when the second holder of a joint account paid.
CREATE OR REPLACE TABLE fct_partner_transaction AS
SELECT
    t.txn_id,
    t.customer_id                                   AS paid_by_customer_id,
    a.main_holder_id                                AS member_id,
    t.customer_id <> a.main_holder_id               AS paid_by_second_holder,
    t.account_id,
    t.partner_id,
    t.txn_ts,
    CAST(t.txn_ts AS DATE)                          AS txn_date,
    t.amount_eur,
    t.status = 'refunded'                           AS is_refunded,
    t.refund_ts,
    date_diff('day', CAST(t.txn_ts AS DATE), CAST(t.refund_ts AS DATE)) AS days_to_refund
FROM stg_partner_transactions AS t
JOIN stg_current_accounts AS a USING (account_id);

-- One row per product holding, including products held before the programme.
-- offer_id_in_period: the offer (if any) running for that product on the opening day.
CREATE OR REPLACE TABLE fct_product_opening AS
SELECT
    h.holding_id,
    h.customer_id,
    h.product_code,
    h.opened_at,
    h.opened_date,
    h.closed_at,
    h.closed_date,
    h.opened_date < DATE '2024-07-01'                          AS is_pre_programme,
    date_diff('day', h.opened_date, h.closed_date)             AS days_to_close,
    o.offer_id                                                 AS offer_id_in_period
FROM stg_product_holdings AS h
LEFT JOIN stg_product_offers AS o
       ON o.product_code = h.product_code
      AND h.opened_date BETWEEN o.start_date AND o.end_date;
