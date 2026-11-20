-- Staging: customers, current accounts, programme registrations (synthetic data).
-- One table per raw file, typed and renamed. No business logic here.

CREATE OR REPLACE TABLE stg_customers AS
SELECT
    customer_id,
    CAST(birth_date AS DATE)     AS birth_date,
    region,
    CAST(customer_since AS DATE) AS customer_since
FROM read_parquet('{raw}/customers.parquet');

CREATE OR REPLACE TABLE stg_current_accounts AS
SELECT
    account_id,
    main_holder_id,
    second_holder_id,               -- NULL unless the account is joint
    is_joint,
    CAST(opened_date AS DATE) AS opened_date,
    account_type
FROM read_parquet('{raw}/current_accounts.parquet');

CREATE OR REPLACE TABLE stg_programme_registrations AS
SELECT
    customer_id,
    registered_at,
    CAST(registered_at AS DATE) AS registration_date,
    opted_out_at,                   -- NULL unless the member opted out
    channel
FROM read_parquet('{raw}/programme_registrations.parquet');
