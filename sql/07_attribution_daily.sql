-- Daily overall operations metrics around the late-August 生鲜 incident.
-- Run: python scripts/run_sql.py sql/07_attribution_daily.sql
-- Baseline: 2025-08-04 .. 2025-08-17 (non-promo, pre-incident).
-- Incident: 2025-08-22 .. 2025-08-28.
WITH daily AS (
    SELECT
        date,
        is_promo,
        promo_name,
        SUM(groups_created) AS groups_created,
        SUM(groups_formed) AS groups_formed,
        SUM(joiners) AS joiners,
        SUM(paid_orders) AS paid_orders,
        SUM(gmv) AS gmv,
        SUM(subsidy_cost) AS subsidy_cost,
        SUM(refund_orders) AS refund_orders,
        SUM(complaints) AS complaints,
        ROUND(SUM(groups_formed) * 1.0 / SUM(groups_created), 6) AS group_formation_rate,
        ROUND(SUM(paid_orders) * 1.0 / SUM(groups_formed), 6) AS paid_conversion,
        ROUND(SUM(gmv) / SUM(subsidy_cost), 4) AS subsidy_roi
    FROM ops_group_daily
    GROUP BY date, is_promo, promo_name
),
baseline AS (
    SELECT
        AVG(group_formation_rate) AS baseline_rate,
        STDDEV_SAMP(group_formation_rate) AS baseline_sd,
        COUNT(*) AS baseline_days
    FROM daily
    WHERE date BETWEEN DATE '2025-08-04' AND DATE '2025-08-17'
)
SELECT
    d.date,
    d.is_promo,
    d.promo_name,
    d.groups_created,
    d.groups_formed,
    d.group_formation_rate,
    d.paid_conversion,
    d.gmv,
    d.subsidy_cost,
    d.subsidy_roi,
    d.refund_orders,
    d.complaints,
    b.baseline_rate,
    b.baseline_sd,
    ROUND(b.baseline_rate - 3 * b.baseline_sd, 6) AS baseline_lower_3sigma,
    ROUND(b.baseline_rate + 3 * b.baseline_sd, 6) AS baseline_upper_3sigma,
    CASE
        WHEN d.date BETWEEN DATE '2025-08-04' AND DATE '2025-08-17' THEN 'baseline'
        WHEN d.date BETWEEN DATE '2025-08-22' AND DATE '2025-08-28' THEN 'incident'
        ELSE 'other'
    END AS period
FROM daily d
CROSS JOIN baseline b
ORDER BY d.date;
