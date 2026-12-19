-- Signup-quarter cohort activity in experiment week 1 / week 2.
-- Run: python scripts/run_sql.py sql/05_retention_cohort.sql
-- This is a cohort-retention style query: cohort = signup quarter, retention =
-- share of the cohort with at least one paid order in the given experiment week.
WITH seed_exposure AS (
    SELECT design, user_id, treatment FROM user_exposure
    JOIN seed_users USING (user_id)
),
cohort_base AS (
    SELECT
        e.design,
        e.treatment,
        e.user_id,
        u.signup_date,
        CAST(EXTRACT(YEAR FROM u.signup_date) AS VARCHAR) || '-Q'
            || CAST(EXTRACT(QUARTER FROM u.signup_date) AS VARCHAR) AS signup_quarter
    FROM seed_exposure e
    JOIN users u ON u.user_id = e.user_id
),
cohort_sizes AS (
    SELECT design, treatment, signup_quarter, COUNT(*) AS n_users
    FROM cohort_base
    GROUP BY design, treatment, signup_quarter
),
order_weeks AS (
    SELECT
        o.design,
        o.user_id,
        CAST(FLOOR(DATE_DIFF('day', TIMESTAMP '2025-09-01', o.order_time) / 7.0) AS INTEGER) + 1 AS week_no
    FROM orders o
    WHERE o.user_id <= 32000
      AND o.order_time >= TIMESTAMP '2025-09-01 00:00:00'
      AND o.order_time < TIMESTAMP '2025-09-15 00:00:00'
),
retained AS (
    SELECT
        b.design,
        b.treatment,
        b.signup_quarter,
        w.week_no,
        COUNT(DISTINCT w.user_id) AS retained_users
    FROM cohort_base b
    JOIN order_weeks w ON w.design = b.design AND w.user_id = b.user_id
    GROUP BY b.design, b.treatment, b.signup_quarter, w.week_no
),
weeks AS (
    SELECT 1 AS week_no UNION ALL SELECT 2 AS week_no
)
SELECT
    c.design,
    CASE c.treatment WHEN 0 THEN 'control' ELSE 'treatment' END AS arm,
    c.signup_quarter,
    c.n_users,
    w.week_no,
    COALESCE(r.retained_users, 0) AS retained_users,
    ROUND(COALESCE(r.retained_users, 0) / c.n_users, 4) AS retention_rate
FROM cohort_sizes c
CROSS JOIN weeks w
LEFT JOIN retained r
  ON r.design = c.design
 AND r.treatment = c.treatment
 AND r.signup_quarter = c.signup_quarter
 AND r.week_no = w.week_no
ORDER BY c.design, arm, c.signup_quarter, w.week_no;
