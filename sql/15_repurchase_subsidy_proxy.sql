-- Observed proxy for subsidy-dependent vs natural repurchase.
-- Run: python scripts/run_sql.py sql/15_repurchase_subsidy_proxy.sql
-- A repeater is classified using the second-order subsidy intensity and the
-- first-to-second order interval. This is only a proxy; the latent affinity
-- validation is done in the Python module.
WITH ranked AS (
    SELECT
        design,
        user_id,
        order_time,
        order_id,
        amount,
        subsidy_cost,
        ROW_NUMBER() OVER (PARTITION BY design, user_id ORDER BY order_time, order_id) AS rn
    FROM orders
    WHERE user_id <= 32000
),
per_user AS (
    SELECT
        design,
        user_id,
        MAX(CASE WHEN rn = 1 THEN order_time END) AS first_order_time,
        MAX(CASE WHEN rn = 2 THEN order_time END) AS second_order_time,
        MAX(CASE WHEN rn = 1 THEN subsidy_cost END) AS first_subsidy,
        MAX(CASE WHEN rn = 1 THEN amount END) AS first_amount,
        MAX(CASE WHEN rn = 2 THEN subsidy_cost END) AS second_subsidy,
        MAX(CASE WHEN rn = 2 THEN amount END) AS second_amount
    FROM ranked
    WHERE rn <= 2
    GROUP BY design, user_id
),
ratios AS (
    SELECT
        design,
        user_id,
        DATE_DIFF('day', first_order_time, second_order_time) AS interval_days,
        first_subsidy * 1.0 / first_amount AS first_subsidy_rate,
        second_subsidy * 1.0 / second_amount AS second_subsidy_rate
    FROM per_user
    WHERE second_order_time IS NOT NULL
),
medians AS (
    SELECT
        MEDIAN(second_subsidy_rate) AS median_subsidy_rate,
        MEDIAN(interval_days) AS median_interval_days
    FROM ratios
),
classified AS (
    SELECT
        r.*,
        CASE
            WHEN r.second_subsidy_rate >= m.median_subsidy_rate
             AND r.interval_days <= m.median_interval_days THEN 'likely_subsidy_dependent'
            WHEN r.second_subsidy_rate < m.median_subsidy_rate
             AND r.interval_days > m.median_interval_days THEN 'likely_natural'
            ELSE 'mixed'
        END AS proxy_segment
    FROM ratios r
    CROSS JOIN medians m
),
seed_exposure AS (
    SELECT design, user_id, treatment FROM user_exposure
    JOIN seed_users USING (user_id)
)
SELECT
    c.design,
    CASE e.treatment WHEN 0 THEN 'control' ELSE 'treatment' END AS arm,
    c.proxy_segment,
    COUNT(*) AS repeaters,
    ROUND(AVG(c.interval_days), 3) AS avg_interval_days,
    ROUND(AVG(c.second_subsidy_rate), 4) AS avg_second_subsidy_rate,
    ROUND(AVG(c.first_subsidy_rate), 4) AS avg_first_subsidy_rate,
    ROUND(COUNT(*) * 1.0 / SUM(COUNT(*)) OVER (PARTITION BY c.design, e.treatment), 4) AS share_of_repeaters
FROM classified c
JOIN seed_exposure e ON e.design = c.design AND e.user_id = c.user_id
GROUP BY c.design, e.treatment, c.proxy_segment
ORDER BY c.design, arm, proxy_segment;
