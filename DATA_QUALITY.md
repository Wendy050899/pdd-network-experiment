# 数据质量与口径对账（DATA_QUALITY）

## 1. 数据规模

| 表 | 行数 | 说明 |
|---|---:|---|
| `users` | 53,948 | 32,000 种子用户 + 21,948 外部新客/潜客 |
| `social_edges` | 46,405 | 400 个连通分量社区；平均度 2.90 |
| `events` | 232,911 | 含 share_click、invite_sent、invite_click、group_join、group_formed、order_paid、refund、new_user_signup、complaint 等 |
| `orders` | 16,802 | 含种子用户订单与外部新客首单 |
| `experiment_assignment` | 32,400 | 32,000 用户级 + 400 社区级 |
| `user_exposure` | 64,000 | 两个世界 × 32,000 种子用户 |
| `clusters` | 400 | 连通分量 |
| `ops_group_daily` | 43,200 | 180 天 × 240 切片 |
| `ops_incidents` | 1 | 异动日志 |
| `pre_period_user_summary` | 32,000 | 28 天预实验基线 |
| `incentive_ledger` | 35,061 | treatment 的固定激励成本 |

所有原始数据由 `scripts/generate_data.py` 生成，随机种子固定为 `20250901`。可复现性验证：重新生成后 15 个数据/真值文件的 SHA-256 与上一次完全一致，日志见 [reproducibility.log](reports/reproducibility.log)。

## 2. 完整性检查

Python 检查见 `reports/data_quality.json`，SQL 检查见 [01_data_quality.sql](sql/01_data_quality.sql)。

| 检查 | 结果 |
|---|---:|
| 种子用户数 | 32,000（PASS） |
| 社区数 | 400（PASS） |
| 事件总数 | 232,911 |
| 订单总数 | 16,802 |
| 重复 event_id | 0 |
| 重复 order_id | 0 |
| 重复 user_id | 0 |
| 重复 assignment_id | 0 |
| 订单自然键重复（user_id + order_time + amount + category） | 0 |
| 事件孤儿 user_id | 0 |
| 订单孤儿 user_id | 0 |
| 窗口外事件 | 0 |
| 窗口外订单 | 0 |
| 金额 ≤0 或补贴 <0 | 0 |
| 有订单无 order_paid 事件 | 0 |
| 有 order_paid 事件无订单 | 0 |
| 外部注册用户无 new_user_signup | 0 |
| new_user_signup 无注册用户 | 0 |
| 成团组无 group_join | 0 |
| 种子事件 arm 与 assignment 不一致 | 0 |
| 预实验用户数与种子用户不一致 | 0 |
| 预实验负值 | 0 |
| 激励台账非 treatment 记录 | 0 |
| 激励台账负成本 | 0 |
| 激励台账孤儿用户 | 0 |
| 非法 order_type | 0 |
| 成团订单缺 group_id | 0 |
| 成团订单引用未成团 group | 0 |
| direct 订单却带 group_id | 0 |

SQL 01 的 18 个检查全部 PASS；Python 的 34 个检查全部通过。

## 3. 实验分组 SRM 检查

| 随机化 | control | treatment | 期望 | chi2 | p | 结论 |
|---|---:|---:|---:|---:|---:|---|
| user-level 用户 | 16,000 | 16,000 | 16,000 / 16,000 | 0.0 | 1.000 | 通过 |
| cluster-level 社区 | 200 | 200 | 200 / 200 | 0.0 | 1.000 | 通过 |
| cluster-level 用户（按社区归属） | 16,002 | 15,998 | 16,000 / 16,000 | 0.0005 | 0.982 | 通过 |

本项目的 user-level 是精确 50/50，cluster-level 是按规模分层后每层精确 20/20，因此 SRM p=1 是分配设计保证的结果，不是对随机化实现的独立检验。真正的平衡性检查看 [VALIDATION.md](VALIDATION.md) 的协变量 SMD：user 最大 0.021、cluster 最大 0.029，均 <0.10。

## 4. SQL 结果 vs Python 结果对账

对账文件：[reconciliation.csv](reports/reconciliation.csv)；SQL 明细：[03_ab_primary_metrics.csv](reports/sql/03_ab_primary_metrics.csv)。

共 28 个对账点（2 个设计 × 2 个 arm × 7 个指标），全部 PASS：

| 指标 | user control SQL/Python | cluster control SQL/Python |
|---|---:|---:|
| 订单转化率 | 0.190875 / 0.190875 | 0.174978 / 0.174978 |
| 订单/人 | 0.246750 / 0.246750 | 0.221972 / 0.221972 |
| GMV/人 | 14.094227 / 14.094227 | 12.798182 / 12.798182 |
| 补贴/人 | 1.436059 / 1.436059 | 1.185064 / 1.185064 |
| 分享率 | 0.315625 / 0.315625 | 0.303962 / 0.303962 |
| 新客首单率（新客中） | 0.160529 / 0.160529 | 0.143030 / 0.143030 |
| 退款率 | 0.036474 / 0.036474 | 0.031813 / 0.031813 |

