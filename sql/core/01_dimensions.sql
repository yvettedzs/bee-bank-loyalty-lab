-- Core star schema: dimensions (synthetic data).

-- Calendar: the 18-month window plus January 2026, when the last credits land.
CREATE OR REPLACE TABLE dim_date AS
SELECT
    CAST(strftime(d, '%Y%m%d') AS INTEGER)  AS date_key,
    CAST(d AS DATE)                         AS date,
    year(d)                                 AS year,
    month(d)                                AS month,
    strftime(d, '%Y-%m')                    AS year_month,
    CAST(date_trunc('month', d) AS DATE)    AS month_start,
    last_day(CAST(d AS DATE))               AS month_end,
    dayname(d)                              AS weekday
FROM generate_series(TIMESTAMP '2024-07-01', TIMESTAMP '2026-01-31', INTERVAL 1 DAY) AS t(d);

-- One row per reporting month (Jul 2024 - Dec 2025).
-- close_cutoff: the month closes at the end of the 3rd day after month end;
-- anything credited or recorded before close_cutoff is "known at close".
CREATE OR REPLACE TABLE dim_month AS
SELECT
    year_month,
    min(date)                                            AS month_start,
    max(date)                                            AS month_end,
    CAST(max(date) + INTERVAL 4 DAY AS TIMESTAMP)        AS close_cutoff,
    row_number() OVER (ORDER BY min(date)) - 1           AS month_index
FROM dim_date
WHERE date <= DATE '2025-12-31'
GROUP BY year_month;

-- Customers with their account role and programme membership.
CREATE OR REPLACE TABLE dim_customer AS
SELECT
    c.customer_id,
    c.birth_date,
    floor(date_diff('day', c.birth_date, DATE '2024-07-01') / 365.25)::INTEGER AS age_at_programme_start,
    CASE
        WHEN date_diff('day', c.birth_date, DATE '2024-07-01') / 365.25 < 18 THEN 'under 18'
        WHEN date_diff('day', c.birth_date, DATE '2024-07-01') / 365.25 < 35 THEN '18-34'
        WHEN date_diff('day', c.birth_date, DATE '2024-07-01') / 365.25 < 55 THEN '35-54'
        ELSE '55+'
    END                                                        AS age_band,
    c.region,
    c.customer_since,
    coalesce(main.account_id, second.account_id)               AS account_id,
    CASE
        WHEN main.account_id IS NOT NULL THEN 'main holder'
        WHEN second.account_id IS NOT NULL THEN 'second holder'
        ELSE 'no current account'
    END                                                        AS account_role,
    coalesce(main.is_joint, second.is_joint, FALSE)            AS is_joint_account,
    r.customer_id IS NOT NULL                                  AS is_member,
    r.registered_at,
    r.registration_date,
    r.opted_out_at
FROM stg_customers AS c
LEFT JOIN stg_current_accounts AS main   ON main.main_holder_id = c.customer_id
LEFT JOIN stg_current_accounts AS second ON second.second_holder_id = c.customer_id
LEFT JOIN stg_programme_registrations AS r ON r.customer_id = c.customer_id;

CREATE OR REPLACE TABLE dim_partner AS
SELECT partner_id, partner_name, category, cashback_rate FROM stg_partners;

CREATE OR REPLACE TABLE dim_product AS
SELECT product_code, product_name, value_tier FROM stg_products;

CREATE OR REPLACE TABLE dim_offer AS
SELECT o.offer_id, o.product_code, p.product_name, o.start_date, o.end_date, o.reward_be, o.is_campaign_offer
FROM stg_product_offers AS o
JOIN stg_products AS p USING (product_code);

CREATE OR REPLACE TABLE dim_campaign AS
SELECT * FROM stg_campaigns;
