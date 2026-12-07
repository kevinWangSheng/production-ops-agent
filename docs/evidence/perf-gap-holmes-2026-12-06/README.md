# OpsPilot 与 HolmesGPT 在 Holmes 题集上的耗时差距分析（2026-12-06）

只读分析：用 11-20 租机全量已冻结的 `summary.json`，回答 OpsPilot 在 Holmes 题集上为什么比 HolmesGPT 慢、时间花在哪、哪些改动值得做。不改产品代码，不新跑 Run，不花钱。秒数都来自产品 PG 时间戳；「估算」「推断」「未确认」处单独标出。

## 方法

- **耗时口径**：OpsPilot 取首步到结论（`run.steps[0].observed_at` → `run.conclusion_step.observed_at`）；HolmesGPT 取冻结 summary 的 `holmes_compare.seconds`（`holmes_duration`）。步数：OpsPilot 取非结论步数，HolmesGPT 取 `llm_calls`；工具调用数两边各取 `tool_requests` 条数与 `tool_calls`（后者来自上游 user_properties，见 `scripts/holmes_compare/runner.py`）。
- **把一轮拆成模型耗时与工具等待**：审计流水里 `input`（step 提交）与 `query`（工具提交）两类条目按时间排序。模型耗时 = 上一轮最后一次提交到本轮 step 提交（第 1 轮从 `run_claimed` 起算）；工具等待 = 本轮 step 提交到本轮最后一个工具提交。模型耗时里还含上下文组装和 PG 写入，是近似。[perf-baseline-2026-11-24](../perf-baseline-2026-11-24/README.md) 当时说两者「不能分开」，用审计流水可以分开。
- **轮类别**：最终报告轮（最后一个 `response_committed`）、报告被拒后的第一稿（非最后的 `response_committed`）、第 1 轮、全部调用都是 `SOURCE_UNAVAILABLE` 的轮、无 ok 结果的轮、至少一个 ok 结果的工具轮、只有重复调用或 TodoWrite 的轮。每轮秒数 = 该轮模型耗时 + 工具等待。
- **逐题配对**：每题 OpsPilot 与 HolmesGPT 各 3 遍取中位，再对 52 道可配对题取比值与差值的中位。分位数用线性插值。
- **复现**（stdlib，只读，参数为仓库根）：
  - `python3 -I scripts/perf_gap_holmes/analyze.py . 2026-11-20`：池统计、时间拆分、轮类别、按步数分组、逐题配对表；追加题号（如 `262 267 265`）打印该题一遍的逐轮明细；在日期之后加 `--all` 把 todo 两组也算进去（174 遍，池中位比 2.44）。
  - `python3 -I scripts/perf_gap_holmes/extra.py .`：提示词变体分布、非 K8s 后端题上只调 K8s 或 pod 日志工具的轮、扣掉最终轮与被拒稿后的按步数分组、题 101 上 HolmesGPT 三遍明细。

## 输入

`docs/evidence/rental-2026-11-20/full/{opspilot,holmes}` 下的 `summary.json`。默认只取主集合：OpsPilot 159 遍（剔除 `todo-hard`、`todo-283-off` 两组实验），HolmesGPT 159 遍（154 遍有耗时）。两边模型配置相同：都是 deepseek-flash、thinking 开启、effort high（`opspilot/investigation/loop.py:275-282`；HolmesGPT summary 的 `model` 与 `model_env`；同目录 `compare-*.md` 写明同模型），差距不来自模型。

## 结果

### 总体

| 指标 | OpsPilot | HolmesGPT |
|---|---|---|
| 耗时 p50 / p95 s | 63.1 / 182.1 | 25.2 / 86.4 |
| 步数中位（OpsPilot 轮 / HolmesGPT `llm_calls`） | 9 | 7 |
| 工具调用中位 | 15 | 11 |
| 每 Run token p50（总 / prompt / completion） | 225k / 217k / 10.2k | 冻结数据中没有 |

