-- Data-quality checks for the planted issues (synthetic data).
-- One table per issue, then dq_summary with one row per check.
-- See docs/data_quality.md for what each check means and how the model handles it.
-- These tables never read the ground truth; validate.py --sql compares them with it.

-- 1. Re-sent ledger earns: same member, type, source, action time and amount, new ledger_id.
CREATE OR REPLACE TABLE dq_duplicate_ledger_earns AS
SELECT
    (SELECT count(*) FROM read_parquet('{raw}/beeeuro_ledger.parquet'))
        - (SELECT count(*) FROM stg_beeeuro_ledger)                       AS rows_removed,
    (SELECT sum(amount_be) FROM read_parquet('{raw}/beeeuro_ledger.parquet'))
        - (SELECT sum(amount_be) FROM stg_beeeuro_ledger)                 AS be_removed;

-- 2. Partner transactions loaded twice (exact duplicate rows).
CREATE OR REPLACE TABLE dq_duplicate_partner_txns AS
SELECT
    (SELECT count(*) FROM read_parquet('{raw}/partner_transactions.parquet'))
        - (SELECT count(*) FROM stg_partner_transactions)                 AS rows_removed,
    (SELECT sum(amount_eur) FROM read_parquet('{raw}/partner_transactions.parquet'))
        - (SELECT sum(amount_eur) FROM stg_partner_transactions)          AS eur_removed;

-- 3. Late credits: earns credited in a later month (or year) than the action.
CREATE OR REPLACE TABLE dq_late_credits AS
SELECT
    action_month,
    count(*)                                                              AS earn_credits,
    count(*) FILTER (WHERE credited_in_later_month)                       AS credited_next_month,
    count(*) FILTER (WHERE year(credited_date) > year(action_date))       AS credited_next_year,
    sum(amount_be) FILTER (WHERE credited_in_later_month)                 AS be_credited_next_month,
    max(credit_lag_hours)                                                 AS max_credit_lag_hours
FROM fct_beeeuro_ledger
WHERE is_earn
GROUP BY action_month;

-- 4. Reversals, by how long after the earn they came (30-day MAE rule).
CREATE OR REPLACE TABLE dq_reversals AS
SELECT
    e.entry_type                                                          AS earn_type,
    count(*) FILTER (WHERE date_diff('day', e.action_date, CAST(e.reversal_action_ts AS DATE)) <= 30) AS within_30d,
    count(*) FILTER (WHERE date_diff('day', e.action_date, CAST(e.reversal_action_ts AS DATE)) > 30)  AS after_30d,
    -sum(r.amount_be)                                                     AS be_reversed
FROM fct_beeeuro_ledger AS e
JOIN fct_beeeuro_ledger AS r ON r.ledger_id = e.reversal_ledger_id
GROUP BY e.entry_type;

-- 5. Unrecovered refunds: the purchase was refunded (or product cancelled), but the
--    earn was never reversed because it had already been converted to EUR at year end.
--    A cost to the bank. These earns are already inside net BE€ issued.
CREATE OR REPLACE TABLE dq_unrecovered_refunds AS
SELECT
    ledger_id,
    member_id,
    entry_type,
    underlying_void_reason,
    amount_be,
    action_date,
    action_month,
    CAST(underlying_void_ts AS DATE)                                      AS refund_date,
    strftime(underlying_void_ts, '%Y-%m')                                 AS refund_month,
    days_to_void
FROM fct_beeeuro_ledger
WHERE is_unrecovered_void;

-- 6. Manual goodwill credits (not earns: excluded from MAE).
CREATE OR REPLACE TABLE dq_goodwill AS
SELECT count(*) AS credits, sum(amount_be) AS be_issued, count(DISTINCT member_id) AS members
FROM fct_beeeuro_ledger
WHERE entry_type = 'goodwill';

-- 7. Joint accounts: purchases by the second holder, credited to the main holder.
CREATE OR REPLACE TABLE dq_joint_account_credits AS
SELECT
    (SELECT count(*) FROM stg_current_accounts WHERE is_joint)            AS joint_accounts,
    count(*)                                                              AS second_holder_purchases,
    count(l.ledger_id)                                                    AS earns_credited_to_main_holder,
    sum(l.amount_be)                                                      AS be_credited_to_main_holder
