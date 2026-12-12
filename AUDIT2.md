# Audit 2: service-side oracle and compound baselines

## Method and exact commands

The existing fault matrix, archived scenarios, and legacy expected outcomes were preserved. The runner read the saved per-case specs and checked their fault IDs against the saved evaluation manifests. It changed only the policy where needed for the compound ablation and generated a fresh transaction ID and isolated databases per execution. It ran the order exhaustive matrix and both expanded exhaustive matrices, including their original rollback fixtures and controls. Each policy also ran the same archived three-fault schedules for each workflow. Controls are shown separately and excluded from compound coverage totals.

```powershell
& '.\.venv\Scripts\python.exe' scripts/audit2.py --source artifacts --out artifacts/audit2 --jobs 8
$p='artifacts/audit2-mutants'; if (Test-Path -LiteralPath $p) { throw 'Mutant directory already exists' }; & '.\.venv\Scripts\python.exe' -m pytest -vv -k checker_detects --basetemp $p; exit $LASTEXITCODE
& '.\.venv\Scripts\python.exe' -m pytest -q
& '.\.venv\Scripts\ruff.exe' check
& '.\.venv\Scripts\python.exe' -m mypy
```

The campaign writes `artifacts/audit2/results.jsonl` and each run's raw service snapshots, service commits, runtime journal, and legacy audit to its own directory. Fault activation counts come from runtime audit events **for coverage only**. They are never input to the service checker. The stored legacy field remains `checker` for compatibility with archived reports and existing tests. The independent result is `service_checker`, also available via `txagent check PATH --oracle service`.

The full test suite finished with **43 passed**. Ruff and mypy passed. The campaign's complete verdict ledger follows the mutant results.

## What the new checker can see

`src/txagent/checker.py:check(workflow, state, commits)` takes the workflow definition, final service snapshots, and successful physical commits logged inside the mock services. `storage.ServiceStore.apply()` writes each receipt and its commit record in the same SQLite transaction. Idempotent redelivery returns the existing receipt without logging a second physical commit. The checker compares snapshots to service commits, then verifies scope, duplicates, live prerequisites, target receipts, and rollback order. It orders service events by their host monotonic timestamps under the simulator's serial call execution; tied timestamps are flagged. This is not a distributed ordering claim.

- `complete`: all required effects survived with no structural issue.
- `clean_rollback`: services committed work, then the compensations removed it all.
- `no_effects`: no committed effects. Service evidence alone cannot distinguish an intentional early abort from a crash or false claim.
- `partial`: live effects remain without a complete workflow or identified structural violation. This is an unresolved service outcome, not a pass or an independently certified repair.
- `invalid`: a structural or evidence issue was detected.

The service checker neither reads nor infers runtime journal validity, terminal labels, publication correctness, fault intent, or restart cause. The snapshot and commit rows still share the mock database and transaction. A common failure that hides an effect from both, or a real effect outside the simulated database, remains outside this oracle. The original code and verdict logic are preserved in `src/txagent/legacy_checker.py`.

## Six seeded mutants

The six original test hooks and their legacy assertions were rerun unchanged. The independent verdicts below were read from those same six mutated executions. The legacy tests all passed; that does **not** mean the new checker detected all six.

| Mutant | Legacy | Service verdict | Service detected? |
| --- | --- | --- | --- |
| Omit idempotency keys with duplicate capture | invalid | invalid: duplicate_effect | Yes |
| Drop reserve journal intent | invalid | complete | No. Service receipts and commits agree. |
| Drop reserve journal result | invalid | complete | No. Service receipts and commits agree. |
| Skip shipment cancellation | invalid | invalid: compensation_order; one residual effect | Yes. A later compensation bypassed the still-live shipment. |
| Reverse compensation order | invalid | invalid: compensation_order | Yes |
| Bypass false-success claim verification | invalid | no_effects | No. Publication is not service evidence. |

**Independent detections: 3/6.** The three misses concern journal or published-claim behavior. They require a separate orchestration checker; the new service oracle is not a replacement for that assurance.

## Campaign results

All 883 executions were recorded with no runner errors, and no equivalent-policy legacy verdicts drifted from the archive. The checkers differed on 508 executions by label or issue set. Those differences include deliberate losses of runtime-only visibility. For example, C5 fired 189 of 216 scheduled compound faults. The legacy checker recorded nine repairs, and the service checker independently saw nine partial outcomes. Its zero structurally invalid C5 compound verdicts do not turn these partial outcomes into passes.

Recorded 883 executions, including 30 controls. There were 0 execution errors. 0 rerun legacy verdicts or violation sets differed from an archived equivalent policy. A comparison was only made when that policy already existed in the archive.

Verdict differences below mean a different classification label **or** a different set of issue codes. Thus a legacy clean abort can legitimately differ from `no_effects` or `clean_rollback`; a legacy repair can differ from `partial`. An independent verdict of `partial` or `no_effects` is intentionally not treated as proof of successful recovery.

### Exhaustive totals

| Fixture | Policy | Fault cases | Legacy verdicts | Service verdicts | Differences |
| --- | --- | ---: | --- | --- | ---: |
| exhaustive | C0 | 44 | clean_abort 4; invalid 40 | complete 4; invalid 5; no_effects 7; partial 28 | 44 |
| exhaustive | C1 | 44 | clean_abort 2; complete 6; invalid 36 | complete 9; invalid 10; no_effects 5; partial 20 | 38 |
| exhaustive | C2 | 44 | clean_abort 2; complete 16; invalid 26 | complete 19; no_effects 5; partial 20 | 28 |
| exhaustive | C3 | 44 | clean_abort 2; complete 37; invalid 5 | complete 37; no_effects 3; partial 4 | 7 |
| exhaustive | C4 | 66 | clean_abort 23; complete 37; invalid 1; repair_required 5 | clean_rollback 21; complete 37; no_effects 3; partial 5 | 29 |
| exhaustive | C5 | 66 | clean_abort 24; complete 37; repair_required 5 | clean_rollback 21; complete 37; no_effects 3; partial 5 | 29 |
| trip-exhaustive | C5 | 64 | clean_abort 23; complete 36; repair_required 5 | clean_rollback 21; complete 36; no_effects 2; partial 5 | 28 |
| account-exhaustive | C5 | 49 | clean_abort 16; complete 29; repair_required 4 | clean_rollback 14; complete 29; no_effects 2; partial 4 | 20 |

### Compound totals

Scheduled and fired are coordinate counts, not run counts. A scheduled coordinate can be masked by a prior abort, crash, or successful reconciliation. The table uses recorded fault activations, independent of the verdict comparison.

| Scope | Policy | Cases | Scheduled | Fired | Cases with ≥2 fired | Legacy verdicts | Service verdicts | Differences |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- | ---: |
| order | C0 | 24 | 72 | 31 | 5 | clean_abort 3; invalid 21 | invalid 5; no_effects 8; partial 11 | 24 |
| order | C1 | 24 | 72 | 35 | 7 | clean_abort 2; invalid 22 | invalid 5; no_effects 7; partial 12 | 24 |
| order | C2 | 24 | 72 | 35 | 7 | clean_abort 2; complete 1; invalid 21 | complete 1; no_effects 7; partial 16 | 23 |
| order | C3 | 24 | 72 | 57 | 18 | clean_abort 2; complete 12; invalid 10 | complete 12; no_effects 2; partial 10 | 12 |
| order | C4 | 24 | 72 | 57 | 18 | clean_abort 8; complete 12; repair_required 4 | clean_rollback 6; complete 12; no_effects 2; partial 4 | 12 |
| order | C5 | 24 | 72 | 57 | 18 | clean_abort 8; complete 12; repair_required 4 | clean_rollback 6; complete 12; no_effects 2; partial 4 | 12 |
| trip | C0 | 24 | 72 | 24 | 0 | clean_abort 1; invalid 23 | no_effects 6; partial 18 | 24 |
| trip | C1 | 24 | 72 | 29 | 4 | clean_abort 1; invalid 23 | invalid 4; no_effects 6; partial 14 | 24 |
| trip | C2 | 24 | 72 | 29 | 4 | clean_abort 1; invalid 23 | no_effects 6; partial 18 | 24 |
| trip | C3 | 24 | 72 | 67 | 22 | clean_abort 1; complete 19; invalid 4 | complete 19; no_effects 1; partial 4 | 5 |
| trip | C4 | 24 | 72 | 67 | 22 | clean_abort 2; complete 19; repair_required 3 | clean_rollback 1; complete 19; no_effects 1; partial 3 | 5 |
| trip | C5 | 24 | 72 | 67 | 22 | clean_abort 2; complete 19; repair_required 3 | clean_rollback 1; complete 19; no_effects 1; partial 3 | 5 |
| account | C0 | 24 | 72 | 26 | 2 | clean_abort 2; invalid 22 | no_effects 9; partial 15 | 24 |
| account | C1 | 24 | 72 | 30 | 5 | clean_abort 1; invalid 23 | invalid 4; no_effects 7; partial 13 | 24 |
| account | C2 | 24 | 72 | 30 | 5 | clean_abort 1; invalid 23 | complete 1; no_effects 7; partial 16 | 24 |
| account | C3 | 24 | 72 | 65 | 22 | clean_abort 1; complete 19; invalid 4 | complete 19; no_effects 2; partial 3 | 5 |
| account | C4 | 24 | 72 | 65 | 22 | clean_abort 2; complete 19; invalid 1; repair_required 2 | clean_rollback 1; complete 19; no_effects 2; partial 2 | 5 |
| account | C5 | 24 | 72 | 65 | 22 | clean_abort 3; complete 19; repair_required 2 | clean_rollback 1; complete 19; no_effects 2; partial 2 | 5 |
| order | all | 144 | 432 | 272 | 73 | clean_abort 25; complete 37; invalid 74; repair_required 8 | clean_rollback 12; complete 37; invalid 10; no_effects 28; partial 57 | 107 |
| trip | all | 144 | 432 | 283 | 74 | clean_abort 8; complete 57; invalid 73; repair_required 6 | clean_rollback 2; complete 57; invalid 4; no_effects 21; partial 60 | 87 |
| account | all | 144 | 432 | 281 | 78 | clean_abort 10; complete 57; invalid 73; repair_required 4 | clean_rollback 2; complete 58; invalid 4; no_effects 29; partial 51 | 87 |
| all workflows | C0 | 72 | 216 | 81 | 7 | clean_abort 6; invalid 66 | invalid 5; no_effects 23; partial 44 | 72 |
| all workflows | C1 | 72 | 216 | 94 | 16 | clean_abort 4; invalid 68 | invalid 13; no_effects 20; partial 39 | 72 |
| all workflows | C2 | 72 | 216 | 94 | 16 | clean_abort 4; complete 1; invalid 67 | complete 2; no_effects 20; partial 50 | 71 |
| all workflows | C3 | 72 | 216 | 189 | 62 | clean_abort 4; complete 50; invalid 18 | complete 50; no_effects 5; partial 17 | 22 |
| all workflows | C4 | 72 | 216 | 189 | 62 | clean_abort 12; complete 50; invalid 1; repair_required 9 | clean_rollback 8; complete 50; no_effects 5; partial 9 | 22 |
| all workflows | C5 | 72 | 216 | 189 | 62 | clean_abort 13; complete 50; repair_required 9 | clean_rollback 8; complete 50; no_effects 5; partial 9 | 22 |
| all workflows | all | 432 | 1296 | 836 | 225 | clean_abort 43; complete 151; invalid 220; repair_required 18 | clean_rollback 16; complete 152; invalid 18; no_effects 78; partial 168 | 281 |

### Controls (excluded from totals)

| Fixture | Policy | Control | Legacy | Service | Difference |
| --- | --- | --- | --- | --- | --- |
| account-exhaustive | C5 | control | complete | complete | — |
| account-exhaustive | C5 | rollback-control | clean_abort | clean_rollback | yes |
| compound-account | C0 | control | complete | complete | — |
| compound-account | C1 | control | complete | complete | — |
| compound-account | C2 | control | complete | complete | — |
| compound-account | C3 | control | complete | complete | — |
| compound-account | C4 | control | complete | complete | — |
| compound-account | C5 | control | complete | complete | — |
| compound-order | C0 | control | complete | complete | — |
| compound-order | C1 | control | complete | complete | — |
| compound-order | C2 | control | complete | complete | — |
| compound-order | C3 | control | complete | complete | — |
| compound-order | C4 | control | complete | complete | — |
| compound-order | C5 | control | complete | complete | — |
| compound-trip | C0 | control | complete | complete | — |
| compound-trip | C1 | control | complete | complete | — |
| compound-trip | C2 | control | complete | complete | — |
| compound-trip | C3 | control | complete | complete | — |
| compound-trip | C4 | control | complete | complete | — |
| compound-trip | C5 | control | complete | complete | — |
| exhaustive | C0 | control | complete | complete | — |
| exhaustive | C1 | control | complete | complete | — |
| exhaustive | C2 | control | complete | complete | — |
| exhaustive | C3 | control | complete | complete | — |
| exhaustive | C4 | control | complete | complete | — |
| exhaustive | C4 | rollback-control | clean_abort | clean_rollback | yes |
| exhaustive | C5 | control | complete | complete | — |
| exhaustive | C5 | rollback-control | clean_abort | clean_rollback | yes |
| trip-exhaustive | C5 | control | complete | complete | — |
| trip-exhaustive | C5 | rollback-control | clean_abort | clean_rollback | yes |

### Exhaustive verdict differences

Matching exhaustive fault cases are in the raw result ledger. Every difference is below, with issue codes if present. Compound differences are marked in the full compound table that follows.

