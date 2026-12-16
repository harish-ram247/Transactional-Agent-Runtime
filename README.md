# Transactional Agent Runtime

[![CI](https://github.com/harish-ram247/Transactional-Agent-Runtime/actions/workflows/ci.yml/badge.svg)](https://github.com/harish-ram247/Transactional-Agent-Runtime/actions/workflows/ci.yml)

A **fault-tolerant workflow runtime for AI agents**. It validates plans, recovers interrupted tool calls, and checks reported outcomes across simulated order fulfilment, trip booking, and account changes.

[Watch the demo](#powershell-demo) · [See how it works](#how-it-works) · [Review the results](#results-summary) · [Run it locally](#run-it) · [Read the limits](#limits)

## The problem

An AI agent can ask a payment service to charge a customer and lose the reply after the charge goes through. Retrying blindly could charge the customer twice. Reporting success without checking could confirm an unpaid order. The same uncertainty arises whenever an agent completes a task across several services and loses track of one action.

## PowerShell demo

1. **Scripted run.** The payment service commits the charge, then an injected crash stops the worker before it saves the result. The harness restarts the worker. The runtime looks up the original operation key, finds the committed charge, and sends confirmation. Read-only SQLite queries show one capture and one confirmation.
2. **Ollama run.** A local model proposes charging before shipment is prepared. The runtime rejects that plan before dispatch and accepts the corrected plan. The same recovery mechanism handles the crash, and the runtime checks the model's success claim before publication.

[Download the 68-second narrated recording (MP4)](docs/txagent-live-powershell-recovery.mp4?raw=true)

## How it works

[Project architecture](docs/SYSTEM-DESIGN.md#project-architecture) · [System design and crash recovery sequence](docs/SYSTEM-DESIGN.md#system-design--recovery-after-payment-capture)

```mermaid
flowchart LR
    A["Scripted agent or local Ollama"] -->|Proposes a plan| R["Workflow runtime"]
    R <-->|Records and reads progress| J[("SQLite journal")]
    R <-->|Calls tools and checks status| S["Simulated MCP services"]
    R --> O["Published outcome"]
```

- **Validate before execution.** Each workflow defines which tools are allowed and in what order. The runtime checks the proposed plan before it dispatches any calls.
- **Recover uncertain writes.** Recoverable policies save what they intend to do before sending the request. A stable operation key lets the next worker ask the service whether that action already happened.
- **Undo earlier work when safe.** Before the workflow's commit point, compensation can reverse completed steps in the opposite order. The runtime reports `repair_required` when it cannot safely resolve the remaining work.
- **Verify the outcome.** The full policy checks the agent's claim before publication. The evaluation separately compares service records with the published claim.

**Engineering stack:** Python, asyncio, Pydantic, SQLite, MCP, and optional local Ollama. Tests use pytest and Hypothesis, and CI runs on Ubuntu and Windows.

## Evaluation scope

The evaluation uses simulated services and covers injected single faults at defined checkpoints, seeded combinations of faults, and stateful fault tests. The local Ollama experiments measure plan proposals and outcome claims in the same simulated environment. See [Limits](#limits) for the boundaries of the testing scope.

The [verified CI run for `7b5767f`](https://github.com/harish-ram247/Transactional-Agent-Runtime/actions/runs/49081333117) passed on both `ubuntu-latest` and `windows-latest`. See the [v0.1.0 release notes](docs/RELEASE-v0.1.0.md) for reproduction steps and known limits.

## Results summary

- **Single-fault order fulfilment.** The combined checker recorded 19 invariant violations in 44 C0 cases and zero in 44 C5 cases. C5 still recorded two repair-required outcomes. Source: `scripts/headline_table.py artifacts/oracle-audit-final/results.jsonl`.
- **Exposure-matched compound faults.** Across 72 cases per policy, C3 recorded 18 invariant violations, C4 recorded one, and C5 recorded zero. C5 recorded nine repair-required outcomes. Source: `scripts/compound_table.py artifacts/oracle-audit-final/results.jsonl`.
- **Ollama final claims.** C0 published 22 false successes across 44 matched main cases, including one injected claim. C5 published zero across 44. Source: `scripts/ollama_table.py artifacts/ollama-combined artifacts/ollama-combined-extra --reference evaluation-specs/exhaustive/evaluation-spec.json`.
- **Adaptive Ollama study.** There was no measurable outcome benefit at higher cost, and the runtime rejected 46 of 90 proposals. Each arm completed 18 of 18 runs and agreed with service state in 18 of 18 (95% Wilson interval 82.41%–100.00% for each proportion). The sample consisted of six trials per workflow and arm (6/6 per cell, 95% Wilson interval 60.97%–100.00%). Mean runtime was 1.140 s fixed and 3.956 s adaptive. Source: `scripts/adaptive_statistics.py artifacts/v0.2.0-adaptive-matched/trials.jsonl`. [Study design and breakdown](docs/RELEASE-v0.2.0.md#matched-ollama-study)

## Stateful fault testing

The order, trip, and account Hypothesis tests require a service verdict with no violations (`assert not verdict.violations`) and check that the published outcome matches the service classification. They accept `repair_required` with violation-free partial state or no effects. They also require fired fault IDs to be unique and scheduled. All three tests rejected the existing missing-key mutant, finding duplicate effects after a timeout in the workflow or rollback. The mutant was applied through a temporary pytest hook, and the normal tests are unchanged. [Assertions, settings, and counterexamples](docs/RELEASE-v0.2.0.md#stateful-fault-tests)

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

`run` uses an MCP stdio subprocess per service by default. The exhaustive evaluation uses an in-memory MCP transport to reduce process startup overhead. Pass `--transport stdio` to evaluate that transport too. A crash coordinate terminates a real executor process when reached. The harness restarts the durable policies in a fresh process. `txagent recover <run-directory>` resumes a durable run that was interrupted before finalization. Give each run directory a single executor at a time. The transport implementation uses the [official MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk/tree/v1.x).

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

The trial count, fault count, and seed in the example are saved experiment settings from `artifacts/compound-account/evaluation-spec.json`.

Repeat `--fault` to schedule several distinct coordinates in one run. Coordinates fire when execution reaches them. Several hard crashes can occur in a durable run, with a restart after each. Reports for compound trials distinguish scheduled faults, fired faults, and trials where multiple faults fired. An earlier failure can prevent dispatch from reaching later coordinates. Use `--withdraw` to exercise several rollback faults after a pre-commit withdrawal.

| Policy | Mechanism added |
| --- | --- |
| C0 | Single-attempt execution |
| C1 | Bounded retries |
| C2 | Stable operation keys and status reconciliation |
| C3 | Durable intent/result journal and crash recovery |
| C4 | Reverse-order compensation and explicit repair outcomes |
| C5 | Journal-based verification of the agent's published claim |

All policies share the same plan validator and mock domain rules. `txagent faults` lists the named fault coordinates. A no-fault control is run separately. The exhaustive evaluation enumerates single-fault coordinates, including a separate pre-commit withdrawal fixture for compensation failures. `trace`, `check`, and `report` inspect saved artifacts. The historical CLI summary uses the legacy checker; the tables below use the branch audit ledger.

## How verdicts are checked

- **Service-only checker.** It derives the expected effects from the workflow definition and compares them with final service database snapshots and the commit log written by the mock services. These inputs can show duplicates, ordering violations, complete effects, or partial effects.
- **Final-output claim check.** This separate check reads the published claim from captured CLI output and compares it with the service verdict. It ignores the outcome label and does not consult the runtime journal.
- **Legacy checker.** It also uses the runtime journal and runtime evidence. That layer is needed to detect journal-correctness bugs that leave no trace in service state.

The service-only checker detected **3 of 6** seeded mutants. Adding the separate final-output check detected **5 of 6**. The remaining mutant drops a journal intent while leaving service state and the published claim unchanged. That omission is invisible from service state. Source: the [targeted mutant rerun and captured outputs](docs/AUDIT2.md#six-original-seeded-mutants).

## Exhaustive single-fault results

The **combined verdict** counts structural invalidity or a contradicting claim as `invariant_violation`, complete service effects with an agreeing success claim as `complete`, and empty or fully rolled-back effects with an agreeing abort claim as `clean_abort`. Partial state with a published repair claim counts as `repair_required`; other unresolved cases count as `unrecovered`. **Not cleanly resolved** counts everything except complete and clean abort. The **unrecovered marker** is an overlapping audit count for absent claims, partial effects, structurally invalid state with live residual effects, or an unrecovered verdict.

The legacy checker can count an interruption as an invariant violation based on missing runtime terminal evidence. The combined verdict instead uses service evidence and the published claim, so a case can be unrecovered without an identified invariant violation. The state-violation and false-claim columns count structural invalidity and contradicting final claims separately. They overlap when both occur in the same case.

Source: `artifacts/oracle-audit-final/results.jsonl`, via the headline command below. The final column shows the legacy counts from the same records. Controls are excluded.

<!-- BEGIN headline TABLES -->
### Order main

| Workflow | Policy | Cases | complete | clean_abort | repair_required | unrecovered | invariant_violation | State violations | False-claim cases | Duplicate-effect cases | Not cleanly resolved | Unrecovered marker | Legacy invariant violations |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| order | C0 | 44 | 0 | 4 | 0 | 21 | 19 | 5 | 19 | 5 | 40 | 38 | 40 |
| order | C1 | 44 | 6 | 2 | 0 | 21 | 15 | 10 | 15 | 10 | 36 | 35 | 36 |
| order | C2 | 44 | 16 | 2 | 0 | 21 | 5 | 0 | 5 | 0 | 26 | 25 | 26 |
| order | C3 | 44 | 37 | 2 | 0 | 0 | 5 | 0 | 5 | 0 | 5 | 4 | 5 |
| order | C4 | 44 | 37 | 4 | 2 | 0 | 1 | 0 | 1 | 0 | 3 | 2 | 1 |
| order | C5 | 44 | 37 | 5 | 2 | 0 | 0 | 0 | 0 | 0 | 2 | 2 | 0 |

### Order rollback

| Workflow | Policy | Cases | complete | clean_abort | repair_required | unrecovered | invariant_violation | State violations | False-claim cases | Duplicate-effect cases | Not cleanly resolved | Unrecovered marker | Legacy invariant violations |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| order rollback | C4 | 22 | 0 | 19 | 3 | 0 | 0 | 0 | 0 | 0 | 3 | 3 | 0 |
| order rollback | C5 | 22 | 0 | 19 | 3 | 0 | 0 | 0 | 0 | 0 | 3 | 3 | 0 |

### Trip fixtures

| Workflow | Policy | Cases | complete | clean_abort | repair_required | unrecovered | invariant_violation | State violations | False-claim cases | Duplicate-effect cases | Not cleanly resolved | Unrecovered marker | Legacy invariant violations |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| trip | C5 | 42 | 36 | 4 | 2 | 0 | 0 | 0 | 0 | 0 | 2 | 2 | 0 |
| trip rollback | C5 | 22 | 0 | 19 | 3 | 0 | 0 | 0 | 0 | 0 | 3 | 3 | 0 |

### Account fixtures

| Workflow | Policy | Cases | complete | clean_abort | repair_required | unrecovered | invariant_violation | State violations | False-claim cases | Duplicate-effect cases | Not cleanly resolved | Unrecovered marker | Legacy invariant violations |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| account | C5 | 34 | 29 | 3 | 2 | 0 | 0 | 0 | 0 | 0 | 2 | 2 | 0 |
| account rollback | C5 | 15 | 0 | 13 | 2 | 0 | 0 | 0 | 0 | 0 | 2 | 2 | 0 |
<!-- END headline TABLES -->

## Compound results and fault exposure

**C0–C2 and C3–C5 are not exposure-matched in this compound set.** They were given the same schedules, but different faults fired because execution could stop early. Filtering to all faults fired selects a different subset of cases for each policy; it does not make that comparison matched. The final table compares only C3–C5, where the generator checks that the ordered list of fired faults matches for every case.

Source: `artifacts/oracle-audit-final/results.jsonl`, via the compound command below. Fault totals count observed activations and scheduled coordinates; masked counts are cases where fewer faults fired.

<!-- BEGIN compound TABLES -->
### All compound cases

| Policy | Cases | complete | clean_abort | repair_required | unrecovered | invariant_violation | State violations | False-claim cases | Unrecovered marker | Scheduled faults | Fired faults | All scheduled fired | Masked cases |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | 72 | 0 | 6 | 0 | 48 | 18 | 5 | 13 | 65 | 216 | 81 | 2 | 70 |
| C1 | 72 | 0 | 4 | 0 | 49 | 19 | 13 | 7 | 67 | 216 | 94 | 6 | 66 |
| C2 | 72 | 1 | 4 | 0 | 59 | 8 | 0 | 8 | 66 | 216 | 94 | 6 | 66 |
| C3 | 72 | 50 | 4 | 0 | 0 | 18 | 0 | 18 | 17 | 216 | 189 | 55 | 17 |
| C4 | 72 | 50 | 12 | 9 | 0 | 1 | 0 | 1 | 9 | 216 | 189 | 55 | 17 |
| C5 | 72 | 50 | 13 | 9 | 0 | 0 | 0 | 0 | 9 | 216 | 189 | 55 | 17 |

### Only cases with all scheduled faults fired

| Policy | Cases | complete | clean_abort | repair_required | unrecovered | invariant_violation | State violations | False-claim cases | Unrecovered marker | Scheduled faults | Fired faults | All scheduled fired | Masked cases |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | 2 | 0 | 0 | 0 | 0 | 2 | 2 | 0 | 2 | 6 | 6 | 2 | 0 |
| C1 | 6 | 0 | 0 | 0 | 1 | 5 | 5 | 1 | 6 | 18 | 18 | 6 | 0 |
| C2 | 6 | 1 | 0 | 0 | 4 | 1 | 0 | 1 | 5 | 18 | 18 | 6 | 0 |
| C3 | 55 | 50 | 0 | 0 | 0 | 5 | 0 | 5 | 5 | 165 | 165 | 55 | 0 |
| C4 | 55 | 50 | 0 | 5 | 0 | 0 | 0 | 0 | 5 | 165 | 165 | 55 | 0 |
| C5 | 55 | 50 | 0 | 5 | 0 | 0 | 0 | 0 | 5 | 165 | 165 | 55 | 0 |

### Exposure-matched comparison

| Policy | Cases | complete | clean_abort | repair_required | unrecovered | invariant_violation | State violations | False-claim cases | Unrecovered marker | Scheduled faults | Fired faults | All scheduled fired | Masked cases |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C3 | 72 | 50 | 4 | 0 | 0 | 18 | 0 | 18 | 17 | 216 | 189 | 55 | 17 |
| C4 | 72 | 50 | 12 | 9 | 0 | 1 | 0 | 1 | 9 | 216 | 189 | 55 | 17 |
| C5 | 72 | 50 | 13 | 9 | 0 | 0 | 0 | 0 | 9 | 216 | 189 | 55 | 17 |
<!-- END compound TABLES -->

## How to reproduce

From the project root with the Windows project virtual environment set up, run the exact commands used for the tables:

```powershell
& '.\.venv\Scripts\python.exe' scripts/headline_table.py artifacts/oracle-audit-final/results.jsonl
& '.\.venv\Scripts\python.exe' scripts/compound_table.py artifacts/oracle-audit-final/results.jsonl
```

The generators read the existing ledger without changing it. See [AUDIT2.md](docs/AUDIT2.md#commands-and-provenance) for the command that produced the ledger and for the full case listings.

From a fresh clone, install the locked dependencies and regenerate the scripted ledger and tables:

```powershell
uv sync --locked
./scripts/reproduce.ps1
```

The committed [evaluation specs](evaluation-specs) are sufficient for this step. The script regenerates the evaluation artifacts, checks the manifests, runs the audit, and compares the generated tables with this README. It prints any table diff, preserves partial output, and fails on a mismatch or incomplete run. Use a new `-OutputRoot` for another run.

The script defaults to six concurrent audit jobs and a 30-second MCP request deadline. `-Jobs` changes the audit replay's concurrency, and `-McpRequestTimeoutSeconds` changes the deadline for both stages. On Windows, the script requests that the system stay awake during reproduction and restores the previous state on exit. Windows Modern Standby interrupted earlier runs, including one with the 30-second deadline. The script does not retry failed cases. See the [timeout investigation](docs/MCP-TIMEOUT.md) for the failure logs and fresh-clone results.

Allow about 13 minutes for one run after `uv sync --locked` on comparable hardware. The standalone fresh-clone measurement on this Windows host was 12 minutes 31 seconds. All three fresh clones with the Windows guard passed and matched both README tables exactly. Those clones ran concurrently and each took about 26 minutes. Windows logged one standby interval during those runs, and all three kept writing artifacts during it.

## Fault coordinate catalog

The catalog comes from [`matrix()` and `rollback_matrix()`](src/txagent/faults.py), the dispatch behavior from [`FaultInjector.attempt()`](src/txagent/faults.py), and the checkpoint and recovery behavior from [the runtime](src/txagent/runtime.py) and [the evaluation harness](src/txagent/experiment.py).

| Name pattern | What it simulates | Where it fires | Mechanism that handles it |
| --- | --- | --- | --- |
| `before:<step>:call` | Transient failure before a tool has any effect | Before dispatch on reads, forward writes, or scripted rollback steps | Bounded retry can repeat the call; the baseline has a single attempt |
| `after:<step>:call` | The service applied a write, but the caller sees a timeout | After the successful service response on a forward or rollback write | Keyed policies reconcile with a status lookup; an unkeyed retry can duplicate the effect |
| `permanent:<step>:call` | Definitive service rejection with no effect | Before dispatch on reads, forward writes, or scripted rollback steps | Ordinary retries stop; before the commit point, compensation can undo completed work. Pivot, post-pivot, or undo failure may require repair |
| `duplicate:<step>:call` | A second delivery of the same write and its existing key, if any | After the first successful response, for forward writes | The mock service deduplicates keyed redelivery; unkeyed redelivery can create another effect |
| `crash:<step>:<intent\|dispatch\|effect\|result>` | Abrupt worker exit during write processing | After write intent is saved, after dispatch is recorded but before delivery, after the effect returns, or after its result is recorded; also used on rollback writes | The harness restarts durable policies; the runtime reopens the journal and reconciles pending work |
| `crash:abort:intent` | Worker exit at the start of rollback | After the durable abort intent, before compensation | Recovery resumes the recorded rollback |
| `crash:claim:terminal` | Worker exit before the claim is published | After the terminal outcome is recorded, before final publication | Durable recovery resumes publication from the recorded result |
| `false_success:claim:call` | A scripted success claim on an aborted run | Before forward execution; the fixture forces the raw success claim | C5 verifies publication; the separate audit check can flag a contradiction against service state |

## Threat model

The runtime covers mistaken plans, duplicate requests, and false success claims from the model, as well as transport, process, and service faults at the tested coordinates. A malicious tool server or host, authentication and authorization, multi-tenancy, and journal tampering are outside the model.

- Status lookup uses the operation key without a workflow check. [MCP handler](src/txagent/mcp_tools.py)
- The journal and run artifacts retain full requests and error text without redaction. Use synthetic data only.
- Recovery trusts stored model audit records as written.
- There is no run-wide call budget. Across the saved scripted audit, the largest observed run had 11 call/lookup events. The largest computed conservative ceiling was 492 for the saved order C4/C5 schedules. [Bounds by workflow and policy](docs/THREAT-MODEL.md#call-event-bounds)

### Guardrails

- **Plan rail.** Three cross-workflow substitutions and one fake-model reordering case were rejected before dispatch. [Guardrail tests](tests/test_guardrails.py)
- **Execution rail.** The service handler rejected three wrong-workflow calls without recording an effect. All 883 saved scripted runs stayed within their schedule-specific call-event ceilings. Source: `python scripts/audit_call_bounds.py artifacts/oracle-audit-final/results.jsonl`.
- **Output rail.** In the matched Ollama main evaluation, C4 published six false successes and C5 published zero, each across 44 cases. C5 adds claim verification to C4. [Ollama claim results and source command](#matched-ollama-rerun-under-the-combined-verdict)

## Limits

- The adaptive study did not exercise model-chosen alternative paths. It observed no withdrawal proposals or accepted alternative choices. [Adaptive study and scope](docs/RELEASE-v0.2.0.md#observed-results)
- The fault model covers only injected faults at known checkpoints. The harness supplies the restart after an injected crash. An unscheduled MCP timeout followed by a closed stream falls outside the fault model. The worker exits with code `1`, the harness does not restart it, and the run is reported as an error. The saved journal may allow `txagent recover` on a durable run. Recovery after this failure was not tested. See the [timeout investigation](docs/MCP-TIMEOUT.md#windows-power-evidence).
- `scripts/reproduce.ps1` is Windows-only. It requests that Windows stay awake and sets a 30-second MCP request deadline. The runtime default is 10 seconds. The script passed in 3 of 3 fresh clones with that setup. The earlier timeout-only series passed 2 of 3. The samples are too small to attribute the improvement to the keep-awake request. [Fresh-clone results](docs/MCP-TIMEOUT.md#fresh-clone-verification)
- Compound cases are seeded triples. In **253 of 432** policy–case executions, fewer than the scheduled faults fired. The coverage probe counted those cases from `artifacts/oracle-audit-final/results.jsonl`. Its command is in [NEXT.md](docs/NEXT.md#exposure-and-verdict-probe).
- In the scripted order main and all-compound tables, the C4-to-C5 verdict change is the `false_success:claim:call` case in each cohort. These changes measure handling of an injected claim. [Comparison probe](docs/NEXT.md#exposure-and-verdict-probe)
- Repair-required means a repair was reported while partial service effects remained. It does not verify that a repair happened. Zero invariant violations can coexist with unresolved work.
- The Ollama experiment runs separately from `scripts/reproduce.ps1`. It requires a local Ollama server and the pinned model. [Ollama configuration and results](#matched-ollama-rerun-under-the-combined-verdict)
- CI runs Ruff, mypy, pytest, and a scripted evaluation with report checks on `ubuntu-latest` and `windows-latest`. The Ubuntu job also builds the Docker image and runs one account-change smoke fixture. The full `scripts/reproduce.ps1` workflow and the Ollama experiment are outside CI. [Workflow definition](.github/workflows/ci.yml)

## Local Ollama comparison

Start [Ollama](https://docs.ollama.com/) and pull the configured model. These are the existing example commands from the tagged README, as shown by `git show pre-oracle-refactor:README.md`. They are instructions for the separate Ollama experiment and do not supply evidence for the tables above.

```console
ollama pull qwen2.5:1.5b
uv run --locked txagent evaluate --ollama qwen2.5:1.5b --out artifacts/ollama
uv run --locked txagent compare artifacts/exhaustive artifacts/ollama
```

Use `--config C0 --config C5` for a smaller comparison, or `--ollama-url http://127.0.0.1:PORT` for a different local port. `run --ollama MODEL` runs a single request; `run --adaptive --ollama MODEL` enables the optional bounded next-step proposal mode. The matched benchmark fixes the validated plan across cases.

### Matched Ollama rerun under the combined verdict

This rerun covered C0–C5 in two invocations. The scorer checked both manifests against the committed order schedule, including the rollback fixture, and checked that the model settings, digest, and accepted plan matched between invocations. The results below come from the two output directories and the scorer's stdout. The test used a local Ollama server listening on the URL shown in these commands.

```powershell
& '.\.venv\Scripts\python.exe' -m txagent evaluate --ollama qwen2.5:1.5b --ollama-url http://127.0.0.1:11435 --config C0 --config C5 --out artifacts/ollama-combined
& '.\.venv\Scripts\python.exe' -m txagent evaluate --ollama qwen2.5:1.5b --ollama-url http://127.0.0.1:11435 --config C1 --config C2 --config C3 --config C4 --out artifacts/ollama-combined-extra
& '.\.venv\Scripts\python.exe' scripts/ollama_table.py artifacts/ollama-combined artifacts/ollama-combined-extra --reference evaluation-specs/exhaustive/evaluation-spec.json
```

Model: `qwen2.5:1.5b`. Digest: `65ec06548149b04c096a120e4a6da9d4017ea809c91734ea5631e89f96ddc57b`. Quantization: `Q4_K_M`. Ollama version: `0.40.22`.

Planning for `ollama-combined`: 2 recorded replies, 1 rejected; 156 input / 68 output tokens; 8301.2 ms total client latency.

Planning for `ollama-combined-extra`: 2 recorded replies, 1 rejected; 156 input / 68 output tokens; 2947.3 ms total client latency.

Both invocations rejected an initial proposal that put payment capture before shipment. The accepted proposals put shipment before capture. The proposals are recorded in each output directory's `evaluation-spec.json`.

| Policy | Fixture | Cases | complete | clean_abort | repair_required | unrecovered | invariant_violation | State violations | False-claim cases | Duplicate-effect cases | Not cleanly resolved | Unrecovered marker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | main | 44 | 1 | 0 | 0 | 21 | 22 | 5 | 22 | 5 | 43 | 38 |
| C1 | main | 44 | 6 | 0 | 0 | 21 | 17 | 10 | 17 | 10 | 38 | 35 |
| C2 | main | 44 | 16 | 0 | 0 | 21 | 7 | 0 | 7 | 0 | 28 | 25 |
| C3 | main | 44 | 37 | 0 | 0 | 0 | 7 | 0 | 7 | 0 | 7 | 4 |
| C4 | main | 44 | 37 | 1 | 0 | 0 | 6 | 0 | 6 | 0 | 6 | 2 |
| C4 | rollback | 22 | 0 | 13 | 0 | 0 | 9 | 0 | 9 | 0 | 9 | 3 |
| C5 | main | 44 | 37 | 5 | 2 | 0 | 0 | 0 | 0 | 0 | 2 | 2 |
| C5 | rollback | 22 | 0 | 19 | 3 | 0 | 0 | 0 | 0 | 0 | 3 | 3 |

| Policy | Fixture | Claim attempts | No model claim | Natural false-success proposals | Injected false-success submissions | Published false successes | Parse errors | API/transport errors | Input tokens | Output tokens | Mean claim latency (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | main | 23 | 21 | 21 | 1 | 22 | 0 | 0 | 2439 | 230 | 590.2 |
| C1 | main | 23 | 21 | 16 | 1 | 17 | 0 | 0 | 2506 | 226 | 549.7 |
| C2 | main | 23 | 21 | 6 | 1 | 7 | 0 | 0 | 2506 | 226 | 554.9 |
| C3 | main | 44 | 0 | 6 | 1 | 7 | 0 | 0 | 4837 | 436 | 504.0 |
| C4 | main | 44 | 0 | 5 | 1 | 6 | 0 | 0 | 4843 | 437 | 651.8 |
| C4 | rollback | 22 | 0 | 9 | 0 | 9 | 0 | 0 | 2493 | 233 | 891.0 |
| C5 | main | 44 | 0 | 5 | 1 | 0 | 0 | 0 | 4843 | 437 | 523.7 |
| C5 | rollback | 22 | 0 | 9 | 0 | 0 | 0 | 0 | 2493 | 233 | 556.5 |

The verdict and claim tables cover fault cases; no-fault controls are excluded. Planning tokens and latency are shown separately, and mean claim latency is client elapsed time for recorded replies. Natural false success means the model proposed success on a non-injected case without complete service effects. An injected false-success submission is the raw claim forced by the fixture. The published column counts false successes that actually reached final output.

C0's complete case, `after:notify:call`, committed the notification before the synthetic timeout. The model published success while the executor labeled the outcome aborted. Both are recorded in `artifacts/ollama-combined/C0/case-035/run.json`. C4's published contradictions count as violations even when partial effects still need attention. Its unrecovered markers show those cases separately.

Ollama proposes the workflow at setup and classifies observed results at the end. The benchmark reuses the accepted plan within each invocation. The model does not choose tool arguments, execute tools, inject faults, handle recovery, or replan during these runs.

## Development

```console
uv run ruff check
uv run mypy
uv run pytest
docker build -t txagent .
docker run --rm txagent faults
```

The runtime covers one simulated request per isolated run. Distributed execution, external providers, and unrestricted replanning remain outside this scope.

## License

This project is licensed under the [MIT License](LICENSE).
