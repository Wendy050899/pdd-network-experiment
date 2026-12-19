-- Basic integrity checks for the generated experiment tables.
-- Run: python scripts/run_sql.py sql/01_data_quality.sql
-- Expected: all duplicate/orphan checks are 0; seed_users = 32,000.
WITH checks AS (
    SELECT 'seed_users' AS check_name, CAST(COUNT(*) AS DOUBLE) AS value, 32000 AS expected
    FROM seed_users
    UNION ALL
    SELECT 'total_users', CAST(COUNT(*) AS DOUBLE), NULL FROM users
    UNION ALL
    SELECT 'duplicate_event_ids', CAST(COUNT(*) - COUNT(DISTINCT event_id) AS DOUBLE), 0 FROM events
    UNION ALL
    SELECT 'duplicate_order_ids', CAST(COUNT(*) - COUNT(DISTINCT order_id) AS DOUBLE), 0 FROM orders
    UNION ALL
    SELECT 'duplicate_user_ids', CAST(COUNT(*) - COUNT(DISTINCT user_id) AS DOUBLE), 0 FROM users
    UNION ALL
    SELECT 'orphan_event_users', CAST(COUNT(*) AS DOUBLE), 0
    FROM events e LEFT JOIN users u ON e.user_id = u.user_id WHERE u.user_id IS NULL
    UNION ALL
    SELECT 'orphan_order_users', CAST(COUNT(*) AS DOUBLE), 0
    FROM orders o LEFT JOIN users u ON o.user_id = u.user_id WHERE u.user_id IS NULL
    UNION ALL
    SELECT 'paid_events_without_order', CAST(COUNT(*) AS DOUBLE), 0
    FROM events e LEFT JOIN orders o ON e.order_id = o.order_id
    WHERE e.event_type = 'order_paid' AND o.order_id IS NULL
    UNION ALL
    SELECT 'orders_without_paid_event', CAST(COUNT(*) AS DOUBLE), 0
    FROM orders o LEFT JOIN events e
      ON o.order_id = e.order_id AND e.event_type = 'order_paid'
    WHERE e.order_id IS NULL
    UNION ALL
    SELECT 'events_outside_window', CAST(COUNT(*) AS DOUBLE), 0
    FROM events
    WHERE event_time < TIMESTAMP '2025-09-01 00:00:00'
       OR event_time >= TIMESTAMP '2025-09-15 00:00:00'
    UNION ALL
    SELECT 'orders_outside_window', CAST(COUNT(*) AS DOUBLE), 0
    FROM orders
    WHERE order_time < TIMESTAMP '2025-09-01 00:00:00'
       OR order_time >= TIMESTAMP '2025-09-15 00:00:00'
    UNION ALL
    SELECT 'negative_amounts', CAST(COUNT(*) AS DOUBLE), 0
    FROM orders WHERE amount <= 0 OR subsidy_cost < 0
    UNION ALL
    SELECT 'assignment_user_rows', CAST(COUNT(*) AS DOUBLE), 32000
    FROM experiment_assignment WHERE design = 'user'
    UNION ALL
    SELECT 'assignment_cluster_rows', CAST(COUNT(*) AS DOUBLE), 400
    FROM experiment_assignment WHERE design = 'cluster'
    UNION ALL
    SELECT 'srm_user_control', CAST(COUNT(*) AS DOUBLE), 16000
    FROM experiment_assignment WHERE design = 'user' AND variant = 'control'
    UNION ALL
    SELECT 'srm_user_treatment', CAST(COUNT(*) AS DOUBLE), 16000
    FROM experiment_assignment WHERE design = 'user' AND variant = 'treatment'
    UNION ALL
    SELECT 'srm_cluster_control', CAST(COUNT(*) AS DOUBLE), 200
    FROM experiment_assignment WHERE design = 'cluster' AND variant = 'control'
    UNION ALL
    SELECT 'srm_cluster_treatment', CAST(COUNT(*) AS DOUBLE), 200
    FROM experiment_assignment WHERE design = 'cluster' AND variant = 'treatment'
)
SELECT check_name, value, expected,
       CASE
         WHEN expected IS NULL THEN 'INFO'
         WHEN value = expected THEN 'PASS'
         ELSE 'FAIL'
       END AS status
FROM checks
ORDER BY status DESC, check_name;
