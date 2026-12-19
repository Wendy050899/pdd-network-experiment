-- Root-cause validation for the late-August 生鲜 subsidy incident.
-- Run: python scripts/run_sql.py sql/09_attribution_validation.sql
-- Compares affected vs unaffected slices before and during the incident.
WITH base AS (
    SELECT
        *,
        CASE
            WHEN date BETWEEN DATE '2025-08-04' AND DATE '2025-08-17' THEN 'baseline'
            WHEN date BETWEEN DATE '2025-08-22' AND DATE '2025-08-28' THEN 'incident'
            ELSE NULL
        END AS period
    FROM ops_group_daily
),
slices AS (
    SELECT 'affected_all' AS analysis, 'paid_ads / 生鲜 / tier3-4' AS slice, period,
           groups_created, groups_formed, paid_orders, gmv, subsidy_cost, refund_orders, complaints
    FROM base
    WHERE period IS NOT NULL AND channel = 'paid_ads' AND category = '生鲜' AND city_tier IN (3, 4)
    UNION ALL
    SELECT 'affected_new', 'paid_ads / 生鲜 / tier3-4 / new', period,
           groups_created, groups_formed, paid_orders, gmv, subsidy_cost, refund_orders, complaints
    FROM base
    WHERE period IS NOT NULL AND channel = 'paid_ads' AND category = '生鲜' AND city_tier IN (3, 4)
      AND user_type = 'new'
    UNION ALL
    SELECT 'affected_old', 'paid_ads / 生鲜 / tier3-4 / old', period,
           groups_created, groups_formed, paid_orders, gmv, subsidy_cost, refund_orders, complaints
    FROM base
    WHERE period IS NOT NULL AND channel = 'paid_ads' AND category = '生鲜' AND city_tier IN (3, 4)
      AND user_type = 'old'
    UNION ALL
    SELECT 'unaffected_city', 'paid_ads / 生鲜 / tier1-2', period,
           groups_created, groups_formed, paid_orders, gmv, subsidy_cost, refund_orders, complaints
    FROM base
    WHERE period IS NOT NULL AND channel = 'paid_ads' AND category = '生鲜' AND city_tier IN (1, 2)
    UNION ALL
    SELECT 'unaffected_category', 'paid_ads / other categories / tier3-4', period,
           groups_created, groups_formed, paid_orders, gmv, subsidy_cost, refund_orders, complaints
    FROM base
    WHERE period IS NOT NULL AND channel = 'paid_ads' AND category <> '生鲜' AND city_tier IN (3, 4)
    UNION ALL
    SELECT 'unaffected_channel', 'other channels / 生鲜 / tier3-4', period,
           groups_created, groups_formed, paid_orders, gmv, subsidy_cost, refund_orders, complaints
    FROM base
    WHERE period IS NOT NULL AND channel <> 'paid_ads' AND category = '生鲜' AND city_tier IN (3, 4)
)
SELECT
    analysis,
    slice,
    period,
    SUM(groups_created) AS groups_created,
    SUM(groups_formed) AS groups_formed,
    ROUND(SUM(groups_formed) * 1.0 / SUM(groups_created), 6) AS group_formation_rate,
    SUM(paid_orders) AS paid_orders,
    ROUND(SUM(paid_orders) * 1.0 / SUM(groups_formed), 6) AS paid_conversion,
    ROUND(SUM(gmv), 2) AS gmv,
    ROUND(SUM(subsidy_cost), 2) AS subsidy_cost,
    ROUND(SUM(subsidy_cost) / NULLIF(SUM(paid_orders), 0), 4) AS subsidy_per_paid_order,
    ROUND(SUM(subsidy_cost) / NULLIF(SUM(groups_created), 0), 4) AS subsidy_per_created_group,
    ROUND(SUM(refund_orders) * 1.0 / NULLIF(SUM(paid_orders), 0), 6) AS refund_rate,
    SUM(complaints) AS complaints
FROM slices
GROUP BY analysis, slice, period
ORDER BY analysis, period;
