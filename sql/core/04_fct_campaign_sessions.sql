-- Core star schema: campaign assignment and app sessions (synthetic data).

-- One row per member assigned to a campaign, with the outcome:
-- did they open a savings account during the campaign window, and were they paid?
CREATE OR REPLACE TABLE fct_campaign_assignment AS
SELECT
    a.campaign_id,
    a.customer_id                                   AS member_id,
    a.assignment_group,
    a.assigned_at,
    s.holding_id IS NOT NULL                        AS opened_savings_in_window,
    s.opened_at                                     AS savings_opened_at,
    p.ledger_id IS NOT NULL                         AS received_payout,
    coalesce(p.amount_be, 0)                        AS payout_be
FROM stg_campaign_assignment AS a
JOIN stg_campaigns AS c USING (campaign_id)
LEFT JOIN stg_product_holdings AS s
       ON s.customer_id = a.customer_id
      AND s.product_code = 'SAVINGS'
      AND s.opened_date BETWEEN c.start_date AND c.end_date
LEFT JOIN stg_beeeuro_ledger AS p
       ON p.member_id = a.customer_id
      AND p.campaign_id = a.campaign_id
      AND p.entry_type = 'earn_campaign';

-- One row per app session.
CREATE OR REPLACE TABLE fct_app_session AS
SELECT
    session_id,
    customer_id,
    session_start,
    session_date,
    CAST(strftime(session_date, '%Y%m%d') AS INTEGER) AS session_date_key,
    duration_sec,
    viewed_beeeuro_hub,
    action
FROM stg_app_sessions;