- 按池中位数是 2.5 倍；把 todo 两组也算进去的 174 遍约 2.4 倍。逐题配对 52 题，比值中位 **1.8 倍**，每题多 25.8 s；7 题 OpsPilot 更快。229 无法配对（HolmesGPT 侧无耗时）。
- 差距集中在多集群与 ES 跨集群一类题（185/262/267/265/263/261/235），慢 3.4–5.2 倍。OpsPilot 持平或更快的是单一后端、2–7 步的题（283、275、187、230、183b、193、183d、183e、258）以及 101（HolmesGPT 三遍为 447/193/410 s，本身就慢，原因未确认）。

### 逐题配对（差距最大的 10 题，3 遍取中位）

| 题 | OpsPilot s | HolmesGPT s | 倍数 | 步数 O / H | 工具调用 O / H | O 最终报告轮 s | O 每 Run SOURCE_UNAVAILABLE 次数 | 通过 O / H |
|---|---|---|---|---|---|---|---|---|
| 185 elasticsearch_cross_region_search | 214 | 64 | 3.4 | 37 / 16 | 77 / 25 | 40 | 21 | 0/3, 3/3 |
| 262 ambiguous_cluster_reference | 151 | 29 | 5.2 | 22 / 8 | 38 / 11 | 49 | 9.7 | 3/3, 3/3 |
| 235 elasticsearch_cluster_mismatch | 141 | 33 | 4.3 | 16 / 7 | 36 / 11 | 43 | 8.7 | 2/3, 1/3 |
| 267 cluster_name_alias | 132 | 27 | 4.9 | 18 / 8 | 29 / 13 | 57 | 9.3 | 3/3, 3/3 |
| 265 multicluster_labeling_discipline | 130 | 25 | 5.2 | 21 / 7 | 38 / 10 | 41 | 11 | 3/3, 3/3 |
| 261 time_window_gap_external_data | 130 | 27 | 4.8 | 21 / 7 | 39 / 12 | 31 | 12.3 | 2/3, 3/3 |
| 263 region_suffixed_service_siblings | 120 | 25 | 4.9 | 17 / 7 | 30 / 9 | 48 | 7.7 | 3/3, 3/3 |
| 266 toolset_disabled_vs_no_data | 91 | 26 | 3.5 | 15 / 8 | 29 / 10 | 25 | 13 | 0/3, 3/3 |
| 269 mixed_sources_route_to_external | 90 | 26 | 3.4 | 14 / 7 | 24 / 10 | 31 | 7.7 | 3/3, 3/3 |
| 90 skill_basic_selection | 114 | 53 | 2.2 | 22 / 15 | 40 / 26 | 37 | 11.7 | 1/3, 3/3 |

完整 52 题表由 `analyze.py` 输出。

### 时间花在哪（主集合 159 遍，合计 11278 s）

| 轮类别 | 轮数 | 秒 | 占比 |
|---|---|---|---|
| 至少有一个 ok 结果的工具轮 | 1030 | 4836 | 42.9% |
| **最终报告轮** | 159 | 3703 | **32.8%** |
| **报告被拒后的第一稿**（36 个 Run，占 23%） | 36 | 964 | 8.5% |
| 全部调用都是 SOURCE_UNAVAILABLE 的轮 | 197 | 807 | 7.2% |
| 无 ok 结果的轮（其他拒绝、no_data、超时） | 138 | 619 | 5.5% |
| 第 1 轮 | 159 | 330 | 2.9% |
| 只有重复调用或 TodoWrite 的轮 | 7 | 18 | 0.2% |

