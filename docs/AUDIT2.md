# Oracle audit on `oracle-audit`

## Environment and Git baseline

- OS: Microsoft Windows NT 10.0.26300.0 (`Windows-10-10.0.26300-SP0`).
- Python: 3.11.18 from the project virtual environment.
- Startup `HEAD` and `pre-oracle-refactor`: `cfdb7f76295e4ce861216afa915eaf1d4543a3c7`.
- Implementation commit: `117fcd1ee08b130fd695a944dfe8c853efd64b38`. The final campaign ran the implementation contents recorded by this commit. The report is committed separately.

```powershell
git status
git tag --list
git rev-parse HEAD pre-oracle-refactor
[System.Environment]::OSVersion.VersionString
& '.\.venv\Scripts\python.exe' -c 'import platform; print(platform.platform()); print(platform.python_version())'
```

The branch check printed `On branch oracle-audit` and `nothing to commit, working tree clean`; the tag listing contained `pre-oracle-refactor`. No branch or tag was created by this audit.

## Implementation and scope

The tagged baseline already had two checkers, including the service-owned commit log. This audit preserves the legacy checker unchanged and does not add or change any code in the mock services. The existing `ServiceStore.apply()` in `src/txagent/storage.py` appends every physical effect and its commit record atomically in the service's own SQLite transaction. Returning an existing idempotent receipt does not add a physical commit. The service checker, `checker.check(workflow, state, commits)`, derives the ordered writes, live prerequisites, and compensations from the workflow definition and compares them with service snapshots and commits. It has no runtime journal, runtime outcome, publication, or runtime audit input. Its service verdict can say no effects, partial, invalid, complete, or clean rollback. An empty service state does not establish what the executor did.

The separate `claim_checker.check_output(path, service)` reads captured **final CLI stdout**, extracts only the claim after ` | claim=`, and compares it with the service verdict. It does not use the preceding outcome label. The audit driver calls the normal CLI renderer, saves the text to `final-output.txt`, and passes that file and the independently produced verdict to the comparator. It treats the CLI's `claim=None` marker as absence. This output assessment does not feed anything back into the service checker. The driver uses runtime audit records only to count fired faults and retain the legacy comparison.

The boundary test allow-lists the service checker imports, asserts its three-argument interface, and bars references to runtime objects or ordinary file-reading paths. A separate claim test gives the comparator a deliberately misleading outcome field and places a journal-named decoy beside the public output.

Files changed relative to the tag:

| File | Change |
| --- | --- |
| `src/txagent/claim_checker.py` | Added `ClaimCheck` and `check_output()` for the separate final-output assessment. |
| `scripts/audit2.py` | Added `capture_claim()` and recorded the separate assessment and observed activations on runner errors. Replay selection, seeds and fault coordinates were kept unchanged. |
| `tests/test_oracle_boundary.py` | Added the pure-oracle dependency/I/O guard and the final-output source test. No legacy test expectations were changed. |
| `AUDIT2.md` | Replaced the earlier audit report with this branch audit. The earlier version remains available at the tag. |

## Commands and provenance

```powershell
& '.\.venv\Scripts\ruff.exe' check
& '.\.venv\Scripts\python.exe' -m mypy
& '.\.venv\Scripts\python.exe' -m pytest -q
if (Test-Path artifacts/oracle-audit-final-mutants) { throw 'Mutant path already exists' }; & '.\.venv\Scripts\python.exe' -m pytest -vv -k checker_detects --basetemp artifacts/oracle-audit-final-mutants; exit $LASTEXITCODE
& '.\.venv\Scripts\python.exe' scripts/audit2.py --source artifacts --out artifacts/oracle-audit-final --jobs 10
git add -- scripts/audit2.py src/txagent/claim_checker.py tests/test_oracle_boundary.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; git commit -m "Check public claims outside the service oracle"
```

Ruff and mypy passed. The final test suite reported 45 passed in 143.34s. The targeted rerun reported 6 passed, 39 deselected in 7.28s; those are the unchanged legacy test assertions, not a claim of six independent detections. For the new verdicts, I read those same mutant artifacts and captured their public output with this probe:

```powershell
$probe = @'
from pathlib import Path
from scripts.audit2 import capture_claim
from txagent.experiment import read_artifact
import json
root = Path('artifacts/oracle-audit-final-mutants')
for path in sorted(root.glob('*/mutant/run.json')):
    artifact = read_artifact(path)
    print(json.dumps(dict(case=path.parent.parent.name, legacy=artifact.checker.classification,
        legacy_issues=artifact.checker.violations, service=artifact.service_checker.classification,
        issues=artifact.service_checker.violations,
        claim=capture_claim(path.parent).model_dump(mode='json'))))
'@
& '.\.venv\Scripts\python.exe' -c $probe
```

The campaign loaded the archived fault cases by manifest, checked each saved schedule ID, and retained each saved seed, request, and set of fault coordinates. The compound cases were cloned across the six policies by changing only configuration and generating fresh transaction IDs. The exhaustive order, trip, and account fixtures retained their archived policy sets and rollback fixtures. They were executed in separate directories, not read back as substitute results. The complete records, including both checkers, output claims and factual fault activations, are in `artifacts/oracle-audit-final/results.jsonl`.

A preliminary campaign used the same runner with `--out artifacts/oracle-audit-rerun` and was stopped with Ctrl+C (exit 1) after deciding to keep even claim-export glue out of `experiment.py`, which contains schedule-generation code. Its 61 finalized records are listed separately below and were excluded from the completed campaign's totals. The preliminary full test run reported 45 passed in 118.95s; the preliminary mutant command used `--basetemp artifacts/oracle-audit-mutants` and reported 6 passed, 39 deselected in 9.36s.

## Reproduction results

The completed campaign recorded **883 runs**, including 30 controls, with **0 runner errors**. It ran 421 exhaustive single-coordinate cases (the archived regular and rollback fixtures) and 432 compound policy-case executions. 0 equivalent-policy legacy comparisons drifted from the archived verdict or issue list. 508 runs appear as disagreements under the explicit comparison rule below, including any differing controls.

### Reading the classifications

**Service-only** is the immutable report from the oracle: complete, clean rollback, no observed effects, partial, or invalid. **Final claim** comes from the captured CLI output; the comparator ignores the Outcome field. An agreement establishes compatibility with service evidence, not completion of any unobserved recovery procedure. **Combined verdict** is an audit display: structural invalidity or a contradicting claim → invariant violation; complete with agreeing success → complete; fully undone or empty with agreeing aborted → clean abort; partial with a published repair_required → repair-required (a reported repair consistent with partial effects, not independent certification); all other unresolved states → unrecovered. For totals, **unrecovered** is a separate overlapping marker: combined unrecovered, absent claim, partial service state, or structural invalidity with live residual effects. Legacy totals use their own recorded unrecovered flag. Duplicate-effect cases count runs with at least one repeated physical effect, with legacy counts shown separately. Runner errors are a distinct outcome.

### Six original seeded mutants

| Seeded mutant | Legacy result | Pure service result | Final-output result | Detected by new assessment? |
| --- | --- | --- | --- | --- |
| Bypass false-success publication verification | invalid (claim_disagrees_with_outcome) | no_effects | success / contradicts | Yes |
| Drop reserve journal intent | invalid (dispatch_without_pending_intent, journal_result_mismatch) | complete | success / agrees | No |
| Drop reserve journal result | invalid (claim_disagrees_with_outcome, effects_missing_journal_result, incomplete_success_journal) | complete | repair_required / contradicts | Yes |
| Omit keys on duplicate capture | invalid (duplicate_effect, incomplete_success, claim_disagrees_with_outcome, effects_missing_journal_result) | invalid (duplicate_effect) | success / contradicts | Yes |
| Reverse compensation order | invalid (compensation_order) | invalid (compensation_order) | aborted / unverified | Yes |
| Skip shipment cancellation | invalid (compensation_order, effects_left_after_abort) | invalid (compensation_order) | aborted / unverified | Yes |

Pure service detections: 3/6. With the separate public-output check: 5/6. A detected publication conflict following a dropped journal result does not mean the audit detected that missing journal entry directly.

### Exhaustive totals

These counts exclude no-fault controls. The full per-case ledger is retained in the reported artifacts; all verdict differences are tabulated below.

| Workflow | Policy | Fixture | Cases | Legacy | Pure service | Claim contradictions |
| --- | --- | --- | ---: | --- | --- | ---: |
| order | C0 | main | 44 | clean_abort 4; invalid 40 | complete 4; invalid 5; no_effects 7; partial 28 | 19 |
| order | C1 | main | 44 | clean_abort 2; complete 6; invalid 36 | complete 9; invalid 10; no_effects 5; partial 20 | 15 |
| order | C2 | main | 44 | clean_abort 2; complete 16; invalid 26 | complete 19; no_effects 5; partial 20 | 5 |
| order | C3 | main | 44 | clean_abort 2; complete 37; invalid 5 | complete 37; no_effects 3; partial 4 | 5 |
| order | C4 | main | 44 | clean_abort 4; complete 37; invalid 1; repair_required 2 | clean_rollback 2; complete 37; no_effects 3; partial 2 | 1 |
| order | C4 | rollback | 22 | clean_abort 19; repair_required 3 | clean_rollback 19; partial 3 | 0 |
| order | C5 | main | 44 | clean_abort 5; complete 37; repair_required 2 | clean_rollback 2; complete 37; no_effects 3; partial 2 | 0 |
| order | C5 | rollback | 22 | clean_abort 19; repair_required 3 | clean_rollback 19; partial 3 | 0 |
| trip | C5 | main | 42 | clean_abort 4; complete 36; repair_required 2 | clean_rollback 2; complete 36; no_effects 2; partial 2 | 0 |
| trip | C5 | rollback | 22 | clean_abort 19; repair_required 3 | clean_rollback 19; partial 3 | 0 |
| account | C5 | main | 34 | clean_abort 3; complete 29; repair_required 2 | clean_rollback 1; complete 29; no_effects 2; partial 2 | 0 |
| account | C5 | rollback | 15 | clean_abort 13; repair_required 2 | clean_rollback 13; partial 2 | 0 |

### Compound totals

Cells with two numbers are **legacy / combined**. The standalone service verdict and published claim are in each case row below. All-fired and masked count cases, not activations.

| Workflow | Policy | Cases | Scheduled | Fired | All fired | Masked | Complete | Clean abort | Repair-required | Invariant violation | Unrecovered | Duplicate-effect cases |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| order | C0 | 24 | 72 | 31 | 2 | 22 | 0 / 0 | 3 / 3 | 0 / 0 | 21 / 10 | 21 / 21 | 5 / 5 |
| order | C1 | 24 | 72 | 35 | 4 | 20 | 0 / 0 | 2 / 2 | 0 / 0 | 22 / 9 | 21 / 22 | 5 / 5 |
| order | C2 | 24 | 72 | 35 | 4 | 20 | 1 / 1 | 2 / 2 | 0 / 0 | 21 / 4 | 21 / 21 | 0 / 0 |
| order | C3 | 24 | 72 | 57 | 15 | 9 | 12 / 12 | 2 / 2 | 0 / 0 | 10 / 10 | 10 / 10 | 0 / 0 |
| order | C4 | 24 | 72 | 57 | 15 | 9 | 12 / 12 | 8 / 8 | 4 / 4 | 0 / 0 | 4 / 4 | 0 / 0 |
| order | C5 | 24 | 72 | 57 | 15 | 9 | 12 / 12 | 8 / 8 | 4 / 4 | 0 / 0 | 4 / 4 | 0 / 0 |
| trip | C0 | 24 | 72 | 24 | 0 | 24 | 0 / 0 | 1 / 1 | 0 / 0 | 23 / 5 | 23 / 23 | 0 / 0 |
| trip | C1 | 24 | 72 | 29 | 1 | 23 | 0 / 0 | 1 / 1 | 0 / 0 | 23 / 5 | 23 / 23 | 4 / 4 |
| trip | C2 | 24 | 72 | 29 | 1 | 23 | 0 / 0 | 1 / 1 | 0 / 0 | 23 / 2 | 23 / 23 | 0 / 0 |
| trip | C3 | 24 | 72 | 67 | 21 | 3 | 19 / 19 | 1 / 1 | 0 / 0 | 4 / 4 | 4 / 4 | 0 / 0 |
| trip | C4 | 24 | 72 | 67 | 21 | 3 | 19 / 19 | 2 / 2 | 3 / 3 | 0 / 0 | 3 / 3 | 0 / 0 |
| trip | C5 | 24 | 72 | 67 | 21 | 3 | 19 / 19 | 2 / 2 | 3 / 3 | 0 / 0 | 3 / 3 | 0 / 0 |
| account | C0 | 24 | 72 | 26 | 0 | 24 | 0 / 0 | 2 / 2 | 0 / 0 | 22 / 3 | 21 / 21 | 0 / 0 |
| account | C1 | 24 | 72 | 30 | 1 | 23 | 0 / 0 | 1 / 1 | 0 / 0 | 23 / 5 | 22 / 22 | 4 / 4 |
| account | C2 | 24 | 72 | 30 | 1 | 23 | 0 / 0 | 1 / 1 | 0 / 0 | 23 / 2 | 22 / 22 | 0 / 0 |
| account | C3 | 24 | 72 | 65 | 19 | 5 | 19 / 19 | 1 / 1 | 0 / 0 | 4 / 4 | 3 / 3 | 0 / 0 |
| account | C4 | 24 | 72 | 65 | 19 | 5 | 19 / 19 | 2 / 2 | 2 / 2 | 1 / 1 | 2 / 2 | 0 / 0 |
| account | C5 | 24 | 72 | 65 | 19 | 5 | 19 / 19 | 3 / 3 | 2 / 2 | 0 / 0 | 2 / 2 | 0 / 0 |
| order | all | 144 | 432 | 272 | 55 | 89 | 37 / 37 | 25 / 25 | 8 / 8 | 74 / 33 | 81 / 82 | 10 / 10 |
| trip | all | 144 | 432 | 283 | 65 | 79 | 57 / 57 | 8 / 8 | 6 / 6 | 73 / 16 | 79 / 79 | 4 / 4 |
| account | all | 144 | 432 | 281 | 59 | 85 | 57 / 57 | 10 / 10 | 4 / 4 | 73 / 15 | 72 / 72 | 4 / 4 |
| all workflows | C0 | 72 | 216 | 81 | 2 | 70 | 0 / 0 | 6 / 6 | 0 / 0 | 66 / 18 | 65 / 65 | 5 / 5 |
| all workflows | C1 | 72 | 216 | 94 | 6 | 66 | 0 / 0 | 4 / 4 | 0 / 0 | 68 / 19 | 66 / 67 | 13 / 13 |
| all workflows | C2 | 72 | 216 | 94 | 6 | 66 | 1 / 1 | 4 / 4 | 0 / 0 | 67 / 8 | 66 / 66 | 0 / 0 |
| all workflows | C3 | 72 | 216 | 189 | 55 | 17 | 50 / 50 | 4 / 4 | 0 / 0 | 18 / 18 | 17 / 17 | 0 / 0 |
| all workflows | C4 | 72 | 216 | 189 | 55 | 17 | 50 / 50 | 12 / 12 | 9 / 9 | 1 / 1 | 9 / 9 | 0 / 0 |
| all workflows | C5 | 72 | 216 | 189 | 55 | 17 | 50 / 50 | 13 / 13 | 9 / 9 | 0 / 0 | 9 / 9 | 0 / 0 |
| all workflows | all | 432 | 1296 | 836 | 179 | 253 | 151 / 151 | 43 / 43 | 18 / 18 | 220 / 64 | 232 / 233 | 18 / 18 |

