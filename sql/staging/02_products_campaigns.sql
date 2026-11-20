-- Staging: products, offers, holdings, campaign and assignment (synthetic data).

CREATE OR REPLACE TABLE stg_products AS
SELECT product_code, product_name, value_tier
FROM read_parquet('{raw}/products.parquet');

CREATE OR REPLACE TABLE stg_product_offers AS
SELECT
    offer_id,
    product_code,
    CAST(start_date AS DATE) AS start_date,
    CAST(end_date AS DATE)   AS end_date,
    CAST(reward_be AS INTEGER) AS reward_be,
    is_campaign_offer
FROM read_parquet('{raw}/product_offers.parquet');

CREATE OR REPLACE TABLE stg_product_holdings AS
SELECT
    holding_id,
    customer_id,
    product_code,
    opened_at,
    CAST(opened_at AS DATE) AS opened_date,
    closed_at,                      -- NULL while the product is still held
    CAST(closed_at AS DATE) AS closed_date
FROM read_parquet('{raw}/product_holdings.parquet');

CREATE OR REPLACE TABLE stg_campaigns AS
SELECT
    campaign_id,
    campaign_name,
    offer_id,
    CAST(start_date AS DATE) AS start_date,
    CAST(end_date AS DATE)   AS end_date,
    holdout_share,
    eligibility
FROM read_parquet('{raw}/campaigns.parquet');

CREATE OR REPLACE TABLE stg_campaign_assignment AS
SELECT
    campaign_id,
    customer_id,
    "group" AS assignment_group,    -- 'treatment' or 'holdout'
    assigned_at
FROM read_parquet('{raw}/campaign_assignment.parquet');
