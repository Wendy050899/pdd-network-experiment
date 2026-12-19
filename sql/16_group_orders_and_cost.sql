-- Group-order linkage and fully-loaded cost by design and arm.
-- Run: python scripts/run_sql.py sql/16_group_orders_and_cost.sql
-- Group orders are tagged by the simulation; fixed incentives are in the
-- incentive_ledger table (treatment only) and are added to order subsidy.
WITH seed_exposure AS (
    SELECT design, user_id, treatment
    FROM user_exposure
    JOIN seed_users USING (user_id)
),
order_user AS (
    SELECT
        design,
        user_id,
        COUNT(*) AS orders,
        COUNT(*) FILTER (WHERE order_type = 'group') AS group_orders,
        SUM(subsidy_cost) AS order_subsidy
    FROM orders
    WHERE user_id <= 32000
    GROUP BY design, user_id
),
ledger_user AS (
    SELECT design, user_id, SUM(cost) AS incentive_cost
    FROM incentive_ledger
    GROUP BY design, user_id
),
base AS (
    SELECT
        e.design,
        e.treatment,
        e.user_id,
        COALESCE(o.orders, 0) AS orders,
        COALESCE(o.group_orders, 0) AS group_orders,
        COALESCE(o.order_subsidy, 0) AS order_subsidy,
        COALESCE(l.incentive_cost, 0) AS incentive_cost
    FROM seed_exposure e
    LEFT JOIN order_user o ON o.design = e.design AND o.user_id = e.user_id
    LEFT JOIN ledger_user l ON l.design = e.design AND l.user_id = e.user_id
)
SELECT
    design,
    CASE treatment WHEN 0 THEN 'control' ELSE 'treatment' END AS arm,
    COUNT(*) AS n_users,
    SUM(orders) AS orders,
    SUM(group_orders) AS group_orders,
    ROUND(SUM(group_orders) * 1.0 / NULLIF(SUM(orders), 0), 6) AS group_order_share,
    ROUND(SUM(order_subsidy) / COUNT(*), 4) AS order_subsidy_per_user,
    ROUND(SUM(incentive_cost) / COUNT(*), 4) AS fixed_incentive_per_user,
    ROUND((SUM(order_subsidy) + SUM(incentive_cost)) / COUNT(*), 4) AS fully_loaded_subsidy_per_user,
    ROUND(SUM(order_subsidy), 2) AS order_subsidy_total,
    ROUND(SUM(incentive_cost), 2) AS fixed_incentive_total
FROM base
GROUP BY design, treatment
ORDER BY design, arm;
