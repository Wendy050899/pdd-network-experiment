# pdd-network-experiment

**社交裂变场景下的网络干扰 AB 实验、溢出效应估计与增长决策系统。**

本项目不是通用 AI 工程，而是针对拼多多数据分析岗的业务分析工程：用可控模拟数据复现“用户级随机 → 对照污染 → 聚类随机 → 直接/溢出估计 → 真实增量 → 上线决策”的完整链路，并保留指标体系、异动归因 SOP、阈值设定、复购分层、数据质量对账等基本盘。

## HR 快速阅读（30 秒）

> **一句话定位**：这是一个面向社交裂变场景的网络干扰 AB 实验与增长决策系统，用于解决用户级随机实验因好友溢出而污染对照组、低估上线总效应的问题；通过 user-level / cluster-level 双世界随机、暴露映射、聚类 bootstrap 与全成本 ROI，得到 cluster ITT **+3.17pp**、全成本增量 ROI **2.56**，并给出“灰度上线”的护栏决策。

| HR 关心的问题 | 一句话回答 |
|---|---|
| 解决什么问题 | 用户级 AB 在社交裂变里会被好友分享污染：50.44% 社交边跨组、84.40% 对照组有处理组好友、40.35% 实际被触达，导致用户级 lift 不能直接当上线总效应 |
| 我做了什么 | 同时跑 user-level / cluster-level 双世界，量化污染、拆分直接/溢出、计算全成本增量 ROI、做异动归因/阈值/复购/报警，并交付 SQL、测试和可复现链路 |
| 结果如何 | user-level **+1.50pp** vs cluster **+3.17pp**；总订单 +1,842、GMV +10.02 万元、新客 +728、全成本增量 ROI **2.56**；退款率 +1.28pp，最终建议灰度 |
| 个人贡献 | 从 0 到 1 负责问题定义、DGP、双世界实验、因果推断、全成本 ROI、报警引擎、SQL、测试与文档（个人独立项目） |
| 如何验证 | 13 个测试、16 个 SQL、28 项 SQL/Python 对账、34 项完整性检查、15 个文件 SHA-256 可复现；一键链路约 174 秒 |

**30 秒电梯版**：我做了一个社交裂变网络干扰 AB 实验与决策系统。核心是用双世界随机量化“用户级 AB 为什么会被好友溢出污染”，并用 cluster-level 总效应做上线判断。最终 user-level +1.50pp，cluster +3.17pp，设计差异 1.67pp 接近嵌入真值 1.71pp；全成本 ROI 2.56，但退款率和补贴成本超护栏，所以建议灰度上线。最大难点是既要识别直接效应又要得到干净总效应，我用双世界并行解决。

> 完整 HR / 面试官版：[HR_SUMMARY.md](HR_SUMMARY.md)（包含背景、方案、个人贡献、结果量化、难点取舍、2 分钟面试版和简历条目版）

**源码仓库**：https://github.com/Wendy050899/pdd-network-experiment  
**在线动态大屏**：https://wendy050899.github.io/pdd-network-experiment/  
**简历二维码（推荐，扫码看大屏）**：[assets/dashboard-qr.png](assets/dashboard-qr.png)（SVG：[assets/dashboard-qr.svg](assets/dashboard-qr.svg)）  
**源码二维码**：[assets/github-repo-qr.png](assets/github-repo-qr.png)（SVG：[assets/github-repo-qr.svg](assets/github-repo-qr.svg)）  
**简历项目卡片（大屏版）**：[assets/resume-project-card-dashboard.png](assets/resume-project-card-dashboard.png)  
**简历项目卡片（源码版）**：[assets/resume-project-card.png](assets/resume-project-card.png)

> 本仓库已设为 **Public**，二维码可直接用于简历；如果以后改回 Private，匿名扫码会返回 404。

