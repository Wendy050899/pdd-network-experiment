# 数据字典（DATA_DICTIONARY）

## 1. 表清单

| 表 | 行数 | 粒度 | 说明 |
|---|---:|---|---|
| `users` | 53,948 | 用户 | 32,000 种子用户 + 两个世界的外部新客/潜客 |
| `social_edges` | 46,405 | 无向边 | 固定社交图；社区内连通 |
| `events` | 232,911 | 事件 | 分享/邀请/参团/成团/支付/退款/投诉 |
| `orders` | 16,802 | 订单 | 种子用户订单 + 外部新客首单 |
| `experiment_assignment` | 32,400 | 分配单元 | 用户级 32,000 + cluster-level 400 |
| `user_exposure` | 64,000 | 用户 × 世界 | 暴露映射 |
| `clusters` | 400 | 社区 | 连通分量 |
| `ops_group_daily` | 43,200 | 日期 × 切片 | 180 天 × 240 切片 |
| `ops_incidents` | 1 | 事故 | 8/22-8/28 生鲜/paid_ads/tier3-4 事故 |
| `pre_period_user_summary` | 32,000 | 种子用户 | 28 天预实验基线 |
| `incentive_ledger` | 35,061 | 激励发放 | treatment 的分享/成团/新客固定激励 |

## 2. 关键字段

### users

| 字段 | 类型 | 说明 |
|---|---|---|
| `user_id` | int | 种子用户 1-32,000；外部用户从 100,000/200,000 起 |
| `signup_date` | date | 注册日期 |
| `city_tier` | int | 城市等级 1-4 |
| `channel` | str | organic / wechat_share / paid_ads / content / offline |
| `is_new_user` | 0/1 | 1=种子用户中的新客，0=老客 |
| `cluster_id` | int | 所属社区 |
| `experiment_eligible` | 0/1 | 是否种子用户 |
| `sim_design` | str | user / cluster |
| `is_registered` | 0/1 | 外部用户是否注册 |
| `preferred_category` | str | 偏好品类 |

### orders

| 字段 | 说明 |
|---|---|
| `order_id` | 主键 |
| `user_id` | 下单用户；外部新客的 `user_id` 大于 32,000 |
| `order_time` | 下单时间 |
| `amount` | 订单金额（GMV 口径） |
| `category` | 订单品类 |
| `subsidy_cost` | 订单补贴（不含固定激励） |
| `is_new_buyer` | 是否新客首单 |
| `design` | user / cluster |
| `experiment_group` | 归属世界中的 arm |
| `cluster_id` | 社区 |
| `inviter_id` | 外部新客的邀请人 |
| `order_seq` | 用户下单序号 |
| `is_refunded` | 是否退款 |
| `group_id` | 成团订单关联的组；direct 为 NULL |
| `group_type` | group_buy / bargain |
| `order_type` | group / direct |

### pre_period_user_summary

| 字段 | 说明 |
|---|---|
| `pre_orders_28d` | 预实验 28 天订单数 |
| `pre_gmv_28d` | 预实验 28 天 GMV |
| `pre_share_28d` | 预实验 28 天分享次数 |
| `pre_refund_28d` | 预实验 28 天退款订单数 |
| `pre_buyer` | 预实验是否有订单 |

### incentive_ledger

| 字段 | 说明 |
|---|---|
| `ledger_id` | 主键 |
| `design` | user / cluster |
| `event_id` | 触发成本的事件 |
| `cost_type` | share_click / group_formed / new_user_signup |
| `user_id` | 成本归属的种子用户（新客注册成本归邀请人） |
| `experiment_group` | 仅 treatment |
| `cluster_id` | 社区 |
| `cost` | 单次成本（0.20 / 0.20 / 5.00 元） |
| `event_time` | 事件时间 |

## 3. 核心指标口径

| 指标 | 定义 |
|---|---|
| 订单转化率 | 实验期内至少 1 笔订单的种子用户数 / 种子用户数 |
| GMV/种子用户 | 实验期内种子用户订单金额 + 归因到该种子用户的外部新客首单金额，按种子用户数平均 |
| 订单补贴/种子用户 | `orders.subsidy_cost` 按种子用户数平均（不含固定激励） |
| 种子用户全成本补贴/种子用户 | 种子订单补贴 + `incentive_ledger.cost`（ab_metrics 的 `fully_loaded_subsidy_cost_per_user`） |
| 全成本总补贴/种子用户（增量口径） | 种子订单补贴 + 新客首单补贴 + `incentive_ledger.cost`（increments 的 `total_subsidy`） |
| 全成本增量 ROI | 增量 GMV / 全成本增量补贴 |
| 成团订单占比 | `order_type=group` 的订单数 / 总订单数 |
| 成团率 | `group_formed` 组数 / 种子用户分享组数（组级口径） |
| 新客首单率 | 外部注册新客中至少 1 笔首单的比例 |
| 退款率 | 种子用户退款订单 / 种子用户订单；总退款率再并入新客首单 |
| 复购率（买家中） | 实验期内 ≥2 笔订单的种子买家 / 有订单的种子买家 |

## 4. 设计口径

- **user-level**：每个种子用户独立 50/50；
- **cluster-level**：400 个社区按规模分层后社区级 50/50；
- **主决策口径**：cluster-level ITT；
- **user-level ITT**：用于理解直接效应，不作为上线总量口径；
- **外部新客**：按邀请人归属，不进入 SRM，不是独立随机单元；
- **成团订单**：在本版中是结构化机制标签；订单总转化率仍由用户级 propensity 生成。
