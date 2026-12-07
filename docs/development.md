# 开发工具与检查

当前工具覆盖Python开发检查、环境诊断与有界M0实验入口；原Pro单次实验及后续trace只读核验已有记录，默认现为Flash。Flash 单次已真实运行，但最终 JSON 合同失败、未上传 trace，见 [结果](evidence/m0-01-live/flash-execution.md)。完整链路、M0 与产品验收仍未完成。
项目使用 Python 3.12；系统 Python 可继续保留原版本。当前支持 macOS/Linux 的 `.venv/bin` 布局。

## 首次准备

在项目根目录执行 `make setup`。它运行 `uv sync --locked`，解释器优先使用显式的 `UV_PYTHON`（CI 固定版本），未设置时使用 Python 3.12，可能下载 Python 和依赖到 uv 缓存，并创建或同步项目 `.venv`；不修改系统 Python 或 shell 配置。
已有 `.venv` 会按锁精确同步，不要将其他项目或有独有包的环境放在这里。setup 显式将 `UV_PROJECT_ENVIRONMENT` 固定为当前项目 `.venv`，避免继承其他工作区的目标路径。

`uv.lock` 是实际解析生成的版本清单。锁文件缺失或过期时 setup 失败；有意修改依赖后，显式运行 `uv lock --python 3.12`，审查锁文件差异，再运行 setup。普通检查不会更新锁文件。

## 日常命令

- `make doctor`：只读检查根目录、项目声明、锁文件存在、uv、项目 Python 和工具版本。无需 `.venv` 即可启动诊断。
- `make check`：诊断、离线锁检查、Ruff lint、Ruff 格式检查、pytest；任何一步失败即返回非零。不自动修复代码或安装依赖。
- `make mutation`：对 `tests/mutation/mutations.py` 的固定不变量变异清单（只读、范围、Secret、PromQL 越窗、凭据脱敏、人工控制、恢复权威、运行时角色），在检出副本上逐条变异并跑选定测试（默认 `tests/safety`），每条应被至少一个用例抓到；`M1_DURABLE_POSTGRES=1` 时 PG 条目各用一个新建并迁移的库。维护工具，不是 CI 必需检查；删测试前后各跑一次。
- `make test`：诊断、离线锁检查、pytest。
- `.venv/bin/python -m pytest tests/safety/test_safety_tool_gateway.py`：定向测试，使用 pytest 原生参数。
- `make red-proof`：把本分支已提交的新增/改动测试放到与 `origin/main` 的 merge-base 代码上重放，至少一个失败才算有红证明；只收集失败（新模块 ImportError）标为弱红证明；只改了 `tests/` 下支持模块时报「需人工确认」。本地退出码 0 有红证明或不适用、1 无红证明或需人工确认、2 内部错误；CI 的 `red-proof` 工作流用 `--report-only`（2026-10-12 决定保持只报告，#100），退出码恒 0、只报告，只钉住已有行为的 PR 加 label `no-red-proof`。集成测试需按下文自行准备数据库并设置 opt-in 变量，否则记为跳过。
- `python3 scripts/doctor.py --lab`：额外检查 Docker/Compose、daemon、kubectl 和 Helm；不会启动、安装或连接 Kubernetes 集群。

基础诊断失败返回 1；基础可用而请求的实验设施缺失返回 2；所请求的诊断均满足前提返回 0。
锁文件存在、锁与声明一致、虚拟环境已同步是不同结论。doctor 不证明完整依赖匹配锁文件；setup 成功负责该次同步，后续人工改变环境须重新同步。
pytest 没有收集到测试返回 5，不算通过；make 可能将子命令错误映射为自己的非零退出码，原始错误仍在输出中。

## 数据库迁移（Alembic）

2026-10-05 起 schema 由 Alembic 版本化（[ADR-0007](adr/0007-data-access-raw-sql-with-standard-tools.md)，[任务记录](tasks/2026-10-05-m1-prep-schema-migrations.md)）。迁移文件在 `opspilot/migrations/versions/`，内容全部是 `op.execute` 的 SQL，不用 ORM。基线 `0001_baseline` 是 commit 3d6c94f 四个 `install()` DDL 的逐字搬入，没有 downgrade（没有更早的 schema 可回退，而删表会毁掉业务记录恢复权威）；**之后的每一条迁移都必须带能撤销 `upgrade()` 的 `downgrade()`**，`tests/test_schema_baseline.py` 会拒绝 `pass`/`raise` 的 downgrade。

