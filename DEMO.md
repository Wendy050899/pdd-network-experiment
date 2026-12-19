# 3 分钟演示脚本（DEMO）

> 目标：3 分钟内走通“数据 → SUTVA → 用户级 vs 聚类 → 溢出 → 增量决策 → 归因 → 阈值/复购”。
> 环境：在 `pdd-network-experiment/` 目录下。若还没有结果，先执行 `python run_all.py`；也可以按步骤执行 `python scripts/run_all.py` 和 `python scripts/run_sql.py`。

## 0:00-0:30 数据与可复现

```powershell
python scripts/generate_data.py
python scripts/build_db.py
```

预期摘要：

```text
seed users=32,000  total users=53,948  clusters=400
edges=46,405  events=232,911  orders=16,802
```

口播：

> 32,000 个种子用户、400 个连通分量社区、23 万行为事件。两个并行世界：用户级随机和聚类随机。随机种子固定，重复运行 15 个数据/真值文件 SHA-256 完全一致。

## 0:30-1:00 SUTVA 违背

```powershell
python scripts/run_sql.py sql/02_network_interference.sql
```

预期：

```text
user: cross-group edges 50.44%; control structural contamination 84.40%;
      actual touch 40.35%; cross-group invites 50.14%
cluster: all 0
```

口播：

> 用户级随机下 50.4% 的社交边跨组，84.4% 的对照组至少有一个处理组好友，40.35% 实际收到处理组邀请。对照组订单率 19.50%，纯对照 16.87%，差 2.63pp，p=0.0014。用户级 AB 的 control 已被污染，不能当作干净实验。

## 1:00-1:30 用户级 vs 聚类级

```powershell
python scripts/run_experiment.py
```

预期关键结果：

```text
user-level:   order conversion +1.50pp, 95%CI [0.63, 2.37]pp, p=0.0008
cluster-level: order conversion +3.17pp, 95%CI [1.99, 4.35]pp
```

口播：

> 同一策略，用户级只识别直接效应 1.50pp；聚类级在饱和处理下识别总效应 3.17pp。二者差 1.67pp，接近嵌入真值溢出 1.71pp。上线必须看 cluster-level。

## 1:30-2:00 溢出与直接效应

```powershell
python -c "import pandas as pd; d=pd.read_csv('reports/direct_spillover.csv'); print(d[['outcome','direct','spillover','design_based_spillover','cluster_itt']].round(4).to_string(index=False))"
```

预期：

```text
order: direct 1.51pp; exposure-mapping spillover 2.70pp;
       design-based spillover 1.67pp; cluster ITT 3.17pp
```

口播：

> 用户级暴露映射：直接效应 1.51pp，溢出 2.70pp，交互项不显著；设计差异 1.67pp。正溢出把对照组抬高，所以 user-level ITT 低估上线总效应。直接+溢出的回归和总计 4.21pp，置信区间宽；上线用更稳的 cluster ITT。

## 2:00-2:20 真实增量与决策

```powershell
python -c "import pandas as pd; i=pd.read_csv('reports/increments.csv'); print(i[(i.design=='cluster')&(i.metric.isin(['total_orders','total_gmv','total_subsidy','new_user_signups','new_user_first_orders']))][['metric','effect_per_seed_user','total_effect_experiment']].round(4).to_string(index=False))"
```

预期：

```text
total_orders      +0.0576/seed user   total +1,842
total_gmv         +3.13/seed user     total +100,207
total_subsidy     +1.22/seed user     total +39,140  (含固定激励 +1.42 万元)
new_user_signups  +0.0228             total +728
new_user_first_orders +0.0079         total +254
incremental ROI 2.56, 95%CI [1.88, 3.16]
```

口播：

> 32,000 种子用户的实验人群，总订单 +1,842、GMV +10.02 万元、新客 +728、首单新客 +254；全成本增量补贴 +3.91 万元，其中固定激励 1.42 万元，全成本 ROI 2.56。但退款率 cluster +1.28pp、全成本补贴 +1.22 元/种子用户，两条护栏都超过预设上限，所以建议灰度，不是直接全量。

## 2:20-2:45 异动归因 SQL

```powershell
python scripts/run_sql.py sql/07_attribution_daily.sql sql/08_attribution_contribution.sql sql/09_attribution_validation.sql
```

预期：

```text
整体成团率 74.07% -> 72.88%，-1.19pp，Welch p=0.0259
贡献：生鲜 -1.657pp；paid_ads -1.218pp；tier3/4；新客降幅更大
受影响切片 69.04% -> 36.27%；新客 63.52% -> 22.56%；开团量稳定
```

口播：

> 局部异动不是需求崩塌：开团量稳定，单均补贴 5.29→4.09，受影响切片成团率腰斩，新客更严重；其他城市/品类/渠道切片稳定。SQL 证据在 08 和 09，支持“低线城市生鲜补贴收紧、新客首单券耗尽”。

## 2:45-3:00 阈值与复购

```powershell
python scripts/run_thresholds.py
python scripts/run_repurchase.py
python scripts/run_alerts.py
```

预期：

```text
thresholds: 成团率 critical 70.73%; promo mean 70.46%; raw incident breach 7/7 days;
            alert engine: 21 segment alerts, affected slice 6 days after 2-day persistence
repurchase: 日用百货 +7.01pp (p=0.0028); 生鲜/食品无额外复购;
            高潜在补贴敏感 +4.16pp vs 低敏感 +1.65pp
```

口播：

> 阈值按 168 天非大促、非异动基线，成团率 3σ 下界 70.73%；大促均值 70.46%，必须单独阈值。小样本方面 151/240 切片日均<30 组，3σ 扫描半年会假报约 117 次，所以切片必须 min_n + FDR + 连续两天。报警引擎在 180 天输出 21 条切片报警，全部在 8/22-8/28，受影响切片连续 6 天触发。复购上，日用百货增量最清晰，生鲜/食品自然复购高但没有额外增量，补贴应分品类设上限。

## 结尾一句话

> 这个项目证明了：**在社交裂变里，实验设计就是业务判断**。用户级随机给你直接效应，聚类随机给你上线总效应；先量化污染、再估计溢出、最后用增量 ROI 和护栏做灰度决策，而不是拿一个显著的用户级 lift 直接全量。
