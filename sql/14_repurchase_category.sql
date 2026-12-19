-- Repurchase differences by first-order category.
-- Run: python scripts/run_sql.py sql/14_repurchase_category.sql
WITH ranked AS (
    SELECT
        design,
        user_id,
        order_time,
        order_id,
        category,
        ROW_NUMBER() OVER (PARTITION BY design, user_id ORDER BY order_time, order_id) AS rn
    FROM orders
    WHERE user_id <= 32000
),
per_user AS (
    SELECT
        design,
        user_id,
        COUNT(*) AS orders,
        MAX(CASE WHEN rn = 1 THEN category END) AS first_category,
        MAX(CASE WHEN rn = 1 THEN order_time END) AS first_order_time,
        MAX(CASE WHEN rn = 2 THEN order_time END) AS second_order_time
    FROM ranked
    GROUP BY design, user_id
),
seed_exposure AS (
    SELECT design, user_id, treatment FROM user_exposure
    JOIN seed_users USING (user_id)
)
SELECT
    p.design,
    CASE e.treatment WHEN 0 THEN 'control' ELSE 'treatment' END AS arm,
    p.first_category,
    COUNT(*) AS buyers,
    SUM(CASE WHEN p.orders >= 2 THEN 1 ELSE 0 END) AS repeaters,
    ROUND(AVG(CASE WHEN p.orders >= 2 THEN 1.0 ELSE 0.0 END), 4) AS repurchase_rate,
    ROUND(AVG(CASE WHEN p.orders >= 2
        THEN DATE_DIFF('day', p.first_order_time, p.second_order_time) END), 3) AS avg_repurchase_days
FROM per_user p
JOIN seed_exposure e ON e.design = p.design AND e.user_id = p.user_id
WHERE p.orders >= 1
GROUP BY p.design, e.treatment, p.first_category
ORDER BY p.design, arm, repurchase_rate DESC;