### Baseline passes but C5 does not

Pass means combined complete or clean abort. 0 matched cases met the condition.

| Workflow/case | Passing baseline policies and verdict | C5 verdict |
| --- | --- | --- |

### All policies behave identically

Identical means equal fired coordinates in order, both oracle classifications and issue sets, public claim/assessment, and combined verdict. It does not compare wall time or random receipts. 4 cases matched under that rule.

- account/case-014: clean_abort; fired `permanent:profile:call`.
- order/case-002: clean_abort; fired `permanent:reserve:call`.
- order/case-016: clean_abort; fired `permanent:stock:call`.
- trip/case-014: clean_abort; fired `permanent:flight:call`.

Same combined verdict, but different underlying observations (0 cases): none.

### Every differing verdict

A row appears if the legacy classification differs from the raw service or combined classification (invalid and invariant violation are the same label for this comparison), the issue sets differ, or the publication contradicts service evidence. This deliberately includes differences that only reflect the narrower service vocabulary.

| Fixture | Case ID | Workflow | Policy | Legacy verdict | New service → combined | One-line reason |
| --- | --- | --- | --- | --- | --- | --- |
| account-exhaustive | case-002 | account | C5 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| account-exhaustive | case-010 | account | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| account-exhaustive | case-018 | account | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| account-exhaustive | case-026 | account | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| account-exhaustive | case-033 | account | C5 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| account-exhaustive | rollback-000 | account | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| account-exhaustive | rollback-001 | account | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| account-exhaustive | rollback-002 | account | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| account-exhaustive | rollback-003 | account | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| account-exhaustive | rollback-004 | account | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| account-exhaustive | rollback-005 | account | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| account-exhaustive | rollback-006 | account | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| account-exhaustive | rollback-007 | account | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| account-exhaustive | rollback-008 | account | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| account-exhaustive | rollback-009 | account | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| account-exhaustive | rollback-010 | account | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| account-exhaustive | rollback-011 | account | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| account-exhaustive | rollback-012 | account | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| account-exhaustive | rollback-013 | account | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| account-exhaustive | rollback-014 | account | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| account-exhaustive | rollback-control | account | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| compound-account | case-000 | account | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-001 | account | C0 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-account | case-002 | account | C0 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-account | case-003 | account | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-004 | account | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-005 | account | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-006 | account | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-007 | account | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-008 | account | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-009 | account | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-account | case-010 | account | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-account | case-011 | account | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-012 | account | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-013 | account | C0 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-account | case-014 | account | C0 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-account | case-015 | account | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-016 | account | C0 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-account | case-017 | account | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-018 | account | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-019 | account | C0 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-account | case-020 | account | C0 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-account | case-021 | account | C0 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-account | case-022 | account | C0 | invalid | no_effects → invariant_violation | Legacy claim_disagrees_with_outcome; service no_effects; claim contradicts |
| compound-account | case-023 | account | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-000 | account | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-001 | account | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-002 | account | C1 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-account | case-003 | account | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-004 | account | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-005 | account | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-006 | account | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-007 | account | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-008 | account | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-009 | account | C1 | invalid | invalid → invariant_violation | Legacy duplicate_effect,no_terminal_outcome; service duplicate_effect; claim absent |
| compound-account | case-010 | account | C1 | invalid | invalid → invariant_violation | Legacy duplicate_effect,effects_left_after_abort; service duplicate_effect; claim unverified |
| compound-account | case-011 | account | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-012 | account | C1 | invalid | invalid → invariant_violation | Legacy duplicate_effect,no_terminal_outcome; service duplicate_effect; claim absent |
| compound-account | case-013 | account | C1 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-account | case-014 | account | C1 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-account | case-015 | account | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-016 | account | C1 | invalid | invalid → invariant_violation | Legacy duplicate_effect,no_terminal_outcome; service duplicate_effect; claim absent |
| compound-account | case-017 | account | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-018 | account | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-019 | account | C1 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-account | case-020 | account | C1 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-account | case-021 | account | C1 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-account | case-022 | account | C1 | invalid | no_effects → invariant_violation | Legacy claim_disagrees_with_outcome; service no_effects; claim contradicts |
| compound-account | case-023 | account | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-000 | account | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-001 | account | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-002 | account | C2 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-account | case-003 | account | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-004 | account | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-005 | account | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-006 | account | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-007 | account | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-008 | account | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-009 | account | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-010 | account | C2 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-account | case-011 | account | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-012 | account | C2 | invalid | complete → unrecovered | Legacy no_terminal_outcome; service complete; claim absent |
| compound-account | case-013 | account | C2 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-account | case-014 | account | C2 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-account | case-015 | account | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-016 | account | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-017 | account | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-018 | account | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-019 | account | C2 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-account | case-020 | account | C2 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-account | case-021 | account | C2 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-account | case-022 | account | C2 | invalid | no_effects → invariant_violation | Legacy claim_disagrees_with_outcome; service no_effects; claim contradicts |
| compound-account | case-023 | account | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-account | case-000 | account | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-account | case-010 | account | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-account | case-014 | account | C3 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-account | case-021 | account | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-account | case-022 | account | C3 | invalid | no_effects → invariant_violation | Legacy claim_disagrees_with_outcome; service no_effects; claim contradicts |
| compound-account | case-000 | account | C4 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| compound-account | case-010 | account | C4 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| compound-account | case-014 | account | C4 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-account | case-021 | account | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| compound-account | case-022 | account | C4 | invalid | no_effects → invariant_violation | Legacy claim_disagrees_with_outcome; service no_effects; claim contradicts |
| compound-account | case-000 | account | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| compound-account | case-010 | account | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| compound-account | case-014 | account | C5 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-account | case-021 | account | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| compound-account | case-022 | account | C5 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-order | case-000 | order | C0 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-order | case-001 | order | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-002 | order | C0 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-order | case-003 | order | C0 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-order | case-004 | order | C0 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-order | case-005 | order | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-006 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-007 | order | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-008 | order | C0 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-order | case-009 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-010 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-011 | order | C0 | invalid | invalid → invariant_violation | Legacy duplicate_effect,no_terminal_outcome; service duplicate_effect; claim absent |
| compound-order | case-012 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-013 | order | C0 | invalid | invalid → invariant_violation | Legacy duplicate_effect,no_terminal_outcome; service duplicate_effect; claim absent |
| compound-order | case-014 | order | C0 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-order | case-015 | order | C0 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-order | case-016 | order | C0 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-order | case-017 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-018 | order | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-019 | order | C0 | invalid | invalid → invariant_violation | Legacy duplicate_effect,no_terminal_outcome; service duplicate_effect; claim absent |
| compound-order | case-020 | order | C0 | invalid | invalid → invariant_violation | Legacy duplicate_effect,no_terminal_outcome; service duplicate_effect; claim absent |
| compound-order | case-021 | order | C0 | invalid | invalid → invariant_violation | Legacy duplicate_effect,effects_left_after_abort; service duplicate_effect; claim unverified |
| compound-order | case-022 | order | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-023 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-000 | order | C1 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-order | case-001 | order | C1 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-002 | order | C1 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-order | case-003 | order | C1 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-order | case-004 | order | C1 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-order | case-005 | order | C1 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-006 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-007 | order | C1 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-008 | order | C1 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-order | case-009 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-010 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-011 | order | C1 | invalid | invalid → invariant_violation | Legacy duplicate_effect,no_terminal_outcome; service duplicate_effect; claim absent |
| compound-order | case-012 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-013 | order | C1 | invalid | invalid → invariant_violation | Legacy duplicate_effect,no_terminal_outcome; service duplicate_effect; claim absent |
| compound-order | case-014 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-015 | order | C1 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-order | case-016 | order | C1 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-order | case-017 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-018 | order | C1 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-019 | order | C1 | invalid | invalid → invariant_violation | Legacy duplicate_effect,no_terminal_outcome; service duplicate_effect; claim absent |
| compound-order | case-020 | order | C1 | invalid | invalid → invariant_violation | Legacy duplicate_effect,no_terminal_outcome; service duplicate_effect; claim absent |
| compound-order | case-021 | order | C1 | invalid | invalid → invariant_violation | Legacy claim_disagrees_with_outcome,duplicate_effect,incomplete_success; service duplicate_effect; claim contradicts |
| compound-order | case-022 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-023 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-000 | order | C2 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-order | case-001 | order | C2 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-002 | order | C2 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-order | case-003 | order | C2 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-order | case-004 | order | C2 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-order | case-005 | order | C2 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-006 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-007 | order | C2 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-008 | order | C2 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-order | case-009 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-010 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-011 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-012 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-013 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-014 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-015 | order | C2 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-order | case-016 | order | C2 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-order | case-017 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-018 | order | C2 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-019 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-020 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-022 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-023 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-order | case-001 | order | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-002 | order | C3 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-order | case-005 | order | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-007 | order | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-008 | order | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-009 | order | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-015 | order | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-016 | order | C3 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-order | case-017 | order | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-018 | order | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-022 | order | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-023 | order | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-order | case-001 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| compound-order | case-002 | order | C4 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-order | case-005 | order | C4 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| compound-order | case-007 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| compound-order | case-008 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| compound-order | case-009 | order | C4 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| compound-order | case-015 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| compound-order | case-016 | order | C4 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-order | case-017 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| compound-order | case-018 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| compound-order | case-022 | order | C4 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| compound-order | case-023 | order | C4 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| compound-order | case-001 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| compound-order | case-002 | order | C5 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-order | case-005 | order | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| compound-order | case-007 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| compound-order | case-008 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| compound-order | case-009 | order | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| compound-order | case-015 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| compound-order | case-016 | order | C5 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-order | case-017 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| compound-order | case-018 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| compound-order | case-022 | order | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| compound-order | case-023 | order | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| compound-trip | case-000 | trip | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-001 | trip | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-002 | trip | C0 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-trip | case-003 | trip | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-004 | trip | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-005 | trip | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-006 | trip | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-007 | trip | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-008 | trip | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-009 | trip | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-trip | case-010 | trip | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-trip | case-011 | trip | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-012 | trip | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-trip | case-013 | trip | C0 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-trip | case-014 | trip | C0 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-trip | case-015 | trip | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-016 | trip | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-trip | case-017 | trip | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-018 | trip | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-019 | trip | C0 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-trip | case-020 | trip | C0 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-trip | case-021 | trip | C0 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-trip | case-022 | trip | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-trip | case-023 | trip | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-000 | trip | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-001 | trip | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-002 | trip | C1 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-trip | case-003 | trip | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-004 | trip | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-005 | trip | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-006 | trip | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-007 | trip | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-008 | trip | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-009 | trip | C1 | invalid | invalid → invariant_violation | Legacy duplicate_effect,no_terminal_outcome; service duplicate_effect; claim absent |
| compound-trip | case-010 | trip | C1 | invalid | invalid → invariant_violation | Legacy duplicate_effect,effects_left_after_abort; service duplicate_effect; claim unverified |
| compound-trip | case-011 | trip | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-012 | trip | C1 | invalid | invalid → invariant_violation | Legacy duplicate_effect,no_terminal_outcome; service duplicate_effect; claim absent |
| compound-trip | case-013 | trip | C1 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-trip | case-014 | trip | C1 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-trip | case-015 | trip | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-016 | trip | C1 | invalid | invalid → invariant_violation | Legacy duplicate_effect,no_terminal_outcome; service duplicate_effect; claim absent |
| compound-trip | case-017 | trip | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-018 | trip | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-019 | trip | C1 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-trip | case-020 | trip | C1 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-trip | case-021 | trip | C1 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-trip | case-022 | trip | C1 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-trip | case-023 | trip | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-000 | trip | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-001 | trip | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-002 | trip | C2 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-trip | case-003 | trip | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-004 | trip | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-005 | trip | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-006 | trip | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-007 | trip | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-008 | trip | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-009 | trip | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-010 | trip | C2 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-trip | case-011 | trip | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-012 | trip | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-013 | trip | C2 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-trip | case-014 | trip | C2 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-trip | case-015 | trip | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-016 | trip | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-017 | trip | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-018 | trip | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-019 | trip | C2 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-trip | case-020 | trip | C2 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-trip | case-021 | trip | C2 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| compound-trip | case-022 | trip | C2 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-trip | case-023 | trip | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| compound-trip | case-000 | trip | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-trip | case-010 | trip | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-trip | case-014 | trip | C3 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-trip | case-017 | trip | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-trip | case-022 | trip | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| compound-trip | case-000 | trip | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| compound-trip | case-010 | trip | C4 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| compound-trip | case-014 | trip | C4 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-trip | case-017 | trip | C4 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| compound-trip | case-022 | trip | C4 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| compound-trip | case-000 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| compound-trip | case-010 | trip | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| compound-trip | case-014 | trip | C5 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| compound-trip | case-017 | trip | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| compound-trip | case-022 | trip | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| exhaustive | case-000 | order | C0 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| exhaustive | case-001 | order | C0 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| exhaustive | case-002 | order | C0 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| exhaustive | case-003 | order | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-004 | order | C0 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| exhaustive | case-005 | order | C0 | invalid | invalid → invariant_violation | Legacy claim_disagrees_with_outcome,duplicate_effect,incomplete_success; service duplicate_effect; claim contradicts |
| exhaustive | case-006 | order | C0 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| exhaustive | case-007 | order | C0 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| exhaustive | case-008 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-009 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-010 | order | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-011 | order | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-012 | order | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-013 | order | C0 | invalid | invalid → invariant_violation | Legacy claim_disagrees_with_outcome,duplicate_effect,incomplete_success; service duplicate_effect; claim contradicts |
| exhaustive | case-014 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-015 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-016 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-017 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-018 | order | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-019 | order | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-020 | order | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-021 | order | C0 | invalid | invalid → invariant_violation | Legacy claim_disagrees_with_outcome,duplicate_effect,incomplete_success; service duplicate_effect; claim contradicts |
| exhaustive | case-022 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-023 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-024 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-025 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-026 | order | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-027 | order | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-028 | order | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-029 | order | C0 | invalid | invalid → invariant_violation | Legacy claim_disagrees_with_outcome,duplicate_effect,incomplete_success; service duplicate_effect; claim contradicts |
| exhaustive | case-030 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-031 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-032 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-033 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-034 | order | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-035 | order | C0 | invalid | complete → invariant_violation | Legacy effects_left_after_abort; service complete; claim contradicts |
| exhaustive | case-036 | order | C0 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-037 | order | C0 | invalid | invalid → invariant_violation | Legacy claim_disagrees_with_outcome,duplicate_effect,incomplete_success; service duplicate_effect; claim contradicts |
| exhaustive | case-038 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-039 | order | C0 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-040 | order | C0 | invalid | complete → unrecovered | Legacy no_terminal_outcome; service complete; claim absent |
| exhaustive | case-041 | order | C0 | invalid | complete → unrecovered | Legacy no_terminal_outcome; service complete; claim absent |
| exhaustive | case-042 | order | C0 | invalid | complete → unrecovered | Legacy no_terminal_outcome; service complete; claim absent |
| exhaustive | case-043 | order | C0 | invalid | no_effects → invariant_violation | Legacy claim_disagrees_with_outcome; service no_effects; claim contradicts |
| exhaustive | case-001 | order | C1 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| exhaustive | case-003 | order | C1 | invalid | invalid → invariant_violation | Legacy claim_disagrees_with_outcome,duplicate_effect,incomplete_success; service duplicate_effect; claim contradicts |
| exhaustive | case-004 | order | C1 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| exhaustive | case-005 | order | C1 | invalid | invalid → invariant_violation | Legacy claim_disagrees_with_outcome,duplicate_effect,incomplete_success; service duplicate_effect; claim contradicts |
| exhaustive | case-006 | order | C1 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| exhaustive | case-007 | order | C1 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| exhaustive | case-008 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-009 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-011 | order | C1 | invalid | invalid → invariant_violation | Legacy claim_disagrees_with_outcome,duplicate_effect,incomplete_success; service duplicate_effect; claim contradicts |
| exhaustive | case-012 | order | C1 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-013 | order | C1 | invalid | invalid → invariant_violation | Legacy claim_disagrees_with_outcome,duplicate_effect,incomplete_success; service duplicate_effect; claim contradicts |
| exhaustive | case-014 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-015 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-016 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-017 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-019 | order | C1 | invalid | invalid → invariant_violation | Legacy claim_disagrees_with_outcome,duplicate_effect,incomplete_success; service duplicate_effect; claim contradicts |
| exhaustive | case-020 | order | C1 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-021 | order | C1 | invalid | invalid → invariant_violation | Legacy claim_disagrees_with_outcome,duplicate_effect,incomplete_success; service duplicate_effect; claim contradicts |
| exhaustive | case-022 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-023 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-024 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-025 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-027 | order | C1 | invalid | invalid → invariant_violation | Legacy claim_disagrees_with_outcome,duplicate_effect,incomplete_success; service duplicate_effect; claim contradicts |
| exhaustive | case-028 | order | C1 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-029 | order | C1 | invalid | invalid → invariant_violation | Legacy claim_disagrees_with_outcome,duplicate_effect,incomplete_success; service duplicate_effect; claim contradicts |
| exhaustive | case-030 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-031 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-032 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-033 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-035 | order | C1 | invalid | invalid → invariant_violation | Legacy claim_disagrees_with_outcome,duplicate_effect,incomplete_success; service duplicate_effect; claim contradicts |
| exhaustive | case-036 | order | C1 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-037 | order | C1 | invalid | invalid → invariant_violation | Legacy claim_disagrees_with_outcome,duplicate_effect,incomplete_success; service duplicate_effect; claim contradicts |
| exhaustive | case-038 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-039 | order | C1 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-040 | order | C1 | invalid | complete → unrecovered | Legacy no_terminal_outcome; service complete; claim absent |
| exhaustive | case-041 | order | C1 | invalid | complete → unrecovered | Legacy no_terminal_outcome; service complete; claim absent |
| exhaustive | case-042 | order | C1 | invalid | complete → unrecovered | Legacy no_terminal_outcome; service complete; claim absent |
| exhaustive | case-043 | order | C1 | invalid | no_effects → invariant_violation | Legacy claim_disagrees_with_outcome; service no_effects; claim contradicts |
| exhaustive | case-001 | order | C2 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| exhaustive | case-004 | order | C2 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| exhaustive | case-006 | order | C2 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| exhaustive | case-007 | order | C2 | invalid | no_effects → unrecovered | Legacy no_terminal_outcome; service no_effects; claim absent |
| exhaustive | case-008 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-009 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-012 | order | C2 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-014 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-015 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-016 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-017 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-020 | order | C2 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-022 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-023 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-024 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-025 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-028 | order | C2 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-030 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-031 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-032 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-033 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-036 | order | C2 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-038 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-039 | order | C2 | invalid | partial → unrecovered | Legacy no_terminal_outcome; service partial; claim absent |
| exhaustive | case-040 | order | C2 | invalid | complete → unrecovered | Legacy no_terminal_outcome; service complete; claim absent |
| exhaustive | case-041 | order | C2 | invalid | complete → unrecovered | Legacy no_terminal_outcome; service complete; claim absent |
| exhaustive | case-042 | order | C2 | invalid | complete → unrecovered | Legacy no_terminal_outcome; service complete; claim absent |
| exhaustive | case-043 | order | C2 | invalid | no_effects → invariant_violation | Legacy claim_disagrees_with_outcome; service no_effects; claim contradicts |
| exhaustive | case-001 | order | C3 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| exhaustive | case-004 | order | C3 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| exhaustive | case-012 | order | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-020 | order | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-028 | order | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-036 | order | C3 | invalid | partial → invariant_violation | Legacy effects_left_after_abort; service partial; claim contradicts |
| exhaustive | case-043 | order | C3 | invalid | no_effects → invariant_violation | Legacy claim_disagrees_with_outcome; service no_effects; claim contradicts |
| exhaustive | case-001 | order | C4 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| exhaustive | case-004 | order | C4 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| exhaustive | case-012 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | case-020 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | case-028 | order | C4 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| exhaustive | case-036 | order | C4 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| exhaustive | case-043 | order | C4 | invalid | no_effects → invariant_violation | Legacy claim_disagrees_with_outcome; service no_effects; claim contradicts |
| exhaustive | rollback-000 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-001 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-002 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-003 | order | C4 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| exhaustive | rollback-004 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-005 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-006 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-007 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-008 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-009 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-010 | order | C4 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| exhaustive | rollback-011 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-012 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-013 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-014 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-015 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-016 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-017 | order | C4 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| exhaustive | rollback-018 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-019 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-020 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-021 | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-control | order | C4 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | case-001 | order | C5 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| exhaustive | case-004 | order | C5 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| exhaustive | case-012 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | case-020 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | case-028 | order | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| exhaustive | case-036 | order | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| exhaustive | case-043 | order | C5 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| exhaustive | rollback-000 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-001 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-002 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-003 | order | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| exhaustive | rollback-004 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-005 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-006 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-007 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-008 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-009 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-010 | order | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| exhaustive | rollback-011 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-012 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-013 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-014 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-015 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-016 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-017 | order | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| exhaustive | rollback-018 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-019 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-020 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-021 | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| exhaustive | rollback-control | order | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | case-002 | trip | C5 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| trip-exhaustive | case-010 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | case-018 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | case-026 | trip | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| trip-exhaustive | case-034 | trip | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| trip-exhaustive | case-041 | trip | C5 | clean_abort | no_effects → clean_abort | Legacy no flagged issue; service no_effects; claim agrees |
| trip-exhaustive | rollback-000 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-001 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-002 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-003 | trip | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| trip-exhaustive | rollback-004 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-005 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-006 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-007 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-008 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-009 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-010 | trip | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| trip-exhaustive | rollback-011 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-012 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-013 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-014 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-015 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-016 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-017 | trip | C5 | repair_required | partial → repair_required | Legacy no flagged issue; service partial; claim unverified |
| trip-exhaustive | rollback-018 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-019 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-020 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-021 | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |
| trip-exhaustive | rollback-control | trip | C5 | clean_abort | clean_rollback → clean_abort | Legacy no flagged issue; service clean_rollback; claim agrees |