**可视化大屏**：[在线动态大屏](https://Wendy050899.github.io/pdd-network-experiment/) · [本地 HTML](docs/index.html) · [1920×1080 预览图](docs/dashboard.png)

> 大屏使用本地 ECharts 5.5.1（Apache-2.0），不依赖 CDN；包含 KPI 计数动画、图表入场动画、悬停 tooltip、图例切换、时钟和响应式布局。

## 1. 快速开始

环境：Python 3.10+；本项目实际验证环境为 Python 3.12.2 / Windows。

```powershell
cd pdd-network-experiment
python -m pip install -r requirements.txt

# 一键：生成数据 -> DuckDB -> SQL -> 分析 -> 大屏 -> 测试 -> demo
python run_all.py

# 复用已有 data/*.csv，跳过约 40-75 秒的数据生成
python run_all.py --skip-data

# 也可以按步骤执行
python scripts/generate_data.py
python scripts/build_db.py
python scripts/run_sql.py
python scripts/run_all.py
python scripts/build_dashboard.py
python -m pytest -q
python scripts/run_demo.py
```

### Make 命令

Windows 11 环境已安装 GNU Make 4.4.1，位于 `E:\MSYS2\ucrt64\bin`。在 **MSYS2 UCRT64** 终端中直接运行：

```bash
make data      # 生成 CSV + DuckDB
make sql       # 运行全部 SQL，输出到 reports/sql/
make analyze   # 运行 7 个分析模块
make test      # pytest
make alerts    # 单独运行报警引擎
make dashboard # 生成 docs/index.html 可视化大屏
make demo      # 打印 3 分钟演示
make all       # data -> sql -> analyze -> dashboard -> test -> demo
make check-env # 检查 Python 与依赖
make oneclick  # 调用根目录 run_all.py
```

如果从普通 PowerShell 运行，需要先把 MSYS2 和 Python 加入当前会话的 `PATH`：

```powershell
$env:PATH = "E:\MSYS2\ucrt64\bin;E:\MSYS2\usr\bin;E:\python;$env:PATH"
make --version
make all
```

兼容性约定：

- Makefile 的 recipe 缩进全部为 **Tab**；
- recipe 只调用 `$(PYTHON)` 与项目 Python 脚本，不直接依赖 `rm`、`cp`、`cat`、`python3` 等命令；
- 路径均使用项目内相对路径；`scripts/clean_outputs.py` 负责跨平台清理；
- 如果系统没有 MSYS2 的 `sh`，make 仍可运行，因为所有目标都是 Python 脚本；在纯 Windows 环境下可用 `python run_all.py` 作为不依赖 make 的一键入口。

`scripts/make_runner.py` 与 `make.cmd` 仍保留为无 GNU make 环境的备用入口。完整执行记录、退出码与关键结果见本 README 末尾和 `reports/` 下的日志。

## 2. 目录结构

```text
pdd-network-experiment/
├─ data/                       # 生成数据与 DuckDB
│  ├─ users.csv
│  ├─ social_edges.csv
│  ├─ events.csv
│  ├─ orders.csv
│  ├─ experiment_assignment.csv
│  ├─ user_exposure.csv
│  ├─ clusters.csv
│  ├─ ops_group_daily.csv
│  ├─ ops_incidents.csv
│  ├─ pre_period_user_summary.csv
│  ├─ incentive_ledger.csv
│  └─ pdd_experiment.duckdb
├─ sql/                        # 可独立运行的 SQL 证据
│  ├─ 01_data_quality.sql
│  ├─ 02_network_interference.sql
│  ├─ 03_ab_primary_metrics.sql
│  ├─ 04_funnel.sql
│  ├─ 05_retention_cohort.sql
│  ├─ 06_consecutive_behavior.sql
│  ├─ 07_attribution_daily.sql
│  ├─ 08_attribution_contribution.sql
│  ├─ 09_attribution_validation.sql
│  ├─ 10_threshold_daily.sql
│  ├─ 11_threshold_baseline.sql
│  ├─ 12_repurchase_layers.sql
│  ├─ 13_repurchase_interval.sql
│  ├─ 14_repurchase_category.sql
│  ├─ 15_repurchase_subsidy_proxy.sql
│  └─ 16_group_orders_and_cost.sql
├─ src/pdd_experiment/         # 可复用分析库
│  ├─ simulation.py
│  ├─ data.py
│  ├─ stats.py
│  ├─ network.py
│  ├─ experiment.py
│  ├─ attribution.py
│  ├─ thresholds.py
│  ├─ alert_engine.py
│  ├─ repurchase.py
│  └─ quality.py
├─ scripts/                    # 可独立运行的入口
├─ reports/                    # 结果、SQL 输出、图表、日志
├─ assets/                     # 项目链接二维码、简历项目卡片
├─ docs/                       # 可视化大屏 index.html 与 1920×1080 预览图
├─ tests/                      # pytest
├─ run_all.py                  # 不依赖 make 的一键入口
├─ Makefile
├─ requirements.txt
├─ pyproject.toml
├─ METRICS.md
├─ EXPERIMENT_DESIGN.md
├─ NETWORK_INTERFERENCE.md
├─ AB_RESULT.md
├─ ATTRIBUTION_SOP.md
├─ THRESHOLD.md
├─ REPURCHASE_ANALYSIS.md
├─ DATA_QUALITY.md
├─ VALIDATION.md
├─ DATA_DICTIONARY.md
├─ DEMO.md
└─ HR_SUMMARY.md
```

## 3. 数据模型

| 表 | 关键字段 | 说明 |
|---|---|---|
| `users` | user_id, signup_date, city_tier, channel, is_new_user, cluster_id, experiment_eligible, sim_design, is_registered, preferred_category | 种子用户 + 外部新客/潜客 |
| `social_edges` | user_id, friend_id, relation_strength, cluster_id | 固定社交图；一个社区内连通 |
| `events` | event_id, user_id, event_time, event_type, item_id, category, experiment_group, cluster_id, sender_id, sender_group, invite_id, group_id, order_id | 分享/邀请/参团/成团/支付/退款/投诉 |
| `orders` | order_id, user_id, order_time, amount, category, subsidy_cost, is_new_buyer, design, experiment_group, cluster_id, inviter_id, order_seq, is_refunded, group_id, group_type, order_type | 订单与补贴；`order_type=group/direct` 标记成团订单与直接订单 |
| `experiment_assignment` | assignment_id, design, user_id, cluster_id, variant, exposure_time | 两个世界的随机分配 |
| `user_exposure` | design, user_id, treatment, exposure, treated_neighbor_count | 暴露映射 |
| `clusters` | cluster_id, n_users, n_edges, mean_degree, method | 连通分量社区 |
| `ops_group_daily` | date, channel, city_tier, category, user_type, groups_created, groups_formed, paid_orders, gmv, subsidy_cost, refund_orders, complaints | 180 天运营日表 |
| `ops_incidents` | incident_id, start_date, end_date, channel, category, city_tiers, description | 异动日志 |
| `pre_period_user_summary` | user_id, pre_orders_28d, pre_gmv_28d, pre_share_28d, pre_refund_28d, pre_buyer | 28 天预实验用户基线，用于平衡性、CUPED |
| `incentive_ledger` | ledger_id, design, event_id, cost_type, user_id, experiment_group, cluster_id, cost, event_time | 固定激励成本台账；与订单补贴分离 |

### 模拟设计的三个关键点

1. **双世界**：同一批 32,000 种子用户，同时跑 user-level 和 cluster-level 两套随机化；这样可以直接比较两种设计的 estimand，而不是只跑一个实验。
2. **真实效应嵌入**：分享/订单的直接效应与溢出效应、补贴率、退款率、点击/参团/注册概率都是显式结构参数，真值保存在 `data/truth/true_effects.json`，用于检查估计是否接近真值。
3. **外部新客按世界生成**：新客只有在被邀请的世界才存在；其 `experiment_group` 是邀请人的 arm，用于拉新漏斗；新客不进入 SRM，也不被当作独立随机单元。
4. **全成本口径**：订单表里的 `subsidy_cost` 是订单补贴；`incentive_ledger` 记录 treatment 的分享/成团/新客固定激励。两者相加得到全成本补贴，并用于最终 ROI 与护栏判断。
5. **成团订单层**：订单可追溯 `group_id` 与 `order_type`；成团订单占比是本期新增的机制指标，用于把“分享→参团→成团→支付”链路对账。

## 4. 模块索引

| 模块 | 文档 | 关键输出 |
|---|---|---|
| 指标体系 | [METRICS.md](METRICS.md) | 指标口径、公式、窗口、粒度 |
| SUTVA / 网络干扰 | [NETWORK_INTERFERENCE.md](NETWORK_INTERFERENCE.md) | 跨组边 50.44%、对照污染 84.4%、实际触达 40.35% |
| 实验设计与聚类随机 | [EXPERIMENT_DESIGN.md](EXPERIMENT_DESIGN.md) | 样本量、MDE、DEFF=1.944、SRM |
| AB 结果与溢出 | [AB_RESULT.md](AB_RESULT.md) | user 1.50pp vs cluster 3.17pp；全成本增量 ROI 2.56 |
| 异动归因 SOP | [ATTRIBUTION_SOP.md](ATTRIBUTION_SOP.md) | 生鲜 -1.657pp、paid_ads -1.218pp；局部切片 7/7 天报警 |
| 阈值设定与报警 | [THRESHOLD.md](THRESHOLD.md) | 成团率 critical 70.73%；连续 2 天 + 切片 BH-FDR；事故切片检测 6 天 |
| 复购与补贴 | [REPURCHASE_ANALYSIS.md](REPURCHASE_ANALYSIS.md) | 日用百货 +7.01pp；补贴依赖 vs 自然复购 |
| 数据质量 | [DATA_QUALITY.md](DATA_QUALITY.md) | 34 项完整性检查、28 项 SQL/Python 对账全部通过 |
| 方法验证 | [VALIDATION.md](VALIDATION.md) | 协变量平衡、CUPED、CATE、A/A、真值恢复 |
| 数据字典 | [DATA_DICTIONARY.md](DATA_DICTIONARY.md) | 表、字段、指标口径 |
| 演示 | [DEMO.md](DEMO.md) | 3 分钟路径 |
| HR / 面试官版 | [HR_SUMMARY.md](HR_SUMMARY.md) | 七要素介绍、30 秒/2 分钟/简历条目 |
| 可视化大屏 | [docs/index.html](docs/index.html) | 动态 ECharts：8 个 KPI、7 张图、决策与质量面板 |
| 真实数据可行性 | [REAL_DATA_SOURCES.md](REAL_DATA_SOURCES.md) | 公开 PDD 用户级数据不可得；官方 API/财报/公开代理数据集路径 |

## 5. 核心结论（来自实际运行）

### 5.1 SUTVA 违背

| 指标 | user-level | cluster-level |
|---|---:|---:|
| 跨组社交边比例 | **50.44%**（23,405 / 46,405） | 0% |
| 对照组结构污染（有处理组好友） | **84.40%**（13,504 / 16,000） | 0% |
| 对照组实际触达（收到处理组邀请） | **40.35%**（6,456 / 16,000） | 0% |
| 跨组内部邀请比例 | 50.14% | 0% |

对照组“有处理组好友”订单率 19.50%，“无处理组好友”16.87%，差 +2.63pp（p=0.0014）。用户级随机不能直接当作干净 AB。

### 5.2 用户级 vs 聚类级

| 指标 | user-level 提升 | cluster-level 提升 |
|---|---:|---:|
| 订单转化率 | +1.50pp（CI 0.63-2.37） | **+3.17pp（CI 1.99-4.35）** |
| 分享率 | +6.75pp | +8.90pp |
| GMV/人 | +1.91 元 | +2.80 元 |
| 新客首单率（新客中） | +1.34pp（p=0.077） | +3.15pp（p=0.0001） |

### 5.3 溢出与真实增量

- 直接效应（user-level）约 1.50pp；
- 暴露映射溢出约 2.70pp（CI 1.48-3.93），对照组暴露 vs 未暴露 +2.63pp；
- 设计差异（cluster ITT − user ITT）1.67pp，接近嵌入真值 1.71pp；
- cluster 增量：总订单 +1,842 单（CI 1,315-2,338）、总 GMV +10.02 万元（CI 6.54-13.43 万元）、增量新客 +728 人（CI 599-859）、增量新客首单 +254 人（CI 187-324）；
- 固定激励成本 +1.42 万元（CI 1.37-1.48 万元）；全成本增量补贴 +3.91 万元（CI 3.55-4.27 万元），全成本增量 ROI **2.56**（CI 1.88-3.16）。

### 5.4 上线建议

**灰度上线，不建议直接全量。**

规则评估：主指标通过、增量 ROI 通过、**退款率未通过**（cluster +1.28pp，CI 0.47-2.07pp；含新客总退款率 +1.18pp，CI 0.40-1.95pp）、**全成本补贴未通过**（+1.22 元/种子用户，阈值 0.80；其中固定激励 +0.45 元/种子用户）。建议 20%-30% 流量、保留 cluster holdout、限额限人群、2 周后复评。

### 5.5 异动归因与复购

- 8/22-8/28 整体成团率 74.07%→72.88%（-1.19pp，p=0.0259）；
- 贡献最大：生鲜 -1.657pp、paid_ads -1.218pp；受影响切片 `paid_ads/生鲜/tier3-4` 69.04%→36.27%，新客 63.52%→22.56%，开团量稳定，单均补贴下降，其他切片稳定；
- 复购：日用百货 +7.01pp（p=0.0028）、美妆 +5.83pp（p=0.0504）、数码 +5.62pp（p=0.0873）；生鲜/食品自然复购高但无额外提升；
- 高潜在补贴敏感人群复购 +4.16pp（CI 1.14-7.48），低敏感 +1.65pp（CI -1.46-4.60），支持“补贴依赖型复购”的存在。
- 报警引擎在 180 天中输出 21 条切片报警，全部落在 8/22-8/28；受影响切片 `paid_ads_fresh_tier34` 连续 6 天触发，channel=paid_ads、category=生鲜也被识别，整体阈值无报警。

### 5.6 方法验证

- 协变量平衡：user-level 最大 |SMD| 0.021，cluster-level 最大 |SMD| 0.029，全部 <0.10；
- A/A：用 28 天预实验 `pre_buyer` 做 1,000 次随机 16k/16k 切分，cluster-robust p 假阳性率 5.5%，接近 5%；
- CUPED：user/cluster 的订单转化方差缩减约 0.1%，因为 28 天预实验订单很稀疏；CUPED 结果与未调整结果基本一致，不作为主口径替代；
- CATE：渠道、城市、新老客、预实验买家的订单提升均为正，点估计约 +2.5pp 到 +3.8pp，未见强异质性证据；CATE 只作为探索性分层。

## 6. 复现与验证

### 6.1 已执行的命令与退出码

| 命令 | 退出码 | 说明 |
|---|---:|---|
| `make --version` | 0 | GNU Make 4.4.1（Windows 11 / MSYS2 UCRT64） |
| `make check-env` | 0 | Python 3.12.2 与 8 个依赖检查通过 |
| `make all` | 0 | 完整 GNU Make 流程：数据 → DuckDB → SQL → 分析 → 测试 → demo |
| `make test` | 0 | 13 passed |
| `make demo` | 0 | 3 分钟演示 |
| `python run_all.py` | 0 | 不依赖 make 的完整一键入口；13 passed；约 174 秒 |
| `python run_all.py --skip-data` | 0 | 复用已有数据；13 passed；约 86 秒 |
| `python scripts/generate_data.py` | 0 | 生成数据；约 40-75 秒 |
| `python scripts/build_db.py` | 0 | 构建 DuckDB |
| `python scripts/run_sql.py` | 0 | 16 个 SQL 文件全部运行 |
| `python scripts/run_all.py` | 0 | 7 个分析模块 |
| `python -m pytest -q` | 0 | 13 passed |
| `python scripts/run_demo.py` | 0 | 3 分钟演示 |
| `python scripts/verify_reproducibility.py` | 0 | 15 个文件 SHA-256 完全一致 |

### 6.2 运行日志

- [generate_data.log](reports/generate_data.log)
- [build_db.log](reports/build_db.log)
- [sql_execution.log](reports/sql_execution.log)
- [run_all.log](reports/run_all.log)
- [run_alerts.log](reports/run_alerts.log)（报警引擎：21 条切片报警，事故切片检测 6 天）
- [pytest.log](reports/pytest.log)
- [reproducibility.log](reports/reproducibility.log)
- [make_all_gnu.log](reports/make_all_gnu.log)（GNU Make 4.4.1 `make all` 全流程）
- [make_check_env.log](reports/make_check_env.log)（`make check-env`）
- [make_test_gnu.log](reports/make_test_gnu.log)（`make test`，13 passed）
- [make_demo_gnu.log](reports/make_demo_gnu.log)（`make demo`）
- [run_all_oneclick_full.log](reports/run_all_oneclick_full.log)（根目录 `python run_all.py` 全流程）
- [run_all_oneclick.log](reports/run_all_oneclick.log)（`python run_all.py --skip-data`）
- [make_all.log](reports/make_all.log)（`python scripts/make_runner.py all` 全流程日志）
- [make_cmd_demo.log](reports/make_cmd_demo.log)（`.\make.cmd demo` 包装验证）

### 6.3 从零复现

```powershell
cd pdd-network-experiment
python -m pip install -r requirements.txt
python run_all.py

# 或按步骤
python scripts/generate_data.py
python scripts/build_db.py
python scripts/run_sql.py
python scripts/run_all.py
python -m pytest -q
python scripts/run_demo.py
```

或使用 GNU Make：

```bash
make all
```

CI 配置见 [.github/workflows/ci.yml](.github/workflows/ci.yml)：在 Ubuntu + Python 3.12 上运行完整 `python run_all.py`，随后执行 `scripts/verify_reproducibility.py`。

## 7. 假设与局限

1. 数据是模拟数据，不是拼多多真实数据；所有结论用于验证分析方法，不代表真实业务结论。
2. 社交图固定，每个社区是连通分量；真实图有跨圈层弱连接，cluster-level 残余污染不会严格为 0。
3. 只模拟正向、单跳、可加的同伴效应；没有链接疲劳、补贴套利、库存挤兑等负溢出。
4. 外部新客不进入社交图，不能递归分享；K_new 是单代口径。
5. 14 天窗口无法覆盖长期留存和跨周期复购。
6. 运营日表是独立的聚合数据，不是由实验事件逐条汇总；它用于归因和阈值模块，与实验数据不是同一时间窗口。
7. Windows 11 已安装 GNU Make 4.4.1（`E:\MSYS2\ucrt64\bin`）；若在普通 PowerShell 使用，需要先把 MSYS2 和 Python 加入 `PATH`，或在 MSYS2 UCRT64 终端中执行。
8. 所有效应量、样本量、阈值均基于本模拟；真实业务需要用自己的基线、图和补贴成本重新校准。
9. 本版订单可按 `group_id` 追溯到成团订单，但订单总转化率仍由用户级 propensity 生成，成团更多体现为订单结构/机制指标，而不是完整的因果中介；若要估计“成团→订单”的中介效应，需要把订单总量也写成成团率的函数并重新校准。
10. CUPED 在本模拟中方差缩减很小（28 天预实验订单稀疏）；A/A 只在预实验 `pre_buyer` 上做，真值恢复尚未做 50-100 次重复模拟的覆盖率检验。这些是下一版方法验证的重点。

## 8. 环境与版本

```text
Python 3.12.2
numpy 2.1.1
pandas 2.2.2
scipy 1.14.1
statsmodels 0.14.4
networkx 3.4.2
matplotlib 3.9.2
duckdb 1.1.3
pytest 8.3.4
```

固定随机种子：`20250901`。
