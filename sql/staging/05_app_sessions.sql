-- Staging: mobile app sessions (synthetic data).

CREATE OR REPLACE TABLE stg_app_sessions AS
SELECT
    session_id,
    customer_id,
    session_start,
    CAST(session_start AS DATE) AS session_date,
    duration_sec,
    viewed_beeeuro_hub,
    action                          -- NULL, 'register', 'redeem' or 'year_end_conversion'
FROM read_parquet('{raw}/app_sessions.parquet');