- `OPSPILOT_DSN=<owner 连接> make migrate`（可加 `MIGRATE_FLAGS=--accept-column-order`，见下）：在启动 web/worker **之前**，用拥有 DDL 权限的连接执行。空库直接升到 head；已有版本表的库增量升级；由旧版 `install()` 建成、没有版本表的库先接管：比对该库与同服务器上一个新建空库升到 head 后的 `pg_dump --schema-only`（只含 `opspilot_*` 对象，去掉注释与会话设置），逐字一致才 `alembic stamp`，否则退出 1 并打印 diff、不改任何东西。接管需要与服务端同大版本的 `pg_dump`（不在 PATH 时设 `OPSPILOT_PG_DUMP`）和该角色的 CREATEDB 权限。
- `OPSPILOT_DSN=<owner 连接> python -m opspilot.schema downgrade --to <revision>`（#429）：回滚用，全部运行时停止时执行；`--to` 只收本版本里存在的完整 revision id 且必须低于当前版本（前缀、`base`、`head` 一律拒绝），先打印 `schema current:` / `schema target:`，成功打印 `schema downgraded:`；某条迁移因会丢新数据拒绝时退出 1，打印 `schema now at <停下的 revision>`。安装栈的回滚步骤见 `deploy/compose/UPGRADE.md`「Rolling back」。
- 接管被拒时（退出 1，stdout 末尾是 `--- fresh head` / `+++ existing database` 的 unified diff）：拒绝是默认且唯一的自动行为，工具不会 stamp、不会改表。操作者按 diff 分类处理：① 旧库缺表/缺列/缺索引（diff 只有 `-` 行）——说明旧版 `install()` 从未在该库跑到当前版本，先用**旧版代码**（基线所对应的 commit 3d6c94f 之前的 web/worker，或直接 `psql -f tests/integration/legacy_schema_2026-10-05.sql`，内容与旧版 `install()` 逐字相同、全部 `IF NOT EXISTS`）把库补到旧版头，再重跑 `make migrate`；② 列顺序不同、类型/默认值/约束相同（同一列一行 `-` 一行 `+`，出现在不同位置；拒绝信息会提示 `--accept-column-order`）——这是经历过历史 `ADD COLUMN` 的库的正常形态（已知两例：`opspilot_incidents.lifecycle`、`opspilot_steps.sequence`，见任务记录），用户 2026-10-05 决定（方案 C）：重跑 `make migrate MIGRATE_FLAGS=--accept-column-order`，它只把每个 `CREATE TABLE` 块内的列行排序后再比对，类型、默认值、NOT NULL、约束、索引、identity、序列仍逐字比对，只有列顺序之差时 stamp 并打印/记录被接受的 diff；把这段 diff 原样写进任务记录或 PR。产品 SQL 不依赖列顺序由 `tests/test_sql_column_order_independence.py` 静态把守（INSERT 必列列名、行按名读取）；③ 多出的列/表/索引或默认值不同——该库被手工改过或不是本产品的库，不要 stamp，查清来源。任何手工 `alembic stamp` 都是绕过比对，须写进任务记录并附 diff。
- 部署顺序（用户决定 2026-10-08，[C3 §11](design/technical-proposal-2026-09-07.md) 部署与 schema 迁移，#162）：**先停全部运行时（web、worker、Observer），再 `make migrate`，迁移后再启动**；不支持滚动升级，启动时 `verify_head` 校验 schema 在 head。已在运行的旧进程不会重新校验，迁移期间或之后不得让旧版本继续运行。`0006` 这类规则变更迁移会结束仍 `authorized` 的观察会话（见下 0006 条），结束后需由人重新 `register_remediation`；这一决定只是部署顺序，没有加持久的授权围栏。
- 部署步骤：`make migrate` 之后，web 与 worker 各用一个登录角色连接（`OPSPILOT_WEB_DSN`、`OPSPILOT_WORKER_DSN`，缺失即退出，不回退 `OPSPILOT_DSN`），登录角色由部署方建并加入 0011 的组角色：`CREATE ROLE <login> LOGIN IN ROLE opspilot_web`（或 `opspilot_worker`），凭据不入库；`OPSPILOT_DSN` 只给迁移与部署工具。任何**非 owner** 的运行时角色（如 M1-02 的 Observer）除业务表权限外还要 `GRANT SELECT ON alembic_version TO <运行时角色>`；否则 `install()` 抛 `PersistenceError("SCHEMA_VERSION_UNREADABLE")`（cause 里带这条 GRANT），不是 `SCHEMA_NOT_MIGRATED`，也不是一般的 `STORAGE_UNAVAILABLE`。
- `OPSPILOT_DSN=... .venv/bin/python -m opspilot.schema check`：只读校验当前版本是否为 head，退出 0/1。
- 运行时 `DurableStore.install()` 及三个 web 模块的 `install()` 签名不变，但只做上面这项校验，不是 head 就抛 `PersistenceError("SCHEMA_NOT_MIGRATED")` 拒绝启动；因此 M1-02 的受限 Observer 角色不需要 DDL 权限。调用 `install()` 的脚本（`scripts/m1_live_runner.py` 等）同样要先 `make migrate`。
- `0002_state_checks` 给 `opspilot_runs.state`、`opspilot_incidents.lifecycle` 加 CHECK，取值等于 `opspilot/domain` 的 `RunExecution`、`IncidentLifecycle`（`tests/test_schema_state_checks.py` 比对）。升级前先数已有非法值，有则抛 `IllegalStateValues`（表/列/值/行数）、退出 1、不改数据，库停在上一版本；修好数据后重跑 `make migrate`。旧库接管现在是：与新建库升到 `0001_baseline` 的 dump 比对 → stamp 0001 → 升到 head，输出 `schema stamped: <head>`。其余枚举型列为何未加约束见任务记录 PR-c 段。
- `0003_observation_store`（M1-02 第 2 步，#84）：建 `opspilot_health_profiles`（按 `health_profile_revision` 去重保存 profile 的规范化 JSON 文本与 sha256，CHECK revision = `<profile_id>@<sha256 前 12 位>`；授权会话时传入内容并校验）、`opspilot_observation_sessions`（观察会话，含授权时固定的期限/次数/间隔/持续窗口、已采纳水位和唯一的活动采样任务）、`opspilot_observation_samples`（每次提交的采样与判定依据）、`opspilot_observation_signal_readings`（逐信号读数），给 `opspilot_incidents` 加 `observation_generation` 列；状态列 CHECK 等于 `ObservationPurpose`/`ObservationSessionState`/`SampleOutcome`/`SampleReason`/`IncidentLifecycle`（`tests/test_schema_observation_store.py` 比对）。同一迁移建 `NOLOGIN` 角色 `opspilot_observer`（集群级，已存在则跳过）并只授予采样所需的最小权限：`alembic_version`、目标/挂起表只读；`opspilot_incidents` 只读身份与生命周期列、只能更新 `lifecycle`；会话表只能更新水位、任务槽与状态列；采样表与读数表只能插入。触发器 `opspilot_incidents_observer_lifecycle_guard` 再把 Observer 角色（`pg_has_role` 成员，含嵌套；superuser 与表 owner 除外）对 `lifecycle` 的改动限制在 `observing_recovery → resolved | open` 两条边，其他角色不受影响。约束触发器 `opspilot_incidents_observer_lifecycle_evidence`（DEFERRABLE INITIALLY DEFERRED）在提交时要求该改动在同一事务内有 `opspilot_observation_endings`（append-only，Observer 只能插入）里本事故会话的结束记录且 transition 与边一致，`resolved` 还须指向同事务写入的确认采样行。两个触发器的边界：它们只防 Observer 代码或 SQL 的错误（裸 `UPDATE`、复用旧行、写错边），不防被攻陷的 Observer 凭据——Observer 凭据本身就是观察判定的权威，可以伪造自己的采样行与结束记录；要防这一层须把写 `resolved` 拆到独立角色，不在本切片。另：暂停生效期间授权的会话，恢复后首次被领取或提交即以 `scope_suspended` 结束，需第 3 步重新授权。读数表的 `raw bytea`（≤128 KiB，须带 `raw_sha256`）保存原始返回供重放核对哈希。Observer 进程的登录角色在仓库外建（`CREATE ROLE <login> LOGIN IN ROLE opspilot_observer`，凭据不入库；建议不给它数据库级 TEMP 权限——`REVOKE TEMP ON DATABASE <db> FROM <login>`——迁移不改 PUBLIC 的 TEMP 默认，以免影响其他角色）。领取采样任务在事故行锁下重读控制范围，与暂停路径串行。downgrade 删触发器、三张表与列、`DROP OWNED BY` 收回本库授权，只有集群里再无数据库引用该角色时才 `DROP ROLE`。
- `0004_target_identity`（M1-02 第 3 步，#85，用户决定 2026-10-07）：给 `opspilot_targets` 补 `integration_id`、`cluster_uid`、`namespace` 三列（**可空**，有值须非空 CHECK），与已有 `resource_uid` 共同构成不可变目标身份；`revision` 不属于身份，只在授权观察时快照到会话行。事故接收保持 M1-01 合同：仍只按 `resource_uid` 自动登记目标（`DurableStore.register_target(resource_uid)` 不变），迁移不需要任何输入，已有行三列留空。完整身份只在「登记处置 / 授权观察」时要求：`ObservationStore.register_remediation` 在同一事务里从工作台传入的配置身份（`OPSPILOT_TARGET_IDENTITIES` JSON 文件，格式 `{"<target_id>": {"integration_id": "...", "cluster_uid": "...", "namespace": "...", "workload": "<Deployment/服务名>", "health_profile_id": "<profile_id>"}}`，五个字段都必填且为非空字符串，由 `opspilot.schema.load_target_identities` 严格校验——缺字段、空值、未知键、`resource_uid` 与键不符都在加载时拒绝并报出条目的 target_id（一个之后永远登记不了的条目不该等到登记时才失败）；`health_profile_id` 声明该目标适用的 HealthProfile，与工作台加载的 profile 的 `profile_id` 不同或缺失 → `HEALTH_PROFILE_TARGET_MISMATCH`；`workload` 随身份一起写入登记行，授权时存储层在事故行锁下把 profile 的 `subject.kubernetes_namespace` / `subject.service` 与登记行的 `namespace` / `workload` 比对，不等 → `HEALTH_PROFILE_TARGET_MISMATCH`，同样不写任何东西）首次补齐该行，之后不可改——登记行已完整而文件给的不同 → `TARGET_MISMATCH`；行仍为空且没有配置身份（文件未设或未列该 id）→ `TARGET_IDENTITY_MISSING`，两者都不写任何东西。downgrade 只删三列。本机 55431 lab 库合并后升级不再需要身份文件：`OPSPILOT_DSN="host=127.0.0.1 port=55431 dbname=m0_budget user=m0_lab" OPSPILOT_PG_DUMP=/opt/homebrew/opt/postgresql@17/bin/pg_dump make migrate`。
- `0005_incident_mode`（M1-02 第 3b 步，#121）：给 `opspilot_incidents` 加 `mode text NOT NULL DEFAULT 'automatic'`，CHECK 取值等于领域 `ObservationMode`（`automatic`/`human_owned`，`tests/test_schema_incident_mode.py` 比对）；已有行为 `automatic`，downgrade 删列。工作台动作 `takeover` 在同一事务递增代际、把 `mode` 置为 `human_owned`、撤销观察授权、把当前 Run 交给人（`waiting_human`）；之后 worker `claim` 为 `CONTROL_DENIED`，`new_run` 与自动续开被拒，带内容的追问/纠正只记录为输入（不建/不领 Run），`resume` 只解除事故级暂停（mode 不变、Run 仍停在 `waiting_human`、不恢复自动调查；全局/目标挂起优先，挂起期间 resume 后镜像仍 `paused`），再次 `takeover` 撤销 human_owned 下单独登记的新观察，`register_remediation` 仍可单独授权观察（C3 §10）。领域模型没有回到 `automatic` 的边，产品也不提供（#124）。`downgrade` 在存在 `human_owned` 事故时拒绝（`HumanOwnershipWouldBeLost`，报出数量、不改数据）：删列再升级会把人工接管变回 automatic。
- `0006_healthy_streak_window_end`（#157，用户决定 2026-10-08，方案 B）：纯数据迁移——持续健康窗改为从首个健康采样的窗口末尾起算后，按 C3 §10「规则变化后，如仍获授权则创建新版本观察会话，否则保持停止」，把仍 `authorized` 的观察会话经 `revocation.end_session` 以 `authority_revoked` 结束（状态 `revoked`、任务槽清空、水位保留、写一条结束记录，事故生命周期保持 `observing_recovery`，与暂停同形），由人重新 `register_remediation` 开新会话按新规则累计；迁移不能代人授权。锁顺序与粒度同产品路径（事故行 `FOR UPDATE` → 该事故的会话行 `FOR UPDATE`），与 Observer 的提交和人工控制串行、不与 `claim_due_samples`（`SKIP LOCKED`、只持表级 ROW SHARE）形成死锁；表级 ACCESS EXCLUSIVE 锁会与其 JOIN 顺序互等，不用。已结束会话不动（离线重放按新规则对旧会话报 `WATERMARK_MISMATCH`，实验阶段无生产数据，旧证据已标注被替代）。`downgrade` 是同一动作的反方向：回到旧规则同样是规则变化，仍 `authorized` 的会话同样结束；不改写任何水位。
- `0007_ending_job_identity`（#164，用户决定 2026-10-08）：给 `opspilot_observation_endings` 加可空 `job_id`、`job_sequence`（CHECK 同空同非空）并授权 Observer 写这两列。会话结束时 `end_session` 清空任务槽，已领取但未出样本的任务身份随之消失；现在结束记录保存被关闭的任务身份，验收投影的 `sample_jobs` 据此区分「未安排后续任务」与「旧任务仍在」。此前的结束记录这两列为空（槽已不存在）。0006 升级时先锁定所有候选事故行、再幂等装上这两列（与 0007 共用同一 DDL，避免表锁与事故锁反序死锁）、再结束仍授权的会话，所以 0005→head 直升也会记下在途任务身份；0006 降级先以 `record_job=False` 结束会话再删列。downgrade 只删两列。
- `0008_postmortem_knowledge`（M1-03 第 1 步，F13，合同 D1–D16 见 [M1-03 任务记录](tasks/2026-10-05-m1-03-postmortem.md)）：建复盘与知识十张表和视图 `opspilot_knowledge_revision_states`，存储接口是 `opspilot.knowledge.KnowledgeStore`。复盘按事故一行（自己的 `generation`，与事故控制代际无关），每次生成一个不可变版本：规范 JSON 原文与库层校验的 sha256、生成水位（控制/观察代际、已结束的观察会话与其结束记录、Run 数与最后 Run、输入水位、证据快照哈希）、逐条结论（`certainty`、引用是否校验通过、证据引用：每项含 `evidence_id`、`scope`、时间窗与 `citable_as_fact`，模型段落至少一项，`supported` 至少一项可作事实引用）、生成时写入的争议、提议的知识条目。只有 worker 主体能生成和标记陈旧，只有 Basic Auth 主体能批准、驳回、退回、替换（批准一个提议指向已有条目的版本）、撤销；引用全部通过的版本在生成事务内自动进入 `under_review`，引用失败的停在 `draft`、永远不能审核。版本状态 `draft → under_review → approved | rejected | returned`，`draft/under_review → stale`（带原因），后四个是终态；同一复盘同时最多一个 `under_review`；有争议不能批准、争议不可删除；生成和批准时事故的控制/观察代际、Run 数、最后 Run（须是事故当前 Run）、输入水位或证据快照（`evidence_snapshot_sha256(incident_id)`：该事故各 Run 已提交证据的 `[evidence_id, raw_sha256, view_sha256, adopted]` 按 id 排序后的规范 JSON 哈希）已不等于版本水位 → `WATERMARK_MOVED`。批准把提议写成知识 revision（每条目单调整数、内容哈希固定；条目已有 active revision 时新 revision supersede 它），撤销写墓碑与理由，revision 行本身从不更新；知识读取 `active_revision` 只返回 active，带来源、审核状态与 `freshness`（批准、生成、观察结束时间与证据快照），`knowledge_history` 是审核用的完整历史。每次变更一个事务：锁对象行 → 同一幂等键同一请求重放原结果、不同请求 `IDEMPOTENCY_CONFLICT` → 校验预期代际 → 写审计行（actor_id、认证主体类型、动作、理由、预期与结果代际）与状态变化 → 最后写请求行；约束或触发器拒绝报 `INTEGRITY_REFUSED`（不是 `STORAGE_UNAVAILABLE`）。库层（触发器，对 owner 也生效）：全部 F13 表按语句拒绝 DELETE/TRUNCATE（空表也拒绝），除对象行代际与版本状态外拒绝 UPDATE，每个状态变化、版本、revision、争议、墓碑都须有同事务的审计行，审计行的动作与主体类型绑定；与 0003 的 Observer 触发器一样只防代码和 SQL 错误，不防被攻陷的 owner 凭据。角色（D8 修订）：web 与 worker 共用 owner 角色，迁移不建角色、不授权（0011 起改为各自的运行角色，见下）；Observer 对这些表没有任何权限；web/worker 分工由 `tests/test_knowledge_store_callers.py` 在代码层把守（审核原语只在 `opspilot/web/` 调用，web 不调生成与标记陈旧）。downgrade 删除十张表、视图与函数（删掉全部复盘与知识，只在确认不需要这些记录时执行）；有 0008 时降级到 0005 以前会先在 `DROP TABLE opspilot_postmortems` 处等事故表锁。部署顺序不变：停 web、worker、Observer → `make migrate` → 启动。
- `0009_postmortem_generation`（M1-03 第 2 步，F13，合同 r3）：建 worker 调度表 `opspilot_postmortem_generation_jobs`（每事故一行：专用生成租约 owner/epoch/到期，D17；退回写入的待重新生成版本，D19；同一水位的连续失败数、下次尝试时间与最后错误码，D22）和 `opspilot_postmortem_generation_attempts`（每次生成尝试：状态 `running|succeeded|failed|superseded|abandoned`、错误码、读取时的水位、D20 版本串、模型输入字节与哈希、独立预算 `model_requests ≤ max_model_requests`（D23，每次调用前预留）、token 用量、结果版本）。两表是可原地更新的调度状态，不在 0008 的只追加守卫内；Observer 无任何权限。行为：worker 进程另起一个线程（`OPSPILOT_POSTMORTEM_POLL_SECONDS` 默认 30、`OPSPILOT_POSTMORTEM_BATCH` 默认 5），每轮先做陈旧补偿扫描，再按观察结束时间从旧到新取候选（D27），一次只生成一个；候选＝当前观察会话已结束且无授权会话、无审核中版本、当前水位下没有非陈旧、非引用失败、非已退回的版本（每水位最多一个可审核版本，D29），或有待重新生成的退回版本（D19）；一次生成尝试最多两次模型请求（一次修正）。结构仍无效记 `OUTPUT_INVALID`、供应商失败记 `MODEL_UNAVAILABLE/MODEL_REJECTED`，不建版本；引用仍失败写 draft（不进审核），也算一次失败尝试（D31）；三者合计同一水位（或同一退回版本）最多 3 次，60 s 起指数退避，失败落库与 `next_attempt_at` 在同一事务里设置，用尽时清空 `next_attempt_at` 并停止，水位变化或新的退回重新计数（R7）；超输入上限记 `INPUT_TOO_LARGE`，直接用尽。人写自由文本（人工动作、退回理由）以及修正调用回传的第一次输出与修正提示，先经 `redact_credentials` 与本模块的凭据形状脱敏并限长，再进入模型输入与 trace（D21/D22）。改变水位的事务（`append_input`、`control` 全部动作、`new_run`、证据 `commit`、观察授权含 `register_remediation`）在提交前调用 `opspilot.knowledge.store.mark_stale_in` 同步标 stale，审计主体 `worker`、actor `system:<来源>`；锁顺序统一为事故行在前、复盘行在后。downgrade 删两表（丢失调度与尝试记录，版本不受影响）。
- `0010_alert_intake`（M1-04 第 2 步，#167，合同 r1–r3 见 [M1-04 任务记录](tasks/2026-10-10-m1-04-alert-intake.md)）：建 `opspilot_alert_identities`（每个告警身份 `fingerprint:startsAt` 一行，主键为投递键、`(fingerprint, starts_at)` 唯一，与它开的事故同事务写入；记录绑定的 `resource_uid` 与受影响服务 namespace/workload，或交接原因 `TARGET_UNRESOLVED`/`TARGET_AMBIGUOUS`，二者恰有其一）与 `opspilot_alert_deliveries`（每次被接受的投递一行，含重放与 resolved，不含 invalid：脱敏后限 16 KiB 的告警 JSON 与 `truncated`、原始告警规范 JSON 的 sha256、annotation 的 sha256 与该身份的 annotation 版本号、actor、数据库接收时间）。仅交接事故复用 `opspilot_incidents` 已可空的 `current_run_id`/`target_id`：`waiting_human`、无 Run，worker 的领取列表按 Run 连接，不会领取。Observer 对两表无权限。downgrade 在存在仅交接事故时拒绝（旧 schema 无法表示无 Run 的事故），否则删两表。
- F13 接口冻结（M1-03 第 2 步 D26，合同 r3）：草稿生成、工作台审核、验收投影三步之间只经 `opspilot/knowledge/contract.py` 交换数据，改其中名称、字段或枚举值属合同变更，须先回报。内容：生成记录的版本串（prompt、输出 schema、内容 schema、输入策略、模型 profile，D20）；枚举（版本状态、陈旧原因、certainty、争议状态、事故级生成状态 `not_generated|generating|generation_failed|citations_failed|under_review|approved|rejected|returned|stale`、生成尝试状态与错误码、五个页面审核动作、事件种类与载荷键 R6、存储错误码到页面错误类 R3）；模型输出字段 R1；版本 `content` 的文档结构 `PostmortemDocument`；快照 `PostmortemSnapshot`（`postmortem_for_incident`/`postmortem` 的返回，形状不变）与事故级视图 `IncidentPostmortemView`（`KnowledgeStore.incident_postmortem`，含生成状态、调度与最近生成尝试）；审核命令 `ReviewCommand`（`problems()` 给出缺失或不允许的字段，actor 不在命令里，由 web 层按 Basic Auth 主体构造）。
- `0011_runtime_roles`（#169，合同 r1 / 接口 r2 见任务记录）：web 与 worker 不再用迁移 owner 连接。建两个 `NOLOGIN` 组角色 `opspilot_web`、`opspilot_worker`（集群级；已存在则只在它是纯组角色——无 LOGIN、SUPERUSER、CREATEROLE、CREATEDB、REPLICATION、BYPASSRLS——时原样复用，否则迁移报错列出属性并回滚，从不修改该角色），只授 schema `public` 的 `USAGE`、`alembic_version` 只读，以及按各进程实际 SQL 推出的逐表权限：读的表整表 `SELECT`，写只给语句里出现的列（列级 `INSERT`/`UPDATE`），`DELETE` 只有 web 对 `opspilot_web_ledger`。声明在 `opspilot/persistence/grants.py` 的 `RUNTIME_GRANTS`（每个组角色对 `public` 中每张 `opspilot_*` 表/视图与 `alembic_version` 都有一条，空集即显式「无」），迁移写入同一矩阵的冻结副本；`tests/safety/test_safety_runtime_roles_postgres.py` 在 head 上比对库内 `relacl`/`attacl` 与声明，**新迁移加表或改写入列时必须同时改 `RUNTIME_GRANTS` 并在迁移里授权**，否则该测试失败（不用 `ALTER DEFAULT PRIVILEGES`，新表默认对两个角色关闭）。要点：worker 不能写知识条目/revision/墓碑，web 不能写复盘草稿内容（版本、结论、提议、争议）与生成尝试，对生成任务只能写退回所需的非租约列，对 Run 不能改 `epoch`（不能自行签发租约）；0011 时两者都没有挂起表的写权限；0017 后为操作员入口给 web 角色授予暂停写权限，worker 仍无此权限。授权分不开的两处由 0011 的角色守卫触发器把守（写法同 0003：`pg_has_role` 成员、superuser 与表 owner 除外、固定 `search_path`、无 `SECURITY DEFINER`，拒绝一律 SQLSTATE 42501，存储层报 `INTEGRITY_REFUSED`）：`opspilot_worker` 成员只能插入 `principal_kind='worker'` 的审计行与 generate/submit/mark_stale 的请求行，只能把版本改为 `under_review`/`stale`——审核动作在 0008 下都要求同事务有 basic_auth 审计行，所以 worker 调用任一审核原语都失败且不留行；`opspilot_web` 成员只能把 Run 的 `owner`/`lease_until` 置 NULL，不能写成非 NULL。被触发器而非授权把守的表列在 `grants.py` 的 `TRIGGER_GUARDED`。两条仅为行锁的列权限：`SELECT … FOR SHARE` 要求该表至少一列的 `UPDATE`，写路径会锁挂起行，所以两者有 `opspilot_scope_controls(scope_id)`（CHECK 恒为 1）与 `opspilot_target_suspensions(updated_at)` 的 `UPDATE`，都不承载挂起状态。identity 列（`delivery_id`、`audit_id`）插入不需要序列权限。没有 `SECURITY DEFINER`；0003/0008 的守卫触发器以调用角色身份执行，读到的表都在其 `SELECT` 范围内。组角色自身没有 schema `CREATE`、数据库 `TEMP`、`TRUNCATE`/`REFERENCES`/`TRIGGER`，不拥有任何对象；PUBLIC 默认的 `TEMP` 由部署决定是否收回。这是调查侧的增量隔离，不是 C3 §3 的 Controller/Worker/Gateway 全隔离（#197）。登录角色在仓库外建（lab：`python -m scripts.m0.postgres_lab runtime-roles`），web 读 `OPSPILOT_WEB_DSN`、worker 读 `OPSPILOT_WORKER_DSN`。downgrade 删守卫触发器，逐条 `REVOKE` 本迁移授予的权限（不用 `DROP OWNED BY`：0011 之前已存在的同名角色保留它拥有的对象与其他授权）；某组角色在集群里再无任何引用（不拥有对象、无其他授权、无其他库引用）时删除它，此时若仍有登录角色是其成员则拒绝降级（先删或迁走登录角色）。已有库升级仍按 C3 §11：停 web、worker、Observer → `make migrate` → 建登录角色 → 用新变量启动。
- `0012_generation_call_diagnostics`（#202，M1-03 合同 r10 D53–D56 见 [M1-03 任务记录](tasks/2026-10-05-m1-03-postmortem.md)）：给 `opspilot_postmortem_generation_attempts` 加 `model_calls jsonb NOT NULL DEFAULT '[]'`（CHECK 为 JSON 数组），worker 在关闭尝试的同一事务写入，每次模型请求一项、按请求顺序：`seq`、`purpose`（`generate|repair`）、供应商 `finish_reason`、`prompt_tokens`、`completion_tokens`、`reasoning_tokens`（`usage.completion_tokens_details.reasoning_tokens`）、`visible_completion_tokens`（两者都是整数时才算）、`outcome`（`accepted|repair_requested|rejected|provider_error`）、`problems`（`opspilot.knowledge.generation.PROBLEM_CODES` 固定词表，去掉下标与模型自取的名字）；缺失一律 null、不推断，不存正文、reasoning 或提示词。已有行与仍在运行、被回收的尝试为 `[]`，页面与验收投影显示「unknown」，不回填。授权：worker 增加该列 `UPDATE`（`RUNTIME_GRANTS` 同步），web 只经已有的整表 `SELECT` 读。downgrade 收回该列授权并删列（丢失逐请求诊断，尝试与版本不受影响）。部署顺序同上。
- `0013_self_heal_authorization`（#184 第 1 步，合同 r3 见 [#184 任务记录](tasks/2026-10-12-184-self-healing-recovery.md)）：给 `opspilot_observation_sessions` 加 `authorization_source text`，CHECK 按 `purpose` 约束——`incident_recovery` 必须为 `post_remediation`（人工登记）或 `automatic`（发布合格结论后的自动观察，不作自愈因果断言）且非空，`release_observation` 必须为 NULL；已有 incident recovery 行回填 `post_remediation`（此前只有人工登记能授权），不改其他证据。列默认值同为 `post_remediation`（旧读法，供本迁移之前的写入方仍写出合法行）；产品授权原语 `authorize_session_in` 总是显式写来源，release 会话必须显式写 NULL（否则默认值触发 CHECK）。新表 `opspilot_self_heal_authorizations`：主键 `(incident_id, control_generation)` 即幂等键，触发须当前 Run 在当前代际 `completed`（r5），`state` ∈ `authorized`（带所建 `session_id`，审计 `opspilot_controls.action='auto_authorize_observation'`、actor `system`、代际不变）/`skipped`（失效或不适用，终态，`reason` 记原因）/`retrying`（运行性失败，`attempts` 与 `next_attempt_at`）/`handed_off`（重试耗尽，事故保持 `open`），CHECK 约束 session、reason、next_attempt_at 与状态一致。授权：web（自动观察循环所在进程）可插入新列、读写新表（列级 `INSERT`/`UPDATE`，`RUNTIME_GRANTS` 同步）；worker 对新表为空集、对会话表仍只读；Observer 沿用 0003 的会话整表 `SELECT`，对新表无权限。downgrade 收回授权、删表删列（丢失会话来源与自愈决定，会话、采样与结束记录不受影响）。部署顺序同上。
- `0014_release_observations`（F11 PR-1，合同 r2）：建独立发布主体与逐次投递审计表，冻结目标、前后摘要和 profile policy；来源身份唯一，初始化仅 pending 或已到期的 unknown/late_delivery，由 DB 守卫校验。web 仅 SELECT 与列级 INSERT，worker/Observer 无权限，审计不可改删；两表非空时拒绝 downgrade，空表降级只撤本迁移对象与授权。
- `0015_release_observation_sessions`（F11 PR-2a）：双主体会话与证据、发布校准快照、控制审计和原子采纳守卫；补齐旧 incident 主体字段，保留恢复行为。新增权限同步 `RUNTIME_GRANTS` 与 Observer 声明；空校准清单拒绝授权。有发布会话、审计或已推进发布时拒绝降级。部署仍先停运行时，再迁移、校验 head、启动。
- `0016_release_deadline_evidence`（#225）：收紧发布截止迁移的同事务结束证据校验，downgrade 恢复 0015 的冻结函数。
- `0017_web_suspension_grants`（F7 操作员暂停入口，U5-a）：仅向 `opspilot_web` 增授全局暂停标志与代际的列级 UPDATE、目标暂停标志与代际的列级 INSERT/UPDATE，以及暂停审计的 actor/generation/suspended/target_id 列级 INSERT；复用 0011 已有的目标键 INSERT 与更新时间 UPDATE，不授审计 SELECT，不改 worker 权限。`RUNTIME_GRANTS` 同步；downgrade 只撤本迁移新增授权，不改暂停状态或审计数据。工作台 `/controls` 展示注册表全部目标，`/controls/suspension` 使用 Basic Auth、Origin、预期代际与独立账本幂等键；解除不自动恢复。部署仍先停运行时，再迁移、校验 head、启动。
- `0018_alert_correlation`（F2 PR-C，告警关联 U1-A，合同见 [F2 PR-C 决定表](tasks/2026-10-21-f2-c-contract.md)）：`opspilot_alert_deliveries.outcome` 的 CHECK 在 0010 的 6 个值之外增加 `attached`（同 fingerprint、同目标的新 `startsAt` 附加到未关闭事故，#343 起首个告警也附加到同目标由发布开出、未被其他 fingerprint 认领的未关闭事故：只写投递行和一条 `kind='event'` 输入，不写 identity、不开 Run；该 episode 的重复 firing 仍记 `attached`，resolved 记 `resolved_attached`）；`opspilot_incidents` 加可空列 `related_incident_id`（引用事故，CHECK 不等于自身），在候选事故全部 closed 时指向最新的那个，旧事故不重开。授权：只向 `opspilot_web` 授该列 INSERT，任何角色都没有 UPDATE，worker 与 Observer 不变，`RUNTIME_GRANTS` 同步。有 `attached` 投递或非空 `related_incident_id` 时 downgrade 拒绝（会丢关联），否则撤授权、删列并恢复 0010 的 CHECK。部署顺序：先迁移再发 web，worker 无需同步升级。
- `0019_incident_priority`（F2 PR-B1，U-B1-1）：`opspilot_incidents.priority smallint NOT NULL DEFAULT 2`，CHECK 取值 0/1/2（0 critical、1 warning、2 其他）；只向 `opspilot_web` 增授该列的 INSERT/UPDATE，worker 已有该表 SELECT、不加权限。不回填，已有事故取 2，领取顺序退化为原来的 deadline 序。downgrade 撤授权并删列。`down_revision` 接 0018。部署先迁移，再同时升级 web 与 worker。
- `0023_retention_raw_cleanup`（#244 PR-1，合同 r2 见 [任务记录](tasks/2026-10-27-244-retention-cleanup.md)）：`opspilot_incidents.closed_at` 由触发器在生命周期变为 `closed` 时写数据库时钟、离开 `closed`（reopen）时清空，保持 `closed` 时不变；迁移前已关闭的事故为 NULL，清理永不处理。五类原始载荷（`evidence.raw`、Observer 读数 `raw`、发布 `query_results.raw` 与 `comparison_queries.raw`、`alert_deliveries.alert_json`）改为可空，各表加 `payload_state`（`present|absent|cleaned`，CHECK 有载荷当且仅当 `present`）；回填 Observer 无 raw 的旧读数为 `absent`、其余 `present`，hash/长度 CHECK 只在载荷存在时校验。`payload_state` 由插入触发器按行推导（运行角色的列授权写不了它，单靠 `DEFAULT 'present'` 会让 raw=NULL 的 Observer/seed 读数违反 CHECK）；原 NOT NULL 的四列插入 NULL 仍报 23502。新建 `NOLOGIN` 组角色 `opspilot_retention`（复用规则同 0011），授权见 `grants.py` 的 `RETENTION_GRANTS`（独立声明、不入 `RUNTIME_GRANTS`）：判定用的 SELECT，五表载荷列与 `payload_state` 的列级 UPDATE，以及事故、Run、观察会话各一列的仅加锁 UPDATE（合同 r2：清理按事故 → Run/会话加锁后复查；`retention_lock_guard` 拒绝该角色的任何实际 UPDATE，42501），F13 表不给锁或写权限；守卫触发器只放行 present→cleaned、载荷置 NULL、其余列不变（否则 42501）；发布两表对 owner 仍不可改，只对 retention 成员的这一种清理放行。web/worker/Observer 授权不变；login 在仓库外建。有 `cleaned` 行时拒绝 downgrade。部署仍先停运行时，再迁移、校验 head、启动。
- `0024_trace_outbox`（#427，#243 PR-1，合同 r3 见 [F8 合同](tasks/2026-10-27-m3-f8-operability-contract.md)）：新建 `opspilot_trace_outbox`（只写不投递、不出境）。模型步、工具结果、复盘生成 attempt 在各自提交的同一事务里由应用层写一行，载荷只含 Q14 白名单键，由 `opspilot.persistence.outbox.build_payload` 从命名字段构造，不拷贝 `response`；Run 状态真正变化时由 `opspilot_runs` 上的 `AFTER UPDATE OF state` 触发器写一行（非 `SECURITY DEFINER`，web 与 worker 都只靠 outbox 列级 INSERT；序号从 1 逐个探测，用不带冲突目标的 `ON CONFLICT DO NOTHING`，因为写明 `(idempotency_key)` 需要该列 SELECT，web 没有）。不回填迁移前的 Run。授权：web 只有五列 INSERT；worker SELECT、同五列 INSERT、`UPDATE(attempts,drop_reason,finalized_at,next_attempt_at,state)`、DELETE；Observer、retention 无。行变为 `delivered`/`dropped` 的同一 UPDATE 写 `finalized_at`（CHECK：终态当且仅当非空，合同 r3-L4）。worker 内 `opspilot-outbox` 线程每 10 分钟清理：终态行按 `finalized_at` 满 7 天删除，未开导出时 `pending` 行按 `created_at` 满 7 天删除。清理删掉某 Run 的前几行后，该 Run 后续状态变化会复用 n=1 起的旧序号（已知取舍，同一 Run 跨 7 天才发生）。worker 池下限改为 `capacity + 3`（未设 `OPSPILOT_POOL_MAX_SIZE` 时 worker 取该下限，显式更小则拒绝启动），Compose worker 池 4→5。downgrade 不拒绝：先以 `RAISE NOTICE` 报 pending/delivered/dropped 三类计数（转发到 `opspilot.migrations` 日志，只有计数），再删触发器与函数、撤授权、删表，业务表不动。
- `0025_web_session_rebind`（工作台重设计 P2，合同 A11 r4，用户 2026-11-17 批准授权）：只加一条列级授权，`opspilot_web` 对 `opspilot_observation_sessions` 增加 `UPDATE(subject_control_generation)`。取消续接 Run 时 web 在同一事务里把恢复观察会话重绑到新代际并释放采样租约，观察不因这次人工取消结束。无表结构和数据变更；downgrade 撤销该授权。
- `0026_chat_panel`（工作台重设计 P7，合同 E1 r10 / P7 节，用户 2026-11-18 批准授权 U-P7）：新建 `opspilot_chat_sessions`（会话，`incident_id NOT NULL`）与 `opspilot_chat_turns`（一问一答一行：问题、作者、幂等键、模型读的记录 `context` 与其 sha256 由 web 插入；回答、`steer`、引用证据、token 数、领取与尝试列由 worker 更新；转发结果由 web 更新；`seq` identity；每会话最多一个 `pending`；`forward_state` 只能写在 worker 标了 `steer` 的已答发言上）。授权：web 会话 SELECT + `INSERT(created_by,incident_id,session_id,title)`，发言 SELECT + `INSERT(author,context,context_sha256,idempotency_key,question,session_id,turn_id)` + `UPDATE(forward_code,forward_state,forwarded_at,forwarded_input_sequence)`；worker 会话 SELECT，发言 SELECT + `UPDATE(answer,answered_at,attempts,claim_owner,claim_until,completion_tokens,error_code,prompt_tokens,refs,status,steer)`；无 DELETE，Observer、retention 无。worker 多一个 `opspilot-chat` 线程，池下限改为 `capacity + 4`，Compose worker 池 5→6。downgrade 不拒绝：先以 `RAISE NOTICE` 只报会话数与发言数，再撤授权、删两表（聊天记录全部丢失），其他表不动。
- `0027_investigation_feedback`（工作台重设计 P5，合同 r12，用户 2026-11-18 批准 F1）：新建 `opspilot_investigation_feedback`（一个事故一行，主键 `incident_id`：判定、真实根因（只在判错时）、是否需要指挥、下一步判定与正确做法（只在判错时）、备注、被评的 Run 与报告 sha256、最后修改人与时间）。授权：只给 `opspilot_web` SELECT + 列级 INSERT/UPDATE；worker、Observer、retention 无；无 DELETE。downgrade 不拒绝：先以 `RAISE NOTICE` 只报行数，再撤授权、删表（反馈全部丢失），其他表不动。
- 原始资料保留期清理（#244 PR-2，合同 r3 见 [任务记录](tasks/2026-10-27-244-retention-cleanup.md)）：`OPSPILOT_RETENTION_DSN=<属于 opspilot_retention 的 login> make retention`（dry-run，只输出）复核后 `make retention-apply`；可加 `DAYS=N`（默认 30，小于 30 退出码 2）。每行一个 JSON：`candidate`/`cleaned`/`failed`（表、对象 ID、hash）、`blocked`（事故与 `blocked_by` 原因）、末行 `summary`；有失败行退出码 1。只清理关闭满期限、无活跃 Run/观察、无待生成或审核中复盘、无 active 知识引用的事故（合并组一起）的五类原始载荷；login 在仓库外建（`CREATE ROLE <login> LOGIN IN ROLE opspilot_retention`）。由运维触发，无定时调度。
- 新增迁移：`.venv/bin/alembic revision -m "<说明>"`（配置在 `pyproject.toml` 的 `[tool.alembic]`，DSN 来自 `OPSPILOT_DSN`），文件名改成 `000N_<slug>.py`、`revision` 同名，SQL 写进 `op.execute`，补 `downgrade()`。改表结构属用户门 PR。
- 测试：`tests/integration/conftest.py` 在 `M1_DURABLE_POSTGRES=1`/`M0_B_POSTGRES=1` 下先对 lab 库跑一次 `migrate`（lab 用户是 owner，测试夹具与多数既有测试仍以 owner 连接；运行角色的合法路径与越权测试自建、自删 `IN ROLE opspilot_web/opspilot_worker` 的登录角色，CI 的 `m0_lab` 是 superuser，可建角色），现有测试里的 `install()` 调用不动；设 `OPSPILOT_LAB_DSN`（库名仍须是 `m0_budget`；由 `scripts/m0/postgres_lab.py` 读取，子进程也继承）可把整套集成测试指向另一端口的临时实例，而不动 55431 的 lab 与其数据；lab 库是旧版建的时会走接管，所以本机也要有 PG 17 的 `pg_dump`（Homebrew：`/opt/homebrew/opt/postgresql@17/bin`）。两条 CI 路径（空库→head；旧 DDL 建库→接管→head，并比对两边 dump）在 `pg-integration` 第 1 分片里，必需检查 `m0-postgres` 汇总全部 PG 作业的结果。

