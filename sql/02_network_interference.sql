-- SUTVA violation evidence for user-level vs cluster-level randomisation.
-- Run: python scripts/run_sql.py sql/02_network_interference.sql
-- Expected: user-level has ~50% cross-group edges and >80% control structural
-- contamination; cluster-level has 0 cross-group edges and 0 contamination.
WITH user_assign AS (
    SELECT user_id, variant FROM experiment_assignment WHERE design = 'user'
),
cluster_assign AS (
    SELECT cluster_id, variant FROM experiment_assignment WHERE design = 'cluster'
),
user_edges AS (
    SELECT
        'user' AS design,
        e.edge_id,
        e.user_id,
        e.friend_id,
        au.variant AS arm_user,
        av.variant AS arm_friend
    FROM social_edges e
    JOIN user_assign au ON au.user_id = e.user_id
    JOIN user_assign av ON av.user_id = e.friend_id
),
cluster_edges AS (
    SELECT
        'cluster' AS design,
        e.edge_id,
        e.user_id,
        e.friend_id,
        ac.variant AS arm_user,
        ac.variant AS arm_friend
    FROM social_edges e
    JOIN cluster_assign ac ON ac.cluster_id = e.cluster_id
),
edges_long AS (
    SELECT * FROM user_edges
    UNION ALL
    SELECT * FROM cluster_edges
),
edge_summary AS (
    SELECT
        design,
        COUNT(*) AS total_edges,
        COUNT(*) FILTER (WHERE arm_user <> arm_friend) AS cross_group_edges
    FROM edges_long
    GROUP BY design
),
control_summary AS (
    SELECT
        design,
        COUNT(*) AS control_users,
        COUNT(*) FILTER (WHERE exposure = 1) AS control_users_with_treated_neighbor
    FROM user_exposure
    WHERE treatment = 0
    GROUP BY design
),
invite_summary AS (
    SELECT
        design,
        COUNT(*) AS internal_invites,
        COUNT(*) FILTER (WHERE sender_group <> invitee_group) AS cross_group_invites,
        COUNT(DISTINCT CASE
            WHEN sender_group = 'treatment' AND invitee_group = 'control'
            THEN invitee_id END) AS control_users_actually_touched
    FROM events
    WHERE event_type = 'invite_sent' AND invitee_type = 'seed'
    GROUP BY design
)
SELECT
    e.design,
    e.total_edges,
    e.cross_group_edges,
    ROUND(e.cross_group_edges / e.total_edges, 6) AS cross_group_edge_ratio,
    c.control_users,
    c.control_users_with_treated_neighbor,
    ROUND(c.control_users_with_treated_neighbor / c.control_users, 6) AS structural_contamination_rate,
    i.control_users_actually_touched,
    ROUND(i.control_users_actually_touched / c.control_users, 6) AS actual_touch_rate,
    i.internal_invites,
    i.cross_group_invites,
    ROUND(i.cross_group_invites / i.internal_invites, 6) AS cross_group_invite_ratio
FROM edge_summary e
JOIN control_summary c USING (design)
JOIN invite_summary i USING (design)
ORDER BY e.design;