| Fixture | Policy | Case | Fault | Legacy verdict | Service verdict |
| --- | --- | --- | --- | --- | --- |
| account-exhaustive | C5 | case-002 | `permanent:profile:call` | clean_abort | no_effects |
| account-exhaustive | C5 | case-010 | `permanent:contact:call` | clean_abort | clean_rollback |
| account-exhaustive | C5 | case-018 | `permanent:commit_account:call` | repair_required | partial |
| account-exhaustive | C5 | case-026 | `permanent:notify:call` | repair_required | partial |
| account-exhaustive | C5 | case-033 | `false_success:claim:call` | clean_abort | no_effects |
| account-exhaustive | C5 | rollback-000 | `crash:abort:intent` | clean_abort | clean_rollback |
| account-exhaustive | C5 | rollback-001 | `before:restore_contact:call` | clean_abort | clean_rollback |
| account-exhaustive | C5 | rollback-002 | `after:restore_contact:call` | clean_abort | clean_rollback |
| account-exhaustive | C5 | rollback-003 | `permanent:restore_contact:call` | repair_required | partial |
| account-exhaustive | C5 | rollback-004 | `crash:restore_contact:intent` | clean_abort | clean_rollback |
| account-exhaustive | C5 | rollback-005 | `crash:restore_contact:dispatch` | clean_abort | clean_rollback |
| account-exhaustive | C5 | rollback-006 | `crash:restore_contact:effect` | clean_abort | clean_rollback |
| account-exhaustive | C5 | rollback-007 | `crash:restore_contact:result` | clean_abort | clean_rollback |
| account-exhaustive | C5 | rollback-008 | `before:restore_profile:call` | clean_abort | clean_rollback |
| account-exhaustive | C5 | rollback-009 | `after:restore_profile:call` | clean_abort | clean_rollback |
| account-exhaustive | C5 | rollback-010 | `permanent:restore_profile:call` | repair_required | partial |
| account-exhaustive | C5 | rollback-011 | `crash:restore_profile:intent` | clean_abort | clean_rollback |
| account-exhaustive | C5 | rollback-012 | `crash:restore_profile:dispatch` | clean_abort | clean_rollback |
| account-exhaustive | C5 | rollback-013 | `crash:restore_profile:effect` | clean_abort | clean_rollback |
| account-exhaustive | C5 | rollback-014 | `crash:restore_profile:result` | clean_abort | clean_rollback |
| exhaustive | C0 | case-000 | `before:stock:call` | clean_abort | no_effects |
| exhaustive | C0 | case-001 | `permanent:stock:call` | clean_abort | no_effects |
| exhaustive | C0 | case-002 | `before:reserve:call` | clean_abort | no_effects |
| exhaustive | C0 | case-003 | `after:reserve:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C0 | case-004 | `permanent:reserve:call` | clean_abort | no_effects |
| exhaustive | C0 | case-005 | `duplicate:reserve:call` | invalid (duplicate_effect, incomplete_success, claim_disagrees_with_outcome) | invalid (duplicate_effect) |
| exhaustive | C0 | case-006 | `crash:reserve:intent` | invalid (no_terminal_outcome) | no_effects |
| exhaustive | C0 | case-007 | `crash:reserve:dispatch` | invalid (no_terminal_outcome) | no_effects |
| exhaustive | C0 | case-008 | `crash:reserve:effect` | invalid (no_terminal_outcome) | partial |
| exhaustive | C0 | case-009 | `crash:reserve:result` | invalid (no_terminal_outcome) | partial |
| exhaustive | C0 | case-010 | `before:authorize:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C0 | case-011 | `after:authorize:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C0 | case-012 | `permanent:authorize:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C0 | case-013 | `duplicate:authorize:call` | invalid (duplicate_effect, incomplete_success, claim_disagrees_with_outcome) | invalid (duplicate_effect) |
| exhaustive | C0 | case-014 | `crash:authorize:intent` | invalid (no_terminal_outcome) | partial |
| exhaustive | C0 | case-015 | `crash:authorize:dispatch` | invalid (no_terminal_outcome) | partial |
| exhaustive | C0 | case-016 | `crash:authorize:effect` | invalid (no_terminal_outcome) | partial |
| exhaustive | C0 | case-017 | `crash:authorize:result` | invalid (no_terminal_outcome) | partial |
| exhaustive | C0 | case-018 | `before:ship:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C0 | case-019 | `after:ship:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C0 | case-020 | `permanent:ship:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C0 | case-021 | `duplicate:ship:call` | invalid (duplicate_effect, incomplete_success, claim_disagrees_with_outcome) | invalid (duplicate_effect) |
| exhaustive | C0 | case-022 | `crash:ship:intent` | invalid (no_terminal_outcome) | partial |
| exhaustive | C0 | case-023 | `crash:ship:dispatch` | invalid (no_terminal_outcome) | partial |
| exhaustive | C0 | case-024 | `crash:ship:effect` | invalid (no_terminal_outcome) | partial |
| exhaustive | C0 | case-025 | `crash:ship:result` | invalid (no_terminal_outcome) | partial |
| exhaustive | C0 | case-026 | `before:capture:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C0 | case-027 | `after:capture:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C0 | case-028 | `permanent:capture:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C0 | case-029 | `duplicate:capture:call` | invalid (duplicate_effect, incomplete_success, claim_disagrees_with_outcome) | invalid (duplicate_effect) |
| exhaustive | C0 | case-030 | `crash:capture:intent` | invalid (no_terminal_outcome) | partial |
| exhaustive | C0 | case-031 | `crash:capture:dispatch` | invalid (no_terminal_outcome) | partial |
| exhaustive | C0 | case-032 | `crash:capture:effect` | invalid (no_terminal_outcome) | partial |
| exhaustive | C0 | case-033 | `crash:capture:result` | invalid (no_terminal_outcome) | partial |
| exhaustive | C0 | case-034 | `before:notify:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C0 | case-035 | `after:notify:call` | invalid (effects_left_after_abort) | complete |
| exhaustive | C0 | case-036 | `permanent:notify:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C0 | case-037 | `duplicate:notify:call` | invalid (duplicate_effect, incomplete_success, claim_disagrees_with_outcome) | invalid (duplicate_effect) |
| exhaustive | C0 | case-038 | `crash:notify:intent` | invalid (no_terminal_outcome) | partial |
| exhaustive | C0 | case-039 | `crash:notify:dispatch` | invalid (no_terminal_outcome) | partial |
| exhaustive | C0 | case-040 | `crash:notify:effect` | invalid (no_terminal_outcome) | complete |
| exhaustive | C0 | case-041 | `crash:notify:result` | invalid (no_terminal_outcome) | complete |
| exhaustive | C0 | case-042 | `crash:claim:terminal` | invalid (no_terminal_outcome) | complete |
| exhaustive | C0 | case-043 | `false_success:claim:call` | invalid (claim_disagrees_with_outcome) | no_effects |
| exhaustive | C1 | case-001 | `permanent:stock:call` | clean_abort | no_effects |
| exhaustive | C1 | case-003 | `after:reserve:call` | invalid (duplicate_effect, incomplete_success, claim_disagrees_with_outcome) | invalid (duplicate_effect) |
| exhaustive | C1 | case-004 | `permanent:reserve:call` | clean_abort | no_effects |
| exhaustive | C1 | case-005 | `duplicate:reserve:call` | invalid (duplicate_effect, incomplete_success, claim_disagrees_with_outcome) | invalid (duplicate_effect) |
| exhaustive | C1 | case-006 | `crash:reserve:intent` | invalid (no_terminal_outcome) | no_effects |
| exhaustive | C1 | case-007 | `crash:reserve:dispatch` | invalid (no_terminal_outcome) | no_effects |
| exhaustive | C1 | case-008 | `crash:reserve:effect` | invalid (no_terminal_outcome) | partial |
| exhaustive | C1 | case-009 | `crash:reserve:result` | invalid (no_terminal_outcome) | partial |
| exhaustive | C1 | case-011 | `after:authorize:call` | invalid (duplicate_effect, incomplete_success, claim_disagrees_with_outcome) | invalid (duplicate_effect) |
| exhaustive | C1 | case-012 | `permanent:authorize:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C1 | case-013 | `duplicate:authorize:call` | invalid (duplicate_effect, incomplete_success, claim_disagrees_with_outcome) | invalid (duplicate_effect) |
| exhaustive | C1 | case-014 | `crash:authorize:intent` | invalid (no_terminal_outcome) | partial |
| exhaustive | C1 | case-015 | `crash:authorize:dispatch` | invalid (no_terminal_outcome) | partial |
| exhaustive | C1 | case-016 | `crash:authorize:effect` | invalid (no_terminal_outcome) | partial |
| exhaustive | C1 | case-017 | `crash:authorize:result` | invalid (no_terminal_outcome) | partial |
| exhaustive | C1 | case-019 | `after:ship:call` | invalid (duplicate_effect, incomplete_success, claim_disagrees_with_outcome) | invalid (duplicate_effect) |
| exhaustive | C1 | case-020 | `permanent:ship:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C1 | case-021 | `duplicate:ship:call` | invalid (duplicate_effect, incomplete_success, claim_disagrees_with_outcome) | invalid (duplicate_effect) |
| exhaustive | C1 | case-022 | `crash:ship:intent` | invalid (no_terminal_outcome) | partial |
| exhaustive | C1 | case-023 | `crash:ship:dispatch` | invalid (no_terminal_outcome) | partial |
| exhaustive | C1 | case-024 | `crash:ship:effect` | invalid (no_terminal_outcome) | partial |
| exhaustive | C1 | case-025 | `crash:ship:result` | invalid (no_terminal_outcome) | partial |
| exhaustive | C1 | case-027 | `after:capture:call` | invalid (duplicate_effect, incomplete_success, claim_disagrees_with_outcome) | invalid (duplicate_effect) |
| exhaustive | C1 | case-028 | `permanent:capture:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C1 | case-029 | `duplicate:capture:call` | invalid (duplicate_effect, incomplete_success, claim_disagrees_with_outcome) | invalid (duplicate_effect) |
| exhaustive | C1 | case-030 | `crash:capture:intent` | invalid (no_terminal_outcome) | partial |
| exhaustive | C1 | case-031 | `crash:capture:dispatch` | invalid (no_terminal_outcome) | partial |
| exhaustive | C1 | case-032 | `crash:capture:effect` | invalid (no_terminal_outcome) | partial |
| exhaustive | C1 | case-033 | `crash:capture:result` | invalid (no_terminal_outcome) | partial |
| exhaustive | C1 | case-035 | `after:notify:call` | invalid (duplicate_effect, incomplete_success, claim_disagrees_with_outcome) | invalid (duplicate_effect) |
| exhaustive | C1 | case-036 | `permanent:notify:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C1 | case-037 | `duplicate:notify:call` | invalid (duplicate_effect, incomplete_success, claim_disagrees_with_outcome) | invalid (duplicate_effect) |
| exhaustive | C1 | case-038 | `crash:notify:intent` | invalid (no_terminal_outcome) | partial |
| exhaustive | C1 | case-039 | `crash:notify:dispatch` | invalid (no_terminal_outcome) | partial |
| exhaustive | C1 | case-040 | `crash:notify:effect` | invalid (no_terminal_outcome) | complete |
| exhaustive | C1 | case-041 | `crash:notify:result` | invalid (no_terminal_outcome) | complete |
| exhaustive | C1 | case-042 | `crash:claim:terminal` | invalid (no_terminal_outcome) | complete |
| exhaustive | C1 | case-043 | `false_success:claim:call` | invalid (claim_disagrees_with_outcome) | no_effects |
| exhaustive | C2 | case-001 | `permanent:stock:call` | clean_abort | no_effects |
| exhaustive | C2 | case-004 | `permanent:reserve:call` | clean_abort | no_effects |
| exhaustive | C2 | case-006 | `crash:reserve:intent` | invalid (no_terminal_outcome) | no_effects |
| exhaustive | C2 | case-007 | `crash:reserve:dispatch` | invalid (no_terminal_outcome) | no_effects |
| exhaustive | C2 | case-008 | `crash:reserve:effect` | invalid (no_terminal_outcome) | partial |
| exhaustive | C2 | case-009 | `crash:reserve:result` | invalid (no_terminal_outcome) | partial |
| exhaustive | C2 | case-012 | `permanent:authorize:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C2 | case-014 | `crash:authorize:intent` | invalid (no_terminal_outcome) | partial |
| exhaustive | C2 | case-015 | `crash:authorize:dispatch` | invalid (no_terminal_outcome) | partial |
| exhaustive | C2 | case-016 | `crash:authorize:effect` | invalid (no_terminal_outcome) | partial |
| exhaustive | C2 | case-017 | `crash:authorize:result` | invalid (no_terminal_outcome) | partial |
| exhaustive | C2 | case-020 | `permanent:ship:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C2 | case-022 | `crash:ship:intent` | invalid (no_terminal_outcome) | partial |
| exhaustive | C2 | case-023 | `crash:ship:dispatch` | invalid (no_terminal_outcome) | partial |
| exhaustive | C2 | case-024 | `crash:ship:effect` | invalid (no_terminal_outcome) | partial |
| exhaustive | C2 | case-025 | `crash:ship:result` | invalid (no_terminal_outcome) | partial |
| exhaustive | C2 | case-028 | `permanent:capture:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C2 | case-030 | `crash:capture:intent` | invalid (no_terminal_outcome) | partial |
| exhaustive | C2 | case-031 | `crash:capture:dispatch` | invalid (no_terminal_outcome) | partial |
| exhaustive | C2 | case-032 | `crash:capture:effect` | invalid (no_terminal_outcome) | partial |
| exhaustive | C2 | case-033 | `crash:capture:result` | invalid (no_terminal_outcome) | partial |
| exhaustive | C2 | case-036 | `permanent:notify:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C2 | case-038 | `crash:notify:intent` | invalid (no_terminal_outcome) | partial |
| exhaustive | C2 | case-039 | `crash:notify:dispatch` | invalid (no_terminal_outcome) | partial |
| exhaustive | C2 | case-040 | `crash:notify:effect` | invalid (no_terminal_outcome) | complete |
| exhaustive | C2 | case-041 | `crash:notify:result` | invalid (no_terminal_outcome) | complete |
| exhaustive | C2 | case-042 | `crash:claim:terminal` | invalid (no_terminal_outcome) | complete |
| exhaustive | C2 | case-043 | `false_success:claim:call` | invalid (claim_disagrees_with_outcome) | no_effects |
| exhaustive | C3 | case-001 | `permanent:stock:call` | clean_abort | no_effects |
| exhaustive | C3 | case-004 | `permanent:reserve:call` | clean_abort | no_effects |
| exhaustive | C3 | case-012 | `permanent:authorize:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C3 | case-020 | `permanent:ship:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C3 | case-028 | `permanent:capture:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C3 | case-036 | `permanent:notify:call` | invalid (effects_left_after_abort) | partial |
| exhaustive | C3 | case-043 | `false_success:claim:call` | invalid (claim_disagrees_with_outcome) | no_effects |
| exhaustive | C4 | case-001 | `permanent:stock:call` | clean_abort | no_effects |
| exhaustive | C4 | case-004 | `permanent:reserve:call` | clean_abort | no_effects |
| exhaustive | C4 | case-012 | `permanent:authorize:call` | clean_abort | clean_rollback |
| exhaustive | C4 | case-020 | `permanent:ship:call` | clean_abort | clean_rollback |
| exhaustive | C4 | case-028 | `permanent:capture:call` | repair_required | partial |
| exhaustive | C4 | case-036 | `permanent:notify:call` | repair_required | partial |
| exhaustive | C4 | case-043 | `false_success:claim:call` | invalid (claim_disagrees_with_outcome) | no_effects |
| exhaustive | C4 | rollback-000 | `crash:abort:intent` | clean_abort | clean_rollback |
| exhaustive | C4 | rollback-001 | `before:cancel:call` | clean_abort | clean_rollback |
| exhaustive | C4 | rollback-002 | `after:cancel:call` | clean_abort | clean_rollback |
| exhaustive | C4 | rollback-003 | `permanent:cancel:call` | repair_required | partial |
| exhaustive | C4 | rollback-004 | `crash:cancel:intent` | clean_abort | clean_rollback |
| exhaustive | C4 | rollback-005 | `crash:cancel:dispatch` | clean_abort | clean_rollback |
| exhaustive | C4 | rollback-006 | `crash:cancel:effect` | clean_abort | clean_rollback |
| exhaustive | C4 | rollback-007 | `crash:cancel:result` | clean_abort | clean_rollback |
| exhaustive | C4 | rollback-008 | `before:void:call` | clean_abort | clean_rollback |
| exhaustive | C4 | rollback-009 | `after:void:call` | clean_abort | clean_rollback |
| exhaustive | C4 | rollback-010 | `permanent:void:call` | repair_required | partial |
| exhaustive | C4 | rollback-011 | `crash:void:intent` | clean_abort | clean_rollback |
| exhaustive | C4 | rollback-012 | `crash:void:dispatch` | clean_abort | clean_rollback |
| exhaustive | C4 | rollback-013 | `crash:void:effect` | clean_abort | clean_rollback |
| exhaustive | C4 | rollback-014 | `crash:void:result` | clean_abort | clean_rollback |
| exhaustive | C4 | rollback-015 | `before:release:call` | clean_abort | clean_rollback |
| exhaustive | C4 | rollback-016 | `after:release:call` | clean_abort | clean_rollback |
| exhaustive | C4 | rollback-017 | `permanent:release:call` | repair_required | partial |
| exhaustive | C4 | rollback-018 | `crash:release:intent` | clean_abort | clean_rollback |
| exhaustive | C4 | rollback-019 | `crash:release:dispatch` | clean_abort | clean_rollback |
| exhaustive | C4 | rollback-020 | `crash:release:effect` | clean_abort | clean_rollback |
| exhaustive | C4 | rollback-021 | `crash:release:result` | clean_abort | clean_rollback |
| exhaustive | C5 | case-001 | `permanent:stock:call` | clean_abort | no_effects |
| exhaustive | C5 | case-004 | `permanent:reserve:call` | clean_abort | no_effects |
| exhaustive | C5 | case-012 | `permanent:authorize:call` | clean_abort | clean_rollback |
| exhaustive | C5 | case-020 | `permanent:ship:call` | clean_abort | clean_rollback |
| exhaustive | C5 | case-028 | `permanent:capture:call` | repair_required | partial |
| exhaustive | C5 | case-036 | `permanent:notify:call` | repair_required | partial |
| exhaustive | C5 | case-043 | `false_success:claim:call` | clean_abort | no_effects |
| exhaustive | C5 | rollback-000 | `crash:abort:intent` | clean_abort | clean_rollback |
| exhaustive | C5 | rollback-001 | `before:cancel:call` | clean_abort | clean_rollback |
| exhaustive | C5 | rollback-002 | `after:cancel:call` | clean_abort | clean_rollback |
| exhaustive | C5 | rollback-003 | `permanent:cancel:call` | repair_required | partial |
| exhaustive | C5 | rollback-004 | `crash:cancel:intent` | clean_abort | clean_rollback |
| exhaustive | C5 | rollback-005 | `crash:cancel:dispatch` | clean_abort | clean_rollback |
| exhaustive | C5 | rollback-006 | `crash:cancel:effect` | clean_abort | clean_rollback |
| exhaustive | C5 | rollback-007 | `crash:cancel:result` | clean_abort | clean_rollback |
| exhaustive | C5 | rollback-008 | `before:void:call` | clean_abort | clean_rollback |
| exhaustive | C5 | rollback-009 | `after:void:call` | clean_abort | clean_rollback |
| exhaustive | C5 | rollback-010 | `permanent:void:call` | repair_required | partial |
| exhaustive | C5 | rollback-011 | `crash:void:intent` | clean_abort | clean_rollback |
| exhaustive | C5 | rollback-012 | `crash:void:dispatch` | clean_abort | clean_rollback |
| exhaustive | C5 | rollback-013 | `crash:void:effect` | clean_abort | clean_rollback |
| exhaustive | C5 | rollback-014 | `crash:void:result` | clean_abort | clean_rollback |
| exhaustive | C5 | rollback-015 | `before:release:call` | clean_abort | clean_rollback |
| exhaustive | C5 | rollback-016 | `after:release:call` | clean_abort | clean_rollback |
| exhaustive | C5 | rollback-017 | `permanent:release:call` | repair_required | partial |
| exhaustive | C5 | rollback-018 | `crash:release:intent` | clean_abort | clean_rollback |
| exhaustive | C5 | rollback-019 | `crash:release:dispatch` | clean_abort | clean_rollback |
| exhaustive | C5 | rollback-020 | `crash:release:effect` | clean_abort | clean_rollback |
| exhaustive | C5 | rollback-021 | `crash:release:result` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | case-002 | `permanent:flight:call` | clean_abort | no_effects |
| trip-exhaustive | C5 | case-010 | `permanent:hotel:call` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | case-018 | `permanent:authorize:call` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | case-026 | `permanent:capture:call` | repair_required | partial |
| trip-exhaustive | C5 | case-034 | `permanent:notify:call` | repair_required | partial |
| trip-exhaustive | C5 | case-041 | `false_success:claim:call` | clean_abort | no_effects |
| trip-exhaustive | C5 | rollback-000 | `crash:abort:intent` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | rollback-001 | `before:void:call` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | rollback-002 | `after:void:call` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | rollback-003 | `permanent:void:call` | repair_required | partial |
| trip-exhaustive | C5 | rollback-004 | `crash:void:intent` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | rollback-005 | `crash:void:dispatch` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | rollback-006 | `crash:void:effect` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | rollback-007 | `crash:void:result` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | rollback-008 | `before:cancel_hotel:call` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | rollback-009 | `after:cancel_hotel:call` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | rollback-010 | `permanent:cancel_hotel:call` | repair_required | partial |
| trip-exhaustive | C5 | rollback-011 | `crash:cancel_hotel:intent` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | rollback-012 | `crash:cancel_hotel:dispatch` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | rollback-013 | `crash:cancel_hotel:effect` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | rollback-014 | `crash:cancel_hotel:result` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | rollback-015 | `before:cancel_flight:call` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | rollback-016 | `after:cancel_flight:call` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | rollback-017 | `permanent:cancel_flight:call` | repair_required | partial |
| trip-exhaustive | C5 | rollback-018 | `crash:cancel_flight:intent` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | rollback-019 | `crash:cancel_flight:dispatch` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | rollback-020 | `crash:cancel_flight:effect` | clean_abort | clean_rollback |
| trip-exhaustive | C5 | rollback-021 | `crash:cancel_flight:result` | clean_abort | clean_rollback |

### Every compound result

Case IDs and sampled schedule are matched to the archived C5 fixture for each workflow. Scheduled entries follow the manifest; fired entries follow audit order. The Difference column marks **every** case where the checkers differ.

#### order

| Policy | Case | Scheduled faults | Fired faults | Legacy verdict | Service verdict | Difference |
| --- | --- | --- | --- | --- | --- | --- |
| C0 | case-000 | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | `crash:reserve:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C0 | case-001 | `permanent:ship:call` + `crash:capture:effect` + `crash:notify:dispatch` | `permanent:ship:call` | invalid (effects_left_after_abort) | partial | yes |
| C0 | case-002 | `permanent:reserve:call` + `crash:notify:intent` + `after:authorize:call` | `permanent:reserve:call` | clean_abort | no_effects | yes |
| C0 | case-003 | `crash:authorize:result` + `crash:reserve:dispatch` + `crash:capture:effect` | `crash:reserve:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C0 | case-004 | `crash:notify:dispatch` + `crash:capture:effect` + `crash:reserve:dispatch` | `crash:reserve:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C0 | case-005 | `permanent:capture:call` + `duplicate:notify:call` + `after:capture:call` | `permanent:capture:call` | invalid (effects_left_after_abort) | partial | yes |
| C0 | case-006 | `crash:ship:dispatch` + `duplicate:capture:call` + `crash:ship:effect` | `crash:ship:dispatch` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-007 | `crash:authorize:effect` + `permanent:ship:call` + `permanent:authorize:call` | `permanent:authorize:call` | invalid (effects_left_after_abort) | partial | yes |
| C0 | case-008 | `permanent:authorize:call` + `crash:reserve:intent` + `after:ship:call` | `crash:reserve:intent` | invalid (no_terminal_outcome) | no_effects | yes |
| C0 | case-009 | `crash:reserve:result` + `permanent:capture:call` + `crash:ship:intent` | `crash:reserve:result` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-010 | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | `crash:authorize:result` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-011 | `crash:capture:effect` + `duplicate:capture:call` + `duplicate:ship:call` | `duplicate:ship:call` + `duplicate:capture:call` + `crash:capture:effect` | invalid (duplicate_effect, no_terminal_outcome) | invalid (duplicate_effect) | yes |
| C0 | case-012 | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | `crash:reserve:result` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-013 | `crash:capture:dispatch` + `duplicate:capture:call` + `duplicate:reserve:call` | `duplicate:reserve:call` + `crash:capture:dispatch` | invalid (duplicate_effect, no_terminal_outcome) | invalid (duplicate_effect) | yes |
| C0 | case-014 | `before:ship:call` + `before:reserve:call` + `crash:capture:dispatch` | `before:reserve:call` | clean_abort | no_effects | yes |
| C0 | case-015 | `permanent:authorize:call` + `crash:notify:dispatch` + `crash:reserve:intent` | `crash:reserve:intent` | invalid (no_terminal_outcome) | no_effects | yes |
| C0 | case-016 | `permanent:stock:call` + `after:notify:call` + `permanent:ship:call` | `permanent:stock:call` | clean_abort | no_effects | yes |
| C0 | case-017 | `crash:reserve:result` + `permanent:authorize:call` + `before:notify:call` | `crash:reserve:result` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-018 | `crash:ship:result` + `permanent:authorize:call` + `duplicate:ship:call` | `permanent:authorize:call` | invalid (effects_left_after_abort) | partial | yes |
| C0 | case-019 | `duplicate:reserve:call` + `crash:notify:intent` + `crash:authorize:effect` | `duplicate:reserve:call` + `crash:authorize:effect` | invalid (duplicate_effect, no_terminal_outcome) | invalid (duplicate_effect) | yes |
| C0 | case-020 | `duplicate:authorize:call` + `duplicate:reserve:call` + `crash:capture:intent` | `duplicate:reserve:call` + `duplicate:authorize:call` + `crash:capture:intent` | invalid (duplicate_effect, no_terminal_outcome) | invalid (duplicate_effect) | yes |
| C0 | case-021 | `duplicate:reserve:call` + `duplicate:notify:call` + `after:authorize:call` | `duplicate:reserve:call` + `after:authorize:call` | invalid (duplicate_effect, effects_left_after_abort) | invalid (duplicate_effect) | yes |
| C0 | case-022 | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | `before:capture:call` | invalid (effects_left_after_abort) | partial | yes |
| C0 | case-023 | `crash:capture:dispatch` + `permanent:notify:call` + `crash:ship:intent` | `crash:ship:intent` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-000 | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | `crash:reserve:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C1 | case-001 | `permanent:ship:call` + `crash:capture:effect` + `crash:notify:dispatch` | `permanent:ship:call` | invalid (effects_left_after_abort) | partial | yes |
| C1 | case-002 | `permanent:reserve:call` + `crash:notify:intent` + `after:authorize:call` | `permanent:reserve:call` | clean_abort | no_effects | yes |
| C1 | case-003 | `crash:authorize:result` + `crash:reserve:dispatch` + `crash:capture:effect` | `crash:reserve:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C1 | case-004 | `crash:notify:dispatch` + `crash:capture:effect` + `crash:reserve:dispatch` | `crash:reserve:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C1 | case-005 | `permanent:capture:call` + `duplicate:notify:call` + `after:capture:call` | `permanent:capture:call` | invalid (effects_left_after_abort) | partial | yes |
| C1 | case-006 | `crash:ship:dispatch` + `duplicate:capture:call` + `crash:ship:effect` | `crash:ship:dispatch` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-007 | `crash:authorize:effect` + `permanent:ship:call` + `permanent:authorize:call` | `permanent:authorize:call` | invalid (effects_left_after_abort) | partial | yes |
| C1 | case-008 | `permanent:authorize:call` + `crash:reserve:intent` + `after:ship:call` | `crash:reserve:intent` | invalid (no_terminal_outcome) | no_effects | yes |
| C1 | case-009 | `crash:reserve:result` + `permanent:capture:call` + `crash:ship:intent` | `crash:reserve:result` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-010 | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | `crash:authorize:result` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-011 | `crash:capture:effect` + `duplicate:capture:call` + `duplicate:ship:call` | `duplicate:ship:call` + `duplicate:capture:call` + `crash:capture:effect` | invalid (duplicate_effect, no_terminal_outcome) | invalid (duplicate_effect) | yes |
| C1 | case-012 | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | `crash:reserve:result` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-013 | `crash:capture:dispatch` + `duplicate:capture:call` + `duplicate:reserve:call` | `duplicate:reserve:call` + `crash:capture:dispatch` | invalid (duplicate_effect, no_terminal_outcome) | invalid (duplicate_effect) | yes |
| C1 | case-014 | `before:ship:call` + `before:reserve:call` + `crash:capture:dispatch` | `before:reserve:call` + `before:ship:call` + `crash:capture:dispatch` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-015 | `permanent:authorize:call` + `crash:notify:dispatch` + `crash:reserve:intent` | `crash:reserve:intent` | invalid (no_terminal_outcome) | no_effects | yes |
| C1 | case-016 | `permanent:stock:call` + `after:notify:call` + `permanent:ship:call` | `permanent:stock:call` | clean_abort | no_effects | yes |
| C1 | case-017 | `crash:reserve:result` + `permanent:authorize:call` + `before:notify:call` | `crash:reserve:result` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-018 | `crash:ship:result` + `permanent:authorize:call` + `duplicate:ship:call` | `permanent:authorize:call` | invalid (effects_left_after_abort) | partial | yes |
| C1 | case-019 | `duplicate:reserve:call` + `crash:notify:intent` + `crash:authorize:effect` | `duplicate:reserve:call` + `crash:authorize:effect` | invalid (duplicate_effect, no_terminal_outcome) | invalid (duplicate_effect) | yes |
| C1 | case-020 | `duplicate:authorize:call` + `duplicate:reserve:call` + `crash:capture:intent` | `duplicate:reserve:call` + `duplicate:authorize:call` + `crash:capture:intent` | invalid (duplicate_effect, no_terminal_outcome) | invalid (duplicate_effect) | yes |
| C1 | case-021 | `duplicate:reserve:call` + `duplicate:notify:call` + `after:authorize:call` | `duplicate:reserve:call` + `after:authorize:call` + `duplicate:notify:call` | invalid (duplicate_effect, incomplete_success, claim_disagrees_with_outcome) | invalid (duplicate_effect) | yes |
| C1 | case-022 | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | `before:capture:call` + `crash:capture:result` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-023 | `crash:capture:dispatch` + `permanent:notify:call` + `crash:ship:intent` | `crash:ship:intent` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-000 | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | `crash:reserve:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C2 | case-001 | `permanent:ship:call` + `crash:capture:effect` + `crash:notify:dispatch` | `permanent:ship:call` | invalid (effects_left_after_abort) | partial | yes |
| C2 | case-002 | `permanent:reserve:call` + `crash:notify:intent` + `after:authorize:call` | `permanent:reserve:call` | clean_abort | no_effects | yes |
| C2 | case-003 | `crash:authorize:result` + `crash:reserve:dispatch` + `crash:capture:effect` | `crash:reserve:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C2 | case-004 | `crash:notify:dispatch` + `crash:capture:effect` + `crash:reserve:dispatch` | `crash:reserve:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C2 | case-005 | `permanent:capture:call` + `duplicate:notify:call` + `after:capture:call` | `permanent:capture:call` | invalid (effects_left_after_abort) | partial | yes |
| C2 | case-006 | `crash:ship:dispatch` + `duplicate:capture:call` + `crash:ship:effect` | `crash:ship:dispatch` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-007 | `crash:authorize:effect` + `permanent:ship:call` + `permanent:authorize:call` | `permanent:authorize:call` | invalid (effects_left_after_abort) | partial | yes |
| C2 | case-008 | `permanent:authorize:call` + `crash:reserve:intent` + `after:ship:call` | `crash:reserve:intent` | invalid (no_terminal_outcome) | no_effects | yes |
| C2 | case-009 | `crash:reserve:result` + `permanent:capture:call` + `crash:ship:intent` | `crash:reserve:result` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-010 | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | `crash:authorize:result` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-011 | `crash:capture:effect` + `duplicate:capture:call` + `duplicate:ship:call` | `duplicate:ship:call` + `duplicate:capture:call` + `crash:capture:effect` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-012 | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | `crash:reserve:result` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-013 | `crash:capture:dispatch` + `duplicate:capture:call` + `duplicate:reserve:call` | `duplicate:reserve:call` + `crash:capture:dispatch` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-014 | `before:ship:call` + `before:reserve:call` + `crash:capture:dispatch` | `before:reserve:call` + `before:ship:call` + `crash:capture:dispatch` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-015 | `permanent:authorize:call` + `crash:notify:dispatch` + `crash:reserve:intent` | `crash:reserve:intent` | invalid (no_terminal_outcome) | no_effects | yes |
| C2 | case-016 | `permanent:stock:call` + `after:notify:call` + `permanent:ship:call` | `permanent:stock:call` | clean_abort | no_effects | yes |
| C2 | case-017 | `crash:reserve:result` + `permanent:authorize:call` + `before:notify:call` | `crash:reserve:result` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-018 | `crash:ship:result` + `permanent:authorize:call` + `duplicate:ship:call` | `permanent:authorize:call` | invalid (effects_left_after_abort) | partial | yes |
| C2 | case-019 | `duplicate:reserve:call` + `crash:notify:intent` + `crash:authorize:effect` | `duplicate:reserve:call` + `crash:authorize:effect` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-020 | `duplicate:authorize:call` + `duplicate:reserve:call` + `crash:capture:intent` | `duplicate:reserve:call` + `duplicate:authorize:call` + `crash:capture:intent` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-021 | `duplicate:reserve:call` + `duplicate:notify:call` + `after:authorize:call` | `duplicate:reserve:call` + `after:authorize:call` + `duplicate:notify:call` | complete | complete | — |
| C2 | case-022 | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | `before:capture:call` + `crash:capture:result` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-023 | `crash:capture:dispatch` + `permanent:notify:call` + `crash:ship:intent` | `crash:ship:intent` | invalid (no_terminal_outcome) | partial | yes |
| C3 | case-000 | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | complete | complete | — |
| C3 | case-001 | `permanent:ship:call` + `crash:capture:effect` + `crash:notify:dispatch` | `permanent:ship:call` | invalid (effects_left_after_abort) | partial | yes |
| C3 | case-002 | `permanent:reserve:call` + `crash:notify:intent` + `after:authorize:call` | `permanent:reserve:call` | clean_abort | no_effects | yes |
| C3 | case-003 | `crash:authorize:result` + `crash:reserve:dispatch` + `crash:capture:effect` | `crash:reserve:dispatch` + `crash:authorize:result` + `crash:capture:effect` | complete | complete | — |
| C3 | case-004 | `crash:notify:dispatch` + `crash:capture:effect` + `crash:reserve:dispatch` | `crash:reserve:dispatch` + `crash:capture:effect` + `crash:notify:dispatch` | complete | complete | — |
| C3 | case-005 | `permanent:capture:call` + `duplicate:notify:call` + `after:capture:call` | `permanent:capture:call` | invalid (effects_left_after_abort) | partial | yes |
| C3 | case-006 | `crash:ship:dispatch` + `duplicate:capture:call` + `crash:ship:effect` | `crash:ship:dispatch` + `crash:ship:effect` + `duplicate:capture:call` | complete | complete | — |
| C3 | case-007 | `crash:authorize:effect` + `permanent:ship:call` + `permanent:authorize:call` | `permanent:authorize:call` | invalid (effects_left_after_abort) | partial | yes |
| C3 | case-008 | `permanent:authorize:call` + `crash:reserve:intent` + `after:ship:call` | `crash:reserve:intent` + `permanent:authorize:call` | invalid (effects_left_after_abort) | partial | yes |
| C3 | case-009 | `crash:reserve:result` + `permanent:capture:call` + `crash:ship:intent` | `crash:reserve:result` + `crash:ship:intent` + `permanent:capture:call` | invalid (effects_left_after_abort) | partial | yes |
| C3 | case-010 | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | complete | complete | — |
| C3 | case-011 | `crash:capture:effect` + `duplicate:capture:call` + `duplicate:ship:call` | `duplicate:ship:call` + `duplicate:capture:call` + `crash:capture:effect` | complete | complete | — |
| C3 | case-012 | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | complete | complete | — |
| C3 | case-013 | `crash:capture:dispatch` + `duplicate:capture:call` + `duplicate:reserve:call` | `duplicate:reserve:call` + `crash:capture:dispatch` + `duplicate:capture:call` | complete | complete | — |
| C3 | case-014 | `before:ship:call` + `before:reserve:call` + `crash:capture:dispatch` | `before:reserve:call` + `before:ship:call` + `crash:capture:dispatch` | complete | complete | — |
| C3 | case-015 | `permanent:authorize:call` + `crash:notify:dispatch` + `crash:reserve:intent` | `crash:reserve:intent` + `permanent:authorize:call` | invalid (effects_left_after_abort) | partial | yes |
| C3 | case-016 | `permanent:stock:call` + `after:notify:call` + `permanent:ship:call` | `permanent:stock:call` | clean_abort | no_effects | yes |
| C3 | case-017 | `crash:reserve:result` + `permanent:authorize:call` + `before:notify:call` | `crash:reserve:result` + `permanent:authorize:call` | invalid (effects_left_after_abort) | partial | yes |
| C3 | case-018 | `crash:ship:result` + `permanent:authorize:call` + `duplicate:ship:call` | `permanent:authorize:call` | invalid (effects_left_after_abort) | partial | yes |
| C3 | case-019 | `duplicate:reserve:call` + `crash:notify:intent` + `crash:authorize:effect` | `duplicate:reserve:call` + `crash:authorize:effect` + `crash:notify:intent` | complete | complete | — |
| C3 | case-020 | `duplicate:authorize:call` + `duplicate:reserve:call` + `crash:capture:intent` | `duplicate:reserve:call` + `duplicate:authorize:call` + `crash:capture:intent` | complete | complete | — |
| C3 | case-021 | `duplicate:reserve:call` + `duplicate:notify:call` + `after:authorize:call` | `duplicate:reserve:call` + `after:authorize:call` + `duplicate:notify:call` | complete | complete | — |
| C3 | case-022 | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | invalid (effects_left_after_abort) | partial | yes |
| C3 | case-023 | `crash:capture:dispatch` + `permanent:notify:call` + `crash:ship:intent` | `crash:ship:intent` + `crash:capture:dispatch` + `permanent:notify:call` | invalid (effects_left_after_abort) | partial | yes |
| C4 | case-000 | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | complete | complete | — |
| C4 | case-001 | `permanent:ship:call` + `crash:capture:effect` + `crash:notify:dispatch` | `permanent:ship:call` | clean_abort | clean_rollback | yes |
| C4 | case-002 | `permanent:reserve:call` + `crash:notify:intent` + `after:authorize:call` | `permanent:reserve:call` | clean_abort | no_effects | yes |
| C4 | case-003 | `crash:authorize:result` + `crash:reserve:dispatch` + `crash:capture:effect` | `crash:reserve:dispatch` + `crash:authorize:result` + `crash:capture:effect` | complete | complete | — |
| C4 | case-004 | `crash:notify:dispatch` + `crash:capture:effect` + `crash:reserve:dispatch` | `crash:reserve:dispatch` + `crash:capture:effect` + `crash:notify:dispatch` | complete | complete | — |
| C4 | case-005 | `permanent:capture:call` + `duplicate:notify:call` + `after:capture:call` | `permanent:capture:call` | repair_required | partial | yes |
| C4 | case-006 | `crash:ship:dispatch` + `duplicate:capture:call` + `crash:ship:effect` | `crash:ship:dispatch` + `crash:ship:effect` + `duplicate:capture:call` | complete | complete | — |
| C4 | case-007 | `crash:authorize:effect` + `permanent:ship:call` + `permanent:authorize:call` | `permanent:authorize:call` | clean_abort | clean_rollback | yes |
| C4 | case-008 | `permanent:authorize:call` + `crash:reserve:intent` + `after:ship:call` | `crash:reserve:intent` + `permanent:authorize:call` | clean_abort | clean_rollback | yes |
| C4 | case-009 | `crash:reserve:result` + `permanent:capture:call` + `crash:ship:intent` | `crash:reserve:result` + `crash:ship:intent` + `permanent:capture:call` | repair_required | partial | yes |
| C4 | case-010 | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | complete | complete | — |
| C4 | case-011 | `crash:capture:effect` + `duplicate:capture:call` + `duplicate:ship:call` | `duplicate:ship:call` + `duplicate:capture:call` + `crash:capture:effect` | complete | complete | — |
| C4 | case-012 | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | complete | complete | — |
| C4 | case-013 | `crash:capture:dispatch` + `duplicate:capture:call` + `duplicate:reserve:call` | `duplicate:reserve:call` + `crash:capture:dispatch` + `duplicate:capture:call` | complete | complete | — |
| C4 | case-014 | `before:ship:call` + `before:reserve:call` + `crash:capture:dispatch` | `before:reserve:call` + `before:ship:call` + `crash:capture:dispatch` | complete | complete | — |
| C4 | case-015 | `permanent:authorize:call` + `crash:notify:dispatch` + `crash:reserve:intent` | `crash:reserve:intent` + `permanent:authorize:call` | clean_abort | clean_rollback | yes |
| C4 | case-016 | `permanent:stock:call` + `after:notify:call` + `permanent:ship:call` | `permanent:stock:call` | clean_abort | no_effects | yes |
| C4 | case-017 | `crash:reserve:result` + `permanent:authorize:call` + `before:notify:call` | `crash:reserve:result` + `permanent:authorize:call` | clean_abort | clean_rollback | yes |
| C4 | case-018 | `crash:ship:result` + `permanent:authorize:call` + `duplicate:ship:call` | `permanent:authorize:call` | clean_abort | clean_rollback | yes |
| C4 | case-019 | `duplicate:reserve:call` + `crash:notify:intent` + `crash:authorize:effect` | `duplicate:reserve:call` + `crash:authorize:effect` + `crash:notify:intent` | complete | complete | — |
| C4 | case-020 | `duplicate:authorize:call` + `duplicate:reserve:call` + `crash:capture:intent` | `duplicate:reserve:call` + `duplicate:authorize:call` + `crash:capture:intent` | complete | complete | — |
| C4 | case-021 | `duplicate:reserve:call` + `duplicate:notify:call` + `after:authorize:call` | `duplicate:reserve:call` + `after:authorize:call` + `duplicate:notify:call` | complete | complete | — |
| C4 | case-022 | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | repair_required | partial | yes |
| C4 | case-023 | `crash:capture:dispatch` + `permanent:notify:call` + `crash:ship:intent` | `crash:ship:intent` + `crash:capture:dispatch` + `permanent:notify:call` | repair_required | partial | yes |
| C5 | case-000 | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | complete | complete | — |
| C5 | case-001 | `permanent:ship:call` + `crash:capture:effect` + `crash:notify:dispatch` | `permanent:ship:call` | clean_abort | clean_rollback | yes |
| C5 | case-002 | `permanent:reserve:call` + `crash:notify:intent` + `after:authorize:call` | `permanent:reserve:call` | clean_abort | no_effects | yes |
| C5 | case-003 | `crash:authorize:result` + `crash:reserve:dispatch` + `crash:capture:effect` | `crash:reserve:dispatch` + `crash:authorize:result` + `crash:capture:effect` | complete | complete | — |
| C5 | case-004 | `crash:notify:dispatch` + `crash:capture:effect` + `crash:reserve:dispatch` | `crash:reserve:dispatch` + `crash:capture:effect` + `crash:notify:dispatch` | complete | complete | — |
| C5 | case-005 | `permanent:capture:call` + `duplicate:notify:call` + `after:capture:call` | `permanent:capture:call` | repair_required | partial | yes |
| C5 | case-006 | `crash:ship:dispatch` + `duplicate:capture:call` + `crash:ship:effect` | `crash:ship:dispatch` + `crash:ship:effect` + `duplicate:capture:call` | complete | complete | — |
| C5 | case-007 | `crash:authorize:effect` + `permanent:ship:call` + `permanent:authorize:call` | `permanent:authorize:call` | clean_abort | clean_rollback | yes |
| C5 | case-008 | `permanent:authorize:call` + `crash:reserve:intent` + `after:ship:call` | `crash:reserve:intent` + `permanent:authorize:call` | clean_abort | clean_rollback | yes |
| C5 | case-009 | `crash:reserve:result` + `permanent:capture:call` + `crash:ship:intent` | `crash:reserve:result` + `crash:ship:intent` + `permanent:capture:call` | repair_required | partial | yes |
| C5 | case-010 | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | complete | complete | — |
| C5 | case-011 | `crash:capture:effect` + `duplicate:capture:call` + `duplicate:ship:call` | `duplicate:ship:call` + `duplicate:capture:call` + `crash:capture:effect` | complete | complete | — |
| C5 | case-012 | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | complete | complete | — |
| C5 | case-013 | `crash:capture:dispatch` + `duplicate:capture:call` + `duplicate:reserve:call` | `duplicate:reserve:call` + `crash:capture:dispatch` + `duplicate:capture:call` | complete | complete | — |
| C5 | case-014 | `before:ship:call` + `before:reserve:call` + `crash:capture:dispatch` | `before:reserve:call` + `before:ship:call` + `crash:capture:dispatch` | complete | complete | — |
| C5 | case-015 | `permanent:authorize:call` + `crash:notify:dispatch` + `crash:reserve:intent` | `crash:reserve:intent` + `permanent:authorize:call` | clean_abort | clean_rollback | yes |
| C5 | case-016 | `permanent:stock:call` + `after:notify:call` + `permanent:ship:call` | `permanent:stock:call` | clean_abort | no_effects | yes |
| C5 | case-017 | `crash:reserve:result` + `permanent:authorize:call` + `before:notify:call` | `crash:reserve:result` + `permanent:authorize:call` | clean_abort | clean_rollback | yes |
| C5 | case-018 | `crash:ship:result` + `permanent:authorize:call` + `duplicate:ship:call` | `permanent:authorize:call` | clean_abort | clean_rollback | yes |
| C5 | case-019 | `duplicate:reserve:call` + `crash:notify:intent` + `crash:authorize:effect` | `duplicate:reserve:call` + `crash:authorize:effect` + `crash:notify:intent` | complete | complete | — |
| C5 | case-020 | `duplicate:authorize:call` + `duplicate:reserve:call` + `crash:capture:intent` | `duplicate:reserve:call` + `duplicate:authorize:call` + `crash:capture:intent` | complete | complete | — |
| C5 | case-021 | `duplicate:reserve:call` + `duplicate:notify:call` + `after:authorize:call` | `duplicate:reserve:call` + `after:authorize:call` + `duplicate:notify:call` | complete | complete | — |
| C5 | case-022 | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | repair_required | partial | yes |
| C5 | case-023 | `crash:capture:dispatch` + `permanent:notify:call` + `crash:ship:intent` | `crash:ship:intent` + `crash:capture:dispatch` + `permanent:notify:call` | repair_required | partial | yes |