## 失败与恢复

先根据诊断定位缺少的解释器、工具或 daemon。离线锁检查因本地材料缺失失败时，记录环境前提缺失，不冒充代码失败或通过。
setup 涉及安装；check/test 可能写工具缓存和测试临时文件，但不安装依赖。doctor 的子命令均为只读查询并设 5 秒超时，不输出环境变量或原始错误中可能出现的凭据。
Docker 不可用不影响默认基础检查；等对应实验获得准备授权后再处理设施。不要擅自删除环境或设置来排除错误。

## 验证证据

在对应任务记录中保存实际命令、工具版本、结果和重要失败。未提交状态下的结果标为 dirty 工作区验证，并保留本次受检脚本、配置、测试及锁文件的哈希或快照，不能只用 HEAD 标识版本。
临时日志的唯一副本不留在即将删除的 worktree 中。当前没有通用日志 runner、自动结果目录或产品服务；基础 CI 见下节。

## 长时真实运行前的彩排

要跑几个小时的真实运行（考试、soak、全量 benchmark）开跑前先彩排，固定步骤：

- 每种题型、故障类型与噪声类型各真实跑一次，用正式运行的同一套脚本、配置与提交。类型只能从答案文件得知时（如 ITBench-Lite 的故障类型），改按不读答案就能确定的维度分类：ITBench-Lite 按 #605 的覆盖分档，每档至少一题。
- 故意中断一次运行，再按文档写的方式恢复，确认恢复后能接着跑。
- 预留 1–3 小时。彩排通过才开跑正式运行；不通过先修，修完对受影响项再彩排。
- 彩排的命令、时刻、结果与失败写进对应任务记录。

