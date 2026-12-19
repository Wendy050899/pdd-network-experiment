-- Primary/secondary metric aggregates by design and arm.
-- Run: python scripts/run_sql.py sql/03_ab_primary_metrics.sql
-- Expected: two designs x two arms; cluster-level order conversion lift is
-- larger than user-level lift because of saturated peer spillover.
WITH seed_exposure AS (
    SELECT x.design, x.user_id, x.treatment, x.exposure
    FROM user_exposure x
    JOIN seed_users s ON s.user_id = x.user_id
),
seed_orders AS (
    SELECT
        design,
        user_id,
        COUNT(*) AS orders,
        SUM(amount) AS gmv,
        SUM(subsidy_cost) AS subsidy_cost,
        MAX(is_new_buyer) AS new_buyer,
        SUM(is_refunded) AS refund_orders
    FROM orders
    WHERE user_id <= 32000
    GROUP BY design, user_id
),
seed_shares AS (
    SELECT design, user_id, COUNT(*) AS shares
    FROM events
    WHERE event_type = 'share_click' AND user_id <= 32000
    GROUP BY design, user_id
),
base AS (
    SELECT
        e.design,
        e.treatment,
        u.user_id,
        u.is_new_user,
        COALESCE(o.orders, 0) AS orders,
        COALESCE(o.gmv, 0) AS gmv,
        COALESCE(o.subsidy_cost, 0) AS subsidy_cost,
        COALESCE(o.new_buyer, 0) AS new_buyer,
        COALESCE(o.refund_orders, 0) AS refund_orders,
        COALESCE(s.shares, 0) AS shares
    FROM seed_exposure e
    JOIN users u ON u.user_id = e.user_id
    LEFT JOIN seed_orders o ON o.design = e.design AND o.user_id = e.user_id
    LEFT JOIN seed_shares s ON s.design = e.design AND s.user_id = e.user_id
)
SELECT
    design,
    CASE treatment WHEN 0 THEN 'control' ELSE 'treatment' END AS arm,
    COUNT(*) AS n_users,
    AVG(CASE WHEN orders > 0 THEN 1.0 ELSE 0.0 END) AS order_conversion,
    AVG(orders) AS orders_per_user,
    AVG(gmv) AS gmv_per_user,
    AVG(subsidy_cost) AS subsidy_per_user,
    AVG(CASE WHEN shares > 0 THEN 1.0 ELSE 0.0 END) AS share_rate,
    AVG(CASE WHEN is_new_user = 1 AND new_buyer = 1 THEN 1.0 ELSE 0.0 END) AS new_buyer_rate_all_users,
    SUM(CASE WHEN is_new_user = 1 AND new_buyer = 1 THEN 1.0 ELSE 0.0 END)
        / NULLIF(SUM(CASE WHEN is_new_user = 1 THEN 1.0 ELSE 0.0 END), 0)
        AS new_buyer_rate_among_new_users,
    SUM(refund_orders) / NULLIF(SUM(orders), 0) AS refund_rate
FROM base
GROUP BY design, treatment
ORDER BY design, arm;
