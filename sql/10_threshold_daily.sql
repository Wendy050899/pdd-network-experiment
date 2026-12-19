-- Daily metrics used to calibrate alert thresholds.
-- Run: python scripts/run_sql.py sql/10_threshold_daily.sql
-- Rate metrics are daily aggregates; complaint rate is per 10,000 paid orders.
WITH daily AS (
    SELECT
        date,
        is_promo,
        promo_name,
        SUM(groups_created) AS groups_created,
        SUM(groups_formed) AS groups_formed,
        SUM(paid_orders) AS paid_orders,
        SUM(gmv) AS gmv,
        SUM(subsidy_cost) AS subsidy_cost,
        SUM(refund_orders) AS refund_orders,
        SUM(complaints) AS complaints
    FROM ops_group_daily
    GROUP BY date, is_promo, promo_name
)
SELECT
    date,
    is_promo,
    promo_name,
    groups_created,
    groups_formed,
    paid_orders,
    ROUND(groups_formed * 1.0 / groups_created, 6) AS group_formation_rate,
    ROUND(paid_orders * 1.0 / groups_formed, 6) AS paid_conversion,
    ROUND(refund_orders * 1.0 / paid_orders, 6) AS refund_rate,
    ROUND(complaints * 10000.0 / paid_orders, 4) AS complaint_rate_per_10k,
    ROUND(gmv / paid_orders, 4) AS aov,
    ROUND(gmv / subsidy_cost, 4) AS subsidy_roi,
    ROUND(subsidy_cost / paid_orders, 4) AS subsidy_per_paid_order
FROM daily
ORDER BY date;
