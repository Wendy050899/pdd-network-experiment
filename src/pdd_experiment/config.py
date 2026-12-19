"""Central configuration and embedded simulation truth.

All dates are interpreted in Asia/Shanghai.  The experiment is simulated as a
14-day, two-arm social-fission experiment on a fixed seed population, with two
parallel randomisation schemes evaluated on the same seed users:

* ``user``   : independent user-level 50/50 randomisation
* ``cluster``: 50/50 randomisation of connected social communities

The tables are deliberately written as CSV/Parquet-friendly flat files so that
the whole project can be rebuilt with standard SQL + pandas tooling.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
REPORT_DIR = PROJECT_ROOT / "reports"
SQL_DIR = PROJECT_ROOT / "sql"
TRUTH_DIR = DATA_DIR / "truth"

SEED = 20250901
N_SEED = 32_000
N_CLUSTERS = 400

EXPERIMENT_START = datetime(2025, 9, 1, 0, 0, 0)
EXPERIMENT_DAYS = 14
EXPERIMENT_END = datetime(2025, 9, 15, 0, 0, 0)  # exclusive
PRE_PERIOD_DAYS = 28

OPS_START = date(2025, 3, 2)
OPS_END = date(2025, 8, 28)
OPS_INCIDENT_START = date(2025, 8, 22)
OPS_INCIDENT_END = date(2025, 8, 28)
OPS_PROMO_DATES = {
    date(2025, 3, 8),
    date(2025, 5, 20),
    date(2025, 6, 18),
    date(2025, 7, 17),
    date(2025, 8, 18),
}

CHANNELS = ["organic", "wechat_share", "paid_ads", "content", "offline"]
CHANNEL_PROBS = [0.25, 0.30, 0.20, 0.15, 0.10]
CHANNEL_LABELS = {
    "organic": "自然流量",
    "wechat_share": "微信裂变",
    "paid_ads": "付费投放",
    "content": "内容种草",
    "offline": "线下地推",
}

CITY_TIERS = [1, 2, 3, 4]
CITY_TIER_PROBS = [0.12, 0.25, 0.35, 0.28]

CATEGORIES = ["生鲜", "食品饮料", "日用百货", "服饰鞋包", "美妆个护", "数码家电"]
CATEGORY_PROBS = [0.28, 0.10, 0.22, 0.18, 0.14, 0.08]
CATEGORY_AOV = {
    "生鲜": 45.0,
    "食品饮料": 30.0,
    "日用百货": 38.0,
    "服饰鞋包": 65.0,
    "美妆个护": 72.0,
    "数码家电": 180.0,
}
CATEGORY_SUBSIDY_RATE = {
    "生鲜": 0.12,
    "食品饮料": 0.11,
    "日用百货": 0.10,
    "服饰鞋包": 0.08,
    "美妆个护": 0.09,
    "数码家电": 0.05,
}
CATEGORY_REPEAT_BASE = {
    "生鲜": 0.35,
    "食品饮料": 0.32,
    "日用百货": 0.28,
    "服饰鞋包": 0.20,
    "美妆个护": 0.24,
    "数码家电": 0.12,
}
CATEGORY_REFUND_RATE = {
    "生鲜": 0.040,
    "食品饮料": 0.030,
    "日用百货": 0.025,
    "服饰鞋包": 0.050,
    "美妆个护": 0.030,
    "数码家电": 0.030,
}

# ---------------------------------------------------------------------------
# Embedded structural truth.  Effects are ADDITIVE PROBABILITY-POINT effects
# for binary outcomes and additive rate effects for subsidy share.  The user
# assignment is random, so T and E are independent in the user-level design.
# In the cluster design every treated community is saturated, hence T == E for
# every connected seed user.
# ---------------------------------------------------------------------------
TRUE_EFFECTS = {
    "share": {
        "direct": 0.070,
        "spillover": 0.020,
        "baseline_target": 0.300,
    },
    "order": {
        "old": {"direct": 0.012, "spillover": 0.018, "baseline_target": 0.190},
        "new": {"direct": 0.018, "spillover": 0.015, "baseline_target": 0.140},
    },
    "invite_click": {
        "internal": {"base": 0.120, "relation": 0.080, "sender": 0.030, "recipient": 0.010},
        "external": {"base": 0.140, "sender": 0.030},
    },
    "join": {
        "group_buy": {"base": 0.680, "relation": 0.040, "sender": 0.030, "recipient": 0.015},
        "bargain": {"base": 0.500, "relation": 0.060, "sender": 0.080, "recipient": 0.030},
    },
    "subsidy_rate": {"direct": 0.020, "spillover": 0.010, "new_user_extra": 0.020},
    "refund": {"direct": 0.005, "spillover": 0.003},
    "repeat": {
        "direct": 0.030,
        "spillover": 0.020,
        "affinity_slope": 0.20,
        "hetero": 0.040,
    },
    "new_user_funnel": {
        "click": {"base": 0.140, "sender": 0.030},
        "register_given_click": {"base": 0.600, "sender": 0.050},
        "first_order_given_register": {"base": 0.220, "sender": 0.050},
    },
    "cluster_random_effect_sd": {"order": 0.28, "share": 0.18},
}

TRUE_EFFECTS["order"]["overall_direct"] = (
    0.70 * TRUE_EFFECTS["order"]["old"]["direct"] + 0.30 * TRUE_EFFECTS["order"]["new"]["direct"]
)
TRUE_EFFECTS["order"]["overall_spillover"] = (
    0.70 * TRUE_EFFECTS["order"]["old"]["spillover"]
    + 0.30 * TRUE_EFFECTS["order"]["new"]["spillover"]
)

# Program costs are deliberately separate from order-level subsidy.  They are
# the fixed rewards paid for treated-user sharing, formed groups and new-user
# acquisition.  The analysis reports both order subsidy and fully-loaded cost.
INCENTIVE_COSTS = {
    "share_click": 0.20,
    "group_formed": 0.20,
    "new_user_signup": 5.00,
}

# Share of seed buyers (with at least one formed group) whose first post-group
# order is structurally linked to that group.  This creates an auditable
# group-order layer while keeping the user-level order incidence model intact.
GROUP_ORDER_LINK_PROB = 0.80

DECISION_RULES = {
    "primary_metric": "order_conversion",
    "primary_alpha": 0.05,
    "minimum_incremental_roi": 1.50,
    "max_refund_rate_delta_pp": 1.00,
    "max_fully_loaded_subsidy_cost_per_user_delta": 0.80,
}
