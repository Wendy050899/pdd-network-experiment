-- Dimension contribution to the group-formation-rate change.
-- Run: python scripts/run_sql.py sql/08_attribution_contribution.sql
-- Exact decomposition:
--   w1*r1 - w0*r0 = w0*(r1-r0) + (w1-w0)*r0 + (w1-w0)*(r1-r0)
-- The three terms are rate effect, mix effect and interaction.  Summing
-- total_contribution_pp over any dimension gives the overall rate change.
WITH raw AS (
    SELECT
        date,
        channel,
        CAST(city_tier AS VARCHAR) AS city_tier,
        category,
        user_type,
        groups_created,
        groups_formed,
        CASE
            WHEN date BETWEEN DATE '2025-08-04' AND DATE '2025-08-17' THEN 'baseline'
            WHEN date BETWEEN DATE '2025-08-22' AND DATE '2025-08-28' THEN 'incident'
            ELSE NULL
        END AS period
    FROM ops_group_daily
),
segments AS (
    SELECT 'channel' AS dimension, channel AS segment, period, groups_created, groups_formed
    FROM raw WHERE period IS NOT NULL
    UNION ALL
    SELECT 'category', category, period, groups_created, groups_formed
    FROM raw WHERE period IS NOT NULL
    UNION ALL
    SELECT 'city_tier', city_tier, period, groups_created, groups_formed
    FROM raw WHERE period IS NOT NULL
    UNION ALL
    SELECT 'user_type', user_type, period, groups_created, groups_formed
    FROM raw WHERE period IS NOT NULL
),
agg AS (
    SELECT
        dimension,
        segment,
        SUM(CASE WHEN period = 'baseline' THEN groups_created ELSE 0 END) AS created_0,
        SUM(CASE WHEN period = 'baseline' THEN groups_formed ELSE 0 END) AS formed_0,
        SUM(CASE WHEN period = 'incident' THEN groups_created ELSE 0 END) AS created_1,
        SUM(CASE WHEN period = 'incident' THEN groups_formed ELSE 0 END) AS formed_1
    FROM segments
    GROUP BY dimension, segment
),
totals AS (
    SELECT
        dimension,
        SUM(created_0) AS total_created_0,
        SUM(created_1) AS total_created_1
    FROM agg
    GROUP BY dimension
),
calc AS (
    SELECT
        a.dimension,
        a.segment,
        a.created_0,
        a.created_1,
        a.formed_0,
        a.formed_1,
        a.created_0 * 1.0 / t.total_created_0 AS w0,
        a.created_1 * 1.0 / t.total_created_1 AS w1,
        a.formed_0 * 1.0 / a.created_0 AS r0,
        a.formed_1 * 1.0 / a.created_1 AS r1
    FROM agg a
    JOIN totals t USING (dimension)
)
SELECT
    dimension,
    segment,
    ROUND(r0, 6) AS baseline_rate,
    ROUND(r1, 6) AS incident_rate,
    ROUND(w0, 6) AS baseline_weight,
    ROUND(w1, 6) AS incident_weight,
    ROUND(100 * (r1 - r0), 4) AS rate_change_pp,
    ROUND(100 * w0 * (r1 - r0), 4) AS rate_effect_pp,
    ROUND(100 * (w1 - w0) * r0, 4) AS mix_effect_pp,
    ROUND(100 * (w1 - w0) * (r1 - r0), 4) AS interaction_pp,
    ROUND(100 * (w1 * r1 - w0 * r0), 4) AS total_contribution_pp,
    RANK() OVER (
        PARTITION BY dimension
        ORDER BY w1 * r1 - w0 * r0
    ) AS contribution_rank
FROM calc
ORDER BY dimension, contribution_rank;
