# Transactional Agent Runtime

A research runtime for simulated order fulfilment, trip booking, and account changes. A scripted or local Ollama agent proposes a plan. The runtime validates it, dispatches tools to SQLite-backed MCP servers, and recovers or compensates failed work. Confirmation follows the workflow's commit point. All effects stay local.

## Run it

Install [uv](https://docs.astral.sh/uv/) and run the following from the project root. Use a fresh output directory for each run.

```console
uv sync --locked
uv run txagent run --out artifacts/happy
uv run txagent run --fault crash:capture:effect --out artifacts/crash
uv run txagent trace artifacts/crash
uv run txagent check artifacts/crash
uv run txagent replay artifacts/crash --out artifacts/replay
uv run txagent evaluate --out artifacts/exhaustive
uv run txagent report artifacts/exhaustive --json
```

`run` uses an MCP stdio subprocess per service by default. The exhaustive evaluation uses an in-memory MCP transport to reduce process startup overhead. Pass `--transport stdio` to evaluate that transport too. Each scheduled crash terminates a real executor process. C3 and later reopen the durable journal and service databases in a fresh process. `txagent recover <run-directory>` resumes a durable run that was interrupted before finalization. Give each run directory a single executor at a time. The transport implementation uses the [official MCP Python SDK v1](https://github.com/modelcontextprotocol/python-sdk/tree/v1.x).

## Experiment design

| Workflow | Work before commit | Commit point |
| --- | --- | --- |
| `order` | Reserve stock, authorize payment, create shipment | Capture payment |
| `trip` | Reserve flight and hotel, authorize payment | Capture payment |
| `account` | Stage profile and contact changes | Commit account changes |

The CLI defaults to `order`. Select `--workflow trip` or `--workflow account` with `run`, `faults`, or `evaluate`.

```console
uv run --locked txagent run --workflow trip --fault permanent:hotel:call --out artifacts/trip-abort
uv run --locked txagent run --workflow account --fault crash:profile:effect --fault after:contact:call --out artifacts/account-recovery
uv run --locked txagent evaluate --workflow account --config C5 --trials 24 --faults-per-trial 3 --seed 70 --out artifacts/account-compound
```

Repeat `--fault` to schedule several distinct coordinates in one run. Coordinates fire when execution reaches them. Several hard crashes can occur in a durable run, with a restart after each. Reports for compound trials distinguish scheduled faults, fired faults, and trials where multiple faults fired. An earlier failure can prevent dispatch from reaching later coordinates. Use `--withdraw` to exercise several rollback faults after a pre-commit withdrawal.

| Policy | Mechanism added |
| --- | --- |
| C0 | Single-attempt execution |
| C1 | Bounded retries |
| C2 | Stable operation keys and status reconciliation |
| C3 | Durable intent/result journal and crash recovery |
| C4 | Reverse-order compensation and explicit repair outcomes |
| C5 | Journal-based verification of the agent's published claim |

All policies share the same plan validator and mock domain rules. Only C2 and later send keys, so the service can record distinct effects under earlier policies. The oracle reads snapshots and passive audit records separately from the runtime. The passive audit measures calls and fault activation even when a policy has no journal.

`txagent faults` lists the canonical coordinates. A no-fault control runs separately from the fault cases. The exhaustive matrix includes read failures, writes that fail before dispatch or time out after committing, permanent write failures, repeated calls, process exits at the four write checkpoints and at claim publication, and a premature success claim. Coordinates refer to logical steps, so adding retries and recovery does not shift the injected position across policies.

The exhaustive command also runs a separate C4/C5 fixture in which the scripted agent withdraws immediately before commit. That fixture exercises each compensation and the durable abort intent. Its fault counts are reported separately from the matched C0–C5 comparison.

The oracle reports invariant violations, valid repair-required outcomes, duplicate effects, unrecovered runs, and false claims separately. A documented repair can leave residual effects in the simulation. The JSON report counts it in `inconsistent_or_incomplete` and lists the corresponding case. A failed or unresolved capture blocks notification and automatic rollback. A failed post-capture notification records repair while preserving the committed order effects. Service keys provide at-most-once effects per logical operation in the tested model. Status lookup assumes no operation can commit later after a definitive absence for its key.

An exhaustive finite matrix uses exact counts. Optional `evaluate --trials N --seed S` samples from the matrix with replacement and includes Wilson intervals for the sampled violation rate. Every policy receives the same schedule. The report records mean tool calls and wall time. Process startup and transport affect wall time, and real-model token use is outside this experiment. Replays use new transaction and receipt identifiers.

Run artifacts contain the manifest, SQLite files, structured audit and journal events, service snapshots, environment, and checker result. `trace`, `check`, and `report` are read-only. The one-command evaluation writes `report.json` alongside the individual runs.

### Reference run

The exhaustive run on Windows with Python 3.11 and in-memory MCP covered 44 matched fault cases per policy.

| Policy | Invariant violations | Recorded repairs | Duplicate-effect cases |
| --- | ---: | ---: | ---: |
| C0 | 40 | 0 | 5 |
| C1 | 36 | 0 | 10 |
| C2 | 26 | 0 | 0 |
| C3 | 5 | 0 | 0 |
| C4 | 1 | 2 | 0 |
| C5 | 0 | 2 | 0 |

Plain retries doubled the number of cases with duplicate effects. C2 eliminated those duplicates, and crash recovery produced the largest reduction in violations. C5's two recorded repairs came from permanent capture and notification failures. In the separate rollback fixture, C5 cleanly aborted 19 of 22 cases and recorded the remaining three for repair. The checker detected all six seeded mutations.

The expanded C5 single-fault run covered 42 main and 22 rollback cases for trip booking, and 34 main and 15 rollback cases for account changes. The checker found zero violations. Trip booking recorded five repairs, and account changes recorded four. The reports are written under `artifacts/trip-exhaustive` and `artifacts/account-exhaustive`.

The seeded compound run scheduled three faults in each of 72 trials, with 24 trials per workflow. It reached multiple faults in 62 trials and fired 189 of 216 scheduled faults. C5 recorded zero invariant violations and nine repairs. The reports are under `artifacts/compound-order`, `artifacts/compound-trip`, and `artifacts/compound-account`.

## Local Ollama comparison

Start [Ollama](https://docs.ollama.com/) and pull a model with structured output support. This example pairs the full C0–C5 ablation against the scripted reference. Use `--config C0 --config C5` for a smaller comparison.

```console
ollama pull qwen2.5:1.5b
uv run --locked txagent evaluate --ollama qwen2.5:1.5b --out artifacts/ollama
uv run --locked txagent compare artifacts/exhaustive artifacts/ollama
```

Use `--ollama-url http://127.0.0.1:PORT` when the local server uses a different port. `run` also accepts `--ollama MODEL` for a single order, and `replay` keeps the model, plan, and seed from the saved run. Ollama requests use CPU inference and structured JSON via the [local chat API](https://docs.ollama.com/api/chat).

Ollama proposes one plan before the evaluation. If the validator rejects it, the adapter records the rejected output and asks the model once to transcribe the prescribed workflow. Execution requires an accepted plan, which is shared across faults and policies. The model classifies observed results on each terminal run. Tool execution and recovery stay with the runtime, and the duplicate and false-success injections remain scripted fixtures. The report counts natural model false successes separately from injected claims and reports parse/API errors, token counts, model digest, quantization, and latency. A process that stops without recovery cannot ask for a final claim.

The matched CPU run used Qwen2.5 1.5B Q4_K_M and Ollama 0.40.22. The validator rejected the initial plan because it put capture before shipping. The model accepted the prescribed sequence on its correction attempt. Across C0–C5, the scripted run recorded 40, 36, 26, 5, 1, and 0 invariant violations out of 44 cases per policy. The Ollama run recorded 44, 38, 28, 7, 6, and 0.

In C5, claim verification blocked five genuine model false successes and one injected false success in the main matrix. It also blocked nine genuine model false successes across 22 rollback cases. C5 recorded two repairs in the main matrix and three in the rollback fixture, matching the scripted outcome counts.

For a live next-step policy, use `run --adaptive --ollama MODEL` with C5. The model sees completed steps, recent delivery errors, and whether the executor recovered. It can propose the eligible tool or request a pre-commit withdrawal. The runtime reconciles pending effects before seeking new decisions, audits any rejected proposal, and enforces the validated tool order. The matched experiment continues to use a fixed plan.

The live Qwen2.5 1.5B checks completed an order after an ambiguous reservation timeout and completed a trip after a crash during flight reservation. Across both runs, the runtime rejected five ineligible model proposals and used the eligible tool.

## Development

```console
uv run ruff check
uv run mypy
uv run pytest
docker build -t txagent .
docker run --rm txagent faults
```

The runtime covers one simulated request per isolated run. Distributed execution, external providers, and unrestricted replanning remain outside this scope.