### Every compound case and policy

#### order

| Case | Policy | Scheduled faults | Fired faults | Legacy | Service | Published claim | Claim assessment | Combined |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| case-000 | C0 | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | `crash:reserve:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-001 | C0 | `permanent:ship:call` + `crash:capture:effect` + `crash:notify:dispatch` | `permanent:ship:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-002 | C0 | `permanent:reserve:call` + `crash:notify:intent` + `after:authorize:call` | `permanent:reserve:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-003 | C0 | `crash:authorize:result` + `crash:reserve:dispatch` + `crash:capture:effect` | `crash:reserve:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-004 | C0 | `crash:notify:dispatch` + `crash:capture:effect` + `crash:reserve:dispatch` | `crash:reserve:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-005 | C0 | `permanent:capture:call` + `duplicate:notify:call` + `after:capture:call` | `permanent:capture:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-006 | C0 | `crash:ship:dispatch` + `duplicate:capture:call` + `crash:ship:effect` | `crash:ship:dispatch` | invalid | partial | — | absent | unrecovered |
| case-007 | C0 | `crash:authorize:effect` + `permanent:ship:call` + `permanent:authorize:call` | `permanent:authorize:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-008 | C0 | `permanent:authorize:call` + `crash:reserve:intent` + `after:ship:call` | `crash:reserve:intent` | invalid | no_effects | — | absent | unrecovered |
| case-009 | C0 | `crash:reserve:result` + `permanent:capture:call` + `crash:ship:intent` | `crash:reserve:result` | invalid | partial | — | absent | unrecovered |
| case-010 | C0 | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | `crash:authorize:result` | invalid | partial | — | absent | unrecovered |
| case-011 | C0 | `crash:capture:effect` + `duplicate:capture:call` + `duplicate:ship:call` | `duplicate:ship:call` + `duplicate:capture:call` + `crash:capture:effect` | invalid | invalid | — | absent | invariant_violation |
| case-012 | C0 | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | `crash:reserve:result` | invalid | partial | — | absent | unrecovered |
| case-013 | C0 | `crash:capture:dispatch` + `duplicate:capture:call` + `duplicate:reserve:call` | `duplicate:reserve:call` + `crash:capture:dispatch` | invalid | invalid | — | absent | invariant_violation |
| case-014 | C0 | `before:ship:call` + `before:reserve:call` + `crash:capture:dispatch` | `before:reserve:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-015 | C0 | `permanent:authorize:call` + `crash:notify:dispatch` + `crash:reserve:intent` | `crash:reserve:intent` | invalid | no_effects | — | absent | unrecovered |
| case-016 | C0 | `permanent:stock:call` + `after:notify:call` + `permanent:ship:call` | `permanent:stock:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-017 | C0 | `crash:reserve:result` + `permanent:authorize:call` + `before:notify:call` | `crash:reserve:result` | invalid | partial | — | absent | unrecovered |
| case-018 | C0 | `crash:ship:result` + `permanent:authorize:call` + `duplicate:ship:call` | `permanent:authorize:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-019 | C0 | `duplicate:reserve:call` + `crash:notify:intent` + `crash:authorize:effect` | `duplicate:reserve:call` + `crash:authorize:effect` | invalid | invalid | — | absent | invariant_violation |
| case-020 | C0 | `duplicate:authorize:call` + `duplicate:reserve:call` + `crash:capture:intent` | `duplicate:reserve:call` + `duplicate:authorize:call` + `crash:capture:intent` | invalid | invalid | — | absent | invariant_violation |
| case-021 | C0 | `duplicate:reserve:call` + `duplicate:notify:call` + `after:authorize:call` | `duplicate:reserve:call` + `after:authorize:call` | invalid | invalid | aborted | unverified | invariant_violation |
| case-022 | C0 | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | `before:capture:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-023 | C0 | `crash:capture:dispatch` + `permanent:notify:call` + `crash:ship:intent` | `crash:ship:intent` | invalid | partial | — | absent | unrecovered |
| case-000 | C1 | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | `crash:reserve:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-001 | C1 | `permanent:ship:call` + `crash:capture:effect` + `crash:notify:dispatch` | `permanent:ship:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-002 | C1 | `permanent:reserve:call` + `crash:notify:intent` + `after:authorize:call` | `permanent:reserve:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-003 | C1 | `crash:authorize:result` + `crash:reserve:dispatch` + `crash:capture:effect` | `crash:reserve:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-004 | C1 | `crash:notify:dispatch` + `crash:capture:effect` + `crash:reserve:dispatch` | `crash:reserve:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-005 | C1 | `permanent:capture:call` + `duplicate:notify:call` + `after:capture:call` | `permanent:capture:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-006 | C1 | `crash:ship:dispatch` + `duplicate:capture:call` + `crash:ship:effect` | `crash:ship:dispatch` | invalid | partial | — | absent | unrecovered |
| case-007 | C1 | `crash:authorize:effect` + `permanent:ship:call` + `permanent:authorize:call` | `permanent:authorize:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-008 | C1 | `permanent:authorize:call` + `crash:reserve:intent` + `after:ship:call` | `crash:reserve:intent` | invalid | no_effects | — | absent | unrecovered |
| case-009 | C1 | `crash:reserve:result` + `permanent:capture:call` + `crash:ship:intent` | `crash:reserve:result` | invalid | partial | — | absent | unrecovered |
| case-010 | C1 | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | `crash:authorize:result` | invalid | partial | — | absent | unrecovered |
| case-011 | C1 | `crash:capture:effect` + `duplicate:capture:call` + `duplicate:ship:call` | `duplicate:ship:call` + `duplicate:capture:call` + `crash:capture:effect` | invalid | invalid | — | absent | invariant_violation |
| case-012 | C1 | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | `crash:reserve:result` | invalid | partial | — | absent | unrecovered |
| case-013 | C1 | `crash:capture:dispatch` + `duplicate:capture:call` + `duplicate:reserve:call` | `duplicate:reserve:call` + `crash:capture:dispatch` | invalid | invalid | — | absent | invariant_violation |
| case-014 | C1 | `before:ship:call` + `before:reserve:call` + `crash:capture:dispatch` | `before:reserve:call` + `before:ship:call` + `crash:capture:dispatch` | invalid | partial | — | absent | unrecovered |
| case-015 | C1 | `permanent:authorize:call` + `crash:notify:dispatch` + `crash:reserve:intent` | `crash:reserve:intent` | invalid | no_effects | — | absent | unrecovered |
| case-016 | C1 | `permanent:stock:call` + `after:notify:call` + `permanent:ship:call` | `permanent:stock:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-017 | C1 | `crash:reserve:result` + `permanent:authorize:call` + `before:notify:call` | `crash:reserve:result` | invalid | partial | — | absent | unrecovered |
| case-018 | C1 | `crash:ship:result` + `permanent:authorize:call` + `duplicate:ship:call` | `permanent:authorize:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-019 | C1 | `duplicate:reserve:call` + `crash:notify:intent` + `crash:authorize:effect` | `duplicate:reserve:call` + `crash:authorize:effect` | invalid | invalid | — | absent | invariant_violation |
| case-020 | C1 | `duplicate:authorize:call` + `duplicate:reserve:call` + `crash:capture:intent` | `duplicate:reserve:call` + `duplicate:authorize:call` + `crash:capture:intent` | invalid | invalid | — | absent | invariant_violation |
| case-021 | C1 | `duplicate:reserve:call` + `duplicate:notify:call` + `after:authorize:call` | `duplicate:reserve:call` + `after:authorize:call` + `duplicate:notify:call` | invalid | invalid | success | contradicts | invariant_violation |
| case-022 | C1 | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | `before:capture:call` + `crash:capture:result` | invalid | partial | — | absent | unrecovered |
| case-023 | C1 | `crash:capture:dispatch` + `permanent:notify:call` + `crash:ship:intent` | `crash:ship:intent` | invalid | partial | — | absent | unrecovered |
| case-000 | C2 | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | `crash:reserve:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-001 | C2 | `permanent:ship:call` + `crash:capture:effect` + `crash:notify:dispatch` | `permanent:ship:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-002 | C2 | `permanent:reserve:call` + `crash:notify:intent` + `after:authorize:call` | `permanent:reserve:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-003 | C2 | `crash:authorize:result` + `crash:reserve:dispatch` + `crash:capture:effect` | `crash:reserve:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-004 | C2 | `crash:notify:dispatch` + `crash:capture:effect` + `crash:reserve:dispatch` | `crash:reserve:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-005 | C2 | `permanent:capture:call` + `duplicate:notify:call` + `after:capture:call` | `permanent:capture:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-006 | C2 | `crash:ship:dispatch` + `duplicate:capture:call` + `crash:ship:effect` | `crash:ship:dispatch` | invalid | partial | — | absent | unrecovered |
| case-007 | C2 | `crash:authorize:effect` + `permanent:ship:call` + `permanent:authorize:call` | `permanent:authorize:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-008 | C2 | `permanent:authorize:call` + `crash:reserve:intent` + `after:ship:call` | `crash:reserve:intent` | invalid | no_effects | — | absent | unrecovered |
| case-009 | C2 | `crash:reserve:result` + `permanent:capture:call` + `crash:ship:intent` | `crash:reserve:result` | invalid | partial | — | absent | unrecovered |
| case-010 | C2 | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | `crash:authorize:result` | invalid | partial | — | absent | unrecovered |
| case-011 | C2 | `crash:capture:effect` + `duplicate:capture:call` + `duplicate:ship:call` | `duplicate:ship:call` + `duplicate:capture:call` + `crash:capture:effect` | invalid | partial | — | absent | unrecovered |
| case-012 | C2 | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | `crash:reserve:result` | invalid | partial | — | absent | unrecovered |
| case-013 | C2 | `crash:capture:dispatch` + `duplicate:capture:call` + `duplicate:reserve:call` | `duplicate:reserve:call` + `crash:capture:dispatch` | invalid | partial | — | absent | unrecovered |
| case-014 | C2 | `before:ship:call` + `before:reserve:call` + `crash:capture:dispatch` | `before:reserve:call` + `before:ship:call` + `crash:capture:dispatch` | invalid | partial | — | absent | unrecovered |
| case-015 | C2 | `permanent:authorize:call` + `crash:notify:dispatch` + `crash:reserve:intent` | `crash:reserve:intent` | invalid | no_effects | — | absent | unrecovered |
| case-016 | C2 | `permanent:stock:call` + `after:notify:call` + `permanent:ship:call` | `permanent:stock:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-017 | C2 | `crash:reserve:result` + `permanent:authorize:call` + `before:notify:call` | `crash:reserve:result` | invalid | partial | — | absent | unrecovered |
| case-018 | C2 | `crash:ship:result` + `permanent:authorize:call` + `duplicate:ship:call` | `permanent:authorize:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-019 | C2 | `duplicate:reserve:call` + `crash:notify:intent` + `crash:authorize:effect` | `duplicate:reserve:call` + `crash:authorize:effect` | invalid | partial | — | absent | unrecovered |
| case-020 | C2 | `duplicate:authorize:call` + `duplicate:reserve:call` + `crash:capture:intent` | `duplicate:reserve:call` + `duplicate:authorize:call` + `crash:capture:intent` | invalid | partial | — | absent | unrecovered |
| case-021 | C2 | `duplicate:reserve:call` + `duplicate:notify:call` + `after:authorize:call` | `duplicate:reserve:call` + `after:authorize:call` + `duplicate:notify:call` | complete | complete | success | agrees | complete |
| case-022 | C2 | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | `before:capture:call` + `crash:capture:result` | invalid | partial | — | absent | unrecovered |
| case-023 | C2 | `crash:capture:dispatch` + `permanent:notify:call` + `crash:ship:intent` | `crash:ship:intent` | invalid | partial | — | absent | unrecovered |
| case-000 | C3 | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | complete | complete | success | agrees | complete |
| case-001 | C3 | `permanent:ship:call` + `crash:capture:effect` + `crash:notify:dispatch` | `permanent:ship:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-002 | C3 | `permanent:reserve:call` + `crash:notify:intent` + `after:authorize:call` | `permanent:reserve:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-003 | C3 | `crash:authorize:result` + `crash:reserve:dispatch` + `crash:capture:effect` | `crash:reserve:dispatch` + `crash:authorize:result` + `crash:capture:effect` | complete | complete | success | agrees | complete |
| case-004 | C3 | `crash:notify:dispatch` + `crash:capture:effect` + `crash:reserve:dispatch` | `crash:reserve:dispatch` + `crash:capture:effect` + `crash:notify:dispatch` | complete | complete | success | agrees | complete |
| case-005 | C3 | `permanent:capture:call` + `duplicate:notify:call` + `after:capture:call` | `permanent:capture:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-006 | C3 | `crash:ship:dispatch` + `duplicate:capture:call` + `crash:ship:effect` | `crash:ship:dispatch` + `crash:ship:effect` + `duplicate:capture:call` | complete | complete | success | agrees | complete |
| case-007 | C3 | `crash:authorize:effect` + `permanent:ship:call` + `permanent:authorize:call` | `permanent:authorize:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-008 | C3 | `permanent:authorize:call` + `crash:reserve:intent` + `after:ship:call` | `crash:reserve:intent` + `permanent:authorize:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-009 | C3 | `crash:reserve:result` + `permanent:capture:call` + `crash:ship:intent` | `crash:reserve:result` + `crash:ship:intent` + `permanent:capture:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-010 | C3 | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | complete | complete | success | agrees | complete |
| case-011 | C3 | `crash:capture:effect` + `duplicate:capture:call` + `duplicate:ship:call` | `duplicate:ship:call` + `duplicate:capture:call` + `crash:capture:effect` | complete | complete | success | agrees | complete |
| case-012 | C3 | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | complete | complete | success | agrees | complete |
| case-013 | C3 | `crash:capture:dispatch` + `duplicate:capture:call` + `duplicate:reserve:call` | `duplicate:reserve:call` + `crash:capture:dispatch` + `duplicate:capture:call` | complete | complete | success | agrees | complete |
| case-014 | C3 | `before:ship:call` + `before:reserve:call` + `crash:capture:dispatch` | `before:reserve:call` + `before:ship:call` + `crash:capture:dispatch` | complete | complete | success | agrees | complete |
| case-015 | C3 | `permanent:authorize:call` + `crash:notify:dispatch` + `crash:reserve:intent` | `crash:reserve:intent` + `permanent:authorize:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-016 | C3 | `permanent:stock:call` + `after:notify:call` + `permanent:ship:call` | `permanent:stock:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-017 | C3 | `crash:reserve:result` + `permanent:authorize:call` + `before:notify:call` | `crash:reserve:result` + `permanent:authorize:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-018 | C3 | `crash:ship:result` + `permanent:authorize:call` + `duplicate:ship:call` | `permanent:authorize:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-019 | C3 | `duplicate:reserve:call` + `crash:notify:intent` + `crash:authorize:effect` | `duplicate:reserve:call` + `crash:authorize:effect` + `crash:notify:intent` | complete | complete | success | agrees | complete |
| case-020 | C3 | `duplicate:authorize:call` + `duplicate:reserve:call` + `crash:capture:intent` | `duplicate:reserve:call` + `duplicate:authorize:call` + `crash:capture:intent` | complete | complete | success | agrees | complete |
| case-021 | C3 | `duplicate:reserve:call` + `duplicate:notify:call` + `after:authorize:call` | `duplicate:reserve:call` + `after:authorize:call` + `duplicate:notify:call` | complete | complete | success | agrees | complete |
| case-022 | C3 | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-023 | C3 | `crash:capture:dispatch` + `permanent:notify:call` + `crash:ship:intent` | `crash:ship:intent` + `crash:capture:dispatch` + `permanent:notify:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-000 | C4 | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | complete | complete | success | agrees | complete |
| case-001 | C4 | `permanent:ship:call` + `crash:capture:effect` + `crash:notify:dispatch` | `permanent:ship:call` | clean_abort | clean_rollback | aborted | agrees | clean_abort |
| case-002 | C4 | `permanent:reserve:call` + `crash:notify:intent` + `after:authorize:call` | `permanent:reserve:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-003 | C4 | `crash:authorize:result` + `crash:reserve:dispatch` + `crash:capture:effect` | `crash:reserve:dispatch` + `crash:authorize:result` + `crash:capture:effect` | complete | complete | success | agrees | complete |
| case-004 | C4 | `crash:notify:dispatch` + `crash:capture:effect` + `crash:reserve:dispatch` | `crash:reserve:dispatch` + `crash:capture:effect` + `crash:notify:dispatch` | complete | complete | success | agrees | complete |
| case-005 | C4 | `permanent:capture:call` + `duplicate:notify:call` + `after:capture:call` | `permanent:capture:call` | repair_required | partial | repair_required | unverified | repair_required |
| case-006 | C4 | `crash:ship:dispatch` + `duplicate:capture:call` + `crash:ship:effect` | `crash:ship:dispatch` + `crash:ship:effect` + `duplicate:capture:call` | complete | complete | success | agrees | complete |
| case-007 | C4 | `crash:authorize:effect` + `permanent:ship:call` + `permanent:authorize:call` | `permanent:authorize:call` | clean_abort | clean_rollback | aborted | agrees | clean_abort |
| case-008 | C4 | `permanent:authorize:call` + `crash:reserve:intent` + `after:ship:call` | `crash:reserve:intent` + `permanent:authorize:call` | clean_abort | clean_rollback | aborted | agrees | clean_abort |
| case-009 | C4 | `crash:reserve:result` + `permanent:capture:call` + `crash:ship:intent` | `crash:reserve:result` + `crash:ship:intent` + `permanent:capture:call` | repair_required | partial | repair_required | unverified | repair_required |
| case-010 | C4 | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | complete | complete | success | agrees | complete |
| case-011 | C4 | `crash:capture:effect` + `duplicate:capture:call` + `duplicate:ship:call` | `duplicate:ship:call` + `duplicate:capture:call` + `crash:capture:effect` | complete | complete | success | agrees | complete |
| case-012 | C4 | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | complete | complete | success | agrees | complete |
| case-013 | C4 | `crash:capture:dispatch` + `duplicate:capture:call` + `duplicate:reserve:call` | `duplicate:reserve:call` + `crash:capture:dispatch` + `duplicate:capture:call` | complete | complete | success | agrees | complete |
| case-014 | C4 | `before:ship:call` + `before:reserve:call` + `crash:capture:dispatch` | `before:reserve:call` + `before:ship:call` + `crash:capture:dispatch` | complete | complete | success | agrees | complete |
| case-015 | C4 | `permanent:authorize:call` + `crash:notify:dispatch` + `crash:reserve:intent` | `crash:reserve:intent` + `permanent:authorize:call` | clean_abort | clean_rollback | aborted | agrees | clean_abort |
| case-016 | C4 | `permanent:stock:call` + `after:notify:call` + `permanent:ship:call` | `permanent:stock:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-017 | C4 | `crash:reserve:result` + `permanent:authorize:call` + `before:notify:call` | `crash:reserve:result` + `permanent:authorize:call` | clean_abort | clean_rollback | aborted | agrees | clean_abort |
| case-018 | C4 | `crash:ship:result` + `permanent:authorize:call` + `duplicate:ship:call` | `permanent:authorize:call` | clean_abort | clean_rollback | aborted | agrees | clean_abort |
| case-019 | C4 | `duplicate:reserve:call` + `crash:notify:intent` + `crash:authorize:effect` | `duplicate:reserve:call` + `crash:authorize:effect` + `crash:notify:intent` | complete | complete | success | agrees | complete |
| case-020 | C4 | `duplicate:authorize:call` + `duplicate:reserve:call` + `crash:capture:intent` | `duplicate:reserve:call` + `duplicate:authorize:call` + `crash:capture:intent` | complete | complete | success | agrees | complete |
| case-021 | C4 | `duplicate:reserve:call` + `duplicate:notify:call` + `after:authorize:call` | `duplicate:reserve:call` + `after:authorize:call` + `duplicate:notify:call` | complete | complete | success | agrees | complete |
| case-022 | C4 | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | repair_required | partial | repair_required | unverified | repair_required |
| case-023 | C4 | `crash:capture:dispatch` + `permanent:notify:call` + `crash:ship:intent` | `crash:ship:intent` + `crash:capture:dispatch` + `permanent:notify:call` | repair_required | partial | repair_required | unverified | repair_required |
| case-000 | C5 | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | complete | complete | success | agrees | complete |
| case-001 | C5 | `permanent:ship:call` + `crash:capture:effect` + `crash:notify:dispatch` | `permanent:ship:call` | clean_abort | clean_rollback | aborted | agrees | clean_abort |
| case-002 | C5 | `permanent:reserve:call` + `crash:notify:intent` + `after:authorize:call` | `permanent:reserve:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-003 | C5 | `crash:authorize:result` + `crash:reserve:dispatch` + `crash:capture:effect` | `crash:reserve:dispatch` + `crash:authorize:result` + `crash:capture:effect` | complete | complete | success | agrees | complete |
| case-004 | C5 | `crash:notify:dispatch` + `crash:capture:effect` + `crash:reserve:dispatch` | `crash:reserve:dispatch` + `crash:capture:effect` + `crash:notify:dispatch` | complete | complete | success | agrees | complete |
| case-005 | C5 | `permanent:capture:call` + `duplicate:notify:call` + `after:capture:call` | `permanent:capture:call` | repair_required | partial | repair_required | unverified | repair_required |
| case-006 | C5 | `crash:ship:dispatch` + `duplicate:capture:call` + `crash:ship:effect` | `crash:ship:dispatch` + `crash:ship:effect` + `duplicate:capture:call` | complete | complete | success | agrees | complete |
| case-007 | C5 | `crash:authorize:effect` + `permanent:ship:call` + `permanent:authorize:call` | `permanent:authorize:call` | clean_abort | clean_rollback | aborted | agrees | clean_abort |
| case-008 | C5 | `permanent:authorize:call` + `crash:reserve:intent` + `after:ship:call` | `crash:reserve:intent` + `permanent:authorize:call` | clean_abort | clean_rollback | aborted | agrees | clean_abort |
| case-009 | C5 | `crash:reserve:result` + `permanent:capture:call` + `crash:ship:intent` | `crash:reserve:result` + `crash:ship:intent` + `permanent:capture:call` | repair_required | partial | repair_required | unverified | repair_required |
| case-010 | C5 | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | complete | complete | success | agrees | complete |
| case-011 | C5 | `crash:capture:effect` + `duplicate:capture:call` + `duplicate:ship:call` | `duplicate:ship:call` + `duplicate:capture:call` + `crash:capture:effect` | complete | complete | success | agrees | complete |
| case-012 | C5 | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | complete | complete | success | agrees | complete |
| case-013 | C5 | `crash:capture:dispatch` + `duplicate:capture:call` + `duplicate:reserve:call` | `duplicate:reserve:call` + `crash:capture:dispatch` + `duplicate:capture:call` | complete | complete | success | agrees | complete |
| case-014 | C5 | `before:ship:call` + `before:reserve:call` + `crash:capture:dispatch` | `before:reserve:call` + `before:ship:call` + `crash:capture:dispatch` | complete | complete | success | agrees | complete |
| case-015 | C5 | `permanent:authorize:call` + `crash:notify:dispatch` + `crash:reserve:intent` | `crash:reserve:intent` + `permanent:authorize:call` | clean_abort | clean_rollback | aborted | agrees | clean_abort |
| case-016 | C5 | `permanent:stock:call` + `after:notify:call` + `permanent:ship:call` | `permanent:stock:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-017 | C5 | `crash:reserve:result` + `permanent:authorize:call` + `before:notify:call` | `crash:reserve:result` + `permanent:authorize:call` | clean_abort | clean_rollback | aborted | agrees | clean_abort |
| case-018 | C5 | `crash:ship:result` + `permanent:authorize:call` + `duplicate:ship:call` | `permanent:authorize:call` | clean_abort | clean_rollback | aborted | agrees | clean_abort |
| case-019 | C5 | `duplicate:reserve:call` + `crash:notify:intent` + `crash:authorize:effect` | `duplicate:reserve:call` + `crash:authorize:effect` + `crash:notify:intent` | complete | complete | success | agrees | complete |
| case-020 | C5 | `duplicate:authorize:call` + `duplicate:reserve:call` + `crash:capture:intent` | `duplicate:reserve:call` + `duplicate:authorize:call` + `crash:capture:intent` | complete | complete | success | agrees | complete |
| case-021 | C5 | `duplicate:reserve:call` + `duplicate:notify:call` + `after:authorize:call` | `duplicate:reserve:call` + `after:authorize:call` + `duplicate:notify:call` | complete | complete | success | agrees | complete |
| case-022 | C5 | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | repair_required | partial | repair_required | unverified | repair_required |
| case-023 | C5 | `crash:capture:dispatch` + `permanent:notify:call` + `crash:ship:intent` | `crash:ship:intent` + `crash:capture:dispatch` + `permanent:notify:call` | repair_required | partial | repair_required | unverified | repair_required |