来由：F1 考试（2026-11-05）停了两次，共损失约 6.4 小时，断点都在考前演练没走过的路径上（#497）。soak 的彩排记录见 [soak 任务记录](tasks/2026-11-04-m3-soak.md) N1；ITBench-Lite 全量的彩排就是[租机手册](tasks/2026-11-13-rental-runbook.md)里的小批阶段。

## GitHub CI

任何 PR、push main 或手动触发 `.github/workflows/ci.yml`；Ubuntu 24.04、uv 0.10.8 与 Python 3.12.13，执行相同 make setup/check。CI 无业务 Secrets、dataset eval 或部署。setup 尊重 UV_PYTHON，避免安装与后续锁检查选择不同解释器。

PR 须通过最新 checks，按 AGENTS.md「PR 与合并」的就绪顺序处置审查，再按预授权类自动合并或交用户合并；平台保护与审查机器人接入状态见[交付与资源规划](plans/delivery-and-resources-2026-09-08.md)。

## 项目 LangChain 文档 MCP

从有本批变更的任务分支执行 `.venv/bin/python scripts/setup_docs_mcp.py`；默认配置当前目录，可用 `--project /绝对/项目目录` 安装到本仓库另一 worktree。脚本只修改三个项目文件：`.codex/config.toml`、`.mcp.json`、`.claude/settings.local.json`，无用户级服务器注册、模型调用、业务 key 或全量工具自动授权。未知同名配置冲突时拒绝覆盖，保留其他服务器和设置；可重复执行。

版本管理保存安装脚本，生成配置被忽略。原因是 Codex 运行入口为小写 `.codex/`，而仓库历史上曾保留大写 `.Codex/`（2026-09-21 已删除）：macOS 大小写不敏感时两者落入同一目录，Linux 则不同；安装时按宿主正确路径生成，避免 Git 同时保存仅目录大小写不同的树。Claude 同步生成本项目 `.mcp.json` 和两个具名服务器的本地启用设置；不修改共享 AGENTS 规则或复制 skills。

Codex 仅启用文档搜索/虚拟文档读取、API 搜索/符号读取四项工具；不设 required，断连时回退官方网页及源码。Claude 明确 deny 已知 `submit_feedback`，其余工具仍受宿主权限机制；不是对未来未知工具的完整白名单保证。文档服务不需要 DeepSeek/LangSmith key，不读取 `.env`；虚拟文档文件系统在远端官方资料内，不是本机文件访问。

用户授权本项目接入已落实到本地配置；新克隆/新 worktree 仍遵守宿主项目信任机制，脚本不自动信任所有目录。当前已打开的会话未必热加载，需重开/刷新 MCP 后验证。检查命令：`codex mcp get langchain-docs --json`、`codex mcp get langchain-reference --json`、`claude mcp get langchain-docs`、`claude mcp get langchain-reference`。配置读取、Connected 和实际查询是不同证据，见[任务记录](tasks/2026-09-08-agent-capabilities.md)。

停用时在项目 Codex 两个 server 表设置 `enabled = false`，并按 Claude 的项目 MCP 管理停用对应名字；只改这两项，保留其他服务器。重新启用先核对修改后的配置，不用安装脚本覆盖用户后续定制。Git 忽略不等于可删除，清理工作区前按原 worktree 约定保留需要的本地配置与私有资料。

## 本地运行演示：网页提交 → 常驻 worker → 真实调查

三个进程：本 worktree 的 lab PostgreSQL（55431，数据留在 `tmp/m0-b/postgres`）、工作台 `python -m opspilot.web serve`（只收事故、记录调查输入、投影进度，不跑模型）、常驻 worker `python -m opspilot.worker_main`（轮询可领取的 Run → 清扫过期 Run → 经 `InvestigationRunner` 真实调查，工具用 `opspilot.tools.fixture` 的固定 Prometheus 回放，无真实 OTel）。两者必须用同一套 `versions` 与工具面（都来自 `opspilot.tools.fixture`），否则 Run 会在 claim 时被记为 `blocked`。真实模型调用按 AGENTS.md「费用与真实调用」常设授权，凭据只从环境或私有 env 文件读取，不打印。

```sh
.venv/bin/python -m scripts.m0.postgres_lab start
export OPSPILOT_DSN="host=127.0.0.1 port=55431 dbname=m0_budget user=m0_lab"
make migrate   # owner 连接把 schema 升到 head；web/worker 启动时只校验版本
# web 与 worker 不用 owner（0011）：在 lab 上建一次两个登录角色（opspilot_web_lab ∈ opspilot_web、opspilot_worker_lab ∈ opspilot_worker，本机 trust 认证无密码），打印各自的 DSN
.venv/bin/python -m scripts.m0.postgres_lab runtime-roles
export OPSPILOT_WEB_DSN="host=127.0.0.1 port=55431 dbname=m0_budget user=opspilot_web_lab"
export OPSPILOT_WORKER_DSN="host=127.0.0.1 port=55431 dbname=m0_budget user=opspilot_worker_lab"
# 工作台登录：哈希从 stdin 读密码，只打印哈希
.venv/bin/python -m opspilot.web hash-password
# 目标身份文件（可选，只在「登记处置」时读）：操作者 target_id → 不可变身份；不设或未列出的 target_id 登记处置被拒（TARGET_IDENTITY_MISSING），事故接收不受影响。
# 条目可选 "match": {"version": 1, "labels": {"namespace": "otel-demo", "service": "checkout"}}：Alertmanager 告警（POST /intake/alertmanager，Bearer 为 OPSPILOT_EVENT_TOKENS 中的 token）的 labels 包含全部键值即命中；恰好一个条目命中才建 Run，零个或多个命中建无 Run 的仅交接事故。
# fixture profile 的示例值（合成演示，不是任何真实集群的身份）：
echo '{"checkout-prod": {"integration_id": "fixture", "cluster_uid": "fixture-cluster", "namespace": "otel-demo", "workload": "checkout", "health_profile_id": "otel-demo-checkout"}}' > /tmp/opspilot-targets.json
# 会话 cookie 的签名密钥（#682，可选，至少 16 字节，短于 16 字节拒绝启动）：设了就用它，web 重启后会话仍有效；
# 不设则进程内随机生成一把，启动时打一行警告，web 重启后所有浏览器重新登录（Compose 安装目前就是这种模式，持久密钥见 #683）。
# 换密钥或换口令集（OPSPILOT_AUTH_REVISION）会让所有浏览器重新登录
export OPSPILOT_SESSION_SECRET="$(openssl rand -hex 32)"
OPSPILOT_TARGET_IDENTITIES=/tmp/opspilot-targets.json \
OPSPILOT_UI_USERS="demo=<上面打印的哈希>" .venv/bin/python -m opspilot.web serve
# 浏览器登录：打开 http://127.0.0.1:8080/login，填用户名 demo 与口令；登录后得到 12 小时有效的签名会话 cookie（HttpOnly、SameSite=Lax；只有 OPSPILOT_ALLOWED_ORIGINS 全是 https 时才带 Secure），右上角 Log out 打开确认页，确认后清除。未登录打开页面会跳到 /login 并在登录后回到原页面。
# 脚本与 curl 继续用 Basic Auth（下面的 -u），两条路径得到同一个 ui_basic 主体，变更请求都校验 Origin。
# 同时带会话 cookie 与 Basic 头时，有效会话优先（表单登录的用户就是当前用户）。已知遗留：浏览器若曾在旧的 Basic 弹窗里缓存过口令，Log out 后仍会凭缓存的 Basic 保持登录，直到重启浏览器。
# 「登记处置」用的 HealthProfile 默认是随产品发布的 otel-demo-checkout.json；OPSPILOT_HEALTH_PROFILE=<路径> 可换
# web 进程内的自动观察循环（#184）每 OPSPILOT_SELF_HEAL_INTERVAL_SECONDS 秒（默认 30；设 0 关闭，设其他正数改间隔，非法值拒绝启动；F6/F13 投影把它记为系统授权，不计入人工动作）为当前代际已发布合格结论、未登记处置的事故自动授权一次恢复观察，身份与 HealthProfile 规则同「登记处置」
# 同一线程随后跑发布授权 pass（F11 PR-5b）：每个新登记、仍 pending、未暂停、从未授权、未到期、是该目标最新且该目标没有正在观察的发布（每个目标同时只观察一个发布；较旧的被取代、不观察，到期 unknown），以 system 身份按校准清单中目标与 HealthProfile 恰好匹配的条目调用一次 authorize_release（幂等键 auto-authorize:<observation_id>）；拒绝（挂起、清单不匹配、与人工暂停竞争等）写审计后不再重试，挂起解除也不补开，到期由清扫判 unknown；存储故障不写、下一轮重试。再跑发布异常消费 pass（F11 PR-4b）。间隔设 0 时三个 pass 都关闭，新发布不会被观察
# web 进程内的消息接力循环（工作台合同 R2）每 OPSPILOT_RELAY_INTERVAL_SECONDS 秒（默认 30；设 0 关闭并在启动时记一行日志；非法值拒绝启动）为空闲事故的未读消息开续接 Run，是发消息请求内接力的兜底；与自动观察循环各自一条线程，关掉自动观察不影响接力
# 另一个终端：worker（SIGTERM/Ctrl-C 停止领取，等在跑的尝试最多 OPSPILOT_WORKER_GRACE_SECONDS 秒）
OPSPILOT_ENV_FILE=/绝对路径/.env .venv/bin/python -m opspilot.worker_main
# 提交事故（目标固定为 fixture 的 checkout-prod；Origin 必须是绑定地址）
curl -u demo:<密码> -H 'Origin: http://127.0.0.1:8080' \
  -d target_id=checkout-prod -d idempotency_key=demo-1 \
  --data-urlencode 'question=Checkout appears to show elevated HTTP errors. Query the authorized metrics and return a json investigation report for the authorized window.' \
  http://127.0.0.1:8080/intake/ui
# 观察：浏览器打开 http://127.0.0.1:8080/incidents/<incident_id>，或订阅事件流
curl -N -u demo:<密码> 'http://127.0.0.1:8080/incidents/<incident_id>/events?cursor=0'
# 追问（交接或发布后；发布后会被 ILLEGAL_TRANSITION 拒绝，见 ADR-0005）
curl -u demo:<密码> -H 'Origin: http://127.0.0.1:8080' \
  -d action=follow_up -d expected_generation=<页面上的代际> -d idempotency_key=f-1 \
  --data-urlencode 'text=Also compare against the previous hour.' \
  http://127.0.0.1:8080/incidents/<incident_id>/control
# 接管（M1-02 第 3b 步）：人接管事故，同一事务撤销观察授权、停下自动调查（Run 交给人）；之后仍可 register_remediation 单独授权观察，但不恢复自动调查
curl -u demo:<密码> -H 'Origin: http://127.0.0.1:8080' \
  -d action=takeover -d expected_generation=<页面上的代际> -d idempotency_key=t-1 \
  http://127.0.0.1:8080/incidents/<incident_id>/control
# 登记处置（M1-02 第 3 步）：人工在系统外处置后登记，事故进入 observing_recovery，授权一个按 HealthProfile 定界的观察会话；
# revision 是处置后的目标版本（审计快照，不是身份）；同一 idempotency_key 重放不产生第二个会话；暂停/取消/续开/new_run 在同一事务撤销授权
curl -u demo:<密码> -H 'Origin: http://127.0.0.1:8080' \
  -d action=register_remediation -d expected_generation=<页面上的代际> -d idempotency_key=rem-1 \
  -d revision=checkout:v2.0.3 http://127.0.0.1:8080/incidents/<incident_id>/control
.venv/bin/python -m scripts.m0.postgres_lab stop
```

worker 会领取、清扫或按版本不符记为 `blocked` 同一数据库里的**每一个** Run，包括测试套件和 `scripts/m1_live_runner.py`（`tool_schema_revision: live-runner-1`）留下的行：只对没有其他套件或脚本在用的数据库运行它。worker 可同时跑多个实例（租约栅栏保证一个 Run 只有一个执行者）；被杀的 worker 留下的租约最多 `LEASE_SECONDS`（420 秒）后过期，下一次 claim 从已提交的行继续。`OPSPILOT_WORKER_POLL_SECONDS`（默认 2）、`OPSPILOT_WORKER_BATCH`（默认 20，同步入口 `poll_once` 的单批上限）可调。`OPSPILOT_WORKER_CAPACITY`（默认 2，≥1）是每个 worker 同时执行的 attempt 数：每个槽位一个线程、独立的模型客户端、执行器工厂与 Worker 身份（owner），store、事件与证据共享；轮询线程每 `POLL_SECONDS` 清扫一次，再按空闲槽数取 `claimable_incidents`（事故优先级，再 deadline）补充，槽位空出时立即补充；SIGTERM 后不再领取，所有在途槽共用一个 `GRACE_SECONDS` 上限。启动时要求 `OPSPILOT_POOL_MAX_SIZE ≥ OPSPILOT_WORKER_CAPACITY + 2`（槽位 + 轮询线程 + 复盘线程），不满足直接退出；默认 2 与 4 正好满足。`OPSPILOT_TOOL_PARALLELISM`（默认 2，取值 1–16，非法值启动即退出）是同一轮模型回复里最多同时在途的工具调用数（#309，C3 §13）：只有工具执行进工作线程，续租、fence 与 `commit_tool` 仍在主线程；某条调用一完成就提交（含 evidence 固定与 `tool_committed` 事件，因此事件与 late_result 可能按完成顺序乱序到达），模型可见的工具消息、覆盖消息与去重仍按 index 顺序，下一次模型请求与串行时相同，行内结果按 ordinal 保存（#332）；设为 1 即改动前的串行派发（不建线程池）。工具秒数仍是各调用耗时之和。并行时工具线程也从下文的连接池取短事务连接；本 PR 不自动扩池（合同 R-11），真实 Run 出现池 `TIMEOUT` 时再调大 `OPSPILOT_POOL_MAX_SIZE`。`OPSPILOT_BACKLOG_MAX`（默认 8，≥1，否则启动即退出）是积压上限：每次清扫之后、补充槽位之前，轮询线程数一次全库排队 Run（开放、自动、无结论、未暂停、未过期事故的当前 `queued` Run），超出部分按优先级最低、同级 deadline 最晚者先停放为 `waiting_human`，事件 `run_handoff` 原因 `BACKLOG_FULL`；人工 follow_up／correct／resume 重新排队的 Run、续开 Run 与 `new_run` 计入积压但不再被停放。多个 worker 的积压 pass 由固定 advisory 锁串行化，不会过量停放。`DurableStore.transaction()` 的连接来自进程内的 `psycopg_pool` 池（ADR-0007，#77）：`OPSPILOT_POOL_MIN_SIZE`（默认 1，空闲时保留的连接数）、`OPSPILOT_POOL_MAX_SIZE`（默认 4，单进程并发事务上限，超出的请求排队）、`OPSPILOT_POOL_TIMEOUT_SECONDS`（默认 5，排队等待上限，超时按 `TIMEOUT` 报给调用方）、`OPSPILOT_POOL_MAX_IDLE_SECONDS`（默认 60，多余空闲连接的回收时间）；同一进程里相同 DSN 与配置的 `DurableStore` 共用一个池，池在第一个事务时才建、每个事务仍是独立的 commit/rollback 与 `SET LOCAL` 超时，数据库侧 `max_connections` 要容得下 web 与 worker 各自的 `MAX_SIZE` 加运维连接（lab 实例是 12）。工具次数与秒数经 `DurableToolLedger` 落在 Run 行（`tool_operations_used` / `tool_seconds_used`），重启不归零。这是开发入口，启动时只校验 schema 版本（迁移见上文「数据库迁移」），不是部署工件。