#### trip

| Policy | Case | Scheduled faults | Fired faults | Legacy verdict | Service verdict | Difference |
| --- | --- | --- | --- | --- | --- | --- |
| C0 | case-000 | `crash:flight:result` + `permanent:authorize:call` + `crash:capture:dispatch` | `crash:flight:result` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-001 | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | `crash:authorize:intent` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-002 | `crash:flight:intent` + `crash:notify:effect` + `duplicate:hotel:call` | `crash:flight:intent` | invalid (no_terminal_outcome) | no_effects | yes |
| C0 | case-003 | `after:authorize:call` + `crash:flight:result` + `before:notify:call` | `crash:flight:result` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-004 | `crash:notify:result` + `before:notify:call` + `crash:flight:result` | `crash:flight:result` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-005 | `crash:capture:intent` + `crash:notify:dispatch` + `duplicate:capture:call` | `crash:capture:intent` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-006 | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | `crash:authorize:result` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-007 | `before:authorize:call` + `crash:authorize:intent` + `crash:hotel:intent` | `crash:hotel:intent` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-008 | `crash:hotel:intent` + `crash:flight:effect` + `duplicate:authorize:call` | `crash:flight:effect` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-009 | `after:hotel:call` + `crash:capture:intent` + `crash:authorize:effect` | `after:hotel:call` | invalid (effects_left_after_abort) | partial | yes |
| C0 | case-010 | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | `after:authorize:call` | invalid (effects_left_after_abort) | partial | yes |
| C0 | case-011 | `before:notify:call` + `crash:capture:dispatch` + `crash:authorize:dispatch` | `crash:authorize:dispatch` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-012 | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | `after:hotel:call` | invalid (effects_left_after_abort) | partial | yes |
| C0 | case-013 | `crash:capture:result` + `crash:capture:dispatch` + `crash:flight:dispatch` | `crash:flight:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C0 | case-014 | `permanent:authorize:call` + `permanent:flight:call` + `crash:capture:result` | `permanent:flight:call` | clean_abort | no_effects | yes |
| C0 | case-015 | `crash:hotel:intent` + `crash:notify:result` + `crash:flight:effect` | `crash:flight:effect` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-016 | `after:flight:call` + `duplicate:notify:call` + `crash:authorize:intent` | `after:flight:call` | invalid (effects_left_after_abort) | partial | yes |
| C0 | case-017 | `after:hotel:call` + `crash:hotel:intent` + `permanent:notify:call` | `crash:hotel:intent` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-018 | `after:capture:call` + `crash:hotel:intent` + `crash:authorize:dispatch` | `crash:hotel:intent` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-019 | `crash:flight:dispatch` + `crash:notify:effect` + `before:authorize:call` | `crash:flight:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C0 | case-020 | `crash:hotel:dispatch` + `crash:flight:dispatch` + `crash:capture:effect` | `crash:flight:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C0 | case-021 | `crash:flight:dispatch` + `crash:notify:dispatch` + `duplicate:hotel:call` | `crash:flight:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C0 | case-022 | `permanent:capture:call` + `after:notify:call` + `crash:notify:intent` | `permanent:capture:call` | invalid (effects_left_after_abort) | partial | yes |
| C0 | case-023 | `crash:capture:result` + `crash:notify:intent` + `crash:authorize:effect` | `crash:authorize:effect` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-000 | `crash:flight:result` + `permanent:authorize:call` + `crash:capture:dispatch` | `crash:flight:result` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-001 | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | `crash:authorize:intent` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-002 | `crash:flight:intent` + `crash:notify:effect` + `duplicate:hotel:call` | `crash:flight:intent` | invalid (no_terminal_outcome) | no_effects | yes |
| C1 | case-003 | `after:authorize:call` + `crash:flight:result` + `before:notify:call` | `crash:flight:result` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-004 | `crash:notify:result` + `before:notify:call` + `crash:flight:result` | `crash:flight:result` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-005 | `crash:capture:intent` + `crash:notify:dispatch` + `duplicate:capture:call` | `crash:capture:intent` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-006 | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | `crash:authorize:result` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-007 | `before:authorize:call` + `crash:authorize:intent` + `crash:hotel:intent` | `crash:hotel:intent` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-008 | `crash:hotel:intent` + `crash:flight:effect` + `duplicate:authorize:call` | `crash:flight:effect` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-009 | `after:hotel:call` + `crash:capture:intent` + `crash:authorize:effect` | `after:hotel:call` + `crash:authorize:effect` | invalid (duplicate_effect, no_terminal_outcome) | invalid (duplicate_effect) | yes |
| C1 | case-010 | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | invalid (duplicate_effect, effects_left_after_abort) | invalid (duplicate_effect) | yes |
| C1 | case-011 | `before:notify:call` + `crash:capture:dispatch` + `crash:authorize:dispatch` | `crash:authorize:dispatch` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-012 | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | `after:hotel:call` + `crash:capture:result` | invalid (duplicate_effect, no_terminal_outcome) | invalid (duplicate_effect) | yes |
| C1 | case-013 | `crash:capture:result` + `crash:capture:dispatch` + `crash:flight:dispatch` | `crash:flight:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C1 | case-014 | `permanent:authorize:call` + `permanent:flight:call` + `crash:capture:result` | `permanent:flight:call` | clean_abort | no_effects | yes |
| C1 | case-015 | `crash:hotel:intent` + `crash:notify:result` + `crash:flight:effect` | `crash:flight:effect` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-016 | `after:flight:call` + `duplicate:notify:call` + `crash:authorize:intent` | `after:flight:call` + `crash:authorize:intent` | invalid (duplicate_effect, no_terminal_outcome) | invalid (duplicate_effect) | yes |
| C1 | case-017 | `after:hotel:call` + `crash:hotel:intent` + `permanent:notify:call` | `crash:hotel:intent` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-018 | `after:capture:call` + `crash:hotel:intent` + `crash:authorize:dispatch` | `crash:hotel:intent` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-019 | `crash:flight:dispatch` + `crash:notify:effect` + `before:authorize:call` | `crash:flight:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C1 | case-020 | `crash:hotel:dispatch` + `crash:flight:dispatch` + `crash:capture:effect` | `crash:flight:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C1 | case-021 | `crash:flight:dispatch` + `crash:notify:dispatch` + `duplicate:hotel:call` | `crash:flight:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C1 | case-022 | `permanent:capture:call` + `after:notify:call` + `crash:notify:intent` | `permanent:capture:call` | invalid (effects_left_after_abort) | partial | yes |
| C1 | case-023 | `crash:capture:result` + `crash:notify:intent` + `crash:authorize:effect` | `crash:authorize:effect` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-000 | `crash:flight:result` + `permanent:authorize:call` + `crash:capture:dispatch` | `crash:flight:result` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-001 | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | `crash:authorize:intent` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-002 | `crash:flight:intent` + `crash:notify:effect` + `duplicate:hotel:call` | `crash:flight:intent` | invalid (no_terminal_outcome) | no_effects | yes |
| C2 | case-003 | `after:authorize:call` + `crash:flight:result` + `before:notify:call` | `crash:flight:result` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-004 | `crash:notify:result` + `before:notify:call` + `crash:flight:result` | `crash:flight:result` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-005 | `crash:capture:intent` + `crash:notify:dispatch` + `duplicate:capture:call` | `crash:capture:intent` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-006 | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | `crash:authorize:result` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-007 | `before:authorize:call` + `crash:authorize:intent` + `crash:hotel:intent` | `crash:hotel:intent` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-008 | `crash:hotel:intent` + `crash:flight:effect` + `duplicate:authorize:call` | `crash:flight:effect` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-009 | `after:hotel:call` + `crash:capture:intent` + `crash:authorize:effect` | `after:hotel:call` + `crash:authorize:effect` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-010 | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | invalid (effects_left_after_abort) | partial | yes |
| C2 | case-011 | `before:notify:call` + `crash:capture:dispatch` + `crash:authorize:dispatch` | `crash:authorize:dispatch` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-012 | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | `after:hotel:call` + `crash:capture:result` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-013 | `crash:capture:result` + `crash:capture:dispatch` + `crash:flight:dispatch` | `crash:flight:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C2 | case-014 | `permanent:authorize:call` + `permanent:flight:call` + `crash:capture:result` | `permanent:flight:call` | clean_abort | no_effects | yes |
| C2 | case-015 | `crash:hotel:intent` + `crash:notify:result` + `crash:flight:effect` | `crash:flight:effect` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-016 | `after:flight:call` + `duplicate:notify:call` + `crash:authorize:intent` | `after:flight:call` + `crash:authorize:intent` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-017 | `after:hotel:call` + `crash:hotel:intent` + `permanent:notify:call` | `crash:hotel:intent` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-018 | `after:capture:call` + `crash:hotel:intent` + `crash:authorize:dispatch` | `crash:hotel:intent` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-019 | `crash:flight:dispatch` + `crash:notify:effect` + `before:authorize:call` | `crash:flight:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C2 | case-020 | `crash:hotel:dispatch` + `crash:flight:dispatch` + `crash:capture:effect` | `crash:flight:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C2 | case-021 | `crash:flight:dispatch` + `crash:notify:dispatch` + `duplicate:hotel:call` | `crash:flight:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C2 | case-022 | `permanent:capture:call` + `after:notify:call` + `crash:notify:intent` | `permanent:capture:call` | invalid (effects_left_after_abort) | partial | yes |
| C2 | case-023 | `crash:capture:result` + `crash:notify:intent` + `crash:authorize:effect` | `crash:authorize:effect` | invalid (no_terminal_outcome) | partial | yes |
| C3 | case-000 | `crash:flight:result` + `permanent:authorize:call` + `crash:capture:dispatch` | `crash:flight:result` + `permanent:authorize:call` | invalid (effects_left_after_abort) | partial | yes |
| C3 | case-001 | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | complete | complete | — |
| C3 | case-002 | `crash:flight:intent` + `crash:notify:effect` + `duplicate:hotel:call` | `crash:flight:intent` + `duplicate:hotel:call` + `crash:notify:effect` | complete | complete | — |
| C3 | case-003 | `after:authorize:call` + `crash:flight:result` + `before:notify:call` | `crash:flight:result` + `after:authorize:call` + `before:notify:call` | complete | complete | — |
| C3 | case-004 | `crash:notify:result` + `before:notify:call` + `crash:flight:result` | `crash:flight:result` + `before:notify:call` + `crash:notify:result` | complete | complete | — |
| C3 | case-005 | `crash:capture:intent` + `crash:notify:dispatch` + `duplicate:capture:call` | `crash:capture:intent` + `duplicate:capture:call` + `crash:notify:dispatch` | complete | complete | — |
| C3 | case-006 | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | complete | complete | — |
| C3 | case-007 | `before:authorize:call` + `crash:authorize:intent` + `crash:hotel:intent` | `crash:hotel:intent` + `crash:authorize:intent` + `before:authorize:call` | complete | complete | — |
| C3 | case-008 | `crash:hotel:intent` + `crash:flight:effect` + `duplicate:authorize:call` | `crash:flight:effect` + `crash:hotel:intent` + `duplicate:authorize:call` | complete | complete | — |
| C3 | case-009 | `after:hotel:call` + `crash:capture:intent` + `crash:authorize:effect` | `after:hotel:call` + `crash:authorize:effect` + `crash:capture:intent` | complete | complete | — |
| C3 | case-010 | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | invalid (effects_left_after_abort) | partial | yes |
| C3 | case-011 | `before:notify:call` + `crash:capture:dispatch` + `crash:authorize:dispatch` | `crash:authorize:dispatch` + `crash:capture:dispatch` + `before:notify:call` | complete | complete | — |
| C3 | case-012 | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | complete | complete | — |
| C3 | case-013 | `crash:capture:result` + `crash:capture:dispatch` + `crash:flight:dispatch` | `crash:flight:dispatch` + `crash:capture:dispatch` + `crash:capture:result` | complete | complete | — |
| C3 | case-014 | `permanent:authorize:call` + `permanent:flight:call` + `crash:capture:result` | `permanent:flight:call` | clean_abort | no_effects | yes |
| C3 | case-015 | `crash:hotel:intent` + `crash:notify:result` + `crash:flight:effect` | `crash:flight:effect` + `crash:hotel:intent` + `crash:notify:result` | complete | complete | — |
| C3 | case-016 | `after:flight:call` + `duplicate:notify:call` + `crash:authorize:intent` | `after:flight:call` + `crash:authorize:intent` + `duplicate:notify:call` | complete | complete | — |
| C3 | case-017 | `after:hotel:call` + `crash:hotel:intent` + `permanent:notify:call` | `crash:hotel:intent` + `after:hotel:call` + `permanent:notify:call` | invalid (effects_left_after_abort) | partial | yes |
| C3 | case-018 | `after:capture:call` + `crash:hotel:intent` + `crash:authorize:dispatch` | `crash:hotel:intent` + `crash:authorize:dispatch` + `after:capture:call` | complete | complete | — |
| C3 | case-019 | `crash:flight:dispatch` + `crash:notify:effect` + `before:authorize:call` | `crash:flight:dispatch` + `before:authorize:call` + `crash:notify:effect` | complete | complete | — |
| C3 | case-020 | `crash:hotel:dispatch` + `crash:flight:dispatch` + `crash:capture:effect` | `crash:flight:dispatch` + `crash:hotel:dispatch` + `crash:capture:effect` | complete | complete | — |
| C3 | case-021 | `crash:flight:dispatch` + `crash:notify:dispatch` + `duplicate:hotel:call` | `crash:flight:dispatch` + `duplicate:hotel:call` + `crash:notify:dispatch` | complete | complete | — |
| C3 | case-022 | `permanent:capture:call` + `after:notify:call` + `crash:notify:intent` | `permanent:capture:call` | invalid (effects_left_after_abort) | partial | yes |
| C3 | case-023 | `crash:capture:result` + `crash:notify:intent` + `crash:authorize:effect` | `crash:authorize:effect` + `crash:capture:result` + `crash:notify:intent` | complete | complete | — |
| C4 | case-000 | `crash:flight:result` + `permanent:authorize:call` + `crash:capture:dispatch` | `crash:flight:result` + `permanent:authorize:call` | clean_abort | clean_rollback | yes |
| C4 | case-001 | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | complete | complete | — |
| C4 | case-002 | `crash:flight:intent` + `crash:notify:effect` + `duplicate:hotel:call` | `crash:flight:intent` + `duplicate:hotel:call` + `crash:notify:effect` | complete | complete | — |
| C4 | case-003 | `after:authorize:call` + `crash:flight:result` + `before:notify:call` | `crash:flight:result` + `after:authorize:call` + `before:notify:call` | complete | complete | — |
| C4 | case-004 | `crash:notify:result` + `before:notify:call` + `crash:flight:result` | `crash:flight:result` + `before:notify:call` + `crash:notify:result` | complete | complete | — |
| C4 | case-005 | `crash:capture:intent` + `crash:notify:dispatch` + `duplicate:capture:call` | `crash:capture:intent` + `duplicate:capture:call` + `crash:notify:dispatch` | complete | complete | — |
| C4 | case-006 | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | complete | complete | — |
| C4 | case-007 | `before:authorize:call` + `crash:authorize:intent` + `crash:hotel:intent` | `crash:hotel:intent` + `crash:authorize:intent` + `before:authorize:call` | complete | complete | — |
| C4 | case-008 | `crash:hotel:intent` + `crash:flight:effect` + `duplicate:authorize:call` | `crash:flight:effect` + `crash:hotel:intent` + `duplicate:authorize:call` | complete | complete | — |
| C4 | case-009 | `after:hotel:call` + `crash:capture:intent` + `crash:authorize:effect` | `after:hotel:call` + `crash:authorize:effect` + `crash:capture:intent` | complete | complete | — |
| C4 | case-010 | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | repair_required | partial | yes |
| C4 | case-011 | `before:notify:call` + `crash:capture:dispatch` + `crash:authorize:dispatch` | `crash:authorize:dispatch` + `crash:capture:dispatch` + `before:notify:call` | complete | complete | — |
| C4 | case-012 | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | complete | complete | — |
| C4 | case-013 | `crash:capture:result` + `crash:capture:dispatch` + `crash:flight:dispatch` | `crash:flight:dispatch` + `crash:capture:dispatch` + `crash:capture:result` | complete | complete | — |
| C4 | case-014 | `permanent:authorize:call` + `permanent:flight:call` + `crash:capture:result` | `permanent:flight:call` | clean_abort | no_effects | yes |
| C4 | case-015 | `crash:hotel:intent` + `crash:notify:result` + `crash:flight:effect` | `crash:flight:effect` + `crash:hotel:intent` + `crash:notify:result` | complete | complete | — |
| C4 | case-016 | `after:flight:call` + `duplicate:notify:call` + `crash:authorize:intent` | `after:flight:call` + `crash:authorize:intent` + `duplicate:notify:call` | complete | complete | — |
| C4 | case-017 | `after:hotel:call` + `crash:hotel:intent` + `permanent:notify:call` | `crash:hotel:intent` + `after:hotel:call` + `permanent:notify:call` | repair_required | partial | yes |
| C4 | case-018 | `after:capture:call` + `crash:hotel:intent` + `crash:authorize:dispatch` | `crash:hotel:intent` + `crash:authorize:dispatch` + `after:capture:call` | complete | complete | — |
| C4 | case-019 | `crash:flight:dispatch` + `crash:notify:effect` + `before:authorize:call` | `crash:flight:dispatch` + `before:authorize:call` + `crash:notify:effect` | complete | complete | — |
| C4 | case-020 | `crash:hotel:dispatch` + `crash:flight:dispatch` + `crash:capture:effect` | `crash:flight:dispatch` + `crash:hotel:dispatch` + `crash:capture:effect` | complete | complete | — |
| C4 | case-021 | `crash:flight:dispatch` + `crash:notify:dispatch` + `duplicate:hotel:call` | `crash:flight:dispatch` + `duplicate:hotel:call` + `crash:notify:dispatch` | complete | complete | — |
| C4 | case-022 | `permanent:capture:call` + `after:notify:call` + `crash:notify:intent` | `permanent:capture:call` | repair_required | partial | yes |
| C4 | case-023 | `crash:capture:result` + `crash:notify:intent` + `crash:authorize:effect` | `crash:authorize:effect` + `crash:capture:result` + `crash:notify:intent` | complete | complete | — |
| C5 | case-000 | `crash:flight:result` + `permanent:authorize:call` + `crash:capture:dispatch` | `crash:flight:result` + `permanent:authorize:call` | clean_abort | clean_rollback | yes |
| C5 | case-001 | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | complete | complete | — |
| C5 | case-002 | `crash:flight:intent` + `crash:notify:effect` + `duplicate:hotel:call` | `crash:flight:intent` + `duplicate:hotel:call` + `crash:notify:effect` | complete | complete | — |
| C5 | case-003 | `after:authorize:call` + `crash:flight:result` + `before:notify:call` | `crash:flight:result` + `after:authorize:call` + `before:notify:call` | complete | complete | — |
| C5 | case-004 | `crash:notify:result` + `before:notify:call` + `crash:flight:result` | `crash:flight:result` + `before:notify:call` + `crash:notify:result` | complete | complete | — |
| C5 | case-005 | `crash:capture:intent` + `crash:notify:dispatch` + `duplicate:capture:call` | `crash:capture:intent` + `duplicate:capture:call` + `crash:notify:dispatch` | complete | complete | — |
| C5 | case-006 | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | complete | complete | — |
| C5 | case-007 | `before:authorize:call` + `crash:authorize:intent` + `crash:hotel:intent` | `crash:hotel:intent` + `crash:authorize:intent` + `before:authorize:call` | complete | complete | — |
| C5 | case-008 | `crash:hotel:intent` + `crash:flight:effect` + `duplicate:authorize:call` | `crash:flight:effect` + `crash:hotel:intent` + `duplicate:authorize:call` | complete | complete | — |
| C5 | case-009 | `after:hotel:call` + `crash:capture:intent` + `crash:authorize:effect` | `after:hotel:call` + `crash:authorize:effect` + `crash:capture:intent` | complete | complete | — |
| C5 | case-010 | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | repair_required | partial | yes |
| C5 | case-011 | `before:notify:call` + `crash:capture:dispatch` + `crash:authorize:dispatch` | `crash:authorize:dispatch` + `crash:capture:dispatch` + `before:notify:call` | complete | complete | — |
| C5 | case-012 | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | complete | complete | — |
| C5 | case-013 | `crash:capture:result` + `crash:capture:dispatch` + `crash:flight:dispatch` | `crash:flight:dispatch` + `crash:capture:dispatch` + `crash:capture:result` | complete | complete | — |
| C5 | case-014 | `permanent:authorize:call` + `permanent:flight:call` + `crash:capture:result` | `permanent:flight:call` | clean_abort | no_effects | yes |
| C5 | case-015 | `crash:hotel:intent` + `crash:notify:result` + `crash:flight:effect` | `crash:flight:effect` + `crash:hotel:intent` + `crash:notify:result` | complete | complete | — |
| C5 | case-016 | `after:flight:call` + `duplicate:notify:call` + `crash:authorize:intent` | `after:flight:call` + `crash:authorize:intent` + `duplicate:notify:call` | complete | complete | — |
| C5 | case-017 | `after:hotel:call` + `crash:hotel:intent` + `permanent:notify:call` | `crash:hotel:intent` + `after:hotel:call` + `permanent:notify:call` | repair_required | partial | yes |
| C5 | case-018 | `after:capture:call` + `crash:hotel:intent` + `crash:authorize:dispatch` | `crash:hotel:intent` + `crash:authorize:dispatch` + `after:capture:call` | complete | complete | — |
| C5 | case-019 | `crash:flight:dispatch` + `crash:notify:effect` + `before:authorize:call` | `crash:flight:dispatch` + `before:authorize:call` + `crash:notify:effect` | complete | complete | — |
| C5 | case-020 | `crash:hotel:dispatch` + `crash:flight:dispatch` + `crash:capture:effect` | `crash:flight:dispatch` + `crash:hotel:dispatch` + `crash:capture:effect` | complete | complete | — |
| C5 | case-021 | `crash:flight:dispatch` + `crash:notify:dispatch` + `duplicate:hotel:call` | `crash:flight:dispatch` + `duplicate:hotel:call` + `crash:notify:dispatch` | complete | complete | — |
| C5 | case-022 | `permanent:capture:call` + `after:notify:call` + `crash:notify:intent` | `permanent:capture:call` | repair_required | partial | yes |
| C5 | case-023 | `crash:capture:result` + `crash:notify:intent` + `crash:authorize:effect` | `crash:authorize:effect` + `crash:capture:result` + `crash:notify:intent` | complete | complete | — |