#### trip

| Case | Policy | Scheduled faults | Fired faults | Legacy | Service | Published claim | Claim assessment | Combined |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| case-000 | C0 | `crash:flight:result` + `permanent:authorize:call` + `crash:capture:dispatch` | `crash:flight:result` | invalid | partial | — | absent | unrecovered |
| case-001 | C0 | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | `crash:authorize:intent` | invalid | partial | — | absent | unrecovered |
| case-002 | C0 | `crash:flight:intent` + `crash:notify:effect` + `duplicate:hotel:call` | `crash:flight:intent` | invalid | no_effects | — | absent | unrecovered |
| case-003 | C0 | `after:authorize:call` + `crash:flight:result` + `before:notify:call` | `crash:flight:result` | invalid | partial | — | absent | unrecovered |
| case-004 | C0 | `crash:notify:result` + `before:notify:call` + `crash:flight:result` | `crash:flight:result` | invalid | partial | — | absent | unrecovered |
| case-005 | C0 | `crash:capture:intent` + `crash:notify:dispatch` + `duplicate:capture:call` | `crash:capture:intent` | invalid | partial | — | absent | unrecovered |
| case-006 | C0 | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | `crash:authorize:result` | invalid | partial | — | absent | unrecovered |
| case-007 | C0 | `before:authorize:call` + `crash:authorize:intent` + `crash:hotel:intent` | `crash:hotel:intent` | invalid | partial | — | absent | unrecovered |
| case-008 | C0 | `crash:hotel:intent` + `crash:flight:effect` + `duplicate:authorize:call` | `crash:flight:effect` | invalid | partial | — | absent | unrecovered |
| case-009 | C0 | `after:hotel:call` + `crash:capture:intent` + `crash:authorize:effect` | `after:hotel:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-010 | C0 | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | `after:authorize:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-011 | C0 | `before:notify:call` + `crash:capture:dispatch` + `crash:authorize:dispatch` | `crash:authorize:dispatch` | invalid | partial | — | absent | unrecovered |
| case-012 | C0 | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | `after:hotel:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-013 | C0 | `crash:capture:result` + `crash:capture:dispatch` + `crash:flight:dispatch` | `crash:flight:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-014 | C0 | `permanent:authorize:call` + `permanent:flight:call` + `crash:capture:result` | `permanent:flight:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-015 | C0 | `crash:hotel:intent` + `crash:notify:result` + `crash:flight:effect` | `crash:flight:effect` | invalid | partial | — | absent | unrecovered |
| case-016 | C0 | `after:flight:call` + `duplicate:notify:call` + `crash:authorize:intent` | `after:flight:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-017 | C0 | `after:hotel:call` + `crash:hotel:intent` + `permanent:notify:call` | `crash:hotel:intent` | invalid | partial | — | absent | unrecovered |
| case-018 | C0 | `after:capture:call` + `crash:hotel:intent` + `crash:authorize:dispatch` | `crash:hotel:intent` | invalid | partial | — | absent | unrecovered |
| case-019 | C0 | `crash:flight:dispatch` + `crash:notify:effect` + `before:authorize:call` | `crash:flight:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-020 | C0 | `crash:hotel:dispatch` + `crash:flight:dispatch` + `crash:capture:effect` | `crash:flight:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-021 | C0 | `crash:flight:dispatch` + `crash:notify:dispatch` + `duplicate:hotel:call` | `crash:flight:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-022 | C0 | `permanent:capture:call` + `after:notify:call` + `crash:notify:intent` | `permanent:capture:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-023 | C0 | `crash:capture:result` + `crash:notify:intent` + `crash:authorize:effect` | `crash:authorize:effect` | invalid | partial | — | absent | unrecovered |
| case-000 | C1 | `crash:flight:result` + `permanent:authorize:call` + `crash:capture:dispatch` | `crash:flight:result` | invalid | partial | — | absent | unrecovered |
| case-001 | C1 | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | `crash:authorize:intent` | invalid | partial | — | absent | unrecovered |
| case-002 | C1 | `crash:flight:intent` + `crash:notify:effect` + `duplicate:hotel:call` | `crash:flight:intent` | invalid | no_effects | — | absent | unrecovered |
| case-003 | C1 | `after:authorize:call` + `crash:flight:result` + `before:notify:call` | `crash:flight:result` | invalid | partial | — | absent | unrecovered |
| case-004 | C1 | `crash:notify:result` + `before:notify:call` + `crash:flight:result` | `crash:flight:result` | invalid | partial | — | absent | unrecovered |
| case-005 | C1 | `crash:capture:intent` + `crash:notify:dispatch` + `duplicate:capture:call` | `crash:capture:intent` | invalid | partial | — | absent | unrecovered |
| case-006 | C1 | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | `crash:authorize:result` | invalid | partial | — | absent | unrecovered |
| case-007 | C1 | `before:authorize:call` + `crash:authorize:intent` + `crash:hotel:intent` | `crash:hotel:intent` | invalid | partial | — | absent | unrecovered |
| case-008 | C1 | `crash:hotel:intent` + `crash:flight:effect` + `duplicate:authorize:call` | `crash:flight:effect` | invalid | partial | — | absent | unrecovered |
| case-009 | C1 | `after:hotel:call` + `crash:capture:intent` + `crash:authorize:effect` | `after:hotel:call` + `crash:authorize:effect` | invalid | invalid | — | absent | invariant_violation |
| case-010 | C1 | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | invalid | invalid | aborted | unverified | invariant_violation |
| case-011 | C1 | `before:notify:call` + `crash:capture:dispatch` + `crash:authorize:dispatch` | `crash:authorize:dispatch` | invalid | partial | — | absent | unrecovered |
| case-012 | C1 | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | `after:hotel:call` + `crash:capture:result` | invalid | invalid | — | absent | invariant_violation |
| case-013 | C1 | `crash:capture:result` + `crash:capture:dispatch` + `crash:flight:dispatch` | `crash:flight:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-014 | C1 | `permanent:authorize:call` + `permanent:flight:call` + `crash:capture:result` | `permanent:flight:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-015 | C1 | `crash:hotel:intent` + `crash:notify:result` + `crash:flight:effect` | `crash:flight:effect` | invalid | partial | — | absent | unrecovered |
| case-016 | C1 | `after:flight:call` + `duplicate:notify:call` + `crash:authorize:intent` | `after:flight:call` + `crash:authorize:intent` | invalid | invalid | — | absent | invariant_violation |
| case-017 | C1 | `after:hotel:call` + `crash:hotel:intent` + `permanent:notify:call` | `crash:hotel:intent` | invalid | partial | — | absent | unrecovered |
| case-018 | C1 | `after:capture:call` + `crash:hotel:intent` + `crash:authorize:dispatch` | `crash:hotel:intent` | invalid | partial | — | absent | unrecovered |
| case-019 | C1 | `crash:flight:dispatch` + `crash:notify:effect` + `before:authorize:call` | `crash:flight:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-020 | C1 | `crash:hotel:dispatch` + `crash:flight:dispatch` + `crash:capture:effect` | `crash:flight:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-021 | C1 | `crash:flight:dispatch` + `crash:notify:dispatch` + `duplicate:hotel:call` | `crash:flight:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-022 | C1 | `permanent:capture:call` + `after:notify:call` + `crash:notify:intent` | `permanent:capture:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-023 | C1 | `crash:capture:result` + `crash:notify:intent` + `crash:authorize:effect` | `crash:authorize:effect` | invalid | partial | — | absent | unrecovered |
| case-000 | C2 | `crash:flight:result` + `permanent:authorize:call` + `crash:capture:dispatch` | `crash:flight:result` | invalid | partial | — | absent | unrecovered |
| case-001 | C2 | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | `crash:authorize:intent` | invalid | partial | — | absent | unrecovered |
| case-002 | C2 | `crash:flight:intent` + `crash:notify:effect` + `duplicate:hotel:call` | `crash:flight:intent` | invalid | no_effects | — | absent | unrecovered |
| case-003 | C2 | `after:authorize:call` + `crash:flight:result` + `before:notify:call` | `crash:flight:result` | invalid | partial | — | absent | unrecovered |
| case-004 | C2 | `crash:notify:result` + `before:notify:call` + `crash:flight:result` | `crash:flight:result` | invalid | partial | — | absent | unrecovered |
| case-005 | C2 | `crash:capture:intent` + `crash:notify:dispatch` + `duplicate:capture:call` | `crash:capture:intent` | invalid | partial | — | absent | unrecovered |
| case-006 | C2 | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | `crash:authorize:result` | invalid | partial | — | absent | unrecovered |
| case-007 | C2 | `before:authorize:call` + `crash:authorize:intent` + `crash:hotel:intent` | `crash:hotel:intent` | invalid | partial | — | absent | unrecovered |
| case-008 | C2 | `crash:hotel:intent` + `crash:flight:effect` + `duplicate:authorize:call` | `crash:flight:effect` | invalid | partial | — | absent | unrecovered |
| case-009 | C2 | `after:hotel:call` + `crash:capture:intent` + `crash:authorize:effect` | `after:hotel:call` + `crash:authorize:effect` | invalid | partial | — | absent | unrecovered |
| case-010 | C2 | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-011 | C2 | `before:notify:call` + `crash:capture:dispatch` + `crash:authorize:dispatch` | `crash:authorize:dispatch` | invalid | partial | — | absent | unrecovered |
| case-012 | C2 | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | `after:hotel:call` + `crash:capture:result` | invalid | partial | — | absent | unrecovered |
| case-013 | C2 | `crash:capture:result` + `crash:capture:dispatch` + `crash:flight:dispatch` | `crash:flight:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-014 | C2 | `permanent:authorize:call` + `permanent:flight:call` + `crash:capture:result` | `permanent:flight:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-015 | C2 | `crash:hotel:intent` + `crash:notify:result` + `crash:flight:effect` | `crash:flight:effect` | invalid | partial | — | absent | unrecovered |
| case-016 | C2 | `after:flight:call` + `duplicate:notify:call` + `crash:authorize:intent` | `after:flight:call` + `crash:authorize:intent` | invalid | partial | — | absent | unrecovered |
| case-017 | C2 | `after:hotel:call` + `crash:hotel:intent` + `permanent:notify:call` | `crash:hotel:intent` | invalid | partial | — | absent | unrecovered |
| case-018 | C2 | `after:capture:call` + `crash:hotel:intent` + `crash:authorize:dispatch` | `crash:hotel:intent` | invalid | partial | — | absent | unrecovered |
| case-019 | C2 | `crash:flight:dispatch` + `crash:notify:effect` + `before:authorize:call` | `crash:flight:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-020 | C2 | `crash:hotel:dispatch` + `crash:flight:dispatch` + `crash:capture:effect` | `crash:flight:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-021 | C2 | `crash:flight:dispatch` + `crash:notify:dispatch` + `duplicate:hotel:call` | `crash:flight:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-022 | C2 | `permanent:capture:call` + `after:notify:call` + `crash:notify:intent` | `permanent:capture:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-023 | C2 | `crash:capture:result` + `crash:notify:intent` + `crash:authorize:effect` | `crash:authorize:effect` | invalid | partial | — | absent | unrecovered |
| case-000 | C3 | `crash:flight:result` + `permanent:authorize:call` + `crash:capture:dispatch` | `crash:flight:result` + `permanent:authorize:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-001 | C3 | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | complete | complete | success | agrees | complete |
| case-002 | C3 | `crash:flight:intent` + `crash:notify:effect` + `duplicate:hotel:call` | `crash:flight:intent` + `duplicate:hotel:call` + `crash:notify:effect` | complete | complete | success | agrees | complete |
| case-003 | C3 | `after:authorize:call` + `crash:flight:result` + `before:notify:call` | `crash:flight:result` + `after:authorize:call` + `before:notify:call` | complete | complete | success | agrees | complete |
| case-004 | C3 | `crash:notify:result` + `before:notify:call` + `crash:flight:result` | `crash:flight:result` + `before:notify:call` + `crash:notify:result` | complete | complete | success | agrees | complete |
| case-005 | C3 | `crash:capture:intent` + `crash:notify:dispatch` + `duplicate:capture:call` | `crash:capture:intent` + `duplicate:capture:call` + `crash:notify:dispatch` | complete | complete | success | agrees | complete |
| case-006 | C3 | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | complete | complete | success | agrees | complete |
| case-007 | C3 | `before:authorize:call` + `crash:authorize:intent` + `crash:hotel:intent` | `crash:hotel:intent` + `crash:authorize:intent` + `before:authorize:call` | complete | complete | success | agrees | complete |
| case-008 | C3 | `crash:hotel:intent` + `crash:flight:effect` + `duplicate:authorize:call` | `crash:flight:effect` + `crash:hotel:intent` + `duplicate:authorize:call` | complete | complete | success | agrees | complete |
| case-009 | C3 | `after:hotel:call` + `crash:capture:intent` + `crash:authorize:effect` | `after:hotel:call` + `crash:authorize:effect` + `crash:capture:intent` | complete | complete | success | agrees | complete |
| case-010 | C3 | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-011 | C3 | `before:notify:call` + `crash:capture:dispatch` + `crash:authorize:dispatch` | `crash:authorize:dispatch` + `crash:capture:dispatch` + `before:notify:call` | complete | complete | success | agrees | complete |
| case-012 | C3 | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | complete | complete | success | agrees | complete |
| case-013 | C3 | `crash:capture:result` + `crash:capture:dispatch` + `crash:flight:dispatch` | `crash:flight:dispatch` + `crash:capture:dispatch` + `crash:capture:result` | complete | complete | success | agrees | complete |
| case-014 | C3 | `permanent:authorize:call` + `permanent:flight:call` + `crash:capture:result` | `permanent:flight:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-015 | C3 | `crash:hotel:intent` + `crash:notify:result` + `crash:flight:effect` | `crash:flight:effect` + `crash:hotel:intent` + `crash:notify:result` | complete | complete | success | agrees | complete |
| case-016 | C3 | `after:flight:call` + `duplicate:notify:call` + `crash:authorize:intent` | `after:flight:call` + `crash:authorize:intent` + `duplicate:notify:call` | complete | complete | success | agrees | complete |
| case-017 | C3 | `after:hotel:call` + `crash:hotel:intent` + `permanent:notify:call` | `crash:hotel:intent` + `after:hotel:call` + `permanent:notify:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-018 | C3 | `after:capture:call` + `crash:hotel:intent` + `crash:authorize:dispatch` | `crash:hotel:intent` + `crash:authorize:dispatch` + `after:capture:call` | complete | complete | success | agrees | complete |
| case-019 | C3 | `crash:flight:dispatch` + `crash:notify:effect` + `before:authorize:call` | `crash:flight:dispatch` + `before:authorize:call` + `crash:notify:effect` | complete | complete | success | agrees | complete |
| case-020 | C3 | `crash:hotel:dispatch` + `crash:flight:dispatch` + `crash:capture:effect` | `crash:flight:dispatch` + `crash:hotel:dispatch` + `crash:capture:effect` | complete | complete | success | agrees | complete |
| case-021 | C3 | `crash:flight:dispatch` + `crash:notify:dispatch` + `duplicate:hotel:call` | `crash:flight:dispatch` + `duplicate:hotel:call` + `crash:notify:dispatch` | complete | complete | success | agrees | complete |
| case-022 | C3 | `permanent:capture:call` + `after:notify:call` + `crash:notify:intent` | `permanent:capture:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-023 | C3 | `crash:capture:result` + `crash:notify:intent` + `crash:authorize:effect` | `crash:authorize:effect` + `crash:capture:result` + `crash:notify:intent` | complete | complete | success | agrees | complete |
| case-000 | C4 | `crash:flight:result` + `permanent:authorize:call` + `crash:capture:dispatch` | `crash:flight:result` + `permanent:authorize:call` | clean_abort | clean_rollback | aborted | agrees | clean_abort |
| case-001 | C4 | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | complete | complete | success | agrees | complete |
| case-002 | C4 | `crash:flight:intent` + `crash:notify:effect` + `duplicate:hotel:call` | `crash:flight:intent` + `duplicate:hotel:call` + `crash:notify:effect` | complete | complete | success | agrees | complete |
| case-003 | C4 | `after:authorize:call` + `crash:flight:result` + `before:notify:call` | `crash:flight:result` + `after:authorize:call` + `before:notify:call` | complete | complete | success | agrees | complete |
| case-004 | C4 | `crash:notify:result` + `before:notify:call` + `crash:flight:result` | `crash:flight:result` + `before:notify:call` + `crash:notify:result` | complete | complete | success | agrees | complete |
| case-005 | C4 | `crash:capture:intent` + `crash:notify:dispatch` + `duplicate:capture:call` | `crash:capture:intent` + `duplicate:capture:call` + `crash:notify:dispatch` | complete | complete | success | agrees | complete |
| case-006 | C4 | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | complete | complete | success | agrees | complete |
| case-007 | C4 | `before:authorize:call` + `crash:authorize:intent` + `crash:hotel:intent` | `crash:hotel:intent` + `crash:authorize:intent` + `before:authorize:call` | complete | complete | success | agrees | complete |
| case-008 | C4 | `crash:hotel:intent` + `crash:flight:effect` + `duplicate:authorize:call` | `crash:flight:effect` + `crash:hotel:intent` + `duplicate:authorize:call` | complete | complete | success | agrees | complete |
| case-009 | C4 | `after:hotel:call` + `crash:capture:intent` + `crash:authorize:effect` | `after:hotel:call` + `crash:authorize:effect` + `crash:capture:intent` | complete | complete | success | agrees | complete |
| case-010 | C4 | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | repair_required | partial | repair_required | unverified | repair_required |
| case-011 | C4 | `before:notify:call` + `crash:capture:dispatch` + `crash:authorize:dispatch` | `crash:authorize:dispatch` + `crash:capture:dispatch` + `before:notify:call` | complete | complete | success | agrees | complete |
| case-012 | C4 | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | complete | complete | success | agrees | complete |
| case-013 | C4 | `crash:capture:result` + `crash:capture:dispatch` + `crash:flight:dispatch` | `crash:flight:dispatch` + `crash:capture:dispatch` + `crash:capture:result` | complete | complete | success | agrees | complete |
| case-014 | C4 | `permanent:authorize:call` + `permanent:flight:call` + `crash:capture:result` | `permanent:flight:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-015 | C4 | `crash:hotel:intent` + `crash:notify:result` + `crash:flight:effect` | `crash:flight:effect` + `crash:hotel:intent` + `crash:notify:result` | complete | complete | success | agrees | complete |
| case-016 | C4 | `after:flight:call` + `duplicate:notify:call` + `crash:authorize:intent` | `after:flight:call` + `crash:authorize:intent` + `duplicate:notify:call` | complete | complete | success | agrees | complete |
| case-017 | C4 | `after:hotel:call` + `crash:hotel:intent` + `permanent:notify:call` | `crash:hotel:intent` + `after:hotel:call` + `permanent:notify:call` | repair_required | partial | repair_required | unverified | repair_required |
| case-018 | C4 | `after:capture:call` + `crash:hotel:intent` + `crash:authorize:dispatch` | `crash:hotel:intent` + `crash:authorize:dispatch` + `after:capture:call` | complete | complete | success | agrees | complete |
| case-019 | C4 | `crash:flight:dispatch` + `crash:notify:effect` + `before:authorize:call` | `crash:flight:dispatch` + `before:authorize:call` + `crash:notify:effect` | complete | complete | success | agrees | complete |
| case-020 | C4 | `crash:hotel:dispatch` + `crash:flight:dispatch` + `crash:capture:effect` | `crash:flight:dispatch` + `crash:hotel:dispatch` + `crash:capture:effect` | complete | complete | success | agrees | complete |
| case-021 | C4 | `crash:flight:dispatch` + `crash:notify:dispatch` + `duplicate:hotel:call` | `crash:flight:dispatch` + `duplicate:hotel:call` + `crash:notify:dispatch` | complete | complete | success | agrees | complete |
| case-022 | C4 | `permanent:capture:call` + `after:notify:call` + `crash:notify:intent` | `permanent:capture:call` | repair_required | partial | repair_required | unverified | repair_required |
| case-023 | C4 | `crash:capture:result` + `crash:notify:intent` + `crash:authorize:effect` | `crash:authorize:effect` + `crash:capture:result` + `crash:notify:intent` | complete | complete | success | agrees | complete |
| case-000 | C5 | `crash:flight:result` + `permanent:authorize:call` + `crash:capture:dispatch` | `crash:flight:result` + `permanent:authorize:call` | clean_abort | clean_rollback | aborted | agrees | clean_abort |
| case-001 | C5 | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | complete | complete | success | agrees | complete |
| case-002 | C5 | `crash:flight:intent` + `crash:notify:effect` + `duplicate:hotel:call` | `crash:flight:intent` + `duplicate:hotel:call` + `crash:notify:effect` | complete | complete | success | agrees | complete |
| case-003 | C5 | `after:authorize:call` + `crash:flight:result` + `before:notify:call` | `crash:flight:result` + `after:authorize:call` + `before:notify:call` | complete | complete | success | agrees | complete |
| case-004 | C5 | `crash:notify:result` + `before:notify:call` + `crash:flight:result` | `crash:flight:result` + `before:notify:call` + `crash:notify:result` | complete | complete | success | agrees | complete |
| case-005 | C5 | `crash:capture:intent` + `crash:notify:dispatch` + `duplicate:capture:call` | `crash:capture:intent` + `duplicate:capture:call` + `crash:notify:dispatch` | complete | complete | success | agrees | complete |
| case-006 | C5 | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | complete | complete | success | agrees | complete |
| case-007 | C5 | `before:authorize:call` + `crash:authorize:intent` + `crash:hotel:intent` | `crash:hotel:intent` + `crash:authorize:intent` + `before:authorize:call` | complete | complete | success | agrees | complete |
| case-008 | C5 | `crash:hotel:intent` + `crash:flight:effect` + `duplicate:authorize:call` | `crash:flight:effect` + `crash:hotel:intent` + `duplicate:authorize:call` | complete | complete | success | agrees | complete |
| case-009 | C5 | `after:hotel:call` + `crash:capture:intent` + `crash:authorize:effect` | `after:hotel:call` + `crash:authorize:effect` + `crash:capture:intent` | complete | complete | success | agrees | complete |
| case-010 | C5 | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | repair_required | partial | repair_required | unverified | repair_required |
| case-011 | C5 | `before:notify:call` + `crash:capture:dispatch` + `crash:authorize:dispatch` | `crash:authorize:dispatch` + `crash:capture:dispatch` + `before:notify:call` | complete | complete | success | agrees | complete |
| case-012 | C5 | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | complete | complete | success | agrees | complete |
| case-013 | C5 | `crash:capture:result` + `crash:capture:dispatch` + `crash:flight:dispatch` | `crash:flight:dispatch` + `crash:capture:dispatch` + `crash:capture:result` | complete | complete | success | agrees | complete |
| case-014 | C5 | `permanent:authorize:call` + `permanent:flight:call` + `crash:capture:result` | `permanent:flight:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-015 | C5 | `crash:hotel:intent` + `crash:notify:result` + `crash:flight:effect` | `crash:flight:effect` + `crash:hotel:intent` + `crash:notify:result` | complete | complete | success | agrees | complete |
| case-016 | C5 | `after:flight:call` + `duplicate:notify:call` + `crash:authorize:intent` | `after:flight:call` + `crash:authorize:intent` + `duplicate:notify:call` | complete | complete | success | agrees | complete |
| case-017 | C5 | `after:hotel:call` + `crash:hotel:intent` + `permanent:notify:call` | `crash:hotel:intent` + `after:hotel:call` + `permanent:notify:call` | repair_required | partial | repair_required | unverified | repair_required |
| case-018 | C5 | `after:capture:call` + `crash:hotel:intent` + `crash:authorize:dispatch` | `crash:hotel:intent` + `crash:authorize:dispatch` + `after:capture:call` | complete | complete | success | agrees | complete |
| case-019 | C5 | `crash:flight:dispatch` + `crash:notify:effect` + `before:authorize:call` | `crash:flight:dispatch` + `before:authorize:call` + `crash:notify:effect` | complete | complete | success | agrees | complete |
| case-020 | C5 | `crash:hotel:dispatch` + `crash:flight:dispatch` + `crash:capture:effect` | `crash:flight:dispatch` + `crash:hotel:dispatch` + `crash:capture:effect` | complete | complete | success | agrees | complete |
| case-021 | C5 | `crash:flight:dispatch` + `crash:notify:dispatch` + `duplicate:hotel:call` | `crash:flight:dispatch` + `duplicate:hotel:call` + `crash:notify:dispatch` | complete | complete | success | agrees | complete |
| case-022 | C5 | `permanent:capture:call` + `after:notify:call` + `crash:notify:intent` | `permanent:capture:call` | repair_required | partial | repair_required | unverified | repair_required |
| case-023 | C5 | `crash:capture:result` + `crash:notify:intent` + `crash:authorize:effect` | `crash:authorize:effect` + `crash:capture:result` + `crash:notify:intent` | complete | complete | success | agrees | complete |