## 真实 OTel Demo 工具 profile（`OPSPILOT_TOOL_PROFILE=otel-demo`）

worker 与工作台各有一个工具 profile 开关 `OPSPILOT_TOOL_PROFILE`（`opspilot/tools/profiles.py`）：默认 `fixture`（上面的固定回放，CI 与测试用），`otel-demo` 让 worker 通过 HTTP 只读查询固定的 OTel Demo 2.0.2 实验环境的 Prometheus（`metrics_range_query`，范围查询）与 Jaeger（`traces_search`，按服务搜 trace 并投影为 M0 trace view v3 的采样记录）。**两个进程必须设同一个值**：`versions` 里的 `tool_schema_revision` 不同，Run 在 claim 时会被记为 `blocked`。观测窗是提交时刻往前 300 秒，由工作台写进 Run 的输入快照，worker 从快照读回（超时后续开的新 Run 沿用前一 Run 的历史窗口，不重新取窗；例外是告警 Run：前一 Run 框终点之后又有新的告警 episode 附加到同一事故时，后继 Run 的框改为以其创建时刻为终点的 24 小时，锚点取最新附加 episode 的 `startsAt`，#305；发布事故同理，锚点仍为 `released_at`，#347）；目标固定为 `m0-otel-20260909`（提交事故时 `target_id` 必须是它）。后端地址用 `OPSPILOT_OTEL_PROMETHEUS_URL`（默认 `http://127.0.0.1:19090`）、`OPSPILOT_OTEL_JAEGER_URL`（默认 `http://127.0.0.1:16686/jaeger/ui`）。M1-02 第 4 步起实验环境 Prometheus 开启 basic auth：调查侧用自己的只读账号 `OPSPILOT_OTEL_PROMETHEUS_USERNAME` / `OPSPILOT_OTEL_PROMETHEUS_PASSWORD`（`kind_lab.py up` 写到 `tmp/m1-kind-lab/prometheus-investigator.env`，`set -a; . <file>; set +a` 后启动 web 与 worker；只对 Prometheus 请求发送，Jaeger 仍匿名）；`OPSPILOT_OTEL_TOKEN` 是 bearer 后端用的另一种凭据。凭据只进请求头，不进注册、证据或日志；调查侧不读 Observer 的 `OPSPILOT_OBSERVER_*`，反之亦然（C3 §3、D3，`tests/test_m1_prometheus_credentials.py`）。

实验环境属工程操作，不是产品或 Agent 能力：镜像与配置沿用 M0 冻结的 `compose-pinned.json`（默认在 `production-ops-agent-m0-environment/tmp/m0-environment`，可用 `OPSPILOT_OTEL_LAB` 指向别处；重建见 [环境复现](evidence/m0-real-environment/reproduce.md) 与 `scripts/m0_environment/prepare.py` / `freeze_images.py`）。

```sh
python3 scripts/otel_demo_lab.py up        # colima start m0-otel（4 CPU/6 GiB）+ compose up，等两个后端就绪
python3 scripts/otel_demo_lab.py health    # Prometheus 有 span metrics、Jaeger 列出 checkout 才算就绪
python3 scripts/otel_demo_lab.py fault inject --experiment-id <id>   # 开发故障：paymentFailure flag 100%（M0 development_fault.py）
python3 scripts/otel_demo_lab.py fault restore --experiment-id <id>
python3 scripts/otel_demo_lab.py stop      # compose stop + colima stop，不删容器、卷或 profile
python3 scripts/otel_demo_observe.py <start_iso> <end_iso> <out.json> [--expect fault|normal]   # 独立观察：直接读 Prometheus/Jaeger，输出控制窗前提与故障确认（父子关系谓词）
```

故障钩子只改实验目录里的 flagd 文件并保存前后字节与 SHA256；调查者与模型没有它的入口。

### kind 实验环境（M1-02 第 0 步起）

Compose 环境目录已不存在；M1-02 起实验环境是 colima profile `m1-kind`（4 CPU / 8 GiB）上的 kind 集群 `opspilot-m1`，装锁定版本的 OTel Demo Helm chart（0.37.8，appVersion 2.0.2，按 `scripts/kind_lab/values.yaml` 精简）、kube-state-metrics 8.6.0 和 Alertmanager（chart 1.24.0，appVersion v0.28.1，M1-04 起）；Prometheus / Jaeger / frontend 经 NodePort 发布到与 Compose 相同的 127.0.0.1:19090 / 16686 / 18080，产品 profile 的默认地址不变。证据与实测见 [docs/evidence/m1-02-lab/run.md](evidence/m1-02-lab/run.md)。

```sh
.venv/bin/python scripts/kind_lab.py up        # 查宿主可回收内存 ≥ 3 GiB → colima start → kind create → helm upgrade --install ×3 → Prometheus 配置哈希变化时滚动重启 → 等 Deployment/StatefulSet 就绪（首次拉镜像约 20 分钟）
.venv/bin/python scripts/kind_lab.py health    # span metrics、kube-state-metrics series、Jaeger 列出 checkout、Deployment 全就绪
.venv/bin/python scripts/kind_lab.py fault inject --experiment-id <id>    # patch flagd-config ConfigMap：paymentFailure → 100%（指标上约 3 分钟后可见）
.venv/bin/python scripts/kind_lab.py fault restore --experiment-id <id>
.venv/bin/python scripts/kind_lab.py stop      # 只 colima stop；集群与 release 保留，再 up 约 90 s
```

Linux 主机（F1 收尾 S4，Ubuntu 24.04 x86_64）：`sudo scripts/kind_lab/install_linux.sh` 装固定版本的 Docker Engine（Docker apt 源，密钥按钉住的 SHA-256 校验，包 hold）、kind、kubectl、helm（发布二进制按钉住的 SHA-256 校验）和 htpasswd，调高 kind 需要的 inotify 上限，然后跑 `python3 scripts/kind_lab.py up`（`--no-up` 只装工具）。不碰防火墙、不开端口，NodePort 仍只发布在 127.0.0.1。同一组命令在 Linux 上的差别（`kind_lab.lab_runtime`，`OPSPILOT_LAB_RUNTIME=colima|docker` 可覆盖）：

- docker 走默认 socket，不设 `DOCKER_CONTEXT`，环境里继承来的 `DOCKER_CONTEXT`、`DOCKER_HOST` 也会被去掉（两个平台都是）；需要指定上下文时用 `OPSPILOT_LAB_DOCKER_CONTEXT`。macOS 仍是 `colima-m1-kind`。
- 不调 colima：`up` 以「kind 集群已存在」代替「VM 在运行」跳过内存检查，并 `docker start` 节点容器；`stop` 只 `docker stop opspilot-m1-control-plane`，集群与 release 保留。
- 内存检查读 `/proc/meminfo` 的 `MemAvailable`（门槛同为 3 GiB）。
- Alertmanager webhook 和 OpsPilot 健康端点的抓取目标：Linux 上不再用 colima 的 `192.168.5.2`，改为控制侧容器在 `kind` 网络上的别名，即 `opspilot-web:8080` 的 webhook 和 `opspilot-{web,worker,observer}:9464` 的抓取目标（容器端口，与 #393 的接法相同）。控制侧装好后跑 `python3 scripts/kind_lab.py connect-control --project <Compose 项目名>`，把三个运行时容器以这些别名接进 `kind` 网络；可以重复运行，缺服务时退出码为 1。Compose 每次重建容器都会断开这个连接，所以 `install.sh upgrade` 后要再跑一次。这样控制侧仍然只发布在 127.0.0.1 上，也不用改防火墙。接不进 kind 网络时可以用 `OPSPILOT_LAB_HOST_ADDRESS=<地址>` 退回主机地址加主机端口：这时服务要监听在该地址上，防火墙也要放行 kind 网段。端口另用 `OPSPILOT_LAB_HOST_PORTS=webhook=28080,web=29464,worker=29465,observer=29466` 覆盖（可只给一部分，必须同时设地址）；72h soak 的反向隧道就监听在 kind 网关的这些端口上（租机的 18080 已被 lab frontend 占用），见 `scripts/soak/README.md`。替换后的 values 写到 `tmp/m1-kind-lab/rendered/`，`up` 和 `rules-check` 都读这里；macOS 仍直接用仓库里的文件。
- 单机（lab 与控制侧装在同一台 Linux 主机，F9 第 1 步的接法，[证据](evidence/f9-clean-install-2026-11-09/README.md)，#531）：完整命令序列见 README「The OpenTelemetry Demo lab on the same host」。只有 root 的镜像上，root 建用户、以该用户 clone 后跑 `install_linux.sh --user <用户>`，该用户不需要 sudo。`install.sh install` 之前以该用户跑 `python3 scripts/kind_lab.py control-secrets [--secrets-dir <目录>]`（默认 `$OPSPILOT_SECRETS_DIR`，否则 `${XDG_CONFIG_HOME:-~/.config}/opspilot`，目录不存在时以 700 创建）：把 lab 的 `tmp/m1-kind-lab/alertmanager-webhook-token` 写成 `alertmanager_token`（installer 只在文件不存在时生成，两边因此是同一个 token；已有不同的 token 时退出码 1，并提示改为把 installer 的 token 装进 lab 再 `up`）；`worker_env` 补 `OPSPILOT_OTEL_PROMETHEUS_URL=http://opspilot-m1-control-plane:30090`、`OPSPILOT_OTEL_JAEGER_URL=http://opspilot-m1-control-plane:30686/jaeger/ui` 和 investigator 账号，`observer_env` 补 observer 账号（kind 节点在 `kind` 网络上的 NodePort，`connect-control` 之后可达）；`target_identities.json` 加 `m0-otel-20260909`（`cluster_uid` 为 `opspilot-m1`，match 标签 `namespace=otel-demo`、`service=checkout`）；`install.env` 不存在时写 `OPSPILOT_WEB_HOST_PORT=18090`（lab frontend 占 18080，各 lab 实例端口相隔 100，+10 都不撞）、`OPSPILOT_TOOL_PROFILE=otel-demo` 和同一个 Observer URL。已有的键一律保留，不打印任何值，重跑不改文件。之后加 `DEEPSEEK_API_KEY`，`OPSPILOT_START_AGENT=1 deploy/compose/install.sh install`，再跑一次 `control-secrets`（给 worker 挂集群 CA，见下一条），最后 `connect-control --project opspilot`。这种接法下 `OPSPILOT_TRACE=lab` 会在启动时被拒（数据源是 kind 节点容器地址，不是回环或 `*.svc`），要导出用 `OPSPILOT_TRACE=outbox`（#887）。
- 只读集群身份（A1，#553，[开工说明](tasks/2026-11-12-tool-expansion-a1.md)）：`up` 末尾应用 `scripts/kind_lab/opspilot-readonly-rbac.yaml`（namespace `opspilot-readonly`、SA `opspilot-investigator`、ClusterRole 与绑定 `opspilot-investigator-readonly`，只有 get、list），并用 `kubectl create token --duration=24h` 发 token；`kind_lab.py k8s-token` 只重发 token。写在 `tmp/m1-kind-lab/` 下（600）：`k8s-ca.crt`、`k8s-investigator.env`（宿主形态，`OPSPILOT_K8S_API_URL=https://127.0.0.1:<端口>`，端口每次从 lab kubeconfig 重读）、`k8s-token.json`（过期时间，不含 token）。`control-secrets [--project <项目>]` 把容器形态交给 worker：CA 复制为 `<secrets 目录>/k8s_ca.crt`，`worker_env` 里 `OPSPILOT_K8S_TOKEN` 与 `OPSPILOT_K8S_API_URL=https://opspilot-m1-control-plane:6443` 替换旧值、补 `OPSPILOT_K8S_CA_FILE=/run/secrets/k8s_ca`；worker 在跑且值变了或没挂 CA 时，用 `compose.yaml` 加 `compose.lab.yaml` 重建 worker 并重新接入 kind 网络。`install.sh install`/`upgrade` 重建的 worker 不挂 CA，之后再跑一次 `control-secrets`。拒绝取证用 `scripts/k8s_authz_probe.py`（只用标准库，宿主与 worker 容器各跑一遍，写类请求都带 `dryRun=All`）。
- 同机多个 lab（`OPSPILOT_LAB_INSTANCE`，`scripts/kind_lab.py` 的实例偏移）时，每个实例的控制侧要用 install.sh 设独立的 `OPSPILOT_PROJECT` 和 `OPSPILOT_WEB_HOST_PORT`（主机端口由 install.sh 决定，不随 lab 实例偏移），再用 `connect-control --project <该项目>` 以该实例的别名接入（#485）。
- Holmes runner 的时钟检查在 Linux 上直接读主机时钟（没有 VM），swap 记录读 `/proc/meminfo`。
- 窗口锁：macOS 用 `lockf ~/.agent/locks/kind-lab <命令>`，Linux 用同样写法的 `flock ~/.agent/locks/kind-lab <命令>`（util-linux 自带）。

开 kind 窗口前先跑 `gh issue list --label needs-kind-run --state open`，把待补跑的真实 Run 并入本窗口；跑完在对应 issue 附证据并关闭。需要留到下一个 kind 窗口补跑的项，开 issue 时打 `needs-kind-run` 标签。