FROM fct_partner_transaction AS t
LEFT JOIN fct_beeeuro_ledger AS l
       ON l.source_id = t.txn_id AND l.entry_type = 'earn_partner'
WHERE t.paid_by_second_holder;

-- 8. Opt-outs, and any BeeEuro activity after opting out (should be none).
CREATE OR REPLACE TABLE dq_opt_outs AS
SELECT
    count(*)                                                              AS members_opted_out,
    (SELECT count(*) FROM fct_beeeuro_ledger AS l
     JOIN dim_customer AS c ON c.customer_id = l.member_id
     WHERE c.opted_out_at IS NOT NULL AND l.action_ts >= c.opted_out_at)  AS entries_after_opt_out
FROM dim_customer
WHERE opted_out_at IS NOT NULL;

-- Summary: one row per check.
CREATE OR REPLACE TABLE dq_summary AS
SELECT * FROM (
    SELECT 1 AS check_order, 'duplicate_ledger_earns' AS check_name,
           'Earns re-sent with a new ledger_id' AS issue,
           rows_removed AS rows_affected, be_removed AS be_impact,
           'Removed in stg_beeeuro_ledger (keep lowest ledger_id)' AS handling
    FROM dq_duplicate_ledger_earns
    UNION ALL
    SELECT 2, 'duplicate_partner_txns', 'Partner transactions loaded twice',
           rows_removed, NULL, 'Removed in stg_partner_transactions (SELECT DISTINCT)'
    FROM dq_duplicate_partner_txns
    UNION ALL
    SELECT 3, 'late_credits_next_month', 'Earn credited in a later month than the action',
           sum(credited_next_month), sum(be_credited_next_month),
           'MAE uses action date and closes at month end + 3 days'
    FROM dq_late_credits
    UNION ALL
    SELECT 4, 'late_credits_next_year', 'Earn credited in a later year than the action',
           sum(credited_next_year), NULL, 'As above; also lands after the year-end conversion'
    FROM dq_late_credits
    UNION ALL
    SELECT 5, 'credit_lag_over_48h', 'Credit more than 48h after the action (expected 0)',
           (SELECT count(*) FROM fct_beeeuro_ledger WHERE is_earn AND credit_lag_hours > 48), NULL,
           'Sanity check'
    UNION ALL
    SELECT 6, 'reversals_within_30d', 'Earn reversed within 30 days of the action',
           sum(within_30d), NULL, 'Earn excluded from MAE'
    FROM dq_reversals
    UNION ALL
    SELECT 7, 'reversals_after_30d', 'Earn reversed more than 30 days after the action',
           sum(after_30d), NULL, 'Earn still counts for MAE'
    FROM dq_reversals
    UNION ALL
    SELECT 8, 'unrecovered_refunds', 'Refund/cancellation after year-end cash-out, never clawed back',
           count(*), sum(amount_be),
           'Cost to the bank; excluded from MAE if within 30 days; shown inside net issued'
    FROM dq_unrecovered_refunds
    UNION ALL
    SELECT 9, 'goodwill_credits', 'Manual goodwill credit', credits, be_issued,
           'Not an earn: excluded from MAE; included in BE€ issued'
    FROM dq_goodwill
    UNION ALL
    SELECT 10, 'joint_accounts', 'Joint current accounts', joint_accounts, NULL,
           'Coins and MAE go to the main holder'
    FROM dq_joint_account_credits
    UNION ALL
    SELECT 11, 'second_holder_purchases', 'Partner purchase paid by the second holder',
           second_holder_purchases, be_credited_to_main_holder, 'Credited to and counted for the main holder'
    FROM dq_joint_account_credits
    UNION ALL
    SELECT 12, 'opt_outs', 'Members who opted out', members_opted_out, NULL,
           'Left out of registered members from the opt-out month'
    FROM dq_opt_outs
    UNION ALL
    SELECT 13, 'entries_after_opt_out', 'BeeEuro entries after opting out (expected 0)',
           entries_after_opt_out, NULL, 'Sanity check'
    FROM dq_opt_outs
    UNION ALL
    SELECT 14, 'negative_balances', 'Member-months with a negative balance (expected 0)',
           (SELECT count(*) FROM fct_member_month WHERE balance_end_be < 0), NULL, 'Sanity check'
)
ORDER BY check_order;