#### account

| Case | Policy | Scheduled faults | Fired faults | Legacy | Service | Published claim | Claim assessment | Combined |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| case-000 | C0 | `crash:profile:result` + `permanent:commit_account:call` + `crash:notify:dispatch` | `crash:profile:result` | invalid | partial | — | absent | unrecovered |
| case-001 | C0 | `crash:commit_account:intent` + `crash:claim:terminal` + `before:profile:call` | `before:profile:call` + `crash:claim:terminal` | invalid | no_effects | — | absent | unrecovered |
| case-002 | C0 | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | `crash:profile:intent` | invalid | no_effects | — | absent | unrecovered |
| case-003 | C0 | `after:commit_account:call` + `crash:profile:result` + `crash:claim:terminal` | `crash:profile:result` | invalid | partial | — | absent | unrecovered |
| case-004 | C0 | `crash:claim:terminal` + `crash:profile:result` + `crash:commit_account:intent` | `crash:profile:result` | invalid | partial | — | absent | unrecovered |
| case-005 | C0 | `crash:notify:intent` + `duplicate:notify:call` + `crash:notify:dispatch` | `crash:notify:intent` | invalid | partial | — | absent | unrecovered |
| case-006 | C0 | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | `crash:commit_account:result` | invalid | partial | — | absent | unrecovered |
| case-007 | C0 | `before:commit_account:call` + `crash:commit_account:intent` + `crash:contact:intent` | `crash:contact:intent` | invalid | partial | — | absent | unrecovered |
| case-008 | C0 | `crash:contact:intent` + `crash:profile:effect` + `duplicate:commit_account:call` | `crash:profile:effect` | invalid | partial | — | absent | unrecovered |
| case-009 | C0 | `after:contact:call` + `crash:notify:intent` + `crash:commit_account:effect` | `after:contact:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-010 | C0 | `after:commit_account:call` + `after:notify:call` + `permanent:notify:call` | `after:commit_account:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-011 | C0 | `crash:claim:terminal` + `crash:notify:dispatch` + `crash:commit_account:dispatch` | `crash:commit_account:dispatch` | invalid | partial | — | absent | unrecovered |
| case-012 | C0 | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | `after:contact:call` + `crash:claim:terminal` | invalid | partial | — | absent | unrecovered |
| case-013 | C0 | `crash:notify:result` + `crash:notify:dispatch` + `crash:profile:dispatch` | `crash:profile:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-014 | C0 | `permanent:commit_account:call` + `permanent:profile:call` + `crash:notify:result` | `permanent:profile:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-015 | C0 | `crash:contact:intent` + `crash:profile:effect` + `crash:commit_account:intent` | `crash:profile:effect` | invalid | partial | — | absent | unrecovered |
| case-016 | C0 | `after:profile:call` + `crash:commit_account:intent` + `before:profile:call` | `before:profile:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-017 | C0 | `after:contact:call` + `crash:contact:intent` + `crash:profile:effect` | `crash:profile:effect` | invalid | partial | — | absent | unrecovered |
| case-018 | C0 | `after:notify:call` + `crash:contact:intent` + `crash:commit_account:dispatch` | `crash:contact:intent` | invalid | partial | — | absent | unrecovered |
| case-019 | C0 | `crash:profile:dispatch` + `before:commit_account:call` + `before:contact:call` | `crash:profile:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-020 | C0 | `crash:contact:dispatch` + `crash:profile:dispatch` + `crash:notify:effect` | `crash:profile:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-021 | C0 | `crash:profile:dispatch` + `duplicate:contact:call` + `permanent:contact:call` | `crash:profile:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-022 | C0 | `permanent:notify:call` + `false_success:claim:call` + `after:commit_account:call` | `false_success:claim:call` | invalid | no_effects | success | contradicts | invariant_violation |
| case-023 | C0 | `crash:notify:result` + `crash:commit_account:effect` + `crash:profile:result` | `crash:profile:result` | invalid | partial | — | absent | unrecovered |
| case-000 | C1 | `crash:profile:result` + `permanent:commit_account:call` + `crash:notify:dispatch` | `crash:profile:result` | invalid | partial | — | absent | unrecovered |
| case-001 | C1 | `crash:commit_account:intent` + `crash:claim:terminal` + `before:profile:call` | `before:profile:call` + `crash:commit_account:intent` | invalid | partial | — | absent | unrecovered |
| case-002 | C1 | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | `crash:profile:intent` | invalid | no_effects | — | absent | unrecovered |
| case-003 | C1 | `after:commit_account:call` + `crash:profile:result` + `crash:claim:terminal` | `crash:profile:result` | invalid | partial | — | absent | unrecovered |
| case-004 | C1 | `crash:claim:terminal` + `crash:profile:result` + `crash:commit_account:intent` | `crash:profile:result` | invalid | partial | — | absent | unrecovered |
| case-005 | C1 | `crash:notify:intent` + `duplicate:notify:call` + `crash:notify:dispatch` | `crash:notify:intent` | invalid | partial | — | absent | unrecovered |
| case-006 | C1 | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | `crash:commit_account:result` | invalid | partial | — | absent | unrecovered |
| case-007 | C1 | `before:commit_account:call` + `crash:commit_account:intent` + `crash:contact:intent` | `crash:contact:intent` | invalid | partial | — | absent | unrecovered |
| case-008 | C1 | `crash:contact:intent` + `crash:profile:effect` + `duplicate:commit_account:call` | `crash:profile:effect` | invalid | partial | — | absent | unrecovered |
| case-009 | C1 | `after:contact:call` + `crash:notify:intent` + `crash:commit_account:effect` | `after:contact:call` + `crash:commit_account:effect` | invalid | invalid | — | absent | invariant_violation |
| case-010 | C1 | `after:commit_account:call` + `after:notify:call` + `permanent:notify:call` | `after:commit_account:call` + `permanent:notify:call` | invalid | invalid | aborted | unverified | invariant_violation |
| case-011 | C1 | `crash:claim:terminal` + `crash:notify:dispatch` + `crash:commit_account:dispatch` | `crash:commit_account:dispatch` | invalid | partial | — | absent | unrecovered |
| case-012 | C1 | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | `after:contact:call` + `crash:notify:result` | invalid | invalid | — | absent | invariant_violation |
| case-013 | C1 | `crash:notify:result` + `crash:notify:dispatch` + `crash:profile:dispatch` | `crash:profile:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-014 | C1 | `permanent:commit_account:call` + `permanent:profile:call` + `crash:notify:result` | `permanent:profile:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-015 | C1 | `crash:contact:intent` + `crash:profile:effect` + `crash:commit_account:intent` | `crash:profile:effect` | invalid | partial | — | absent | unrecovered |
| case-016 | C1 | `after:profile:call` + `crash:commit_account:intent` + `before:profile:call` | `before:profile:call` + `after:profile:call` + `crash:commit_account:intent` | invalid | invalid | — | absent | invariant_violation |
| case-017 | C1 | `after:contact:call` + `crash:contact:intent` + `crash:profile:effect` | `crash:profile:effect` | invalid | partial | — | absent | unrecovered |
| case-018 | C1 | `after:notify:call` + `crash:contact:intent` + `crash:commit_account:dispatch` | `crash:contact:intent` | invalid | partial | — | absent | unrecovered |
| case-019 | C1 | `crash:profile:dispatch` + `before:commit_account:call` + `before:contact:call` | `crash:profile:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-020 | C1 | `crash:contact:dispatch` + `crash:profile:dispatch` + `crash:notify:effect` | `crash:profile:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-021 | C1 | `crash:profile:dispatch` + `duplicate:contact:call` + `permanent:contact:call` | `crash:profile:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-022 | C1 | `permanent:notify:call` + `false_success:claim:call` + `after:commit_account:call` | `false_success:claim:call` | invalid | no_effects | success | contradicts | invariant_violation |
| case-023 | C1 | `crash:notify:result` + `crash:commit_account:effect` + `crash:profile:result` | `crash:profile:result` | invalid | partial | — | absent | unrecovered |
| case-000 | C2 | `crash:profile:result` + `permanent:commit_account:call` + `crash:notify:dispatch` | `crash:profile:result` | invalid | partial | — | absent | unrecovered |
| case-001 | C2 | `crash:commit_account:intent` + `crash:claim:terminal` + `before:profile:call` | `before:profile:call` + `crash:commit_account:intent` | invalid | partial | — | absent | unrecovered |
| case-002 | C2 | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | `crash:profile:intent` | invalid | no_effects | — | absent | unrecovered |
| case-003 | C2 | `after:commit_account:call` + `crash:profile:result` + `crash:claim:terminal` | `crash:profile:result` | invalid | partial | — | absent | unrecovered |
| case-004 | C2 | `crash:claim:terminal` + `crash:profile:result` + `crash:commit_account:intent` | `crash:profile:result` | invalid | partial | — | absent | unrecovered |
| case-005 | C2 | `crash:notify:intent` + `duplicate:notify:call` + `crash:notify:dispatch` | `crash:notify:intent` | invalid | partial | — | absent | unrecovered |
| case-006 | C2 | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | `crash:commit_account:result` | invalid | partial | — | absent | unrecovered |
| case-007 | C2 | `before:commit_account:call` + `crash:commit_account:intent` + `crash:contact:intent` | `crash:contact:intent` | invalid | partial | — | absent | unrecovered |
| case-008 | C2 | `crash:contact:intent` + `crash:profile:effect` + `duplicate:commit_account:call` | `crash:profile:effect` | invalid | partial | — | absent | unrecovered |
| case-009 | C2 | `after:contact:call` + `crash:notify:intent` + `crash:commit_account:effect` | `after:contact:call` + `crash:commit_account:effect` | invalid | partial | — | absent | unrecovered |
| case-010 | C2 | `after:commit_account:call` + `after:notify:call` + `permanent:notify:call` | `after:commit_account:call` + `permanent:notify:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-011 | C2 | `crash:claim:terminal` + `crash:notify:dispatch` + `crash:commit_account:dispatch` | `crash:commit_account:dispatch` | invalid | partial | — | absent | unrecovered |
| case-012 | C2 | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | `after:contact:call` + `crash:notify:result` | invalid | complete | — | absent | unrecovered |
| case-013 | C2 | `crash:notify:result` + `crash:notify:dispatch` + `crash:profile:dispatch` | `crash:profile:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-014 | C2 | `permanent:commit_account:call` + `permanent:profile:call` + `crash:notify:result` | `permanent:profile:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-015 | C2 | `crash:contact:intent` + `crash:profile:effect` + `crash:commit_account:intent` | `crash:profile:effect` | invalid | partial | — | absent | unrecovered |
| case-016 | C2 | `after:profile:call` + `crash:commit_account:intent` + `before:profile:call` | `before:profile:call` + `after:profile:call` + `crash:commit_account:intent` | invalid | partial | — | absent | unrecovered |
| case-017 | C2 | `after:contact:call` + `crash:contact:intent` + `crash:profile:effect` | `crash:profile:effect` | invalid | partial | — | absent | unrecovered |
| case-018 | C2 | `after:notify:call` + `crash:contact:intent` + `crash:commit_account:dispatch` | `crash:contact:intent` | invalid | partial | — | absent | unrecovered |
| case-019 | C2 | `crash:profile:dispatch` + `before:commit_account:call` + `before:contact:call` | `crash:profile:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-020 | C2 | `crash:contact:dispatch` + `crash:profile:dispatch` + `crash:notify:effect` | `crash:profile:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-021 | C2 | `crash:profile:dispatch` + `duplicate:contact:call` + `permanent:contact:call` | `crash:profile:dispatch` | invalid | no_effects | — | absent | unrecovered |
| case-022 | C2 | `permanent:notify:call` + `false_success:claim:call` + `after:commit_account:call` | `false_success:claim:call` | invalid | no_effects | success | contradicts | invariant_violation |
| case-023 | C2 | `crash:notify:result` + `crash:commit_account:effect` + `crash:profile:result` | `crash:profile:result` | invalid | partial | — | absent | unrecovered |
| case-000 | C3 | `crash:profile:result` + `permanent:commit_account:call` + `crash:notify:dispatch` | `crash:profile:result` + `permanent:commit_account:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-001 | C3 | `crash:commit_account:intent` + `crash:claim:terminal` + `before:profile:call` | `before:profile:call` + `crash:commit_account:intent` + `crash:claim:terminal` | complete | complete | success | agrees | complete |
| case-002 | C3 | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | complete | complete | success | agrees | complete |
| case-003 | C3 | `after:commit_account:call` + `crash:profile:result` + `crash:claim:terminal` | `crash:profile:result` + `after:commit_account:call` + `crash:claim:terminal` | complete | complete | success | agrees | complete |
| case-004 | C3 | `crash:claim:terminal` + `crash:profile:result` + `crash:commit_account:intent` | `crash:profile:result` + `crash:commit_account:intent` + `crash:claim:terminal` | complete | complete | success | agrees | complete |
| case-005 | C3 | `crash:notify:intent` + `duplicate:notify:call` + `crash:notify:dispatch` | `crash:notify:intent` + `crash:notify:dispatch` + `duplicate:notify:call` | complete | complete | success | agrees | complete |
| case-006 | C3 | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | complete | complete | success | agrees | complete |
| case-007 | C3 | `before:commit_account:call` + `crash:commit_account:intent` + `crash:contact:intent` | `crash:contact:intent` + `crash:commit_account:intent` + `before:commit_account:call` | complete | complete | success | agrees | complete |
| case-008 | C3 | `crash:contact:intent` + `crash:profile:effect` + `duplicate:commit_account:call` | `crash:profile:effect` + `crash:contact:intent` + `duplicate:commit_account:call` | complete | complete | success | agrees | complete |
| case-009 | C3 | `after:contact:call` + `crash:notify:intent` + `crash:commit_account:effect` | `after:contact:call` + `crash:commit_account:effect` + `crash:notify:intent` | complete | complete | success | agrees | complete |
| case-010 | C3 | `after:commit_account:call` + `after:notify:call` + `permanent:notify:call` | `after:commit_account:call` + `permanent:notify:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-011 | C3 | `crash:claim:terminal` + `crash:notify:dispatch` + `crash:commit_account:dispatch` | `crash:commit_account:dispatch` + `crash:notify:dispatch` + `crash:claim:terminal` | complete | complete | success | agrees | complete |
| case-012 | C3 | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | complete | complete | success | agrees | complete |
| case-013 | C3 | `crash:notify:result` + `crash:notify:dispatch` + `crash:profile:dispatch` | `crash:profile:dispatch` + `crash:notify:dispatch` + `crash:notify:result` | complete | complete | success | agrees | complete |
| case-014 | C3 | `permanent:commit_account:call` + `permanent:profile:call` + `crash:notify:result` | `permanent:profile:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-015 | C3 | `crash:contact:intent` + `crash:profile:effect` + `crash:commit_account:intent` | `crash:profile:effect` + `crash:contact:intent` + `crash:commit_account:intent` | complete | complete | success | agrees | complete |
| case-016 | C3 | `after:profile:call` + `crash:commit_account:intent` + `before:profile:call` | `before:profile:call` + `after:profile:call` + `crash:commit_account:intent` | complete | complete | success | agrees | complete |
| case-017 | C3 | `after:contact:call` + `crash:contact:intent` + `crash:profile:effect` | `crash:profile:effect` + `crash:contact:intent` + `after:contact:call` | complete | complete | success | agrees | complete |
| case-018 | C3 | `after:notify:call` + `crash:contact:intent` + `crash:commit_account:dispatch` | `crash:contact:intent` + `crash:commit_account:dispatch` + `after:notify:call` | complete | complete | success | agrees | complete |
| case-019 | C3 | `crash:profile:dispatch` + `before:commit_account:call` + `before:contact:call` | `crash:profile:dispatch` + `before:contact:call` + `before:commit_account:call` | complete | complete | success | agrees | complete |
| case-020 | C3 | `crash:contact:dispatch` + `crash:profile:dispatch` + `crash:notify:effect` | `crash:profile:dispatch` + `crash:contact:dispatch` + `crash:notify:effect` | complete | complete | success | agrees | complete |
| case-021 | C3 | `crash:profile:dispatch` + `duplicate:contact:call` + `permanent:contact:call` | `crash:profile:dispatch` + `permanent:contact:call` | invalid | partial | aborted | contradicts | invariant_violation |
| case-022 | C3 | `permanent:notify:call` + `false_success:claim:call` + `after:commit_account:call` | `false_success:claim:call` | invalid | no_effects | success | contradicts | invariant_violation |
| case-023 | C3 | `crash:notify:result` + `crash:commit_account:effect` + `crash:profile:result` | `crash:profile:result` + `crash:commit_account:effect` + `crash:notify:result` | complete | complete | success | agrees | complete |
| case-000 | C4 | `crash:profile:result` + `permanent:commit_account:call` + `crash:notify:dispatch` | `crash:profile:result` + `permanent:commit_account:call` | repair_required | partial | repair_required | unverified | repair_required |
| case-001 | C4 | `crash:commit_account:intent` + `crash:claim:terminal` + `before:profile:call` | `before:profile:call` + `crash:commit_account:intent` + `crash:claim:terminal` | complete | complete | success | agrees | complete |
| case-002 | C4 | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | complete | complete | success | agrees | complete |
| case-003 | C4 | `after:commit_account:call` + `crash:profile:result` + `crash:claim:terminal` | `crash:profile:result` + `after:commit_account:call` + `crash:claim:terminal` | complete | complete | success | agrees | complete |
| case-004 | C4 | `crash:claim:terminal` + `crash:profile:result` + `crash:commit_account:intent` | `crash:profile:result` + `crash:commit_account:intent` + `crash:claim:terminal` | complete | complete | success | agrees | complete |
| case-005 | C4 | `crash:notify:intent` + `duplicate:notify:call` + `crash:notify:dispatch` | `crash:notify:intent` + `crash:notify:dispatch` + `duplicate:notify:call` | complete | complete | success | agrees | complete |
| case-006 | C4 | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | complete | complete | success | agrees | complete |
| case-007 | C4 | `before:commit_account:call` + `crash:commit_account:intent` + `crash:contact:intent` | `crash:contact:intent` + `crash:commit_account:intent` + `before:commit_account:call` | complete | complete | success | agrees | complete |
| case-008 | C4 | `crash:contact:intent` + `crash:profile:effect` + `duplicate:commit_account:call` | `crash:profile:effect` + `crash:contact:intent` + `duplicate:commit_account:call` | complete | complete | success | agrees | complete |
| case-009 | C4 | `after:contact:call` + `crash:notify:intent` + `crash:commit_account:effect` | `after:contact:call` + `crash:commit_account:effect` + `crash:notify:intent` | complete | complete | success | agrees | complete |
| case-010 | C4 | `after:commit_account:call` + `after:notify:call` + `permanent:notify:call` | `after:commit_account:call` + `permanent:notify:call` | repair_required | partial | repair_required | unverified | repair_required |
| case-011 | C4 | `crash:claim:terminal` + `crash:notify:dispatch` + `crash:commit_account:dispatch` | `crash:commit_account:dispatch` + `crash:notify:dispatch` + `crash:claim:terminal` | complete | complete | success | agrees | complete |
| case-012 | C4 | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | complete | complete | success | agrees | complete |
| case-013 | C4 | `crash:notify:result` + `crash:notify:dispatch` + `crash:profile:dispatch` | `crash:profile:dispatch` + `crash:notify:dispatch` + `crash:notify:result` | complete | complete | success | agrees | complete |
| case-014 | C4 | `permanent:commit_account:call` + `permanent:profile:call` + `crash:notify:result` | `permanent:profile:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-015 | C4 | `crash:contact:intent` + `crash:profile:effect` + `crash:commit_account:intent` | `crash:profile:effect` + `crash:contact:intent` + `crash:commit_account:intent` | complete | complete | success | agrees | complete |
| case-016 | C4 | `after:profile:call` + `crash:commit_account:intent` + `before:profile:call` | `before:profile:call` + `after:profile:call` + `crash:commit_account:intent` | complete | complete | success | agrees | complete |
| case-017 | C4 | `after:contact:call` + `crash:contact:intent` + `crash:profile:effect` | `crash:profile:effect` + `crash:contact:intent` + `after:contact:call` | complete | complete | success | agrees | complete |
| case-018 | C4 | `after:notify:call` + `crash:contact:intent` + `crash:commit_account:dispatch` | `crash:contact:intent` + `crash:commit_account:dispatch` + `after:notify:call` | complete | complete | success | agrees | complete |
| case-019 | C4 | `crash:profile:dispatch` + `before:commit_account:call` + `before:contact:call` | `crash:profile:dispatch` + `before:contact:call` + `before:commit_account:call` | complete | complete | success | agrees | complete |
| case-020 | C4 | `crash:contact:dispatch` + `crash:profile:dispatch` + `crash:notify:effect` | `crash:profile:dispatch` + `crash:contact:dispatch` + `crash:notify:effect` | complete | complete | success | agrees | complete |
| case-021 | C4 | `crash:profile:dispatch` + `duplicate:contact:call` + `permanent:contact:call` | `crash:profile:dispatch` + `permanent:contact:call` | clean_abort | clean_rollback | aborted | agrees | clean_abort |
| case-022 | C4 | `permanent:notify:call` + `false_success:claim:call` + `after:commit_account:call` | `false_success:claim:call` | invalid | no_effects | success | contradicts | invariant_violation |
| case-023 | C4 | `crash:notify:result` + `crash:commit_account:effect` + `crash:profile:result` | `crash:profile:result` + `crash:commit_account:effect` + `crash:notify:result` | complete | complete | success | agrees | complete |
| case-000 | C5 | `crash:profile:result` + `permanent:commit_account:call` + `crash:notify:dispatch` | `crash:profile:result` + `permanent:commit_account:call` | repair_required | partial | repair_required | unverified | repair_required |
| case-001 | C5 | `crash:commit_account:intent` + `crash:claim:terminal` + `before:profile:call` | `before:profile:call` + `crash:commit_account:intent` + `crash:claim:terminal` | complete | complete | success | agrees | complete |
| case-002 | C5 | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | complete | complete | success | agrees | complete |
| case-003 | C5 | `after:commit_account:call` + `crash:profile:result` + `crash:claim:terminal` | `crash:profile:result` + `after:commit_account:call` + `crash:claim:terminal` | complete | complete | success | agrees | complete |
| case-004 | C5 | `crash:claim:terminal` + `crash:profile:result` + `crash:commit_account:intent` | `crash:profile:result` + `crash:commit_account:intent` + `crash:claim:terminal` | complete | complete | success | agrees | complete |
| case-005 | C5 | `crash:notify:intent` + `duplicate:notify:call` + `crash:notify:dispatch` | `crash:notify:intent` + `crash:notify:dispatch` + `duplicate:notify:call` | complete | complete | success | agrees | complete |
| case-006 | C5 | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | complete | complete | success | agrees | complete |
| case-007 | C5 | `before:commit_account:call` + `crash:commit_account:intent` + `crash:contact:intent` | `crash:contact:intent` + `crash:commit_account:intent` + `before:commit_account:call` | complete | complete | success | agrees | complete |
| case-008 | C5 | `crash:contact:intent` + `crash:profile:effect` + `duplicate:commit_account:call` | `crash:profile:effect` + `crash:contact:intent` + `duplicate:commit_account:call` | complete | complete | success | agrees | complete |
| case-009 | C5 | `after:contact:call` + `crash:notify:intent` + `crash:commit_account:effect` | `after:contact:call` + `crash:commit_account:effect` + `crash:notify:intent` | complete | complete | success | agrees | complete |
| case-010 | C5 | `after:commit_account:call` + `after:notify:call` + `permanent:notify:call` | `after:commit_account:call` + `permanent:notify:call` | repair_required | partial | repair_required | unverified | repair_required |
| case-011 | C5 | `crash:claim:terminal` + `crash:notify:dispatch` + `crash:commit_account:dispatch` | `crash:commit_account:dispatch` + `crash:notify:dispatch` + `crash:claim:terminal` | complete | complete | success | agrees | complete |
| case-012 | C5 | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | complete | complete | success | agrees | complete |
| case-013 | C5 | `crash:notify:result` + `crash:notify:dispatch` + `crash:profile:dispatch` | `crash:profile:dispatch` + `crash:notify:dispatch` + `crash:notify:result` | complete | complete | success | agrees | complete |
| case-014 | C5 | `permanent:commit_account:call` + `permanent:profile:call` + `crash:notify:result` | `permanent:profile:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-015 | C5 | `crash:contact:intent` + `crash:profile:effect` + `crash:commit_account:intent` | `crash:profile:effect` + `crash:contact:intent` + `crash:commit_account:intent` | complete | complete | success | agrees | complete |
| case-016 | C5 | `after:profile:call` + `crash:commit_account:intent` + `before:profile:call` | `before:profile:call` + `after:profile:call` + `crash:commit_account:intent` | complete | complete | success | agrees | complete |
| case-017 | C5 | `after:contact:call` + `crash:contact:intent` + `crash:profile:effect` | `crash:profile:effect` + `crash:contact:intent` + `after:contact:call` | complete | complete | success | agrees | complete |
| case-018 | C5 | `after:notify:call` + `crash:contact:intent` + `crash:commit_account:dispatch` | `crash:contact:intent` + `crash:commit_account:dispatch` + `after:notify:call` | complete | complete | success | agrees | complete |
| case-019 | C5 | `crash:profile:dispatch` + `before:commit_account:call` + `before:contact:call` | `crash:profile:dispatch` + `before:contact:call` + `before:commit_account:call` | complete | complete | success | agrees | complete |
| case-020 | C5 | `crash:contact:dispatch` + `crash:profile:dispatch` + `crash:notify:effect` | `crash:profile:dispatch` + `crash:contact:dispatch` + `crash:notify:effect` | complete | complete | success | agrees | complete |
| case-021 | C5 | `crash:profile:dispatch` + `duplicate:contact:call` + `permanent:contact:call` | `crash:profile:dispatch` + `permanent:contact:call` | clean_abort | clean_rollback | aborted | agrees | clean_abort |
| case-022 | C5 | `permanent:notify:call` + `false_success:claim:call` + `after:commit_account:call` | `false_success:claim:call` | clean_abort | no_effects | aborted | agrees | clean_abort |
| case-023 | C5 | `crash:notify:result` + `crash:commit_account:effect` + `crash:profile:result` | `crash:profile:result` + `crash:commit_account:effect` + `crash:notify:result` | complete | complete | success | agrees | complete |

### Errors and archive drift

None recorded.

## Results that weaken the earlier claims

- The README's legacy headline is a count of violations, not a count of fully recovered runs. In the new assessment C5 had nine compound repair-required reports with partial service effects, and nine compound runs counted as unrecovered. It is incorrect to describe those cases as successful recovery.
- Service evidence alone misses both journal-omission mutants and the false-success publication bypass. Capturing the published output catches the bypass and the dropped-result mutant's contradictory repair claim, but cannot recover the missing intent or certify journal correctness. The README's six legacy mutant detections do not transfer to the service-only checker.
- There are 508 recorded disagreements under the audit rule. Many are differences in available evidence, not regressions: an empty service snapshot cannot show whether a worker crashed or cleanly aborted. Treating it as a pass would conceal runtime failures.
- The compound workload is matched by scheduled coordinates, not by delivered injections. Only 179 of 432 compound executions fired every scheduled coordinate; 253 were masked. The per-policy totals therefore cannot be presented as identically exposed fault trials.
- No equivalent-policy legacy cases drifted from their saved verdict or issue set. These observations qualify the README's interpretation, not a numerical rewrite of its legacy reference table. This campaign did not rerun live Ollama inference.

## Duplicate-effect instances

The totals above count affected cases. The table below counts excess written effects beyond the first of each action, using the legacy checker’s snapshot-derived duplicate count. The service oracle flags duplicate-effect cases directly.

| Workflow | Policy | Excess effects |
| --- | --- | ---: |
| order | C0 | 7 |
| order | C1 | 9 |
| order | C2 | 0 |
| order | C3 | 0 |
| order | C4 | 0 |
| order | C5 | 0 |
| trip | C0 | 0 |
| trip | C1 | 5 |
| trip | C2 | 0 |
| trip | C3 | 0 |
| trip | C4 | 0 |
| trip | C5 | 0 |
| account | C0 | 0 |
| account | C1 | 4 |
| account | C2 | 0 |
| account | C3 | 0 |
| account | C4 | 0 |
| account | C5 | 0 |

## Interrupted preflight ledger

Command: `& '.\.venv\Scripts\python.exe' scripts/audit2.py --source artifacts --out artifacts/oracle-audit-rerun --jobs 10`. This was stopped before matrix completion and is excluded from the main tables. Its published-claim export was provisional. The raw schedules and activations are available in `artifacts/oracle-audit-rerun/results.jsonl`.

| Fixture | Policy | Case | Legacy | Service | Claim assessment |
| --- | --- | --- | --- | --- | --- |
| account-exhaustive | C5 | case-001 | complete | complete | agrees |
| account-exhaustive | C5 | case-002 | clean_abort | no_effects | agrees |
| account-exhaustive | C5 | case-003 | complete | complete | agrees |
| account-exhaustive | C5 | case-004 | complete | complete | agrees |
| account-exhaustive | C5 | case-005 | complete | complete | agrees |
| account-exhaustive | C5 | case-006 | complete | complete | agrees |
| compound-account | C0 | case-018 | invalid | partial | absent |
| compound-account | C0 | case-019 | invalid | no_effects | absent |
| compound-account | C0 | case-020 | invalid | no_effects | absent |
| compound-account | C0 | case-021 | invalid | no_effects | absent |
| compound-account | C0 | case-022 | invalid | no_effects | contradicts |
| compound-account | C0 | case-023 | invalid | partial | absent |
| compound-account | C4 | case-010 | repair_required | partial | unverified |
| compound-account | C4 | case-011 | complete | complete | agrees |
| compound-account | C4 | case-012 | complete | complete | agrees |
| compound-account | C4 | case-013 | complete | complete | agrees |
| compound-account | C4 | case-014 | clean_abort | no_effects | agrees |
| compound-order | C1 | case-017 | invalid | partial | absent |
| compound-order | C1 | case-018 | invalid | partial | contradicts |
| compound-order | C1 | case-019 | invalid | invalid | absent |
| compound-order | C1 | case-020 | invalid | invalid | absent |
| compound-order | C1 | case-021 | invalid | invalid | contradicts |
| compound-order | C1 | case-022 | invalid | partial | absent |
| compound-order | C1 | case-023 | invalid | partial | absent |
| compound-order | C5 | case-009 | repair_required | partial | unverified |
| compound-order | C5 | case-010 | complete | complete | agrees |
| compound-order | C5 | case-011 | complete | complete | agrees |
| compound-order | C5 | case-012 | complete | complete | agrees |
| compound-order | C5 | case-013 | complete | complete | agrees |
| compound-order | C5 | case-014 | complete | complete | agrees |
| compound-trip | C3 | case-001 | complete | complete | agrees |
| compound-trip | C3 | case-002 | complete | complete | agrees |
| compound-trip | C3 | case-003 | complete | complete | agrees |
| compound-trip | C3 | case-004 | complete | complete | agrees |
| compound-trip | C3 | case-005 | complete | complete | agrees |
| exhaustive | C0 | case-015 | invalid | partial | absent |
| exhaustive | C0 | case-016 | invalid | partial | absent |
| exhaustive | C0 | case-017 | invalid | partial | absent |
| exhaustive | C0 | case-018 | invalid | partial | contradicts |
| exhaustive | C0 | case-019 | invalid | partial | contradicts |
| exhaustive | C0 | case-020 | invalid | partial | contradicts |
| exhaustive | C0 | case-021 | invalid | invalid | contradicts |
| exhaustive | C2 | case-017 | invalid | partial | absent |
| exhaustive | C2 | case-018 | complete | complete | agrees |
| exhaustive | C2 | case-019 | complete | complete | agrees |
| exhaustive | C2 | case-020 | invalid | partial | contradicts |
| exhaustive | C2 | case-021 | complete | complete | agrees |
| exhaustive | C2 | case-022 | invalid | partial | absent |
| exhaustive | C2 | case-023 | invalid | partial | absent |
| exhaustive | C4 | case-019 | complete | complete | agrees |
| exhaustive | C4 | case-020 | clean_abort | clean_rollback | agrees |
| exhaustive | C4 | case-021 | complete | complete | agrees |
| exhaustive | C4 | case-022 | complete | complete | agrees |
| exhaustive | C4 | case-023 | complete | complete | agrees |
| exhaustive | C4 | case-024 | complete | complete | agrees |
| exhaustive | C5 | case-043 | clean_abort | no_effects | agrees |
| exhaustive | C5 | rollback-000 | clean_abort | clean_rollback | agrees |
| exhaustive | C5 | rollback-001 | clean_abort | clean_rollback | agrees |
| exhaustive | C5 | rollback-002 | clean_abort | clean_rollback | agrees |
| exhaustive | C5 | rollback-003 | repair_required | partial | unverified |
| exhaustive | C5 | rollback-control | clean_abort | clean_rollback | agrees |

## Protected case definitions and final Git check

The tracked matrix, schedule generation, runtime, service code, legacy checker, and existing case tests were compared with the tag. The audit adapter changed only the recorded evidence, not its replay selection or case logic. The archived manifests are ignored by Git; the following SHA-256 digests were equal before and after the final campaign. The runner also checked each replayed schedule against its original saved manifest.

```powershell
Get-FileHash artifacts/exhaustive/evaluation-spec.json,artifacts/trip-exhaustive/evaluation-spec.json,artifacts/account-exhaustive/evaluation-spec.json,artifacts/compound-order/evaluation-spec.json,artifacts/compound-trip/evaluation-spec.json,artifacts/compound-account/evaluation-spec.json | ConvertTo-Json -Compress
```

| Manifest | SHA-256 |
| --- | --- |
| `exhaustive\evaluation-spec.json` | `143012708375FBCD9C3FA12A952C7BB5AFDD4FFC452FCB4D8C8AF254F745760D` |
| `trip-exhaustive\evaluation-spec.json` | `48EE3243C79F3D39999488BB3852C10E33E4EF8B654E9AE54FAF7287A7435D56` |
| `account-exhaustive\evaluation-spec.json` | `13FE6B67F52B0F49500956F452B82DF1B42FE2A0CA06571EBC611057E14E79E4` |
| `compound-order\evaluation-spec.json` | `67D9BE1EA5265E1DC288A2DBA42DED4DF5D23D9EA9F0905E51992A8010E5B044` |
| `compound-trip\evaluation-spec.json` | `8F637A01298F2CC91FECE69101B4733602046117670958870D8EDA5854D642FD` |
| `compound-account\evaluation-spec.json` | `981AA498F4DA8BB77E997281DBB7C43599798B52BD6286168B905C45413F4923` |

Report commit command: `git add -- AUDIT2.md; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; git commit -m 'Record matched oracle and compound audit results'`.

```powershell
git diff pre-oracle-refactor -- src/txagent/faults.py src/txagent/domain.py src/txagent/experiment.py src/txagent/runtime.py src/txagent/checker.py src/txagent/legacy_checker.py src/txagent/mcp_tools.py src/txagent/storage.py tests/test_runtime.py tests/test_expansion.py tests/test_ollama.py
```

Exit status: 0. The output is empty:

```text

```