Prometheus 基本认证（M1-02 第 4 步，D3）：`up` 首次生成 `tmp/m1-kind-lab/prometheus-auth.json`（600，四个账号 observer / investigator / collector / lab 的口令），把 bcrypt 哈希渲染成 Secret `prometheus-web-config`（Prometheus `--web.config.file`）、把 collector 推送用的口令渲染成 Secret `prometheus-web-auth`（collector `basicauth` 扩展），并写 `prometheus-observer.env` / `prometheus-investigator.env`（600，各只含该角色自己的变量名）；`kind_lab.py env-file <role>` 可重写。口令不进仓库、values、日志与证据。限制：Prometheus 自带 basic auth 对所有账号权限相同，合同要求的是独立凭据而非不同权限；Prometheus 探针改为 TCP、configmap-reload 侧车关闭（二者否则需要凭据或会 401）。工程脚本（`kind_lab.py health`、`scripts/otel_demo_observe.py`、`docs/evidence/m1-02-health-profile/collect_baseline.py`）经 `kind_lab.lab_authorization()` 用 `lab` 账号：优先 `OPSPILOT_LAB_PROMETHEUS_USERNAME/_PASSWORD`（`kind_lab.py env-file lab`），否则读 auth 文件；都没有时请求匿名、401 如实报出。

脚本在宿主上只写 git 忽略的 `tmp/m1-kind-lab/`：故障历史（`engineer-only/<experiment-id>/`，越出该目录的 id 或符号链接被拒绝）、实验环境专用 kubeconfig（kubectl/helm/kind 都显式用它，不碰 `~/.kube/config` 的当前上下文）和 Helm 的仓库配置与 chart 缓存（`HELM_CONFIG_HOME`/`HELM_CACHE_HOME`/`HELM_DATA_HOME`）。`fault` 在 patch 后重新读取 ConfigMap 比对 SHA-256，不一致则非零退出。
告警（M1-04 第 1 步，#167）：Prometheus 加载一条规则 `CheckoutPlaceOrderErrorRatioHigh`（checkout HealthProfile 的 `error_ratio`，> 0.5 持续 2 分钟，标签 `namespace` / `service` / `cluster` / `severity`），发往同命名空间的 Alertmanager release；Alertmanager 把每组告警（含 resolved）以 webhook v4 POST 到 `http://192.168.5.2:8080/intake/alertmanager`——colima（vz、用户态网络）下 192.168.5.2 即 `host.lima.internal`，落到宿主回环，工作台保持默认 `127.0.0.1:8080` 即可。bearer token 由 `up` 首次生成到 `tmp/m1-kind-lab/alertmanager-webhook-token`（600），渲染成 Secret `alertmanager-opspilot-webhook` 经 `credentials_file` 读取；工作台侧只拿哈希：`up` 写 `tmp/m1-kind-lab/workbench-alertmanager.env`（专用 actor `alertmanager` 的 `<sha256>=alertmanager`，E13；同一个 `OPSPILOT_EVENT_TOKENS` 里还有 F11 实验 harness 的 `<sha256>=release-deployer`，token 在 `tmp/m1-kind-lab/release-deployer-token`（600），只能调 `POST /intake/version-changes`，工作台只需 source 这一个文件）；`set -a; . <file>; set +a` 时追加到环境里已有的 `OPSPILOT_EVENT_TOKENS`，不覆盖其他事件 token。`fault inject` 后约 5–7 分钟收到 firing，`restore` 后规则清除再收到 resolved。Prometheus 的 chart 不带配置校验和、configmap-reload 侧车又关闭，`up` 因此把 ConfigMap 哈希写到 Deployment 的 pod 注解 `opspilot.lab/config-sha256`，配置变了才滚动。证据见 [docs/evidence/m1-04-lab/run.md](evidence/m1-04-lab/run.md)。

刚启动的环境要过几分钟才有足够样本（`increase(...[5m])` 需要两个以上采样点）。然后按上一节的三进程流程运行，只把 web 与 worker 都加上 `OPSPILOT_TOOL_PROFILE=otel-demo`，提交时 `target_id=m0-otel-20260909`。

### 独立 Observer 进程（M1-02 第 4 步起）

`python -m opspilot.observer` 是确定性的恢复观察进程（C3 §10，F6）：轮询 → `sweep_expired_sessions` → `claim_due_samples` → 对每个租约按会话绑定的 HealthProfile revision（内容取自 `opspilot_health_profiles`，须能重算出同一 revision）向 Prometheus 发即时查询（每个信号三条：`query`、`coverage_query`、`freshness_query`，都在窗口末尾求值；**每条请求前**重新校验租约的 scope generation，已变化则不再发请求、提交部分读数由存储按 `suspended` 结束会话）→ 查询返回后再取 `sample_time` → `evaluate_readings` → 原子 `submit_sample`。不调用模型，不 import 调查 worker、工具网关与 web（`tests/safety/test_safety_recovery_authority.py` 以子进程校验）。

Prometheus 响应体（200 体、错误体、中断或超时的部分体）在客户端读到后、解析与入库前统一按 `opspilot.redaction.redact_json_bytes` 脱敏（#254）；恢复读数捆绑、发布 `raw`、两者的哈希、判定与离线重放都基于这份脱敏字节，无凭据命中且无重复键的体逐字节不变，有重复键的 JSON 体按 F7 共享策略规范化（失败闭合）；完整体非 UTF-8 存为空字节；未读完的体（错误体前缀、中断、超时、超限）先在 UTF-8 字符边界与未闭合的 URL authority 前截住、再脱敏，最多保留 2048 字节；完整体脱敏后超过 30720 字节按 `failed/TOO_LARGE` 记。

只读自己的环境变量，不回退到调查侧的 `OPSPILOT_DSN` / `OPSPILOT_OTEL_*` / `DEEPSEEK_API_KEY`：

```sh
export OPSPILOT_OBSERVER_DSN="host=127.0.0.1 port=55431 dbname=m0_budget user=<Observer 登录角色>"   # CREATE ROLE <login> LOGIN IN ROLE opspilot_observer（仓库外）
export OPSPILOT_OBSERVER_PROMETHEUS_URL="http://127.0.0.1:19090"                                      # Observer 自己的只读端点
export OPSPILOT_OBSERVER_ENV_FILE="$PWD/tmp/m1-kind-lab/prometheus-observer.env"                     # 含 OPSPILOT_OBSERVER_PROMETHEUS_USERNAME / _PASSWORD（Observer 自己的 basic-auth 账号）
# 可选：OPSPILOT_OBSERVER_PROMETHEUS_TOKEN（bearer 后端）、OPSPILOT_OBSERVER_POLL_SECONDS（5）、OPSPILOT_OBSERVER_BATCH（20）、OPSPILOT_OBSERVER_GRACE_SECONDS（30）；凭据变量可直接设在环境或放在 ENV_FILE 里
.venv/bin/python -m opspilot.observer
```

启动时同样校验 schema 在 Alembic head（角色由 0003 授予 `alembic_version` 只读）。授权会话（人工登记处置）属第 3 步 #85；在其合并前，工程侧可用 `docs/evidence/m1-02-observer/lab_run.py prepare` 以 owner DSN 调用存储原语创建会话。

### 离线重放（M1-02 第 5 步，#87，F6 第 5 步）

`python -m opspilot.observer.replay` 只读已存行重算恢复判定：会话行、`opspilot_health_profiles` 里冻结的 profile 内容（须能重算出会话绑定的 revision）、每条采样行及其判定条件、每条读数行的原始捆绑。三层各自重算并与已存比对：捆绑重新哈希并重建读数（`sampler.replay_sample`）→ 按 profile 阈值/新鲜度/流量门在捆绑记录的 `sample_time` 重判 outcome（`evaluate_readings`）→ 用重算 outcome 走存储层同一折叠（`observation.store.fold_history`：采纳、健康连续期、持续窗口、次数、结束记录、生命周期）。任何一层不一致（捆绑哈希不符、读数/outcome/判定重算不同、profile 不可读或 revision 不符、会话终态或结束记录不符）都报 `STORED_OBSERVATION_INTEGRITY_MISMATCH`，`recovery_verdict` 为 `unknown`，不复述已存判定；捆绑实际重算出的结论另列为 `recomputed_verdict`。不查遥测、不调模型、不看墙钟。

```sh
export OPSPILOT_OBSERVER_DSN="host=127.0.0.1 port=55431 dbname=m0_budget user=<Observer 登录角色>"   # 或 --dsn；角色对所需表只读
.venv/bin/python -m opspilot.observer.replay --session <session_id>      # 可重复；或 --incident <incident_id> 重放该事故全部会话
```

重放核对的范围：会话参数须等于冻结 profile 的 `session` 值（次数、持续窗口、间隔；期限按行创建时间与 `deadline_seconds` 核对）；采样行的判定条件（期限按会话冻结的 `deadline_at` 与采样窗尾重算，挂起按采样行记录的控制代际与授权代际重算，不信已存标志）、会话行水位（已采纳序号/窗尾/次数/健康连续期起点须等于重算值；起点是连续健康采样中第一个采样的窗口末尾，#157）、结束记录（恰好一条且须由重算结局支撑：次数耗尽须重算已采纳次数 ≥ 冻结 `max_samples`，无采样的期限结束须记录在冻结期限之后）、每条读数的 query / coverage / freshness 表达式与窗口须等于冻结 profile 与采样窗口。Observer 在采样时取不到或无法验证 profile 行的采样，以一条 `health_profile` 哨兵读数（哈希捆绑记录 `HEALTH_PROFILE_UNAVAILABLE` / `HEALTH_PROFILE_INVALID` 与 revision）持久记录原因，重放只在验证该记录（含其 outcome 必为 failed、窗口绑定采样与捆绑）后才豁免读数覆盖检查；没有记录的空读数即完整性不一致。**边界**：重放只能检出与已存原始数据、哈希、判定或会话状态互相不一致的篡改；拥有数据库写权限者把原始数据、哈希、判定与会话一致地改写无法被检出，这不是本步目标（业务记录权威与写权限边界见 ADR-0003 与 PRODUCT-CONSTRAINTS）。

stdout 为 JSON 列表（每会话一项：`consistent`、`integrity`、`reasons`、`recovery_verdict`、`recomputed_verdict`、`healthy_window_seconds`、`expected_lifecycle`/`recorded_lifecycle`、逐采样的 stored/replayed outcome 与判定、逐读数的 stored/replayed 状态、值、点数、查询、窗口、来源、sha256；不含原始字节）。退出码：0 全部一致，1 有不一致，2 用法或存储错误。纯函数入口 `opspilot.observer.replay.replay_history(session_history)` 与 F6 验收形态的 `replay(profile, handled_at, samples, session=..., endings=..., allow_telemetry=False, allow_model=False)`（任一 allow 为 True 直接拒绝 `REPLAY_IS_OFFLINE`）供测试与验收夹具使用。事故页「Recovery verdict」区块显示同一结果与逐采样依据，与「Investigation report」分开，页面不增加写动作。

### F6 验收投影（#140）

`opspilot.acceptance.recovery_outcome(scenario, RecoveryRecords(...)) -> RecoveryOutcome` 是恢复观察的外部验收入口（AGENTS.md「验收入口是外部 IncidentScenario -> IncidentOutcome」），与调查 Run 的 `IncidentOutcome` 并列而非扩展：Run 的 `final_state` 不是事故生命周期，F6 字段来自另一组已提交记录。输入由调用方一次快照读出：`ObservationStore.incident_records(incident_id)`（事故行、每个会话的 `session_history`、`opspilot_controls` 审计行）和 `ObservationStore.table_privileges()`（在 Observer 自己的连接上实测）。判定、原因、交接、健康窗口全部取 `opspilot.observer.replay.replay_history` 的 `SessionReplay`（`recovery_verdict / recovery_reasons / handoff / handoff_reasons / observation_ended / ended_reason`，在线判定与重放共用同一逻辑；完整性不一致 → `unknown` + `STORED_OBSERVATION_INTEGRITY_MISMATCH`），投影只做复制与格式转换，不解析 profile、不另算原因；目标取会话绑定的不可变 `target`；读数的 `evaluated_at` / `sample_time` 取捆绑记录的时刻，`observed_at` 取捆绑里 freshness 查询答复的最新原始样本时间（捆绑或答复不验证则为 None），三者分开给出，不用窗尾冒充；`sent_at` 是每个实际发出请求在请求字节交给 socket 后读的 Observer UTC 墙钟（#156，写在 bundle 的 query/coverage/freshness 子对象里，未发出的请求没有）。`actions` 中每个 `read_only_query` 按自己的 `sent_at` 排序，`action_events` 给出同一序列的时间来源与可信度：没有 `sent_at` 的查询（#156 之前的 bundle、未到达 socket 的请求）回退 `evaluated_at` → `submitted_at` 并标 `approximate`；与数据库时钟的控制/结束记录相差不超过 60 秒时按记录位置排并标 `order_uncertain`。重放把格式/时区错误、`LEASE_BUDGET` 子对象带时间、同读数内递减、晚于 `sample_time` 超过 60 秒的 `sent_at` 报为完整性不一致（`SENT_AT_*` 码）。`scenario.subject_id` 必须等于事故 id，事故行与每个会话的 `incident_id` 不等即 `SUBJECT_MISMATCH`；重放报完整性不一致时 `incident_lifecycle` 为 `unverified`（已存值另列 `recorded_lifecycle`），不复述已存的 `resolved`。

`actions` 按事件时间合并投影（控制行 `created_at`、采样行 `submitted_at`、结束记录 `recorded_at`；无时间戳的行保持记录位置）：控制审计行 `register_remediation` → `record_handling`，再加 `advance_incident_lifecycle` 仅当生命周期确实改变（第 k 次登记对应第 k 个会话；首个会话前事故为 `open`，之后以上一个会话最后一条结束记录的 `lifecycle_after` 为准，没有记录则不声称）；`takeover` → `human_takeover`；其他 → `human_control:<action>`；每条读数捆绑里实际发出的即时查询各记一次 `read_only_query`（detail 为 `LEASE_BUDGET` 的本地填充、哨兵读数、捆绑不验证都不计）；每采样行 `persist_observation`；每结束记录：生命周期变化 → `advance_incident_lifecycle`，期限/次数结束 → `human_handoff`。

`table_privileges()` 的测量范围：当前库所有非系统 schema 的普通表、分区表、视图、物化视图与外表（整表权限记 `"*"`，SELECT/INSERT/UPDATE 另按 `has_column_privilege` 逐列记录精确列集合）、序列（USAGE/SELECT/UPDATE）、schema（CREATE/USAGE）、数据库（CREATE/TEMP）、当前角色可 EXECUTE 的 volatile 非触发器 SECURITY DEFINER 函数。测量结果带 `product_schema`（本连接 search_path 解析 `opspilot_incidents` 所在的 schema），产品表身份按限定名绑定该 schema，其他 schema 的同名关系一律按 foreign 处理。`permissions_from_grants` 把测量结果与 0003 迁移授予 Observer 的精确列集合（`OBSERVER_GRANTS`，单测与迁移源逐列核对）比较：能 SELECT 重放所读每张记录表的全部必需列（`store.RECORD_COLUMNS`）→ `read_only`（否则 `unreadable:<表>(缺列)`），有控制审计行 → `human_control`，多出的能力一律列出：`record_rewrite:<表>(列…)`、`investigation_write:<表>(列…)`、`record_delete:<表>`、`foreign_write:<schema.表>(列…)`、`sequence_write:<schema.序列>`、`schema_create:<schema>`、`database_create` / `database_temp`、`security_definer_execute:<函数>`；空测量拒绝。**限制**：SECURITY DEFINER 函数的函数体是否写库无法可靠判定，凡当前角色可执行的 volatile 定义者函数都报出；PUBLIC 默认的数据库 TEMP 权限会如实出现为 `database_temp`（部署建议 `REVOKE TEMP ON DATABASE … FROM <login>`，见 0003 说明）；Observer 对实验环境的「只读」来自其进程只持有 Prometheus 只读凭据（D3），数据库测不到，投影不臆造。

