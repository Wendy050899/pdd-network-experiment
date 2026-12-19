-- First / second / multiple purchase layers by design and arm.
-- Run: python scripts/run_sql.py sql/12_repurchase_layers.sql
WITH per_user AS (
    SELECT design, user_id, COUNT(*) AS orders
    FROM orders
    WHERE user_id <= 32000
    GROUP BY design, user_id
),
seed_exposure AS (
    SELECT design, user_id, treatment FROM user_exposure
    JOIN seed_users USING (user_id)
),
base AS (
    SELECT
        e.design,
        e.treatment,
        e.user_id,
        COALESCE(p.orders, 0) AS orders
    FROM seed_exposure e
    LEFT JOIN per_user p ON p.design = e.design AND p.user_id = e.user_id
),
layered AS (
    SELECT
        design,
        treatment,
        user_id,
        orders,
        CASE
            WHEN orders = 0 THEN '0_no_purchase'
            WHEN orders = 1 THEN '1_first_purchase'
            WHEN orders = 2 THEN '2_second_purchase'
            ELSE '3_multiple_purchase'
        END AS order_layer
    FROM base
)
SELECT
    design,
    CASE treatment WHEN 0 THEN 'control' ELSE 'treatment' END AS arm,
    order_layer,
    COUNT(*) AS users,
    ROUND(COUNT(*) * 1.0 / SUM(COUNT(*)) OVER (PARTITION BY design, treatment), 4) AS share_of_arm
FROM layered
GROUP BY design, treatment, order_layer
ORDER BY design, arm, order_layer;
