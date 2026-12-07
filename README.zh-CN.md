# OpsPilot — 只读运维调查 Agent

[English](README.md) | 简体中文

OpsPilot 是调查 Kubernetes 事故与发布后回归的 AI Agent。它接收 Alertmanager 告警，经只读网关查询指标、trace、日志、Kubernetes 对象和数据库，发布根因报告，报告里每条结论都引用产生它的那次查询。它按生产标准设计、构建和运维：崩溃可恢复的持久化执行、始终优先的人工控制，以及一个不含模型的独立恢复观察进程。

[![OpsPilot 用 trace 证据排除两个假设，告警后 1 分 43 秒报告根因 Deployment otel-demo/payment](docs/assets/promo/opspilot-promo-loop.gif)](https://github.com/user-attachments/assets/dcbc0f35-e940-4afe-8495-aeac3e8a3395)

*12 秒循环片段。[观看 57 秒完整版](https://github.com/user-attachments/assets/dcbc0f35-e940-4afe-8495-aeac3e8a3395)（英文字幕）。*

| 评测 | OpsPilot | 对照 |
|---|---|---|
| HolmesGPT 官方公开评测集（57 题 × 3，同模型、同 judge） | **163/171** | HolmesGPT 162/171 |
| Cloud-OpsBench（分层抽样 100 题，确定性评分器） | **JRA 0.96** | 基准自带的参考 agent，同模型：0.89 |
| 与 HolmesGPT 正面对比（6 个保留场景 × 3 次，同集群、同故障、同模型、同预算） | **3/6 个场景 3 次全过**；单次通过率 77.8% | HolmesGPT：1/6；50% |
| SREGym Lite 诊断（17 道现场故障题 × 3） | **43/51** | |
| ITBench SRE 现场版（在新部署的环境里注入故障，从告警开始调查） | 故障注入成功的 22 个场景中 **14 个**找到根因 | |
| ITBench-Lite SRE（35 个场景 × 3，官方评测器） | **82/105** pass@1 | |

项目由 AI 编码、测试与审查 Agent 在「合同先行、验收门把关」的流程下编排完成；只有每条验收步骤都留下证据，功能才会标为通过。

[结果与证据](#结果) · [作品集导览](docs/portfolio/README.zh-CN.md) · [架构](docs/portfolio/architecture.zh-CN.md) · [安装](#用-docker-compose-安装)

## 工程亮点

- **持久化执行。** 每一轮模型调用和每个工具结果都先提交到 PostgreSQL 再进入下一步，已提交的行是唯一的恢复依据（[ADR-0003](docs/adr/0003-business-state-recovery-authority.md)）。租约、执行 epoch 和控制代际为每次写入设栅栏，迟到的 worker 无法覆盖更新的工作。在任何时刻（模型调用在途、回复刚提交、工具调用在途）用 `kill -9` 杀掉 worker，替补 worker 会从这些行接着跑同一个 Run（[证据](docs/evidence/f2-kill-resume-live/README.md)）。
- **只读工具网关。** 模型拿到的是工具名，不是 shell 或客户端。覆盖 Prometheus、Jaeger、Kubernetes、Elasticsearch/OpenSearch、Loki、VictoriaLogs、SQL、MongoDB、Redis/Valkey、Kafka、Argo CD 和 Helm 的最多 66 个工具，全部经过 `ReadOnlyToolExecutor`，由它负责目标范围、时间窗、预算、结果大小、暂停检查和凭据脱敏。模型写的 SQL 只能是单条读语句，用只读账号执行，每次连接后自检账号权限；在支持的数据库引擎上还包在只读事务里，事务总是回滚。136/136 的权限探测确认了只读路径（[证据](docs/evidence/f7-authz-probe/run.md)）。
- **带引用校验的报告。** 事实、假设、被排除的假设、反证和缺口分开写，各自引用证据 id。报告发布前，确定性校验器逐条核对引用是否对应 Run 实际观察到的数据；没过的报告带逐条反馈重试一次。结论分 `supported`、`partial`、`inconclusive`，无法完成的 Run 带原因码交给人。
- **独立的恢复观察。** 单独的进程，用自己的只读 Prometheus 账号，不含模型；只有版本化健康档案上的健康窗口持续成立，才记录 `recovery_confirmed`。
- **带 Chat 与调查引导的工作台。** 通过 server-sent events 实时查看调查过程；Chat 面板依据事故记录回答问题；发给调查的消息会在下一轮被正在运行的调查读到；暂停、取消、接管、关闭、重开都是有栅栏、有审计的控制动作。
- **经审核的复盘知识。** worker 起草复盘，每条陈述都引用证据；在工作台批准后才成为后续调查的知识，已批准的条目可以撤销。
- **发布观察。** 版本变更事件开启观察窗口，延迟出现的回归会变成事故。
- **按服务标准运维。** 在按 digest 钉住的版本上跑完 72 小时 soak：33/33 次计划内的故障注入与演练全部执行，web 的 `/readyz` 可用率 100%，worker 99.95%（[证据](docs/evidence/m3-soak-2026-11-07/README.md)）。在新装主机上完成一键脚本的 Docker Compose 安装，以及带在途工作的、按 digest 钉住的升级与回滚（[证据](docs/evidence/f9-final2-2026-11-11/README.md)）。容器以非 root 运行，根文件系统只读，丢弃全部 capabilities。
- **可观测性。** 每个运行时都有 Prometheus 指标和健康端点，另有针对 worker 缺席和模型调用失败的自告警规则、结构化 JSON 日志，并通过 OpenTelemetry 把 trace 导出到 LangSmith（[ADR-0006](docs/adr/0006-trace-evidence-and-backlog.md)）。
- **供应链。** CI 中每个 GitHub Action 按提交 SHA 钉住，每个服务镜像按 digest 钉住，下载的二进制按 sha256 校验，用 gitleaks 扫描全部分支历史中的密钥，workflow 权限最小化；发布带构建 provenance 推送到 GHCR。
- **评测走真实产品路径。** 五个公开基准（HolmesGPT 评测集、Cloud-OpsBench、SREGym、ITBench 现场版、ITBench-Lite）的驱动把每道题送进产品自己的接收入口、worker、PostgreSQL 和只读工具，每次运行留下冻结的 `summary.json`。正面对比采用否决优先的判分：确定性检查先于任何 LLM judge。

## 它做什么

- **调查。** Alertmanager 告警会开一个事故。告警匹配到已配置的目标时启动一次调查 Run，否则事故交给人。模型通过按目标授权的只读工具收集证据，同时保留相互竞争的假设，发布的报告把事实、假设和缺口分开写。证据不够时直接说明，或者把事故交给人，不做猜测。
- **与人协作。** 操作者在工作台读报告、追问（每次追问开一个新 Run）、全局或按目标暂停调查、关闭或重开事故。人工控制始终优先于 Agent。
- **独立观察恢复。** 人处理完事故后，或合格结论发布后自动开始，独立的 Observer 进程用自己的只读 Prometheus 账号采样服务健康，记录服务是否恢复。它从不执行恢复动作。
- **起草待审核的复盘。** worker 根据事故记录起草复盘；人在工作台批准后，它才作为知识进入后续调查。
- **观察发布。** 版本变更事件开启观察窗口，延迟出现的回归会变成事故。OpsPilot 不批准、不阻断、不执行发布。

数据源全部只读：Prometheus 与 Jaeger；`otel-demo-ext` 工具档位另加 Kubernetes 对象、Pod 日志与 Pod/节点用量、Elasticsearch/OpenSearch、Loki、VictoriaLogs、SQL 数据库（PostgreSQL、MySQL/MariaDB、ClickHouse、SQL Server）、MongoDB、Redis/Valkey、Kafka、Argo CD 应用和 Helm release。

不做的事写在 [PRODUCT-CONSTRAINTS.md](PRODUCT-CONSTRAINTS.md)：不写生产、不做发布门、不执行恢复步骤。

### 工作台里的一次事故

下面是 2026-11-27 在 Kubernetes（kind）上的 OpenTelemetry Demo 里跑的一次，注入的故障是 `paymentFailure`（[证据](docs/evidence/workbench-live-2026-11-27/README.md)）。告警 04:23:04 UTC 触发，报告 04:24:47 发布，根因 `Deployment otel-demo/payment`；Observer 04:44:55 确认恢复；复盘草稿于 04:48:39 以 `operator` 账号在工作台获批。

| 调查中 | 报告 |
|---|---|
| ![调查进行中：已收集的证据](docs/assets/workbench/investigating.png) | ![已发布的报告：结论、根因与引用的证据](docs/assets/workbench/report.png) |
| **恢复观察** | **复盘审核** |
| ![调查日志与独立的恢复观察](docs/assets/workbench/recovery-watch.png) | ![复盘草稿：待核对的陈述与审核决定](docs/assets/workbench/postmortem-review.png) |

## 结果

每道基准题都经过产品本身，用真实模型（DeepSeek `deepseek-flash`）运行；每个 trial 都计入，没有报告的 trial 记 0。

| 评测 | 设置 | OpsPilot | 对照 | 证据 |
|---|---|---|---|---|
| HolmesGPT 公开评测集 | 57 题 × 3 遍，同模型、同 judge | **163/171**（95.3%） | HolmesGPT 162/171 | [运行记录](docs/evidence/rental-2026-11-23/full/run.md) |
| Cloud-OpsBench（754 道基于快照的 K8s 根因题） | 分层抽样 100 题，基准自带的确定性评分器 | **JRA 0.96** | 基准自带的 ReAct agent，同模型：0.89 | [OpsPilot](docs/evidence/cloudopsbench-r20261126/opspilot/summary.json)、[对照](docs/evidence/cloudopsbench-r20261126/control/summary.json) |
| 与 HolmesGPT 正面对比 | 代码冻结后出的 6 个保留场景 × 3 次；同集群、同故障、同模型、同只读代理、同预算 | **3/6 个场景 3 次全过**；单次通过率 77.8% | HolmesGPT：1/6；单次通过率 50% | [结果](docs/results/f1-same-condition-comparison-2026-11.md) |
| SREGym Lite 诊断 | 17 道现场故障题 × 3 遍 | **43/51**（84.3%） | | [分数](docs/evidence/rental-2026-11-20/full/sregym/sregym-lite-full/scores.json) |
| ITBench SRE 现场版 | 在新部署的环境里注入故障，从告警开始调查 | 故障注入成功的 22 个场景中 **14 个**找到根因 | | [运行记录](docs/evidence/itbench-live-full-1125/run.md) |
| ITBench-Lite SRE | 35 个离线快照场景 × 3 遍，官方评测器 | **82/105** 根因 pass@1 | | [运行记录](docs/evidence/itbench-lite-sre-lite-full-r3/run.md) |

运维：

- **72 小时 soak**，在按 digest 钉住的版本上：33/33 次计划内注入全部执行，包括杀 worker 和切断模型出口；web 的 `/readyz` 可用率 100%，worker 99.95%（[证据](docs/evidence/m3-soak-2026-11-07/README.md)）。
- **`kill -9` 恢复**：在真实 Run 的三个断点杀掉 worker，每次都从已提交的行接着跑同一个 Run（[证据](docs/evidence/f2-kill-resume-live/README.md)）。
- **干净主机交付**：在新装主机上完成安装、一次从告警到归档的完整事故、杀 worker，以及带在途工作的按 digest 钉住的升级、回滚与再升级（[安装](docs/evidence/f9-final-clean-host-2026-11-11/README.md)、[事故与杀 worker](docs/evidence/f9-steps-2-4-2026-11-10/README.md)、[升级与回滚](docs/evidence/f9-final2-2026-11-11/README.md)）。
- **版本发布**由 release workflow 打 tag 并推送到 GHCR。最新是 `v0.1.2`（2026-11-27 UTC，digest `sha256:c4a6b4a72011b6a0ecd5efb44454cd0d192cf3a391713e390cc0c0b450edfc32`）。

设计见 [C3 技术方案](docs/design/technical-proposal-2026-09-07.md) 与 [ADR](docs/adr/)，验收步骤见 [feature_list.json](feature_list.json)。本文与中文合同文档（[SPEC.md](SPEC.md)、[PRODUCT-CONSTRAINTS.md](PRODUCT-CONSTRAINTS.md)、C3、任务记录）不一致时，以中文合同文档为准。

导览见[作品集导览](docs/portfolio/README.zh-CN.md)。

## 用 Docker Compose 安装

安装在控制侧：一台 Linux 主机上运行 PostgreSQL、web 工作台、worker（调查者）和 Observer，各自是同一个产品镜像起的独立容器。工作台只发布在 `127.0.0.1`，PostgreSQL 不发布端口。

需要：装有 Docker Engine 与 Compose v2 插件的 Linux 主机、`bash`、`python3`（只用标准库，给生成的凭据算哈希）、本仓库的 checkout。全程用一个能使用 Docker 的专用**非 root** 用户执行，`install.sh` 拒绝以 root 运行。macOS + colima 只用于开发。

如果镜像只允许 root 登录，先以 root 建这个用户，再从它的登录 shell 继续；它不需要 sudo（要在同一台主机上跑固定版本的 OpenTelemetry Demo 环境，改按[同机环境一节](#同一台主机上的-opentelemetry-demo-环境)做，那一节也会安装 Docker）：

```sh
adduser --disabled-password --gecos "" opspilot
usermod -aG docker opspilot
su - opspilot
```

### 1. 安装

```sh
git clone https://github.com/kevinWangSheng/production-ops-agent.git
cd production-ops-agent
deploy/compose/install.sh install
```

它从 checkout 构建镜像 `opspilot:local`，一次性生成全部口令和令牌，迁移数据库，创建四个运行时数据库 login，启动 web 工作台。密钥放在 `${XDG_CONFIG_HOME:-$HOME/.config}/opspilot`（仓库之外，权限 0600；用 `OPSPILOT_SECRETS_DIR` 可换目录）。下文用 `$SECRETS` 指这个目录，用 `$PORT` 指工作台端口：

```sh
SECRETS="${OPSPILOT_SECRETS_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/opspilot}"
PORT="${OPSPILOT_WEB_HOST_PORT:-18080}"
```

如果安装时用了自定义的 `OPSPILOT_SECRETS_DIR`，在当前 shell 里重新 export 它，或把 `SECRETS` 设为 `install.sh install` 输出的目录（最后几行会写出 `ui_password` 和 Alertmanager 令牌所在位置）。同样，如果安装时用了自定义的 `OPSPILOT_WEB_HOST_PORT`，重新 export 它，或从记住端口的 `$SECRETS/install.env` 读取（安装器也会输出工作台地址）。

重跑 `install` 是安全的，不会重新生成口令；不打印任何密钥。

### 2. 登录工作台

```sh
cat "$SECRETS/ui_password"
```

打开 `http://127.0.0.1:$PORT`，用户名 `operator`，口令即上面的内容。从其他机器访问用 SSH 隧道，本地端口保持一致（允许的 origin 跟随 `OPSPILOT_WEB_HOST_PORT`）：

```sh
ssh -L "$PORT:127.0.0.1:$PORT" <user>@<control-host>
```

### 3. 配置 worker 与 Observer

worker 需要模型 key；Observer 需要自己的只读 Prometheus 账号。两个文件已经以只含注释的占位文件存在。用编辑器写入，不要用 `echo`，免得 key 留在 shell 历史里：

```sh
${EDITOR:-vi} "$SECRETS/worker_env"
${EDITOR:-vi} "$SECRETS/observer_env"
```

写成生效的行（行首不带 `#`）；只有注释的文件会被下一次 `upgrade` 拒绝。

`worker_env`：

```text
DEEPSEEK_API_KEY=<你的 DeepSeek API key>
```

`observer_env`（用户名加口令，或改为一行 `OPSPILOT_OBSERVER_PROMETHEUS_TOKEN=<令牌>`）：

```text
OPSPILOT_OBSERVER_PROMETHEUS_USERNAME=<只读用户>
OPSPILOT_OBSERVER_PROMETHEUS_PASSWORD=<口令>
```

### 4. 启动 worker 与 Observer

```sh
OPSPILOT_START_AGENT=1 \
OPSPILOT_OBSERVER_PROMETHEUS_URL=http://<prometheus-host>:<port> \
  deploy/compose/install.sh upgrade
```

安装器在任何 Docker 调用之前检查：`worker_env` 有非空的 `DEEPSEEK_API_KEY`，URL 是 http(s)；否则拒绝，不做任何改动。升级会停掉全部运行时、迁移、校验数据库 login，然后启动 web、worker 和 Observer。这两个设置记在 `install.env` 里，之后只需 `deploy/compose/install.sh upgrade`。Prometheus URL 必须能从 Observer 容器访问到。

确认三个运行时都是 healthy（每个容器的 healthcheck 读自己在容器端口 9464 上的健康端点 `/readyz`）：

```sh
deploy/compose/install.sh compose ps
deploy/compose/install.sh compose logs worker
```

### 5. 把告警绑定到目标并发送

`$SECRETS/target_identities.json` 初始为 `{}`：这时每条告警都直接交给人，不开 Run。要让匹配的告警开 Run，按目标 id 加一项。默认工具档 `fixture` 下，worker 只认目标 `checkout-prod`，调查的是一份固定样本数据，不是你的真实系统；用其他键时 Run 的工具调用会被拒（`TARGET_NOT_REGISTERED`）。

```json
{
  "checkout-prod": {
    "integration_id": "fixture",
    "cluster_uid": "fixture-cluster",
    "namespace": "otel-demo",
    "workload": "checkout",
    "health_profile_id": "otel-demo-checkout",
    "match": {"version": 1, "labels": {"alertname": "<你的告警名>"}}
  }
}
```

改完后重建 web 容器（普通 `restart` 会沿用旧文件）：

```sh
deploy/compose/install.sh compose up -d --force-recreate web
```

告警发到 `POST http://127.0.0.1:$PORT/intake/alertmanager`，bearer 令牌在 `$SECRETS/alertmanager_token`。同一主机上的 Alertmanager 可以这样配 receiver：

```yaml
receivers:
  - name: opspilot
    webhook_configs:
      # 如果改过 OPSPILOT_WEB_HOST_PORT，把 18080 换成该端口
      - url: http://127.0.0.1:18080/intake/alertmanager
        http_config:
          authorization:
            type: Bearer
            credentials_file: /path/to/alertmanager_token
```

之后事故、Run 和报告都会出现在工作台（[安装后实测记录](docs/evidence/f9-393-installed-investigation/README.md)）。

`otel-demo` 工具档（`OPSPILOT_TOOL_PROFILE=otel-demo`，并在 `worker_env` 写入 `OPSPILOT_OTEL_*` 地址与凭据）读取固定版本的 OpenTelemetry Demo 环境，而不是 fixture。

### 同一台主机上的 OpenTelemetry Demo 环境

要在一台干净的 Ubuntu 24.04 x86_64 主机上让 OpsPilot 对接固定版本的 OpenTelemetry Demo 环境（kind 集群上的 OpenTelemetry Demo、它的 Prometheus、Jaeger 和一个 Alertmanager），用下面的步骤代替第 1–5 步。以 root：

```sh
adduser --disabled-password --gecos "" opspilot
su - opspilot -c 'git clone https://github.com/kevinWangSheng/production-ops-agent.git'
/home/opspilot/production-ops-agent/scripts/kind_lab/install_linux.sh --user opspilot
su - opspilot
```

`install_linux.sh` 安装固定版本的 Docker Engine、kind、kubectl 和 helm，把 `opspilot` 加入 `docker` 组，并以该用户启动环境（约 5 分钟，最后输出健康报告）。然后以 `opspilot`：

```sh
cd production-ops-agent
python3 scripts/kind_lab.py control-secrets
${EDITOR:-vi} ~/.config/opspilot/worker_env      # 加入 DEEPSEEK_API_KEY=<你的 key>
OPSPILOT_START_AGENT=1 deploy/compose/install.sh install
python3 scripts/kind_lab.py control-secrets      # 再跑一次：把集群 CA 交给 worker
python3 scripts/kind_lab.py connect-control --project opspilot
```

`control-secrets` 在首次安装前填好密钥目录：lab 的 Alertmanager 令牌写成 `alertmanager_token`（工作台据此接受 lab 的告警），lab 的 Prometheus 与 Jaeger 地址和只读账号写进 `worker_env` 与 `observer_env`，lab 目标 `m0-otel-20260909` 写进 `target_identities.json`，`install.env` 写入 `otel-demo` 工具档、Observer 的 Prometheus URL 和工作台端口 `18090`（18080 被 lab 前端占用）。已有的值不会被覆盖，也不打印任何密钥；如果 `install.sh install` 已经生成了自己的令牌，它会停下并说明怎样把那个令牌交给 lab。`install.sh install` 之后的第二次 `control-secrets` 是 Kubernetes 工具需要的：安装器创建的 worker 没有挂 lab 的集群 CA，这一次会带着 CA 重建 worker（其他内容不变）。`connect-control` 把三个运行时容器接入 lab 的 `kind` 网络。每次 `install.sh upgrade` 之后，这两条都要按同样顺序再跑一次。之后工作台在 `http://127.0.0.1:18090`，`python3 scripts/kind_lab.py fault inject --experiment-id <id>` 会让 lab 的 checkout 告警在约 5–7 分钟后触发（`fault restore --experiment-id <id>` 撤销）。

这种接法下的 trace 导出：`OPSPILOT_TRACE=lab` 在这里不可用。该模式要求每个数据源地址都是回环地址、`localhost` 或集群内的 `*.svc` 名称，而这里的 worker 是通过 kind 节点容器的地址访问 Prometheus、Jaeger 和集群 API 的，所以它会记录 `trace export disabled at startup: PROMETHEUS_NOT_LAB,JAEGER_NOT_LAB,KUBERNETES_NOT_LAB`，什么也不发送。请改用 `OPSPILOT_TRACE=outbox`（见[安装器设置](#安装器设置)）：它不检查数据源地址，只发送标识、版本、token 数和固定码，不含 `lab` 模式导出的模型输入输出和工具视图。

### 安装器设置

在 `install`、`upgrade`、`uninstall` 或 `compose` 时以环境变量给出。实际使用的值保存在 `<密钥目录>/install.env`，之后的运行沿用，除非重新给出（`OPSPILOT_SECRETS_DIR` 本身记在 `${XDG_STATE_HOME:-~/.local/state}/opspilot/installs/<项目名>`）。

| 名称 | 默认值 | 作用 |
|---|---|---|
| `OPSPILOT_SECRETS_DIR` | 该项目安装时用的目录，否则 `${XDG_CONFIG_HOME:-$HOME/.config}/opspilot` | 密钥与设置，须在仓库之外。项目的数据库卷已存在时换用其他目录会被拒绝。 |
| `OPSPILOT_PROJECT` | `$COMPOSE_PROJECT_NAME`，否则 `opspilot` | Compose 项目名（小写字母、数字、`-`、`_`），一个名称一套安装。 |
| `OPSPILOT_WEB_HOST_PORT` | `18080` | 工作台在 `127.0.0.1` 上的端口，允许的 origin 跟随它。 |
| `OPSPILOT_IMAGE` | `opspilot:local` | 产品镜像。默认值从 checkout 构建；其他值改为 pull，且必须按 digest 固定（`<name>@sha256:<64 位十六进制>`）。 |
| `OPSPILOT_TOOL_PROFILE` | `fixture` | worker 工具档：`fixture`（固定样本数据，目标 `checkout-prod`）或 `otel-demo`（固定版本的 OpenTelemetry Demo lab）。 |
| `OPSPILOT_START_AGENT` | `0` | `1` 时同时启动 worker 与 Observer；`worker_env` 没有 `DEEPSEEK_API_KEY` 或 Prometheus URL 不是 http(s) 时，在任何 Docker 调用之前拒绝。 |
| `OPSPILOT_OBSERVER_PROMETHEUS_URL` | 空 | Observer 的只读 Prometheus 地址；`OPSPILOT_START_AGENT=1` 时必填。 |
| `OPSPILOT_TRACE` | `off` | worker 的 trace 导出：`off`、`lab`（只用于合成 lab）或 `outbox`（把 trace outbox 里的标识、版本、token 数和固定码发到 LangSmith；仅当 `worker_env` 有 `LANGSMITH_API_KEY` 且 `LANGSMITH_PROJECT=opspilot-lab-*`，可选 SaaS `LANGSMITH_ENDPOINT` 与 `LANGSMITH_WORKSPACE_ID`；否则不发送，worker 的 `/metrics` 报原因）。 |

### 升级与卸载

```sh
git pull && deploy/compose/install.sh upgrade        # 从 checkout 重建；密钥与数据不变
deploy/compose/install.sh uninstall                  # 删除容器；保留数据库卷与密钥
deploy/compose/install.sh uninstall --purge-data     # 同时删除数据库；需输入项目名确认
```

升级顺序、镜像固定（`OPSPILOT_IMAGE=<name>@sha256:<digest>`）与目标身份见 [deploy/compose/UPGRADE.md](deploy/compose/UPGRADE.md)。全部设置列在 [deploy/compose/install.sh](deploy/compose/install.sh) 开头。

## 延伸阅读

1. [作品集导览](docs/portfolio/README.zh-CN.md)：架构、威胁模型、运维、上游归属与评测结果。
2. [PRD.md](PRD.md) 与 [feature_list.json](feature_list.json)：用户能力与验收步骤。
3. [SPEC.md](SPEC.md)：范围、技术选型、实施门槛。
4. [PRODUCT-CONSTRAINTS.md](PRODUCT-CONSTRAINTS.md)：产品代码的运行时约束。
5. [范围 ADR](docs/adr/0001-readonly-investigation-boundary.md)：为什么不做生产写入和发布门。
6. [ROADMAP.md](ROADMAP.md)：状态表与工作顺序。
7. [文档导航](docs/README.md) 与 [开发指南](docs/development.md)：权威来源、从源码运行、测试。
8. [M1 端到端演示](docs/demo/m1-end-to-end.md)：在 OpenTelemetry Demo 环境中从告警到调查、恢复与复盘。

## 许可证

OpsPilot 以 [MIT 许可证](LICENSE) 发布。仓库中的第三方材料保留各自的许可证：内置的 DeepSeek tokenizer（MIT，`opspilot/tools/tokenizer/LICENSE`）和 HolmesGPT 文本摘录（Apache-2.0，`third_party/holmesgpt/LICENSE`）；复制了什么、放在哪里见[上游归属](docs/portfolio/upstream-attribution.zh-CN.md)。