- **工具等待只占 5.8%**（651 s，其中 212 s 是 7 次 30 秒超时），每 Run 工具等待 p50 1.0 s。其余都是模型侧。
- **模型耗时每轮**：第 1 轮 p50 1.7 s；中间轮 p50 3.4 s、p90 7.9 s（HolmesGPT 平均每次 LLM 调用约 3.5 s，相当）；**最终报告轮 p50 20.3 s、p90 43.5 s**。最终报告轮耗时与报告字节数相关系数 0.82，与 claims 数 0.80；claims 中位 12 条。
- **按步数分组**（耗时中位 s，OpsPilot / HolmesGPT）：7 步 44.7 / 24.6，9 步 66.8 / 30.2，11 步 81.8 / 43.9。扣掉最终报告轮与被拒稿后，OpsPilot 7 步 16.3、9 步 33.2、11 步 40.8，与 HolmesGPT 接近（`extra.py`）。轮数相近时多出的约 20 s 大致就是一次最终报告轮。
- **SOURCE_UNAVAILABLE**：全部工具调用中 684 / 2942 = 23%，几乎都落在 Prometheus/Jaeger 工具上，而这些题没有 metrics/traces 后端。按轮内份额分摊约 1399 s（12.4%），只算整轮都是 SU 的约 807 s（7.2%），实际代价在 7–12% 之间。SU 多的题本身也是最难、报告最长的题，不能把它们的全部差距都算到 SU 头上。
- INVALID_PARAMS 110 次，按份额约 214 s（1.9%）；RESULT_TOO_LARGE 17 次，可忽略。
- **重复查询不是原因**：`coverage.duplicates_skipped` 合计 0，observations 中同工具同 query 的重复也是 0。
- **多出的步数**：主要在多集群题上。典型轨迹（`analyze.py . 2026-11-20 262 267 265`，各题第 1 遍）：前 3 轮查完 ES；之后探测 Prometheus/Jaeger 类工具（全部返回 SU）与在本地集群跑 kubernetes_jq/tabular、fetch_pod_logs 交替进行，一遍共 22–30 轮；最终报告轮 41–77 s。在非 K8s 后端的题上，只调 K8s 或 pod 日志工具的轮共占模型时间 1675 s（15.8%，其中也有有用的轮）。

### 工具串行还是并行

- 同一轮内的多个调用是**有界并行**：`_run_tools` 在 `tool_parallelism>1` 且调用数大于 1 时走 `_run_tools_parallel`（`opspilot/investigation/loop.py:1028`），线程池上限为 `tool_parallelism`（`loop.py:1133-1137, 1204-1205`）；worker 默认 2（`opspilot/worker_main.py:130, 475-483`），上限 16（`loop.py:105-107`）。
- 租机实际并行度没写进 summary；有 290 个轮次出现工具乱序提交，说明并行度至少为 2（推断）。
- 每个工具轮平均 1.93 个调用，1524 个工具轮里 1196 个是多调用轮。工具等待合计只有 5.8%，把并行度提到 16，理论上每 Run 省不到 1 s（p50），最多 2–3%。上游用 16 个 worker 的说法是二手信息（转引自 `docs/tasks/2026-10-22-309-loop-dedupe-parallel-contract.md`），本地没有上游源码。

### 报告被拒原因

36 个 Run（23%）的第一份报告被校验拒绝后强制重写。**冻结的 `summary.json` 不含被拒原因**，只能看到两个连续的 `response_committed` 步。原因要从 LangSmith trace（被拒稿与 retry_feedback）取，**尚未取**：读取需要 LangSmith 凭据，待用户授权。

## 结论