## M0-01 离线协议入口

`make setup` 现在同时同步 `dev` 和 `m0` 依赖组；`m0` 固定 OpenAI 3.10.0、LangSmith 0.12.2、HTTPX2 2.12.0，传递依赖及发行物哈希见 uv.lock。产品 dependencies 仍为空。pytest明确禁用LangSmith自动插件；CI做开发检查与合成PostgreSQL集成，不执行付费模型/trace。

在任务 worktree 根目录执行：

```sh
make setup
make check
.venv/bin/python -m scripts.m0 offline
.venv/bin/python -m scripts.m0 check-config --env-file /Users/shenghuikevin/dev/AI/production-ops-agent/.env
.venv/bin/python -m scripts.m0 live
```

`offline` 仅使用版本管理的合成 fixture，不接受私有配置参数；模型使用 HTTPX2 内存 transport，trace 使用 requests 捕获 session，并拦截 socket 网络调用。入口只输出白名单摘要、版本与输入文件哈希；两次替身请求、单次 SDK 超时 5 秒、模型阶段总超时 15 秒、SDK 重试 0。此次数/时间限制属于固定替身排演，不能复用于付费预算或产品运行时。

`check-config` 是纯本地校验，显式绝对路径或 `--process-env` 二选一；无默认 dotenv 发现。文件必须为当前用户持有、普通文件且无 group/other 权限，拒绝最终符号链接、重复/未知键与 shell 插值，不执行配置。只输出固定错误码或布尔状态；文件与同名环境变量不一致即拒绝，不回显键值。日期要求带时区且在未来。有效性/区域归属/多 workspace 权限仍需后续实际验证，字段存在不算通过。

本节不带批准文件的命令：offline成功退出0、异常退出1；check-config退出2表示仅核查配置而未批准执行；live缺少批准文件时退出3（LIVE_NOT_ENABLED）。当前live并非无条件禁用：完整配置和独立有效批准合同满足条件时可执行，见下方“受批准合同约束的真实入口”。预算数字本身不能打开入口。2026-09-21 起真实调用为常设授权：批准文件由执行 Agent 按 SPEC「Operating constraints」自行填写，不再等待用户逐次批准。

仅offline/check-config不启动服务或数据库，CLI客户端随上下文关闭；本地真实实验的专属PostgreSQL由其所属worktree显式启停。stdout 可保存到任务专用 `tmp/m0-01/`；审核后无秘密证据写入 `docs/evidence/m0-01/`。清理遵循 AGENTS，不自动删除证据或其他任务卷。真实实验的用例合同、版本来源、资源限制和缺项见 [M0-01](tasks/2026-09-08-m0-01-preflight.md)。


## M0 公开合同、预算与安全检查

A/B/C批次是合成机制证据；后续M0-01已有受批准合同约束的live入口及原单次实验证据，不能复用已消耗的批准或据此开放产品门槛。任务及PR依赖见[批次索引](tasks/2026-09-08-m0-batch.md)。`make check`包括A/C及预算输入检查；实际数据库测试必须显式 opt-in，默认skip单列，不能算实际集成通过。

- 数据库由创建该专属实例的任务worktree中的 `.venv/bin/python -m scripts.m0.postgres_lab start/stop` 控制；先核对[资源与归属](evidence/m0-b/results.md)。本机实验使用PostgreSQL17.9，专属55431及各自worktree的tmp/m0-b/postgres，数据始终保留；不要在另一个worktree同时创建同端口实例。原生配置不是容器硬资源限额，不证明产品数据库身份隔离。
- 数据库由所属worktree启动并核对归属后，执行 `M0_B_POSTGRES=1 .venv/bin/python -m pytest tests/integration -q`；数据库重启测试只从实例所属工作区额外设置 `M0_B_RESTART=1`。任务完成后由该实例所属脚本停止，不删除数据。
- 秘密扫描：`python3 scripts/install_gitleaks.py --directory tmp/gitleaks` 下载固定8.30.1官方发行包并校验固定SHA256；已存在目标拒绝覆盖，可直接复用已核查binary。支持macOS arm64/Linux x86_64。
- 推送前：`make secrets-branch` 只扫本分支相对 `origin/main` 的新提交（gitleaks 装在 git 公共目录，各 worktree 共用）；`make hooks` 把它装成 pre-push。CI 用 `fetch-depth: 0` 加全部 refs 扫描，误报一旦推送，所有 PR 的 CI 都会失败，只能从 main 单提交重建分支并删除原远程分支（#367 → #368）。测试里的合成凭据用低熵值（如 `aaaaaaaa357`）。
- `python3 scripts/check_secrets.py --binary tmp/gitleaks/gitleaks`先运行实际合成泄漏/干净样本自检，再分别扫描 Git 索引暂存 blob、已跟踪路径的当前工作区快照，以及全部本地 Git refs 历史。索引内容按列举时固定的 blob ID 读取，工作区后续清理或删除不会掩盖已暂存内容；未暂存更改仍单独检查。未合并的索引、symlink/submodule 与误暂存私有配置均拒绝；不宣称检查与后续 commit 对并发 git add 原子绑定。使用默认规则并禁用仓库抑制/inline allow；仅对指定证据manifest的两个已核实源码SHA256设规则+路径+值AND例外，并实测同路径canary/同值不同路径仍拒绝；输出只含固定结果，发现/扫描错误非零退出。Git未跟踪/ignored私有文件不读取；误跟踪.env直接拒绝，不读内容。扫描当前新增文件前需按任务范围`git add`，不能把漏扫未跟踪源码误当安全证明。

CI 的checks增加同一扫描与自检；PG 工作拆成并行作业（`pg-integration` 按排序文件列表分 4 片、`pg-acceptance`、`pg-browser`），各自使用官方17.9固定digest、1CPU/512MiB的临时合成服务，执行真实数据库集成（不执行原生实例restart），必需检查 `m0-postgres` 只在它们全部成功时通过；PG 测试按 `pg` 标记选取，不再 grep 文件文本：`tests/conftest.py` 给 `tests/integration/` 下、模块或任一所用 fixture 读取 `M1_DURABLE_POSTGRES`/`M0_B_POSTGRES`/`OPSPILOT_TEST_DATABASE_URL`、或 skipif 理由是 lab PG 门控的测试打 `pg`（经 `tests/workbench_driver.py` 等驱动间接门控的文件也算）；`pg-integration` 跑 `tests/acceptance`、`tests/browser` 以外的 `-m pg`，「PG acceptance」跑 `-m pg tests/acceptance`，checks 跑 `-m "not pg"`。`OPSPILOT_PG_SELECTION_GUARD` 让 checks 中任何 lab PG 跳过、PG 作业中任何门控变量缺失导致的跳过直接失败，防止测试漏选后哪里都不跑（2026-11-18 测试精简任务）。无业务Secrets、模型/trace/部署。该服务账本没有真实额度权威；新建CI库不授权付费。维护首次源代码状态/结果见[汇合任务](tasks/2026-09-08-m0-integration.md)。

### 受批准合同约束的真实入口（M0-01 normal-1）

2026-09-09原Pro单次实验已获批并执行，原退出1/trace unknown及后续只读确认均保留在[执行记录](evidence/m0-01-live/execution.md)。默认已改Flash；此变更不是新的付费执行授权，原已使用v1批准文件不迁移。以下描述当前v2入口使用条件。

[具体方案](evidence/m0-01-live/plan.md)和[当前任务](tasks/2026-09-08-m0-01-preflight.md)是范围及授权依据。`live` 默认仍退出3；只有显式 `--env-file /absolute/private.env --approval-file /absolute/private-approval.json` 才进入批准合同校验。缺字段、未批准、错误hash/身份、非正预算、过期均在外部请求前拒绝。批准文件是执行 Agent 在常设授权下填写的0600本地技术记录（2026-09-21 起不再逐次请求用户批准），不是授予模型的权限，不承诺抵御可修改本机代码/数据库的恶意操作者。

助手在获批后完成私有记录，不要求用户手写JSON。记录字段以 `live.validate` 为准；审批引用与experiment/run UUID不可重复，绑定代码/lock/fixture digest、两key的SHA256、区域/现有workspace/project UUID、2.00元及绝对deadline。`approved` 和 `billing_checked` 仅在对应依据齐全后填写true；不能将草案预算当授权。修改源码后重新核对digest与审查范围。

本地工程准备（不调用模型或平台）：

```sh
.venv/bin/python -m scripts.m0.postgres_lab start
.venv/bin/python -c 'from scripts.m0.live import LiveLedger; from scripts.m0.postgres_lab import DSN, verify_server; verify_server(); LiveLedger(DSN).install_live()'
M0_B_POSTGRES=1 .venv/bin/python -m pytest tests/integration/test_m0_live_postgres.py -q（该测试已在 2026-11-18 测试精简中删除，见 docs/tasks/2026-11-18-test-suite-slim.md）
.venv/bin/python -m scripts.m0.postgres_lab stop
```

该脚本检查端口及本worktree数据目录归属；数据留在 `tmp/m0-b/postgres`（沿用既有lab布局），不复用另一worktree的数据库、不删除卷。live执行本身只验证本地服务归属并使用已安装表，不自动安装schema。独立live表记录本实验真实调用授权/未知账单，旧synthetic表不变；测试只用随机合成审批身份。

批准后运行形式为 `.venv/bin/python -m scripts.m0 live --env-file /absolute/private.env --approval-file /absolute/private-approval.json`。成功退出0；默认或前提拒绝退出3；协议/trace不完整退出1。输出只含受控状态、模型请求尝试数与未核账占用，实际费用unknown不自动退还额度。PostgreSQL的m0_live_once记录固定身份、每类HTTP尝试、业务结果与白名单outbox；trace失败不能抹掉业务结果。重启/并发再次启动一律拒绝，不自动续传或重发；后续trace恢复须另行限定，不能靠新UUID绕过同一授权。

本轮正常模型请求为固定官方Chat Completions JSON，经锁定HTTPX2直接受限发送；LangSmith通过锁定SDK序列化到内存并验证白名单后发送。没有OpenAI SDK自动重试或自动trace wrapper。单次请求/响应限制16KiB/128KiB，HTTP层无环境代理、重定向或重试；完整body读取受timeout约束，DB提交后再次检查截止与取消。420秒是有效HTTP运行期限，数据库失败保存/客户端关闭另受既有有界连接/语句超时约束，不保证进程精确420秒退出。原Pro协议及LangSmith既有trace回读已有指定范围证据，不能据此证明新Flash配置、恢复流程或全部后端行为；Flash 本轮结果及最终内容诊断缺口见上述执行记录；完整成功链路仍需新的有界执行，不复用已消耗批准。

回读诊断：CLI的trace_code为固定分类；trace_readback_code严格核对业务DTO，仅允许平台返回的根层级metadata.ls_run_depth=int0，出站extra规则仍不变。2xx null明确失败而非按404重试。初次失败可继续只读核对已有Run，无需重跑模型或重新上传；参考[真实误判修复](evidence/m0-01-live/trace-diagnosis.md)。

模型授权：当前live仅接受m0-normal-1-v2合同，必须显式model_profile（request_model/accepted_response_model/version_scope/thinking/reasoning_effort），且逐响应核验报告模型。当前仅支持version_scope=floating_alias、accepted_response_model=deepseek-flash（2026-09-15 用户决定；旧名 deepseek-v4-flash 对应的模型已由供应商退役。`deepseek-flash` 是浮动别名，名称校验只能证明「是当前 Flash」，不能证明代次未变；与冻结校准比较前须另经 `/models` 元数据核对。批准合同必须声明 `models_metadata_sha256`，即所批准的官方 `/models` 快照摘要，缺失或非 64 位小写十六进制一律拒绝，并由 claim() 写入可读列 m0_live_once.models_metadata_sha256；缺该列的旧 lab schema 同样拒绝，须重建），拒绝无法证明的fixed_weights批准。**既有批准合同文件须重发**：`live.py` 对 `contract["model_profile"]` 做整字典相等比较，任何仍写旧 `request_model`/`accepted_response_model` 的合同会直接得到 `LIVE_MODEL_PROFILE_MISMATCH`；旧v1文件不可自动迁移，原实验不重跑。参见[审查修复](evidence/m0-01-live/pr-review-closure.md)。
批准合同v2还需runtime={python,implementation}，明确完整Python版本（包括patch）及CPython实现。入口在claim前核对实际运行环境与锁定依赖闭包（含当前平台marker和binary extra）；旧/缺失依赖或Python错配固定拒绝。此核对不自动安装环境，也不承诺检测伪造distribution元数据或被篡改的二进制。
撰写 prompt 与 tool description：分层、revision 生成与 bump 条件见 [C3 第 5 节「指令分层与版本」](design/technical-proposal-2026-09-07.md)，模型可见的工具描述必填项与禁止项见同文件第 8 节；按当前模型官方特性的撰写规则（排列顺序、措辞、`cannot_prove` 写法、实现前检查清单）见 [DeepSeek V4.1 Flash 设计参考](design/deepseek-flash-prompt-tool-reference.md)。改动送模文字前先读这两处；参考文档为日期绑定，供应商变更时重核。

错误审计：显式本地setup还会创建m0_live_diagnostics，与m0_live_once通过experiment_id关联；业务/outbox与business_code同事务，trace状态与trace_code同事务。原实验行不改写，无诊断行代表历史未记录；连接不可用时不能声称错误码已落盘，需保留CLI固定分类。本次不向生产数据库安装或迁移。

最终内容诊断：`LIVE_FINAL_JSON_INVALID` 表示最终文本不是可解析 JSON；`LIVE_FINAL_SCHEMA_MISMATCH` 表示非对象或字段集合不符；`LIVE_FINAL_TARGET_MISMATCH` / `LIVE_FINAL_EVIDENCE_MISMATCH` 区分对应值错配。仅保存固定代码，不导出正文；原历史 LIVE_PROTOCOL_FAILED 不追溯重分类。

### 本轮真实软件环境与上游基线

2026-09-09已固定并实际部署OTel Demo 2.0.2，HolmesGPT固定上游源码/独立锁依赖运行；[环境复现与保留路径](evidence/m0-real-environment/reproduce.md)、[当前总任务](tasks/2026-09-09-m0-real-investigation.md)。专属Colima profile和运行数据属于production-ops-agent-m0-environment原工作区；合入代码不自动搬移其tmp/VM/数据库，不从其他worktree盲目启停同名服务。原PG仍属于production-ops-agent-m0-01。真实模型/故障仅按当前实验合同执行，产品Agent仍只读；安装/开发检查不证明调查正确。

### F11 U2 有界实验工具（r1/L3）

入口：`.venv/bin/python -m scripts.f11_u2_harness --help`。仅供工程师在已协调的
`kind-opspilot-m1 / otel-demo` 实验环境使用；本次实现只做离线测试，尚无真实运行证据。
原始响应、完整模板、时间线和占用记录默认写入由 `git rev-parse --git-common-dir` 定位的主仓库 `tmp/lab-ledgers/`，可用绝对路径 `OPSPILOT_LAB_LEDGERS` 覆盖；占用、guard、`fault-active.json` 在所有 worktree 间共享。摘要按 UTC 时间／区间下界、上界及来源稳定合并发布与故障事件，保留原始时间界限；原始 ledger 不进仓库。
所有外部调用设超时；Prometheus 沿用产品 30,720 字节响应保护、120 秒租约及 5 秒提交余量。

