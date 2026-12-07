# OpsPilot — Read-only Operations Investigator

English | [简体中文](README.zh-CN.md)

OpsPilot is an AI agent that investigates Kubernetes incidents and post-release regressions. It picks up an Alertmanager alert, queries metrics, traces, logs, Kubernetes objects and databases through a read-only gateway, and publishes a root-cause report in which every claim cites the query that produced it. It is designed, built and operated to production standards: crash-safe durable execution, human control that always wins, and an independent recovery observer with no model in it.

[![OpsPilot rules out two hypotheses with trace evidence, then reports the root cause Deployment otel-demo/payment 1 min 43 s after the alert](docs/assets/promo/opspilot-promo-loop.gif)](https://github.com/user-attachments/assets/dcbc0f35-e940-4afe-8495-aeac3e8a3395)

*12-second loop. [Watch the 57-second overview](https://github.com/user-attachments/assets/dcbc0f35-e940-4afe-8495-aeac3e8a3395).*

| Benchmark | OpsPilot | Reference |
|---|---|---|
| HolmesGPT's own public eval suite (57 questions × 3, same model and judge) | **163/171** | HolmesGPT 162/171 |
| Cloud-OpsBench (100-case stratified sample, deterministic scorer) | **JRA 0.96** | benchmark's reference agent, same model: 0.89 |
| Head-to-head vs HolmesGPT (6 holdout scenarios × 3 attempts, same cluster, faults, model, budgets) | **all 3 attempts passed on 3 of 6**; 77.8% of attempts | HolmesGPT: 1 of 6; 50% |
| SREGym Lite diagnosis (17 live-fault problems × 3) | **43/51** | |
| ITBench SRE live (fault injected into a fresh deployment, investigation starts from the alert) | **14 of 22** scenarios with a successful fault injection root-caused | |
| ITBench-Lite SRE (35 scenarios × 3, official evaluator) | **82/105** pass@1 | |

Built by orchestrating AI coding, testing and review agents under contract-first acceptance gates; a feature is marked passing only when every acceptance step has recorded evidence.

[Results and evidence](#results) · [Portfolio walkthrough](docs/portfolio/README.md) · [Architecture](docs/portfolio/architecture.md) · [Install](#install-with-docker-compose)

## Engineering highlights

- **Durable execution.** Every model round and tool result is committed to PostgreSQL before the next step, and the committed rows are the only recovery authority ([ADR-0003](docs/adr/0003-business-state-recovery-authority.md)). Leases, execution epochs and control generations fence every write, so a late worker can never overwrite newer work. A worker killed with `kill -9` at any point (model call in flight, response just committed, tool calls in flight) is replaced and the same Run resumes from its rows ([evidence](docs/evidence/f2-kill-resume-live/README.md)).
- **Read-only tool gateway.** The model gets tool names, never a shell or a client. Up to 66 tools across Prometheus, Jaeger, Kubernetes, Elasticsearch/OpenSearch, Loki, VictoriaLogs, SQL, MongoDB, Redis/Valkey, Kafka, Argo CD and Helm all pass through `ReadOnlyToolExecutor`, which owns target scope, time windows, budgets, result-size limits, pause checks and credential redaction. Model-written SQL is limited to a single read statement on a read-only account whose privileges are self-audited after every connect, inside a read-only transaction that is always rolled back where the engine supports it. A 136/136 authorization probe confirms the read-only path ([evidence](docs/evidence/f7-authz-probe/run.md)).
- **Citation-validated reports.** Facts, hypotheses, rejected hypotheses, counter-evidence and gaps are separate kinds, each citing evidence ids. A deterministic validator checks every citation against what the Run actually observed before the report publishes; a failing report gets one itemized retry. Outcomes are `supported`, `partial` or `inconclusive`, and a Run that cannot finish hands off to a human with a reason code.
- **Independent recovery observer.** A separate process with its own read-only Prometheus account and no model records `recovery_confirmed` only after a sustained healthy window on a versioned health profile.
- **Workbench with chat and steering.** Live investigation view over server-sent events, a Chat panel that answers from the incident record, messages that reach the running investigation on its next round, and pause, cancel, take over, close and reopen as fenced, audited control actions.
- **Reviewed postmortem knowledge.** The worker drafts a postmortem in which every claim cites evidence; it becomes knowledge for later investigations only after approval in the workbench, and approved entries can be revoked.
- **Release watching.** A version-change event opens an observation window; a delayed regression becomes an incident.
- **Operated like a service.** A 72-hour soak on a digest-pinned release ran 33/33 scheduled fault and drill injections with `/readyz` at 100% for web and 99.95% for the worker ([evidence](docs/evidence/m3-soak-2026-11-07/README.md)). One-script Docker Compose install, plus digest-pinned upgrade and rollback with work in flight, on a freshly installed host ([evidence](docs/evidence/f9-final2-2026-11-11/README.md)). Containers run non-root with a read-only root filesystem and all capabilities dropped.
- **Observability.** Prometheus metrics and health endpoints on every runtime, self-alert rules for a missing worker and failing model calls, structured JSON logs, and OpenTelemetry trace export to LangSmith ([ADR-0006](docs/adr/0006-trace-evidence-and-backlog.md)).
- **Supply chain.** CI pins every GitHub Action by commit SHA and every service image by digest, verifies downloaded binaries by sha256, scans all branch history for secrets with gitleaks, and runs with least-privilege workflow permissions; releases publish to GHCR with build provenance.
- **Evaluation through the real product path.** Drivers for five public benchmarks (HolmesGPT evals, Cloud-OpsBench, SREGym, ITBench live, ITBench-Lite) send each case through the product's own intake, worker, PostgreSQL and read-only tools, and every run leaves a frozen `summary.json`. Head-to-head scoring is veto-first: deterministic checks run before any LLM judge.

## What it does

- **Investigates.** An Alertmanager alert opens an incident. When the alert matches a configured target, an investigation Run starts; otherwise the incident is handed to a human. The model gathers evidence through read-only, target-scoped tools, keeps competing hypotheses, and publishes a report that separates facts, hypotheses and gaps. When evidence is missing it says so, or hands the incident to a human, instead of guessing.
- **Works with a human.** In the workbench an operator reads the report, asks follow-up questions (each opens a new Run), pauses investigation globally or per target, and closes or reopens incidents. Human control always takes precedence over the agent.
- **Observes recovery independently.** After a human has handled an incident, or automatically after a qualifying conclusion, a separate Observer process with its own read-only Prometheus account samples service health and records whether the service recovered. It never performs a recovery action.
- **Drafts reviewed postmortems.** The worker drafts a postmortem from the incident record; it becomes knowledge for later investigations only after a human approves it in the workbench.
- **Watches releases.** A version-change event starts an observation window; a delayed regression becomes an incident. OpsPilot never approves, blocks or executes a release.

Data sources, all read-only: Prometheus and Jaeger; with the `otel-demo-ext` tool profile also Kubernetes objects, Pod logs and Pod/node usage, Elasticsearch/OpenSearch, Loki, VictoriaLogs, SQL databases (PostgreSQL, MySQL/MariaDB, ClickHouse, SQL Server), MongoDB, Redis/Valkey, Kafka, Argo CD applications and Helm releases.

What it will not do is fixed in [PRODUCT-CONSTRAINTS.md](PRODUCT-CONSTRAINTS.md): no production writes, no release gates, no execution of recovery steps.

### One incident in the workbench

Screenshots from one run on 2026-11-27 on the OpenTelemetry Demo on Kubernetes (kind), with the `paymentFailure` fault injected ([evidence](docs/evidence/workbench-live-2026-11-27/README.md)). The alert fired at 04:23:04 UTC, the report was published at 04:24:47 with the root cause `Deployment otel-demo/payment`, the Observer confirmed recovery at 04:44:55, and the postmortem draft was approved in the workbench under the `operator` account at 04:48:39.

| Investigating | Report |
|---|---|
| ![Live investigation: evidence collected so far](docs/assets/workbench/investigating.png) | ![Published report: conclusion, root cause and cited evidence](docs/assets/workbench/report.png) |
| **Recovery watch** | **Postmortem review** |
| ![Investigation log and the independent recovery watch](docs/assets/workbench/recovery-watch.png) | ![Postmortem draft: flagged statements and the reviewer's decision](docs/assets/workbench/postmortem-review.png) |

## Results

Every benchmark case runs through the product itself with a real model (DeepSeek `deepseek-flash`); every trial counts, and a trial without a report scores 0.

| Benchmark | Setup | OpsPilot | Reference | Evidence |
|---|---|---|---|---|
| HolmesGPT public evals | 57 questions × 3 trials, same model and judge | **163/171** (95.3%) | HolmesGPT 162/171 | [run](docs/evidence/rental-2026-11-23/full/run.md) |
| Cloud-OpsBench (754 snapshot-based K8s root-cause cases) | stratified 100-case sample, the benchmark's deterministic scorer | **JRA 0.96** | the benchmark's bundled ReAct agent, same model: 0.89 | [OpsPilot](docs/evidence/cloudopsbench-r20261126/opspilot/summary.json), [reference](docs/evidence/cloudopsbench-r20261126/control/summary.json) |
| Head-to-head vs HolmesGPT | 6 holdout scenarios written after code freeze × 3 attempts; same cluster, faults, model, read-only proxy and budgets | **all 3 attempts passed on 3 of 6**; 77.8% of attempts | HolmesGPT: 1 of 6; 50% of attempts | [results](docs/results/f1-same-condition-comparison-2026-11.md) |
| SREGym Lite, diagnosis | 17 live-fault problems × 3 trials | **43/51** (84.3%) | | [scores](docs/evidence/rental-2026-11-20/full/sregym/sregym-lite-full/scores.json) |
| ITBench SRE, live | fault injected into a fresh deployment, investigation starts from the alert | **14 of 22** scenarios with a successful fault injection root-caused | | [run](docs/evidence/itbench-live-full-1125/run.md) |
| ITBench-Lite SRE | 35 offline-snapshot scenarios × 3 trials, official evaluator | **82/105** root-cause pass@1 | | [run](docs/evidence/itbench-lite-sre-lite-full-r3/run.md) |

Operations:

- **72-hour soak** on a digest-pinned release: 33/33 scheduled injections, including a worker kill and a model egress cut; `/readyz` 100% for web and 99.95% for the worker ([evidence](docs/evidence/m3-soak-2026-11-07/README.md)).
- **`kill -9` resume**: the worker killed at three points of a live Run, each time resumed on the same Run from committed rows ([evidence](docs/evidence/f2-kill-resume-live/README.md)).
- **Clean-host delivery**: install, a full incident from alert to archive, a worker kill, and digest-pinned upgrade, rollback and re-upgrade with work in flight on a freshly installed host ([install](docs/evidence/f9-final-clean-host-2026-11-11/README.md), [incident and worker kill](docs/evidence/f9-steps-2-4-2026-11-10/README.md), [upgrade and rollback](docs/evidence/f9-final2-2026-11-11/README.md)).
- **Releases** are tagged and published to GHCR by the release workflow. The latest is `v0.1.2` (2026-11-27 UTC, digest `sha256:c4a6b4a72011b6a0ecd5efb44454cd0d192cf3a391713e390cc0c0b450edfc32`).

The design is specified in the [C3 technical design](docs/design/technical-proposal-2026-09-07.md) and the [ADRs](docs/adr/); acceptance steps live in [feature_list.json](feature_list.json). Internal process documents are written in Chinese; where this README and the Chinese contract documents ([SPEC.md](SPEC.md), [PRODUCT-CONSTRAINTS.md](PRODUCT-CONSTRAINTS.md), C3, task records) disagree, the Chinese contract documents are authoritative.

For a guided tour, start at the [portfolio walkthrough](docs/portfolio/README.md).

## Install with Docker Compose

The install runs on the control side: one Linux host running PostgreSQL, the web workbench, the worker (investigator) and the Observer, each as its own container from one product image. The workbench is published on `127.0.0.1` only; PostgreSQL publishes no port.

You need a Linux host with Docker Engine and the Compose v2 plugin, `bash`, `python3` (standard library only, used to hash the generated credentials) and this repository checked out. Run everything as a dedicated **non-root** user that can use Docker; `install.sh` refuses to run as root. macOS with colima works for development only.

On an image that only allows root logins, create that user as root and continue from its login shell; it needs no sudo (to run the pinned OpenTelemetry Demo environment on the same host, follow [that section](#the-opentelemetry-demo-environment-on-the-same-host) instead, which also installs Docker):

```sh
adduser --disabled-password --gecos "" opspilot
usermod -aG docker opspilot
su - opspilot
```

### 1. Install

```sh
git clone https://github.com/kevinWangSheng/production-ops-agent.git
cd production-ops-agent
deploy/compose/install.sh install
```

This builds the image `opspilot:local` from the checkout, generates every password and token once, migrates the database, creates the four runtime database logins and starts the web workbench. Secrets go to `${XDG_CONFIG_HOME:-$HOME/.config}/opspilot` (outside the repository, mode 0600; set `OPSPILOT_SECRETS_DIR` to choose another directory). The steps below refer to that directory as `$SECRETS` and to the workbench port as `$PORT`:

```sh
SECRETS="${OPSPILOT_SECRETS_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/opspilot}"
PORT="${OPSPILOT_WEB_HOST_PORT:-18080}"
```

If you installed with a custom `OPSPILOT_SECRETS_DIR`, export it again in this shell, or set `SECRETS` to the directory `install.sh install` printed (its last lines say where `ui_password` and the Alertmanager token are). Likewise, if you installed with a custom `OPSPILOT_WEB_HOST_PORT`, export it again or read it from `$SECRETS/install.env`, which remembers the port (the installer also prints the workbench URL).

Re-running `install` is safe: it never regenerates a password. No secret is printed.

### 2. Log in to the workbench

```sh
cat "$SECRETS/ui_password"
```

Open `http://127.0.0.1:$PORT` and log in as user `operator` with that password. From another machine, use an SSH tunnel with the same local port (the allowed origins follow `OPSPILOT_WEB_HOST_PORT`):

```sh
ssh -L "$PORT:127.0.0.1:$PORT" <user>@<control-host>
```

### 3. Configure the worker and the Observer

The worker needs the model key; the Observer needs its own read-only Prometheus account. Both files already exist as comment-only placeholders. Edit them with an editor rather than `echo`, so the key does not land in shell history:

```sh
${EDITOR:-vi} "$SECRETS/worker_env"
${EDITOR:-vi} "$SECRETS/observer_env"
```

Add these as active lines (no leading `#`); a file with only comments is refused by the next `upgrade`.

`worker_env`:

```text
DEEPSEEK_API_KEY=<your DeepSeek API key>
```

`observer_env` (username and password, or one `OPSPILOT_OBSERVER_PROMETHEUS_TOKEN=<token>` line instead):

```text
OPSPILOT_OBSERVER_PROMETHEUS_USERNAME=<read-only user>
OPSPILOT_OBSERVER_PROMETHEUS_PASSWORD=<password>
```

### 4. Start the worker and the Observer

```sh
OPSPILOT_START_AGENT=1 \
OPSPILOT_OBSERVER_PROMETHEUS_URL=http://<prometheus-host>:<port> \
  deploy/compose/install.sh upgrade
```

Before any Docker call the installer checks that `worker_env` has a non-empty `DEEPSEEK_API_KEY` and that the URL is http(s); otherwise it refuses and changes nothing. The upgrade stops all runtimes, migrates, checks the database logins and starts web, worker and Observer. Both settings are remembered in `install.env`, so later runs need only `deploy/compose/install.sh upgrade`. The Prometheus URL must be reachable from the Observer container.

Check that all three runtimes are healthy (each container's healthcheck reads its own `/readyz` health listener on container port 9464):

```sh
deploy/compose/install.sh compose ps
deploy/compose/install.sh compose logs worker
```

Every container's log is rotated at 50 MB × 5 files (`x-logging` in `deploy/compose/compose.yaml`). This default overrides any other log driver configured on the Docker daemon; to use your own driver, remove `x-logging` and its `logging:` references from `compose.yaml`.

### 5. Route alerts to a target and send them

`$SECRETS/target_identities.json` starts as `{}`: every alert is then handed to a human without a Run. To let matching alerts open a Run, add an entry keyed by the target id. With the default tool profile `fixture`, the worker knows only the target `checkout-prod` and investigates a fixed sample data set, not your live system; any other key makes the Run's tool calls fail with `TARGET_NOT_REGISTERED`.

```json
{
  "checkout-prod": {
    "integration_id": "fixture",
    "cluster_uid": "fixture-cluster",
    "namespace": "otel-demo",
    "workload": "checkout",
    "health_profile_id": "otel-demo-checkout",
    "match": {"version": 1, "labels": {"alertname": "<your alert name>"}}
  }
}
```

After editing, recreate the web container (a plain `restart` keeps the old file):

```sh
deploy/compose/install.sh compose up -d --force-recreate web
```

Alerts arrive at `POST http://127.0.0.1:$PORT/intake/alertmanager` with the bearer token in `$SECRETS/alertmanager_token`. An Alertmanager on the same host can use a receiver like this:

```yaml
receivers:
  - name: opspilot
    webhook_configs:
      # replace 18080 if you changed OPSPILOT_WEB_HOST_PORT
      - url: http://127.0.0.1:18080/intake/alertmanager
        http_config:
          authorization:
            type: Bearer
            credentials_file: /path/to/alertmanager_token
```

The incident, the Run and its report then appear in the workbench ([recorded install run](docs/evidence/f9-393-installed-investigation/README.md)).

The `otel-demo` tool profile (`OPSPILOT_TOOL_PROFILE=otel-demo`, plus the `OPSPILOT_OTEL_*` endpoints and credentials in `worker_env`) reads a pinned OpenTelemetry Demo environment instead of the fixture.

### The OpenTelemetry Demo environment on the same host

To try OpsPilot against the pinned OpenTelemetry Demo environment (a kind cluster running the OpenTelemetry Demo, its Prometheus, Jaeger and an Alertmanager) on one clean Ubuntu 24.04 x86_64 host, run this instead of steps 1-5. As root:

```sh
adduser --disabled-password --gecos "" opspilot
su - opspilot -c 'git clone https://github.com/kevinWangSheng/production-ops-agent.git'
/home/opspilot/production-ops-agent/scripts/kind_lab/install_linux.sh --user opspilot
su - opspilot
```

`install_linux.sh` installs pinned Docker Engine, kind, kubectl and helm, adds `opspilot` to the `docker` group and starts the environment as that user (about 5 minutes; it ends with a health report). Then, as `opspilot`:

```sh
cd production-ops-agent
python3 scripts/kind_lab.py control-secrets
${EDITOR:-vi} ~/.config/opspilot/worker_env      # add DEEPSEEK_API_KEY=<your key>
OPSPILOT_START_AGENT=1 deploy/compose/install.sh install
python3 scripts/kind_lab.py control-secrets      # again: gives the worker the cluster CA
python3 scripts/kind_lab.py connect-control --project opspilot
```

`control-secrets` fills the secrets directory before the first install: the lab's Alertmanager token as `alertmanager_token` (so the workbench accepts the lab's alerts), the lab's Prometheus and Jaeger addresses and read-only accounts in `worker_env` and `observer_env`, the lab target `m0-otel-20260909` in `target_identities.json`, and `install.env` with the `otel-demo` profile, the Observer's Prometheus URL and workbench port `18090` (the lab frontend holds 18080). It never overwrites a value already there and prints no secret; if `install.sh install` already generated its own token, it stops and says how to give the lab that token instead. The second `control-secrets` run, after `install.sh install`, is needed for the Kubernetes tools: the installer creates the worker without the lab's cluster CA, and this run recreates the worker with the CA mounted (it changes nothing else). `connect-control` joins the three runtime containers to the lab's `kind` network. After every `install.sh upgrade`, run both again in the same order. The workbench is then at `http://127.0.0.1:18090`, and `python3 scripts/kind_lab.py fault inject --experiment-id <id>` makes the lab's checkout alert fire after about 5-7 minutes (`fault restore --experiment-id <id>` undoes it).

Trace export in this layout: `OPSPILOT_TRACE=lab` does not work here. That mode requires every data-source address to be loopback, `localhost` or an in-cluster `*.svc` name, and the worker here reaches Prometheus, Jaeger and the cluster API through the kind node container's address, so it logs `trace export disabled at startup: PROMETHEUS_NOT_LAB,JAEGER_NOT_LAB,KUBERNETES_NOT_LAB` and sends nothing. Use `OPSPILOT_TRACE=outbox` instead ([installer settings](#installer-settings)): it has no data-source check and sends only ids, versions, token counts and fixed codes, not the model inputs and outputs and tool views that `lab` mode exports.

### Installer settings

Set these as environment variables on `install`, `upgrade`, `uninstall` or `compose`. The values used are saved in `<secrets dir>/install.env` and reused by later runs unless you set them again (`OPSPILOT_SECRETS_DIR` itself is recorded under `${XDG_STATE_HOME:-~/.local/state}/opspilot/installs/<project>`).

| Name | Default | What it does |
|---|---|---|
| `OPSPILOT_SECRETS_DIR` | the directory this project was installed with, else `${XDG_CONFIG_HOME:-$HOME/.config}/opspilot` | Secrets and settings, outside the repository. A different directory for a project whose database volume exists is refused. |
| `OPSPILOT_PROJECT` | `$COMPOSE_PROJECT_NAME`, else `opspilot` | Compose project name (lowercase letters, digits, `-`, `_`); one install per name. |
| `OPSPILOT_WEB_HOST_PORT` | `18080` | Workbench port on `127.0.0.1`; the allowed origins follow it. |
| `OPSPILOT_IMAGE` | `opspilot:local` | Product image. The default is built from the checkout; anything else is pulled and must be pinned by digest (`<name>@sha256:<64 hex>`). |
| `OPSPILOT_TOOL_PROFILE` | `fixture` | Worker tools: `fixture` (fixed sample data, target `checkout-prod`) or `otel-demo` (the pinned OpenTelemetry Demo lab). |
| `OPSPILOT_START_AGENT` | `0` | `1` also starts the worker and the Observer; refused before any Docker call unless `worker_env` has `DEEPSEEK_API_KEY` and the Prometheus URL is http(s). |
| `OPSPILOT_OBSERVER_PROMETHEUS_URL` | empty | The Observer's read-only Prometheus base URL; required when `OPSPILOT_START_AGENT=1`. |
| `OPSPILOT_TRACE` | `off` | Worker trace export: `off`, `lab` (synthetic lab only), or `outbox` (sends ids, versions, token counts and fixed codes from the trace outbox to LangSmith; only when `worker_env` has `LANGSMITH_API_KEY` and `LANGSMITH_PROJECT=opspilot-lab-*`, optional SaaS `LANGSMITH_ENDPOINT` and `LANGSMITH_WORKSPACE_ID`; otherwise nothing is sent and the worker's `/metrics` says why). |

### Upgrade, uninstall

```sh
git pull && deploy/compose/install.sh upgrade        # rebuild from the checkout; same secrets and data
deploy/compose/install.sh uninstall                  # remove containers; keep the database volume and secrets
deploy/compose/install.sh uninstall --purge-data     # also delete the database; asks you to type the project name
```

Upgrade order, image pinning (`OPSPILOT_IMAGE=<name>@sha256:<digest>`) and target identities: [deploy/compose/UPGRADE.md](deploy/compose/UPGRADE.md). All settings are listed at the top of [deploy/compose/install.sh](deploy/compose/install.sh).

## Further reading

1. [Portfolio walkthrough](docs/portfolio/README.md) — architecture, threat model, operations, upstream attribution and evaluation results.
2. [PRD.md](PRD.md) and [feature_list.json](feature_list.json) — user capabilities and acceptance steps.
3. [SPEC.md](SPEC.md) — scope, technology choices, implementation gates (Chinese).
4. [PRODUCT-CONSTRAINTS.md](PRODUCT-CONSTRAINTS.md) — runtime constraints on product code.
5. [Scope ADR](docs/adr/0001-readonly-investigation-boundary.md) — why production writes and release gates are excluded.
6. [ROADMAP.md](ROADMAP.md) — status table and work order (Chinese).
7. [Documentation guide](docs/README.md) and [development guide](docs/development.md) — sources of truth, running from source, tests (Chinese).
8. [M1 end-to-end demo](docs/demo/m1-end-to-end.md) — alert to investigation, recovery and postmortem on the OpenTelemetry Demo environment.

## License

OpsPilot is released under the [MIT License](LICENSE). Third-party material in the repository keeps its own license: the vendored DeepSeek tokenizer (MIT, `opspilot/tools/tokenizer/LICENSE`) and the HolmesGPT text excerpts (Apache-2.0, `third_party/holmesgpt/LICENSE`); see [upstream attribution](docs/portfolio/upstream-attribution.md) for what is copied and where.
