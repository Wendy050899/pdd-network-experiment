-- Repurchase interval (days between first and second paid order).
-- Run: python scripts/run_sql.py sql/13_repurchase_interval.sql
WITH ranked AS (
    SELECT
        design,
        user_id,
        order_time,
        order_id,
        ROW_NUMBER() OVER (PARTITION BY design, user_id ORDER BY order_time, order_id) AS rn
    FROM orders
    WHERE user_id <= 32000
),
first_second AS (
    SELECT
        design,
        user_id,
        MAX(CASE WHEN rn = 1 THEN order_time END) AS first_order_time,
        MAX(CASE WHEN rn = 2 THEN order_time END) AS second_order_time
    FROM ranked
    WHERE rn <= 2
    GROUP BY design, user_id
),
seed_exposure AS (
    SELECT design, user_id, treatment FROM user_exposure
    JOIN seed_users USING (user_id)
)
SELECT
    f.design,
    CASE e.treatment WHEN 0 THEN 'control' ELSE 'treatment' END AS arm,
    COUNT(*) AS repeaters,
    ROUND(AVG(DATE_DIFF('day', first_order_time, second_order_time)), 3) AS avg_days,
    ROUND(MEDIAN(DATE_DIFF('day', first_order_time, second_order_time)), 3) AS median_days,
    ROUND(quantile_cont(DATE_DIFF('day', first_order_time, second_order_time), 0.25), 3) AS p25_days,
    ROUND(quantile_cont(DATE_DIFF('day', first_order_time, second_order_time), 0.75), 3) AS p75_days
FROM first_second f
JOIN seed_exposure e ON e.design = f.design AND e.user_id = f.user_id
WHERE f.second_order_time IS NOT NULL
GROUP BY f.design, e.treatment
ORDER BY f.design, arm;
