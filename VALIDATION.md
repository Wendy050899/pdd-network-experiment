# 方法验证（VALIDATION）

本文件记录“结果之外”的验证：协变量平衡、预实验基线、CUPED、A/A、CATE、报警回测和真值恢复。对应输出在 `reports/`，原始基线在 `data/pre_period_user_summary.csv`。

## 1. 随机化与协变量平衡

本项目的 user-level 是 **按用户精确 50/50**，cluster-level 是 **按社区规模分层后每层精确 20/20**。因此 SRM 卡方检验的 p=1 是分配规则保证的结果，不是对随机化实现的独立检验；SRM 在本项目中只用于确认“分配结果与设计一致”，真正的平衡性检查看预实验协变量的标准化均值差（SMD）。

| 设计 | 最大 abs(SMD) | 结论 |
|---|---:|---|
| user-level | 0.021 | 全部 <0.10，可视为平衡 |
| cluster-level | 0.029 | 全部 <0.10，可视为平衡 |

检查的协变量：`is_new_user`、`city_tier`、`pre_buyer`、`pre_orders_28d`、`pre_gmv_28d`、`pre_share_28d`、`pre_refund_28d`，以及 channel、preferred_category 的哑变量。详见 `reports/covariate_balance.csv`。

## 2. 预实验基线

`data/pre_period_user_summary.csv` 为 32,000 个种子用户生成 28 天预实验汇总：

- `pre_orders_28d`：预实验订单数；
- `pre_gmv_28d`：预实验 GMV；
- `pre_share_28d`：预实验分享次数；
- `pre_refund_28d`：预实验退款订单数；
- `pre_buyer`：预实验是否买过。

预实验使用独立 RNG（`seed + 777`），不改变主实验世界的随机流。它的作用是平衡性检查、pre-trend 检查和 CUPED 协变量。

## 3. CUPED

实现方式：在 control 组估计 `theta = Cov(Y, X) / Var(X)`，再用 `Y_adj = Y - theta * (X - mean(X))` 计算调整后效应。theta 只用 control 组估计，避免 outcome leakage。

| 设计 | 订单转化方差缩减 | 未调整 → CUPED 效应 |
|---|---:|---:|
| user-level | 0.17% | 1.50pp → 1.49pp |
| cluster-level | 0.13% | 3.17pp → 3.17pp |

方差缩减很小，原因是 28 天预实验订单稀疏，`pre_orders_28d` / `pre_gmv_28d` 与实验期结果的相关性仅有 0.03-0.07。CUPED 在这里是方法校验，不替代主结果；真实业务中如果预实验窗口更长、用户行为更稳定，方差缩减会明显更大。

## 4. A/A 检验

- 数据：预实验 `pre_buyer`；
- 方法：重复 1,000 次，每次随机把 32,000 个种子用户分成 16,000/16,000 两组；
- 推断：cluster-robust p 值（社区为聚类单元）；
- 结果：p<0.05 的比例 **5.5%**（名义 5%），p 值中位数 0.508，两组均值绝对差平均 0.42pp。

结论：在当前 32k / 400 社区规模下，没有看到明显的假阳性膨胀。注意 A/A 只覆盖预实验买家比例，不能替代长期/多指标的重复模拟覆盖率检验。

## 5. CATE（探索性）

在 cluster-level 口径下，按预实验前确定的维度做分层（每个分层单独用 cluster bootstrap，且在维度内做 Holm 校正）：

| 维度 | 订单转化提升范围 | 结论 |
|---|---:|---|
| channel | +2.6pp 到 +3.5pp | 5 个渠道方向一致，未见强异质性 |
| city_tier | +2.6pp 到 +3.8pp | 各城市等级方向一致 |
| 新客/老客 | 新客 +3.15pp，老客 +3.09pp | 点估计接近 |
| 预实验买家/非买家 | 买家 +2.50pp，非买家 +3.48pp | 方向一致，非买家略高 |

CATE 是探索性结果，没有强证据支持“只投某一个人群/渠道”；灰度期可以继续收集数据做验证性分层。完整结果见 `reports/cate_main.csv`。

## 6. 报警引擎回测

`src/pdd_experiment/alert_engine.py` 把阈值配置变成可执行规则：

- 整体指标：用 `thresholds.json` 的 critical 阈值，要求连续 2 天突破；
- 切片：channel / category / city_tier / user_type 加上事故专项切片；
- 多重比较：每个日期对所有合格切片做 Benjamini-Hochberg FDR；
- 小样本：切片当日 `groups_created < 30` 不报警；
- 大促：大促日不参与基线和报警，避免用日常阈值误报。

回测结果：

- 180 天共 **21 条切片报警**，全部落在 8/22-8/28 的已知事故窗口；
- 整体指标没有报警，与“整体变化被稀释”的设定一致；
- `channel=paid_ads`、`category=生鲜` 被识别；
- 受影响切片 `paid_ads_fresh_tier34` 连续 **6 天**触发，`paid_ads_fresh_tier34_new` 也触发；
- 没有在非事故日产生切片报警。

完整事件见 `reports/alert_events.csv`，规则摘要见 `reports/alert_summary.json`。

## 7. 真值恢复

嵌入真值和观测结果：

| 口径 | 订单转化 | 分享率 | 新客首单 |
|---|---:|---:|---:|
| 嵌入直接效应 | 1.38pp | 7.00pp | 1.80pp |
| 嵌入溢出效应 | 1.71pp | 2.00pp | 1.50pp |
| 嵌入总效应 | 3.09pp | 9.00pp | 3.30pp |
| 观测 user ITT | 1.50pp | 6.75pp | 1.34pp |
| 观测 cluster ITT | 3.17pp | 8.90pp | 3.15pp |

点估计方向、量级与真值一致。仍需补的验证是：50-100 次重复模拟的偏差/RMSE/95%CI 覆盖率，以及负溢出、跨社区弱连接、长窗口的 stress test；当前只有一个固定种子的结果。

## 8. 推断细节

- user-level 主指标：两比例 z 检验；连续指标：Welch t 检验；
- cluster-level 主指标：cluster bootstrap（unit=社区，3,000 次）；
- 直接/溢出回归：`Y ~ T + E`，cluster-robust 标准误（社区聚类）；
- A/A：cluster-robust 均值差检验；
- 比率类指标：随机化单元 bootstrap（user 设计用 user，cluster 设计用社区）；
- 多重比较：同一 design × family 内 Holm 校正；CATE 在维度内 Holm。

## 9. 仍未覆盖

1. 成团订单是结构化标签，订单总转化率仍按用户级 propensity 生成，不是完整的因果中介；
2. 没有负溢出、社区间弱连接、长期留存/跨周期复购；
3. 没有 50-100 次重复模拟的覆盖率检验；
4. A/A 只覆盖预实验买家比例，不是全指标 A/A；
5. 真实 PDD 用户级数据不可得，所有结果仍是模拟数据的外部效度问题。