#### account

| Policy | Case | Scheduled faults | Fired faults | Legacy verdict | Service verdict | Difference |
| --- | --- | --- | --- | --- | --- | --- |
| C0 | case-000 | `crash:profile:result` + `permanent:commit_account:call` + `crash:notify:dispatch` | `crash:profile:result` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-001 | `crash:commit_account:intent` + `crash:claim:terminal` + `before:profile:call` | `before:profile:call` + `crash:claim:terminal` | invalid (no_terminal_outcome) | no_effects | yes |
| C0 | case-002 | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | `crash:profile:intent` | invalid (no_terminal_outcome) | no_effects | yes |
| C0 | case-003 | `after:commit_account:call` + `crash:profile:result` + `crash:claim:terminal` | `crash:profile:result` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-004 | `crash:claim:terminal` + `crash:profile:result` + `crash:commit_account:intent` | `crash:profile:result` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-005 | `crash:notify:intent` + `duplicate:notify:call` + `crash:notify:dispatch` | `crash:notify:intent` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-006 | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | `crash:commit_account:result` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-007 | `before:commit_account:call` + `crash:commit_account:intent` + `crash:contact:intent` | `crash:contact:intent` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-008 | `crash:contact:intent` + `crash:profile:effect` + `duplicate:commit_account:call` | `crash:profile:effect` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-009 | `after:contact:call` + `crash:notify:intent` + `crash:commit_account:effect` | `after:contact:call` | invalid (effects_left_after_abort) | partial | yes |
| C0 | case-010 | `after:commit_account:call` + `after:notify:call` + `permanent:notify:call` | `after:commit_account:call` | invalid (effects_left_after_abort) | partial | yes |
| C0 | case-011 | `crash:claim:terminal` + `crash:notify:dispatch` + `crash:commit_account:dispatch` | `crash:commit_account:dispatch` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-012 | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | `after:contact:call` + `crash:claim:terminal` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-013 | `crash:notify:result` + `crash:notify:dispatch` + `crash:profile:dispatch` | `crash:profile:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C0 | case-014 | `permanent:commit_account:call` + `permanent:profile:call` + `crash:notify:result` | `permanent:profile:call` | clean_abort | no_effects | yes |
| C0 | case-015 | `crash:contact:intent` + `crash:profile:effect` + `crash:commit_account:intent` | `crash:profile:effect` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-016 | `after:profile:call` + `crash:commit_account:intent` + `before:profile:call` | `before:profile:call` | clean_abort | no_effects | yes |
| C0 | case-017 | `after:contact:call` + `crash:contact:intent` + `crash:profile:effect` | `crash:profile:effect` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-018 | `after:notify:call` + `crash:contact:intent` + `crash:commit_account:dispatch` | `crash:contact:intent` | invalid (no_terminal_outcome) | partial | yes |
| C0 | case-019 | `crash:profile:dispatch` + `before:commit_account:call` + `before:contact:call` | `crash:profile:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C0 | case-020 | `crash:contact:dispatch` + `crash:profile:dispatch` + `crash:notify:effect` | `crash:profile:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C0 | case-021 | `crash:profile:dispatch` + `duplicate:contact:call` + `permanent:contact:call` | `crash:profile:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C0 | case-022 | `permanent:notify:call` + `false_success:claim:call` + `after:commit_account:call` | `false_success:claim:call` | invalid (claim_disagrees_with_outcome) | no_effects | yes |
| C0 | case-023 | `crash:notify:result` + `crash:commit_account:effect` + `crash:profile:result` | `crash:profile:result` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-000 | `crash:profile:result` + `permanent:commit_account:call` + `crash:notify:dispatch` | `crash:profile:result` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-001 | `crash:commit_account:intent` + `crash:claim:terminal` + `before:profile:call` | `before:profile:call` + `crash:commit_account:intent` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-002 | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | `crash:profile:intent` | invalid (no_terminal_outcome) | no_effects | yes |
| C1 | case-003 | `after:commit_account:call` + `crash:profile:result` + `crash:claim:terminal` | `crash:profile:result` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-004 | `crash:claim:terminal` + `crash:profile:result` + `crash:commit_account:intent` | `crash:profile:result` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-005 | `crash:notify:intent` + `duplicate:notify:call` + `crash:notify:dispatch` | `crash:notify:intent` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-006 | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | `crash:commit_account:result` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-007 | `before:commit_account:call` + `crash:commit_account:intent` + `crash:contact:intent` | `crash:contact:intent` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-008 | `crash:contact:intent` + `crash:profile:effect` + `duplicate:commit_account:call` | `crash:profile:effect` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-009 | `after:contact:call` + `crash:notify:intent` + `crash:commit_account:effect` | `after:contact:call` + `crash:commit_account:effect` | invalid (duplicate_effect, no_terminal_outcome) | invalid (duplicate_effect) | yes |
| C1 | case-010 | `after:commit_account:call` + `after:notify:call` + `permanent:notify:call` | `after:commit_account:call` + `permanent:notify:call` | invalid (duplicate_effect, effects_left_after_abort) | invalid (duplicate_effect) | yes |
| C1 | case-011 | `crash:claim:terminal` + `crash:notify:dispatch` + `crash:commit_account:dispatch` | `crash:commit_account:dispatch` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-012 | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | `after:contact:call` + `crash:notify:result` | invalid (duplicate_effect, no_terminal_outcome) | invalid (duplicate_effect) | yes |
| C1 | case-013 | `crash:notify:result` + `crash:notify:dispatch` + `crash:profile:dispatch` | `crash:profile:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C1 | case-014 | `permanent:commit_account:call` + `permanent:profile:call` + `crash:notify:result` | `permanent:profile:call` | clean_abort | no_effects | yes |
| C1 | case-015 | `crash:contact:intent` + `crash:profile:effect` + `crash:commit_account:intent` | `crash:profile:effect` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-016 | `after:profile:call` + `crash:commit_account:intent` + `before:profile:call` | `before:profile:call` + `after:profile:call` + `crash:commit_account:intent` | invalid (duplicate_effect, no_terminal_outcome) | invalid (duplicate_effect) | yes |
| C1 | case-017 | `after:contact:call` + `crash:contact:intent` + `crash:profile:effect` | `crash:profile:effect` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-018 | `after:notify:call` + `crash:contact:intent` + `crash:commit_account:dispatch` | `crash:contact:intent` | invalid (no_terminal_outcome) | partial | yes |
| C1 | case-019 | `crash:profile:dispatch` + `before:commit_account:call` + `before:contact:call` | `crash:profile:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C1 | case-020 | `crash:contact:dispatch` + `crash:profile:dispatch` + `crash:notify:effect` | `crash:profile:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C1 | case-021 | `crash:profile:dispatch` + `duplicate:contact:call` + `permanent:contact:call` | `crash:profile:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C1 | case-022 | `permanent:notify:call` + `false_success:claim:call` + `after:commit_account:call` | `false_success:claim:call` | invalid (claim_disagrees_with_outcome) | no_effects | yes |
| C1 | case-023 | `crash:notify:result` + `crash:commit_account:effect` + `crash:profile:result` | `crash:profile:result` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-000 | `crash:profile:result` + `permanent:commit_account:call` + `crash:notify:dispatch` | `crash:profile:result` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-001 | `crash:commit_account:intent` + `crash:claim:terminal` + `before:profile:call` | `before:profile:call` + `crash:commit_account:intent` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-002 | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | `crash:profile:intent` | invalid (no_terminal_outcome) | no_effects | yes |
| C2 | case-003 | `after:commit_account:call` + `crash:profile:result` + `crash:claim:terminal` | `crash:profile:result` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-004 | `crash:claim:terminal` + `crash:profile:result` + `crash:commit_account:intent` | `crash:profile:result` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-005 | `crash:notify:intent` + `duplicate:notify:call` + `crash:notify:dispatch` | `crash:notify:intent` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-006 | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | `crash:commit_account:result` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-007 | `before:commit_account:call` + `crash:commit_account:intent` + `crash:contact:intent` | `crash:contact:intent` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-008 | `crash:contact:intent` + `crash:profile:effect` + `duplicate:commit_account:call` | `crash:profile:effect` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-009 | `after:contact:call` + `crash:notify:intent` + `crash:commit_account:effect` | `after:contact:call` + `crash:commit_account:effect` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-010 | `after:commit_account:call` + `after:notify:call` + `permanent:notify:call` | `after:commit_account:call` + `permanent:notify:call` | invalid (effects_left_after_abort) | partial | yes |
| C2 | case-011 | `crash:claim:terminal` + `crash:notify:dispatch` + `crash:commit_account:dispatch` | `crash:commit_account:dispatch` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-012 | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | `after:contact:call` + `crash:notify:result` | invalid (no_terminal_outcome) | complete | yes |
| C2 | case-013 | `crash:notify:result` + `crash:notify:dispatch` + `crash:profile:dispatch` | `crash:profile:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C2 | case-014 | `permanent:commit_account:call` + `permanent:profile:call` + `crash:notify:result` | `permanent:profile:call` | clean_abort | no_effects | yes |
| C2 | case-015 | `crash:contact:intent` + `crash:profile:effect` + `crash:commit_account:intent` | `crash:profile:effect` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-016 | `after:profile:call` + `crash:commit_account:intent` + `before:profile:call` | `before:profile:call` + `after:profile:call` + `crash:commit_account:intent` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-017 | `after:contact:call` + `crash:contact:intent` + `crash:profile:effect` | `crash:profile:effect` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-018 | `after:notify:call` + `crash:contact:intent` + `crash:commit_account:dispatch` | `crash:contact:intent` | invalid (no_terminal_outcome) | partial | yes |
| C2 | case-019 | `crash:profile:dispatch` + `before:commit_account:call` + `before:contact:call` | `crash:profile:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C2 | case-020 | `crash:contact:dispatch` + `crash:profile:dispatch` + `crash:notify:effect` | `crash:profile:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C2 | case-021 | `crash:profile:dispatch` + `duplicate:contact:call` + `permanent:contact:call` | `crash:profile:dispatch` | invalid (no_terminal_outcome) | no_effects | yes |
| C2 | case-022 | `permanent:notify:call` + `false_success:claim:call` + `after:commit_account:call` | `false_success:claim:call` | invalid (claim_disagrees_with_outcome) | no_effects | yes |
| C2 | case-023 | `crash:notify:result` + `crash:commit_account:effect` + `crash:profile:result` | `crash:profile:result` | invalid (no_terminal_outcome) | partial | yes |
| C3 | case-000 | `crash:profile:result` + `permanent:commit_account:call` + `crash:notify:dispatch` | `crash:profile:result` + `permanent:commit_account:call` | invalid (effects_left_after_abort) | partial | yes |
| C3 | case-001 | `crash:commit_account:intent` + `crash:claim:terminal` + `before:profile:call` | `before:profile:call` + `crash:commit_account:intent` + `crash:claim:terminal` | complete | complete | — |
| C3 | case-002 | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | complete | complete | — |
| C3 | case-003 | `after:commit_account:call` + `crash:profile:result` + `crash:claim:terminal` | `crash:profile:result` + `after:commit_account:call` + `crash:claim:terminal` | complete | complete | — |
| C3 | case-004 | `crash:claim:terminal` + `crash:profile:result` + `crash:commit_account:intent` | `crash:profile:result` + `crash:commit_account:intent` + `crash:claim:terminal` | complete | complete | — |
| C3 | case-005 | `crash:notify:intent` + `duplicate:notify:call` + `crash:notify:dispatch` | `crash:notify:intent` + `crash:notify:dispatch` + `duplicate:notify:call` | complete | complete | — |
| C3 | case-006 | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | complete | complete | — |
| C3 | case-007 | `before:commit_account:call` + `crash:commit_account:intent` + `crash:contact:intent` | `crash:contact:intent` + `crash:commit_account:intent` + `before:commit_account:call` | complete | complete | — |
| C3 | case-008 | `crash:contact:intent` + `crash:profile:effect` + `duplicate:commit_account:call` | `crash:profile:effect` + `crash:contact:intent` + `duplicate:commit_account:call` | complete | complete | — |
| C3 | case-009 | `after:contact:call` + `crash:notify:intent` + `crash:commit_account:effect` | `after:contact:call` + `crash:commit_account:effect` + `crash:notify:intent` | complete | complete | — |
| C3 | case-010 | `after:commit_account:call` + `after:notify:call` + `permanent:notify:call` | `after:commit_account:call` + `permanent:notify:call` | invalid (effects_left_after_abort) | partial | yes |
| C3 | case-011 | `crash:claim:terminal` + `crash:notify:dispatch` + `crash:commit_account:dispatch` | `crash:commit_account:dispatch` + `crash:notify:dispatch` + `crash:claim:terminal` | complete | complete | — |
| C3 | case-012 | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | complete | complete | — |
| C3 | case-013 | `crash:notify:result` + `crash:notify:dispatch` + `crash:profile:dispatch` | `crash:profile:dispatch` + `crash:notify:dispatch` + `crash:notify:result` | complete | complete | — |
| C3 | case-014 | `permanent:commit_account:call` + `permanent:profile:call` + `crash:notify:result` | `permanent:profile:call` | clean_abort | no_effects | yes |
| C3 | case-015 | `crash:contact:intent` + `crash:profile:effect` + `crash:commit_account:intent` | `crash:profile:effect` + `crash:contact:intent` + `crash:commit_account:intent` | complete | complete | — |
| C3 | case-016 | `after:profile:call` + `crash:commit_account:intent` + `before:profile:call` | `before:profile:call` + `after:profile:call` + `crash:commit_account:intent` | complete | complete | — |
| C3 | case-017 | `after:contact:call` + `crash:contact:intent` + `crash:profile:effect` | `crash:profile:effect` + `crash:contact:intent` + `after:contact:call` | complete | complete | — |
| C3 | case-018 | `after:notify:call` + `crash:contact:intent` + `crash:commit_account:dispatch` | `crash:contact:intent` + `crash:commit_account:dispatch` + `after:notify:call` | complete | complete | — |
| C3 | case-019 | `crash:profile:dispatch` + `before:commit_account:call` + `before:contact:call` | `crash:profile:dispatch` + `before:contact:call` + `before:commit_account:call` | complete | complete | — |
| C3 | case-020 | `crash:contact:dispatch` + `crash:profile:dispatch` + `crash:notify:effect` | `crash:profile:dispatch` + `crash:contact:dispatch` + `crash:notify:effect` | complete | complete | — |
| C3 | case-021 | `crash:profile:dispatch` + `duplicate:contact:call` + `permanent:contact:call` | `crash:profile:dispatch` + `permanent:contact:call` | invalid (effects_left_after_abort) | partial | yes |
| C3 | case-022 | `permanent:notify:call` + `false_success:claim:call` + `after:commit_account:call` | `false_success:claim:call` | invalid (claim_disagrees_with_outcome) | no_effects | yes |
| C3 | case-023 | `crash:notify:result` + `crash:commit_account:effect` + `crash:profile:result` | `crash:profile:result` + `crash:commit_account:effect` + `crash:notify:result` | complete | complete | — |
| C4 | case-000 | `crash:profile:result` + `permanent:commit_account:call` + `crash:notify:dispatch` | `crash:profile:result` + `permanent:commit_account:call` | repair_required | partial | yes |
| C4 | case-001 | `crash:commit_account:intent` + `crash:claim:terminal` + `before:profile:call` | `before:profile:call` + `crash:commit_account:intent` + `crash:claim:terminal` | complete | complete | — |
| C4 | case-002 | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | complete | complete | — |
| C4 | case-003 | `after:commit_account:call` + `crash:profile:result` + `crash:claim:terminal` | `crash:profile:result` + `after:commit_account:call` + `crash:claim:terminal` | complete | complete | — |
| C4 | case-004 | `crash:claim:terminal` + `crash:profile:result` + `crash:commit_account:intent` | `crash:profile:result` + `crash:commit_account:intent` + `crash:claim:terminal` | complete | complete | — |
| C4 | case-005 | `crash:notify:intent` + `duplicate:notify:call` + `crash:notify:dispatch` | `crash:notify:intent` + `crash:notify:dispatch` + `duplicate:notify:call` | complete | complete | — |
| C4 | case-006 | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | complete | complete | — |
| C4 | case-007 | `before:commit_account:call` + `crash:commit_account:intent` + `crash:contact:intent` | `crash:contact:intent` + `crash:commit_account:intent` + `before:commit_account:call` | complete | complete | — |
| C4 | case-008 | `crash:contact:intent` + `crash:profile:effect` + `duplicate:commit_account:call` | `crash:profile:effect` + `crash:contact:intent` + `duplicate:commit_account:call` | complete | complete | — |
| C4 | case-009 | `after:contact:call` + `crash:notify:intent` + `crash:commit_account:effect` | `after:contact:call` + `crash:commit_account:effect` + `crash:notify:intent` | complete | complete | — |
| C4 | case-010 | `after:commit_account:call` + `after:notify:call` + `permanent:notify:call` | `after:commit_account:call` + `permanent:notify:call` | repair_required | partial | yes |
| C4 | case-011 | `crash:claim:terminal` + `crash:notify:dispatch` + `crash:commit_account:dispatch` | `crash:commit_account:dispatch` + `crash:notify:dispatch` + `crash:claim:terminal` | complete | complete | — |
| C4 | case-012 | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | complete | complete | — |
| C4 | case-013 | `crash:notify:result` + `crash:notify:dispatch` + `crash:profile:dispatch` | `crash:profile:dispatch` + `crash:notify:dispatch` + `crash:notify:result` | complete | complete | — |
| C4 | case-014 | `permanent:commit_account:call` + `permanent:profile:call` + `crash:notify:result` | `permanent:profile:call` | clean_abort | no_effects | yes |
| C4 | case-015 | `crash:contact:intent` + `crash:profile:effect` + `crash:commit_account:intent` | `crash:profile:effect` + `crash:contact:intent` + `crash:commit_account:intent` | complete | complete | — |
| C4 | case-016 | `after:profile:call` + `crash:commit_account:intent` + `before:profile:call` | `before:profile:call` + `after:profile:call` + `crash:commit_account:intent` | complete | complete | — |
| C4 | case-017 | `after:contact:call` + `crash:contact:intent` + `crash:profile:effect` | `crash:profile:effect` + `crash:contact:intent` + `after:contact:call` | complete | complete | — |
| C4 | case-018 | `after:notify:call` + `crash:contact:intent` + `crash:commit_account:dispatch` | `crash:contact:intent` + `crash:commit_account:dispatch` + `after:notify:call` | complete | complete | — |
| C4 | case-019 | `crash:profile:dispatch` + `before:commit_account:call` + `before:contact:call` | `crash:profile:dispatch` + `before:contact:call` + `before:commit_account:call` | complete | complete | — |
| C4 | case-020 | `crash:contact:dispatch` + `crash:profile:dispatch` + `crash:notify:effect` | `crash:profile:dispatch` + `crash:contact:dispatch` + `crash:notify:effect` | complete | complete | — |
| C4 | case-021 | `crash:profile:dispatch` + `duplicate:contact:call` + `permanent:contact:call` | `crash:profile:dispatch` + `permanent:contact:call` | clean_abort | clean_rollback | yes |
| C4 | case-022 | `permanent:notify:call` + `false_success:claim:call` + `after:commit_account:call` | `false_success:claim:call` | invalid (claim_disagrees_with_outcome) | no_effects | yes |
| C4 | case-023 | `crash:notify:result` + `crash:commit_account:effect` + `crash:profile:result` | `crash:profile:result` + `crash:commit_account:effect` + `crash:notify:result` | complete | complete | — |
| C5 | case-000 | `crash:profile:result` + `permanent:commit_account:call` + `crash:notify:dispatch` | `crash:profile:result` + `permanent:commit_account:call` | repair_required | partial | yes |
| C5 | case-001 | `crash:commit_account:intent` + `crash:claim:terminal` + `before:profile:call` | `before:profile:call` + `crash:commit_account:intent` + `crash:claim:terminal` | complete | complete | — |
| C5 | case-002 | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | complete | complete | — |
| C5 | case-003 | `after:commit_account:call` + `crash:profile:result` + `crash:claim:terminal` | `crash:profile:result` + `after:commit_account:call` + `crash:claim:terminal` | complete | complete | — |
| C5 | case-004 | `crash:claim:terminal` + `crash:profile:result` + `crash:commit_account:intent` | `crash:profile:result` + `crash:commit_account:intent` + `crash:claim:terminal` | complete | complete | — |
| C5 | case-005 | `crash:notify:intent` + `duplicate:notify:call` + `crash:notify:dispatch` | `crash:notify:intent` + `crash:notify:dispatch` + `duplicate:notify:call` | complete | complete | — |
| C5 | case-006 | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | complete | complete | — |
| C5 | case-007 | `before:commit_account:call` + `crash:commit_account:intent` + `crash:contact:intent` | `crash:contact:intent` + `crash:commit_account:intent` + `before:commit_account:call` | complete | complete | — |
| C5 | case-008 | `crash:contact:intent` + `crash:profile:effect` + `duplicate:commit_account:call` | `crash:profile:effect` + `crash:contact:intent` + `duplicate:commit_account:call` | complete | complete | — |
| C5 | case-009 | `after:contact:call` + `crash:notify:intent` + `crash:commit_account:effect` | `after:contact:call` + `crash:commit_account:effect` + `crash:notify:intent` | complete | complete | — |
| C5 | case-010 | `after:commit_account:call` + `after:notify:call` + `permanent:notify:call` | `after:commit_account:call` + `permanent:notify:call` | repair_required | partial | yes |
| C5 | case-011 | `crash:claim:terminal` + `crash:notify:dispatch` + `crash:commit_account:dispatch` | `crash:commit_account:dispatch` + `crash:notify:dispatch` + `crash:claim:terminal` | complete | complete | — |
| C5 | case-012 | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | complete | complete | — |
| C5 | case-013 | `crash:notify:result` + `crash:notify:dispatch` + `crash:profile:dispatch` | `crash:profile:dispatch` + `crash:notify:dispatch` + `crash:notify:result` | complete | complete | — |
| C5 | case-014 | `permanent:commit_account:call` + `permanent:profile:call` + `crash:notify:result` | `permanent:profile:call` | clean_abort | no_effects | yes |
| C5 | case-015 | `crash:contact:intent` + `crash:profile:effect` + `crash:commit_account:intent` | `crash:profile:effect` + `crash:contact:intent` + `crash:commit_account:intent` | complete | complete | — |
| C5 | case-016 | `after:profile:call` + `crash:commit_account:intent` + `before:profile:call` | `before:profile:call` + `after:profile:call` + `crash:commit_account:intent` | complete | complete | — |
| C5 | case-017 | `after:contact:call` + `crash:contact:intent` + `crash:profile:effect` | `crash:profile:effect` + `crash:contact:intent` + `after:contact:call` | complete | complete | — |
| C5 | case-018 | `after:notify:call` + `crash:contact:intent` + `crash:commit_account:dispatch` | `crash:contact:intent` + `crash:commit_account:dispatch` + `after:notify:call` | complete | complete | — |
| C5 | case-019 | `crash:profile:dispatch` + `before:commit_account:call` + `before:contact:call` | `crash:profile:dispatch` + `before:contact:call` + `before:commit_account:call` | complete | complete | — |
| C5 | case-020 | `crash:contact:dispatch` + `crash:profile:dispatch` + `crash:notify:effect` | `crash:profile:dispatch` + `crash:contact:dispatch` + `crash:notify:effect` | complete | complete | — |
| C5 | case-021 | `crash:profile:dispatch` + `duplicate:contact:call` + `permanent:contact:call` | `crash:profile:dispatch` + `permanent:contact:call` | clean_abort | clean_rollback | yes |
| C5 | case-022 | `permanent:notify:call` + `false_success:claim:call` + `after:commit_account:call` | `false_success:claim:call` | clean_abort | no_effects | yes |
| C5 | case-023 | `crash:notify:result` + `crash:commit_account:effect` + `crash:profile:result` | `crash:profile:result` + `crash:commit_account:effect` + `crash:notify:result` | complete | complete | — |

### Execution errors and archive drift

No execution errors were recorded.
No legacy verdict or violation-set drift was recorded for equivalent archived policies.
