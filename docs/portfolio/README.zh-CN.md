# 作品集导览

[English](README.md) | 简体中文

给审阅者的一条阅读路线，约需 20 分钟。OpsPilot 是调查 Kubernetes 事故的 AI Agent：它通过只读工具收集证据，发布根因报告，报告里每条结论都引用背后的查询；另有一个不含模型的独立进程确认服务是否已经恢复。OpsPilot 从不执行生产变更或修复；合格结论发布后，恢复观察（只读）可以自动授权，其余一切仍由人控制。它按生产标准设计、构建和运维。

57 秒概览（英文字幕）：

https://github.com/user-attachments/assets/dcbc0f35-e940-4afe-8495-aeac3e8a3395

## 1. 它是什么、拒绝做什么（3 分钟）

- [README](../../README.zh-CN.md)：它做什么、结果以及如何安装。
- [PRODUCT-CONSTRAINTS.md](../../PRODUCT-CONSTRAINTS.md)：运行时规则。不写生产、不做发布门、没有 shell；模型写的 SQL 只能是只读账号上的单条读语句。
- [架构](architecture.zh-CN.md)：有哪些进程、各自负责什么，以及一次事故如何在其中流转。

## 2. 一次事故，从头到尾（5 分钟）

这次事故在一台新装的主机上运行。Kubernetes（kind）上的 OpenTelemetry Demo 和 OpsPilot（经 Compose）都用仓库里的脚本安装（[安装证据](../evidence/f9-clean-install-2026-11-09/README.md)）。时间为 2026-11-10 的 UTC。下表每一行都是一条数据库记录，列在 [f9-steps-2-4 证据第 2 步](../evidence/f9-steps-2-4-2026-11-10/README.md#第-2-步一次事故从告警到归档)中：

| 时间 | 发生了什么 |
|---|---|
| 07:07 | 在 checkout 链路注入 flagd 故障 `paymentFailure` |
| 07:13 | Alertmanager 触发 `CheckoutPlaceOrderErrorRatioHigh`，OpsPilot 开出事故和一个 Run |
| 07:13–07:16 | 12 轮模型调用、20 次只读 Prometheus/Jaeger 查询。报告为 `supported`，根因与注入的故障一致 |
| 07:16 | 合格结论发布后，恢复观察自动获得授权 |
| 07:19 | 故障被移除 |
| 07:43 | Observer 用自己的账号、不用模型，在持续健康的窗口之后记录 `recovery_confirmed` |
| 07:45 | worker 起草复盘，等待人工审核 |
| 09:39 | 在工作台关闭事故 |

在同一台主机上，还在 Run 进行中杀掉 worker，Run 在同一事故上恢复（第 3 步）；并在有在途工作的情况下把发布镜像升级、回滚、再升级（第 4 步）。

2026-11-27 在另一台按同样方式安装的新主机上又跑了一次，用重设计后的工作台从告警走到复盘获批；截图见 [README](../../README.zh-CN.md#工作台里的一次事故)，记录见[该次证据](../evidence/workbench-live-2026-11-27/README.md)。包含知识审批在内的完整流程讲解见 [docs/demo/m1-end-to-end.md](../demo/m1-end-to-end.md)。

## 3. 效果如何（5 分钟）

- [评测结果](../../README.zh-CN.md#结果)。五个公开基准，每道题都经过产品自己的接收入口、worker、PostgreSQL 和只读工具：HolmesGPT 官方公开评测集 163/171（HolmesGPT 162/171，同模型、同 judge）；Cloud-OpsBench 100 题抽样 JRA 0.96，基准自带参考 agent 在同模型下为 0.89；SREGym Lite 43/51；ITBench SRE 现场版在故障注入成功的 22 个场景中 14 个找到根因；ITBench-Lite 82/105 pass@1。
- [与 HolmesGPT 的正面对比](../results/f1-same-condition-comparison-2026-11.md)（英文）。两个系统用同一集群、同样的故障、同一模型、同一只读代理和同样的预算，每个场景 3 次。在代码冻结后出的 6 个保留场景上，OpsPilot 3 次全过的场景是 3/6，HolmesGPT 是 1/6；单次通过率 77.8% 对 50%。判分采用否决优先：确定性检查先于两个 LLM judge。数字来自封存的 [S10 证据](../evidence/f1-s10-scoring-2026-11-06/)。
- [72 小时 soak](../evidence/m3-soak-2026-11-07/README.md)。33/33 次计划内故障注入与演练全部执行，包括杀 worker 和切断模型出口；每个故障事故都在告警后 10 分钟内开始调查；web 的 `/readyz` 可用率 100%，worker 99.95%。

## 4. 如何运维与保障安全（4 分钟）

- [运维](operations.zh-CN.md)：健康检查、常见情形及处理、升级与回滚、数据与费用。
- [威胁模型](threat-model.zh-CN.md)：每条产品规则、由什么强制执行，以及证据。
- [上游归属](upstream-attribution.zh-CN.md)：从 HolmesGPT 和 DeepSeek tokenizer 改编了什么、适用哪些许可证，以及和谁做了对比。

## 5. 如何构建（3 分钟）

- 由 AI 编码、测试与审查 Agent 在「合同先行、验收门把关」的流程下编排完成。每个非平凡步骤开工前，由未参与实现的 Agent 对照真实代码预审合同，把实现者原本要自己猜的每个语义点列成决定表。
- 合同先行。设计决策见 [C3 技术方案](../design/technical-proposal-2026-09-07.md) 和 [ADR](../adr/)。验收步骤见 [feature_list.json](../../feature_list.json)；只有每一步都有证据，功能的 `passes` 才会翻转。
- 证据优先于声称。真实运行会在 [docs/evidence/](../evidence/) 下留下冻结的 `summary.json`。
- 作者分离。验收测试和审查由未参与实现、以全新上下文启动的 Agent 完成，这是 [AGENTS.md](../../AGENTS.md) 中项目规则的要求。

## 动手试试

在一台干净的 Ubuntu 24.04 主机上，按 README 的[同一台主机上的 OpenTelemetry Demo 环境](../../README.zh-CN.md#同一台主机上的-opentelemetry-demo-环境)一节操作。需要一个 DeepSeek API key。环境启动约需 5 分钟；执行 `fault inject` 后，checkout 告警约在 5–7 分钟内触发。