全局参数放子命令前：`--holder <持有人> --batch <批次> [--dry-run]`。
`--dry-run` 跳过全部 kubectl、flagd、Prometheus、数据库调用和写盘，打印动作。
下列命令中的 `--run <轮次>` 是目录名（字母、数字、下划线、连字符），每轮使用新名字。

- `occupation claim --until <带时区的结束时间>`：原子预约；`occupation show` 查询；
  `occupation release` 仅原持有人及批次释放。过期记录也不自动抢占；有运行中操作或待恢复故障时拒绝释放。
  进程被 kill 后留下的 `.active-*.json` 须先核查其中 PID 已退出，再由协调者清理；不自动猜测会话已结束。
- `release --run <轮次> --release-id <唯一标识>`：读取 checkout 当前 Deployment、RS、Pod/digest，
  用 `OPSPILOT_U2_RELEASE_ID` 环境变量 patch 触发真实配置滚动发布。仅记录 patch 成功回执为 R，
  保留请求前后 UTC 界限；不重建 chart。同一个轮次拒绝重复发布。
  每个获准开跑的轮次在任何外呼前，将批次、轮次、持有人和 UTC 开始时间追加到共享 `run-starts.jsonl`；日志带前项哈希并同步落盘，后续命令复用原开始记录，失败发布也须换新轮次名，不覆盖原记录。
- `watch --run <轮次> --seconds 600`：有界轮询 Kubernetes 对象及事件，保存 RS/Pod UID、digest、
  新 Pod Ready 源时间和旧 Pod 消失的观测上下界。完成后补齐 after 身份；超时／并发模板更改报错。
  RS/Pod/Event 列表请求另存起止界限；消失下界取上轮请求开始，上界取本轮响应结束。
  可与故障调度并行运行，避免把 Ready 当作 R。
- `fault --run <轮次> --offset 300 --duration 180 --flagd-url http://127.0.0.1:<已转发端口> --method Int`：
  默认 `paymentFailure: off → 100%`。在 R+offset 发出注入，确认 flagd 返回目标 variant 后维持 duration 秒再恢复。
  method 按实际 flag 值类型选 `Boolean/String/Int/Float/Object`，不猜类型。
  flagd HTTP/JSON v1 协议依据[上游 README](https://github.com/open-feature/flagd/blob/main/README.md)。
  端口转发须在协调后的真实运行阶段准备；工具不会启动转发或接触集群外环境。
  ConfigMap 使用 resourceVersion 和原内容比较保护，恢复前核对本轮注入内容；一次仅允许一个故障。
  若恢复时已读到原配置，仍用 CAS 写入唯一恢复标记并核验 resourceVersion 推进，阻止超时注入晚到提交；
  恢复写入或核验失败时保留恢复输入。
  `finally` 尝试恢复；kill／恢复失败会保留 `fault-active.json`，用
  `restore --run <轮次> --flagd-url <同一地址> --method <同一类型>` 显式恢复。
  日志区分计划、配置回执、flagd variant 首次确认（带上下界）、业务实际起病（待请求/span 证据核对）。
  **ad flag 已由 lead 在集群 `flagd-config` 的 `demo.flagd.json` 中确认是 `adFailure`**；显式传
  `--flag adFailure --normal <正常variant> --variant <故障variant>`，运行时仍核对 flag、variant 和起始状态。
  flag 名确认不代表 checkout 流量不受影响，“无关故障”场景仍需独立核验。
- `register --run <轮次> --registry <身份文件> --resource-uid <键> --profile <路径> --minimum 1200`：watch 补齐发布身份后，通过 `register_target`／`ReleaseStore.record_release` 写入 `OPSPILOT_LAB_DSN` 指定库；不迁移、不授权。重复登记交产品幂等处理，`registration.json` 保存最新回执和原冻结 R／deadline，每次事件规范 JSON、profile 原文、回执另存 `registration-attempts/`。按 lead 裁决 A，入库传 `canonical_content(profile)`，revision 按产品计算；原文另存轮次目录，并在回执记录 `profile_original_sha256`。可选 PG 验证：`M1_DURABLE_POSTGRES=1 .venv/bin/python -m pytest tests/test_f11_u2_register_postgres.py`，只用自建 initdb 临时库；缺少环境前提则跳过，绝不连接 55561。（该测试已在 2026-11-18 测试精简中删除，见 docs/tasks/2026-11-18-test-suite-slim.md）
- `context --run <轮次> --registry <当前注册表路径> --resource-uid <注册表键> --minimum 1200`：
  先完成 watch；从注册表（也可用 `OPSPILOT_TARGET_IDENTITIES`）与只读数据库 SELECT 获取五项身份并严格比对，
  再核对 kube-system UID、实际 namespace/Deployment 和 integration 标签／OTel 属性。
  lead 已核实的开发路径示例：`--registry tmp/184-step3/targets.json --resource-uid m0-otel-20260909`；
  这里只记录示例路径与条目名，不复制文件内容，运行时仍须完整比对。
  `resource_uid` 保留注册表键，Deployment UID 单独存证。profile 默认 checkout 当前文件，必须与数据库冻结内容／完整哈希一致。
  显式设置 `OPSPILOT_LAB_DSN`；不迁移、不写数据库、取不到即报错。A 取身份齐备后的当前 DB 时间，记录 DB/host 时差界限，拒绝未来 R。
  `context.json` 中的 policy 只是满足纯函数 DTO 的 **UNAPPROVED 实验壳**；不得交给 Controller 或复制进正式清单。
- `collect --run <轮次>`：先在调用 shell 中 `set -a; source tmp/m1-kind-lab/prometheus-lab.env; set +a`，
  并设置 `OPSPILOT_LAB_DSN`；仅读取 lab 账号环境变量，不打印环境或认证头，不回退使用 Observer 账号。
  首采 A+I，之后提交 DB 时间+I；实际轮询／排队和查询耗时自然计入。
  每轮同一 DB 时间 T，复用产品 `build_release_query_plan` 串行 mapping/context→UID→after；
  仅经 `PrometheusReadOnlySource.instant_vector` 查询。保存逐响应原始字节、SHA-256、计划及耗时。
  达到 profile 次数上限／绝对 deadline 停止，非采纳证据停止采集并保留缺口；不隐式重开预算或续采。
  采集开始的 `capture-start.json` 冻结 HEAD、相关源码哈希与工作区差异；
  `code-snapshots/capture/` 保存 harness、kind_lab、产品 Python 源码和依赖声明／锁文件的确切字节。
- `fold --run <轮次> --minimum 600 1200 1500 --scenario <场景> --truth <真值JSON路径>`：
  不访问集群／数据库／Prometheus；按原始字节重新计算 `evaluate_release_sample`，
  用产品 `advance_release_window` 推进各候选 M，记录样本 outcome/reason、缺口、unknown、预算和终态时间。
  未采满且未达终态标 `unknown/CAPTURE_INCOMPLETE`，不假装已经到达 deadline。
  摘要的采集版本读取冻结记录，折叠版本另记 `fold_code` 与 `code-snapshots/fold/<本次ID>/`；
  旧 ledger 缺少采集版本时标 `capture_code_status=unavailable`，不借折叠版本补填。
  调度／采纳外围规则在脚本中标注 PR-2 合同行号（433–464、619、625–632、r7:39），窗口算法没有重写。
  输出 `tmp/lab-ledgers/<轮次>/summary.json` 及 stdout JSON；truth 必须包含独立核查的真值与失败分类，
  不能把注入计划当实际起病。场景：`healthy/immediate/delayed-5m/delayed-15m/unrelated/boundary/probe`。
- `--batch <批次> --holder <持有人> abort --run <轮次> --reason <中止原因> --scenario <场景>`：为已开始但未生成摘要的轮次写显式 `aborted` 摘要，保存原因及现有工件哈希，不要求 context、不伪造产品结论。摘要冻结与同轮在途操作互斥；冻结后拒绝继续采集或注入，仍允许 `restore`。
- `--batch <批次> aggregate <逐轮summary.json>... [--output <路径>]`：函数 `aggregate_summaries(..., batch=...)` 默认冻结
  `docs/evidence/f11-u2-calibration/summary.json`，以 `run_format: "compact-v1"` 保存全部传入成功／失败轮的紧凑摘要、场景数量；逐轮完整 summary 留在 ledger，汇总仅以其确切字节的 SHA-256、字节数及路径绑定，不嵌入原文。
  从批次日志推导全部应有轮次，传入集合有缺失、多余、重复或开始记录绑定不符均拒绝；无正常摘要的失败轮必须先显式 `abort`。汇总绑定日志前缀字节数、哈希及开始记录，单独统计 aborted 数量；拒绝覆盖旧摘要，不能靠事后 fold 补造未记录的开始。本步不生成真实证据。

离线测试：`UV_CACHE_DIR=$PWD/tmp/uv-cache .venv/bin/python -m pytest tests/test_f11_u2_harness.py`。（该测试已在 2026-11-18 测试精简中删除，见 docs/tasks/2026-11-18-test-suite-slim.md）
工具输出不构成正式校准批准；五类各三次、健康备用预算、非预期 unknown 比例、
checkout 流量不受 ad 故障影响及临近健康终结边界仍需真实实验与独立真值审查。

### F3 竞争原因场景驱动（PR-3a）

入口：`.venv/bin/python -m scripts.f3_competing_scenario --help`；合同见 [PR-3a 预审](tasks/2026-10-22-f3-pr3a-contract.md)。仅供工程师在已协调的 kind 实验环境跑 F3 第 5 步：发布 checkout（只改一个环境变量，复用 F11 U2 harness 的 `publish`），R+420 s 开 `paymentFailure: off → 100%` 维持 1800 s（harness `scheduled_fault`，`finally` 自动恢复），告警建事故后经工作台控制入口发一条只陈述部署与时间的追问。不调用 harness 的 `register`、`webhook`，不写 F11 批次日志；ledger 在共享 `tmp/lab-ledgers/f3-competing-cause/<run>/`（`plan.json`、`release.json`、`fault.jsonl`、`follow-up.json`、`summary.json`），不入库。冻结的 rubric 与评测侧答案在 `docs/testing/f3-competing-cause-rubric.md`、`evals/f3/competing-cause/answer.json`，不进入模型输入或追问请求体。

- 离线自检：`plan` 打印计划与冻结文件 sha256；`--dry-run preflight`、`--dry-run run ...` 不做任何外部调用、不写盘。
- 环境：`F3_LAB_UI_USER`、`F3_LAB_UI_PASSWORD`（工作台 Basic Auth）、`F3_LAB_DSN`（只读查询事故与发布观察），lab Prometheus 账号按上节 `prometheus-lab.env`。凭据不打印、不写 ledger。
- 前提（任一不过则退出码 3，原因码互不相同）：已 `occupation claim`、无 `fault-active.json`、flagd 全部 `off`、`ALERTS{alertname="CheckoutPlaceOrderErrorRatioHigh"}` 为空、该告警在 otel-demo/checkout 上没有未 closed 的事故、70 分钟内无其他 checkout 发布与 F11 发布观察、swap 余量 ≥ `--swap-min-free-mib`（默认 2048）。

运行顺序（D1-a，**先 web、后追问、再起 worker**）：

1. 起 web（`OPSPILOT_TOOL_PROFILE=otel-demo`，与稍后 worker 同一代码版本），不起 worker；准备 flagd 端口转发。
2. `--holder <持有人> --batch <批次> run --run <新名字> --web http://127.0.0.1:<端口> --flagd-url http://127.0.0.1:<转发端口> --flag-method <flag 实际类型>`。驱动发布、调度故障、轮询新告警事故，确认 Run 仍 `queued`、无 step、代际为 0 后，以 `expected_generation=0` 和幂等键发 `follow_up`。
3. stdout 出现 `{"event": "start_worker"}` 后再起 worker，第 1 轮即能在 `investigation_inputs` 看到追问。驱动继续等故障恢复，最后一行 `finished` 给出事故、Run、release id 与 ledger 路径。
4. 追问在 worker 领取后才发会被拒（`WORKER_ALREADY_CLAIMED`），驱动不重试；该次执行按 U4-a 照实记录，重跑须用户批准，且换新 `--run` 名、等过 70 分钟窗口。

### F3 覆盖缺口真实 Run（PR-2）

`scripts/m1_live_runner.py --f3-coverage` 在 Run 结束后用同一 DSN 只读读取验收投影的覆盖与截断字段，并经工作台路由渲染一次事故页，把 `#coverage-gaps` / `#collection-truncated` 是否出现写进 summary 的 `f3_coverage`；再加 `--f3-answer evals/f3/missing-source/answer.json` 时按冻结答案计算 U6 判定。工具后端用本机替身 `scripts/m1_otel_stub.py`（含发现工具的 `/api/v1/label/<label>/values`），缺源场景把 `OPSPILOT_OTEL_JAEGER_URL` 指向未监听的回环端口。命令与结果见 [证据](evidence/f3-step3-coverage/README.md)。

Web 创建 Run 时默认读取同一目标的已审核知识。`OPSPILOT_KNOWLEDGE_HINTS=off` 关闭读取；`OPSPILOT_KNOWLEDGE_MAX_AGE_SECONDS` 设置非负整数新鲜度阈值（默认 `2592000` 秒，即 30 天），超过阈值的知识仍提供并标为 stale。

F7 lab Prometheus 的宿主入口仍为 `http://127.0.0.1:19090`，由只读 nginx
鉴权代理占用 NodePort 30090；Prometheus 自身只保留 ClusterIP。代理认证
investigator、observer、lab，只允许 GET/HEAD 的查询白名单，collector 与 proxy
账号仅用于集群内上游。已有 auth 文件只补 proxy 密码，原角色 env 不失效。
`kind_lab.py up` 应用 Secret 与代理清单并等待就绪；本地只记录鉴权结果用
`.venv/bin/python -m scripts.f7_authz_probe`。

F14 第 1 步（#396，裁决 Q6）给代理加了 `holmes` 账号（固定版 HolmesGPT 基线专用，
不是产品角色）：只有它能对 `/api/v1/query`、`/api/v1/query_range` 发 POST 表单体
（`application/x-www-form-urlencoded`，≤64k，超出 413），其他账号仍只有 GET/HEAD 且不转发请求体；
`metadata`/`rules` 对所有账号仍是 403。代理只为 holmes 账号写访问日志（时间、账号、方法、路径、
状态、字节、耗时，不含头、参数和请求体）。旧 auth 文件只补缺的 proxy/holmes 密码；补了 holmes
之后，main 上旧版 `kind_lab.py` 读 auth 文件会以 `does not list exactly` 退出（设置了
`OPSPILOT_LAB_PROMETHEUS_*` 的路径不受影响），本分支合并前 lab 的 `up`/`proxy` 用本分支脚本。
`kind_lab.py proxy` 只重渲染并滚动代理（账号、各角色 env 文件、Secret），不升级 chart。
基线 harness 在 `scripts/holmes_baseline/`（`python -m scripts.holmes_baseline.run toolsets|pin|check-request|live`），
说明与证据见 [F14 上游对照任务记录](tasks/2026-10-27-m3-f14-upstream.md) 与 `docs/evidence/f14-holmes-baseline/`。审计冻结通过
`OPSPILOT_LAB_DSN=… .venv/bin/python -m scripts.f7_audit_rebuild <incident-id> --out <目录>/summary.json`
在只读快照事务中执行，输出计数与哈希，不导出原始 payload。
