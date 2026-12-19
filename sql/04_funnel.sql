-- Social-fission funnel by design and arm.
-- Run: python scripts/run_sql.py sql/04_funnel.sql
-- Uses CTEs + window LAG for step-to-step conversion. The funnel is
-- user-level: each step counts distinct seed users with at least one event.
WITH seed_exposure AS (
    SELECT design, user_id, treatment FROM user_exposure
    JOIN seed_users USING (user_id)
),
event_steps AS (
    SELECT '2_share_click' AS step, 2 AS step_order, design, user_id
    FROM events
    WHERE event_type = 'share_click' AND user_id <= 32000
    UNION ALL
    SELECT '3_invite_click', 3, design, user_id
    FROM events
    WHERE event_type = 'invite_click' AND user_id <= 32000
    UNION ALL
    SELECT '4_group_join', 4, design, user_id
    FROM events
    WHERE event_type = 'group_join' AND user_id <= 32000
    UNION ALL
    SELECT '5_group_formed', 5, design, user_id
    FROM events
    WHERE event_type = 'group_formed' AND user_id <= 32000
    UNION ALL
    SELECT '6_order_paid', 6, design, user_id
    FROM events
    WHERE event_type = 'order_paid' AND user_id <= 32000
),
steps AS (
    SELECT '1_exposed' AS step, 1 AS step_order, design, user_id, treatment
    FROM seed_exposure
    UNION ALL
    SELECT s.step, s.step_order, s.design, s.user_id, e.treatment
    FROM event_steps s
    JOIN seed_exposure e ON e.design = s.design AND e.user_id = s.user_id
),
step_users AS (
    SELECT design, treatment, step, step_order, COUNT(DISTINCT user_id) AS n_users
    FROM steps
    GROUP BY design, treatment, step, step_order
),
with_prev AS (
    SELECT
        design,
        treatment,
        step,
        step_order,
        n_users,
        LAG(n_users) OVER (PARTITION BY design, treatment ORDER BY step_order) AS prev_users
    FROM step_users
)
SELECT
    design,
    CASE treatment WHEN 0 THEN 'control' ELSE 'treatment' END AS arm,
    step,
    step_order,
    n_users,
    prev_users,
    ROUND(n_users / NULLIF(prev_users, 0), 4) AS step_conversion,
    ROUND(n_users / MAX(CASE WHEN step_order = 1 THEN n_users END)
          OVER (PARTITION BY design, treatment), 4) AS conversion_from_exposed
FROM with_prev
ORDER BY design, arm, step_order;
