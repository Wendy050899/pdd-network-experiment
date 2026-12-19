# 指标体系（METRICS）

本文件定义「社交裂变激励实验」全部结果、过程、传播与护栏指标。所有实验指标默认窗口为 **2025-09-01 00:00:00 至 2025-09-15 00:00:00（14 天，左闭右开）**；用户必须在窗口前已进入实验，外部拉新用户按“邀请人所在随机化单元”回溯归属。

## 1. 数据与统计粒度约定

| 项目 | 约定 |
|---|---|
| 实验种子用户 | `users.experiment_eligible = 1`，32,000 人；两个并行世界（user-level 与 cluster-level）使用同一批种子用户 |
| 外部拉新用户 | `experiment_eligible = 0`，由外部邀请产生；每个世界分别生成，按邀请人回溯归属 |
| 随机化单元 | user-level：用户；cluster-level：连通分量社区（400 个，平均 80 人） |
| 分析样本 | 主结果只统计种子用户；拉新漏斗单独统计外部新用户；总量增量同时包含两者 |
| 事件去重 | `event_id` 唯一；用户级漏斗使用 `COUNT(DISTINCT user_id)`；组级漏斗使用 `COUNT(DISTINCT group_id)` |
| 订单去重 | `order_id` 唯一；一个 `order_paid` 事件与一条 `orders` 记录一一对应 |
| 时间窗口 | 除特别说明外，均为 14 天实验窗口；运营日表为 180 天历史 |
| 金额单位 | 人民币元；订单补贴为 `orders.subsidy_cost`，固定激励为 `incentive_ledger.cost`，全成本补贴为两者相加（增量口径再并入新客首单补贴） |

## 2. 结果指标

| 指标 | 口径与公式 | 时间窗口 | 统计粒度 | 本次基线/说明 |
|---|---|---|---|---|
| 成团率 `group_formation_rate` | 成团组数 / 开团组数；开团=`share_click` 产生的 `group_id`，成团=`group_formed` 事件 | 14 天 | 组级；按发起人所属 arm 归属 | cluster control 23.75%；user control 26.20%（受污染抬升） |
| 支付订单量 `orders` | 种子用户在窗口内 `orders` 的订单数；`COUNT(DISTINCT order_id)` | 14 天 | 用户 | cluster control 0.2220 单/人；user control 0.2468 单/人 |
| GMV `gmv` | 窗口内所有已支付订单金额之和（支付 GMV，未扣退款）；`SUM(amount)` | 14 天 | 用户/订单 | cluster control 12.80 元/人；user control 14.09 元/人 |
| 新客首单率 `new_buyer_first_order_rate` | 种子新客中至少有一笔首单的比例；分子=`is_new_user=1 AND is_new_buyer=1` 的用户，分母=`is_new_user=1` 的种子用户 | 14 天 | 新客用户 | cluster control 14.30%；user control 16.05% |
| 复购率 `repurchase_rate` | 窗口内下单 ≥2 次的买家 / 至少下单 1 次的买家 | 14 天 | 买家用户 | cluster control 23.93%；user control 25.57% |
| 补贴 ROI（静态，订单补贴）`subsidy_roi` | 总 GMV / 订单补贴；`SUM(amount) / SUM(subsidy_cost)` | 14 天 | arm 总体 | cluster control 10.80；treatment 8.16 |
| 补贴 ROI（静态，全成本）`fully_loaded_subsidy_roi` | 总 GMV /（订单补贴 + 固定激励） | 14 天 | arm 总体 | cluster control 10.80；treatment 6.62 |
| 补贴 ROI（增量，全成本）`incremental_roi` | 增量 GMV / 全成本增量补贴；`ΔGMV / Δtotal_subsidy`，用聚类 bootstrap 估计区间 | 14 天 | arm 对比 | cluster 2.56，95%CI [1.88, 3.16]；上线决策使用该口径 |
| 成团订单占比 `group_order_share` | `order_type=group` 的订单数 / 总订单数 | 14 天 | 用户/订单 | cluster 4.93% → 9.07%，+4.14pp；user 7.12% → 8.47% |

**新客口径说明**：`new_buyer_rate_all_users` 是“全部种子用户中，新客首单人数占比”，只适合做总量拆分；主指标使用 `new_buyer_first_order_rate`（分母为新客），避免被新客占比变化稀释。外部新客另有“新客注册率”和“首单转化率”，见受邀者端。

