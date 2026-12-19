-- Historical baseline distribution for threshold calibration.
-- Run: python scripts/run_sql.py sql/11_threshold_baseline.sql
-- Excludes promo days and the 2025-08-22..08-28 incident from the baseline.
WITH daily AS (
    SELECT
        date,
        is_promo,
        SUM(groups_created) AS groups_created,
        SUM(groups_formed) AS groups_formed,
        SUM(paid_orders) AS paid_orders,
        SUM(gmv) AS gmv,
        SUM(subsidy_cost) AS subsidy_cost,
        SUM(refund_orders) AS refund_orders,
        SUM(complaints) AS complaints
    FROM ops_group_daily
    GROUP BY date, is_promo
),
long_metrics AS (
    SELECT 'group_formation_rate' AS metric, date, is_promo,
           groups_formed * 1.0 / groups_created AS value FROM daily
    UNION ALL
    SELECT 'paid_conversion', date, is_promo, paid_orders * 1.0 / groups_formed FROM daily
    UNION ALL
    SELECT 'refund_rate', date, is_promo, refund_orders * 1.0 / paid_orders FROM daily
    UNION ALL
    SELECT 'complaint_rate_per_10k', date, is_promo, complaints * 10000.0 / paid_orders FROM daily
    UNION ALL
    SELECT 'aov', date, is_promo, gmv / paid_orders FROM daily
    UNION ALL
    SELECT 'subsidy_roi', date, is_promo, gmv / subsidy_cost FROM daily
    UNION ALL
    SELECT 'subsidy_per_paid_order', date, is_promo, subsidy_cost / paid_orders FROM daily
),
baseline AS (
    SELECT *
    FROM long_metrics
    WHERE is_promo = 0
      AND date NOT BETWEEN DATE '2025-08-22' AND DATE '2025-08-28'
)
SELECT
    metric,
    COUNT(*) AS n_days,
    ROUND(AVG(value), 6) AS mean,
    ROUND(STDDEV_SAMP(value), 6) AS std,
    ROUND(quantile_cont(value, 0.05), 6) AS p05,
    ROUND(quantile_cont(value, 0.95), 6) AS p95,
    ROUND(MIN(value), 6) AS min_value,
    ROUND(MAX(value), 6) AS max_value,
    ROUND(AVG(value) - 3 * STDDEV_SAMP(value), 6) AS lower_3sigma,
    ROUND(AVG(value) + 3 * STDDEV_SAMP(value), 6) AS upper_3sigma
FROM baseline
GROUP BY metric
ORDER BY metric;