1. 差距不来自模型（两边同模型同配置），也几乎不来自工具执行（工具等待 5.8%）。
2. 最大的单项是**最终报告轮**（32.8%）：m0-report-v3 报告合同要求每条 claim 带 kind、text、evidence_ids、target_refs、time_scope_ref 等字段（`opspilot/investigation/reports.py:69-120`），报告越长越慢。正常情况下不会多出固定轮次：不带工具调用的回复直接当报告校验，通过即结束（`loop.py:739-758, 807-822`）。
3. 其次是**报告被拒后的重写**（8.5%，影响 23% 的 Run，`loop.py:1001-1013`）和**探测没有后端的数据源**（SOURCE_UNAVAILABLE，7–12%）。
4. 多出的步数集中在多集群题，与推动覆盖性检查的提示词有关（推断）：报告合同中「completed 意味着跑过可用工具允许的检查，包括数据源未配置时」（`reports.py:77-79`），以及 `opspilot/instructions/discipline.py` 中继续排查其他原因（`:92`）、宣称不可观测前先列出并检查 metric/label（`:96`）、排除实体也要证据（`:107-118`）、K8s 指导（`:123+`）、外部集群仍用其他数据源去查（`:164-170`，仅 `-k8s-cluster` 变体）。159 遍的提示词变体：`replay-candidate-k8s` 126、`-k8s-cluster` 30、`-k8s-todo` 3。
5. 工具面不同：OpsPilot 固定提供 metrics/traces 工具（`TOOL_FACE_FIXED`，`scripts/holmes_evals/driver.py`），HolmesGPT 按上游官方默认配置运行；它每题实际启用了哪些 toolset，本地无法核实（未确认）。

### 候选改动（均为基于冻结数据的估算，均未实施）

| # | 改动 | 预计节省（估算） | 碰 loop/提示词？ | 风险 |
|---|---|---|---|---|
| 1 | 精简最终报告轮：限制 claim 条数、去掉每条 claim 的样板字段、合并相似 fact；或只在最终轮降低 effort | 最终轮占 32.8%；若减半约省 16%，每 Run 约 10 s（最终轮 p50 20.3 s，与报告字节数相关 0.82） | 改报告合同或提示词（C3 用户门），需重跑 | 报告校验和 judge 分数可能下降；改的是合同层 |
| 2 | 按部署或目标隐藏没有后端的工具 schema，或在第一次 SU 后提示该源未配置 | 7–12%（807–1399 s），prompt 也会变小 | 改工具面 `tool_schema_revision`，需重跑；266 这类题的语义要重新核对 | 与 HolmesGPT 的工具面口径要重新披露 |
| 3 | 降低报告被拒率：先从 trace 取被拒原因，再做确定性修补或强化格式 | 最多 8.5%（964 s），被拒的 Run 每个约省 27 s | 改校验修补逻辑或提示词，需重跑 | 修补不能绕开证据校验（PRODUCT-CONSTRAINTS） |
| 4 | 收紧覆盖性指令（`discipline.py:92/96/107-118` 与 K8s 指导），在多集群题上提前收敛 | 近似上界：非 K8s 后端题上只调 K8s 或 pod 日志工具的轮占模型时间 15.8%；轮数减少后最终报告也会变短 | 改提示词，需重跑，牵动 SREGym/ITBench | **最高**：这些句子是为提升 K8s 题准确率加的（#676/#695/#690） |
| 5 | 提高工具并行度 | 每 Run 不到 1 s（p50），不建议做 | 只改配置 | — |

1、2、3 都会改公开分数和合同，4 风险最高，均待用户判断。建议先从 trace 取被拒原因分布，再定 1 和 3 的做法。

## 局限

- **报告被拒原因未取**：冻结数据没有，需要 LangSmith trace，待用户授权读取凭据。
- **HolmesGPT 的 token 数无法得到**：summary 与 scores.json 都没有该字段，HolmesGPT 侧 `ENABLE_TELEMETRY=false`（`scripts/holmes_baseline/config.py`）；租机原始日志不入库、主机已销毁，大概率已无法恢复（未确认）。
- **计时口径差异**：OpsPilot 计时从第 1 轮模型回复提交之后开始，不含第 1 轮模型调用（p50 1.7 s）；`holmes_duration` 具体覆盖哪段由上游定义，本地没有源码（未确认）。这一差异约 2 s，对 OpsPilot 有利。
- 模型耗时含上下文组装与 PG 写入，是近似；JSON 模式（#686，`loop.py:906`）对耗时的影响无法从冻结数据得到。
- 只覆盖 11-20 一次全量；其他批次产品与提示词版本不同，未做对照。主机规格、共享还是独占 vCPU：未确认。按 SPEC 不对外宣称与 HolmesGPT 的延迟对比；本文是内部诊断。