## 3. 过程指标

| 指标 | 口径与公式 | 时间窗口 | 统计粒度 | 本次数值 |
|---|---|---|---|---|
| 分享率 `share_rate` | 至少有一次 `share_click` 的种子用户 / 种子用户 | 14 天 | 用户 | cluster control 30.40%；user control 31.56%（受污染） |
| 邀请点击率 `invite_click_rate` | `invite_click` 事件数 / `invite_sent` 事件数；按发送人 arm 归属 | 14 天 | 邀请 | cluster control 16.35%；treatment 20.50% |
| 参团率 `join_rate_per_click` | `group_join` 事件数 / `invite_click` 事件数；同一邀请最多一次参团 | 14 天 | 邀请 | cluster control 59.2%；treatment 65.8%（user 62.3% → 65.0%） |
| 成团耗时 `group_formation_minutes` | 成团时间 - 开团（`share_click`）时间，单位分钟；仅统计窗口内成团组 | 14 天 | 成团组 | cluster control 均值 3,094 分钟（约 51.6 小时），treatment 3,115 分钟；中位数约 51.6 小时 |
| 拼单等待时长 `group_wait_minutes` | 成团时间 - 首次 `group_join` 时间，单位分钟；仅统计窗口内成团组 | 14 天 | 成团组 | cluster control 均值 815 分钟（约 13.6 小时），treatment 871 分钟（约 14.5 小时） |

**注意**：成团耗时与等待时长是“已成形组”的条件描述，不是全量用户的因果主指标；treatment 组量更大，等待时长略长，可能来自更多并发拼单和更长的“最后一个好友加入”等待，不应解读为激励加速失败。砍价完成率另列在分享者端。

## 4. 社交传播指标

| 指标 | 口径与公式 | 时间窗口 | 统计粒度 | 本次数值 |
|---|---|---|---|---|
| K 因子（点击口径）`K_click` | 人均邀请数 × 邀请点击率 = `invite_click` 数 / 种子用户数 | 14 天 | arm | user 0.3559；cluster 0.3482 |
| K 因子（拉新口径）`K_new` | 外部新客注册数 / 种子用户数；等价于“外部邀请数/种子用户 × 外部点击率 × 点击后注册率” | 14 天 | arm | user 0.0365；cluster 0.0350 |
| 单用户触达人数 | 发出邀请数 / 种子用户数；另有“每分享用户触达人数”= 邀请数 / 分享用户数 | 14 天 | arm | user 1.8967（每分享用户 5.429）；cluster 1.8488（5.305） |
| 分享链路层级 | 保留“发送人已分享、且受邀人在邀请时尚未分享”的时间有序邀请边；从无入边根节点 BFS，记录 0/1/2/… 层深度 | 14 天 | 种子用户 | user 最大 5 层，分布 15,007/14,269/2,413/283/25/3；cluster 最大 6 层 |
| 跨组分享边比例（结构） | 两端属于不同 arm 的社交边数 / 全部社交边 | 同一固定社交图 | 社交边 | user 23,405 / 46,405 = 50.44%；cluster 0 |
| 跨组分享边比例（行为） | 发送人与受邀人属于不同 arm 的内部邀请数 / 全部内部邀请数 | 14 天 | 邀请 | user 24,836 / 49,529 = 50.14%；cluster 0 |

**K 因子解释**：`K_click` 是“一次分享能带来的点击规模”，`K_new` 是“一次分享能带来的新客规模”。由于本模拟不递归模拟新客再次分享，两个 K 都是“单代/单轮”口径，不能等同于长期自增长 K；真实业务需要把新客加入分享图后重新估计。

## 5. 护栏指标

