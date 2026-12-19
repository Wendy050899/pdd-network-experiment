-- Consecutive-day social sharing recognition.
-- Run: python scripts/run_sql.py sql/06_consecutive_behavior.sql
-- Uses LAG over distinct share dates to flag users who share on consecutive
-- calendar days. This is a compact example of consecutive-behaviour detection.
WITH share_days AS (
    SELECT
        e.design,
        e.user_id,
        x.treatment,
        CAST(e.event_time AS DATE) AS share_date
    FROM events e
    JOIN user_exposure x
      ON x.design = e.design AND x.user_id = e.user_id
    WHERE e.event_type = 'share_click'
      AND e.user_id <= 32000
    GROUP BY e.design, e.user_id, x.treatment, CAST(e.event_time AS DATE)
),
with_prev AS (
    SELECT
        design,
        user_id,
        treatment,
        share_date,
        LAG(share_date) OVER (PARTITION BY design, user_id ORDER BY share_date) AS prev_share_date
    FROM share_days
),
per_user AS (
    SELECT
        design,
        user_id,
        treatment,
        COUNT(*) AS share_days,
        MAX(CASE
            WHEN prev_share_date IS NOT NULL
             AND DATE_DIFF('day', prev_share_date, share_date) = 1
            THEN 1 ELSE 0 END) AS has_consecutive_share
    FROM with_prev
    GROUP BY design, user_id, treatment
)
SELECT
    design,
    CASE treatment WHEN 0 THEN 'control' ELSE 'treatment' END AS arm,
    COUNT(*) AS users_with_share,
    ROUND(AVG(share_days), 3) AS avg_share_days,
    SUM(has_consecutive_share) AS users_with_consecutive_share,
    ROUND(AVG(has_consecutive_share), 4) AS consecutive_share_user_rate
FROM per_user
GROUP BY design, treatment
ORDER BY design, arm;
