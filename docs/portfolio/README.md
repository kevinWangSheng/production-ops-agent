# Portfolio walkthrough

English | [简体中文](README.zh-CN.md)

A path through the project for a reviewer. Allow about 20 minutes. OpsPilot is an AI agent that investigates Kubernetes incidents through read-only tools and publishes root-cause reports in which every claim cites the query behind it. A separate process with no model confirms whether the service recovered. OpsPilot never executes production changes or remediation; recovery observation (read-only) can be authorized automatically after a qualifying conclusion, and everything else stays under human control. It is designed, built and operated to production standards.

A 57-second overview (English captions):

https://github.com/user-attachments/assets/dcbc0f35-e940-4afe-8495-aeac3e8a3395

## 1. What it is and what it refuses to do (3 min)

- [README](../../README.md): what it does, results and how to install.
- [PRODUCT-CONSTRAINTS.md](../../PRODUCT-CONSTRAINTS.md): the runtime rules. There are no production writes and no release gates; model-written queries run only inside registered read-only tools, which guarantee that nothing is written.
- [Architecture](architecture.md): the processes and what each one owns, and one incident's path through them.

## 2. One incident, end to end (5 min)

This incident ran on a freshly installed host. Both the OpenTelemetry Demo on Kubernetes (kind) and OpsPilot (via Compose) were installed with the repository's scripts ([install evidence](../evidence/f9-clean-install-2026-11-09/README.md)). Times are UTC on 2026-11-10. Each row below is a database record listed in [f9-steps-2-4 evidence, step 2](../evidence/f9-steps-2-4-2026-11-10/README.md#第-2-步一次事故从告警到归档):

| Time | What happened |
|---|---|
| 07:07 | The flagd fault `paymentFailure` is injected into the checkout path |
| 07:13 | Alertmanager fires `CheckoutPlaceOrderErrorRatioHigh`. OpsPilot opens an incident and a Run |
| 07:13–07:16 | 12 model rounds and 20 read-only Prometheus/Jaeger queries. The report is `supported` and the root cause matches the injected fault |
| 07:16 | Recovery observation is authorized automatically after the qualified conclusion |
| 07:19 | The fault is removed |
| 07:43 | The Observer records `recovery_confirmed` after a sustained healthy window, using its own account and no model |
| 07:45 | The worker drafts a postmortem for human review |
| 09:39 | The incident is closed in the workbench |

On the same host, the worker was killed in the middle of a Run and the Run resumed on the same incident (step 3), and the release image was upgraded, rolled back and upgraded again with work in flight (step 4).

A later run on 2026-11-27, on a fresh host installed the same way, went from alert to approved postmortem in the redesigned workbench; screenshots are in the [README](../../README.md#one-incident-in-the-workbench) and the records in [its evidence](../evidence/workbench-live-2026-11-27/README.md). A Chinese walkthrough of the flow, including knowledge approval, is in [docs/demo/m1-end-to-end.md](../demo/m1-end-to-end.md).

## 3. How good is it (5 min)

- [Benchmark results](../../README.md#results). Five public benchmarks, each run through the product's own intake, worker, PostgreSQL and read-only tools: 163/171 on HolmesGPT's own public eval suite (HolmesGPT 162/171, same model and judge); JRA 0.96 on a 100-case Cloud-OpsBench sample against 0.89 for the benchmark's reference agent on the same model; SREGym Lite 43/51; ITBench SRE live 14 of 22 scenarios with a successful fault injection; ITBench-Lite 82/105 pass@1.
- [Head-to-head with HolmesGPT](../results/f1-same-condition-comparison-2026-11.md). Same cluster, faults, model, read-only proxy and budgets for both systems, 3 attempts per scenario. On the 6 holdout scenarios written after code freeze, OpsPilot passed all 3 attempts on 3 of 6 against 1 of 6, and 77.8% of attempts against 50%. Scoring is veto-first: deterministic checks run before two LLM judges. The numbers come from the sealed [S10 evidence](../evidence/f1-s10-scoring-2026-11-06/).
- [72-hour soak](../evidence/m3-soak-2026-11-07/README.md) (Chinese). 33/33 scheduled fault injections and drills, including a worker kill and a model egress cut; every fault incident got an investigation Run within 10 minutes of the alert; `/readyz` at 100% for web and 99.95% for the worker.

## 4. How it is operated and secured (4 min)

- [Operations](operations.md): health checks, the common situations and how to handle them, upgrade and rollback, data and cost.
- [Threat model](threat-model.md): each product rule, what enforces it and the evidence.
- [Upstream attribution](upstream-attribution.md): what was adapted from HolmesGPT and the DeepSeek tokenizer, under which licenses, and what was compared against.

## 5. How it was built (3 min)

- Built by orchestrating AI coding, testing and review agents under contract-first acceptance gates. Before each non-trivial step, an agent that did not write the code checked the contract against the real code and turned every point the implementer would otherwise guess into a decision table.
- Contracts first. Design decisions are in the Chinese [C3 technical design](../design/technical-proposal-2026-09-07.md) and the [ADRs](../adr/). Acceptance steps are in [feature_list.json](../../feature_list.json); a feature's `passes` flag is flipped only when every step has evidence.
- Evidence over claims. Real runs leave a frozen `summary.json` under [docs/evidence/](../evidence/).
- Separate authors. Acceptance tests and reviews come from fresh-context agents that did not write the implementation, as required by the project rules in [AGENTS.md](../../AGENTS.md).

## Try it

For one clean Ubuntu 24.04 host, follow the README section [The OpenTelemetry Demo environment on the same host](../../README.md#the-opentelemetry-demo-environment-on-the-same-host). You need a DeepSeek API key. The environment takes about 5 minutes to come up. After `fault inject`, the checkout alert fires within about 5–7 minutes.