| 指标 | 口径与公式 | 时间窗口 | 统计粒度 | 本次基线/变化 |
|---|---|---|---|---|
| 退款率 `refund_rate` | 窗口内退款订单数 / 已支付订单数；`SUM(is_refunded) / COUNT(order_id)` | 14 天 | 订单 | cluster 3.18% → 4.46%，+1.28pp（95%CI [0.45, 2.09]pp）；user +0.62pp（不显著） |
| 投诉率 `complaint_rate` | 至少有一次 `complaint` 事件的种子用户 / 种子用户 | 14 天 | 用户 | cluster 0.31% → 0.38%，差异不显著 |
| 投诉率（运营）`complaint_rate_per_10k` | 投诉数 × 10,000 / 支付订单数；用于日常监控与阈值 | 日 | 日 | 历史基线均值 18.39/万单 |
| 客单价 `aov` | GMV / 支付订单数；`SUM(amount) / COUNT(order_id)` | 14 天 | 订单 | cluster 57.66 → 57.44，无显著变化 |
| 订单补贴 `subsidy_cost` | 订单级 `subsidy_cost` 之和；另有单均补贴 | 14 天 | 用户/订单 | cluster 1.19 → 1.91 元/种子用户；user 1.44 → 1.91 元/种子用户 |
| 固定激励 `fixed_incentive_cost` | `incentive_ledger.cost` 之和；treatment 的分享/成团/新客固定奖励 | 14 天 | 用户/种子用户 | cluster 0 → 0.45 元/种子用户；user 0 → 0.44 元/种子用户 |
| 全成本补贴 `fully_loaded_subsidy_cost_per_user` | 订单补贴 + 固定激励；种子用户护栏口径 | 14 天 | 用户 | cluster 1.19 → 2.36 元（+1.17）；user 1.44 → 2.36 元（+0.92） |
| 补贴成本（单均）`subsidy_per_paid_order` | 补贴成本 / 支付订单数 | 14 天 | 订单 | 运营历史基线 5.50 元/单 |

## 6. 受邀者端指标（拉新漏斗）

| 指标 | 口径与公式 | 时间窗口 | 统计粒度 | 本次 user/cluster control → treatment |
|---|---|---|---|---|
| 邀请点击率 `invite_click_rate` | `invite_click` / `invite_sent`，按发送人 arm 归属；同时包含内部好友邀请与外部拉新邀请 | 14 天 | 邀请 | user 17.22%→19.93%；cluster 16.35%→20.50% |
| 新客注册率 `new_user_registration_rate` | `new_user_signup` / 外部 `invite_sent`；只统计 `invitee_type='external'` | 14 天 | 外部邀请 | user 8.66%→11.85%；cluster 8.77%→11.47% |
| 首单转化率 `first_order_conversion` | 外部新客首单订单数 / 新客注册数 | 14 天 | 外部新客 | user 22.01%→29.03%；cluster 24.60%→29.65%（p=0.0631） |

外部新客的世界归属规则：外部新客只在被邀请的那个世界中生成；其 `experiment_group` 等于邀请人的实验组，订单和事件通过 `cluster_id` 回溯到邀请人所在随机化单元。因此受邀者端指标是**分享者随机化下的下游结果**，不是“新客自己被随机分组”的结果。

## 7. 口径陷阱与使用规则

1. **不能拿 user-level control 当“纯对照”**：其 84.4% 至少有一个处理组好友，19.50% 的订单率高于纯对照的 16.87%。user-level ITT 是直接效应口径，不是全量上线总效应。
2. **静态 ROI 与增量 ROI、订单补贴与全成本不可混用**：treatment 的补贴强度更高，静态 GMV/补贴必然下降；上线决策应看全成本增量 ROI。本实验 cluster 全成本增量 ROI 2.56；订单补贴静态 ROI 从 10.80 降到 8.16，全成本静态 ROI 从 10.80 降到 6.62。
3. **GMV 是支付口径**：未扣退款。若要评估净收入，应使用 `GMV - 退款金额`；本报告主结果使用支付 GMV，退款率作为护栏单独报告。
4. **成团率是组级口径**：分子分母均为组，不是“用户成团比例”；用户级“是否至少成团一次”会受分享频次影响。
5. **新客首单率有两种分母**：`all_users` 与 `among_new_users` 不可混用。主指标使用 `among_new_users`；`all_users` 仅用于解释总量。
6. **分享链路层级不是组织层级**：它是时间有序邀请边上的 BFS 深度，受分享频次和实验窗口影响；跨世界比较时只能作为传播形态描述，不能作为因果主指标。

## 8. 相关输出

- [AB 结果明细](reports/ab_metrics.csv)
- [直接/溢出效应](reports/direct_spillover.csv)
- [过程指标](reports/process_metrics.csv)
- [网络干扰诊断](reports/network_interference.json)
- [传播汇总](reports/network_summary.csv)
- [协变量平衡](reports/covariate_balance.csv)
- [CUPED](reports/cuped_results.csv)
- [CATE](reports/cate_main.csv)
- [报警事件](reports/alert_events.csv)
- [SQL 结果](reports/sql/)