对账通过标准：绝对差 <1e-6。SQL 03 保留全精度，避免展示层 ROUND 造成假对账失败。

新增的成团订单和全成本 SQL 在 [16_group_orders_and_cost.sql](sql/16_group_orders_and_cost.sql)：按 design × arm 输出成团订单占比、订单补贴、固定激励和全成本补贴。该文件不参与 28 项对账，但作为 SQL 口径证据保留。

## 5. 时间窗口与去重口径

### 5.1 实验窗口

```text
[2025-09-01 00:00:00, 2025-09-15 00:00:00)
```

- 事件时间、订单时间都在窗口内；Python 与 SQL 均检查了窗口外记录，结果为 0；
- 曝光时间统一为 2025-09-01 00:00:00；没有 staggered exposure；
- 14 天窗口覆盖首购与短期复购，但不能覆盖长期留存。

### 5.2 去重

- 事件：`event_id` 唯一；用户漏斗使用 `COUNT(DISTINCT user_id)`；组级使用 `COUNT(DISTINCT group_id)`；
- 订单：`order_id` 唯一；`orders` 与 `order_paid` 事件一一对应；订单自然键重复检查为 0；
- 邀请：一个 `invite_id` 对应一次邀请；`invite_click` 与 `invite_sent` 按 `invite_id` 关联；
- 新客：外部新客的 `is_registered=1` 与 `new_user_signup` 一一对应；其 `experiment_group` 来自邀请人，而不是自身分配。

### 5.3 外部新客口径

外部新客有两个世界的独立记录：

- user-level 世界新客：`sim_design='user'`，按邀请人的用户级 arm 归属；
- cluster-level 世界新客：`sim_design='cluster'`，按邀请人所在社区的 arm 归属；
- 新客不进入 `experiment_assignment`，也不参与 SRM；
- 新客的订单和事件通过 `cluster_id` 回溯到邀请人社区；其 `inviter_id` 用于用户级归属。

### 5.4 GMV、退款与补贴

- `orders.amount` 是支付订单金额；主结果 GMV 为支付 GMV，不扣退款；
- `orders.is_refunded` 与 `refund` 事件一一对应；退款率 = 退款订单 / 支付订单；
- 若需要净 GMV，应使用 `GMV - 退款金额`，本报告未将其作为主指标。
- `orders.subsidy_cost` 是订单补贴；`incentive_ledger.cost` 是分享/成团/新客固定激励；全成本补贴 = 订单补贴 + 新客首单补贴 + 固定激励；
- `fully_loaded_subsidy_cost_per_user` 是种子用户护栏口径（种子订单补贴 + 固定激励），`total_subsidy` 是增量口径（再并入新客首单补贴），两者不要混用。

### 5.5 成团订单与预实验

- `group_id` 只出现在 `order_type='group'` 的订单；每条成团订单都能回溯到 `group_formed`；
- 预实验表只覆盖种子用户，外部新客没有预实验基线；
- 预实验 RNG 独立于主实验，避免改变实验世界的随机流；
- 预实验与实验期订单相关性较弱（0.03-0.07），CUPED 方差缩减很小，详见 [VALIDATION.md](VALIDATION.md)。

## 6. 口径一致性风险

1. **user-level control 不是纯对照**：其订单率 19.09%，高于 cluster control 17.50%；任何把 user-level control 当“无处理基线”的口径都会高估基线、低估增量。
2. **新客首单率有两种分母**：`new_buyer_rate_all_users` 与 `new_buyer_rate_among_new_users` 不能混用；主指标使用后者。
3. **静态 ROI 与增量 ROI**：treatment 的补贴强度更高，静态 ROI 必然下降；上线决策使用增量 ROI。
4. **成团率是组级**：分子分母都是组，不是“用户成团比例”；不要和用户级订单转化混用。
5. **新客注册率与首单转化率的分母不同**：注册率分母是外部邀请，首单转化率分母是注册数，不能直接相加或相乘。

## 7. 局限

- 模拟数据的所有完整性检查都是“生成器自洽”，不能替代真实业务的数据质量；
- 外部新客按邀请人归属，忽略了新客自身的随机化和后续分享；
- 订单自然键去重可能误伤“同一用户同一时刻同金额同品类”的合法多单；本模拟中该情况为 0；
- 14 天窗口的去重和归因只解决短期口径，长期 cohort 需要更长的观察窗口。
- 成团订单是结构化标签，订单总转化率仍按用户级 propensity 生成，不是完整中介模型。
