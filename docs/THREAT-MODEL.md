# Threat model

The prototype covers model mistakes, duplicate requests, and false outcome claims, together with transport, process, and service faults exercised by the evaluation. A malicious tool server or host, authentication and authorization, multi-tenancy, and journal tampering are outside scope.

## Stated limits

- The status handler looks up effects by operation key without checking the request's workflow. [MCP handler](../src/txagent/mcp_tools.py)
- The journal and run artifacts store full requests and error text without redaction. Use synthetic data only. [Runtime](../src/txagent/runtime.py) · [Run artifacts](../src/txagent/experiment.py)
- Recovery reads stored model audit records as written. [Model claim and decision replay](../src/txagent/experiment.py)
- There is no enforced run-wide call budget. The ceilings below bound the audited schedules under the current retry loops and restart limits.

## Guardrails

| Rail | Check | Evidence |
| --- | --- | --- |
| Plan | Require the workflow's exact forward sequence before connecting to MCP | Three workflow substitutions and one injected-order fake-model test rejected before dispatch. [Tests](../tests/test_guardrails.py) |
| Execution | Reject a forward tool outside the request's workflow at the service boundary. Bound call and lookup events analytically for each saved schedule. | Three direct handler rejections with empty effect snapshots. All 883 scripted audit cases within the computed ceilings. [Tests](../tests/test_guardrails.py) · [Bound checker](../scripts/audit_call_bounds.py) |
| Output | C5 checks the published outcome against the journal. | Six published false successes under C4 and zero under C5, each over 44 matched main cases. [Ollama results and source command](../README.md#matched-ollama-rerun-under-the-combined-verdict) |

The prompt regression test puts a distinctive synthetic marker in both a stored result payload and a stored error reason. The claim and adaptive prompts receive step names, and neither prompt contains the marker. The order planner test uses a fake response to an instruction embedded in the order ID. The resulting plan is rejected before an evaluation output directory is created. [Prompt tests](../tests/test_guardrails.py)

## Call-event bounds

The checker counts `call` and `lookup` audit events, including attempts intercepted by the fault injector. It excludes MCP protocol traffic outside those audit events. The per-schedule ceiling is `E × [S × A + K × (A² + R × A)] + D`. Here `E` is one plus the number of scheduled crashes for a recovering policy and one otherwise. `S` counts forward slots and, for compensation policies, undo slots. `K` counts slots eligible for status lookups under the delivery policy. `A` is the policy's attempt constant, `R` is one for recovery and zero otherwise, and `D` counts scheduled duplicate coordinates.

The formula allows all slots in every epoch, even where journal results skip a slot or the pivot rules make a path unreachable. It allows up to `A` status lookups after every failed delivery attempt, plus recovery reconciliation for each keyed slot. The one-shot duplicate injector adds at most one audited redelivery per duplicate coordinate. These are conservative ceilings for the existing schedules, and the maximum for a group can come from a different schedule than the observed maximum. [Formula](../scripts/audit_call_bounds.py) · [Retry behavior](../src/txagent/runtime.py)

```powershell
uv run --locked python scripts/audit_call_bounds.py artifacts/oracle-audit-final/results.jsonl
```

| Workflow | Policy | Runs | Observed maximum | Conservative ceiling |
| --- | --- | ---: | ---: | ---: |
| account | C0 | 25 | 4 | 5 |
| account | C1 | 25 | 5 | 13 |
| account | C2 | 25 | 5 | 49 |
| account | C3 | 25 | 9 | 240 |
| account | C4 | 25 | 9 | 360 |
| account | C5 | 76 | 9 | 360 |
| order | C0 | 70 | 7 | 8 |
| order | C1 | 70 | 9 | 20 |
| order | C2 | 70 | 9 | 65 |
| order | C3 | 70 | 11 | 312 |
| order | C4 | 93 | 11 | 492 |
| order | C5 | 93 | 11 | 492 |
| trip | C0 | 25 | 5 | 6 |
| trip | C1 | 25 | 7 | 16 |
| trip | C2 | 25 | 7 | 61 |
| trip | C3 | 25 | 9 | 300 |
| trip | C4 | 25 | 9 | 480 |
| trip | C5 | 91 | 9 | 480 |

The archive test needs the saved ledger and per-run artifacts, which are excluded from Git. On a fresh checkout it skips, while the fresh post-effect-timeout tests still exercise the bound for every workflow and policy.
