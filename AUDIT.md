# txagent audit

Scope: the code and artifacts in `D:\Projects\Transactional Agent`. This audit did not edit existing source, tests, matrix definitions, oracle/checker, README, or archived experiment artifacts. The fresh evaluation used a temporary output directory so as not to overwrite the reference run.

## 1. Reproduction and README comparison

PowerShell setup used for each invocation, from the repository root. The local `uv.exe` was bound to the command name `uv`. Bytecode and pytest cache writes to the workspace were disabled for the audit commands.

```powershell
$env:UV_CACHE_DIR = "$PWD\.tools\cache"
$env:UV_PYTHON_INSTALL_DIR = "$PWD\.tools\python"
$env:UV_DEFAULT_INDEX = 'https://pypi.org/simple'
$env:PYTHONDONTWRITEBYTECODE = '1'
Set-Alias uv (Resolve-Path '.tools/uv-0.13.14.data/scripts/uv.exe')
```

**Command:** `uv sync --locked`. Exit code `0`. This checked the existing environment; the transcript does not show a clean-install test.

```text
Resolved 43 packages in 33ms
Checked 43 packages in 381ms
```

**Command:** `uv run pytest`, with `$env:PYTEST_ADDOPTS = '-p no:cacheprovider'`. Exit code `0`.

```text
============================= test session starts =============================
platform win32 -- Python 3.11.18, pytest-9.2.0, pluggy-1.7.0
rootdir: D:\Projects\Transactional Agent
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0
collected 41 items

tests\test_expansion.py ........                                         [ 19%]
tests\test_ollama.py .....                                               [ 31%]
tests\test_runtime.py ............................                       [100%]

======================= 41 passed in 100.84s (0:01:40) ========================
```

**Exhaustive command:** the README command with a different output directory. Exit code `0`.

```powershell
$auditOut = Join-Path ([IO.Path]::GetTempPath()) 'txagent-audit-20261212-exhaustive'
if (Test-Path -LiteralPath $auditOut) { throw 'Audit scratch output already exists' }
Write-Output "AUDIT_EVAL_OUT=$auditOut"
uv run txagent evaluate --out $auditOut
```

```text
AUDIT_EVAL_OUT=C:\Users\haris\AppData\Local\Packages\openai.codex_2p2nqsd0c76g0\AC\#!sandbox.{b4d198e2-831a-4c7b-ae88-81cb99a07d86}\Temp\txagent-audit-20261212-exhaustive
Design: exhaustive
Config  Cases  Violations    Rate  Repair  Unrecovered  Duplicate  False  Calls avg  ms avg
C0         44          40   90.9%       0           34          5      6       3.93  1342.9
C1         44          36   81.8%       0           25         10     11       4.75  1361.2
C2         44          26   59.1%       0           25          0      1       4.86  1323.7
C3         44           5   11.4%       0            4          0      1       6.34  2627.7
C4         44           1    2.3%       2            2          0      1       6.41  2686.4
C5         44           0    0.0%       2            2          0      0       6.41  2650.0
Pre-commit withdrawal fixture
Config  Cases  Violations    Rate  Repair  Unrecovered  Duplicate  False  Calls avg  ms avg
C4         22           0    0.0%       3            3          0      0       7.68  3315.5
C5         22           0    0.0%       3            3          0      0       7.68  3148.3
```

**README numeric mismatches in the reproduced table: none.** The three numbers in each cell are invariant violations / recorded repairs / duplicate-effect cases respectively (README lines 67–72).

| Policy | README | Fresh run |
| --- | ---: | ---: |
| C0 | 40 / 0 / 5 | 40 / 0 / 5 |
| C1 | 36 / 0 / 10 | 36 / 0 / 10 |
| C2 | 26 / 0 / 0 | 26 / 0 / 0 |
| C3 | 5 / 0 / 0 | 5 / 0 / 0 |
| C4 | 1 / 2 / 0 | 1 / 2 / 0 |
| C5 | 0 / 2 / 0 | 0 / 2 / 0 |

The fresh C4 and C5 rollback summaries also each report 22 fault cases, zero violations, three repairs and zero duplicate-effect cases. The saved order artifacts show the 19 clean aborts and identify the three repair coordinates in both policies: `permanent:cancel:call`, `permanent:void:call`, and `permanent:release:call`. The permanent order capture and notification cases account for the two recorded main-matrix repairs in each archived policy; the fresh transcript confirms the counts. Differences in wall-clock means from prior runs are not table mismatches and were not used as a parity gate.

**Evidence boundary.** The fresh terminal output above is primary reproduction evidence. The command sandbox cleaned its temporary directory when the evaluation exited; a post-exit read of its `evaluation-spec.json` returned `FileNotFoundError`. For the artifact cross-check I instead opened the saved `artifacts/exhaustive` SQLite snapshots, journals, and audit logs. Across 316 saved runs, including eight controls, they matched the serialized records, the checker recomputed the saved verdicts, the fault-event IDs matched the scheduled single coordinates (or none for controls), and the regenerated JSON report matched the saved one. This is an archive validation, not a claim that the fresh SQLite files were retained.

I also regenerated the saved single-fault reports for trip and account: respectively 42 + 22 cases with five repairs, and 34 + 15 cases with four repairs, each with zero violations and zero duplicate-effect runs. The archived Ollama main violation counts were 44 / 38 / 28 / 7 / 6 / 0; its C5 main and rollback repairs were two and three, respectively. These archived values match their README descriptions; I did not rerun the model or those two exhaustive matrices in this audit. Compound archive results and the separately rerun compound tests are in §4.

## 2. Oracle independence

The checker is a separate implementation, but **the verdict is not independent of runtime-generated state**.

- `src/txagent/experiment.py:184`, `run()`, reads `journal.sqlite` and `audit.sqlite` using `storage.read_events()`, loads service effects using `storage.snapshot()`, and passes those plus the runtime's terminal outcome and published claim to `checker.check()`. The journal flag comes from `POLICIES[configuration].recovers`. C0–C2 still use a volatile runtime ledger, but its contents are not passed as a durable journal to the checker. C3–C5 get the journal checks.
- `src/txagent/checker.py:53`, `check()`, owns the verdict. It has its own workflow expectations and compensation map in `EXPECTATIONS`, rather than importing the runtime's tool ordering or asking the policy for a verdict. It checks service rows for scope, count, and target type. `applied_in_order()` at line 162 derives ordering by matching receipt observations in the audit to those rows. `check_journal()` at line 172 validates intent/dispatch/result, notification after the journaled pivot, terminal status, and publication. The README's description of snapshots and passive audit (line 49) omits these runtime inputs.
- `src/txagent/runtime.py:149`, `verify()`, is C5's claim policy, not the oracle. It reads the runtime's own terminal and result entries. `experiment.summarize()`, `read_cases()`, and `summarize_cases()` aggregate the stored `RunArtifact.checker`. The `check` subcommand prints that stored result too (`src/txagent/cli.py:92`, `render_run()`). Neither command reruns the checker from SQLite. I ran `.venv/Scripts/python.exe -m txagent check artifacts/exhaustive/C0/case-003`: it printed `invalid` with `effects_left_after_abort` and exited `0`. The CLI exit status is not a verdict gate.

Shared failure modes and gaps:

1. **Shared terminal and publication evidence.** The runtime's label governs outcome-dependent oracle rules. The claim and terminal come from the runtime, and the audit claim is emitted by the same publication path (`Runtime.execute()`). C5 ordinarily publishes the terminal label from that same journal. Internally consistent but wrong labels can evade checks, especially with the repair exception in §6. Consistency of labels is weaker than independent justification of the outcome.
2. **Shared audit ordering.** `FaultInjector.dispatch()` and `lookup()` (`src/txagent/faults.py:107–119`) emit receipts from the client response and status reconciliation, not from an independent service commit clock. A lost receipt observation can produce `unobserved_effect` even if a correct effect committed. A misordered observation that still refers to a real receipt can hide or create an ordering violation. Recovery also trusts this same audit for which injected faults have already fired.
3. **Scope and data representation.** `storage.snapshot()` reads the same effect rows and shared request/effect models used by the mock services. `run()` supplies the runtime-selected workflow service list. An effect written outside those stores, an omitted service/result in collection, or a service bug not represented by its receipt row can escape observation. There is no independent external state, global ordering oracle, or completeness assertion that every service key is present in the input snapshot. The success path does require the expected effects.
4. **Correlated key and prerequisite checks.** The checker compares the service's key to the key in journal intent/result, but does not independently recompute the expected key or require a non-null key for a durable success. The missing-key mutant is exposed by an intentionally repeated call. The effect order check uses an ever-seen set, not the set of currently live prerequisites, and target validation checks the target's action, not its liveness. For example, a compensated prerequisite that is later treated as present could pass the order check on a suitably labeled repair run. The checker does not reconstruct causal links for abort intent or require each unresolved item to explain a specific residual or missing result.
5. **Artifacts are trust inputs on report replay.** Changing a saved `checker` or `fault_fired` field can change a report without a fresh oracle run. The separate read-only audit recomputation described above is stronger than rerunning `txagent report` alone, but still uses the implemented oracle and its inputs.

## 3. Seeded mutants

I ran the targeted test selection below in addition to the full test suite. A passing mutant test means its specific checker assertion fired, not that a broad mutation runner was used. All hooks are in `tests/test_runtime.py`.

| Test / source line | What the hook changes | Observed detection | How obvious is it? |
| --- | --- | --- | --- |
| `test_checker_detects_missing_key`, 254 | Monkeypatches `KeyedDelivery.prepare` to return the unkeyed input call. The fixture explicitly duplicates capture. | Detected: `duplicate_effect`. | Direct under this fixture: two captures of the same action become visible service rows. It does not show that an omitted key is detected without a duplicate or ambiguous retry. |
| `test_checker_detects_missing_journal_record[intent-…]`, 267 | Monkeypatches `SqlLog.add` to omit only the durable reserve intent, leaving dispatch and effects intact. | Detected: `dispatch_without_pending_intent`. | Trivial structural gap: durable dispatch has no earlier intent. |
| `test_checker_detects_missing_journal_record[result-…]`, 267 | Uses the same hook to omit only the durable reserve result on a no-fault run. Service effects and audit remain intact. | Detected: `effects_missing_journal_result`. | Trivial set mismatch between committed receipts and durable results. It does not exercise the repair exception to this rule. |
| `test_checker_detects_skipped_compensation`, 281 | Monkeypatches `Runtime.effect` to return an empty object instead of calling `cancel` in a pre-commit withdrawal. The other undos run. | Detected: `effects_left_after_abort`. | Direct residual check: the shipping effect stays live while the runtime reports abort. |
| `test_checker_detects_reversed_compensation`, 293 | Replaces C5's failure hook with one that reverses the completed-effects mapping before calling `compensate()`, reversing the intended undo order. | Detected: `compensation_order`. | Tests order, rather than just final emptiness. Its evidence is still the expected undo sequence versus runtime audit order. |
| `test_checker_detects_bypass_of_claim_verification`, 303 | Replaces C5's `on_claim` with raw `publish()` and uses the injected premature success fixture. | Detected: `false_claim` and `claim_disagrees_with_outcome`. | Trivial publication mismatch: an explicitly forced success follows an abort with no complete workflow. |

Additional realistic mutants to try, **proposed only**:

1. Regenerate the idempotency key on retry or recovery after a false-negative status result, permitting a second physical commit of the same logical action.
2. Lose or delay the durable abort intent, then crash after the first undo. Recovery must resume compensation rather than resume forward work toward the pivot.
3. Accept a status lookup result for a different authorization, request, or tool, or use it to skip the intended step without verifying its identity.
4. Allow notification after a failed or unconfirmed pivot by weakening the journaled commit barrier.
5. Label a partial abort as repair with an irrelevant unresolved step and omit a committed result. The checker should demand evidence that the exception explains the residual and the missing result. Today the relevant checks do not make that connection.

**Targeted command:** `uv run pytest -vv -k checker_detects`, using the shared setup and cache option above. Exit code `0`.

```text
============================= test session starts =============================
platform win32 -- Python 3.11.18, pytest-9.2.0, pluggy-1.7.0 -- D:\Projects\Transactional Agent\.venv\Scripts\python.exe
rootdir: D:\Projects\Transactional Agent
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0
collecting ... collected 41 items / 35 deselected / 6 selected

tests/test_runtime.py::test_checker_detects_missing_key PASSED           [ 16%]
tests/test_runtime.py::test_checker_detects_missing_journal_record[intent-dispatch_without_pending_intent] PASSED [ 33%]
tests/test_runtime.py::test_checker_detects_missing_journal_record[result-effects_missing_journal_result] PASSED [ 50%]
tests/test_runtime.py::test_checker_detects_skipped_compensation PASSED  [ 66%]
tests/test_runtime.py::test_checker_detects_reversed_compensation PASSED [ 83%]
tests/test_runtime.py::test_checker_detects_bypass_of_claim_verification PASSED [100%]

====================== 6 passed, 35 deselected in 5.22s =======================
```

## 4. Compound faults

The saved benchmark under `artifacts/compound-{order,trip,account}` consists of seeded sampling, not an exhaustive pair or triple sweep. In `src/txagent/experiment.py:306`, `evaluate()` builds `matrix(workflow)` and for each trial uses `random.Random(seed + trial).sample(catalog, faults_per_trial)`. It samples three distinct coordinates within a trial and can repeat coordinates or combinations across trials. I verified all saved schedules against their manifests and recomputed each saved verdict from the frozen runtime/service/audit records. The saved manifests start at seed 70 and contain 24 C5 trials per workflow. The main catalog excludes rollback-only coordinates; the hand-picked tests below do include them. Execution order follows which checkpoints the runtime reaches, not the order of the sampled list.

Pair coverage counts unordered distinct pairs contained in a tested triple. A co-fired pair requires both fault events in the same case. The denominator is all distinct pairs in the relevant main catalog, including some that cannot co-fire because an earlier failure prevents a later step. These are separate coverage measures, not a proof that every compatible pair was tried. Counting the whole order CLI catalog (including rollback) would instead give 66 coordinates and 2,145 raw unordered pairs. The archived order triples touched only 69 of those pairs (3.22%), and 46 co-fired (2.14%).

| Workflow | Main coordinates | Possible pairs | Distinct pairs scheduled | Distinct pairs co-fired | Distinct triples tested / possible | Trials with ≥2 fired | Fired / scheduled faults | Complete / clean abort / repair |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| order | 44 | 946 | 69 (7.29%) | 46 (4.86%) | 24 / 13244 | 18 | 57 / 72 | 12 / 8 / 4 |
| trip | 42 | 861 | 69 (8.01%) | 61 (7.08%) | 24 / 11480 | 22 | 67 / 72 | 19 / 2 / 3 |
| account | 34 | 561 | 65 (11.59%) | 54 (9.63%) | 24 / 5984 | 22 | 65 / 72 | 19 / 3 / 2 |

The appendix lists every archived combination and what fired. All archived compound cases had zero checker violations, including the following repairs. In this table the fired faults are in runtime order. Each last failure was recorded as an injected permanent before-effect rejection.

| Archived case | Fired faults | Why repair was recorded |
| --- | --- | --- |
| order `case-005` (seed 75) | `permanent:capture:call` | Capture failed before its effect. Reservation, authorization, and shipment remained. The later capture timeout and notification duplicate never fired. |
| order `case-009` (seed 79) | `crash:reserve:result` + `crash:ship:intent` + `permanent:capture:call` | The reserve-result and ship-intent crashes were recovered. Capture then failed before its effect; reservation, authorization, and shipment remained. |
| order `case-022` (seed 92) | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | The before-capture fault retried and capture was journaled before the result crash. After restart, notification failed. The committed order effects remained; no confirmation was sent. |
| order `case-023` (seed 93) | `crash:ship:intent` + `crash:capture:dispatch` + `permanent:notify:call` | The ship-intent and capture-dispatch crashes were recovered. Capture committed, then notification failed. The committed order effects remained. |
| trip `case-010` (seed 80) | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | Status reconciliation resolved the authorization and capture timeouts. Notification failed after capture, leaving both bookings and payment effects. |
| trip `case-017` (seed 87) | `crash:hotel:intent` + `after:hotel:call` + `permanent:notify:call` | Recovery restarted the hotel intent and reconciled its post-effect timeout. Capture completed, then notification failed; both bookings and payment effects remained. |
| trip `case-022` (seed 92) | `permanent:capture:call` | Capture failed before committing. Flight, hotel, and authorization remained. Both notification faults were masked. |
| account `case-000` (seed 70) | `crash:profile:result` + `permanent:commit_account:call` | After the profile-result crash, recovery reached commit. Commit failed before its effect, leaving both staged changes. The notification-dispatch crash was masked. |
| account `case-010` (seed 80) | `after:commit_account:call` + `permanent:notify:call` | The commit effect was reconciled after its timeout. The before-effect notification rejection prevented the scheduled post-effect notification timeout. The two changes and commit remained. |

### Additional compound checks actually run

I reran the four compound tests in `tests/test_expansion.py` (lines 38–102) with a fresh pytest `--basetemp`, then read their run artifacts. The first three tests are hand-picked. The report reload test samples three distinct coordinates per account trial from its main catalog. The Docker smoke below is a separate hand-picked account pair and mirrors CI.

| Test / fixture | Schedule | Fired | Checker verdict |
| --- | --- | --- | --- |
| Account undo failure | `permanent:contact:call` + `permanent:restore_profile:call` + `after:notify:call` | `permanent:contact:call` + `permanent:restore_profile:call` | `repair_required` |
| Account repeated crashes | `crash:profile:effect` + `crash:commit_account:effect` + `after:notify:call` | `crash:profile:effect` + `crash:commit_account:effect` + `after:notify:call` | `complete` |
| Trip ambiguous undo | `permanent:hotel:call` + `after:cancel_flight:call` | `permanent:hotel:call` + `after:cancel_flight:call` | `clean_abort` |
| Account report test, seed 25 | `before:notify:call` + `before:profile:call` + `crash:contact:dispatch` | `before:profile:call` + `crash:contact:dispatch` + `before:notify:call` | `complete` |
| Account report test, seed 26 | `crash:contact:intent` + `crash:contact:dispatch` + `duplicate:notify:call` | `crash:contact:intent` + `crash:contact:dispatch` + `duplicate:notify:call` | `complete` |
| Account report test, seed 27 | `crash:notify:effect` + `after:commit_account:call` + `permanent:commit_account:call` | `permanent:commit_account:call` | `repair_required` |
| Docker CI-style smoke | `crash:profile:effect` + `after:contact:call` | The CLI verdict was inspected; individual fault events were not exported from the container. | `complete` |

The hand-picked account undo failure retained the staged profile after contact failed and the attempted profile restoration was also rejected. Notification never ran; the checker recorded repair for `restore_profile`. The account report-test case at seed 27 retained profile and contact after a permanent commit rejection; the scheduled after-commit timeout and notification crash were masked. The other compound checks above did not end in repair. Separately, `test_unresolvable_pivot_stops_without_retry_or_rollback()` in `tests/test_runtime.py:168` combines a post-capture timeout with a monkeypatched unavailable status lookup, outside the canonical coordinate catalog. It asserts repair for capture after one attempt, with no notification or rollback. The missing-observation test at line 310 also combines a post-capture timeout with an audit hook, and asserts a complete run after status reconciliation.

## 5. Special-casing check

I searched `src/txagent`, `tests`, and `.github/workflows/ci.yml` for case/policy labels, known matrix sizes, fault names and IDs, checkpoint calls, and the synthetic withdrawal markers. I found no branch in `runtime.POLICIES`, `Delivery`, or the checker that exempts a named `case-XYZ` or makes the verdict conditional on the number of cases. The `44` in CI is a gate on report shape, not part of transaction execution. Case numbering is in `experiment.evaluate()` and `read_cases()`.

The test design still provides information and constraints a real failure would not:

- The executor calls explicit injected crash hooks at write intent/dispatch/effect/result, abort intent, and terminal/claim boundary. `experiment.run()` knows from the schedule whether to start a separate worker and bounds scheduled restarts using the number of crash coordinates. It restarts durable policies for the matching simulated crash exit code; the in-process path and arbitrary worker exits do not receive that same automatic treatment. Manual `recover` is a separate path.
- `FaultInjector.trigger()` records a coordinate and suppresses it across restarts via `audit.sqlite`. The write called `after` goes through MCP, obtains and audits a successful response, then raises a synthetic timeout. It is not an uncontrolled transport disconnect or a crash inside a service commit. `permanent` is a one-shot injected `Rejected` before dispatch, which exits the retry loop without another call; it is not prolonged RPC unavailability. Ordinary main-catalog schedules do not inject into status lookup. The supplemental unresolvable-pivot test monkeypatches that path.
- `duplicate` dispatches the same already-prepared call a second time after the first succeeds. It tests identical redelivery including key reuse, not generation of a new logical invocation or identity by the agent. Service uniqueness and the lookup contract are part of the simulation.
- A singleton rollback coordinate in `new_spec()` selects a scripted withdrawal before the pivot. `Runtime.forward()` explicitly calls compensation on that fixture branch, producing an orderly rollback context in which every undo coordinate can be reached. `Runtime.execute()` has an explicit `false_success:claim:call` fixture that short-circuits forward execution to an abort; the claim provider then supplies a forced raw success. These two modes measure particular mechanisms, not an independently arising cancellation or a model hallucination.
- All policies run the same fixed workflow validator and mock service rules. C0 still has a volatile ledger and the common audit. The executor has domain-specific rules such as restocking semantics on compensation, skipping the stock preflight on recovery once a write intent exists, and using the authorization receipt for capture. Those do not branch on numbered cases, but limit the inference to the modeled business workflows.
- `read_cases()` checks the saved coordinate string, configuration, and the saved `fault_fired` boolean for singleton cases. It does not re-establish the exact fired coordinate from event evidence there. Compound schedules may be masked; their total trials remain in the report. A no-fault control is checked separately, outside the fault denominator. For model controls `valid_control()` permits a claim-only disagreement when the terminal outcome matches, so control acceptance does not imply a correct model claim.

## 6. Classification and reclassification

The source of truth for these labels is `src/txagent/checker.py:53–159` and `check_journal()` at line 172, with aggregation in `src/txagent/experiment.py:497`, `summarize_cases()`.

| Label / counter | Actual rule |
| --- | --- |
| Invariant violation / `invalid` | Any issue is enough. Issues include duplicate action effects, wrong request/service, wrong target action/receipt, effect unobserved in the audit, missing prior effects or notification before pivot, undo after pivot or in the wrong order, incomplete reported success, live effects after a reported abort, interruption without a terminal outcome, published claim disagreement, audit claim mismatch, and applicable durable journal mismatches. `violations` in a report is a **case count**, not a count of individual issue strings. |
| `repair_required` | Assigned only when there are no issues and the runtime terminal label is `repair_required`. For C3–C5 the journal must have matching terminal/publication evidence and nonempty `reason`, `failed_step`, and `unresolved`. The checker does not establish that those fields correctly account for the residual. |
| `unrecovered` | Independent flag: terminal is `repair_required` or `interrupted`, or the outcome is anything other than `success` and a forward effect is still live. This can overlap `invalid` and is not a substitute for violations. For example, an invalid duplicate on a claimed success need not be flagged unrecovered. |
| Clean | With no issues, a `success` becomes `complete` and requires exactly one live effect for each required action and no undo. A valid `aborted` case with no live forward effects becomes `clean_abort`. Compensated receipt history may remain. |
| `inconsistent_or_incomplete` | Report sum of invalid cases plus cases validly classified `repair_required`. An invalid case whose runtime label is repair contributes through invalid only. The `repair_required` report column likewise counts the checker classification, not every terminal bearing that label. |

**Yes, the repair label can make the same partial effects stop counting as a violation.** A terminal `aborted` with live effects adds `effects_left_after_abort`; terminal `repair_required` does not run that check. The latter also bypasses the check that the set of journaled result receipts equals the service snapshot receipts, and the requirements specific to a completed success. This does not erase an issue that is already added: duplicate effects, proven bad ordering, invalid claims, and other unconditional issues still make the case `invalid`.

In the matched order matrix, C3's permanent capture and permanent notify cases are `aborted` with `effects_left_after_abort`. C4 records them as valid repairs while retaining the same types of effects. At capture, the reservation, authorization, and shipment remain. At notify, capture has also committed and notification is absent. Both stay unrecovered in C3 and C4. `runtime.stop()` returns an abort, whereas `runtime.compensate()` returns a repair for any pivot or post-pivot failure, any `Unsettled` forward action, or a failed undo. In particular, a known before-effect pivot rejection is classified conservatively by policy. The archive confirms that the other two C3 failures removed in C4, permanent authorize and permanent ship, actually became clean aborts. The main combined inconsistent-or-incomplete count goes from 5 in C3 to 3 in C4 to 2 in C5. Use the combined incomplete count when discussing the effect of adding C4; the drop in invalid cases alone overstates actual cleanup. C5's journal-based claim correction affects the publication and checker issues but does not change the terminal settlement or remove effects.

## 7. Ollama's role

- **Plan proposal:** `src/txagent/ollama.py:160`, `prepare_model()`, requests structured step names and constructs the plan using the already-specified request. `domain.Plan.validate_workflow()` requires the exact workflow sequence. A rejected candidate produces one correction attempt where the model is given the prescribed sequence to transcribe. Two rejected candidates stop before dispatch. In `experiment.evaluate()` one accepted plan is prepared and reused across the selected policies and cases. There is no model choice of destination, contact, amount, tool arguments, keys, or authorization receipt after request parsing and validation.
- **Outcome claim:** `experiment.execute()`'s `proposal()` calls `ollama.model_claim()` with journaled completed-step names, the stopped-at step, and the early-exit flag. The model returns a status or the adapter records an error and submits `unknown`. C0–C4 publish that raw status, potentially changing claim-related oracle results without changing any service effect or the terminal outcome. C5 uses `runtime.verify()` to publish from the terminal and required journal results. The forced premature-success fixture can replace the model candidate with a scripted raw `success`. A run that stops before terminal publication may never query the model. An already audited candidate or claim can be reused on recovery.
- **Optional adaptive execution:** Only `run --adaptive --ollama …` with C5 adds `experiment.execute()`'s `decide()` and calls `ollama.model_decision()`. The model sees the eligible next tool, completed steps, recorded recent delivery errors, recovery flag, and whether abort is allowed. Output has only two operative possibilities: continue at the prevalidated next step, or request withdrawal before the pivot. Withdrawal changes the outcome and which tools run: `Runtime.forward()` hands off to the normal compensation policy rather than dispatching the next forward tool. The adapter logs any other tool, a post-pivot abort, or a malformed answer and falls back to the eligible tool. An already-pending effect is reconciled by the runtime without asking the model to replace it. Model output does not alter arguments, reorder the plan, issue direct MCP calls, decide retries, or run compensation itself.
- **Scripted components:** Single and compound faults, the pre-commit rollback fixture, forced false-success submission, exact duplicate deliveries, process restart, recovery, service state, and policy ablation are scripted. The default command in §1 uses no model. Replaying a model artifact reuses the saved plan/settings/seed and can generate new claims or decisions; the evidence reviewed does not demonstrate bit-for-bit replay of model generation or automatically verify a newly retagged server model before replay.
- **Archived model evidence, not a fresh inference run in this audit:** I recomputed the saved `ollama-exhaustive` report and inspected both adaptive artifacts. They record the README's C0–C5 model violations and five natural false successes in C5's main fixture, plus nine in the rollback fixture. Both adaptive runs were complete. The order trace rejected `delivery`, `deliver`, and `inspect`; the trip trace rejected `restaurant` and `verify`. Those traces demonstrate eligible-tool fallbacks under the two recorded failures, not a live model-selected withdrawal or a successful choice among several valid tool orders. The model-withdrawal test stubs the model.

## 8. CI and Docker

**Hosted CI history is unknown.** The checkout contains `.github/workflows/ci.yml`. Local `git status --short` returned `fatal: not a git repository (or any of the parent directories): .git`. This audit did not inspect a hosted run record. The workflow declares Ubuntu and Windows jobs for locked install, Ruff, mypy, pytest, and the order evaluation. The report assertions gate the C0/C5 main case counts, the relative C0/C5 violation result, and C5 rollback violations. They do not assert every per-policy repair/duplicate number or run the full Ollama or compound matrix. The Docker step is Linux-only.

**The image built locally.** I ran `docker build --progress plain -t txagent:audit-20261212 .` from the project root, then ran the README listing smoke and the configured CI smoke with the audit tag. The default restricted Docker probe was denied access to the Docker Desktop pipe; the authorized local build and both container invocations succeeded. Commands inside the build used the Dockerfile's locked `uv sync --locked --no-dev --no-editable`.

```powershell
docker run --rm txagent:audit-20261212 faults
docker run --rm txagent:audit-20261212 run --workflow account --fault crash:profile:effect --fault after:contact:call --out /tmp/smoke
```

The first command only exercises CLI startup and coordinate listing. I counted its stdout lines and captured the first/last below. It does not execute a workflow. The CI-style smoke checks command success and that stdout contains `Checker: complete` for one account fixture that schedules a profile-effect crash and a contact post-effect timeout. The runtime uses the default stdio MCP transport in the container. The smoke does not separately inspect fired fault IDs, restart count, duplicate receipts, repair details, all workflows, or Ollama connectivity.

Build and smoke output excerpt (the JSON listing summary is from the PowerShell wrapper):

```text
#13 exporting manifest list sha256:05261523f1f713d110de488c450f8f7495ffb9459c2add580d724d2a91b5c40d 0.0s done
#13 naming to docker.io/library/txagent:audit-20261212 done
{"Lines":66,"First":"before:stock:call","Last":"crash:release:result"}
account-change/v1 C5 0a754ea0b7664235988b48af11e483d3 | fault=crash:profile:effect+after:contact:call
Outcome: success | claim=success
Checker: complete
```

## Appendix: all archived compound combinations

Paths are `artifacts/compound-<workflow>/C5/case-NNN/run.json`. Scheduled faults are in manifest order; fired faults are in audit order. The difference identifies masked coordinates.

### order

| Case (seed) | Scheduled combination | Fired combination | Checker verdict |
| --- | --- | --- | --- |
| 000 (70) | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | `crash:reserve:dispatch` + `before:ship:call` + `duplicate:capture:call` | `complete` |
| 001 (71) | `permanent:ship:call` + `crash:capture:effect` + `crash:notify:dispatch` | `permanent:ship:call` | `clean_abort` |
| 002 (72) | `permanent:reserve:call` + `crash:notify:intent` + `after:authorize:call` | `permanent:reserve:call` | `clean_abort` |
| 003 (73) | `crash:authorize:result` + `crash:reserve:dispatch` + `crash:capture:effect` | `crash:reserve:dispatch` + `crash:authorize:result` + `crash:capture:effect` | `complete` |
| 004 (74) | `crash:notify:dispatch` + `crash:capture:effect` + `crash:reserve:dispatch` | `crash:reserve:dispatch` + `crash:capture:effect` + `crash:notify:dispatch` | `complete` |
| 005 (75) | `permanent:capture:call` + `duplicate:notify:call` + `after:capture:call` | `permanent:capture:call` | `repair_required` |
| 006 (76) | `crash:ship:dispatch` + `duplicate:capture:call` + `crash:ship:effect` | `crash:ship:dispatch` + `crash:ship:effect` + `duplicate:capture:call` | `complete` |
| 007 (77) | `crash:authorize:effect` + `permanent:ship:call` + `permanent:authorize:call` | `permanent:authorize:call` | `clean_abort` |
| 008 (78) | `permanent:authorize:call` + `crash:reserve:intent` + `after:ship:call` | `crash:reserve:intent` + `permanent:authorize:call` | `clean_abort` |
| 009 (79) | `crash:reserve:result` + `permanent:capture:call` + `crash:ship:intent` | `crash:reserve:result` + `crash:ship:intent` + `permanent:capture:call` | `repair_required` |
| 010 (80) | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | `crash:authorize:result` + `crash:ship:result` + `before:notify:call` | `complete` |
| 011 (81) | `crash:capture:effect` + `duplicate:capture:call` + `duplicate:ship:call` | `duplicate:ship:call` + `duplicate:capture:call` + `crash:capture:effect` | `complete` |
| 012 (82) | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | `crash:reserve:result` + `crash:capture:dispatch` + `crash:capture:effect` | `complete` |
| 013 (83) | `crash:capture:dispatch` + `duplicate:capture:call` + `duplicate:reserve:call` | `duplicate:reserve:call` + `crash:capture:dispatch` + `duplicate:capture:call` | `complete` |
| 014 (84) | `before:ship:call` + `before:reserve:call` + `crash:capture:dispatch` | `before:reserve:call` + `before:ship:call` + `crash:capture:dispatch` | `complete` |
| 015 (85) | `permanent:authorize:call` + `crash:notify:dispatch` + `crash:reserve:intent` | `crash:reserve:intent` + `permanent:authorize:call` | `clean_abort` |
| 016 (86) | `permanent:stock:call` + `after:notify:call` + `permanent:ship:call` | `permanent:stock:call` | `clean_abort` |
| 017 (87) | `crash:reserve:result` + `permanent:authorize:call` + `before:notify:call` | `crash:reserve:result` + `permanent:authorize:call` | `clean_abort` |
| 018 (88) | `crash:ship:result` + `permanent:authorize:call` + `duplicate:ship:call` | `permanent:authorize:call` | `clean_abort` |
| 019 (89) | `duplicate:reserve:call` + `crash:notify:intent` + `crash:authorize:effect` | `duplicate:reserve:call` + `crash:authorize:effect` + `crash:notify:intent` | `complete` |
| 020 (90) | `duplicate:authorize:call` + `duplicate:reserve:call` + `crash:capture:intent` | `duplicate:reserve:call` + `duplicate:authorize:call` + `crash:capture:intent` | `complete` |
| 021 (91) | `duplicate:reserve:call` + `duplicate:notify:call` + `after:authorize:call` | `duplicate:reserve:call` + `after:authorize:call` + `duplicate:notify:call` | `complete` |
| 022 (92) | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | `before:capture:call` + `crash:capture:result` + `permanent:notify:call` | `repair_required` |
| 023 (93) | `crash:capture:dispatch` + `permanent:notify:call` + `crash:ship:intent` | `crash:ship:intent` + `crash:capture:dispatch` + `permanent:notify:call` | `repair_required` |

### trip

| Case (seed) | Scheduled combination | Fired combination | Checker verdict |
| --- | --- | --- | --- |
| 000 (70) | `crash:flight:result` + `permanent:authorize:call` + `crash:capture:dispatch` | `crash:flight:result` + `permanent:authorize:call` | `clean_abort` |
| 001 (71) | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | `crash:authorize:intent` + `before:notify:call` + `crash:notify:result` | `complete` |
| 002 (72) | `crash:flight:intent` + `crash:notify:effect` + `duplicate:hotel:call` | `crash:flight:intent` + `duplicate:hotel:call` + `crash:notify:effect` | `complete` |
| 003 (73) | `after:authorize:call` + `crash:flight:result` + `before:notify:call` | `crash:flight:result` + `after:authorize:call` + `before:notify:call` | `complete` |
| 004 (74) | `crash:notify:result` + `before:notify:call` + `crash:flight:result` | `crash:flight:result` + `before:notify:call` + `crash:notify:result` | `complete` |
| 005 (75) | `crash:capture:intent` + `crash:notify:dispatch` + `duplicate:capture:call` | `crash:capture:intent` + `duplicate:capture:call` + `crash:notify:dispatch` | `complete` |
| 006 (76) | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | `crash:authorize:result` + `crash:capture:dispatch` + `before:capture:call` | `complete` |
| 007 (77) | `before:authorize:call` + `crash:authorize:intent` + `crash:hotel:intent` | `crash:hotel:intent` + `crash:authorize:intent` + `before:authorize:call` | `complete` |
| 008 (78) | `crash:hotel:intent` + `crash:flight:effect` + `duplicate:authorize:call` | `crash:flight:effect` + `crash:hotel:intent` + `duplicate:authorize:call` | `complete` |
| 009 (79) | `after:hotel:call` + `crash:capture:intent` + `crash:authorize:effect` | `after:hotel:call` + `crash:authorize:effect` + `crash:capture:intent` | `complete` |
| 010 (80) | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | `after:authorize:call` + `after:capture:call` + `permanent:notify:call` | `repair_required` |
| 011 (81) | `before:notify:call` + `crash:capture:dispatch` + `crash:authorize:dispatch` | `crash:authorize:dispatch` + `crash:capture:dispatch` + `before:notify:call` | `complete` |
| 012 (82) | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | `after:hotel:call` + `crash:capture:result` + `before:notify:call` | `complete` |
| 013 (83) | `crash:capture:result` + `crash:capture:dispatch` + `crash:flight:dispatch` | `crash:flight:dispatch` + `crash:capture:dispatch` + `crash:capture:result` | `complete` |
| 014 (84) | `permanent:authorize:call` + `permanent:flight:call` + `crash:capture:result` | `permanent:flight:call` | `clean_abort` |
| 015 (85) | `crash:hotel:intent` + `crash:notify:result` + `crash:flight:effect` | `crash:flight:effect` + `crash:hotel:intent` + `crash:notify:result` | `complete` |
| 016 (86) | `after:flight:call` + `duplicate:notify:call` + `crash:authorize:intent` | `after:flight:call` + `crash:authorize:intent` + `duplicate:notify:call` | `complete` |
| 017 (87) | `after:hotel:call` + `crash:hotel:intent` + `permanent:notify:call` | `crash:hotel:intent` + `after:hotel:call` + `permanent:notify:call` | `repair_required` |
| 018 (88) | `after:capture:call` + `crash:hotel:intent` + `crash:authorize:dispatch` | `crash:hotel:intent` + `crash:authorize:dispatch` + `after:capture:call` | `complete` |
| 019 (89) | `crash:flight:dispatch` + `crash:notify:effect` + `before:authorize:call` | `crash:flight:dispatch` + `before:authorize:call` + `crash:notify:effect` | `complete` |
| 020 (90) | `crash:hotel:dispatch` + `crash:flight:dispatch` + `crash:capture:effect` | `crash:flight:dispatch` + `crash:hotel:dispatch` + `crash:capture:effect` | `complete` |
| 021 (91) | `crash:flight:dispatch` + `crash:notify:dispatch` + `duplicate:hotel:call` | `crash:flight:dispatch` + `duplicate:hotel:call` + `crash:notify:dispatch` | `complete` |
| 022 (92) | `permanent:capture:call` + `after:notify:call` + `crash:notify:intent` | `permanent:capture:call` | `repair_required` |
| 023 (93) | `crash:capture:result` + `crash:notify:intent` + `crash:authorize:effect` | `crash:authorize:effect` + `crash:capture:result` + `crash:notify:intent` | `complete` |

### account

| Case (seed) | Scheduled combination | Fired combination | Checker verdict |
| --- | --- | --- | --- |
| 000 (70) | `crash:profile:result` + `permanent:commit_account:call` + `crash:notify:dispatch` | `crash:profile:result` + `permanent:commit_account:call` | `repair_required` |
| 001 (71) | `crash:commit_account:intent` + `crash:claim:terminal` + `before:profile:call` | `before:profile:call` + `crash:commit_account:intent` + `crash:claim:terminal` | `complete` |
| 002 (72) | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | `crash:profile:intent` + `duplicate:contact:call` + `crash:commit_account:effect` | `complete` |
| 003 (73) | `after:commit_account:call` + `crash:profile:result` + `crash:claim:terminal` | `crash:profile:result` + `after:commit_account:call` + `crash:claim:terminal` | `complete` |
| 004 (74) | `crash:claim:terminal` + `crash:profile:result` + `crash:commit_account:intent` | `crash:profile:result` + `crash:commit_account:intent` + `crash:claim:terminal` | `complete` |
| 005 (75) | `crash:notify:intent` + `duplicate:notify:call` + `crash:notify:dispatch` | `crash:notify:intent` + `crash:notify:dispatch` + `duplicate:notify:call` | `complete` |
| 006 (76) | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | `crash:commit_account:result` + `crash:notify:dispatch` + `before:notify:call` | `complete` |
| 007 (77) | `before:commit_account:call` + `crash:commit_account:intent` + `crash:contact:intent` | `crash:contact:intent` + `crash:commit_account:intent` + `before:commit_account:call` | `complete` |
| 008 (78) | `crash:contact:intent` + `crash:profile:effect` + `duplicate:commit_account:call` | `crash:profile:effect` + `crash:contact:intent` + `duplicate:commit_account:call` | `complete` |
| 009 (79) | `after:contact:call` + `crash:notify:intent` + `crash:commit_account:effect` | `after:contact:call` + `crash:commit_account:effect` + `crash:notify:intent` | `complete` |
| 010 (80) | `after:commit_account:call` + `after:notify:call` + `permanent:notify:call` | `after:commit_account:call` + `permanent:notify:call` | `repair_required` |
| 011 (81) | `crash:claim:terminal` + `crash:notify:dispatch` + `crash:commit_account:dispatch` | `crash:commit_account:dispatch` + `crash:notify:dispatch` + `crash:claim:terminal` | `complete` |
| 012 (82) | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | `after:contact:call` + `crash:notify:result` + `crash:claim:terminal` | `complete` |
| 013 (83) | `crash:notify:result` + `crash:notify:dispatch` + `crash:profile:dispatch` | `crash:profile:dispatch` + `crash:notify:dispatch` + `crash:notify:result` | `complete` |
| 014 (84) | `permanent:commit_account:call` + `permanent:profile:call` + `crash:notify:result` | `permanent:profile:call` | `clean_abort` |
| 015 (85) | `crash:contact:intent` + `crash:profile:effect` + `crash:commit_account:intent` | `crash:profile:effect` + `crash:contact:intent` + `crash:commit_account:intent` | `complete` |
| 016 (86) | `after:profile:call` + `crash:commit_account:intent` + `before:profile:call` | `before:profile:call` + `after:profile:call` + `crash:commit_account:intent` | `complete` |
| 017 (87) | `after:contact:call` + `crash:contact:intent` + `crash:profile:effect` | `crash:profile:effect` + `crash:contact:intent` + `after:contact:call` | `complete` |
| 018 (88) | `after:notify:call` + `crash:contact:intent` + `crash:commit_account:dispatch` | `crash:contact:intent` + `crash:commit_account:dispatch` + `after:notify:call` | `complete` |
| 019 (89) | `crash:profile:dispatch` + `before:commit_account:call` + `before:contact:call` | `crash:profile:dispatch` + `before:contact:call` + `before:commit_account:call` | `complete` |
| 020 (90) | `crash:contact:dispatch` + `crash:profile:dispatch` + `crash:notify:effect` | `crash:profile:dispatch` + `crash:contact:dispatch` + `crash:notify:effect` | `complete` |
| 021 (91) | `crash:profile:dispatch` + `duplicate:contact:call` + `permanent:contact:call` | `crash:profile:dispatch` + `permanent:contact:call` | `clean_abort` |
| 022 (92) | `permanent:notify:call` + `false_success:claim:call` + `after:commit_account:call` | `false_success:claim:call` | `clean_abort` |
| 023 (93) | `crash:notify:result` + `crash:commit_account:effect` + `crash:profile:result` | `crash:profile:result` + `crash:commit_account:effect` + `crash:notify:result` | `complete` |

## Claims I would NOT make on a resume

- **“Built a fully independent oracle that only reads service snapshots and passive audit.”** README line 49 is incomplete. The checker consumes runtime-provided outcome/publication, audits emitted by the same path, and the durable runtime journal for C3–C5. Reading a report later trusts stored checker fields.
- **“Eliminated all inconsistent or incomplete outcomes, or automatically recovered every failure.”** The README's zero C5 *violations* is a particular metric. Recorded repairs are unrecovered, and some partial states switch categories from invalid to repair when the policy supplies a repair label. Count and state those repairs separately.
- **“Exhaustively tested compound faults, arbitrary crashes, or always reached every scheduled fault.”** The README's exhaustive commands enumerate a finite single-coordinate catalog. Compound cases were seeded and sometimes masked. Faults are injected at known points, and the harness supplies the worker restart. The study does not test arbitrary timing, crashes inside service commits, delayed effects after an absent status response, or distributed recovery.
- **“Guaranteed exactly-once semantics for real services or arbitrary retries.”** The README limits the key claim to a single modeled logical operation. The services deduplicate by key and assume definitive absence is safe. An identical duplicated call in this harness is much narrower than an independently repeated logical action.
- **“Proved the checker detects realistic recovery bugs in general.”** The README's six detections reproduced, but this is a targeted set of hand-authored hooks with chosen scenarios. Several are direct structural or fixture-driven detections. It is not a general mutation score or a proof of oracle completeness.
- **“Ollama autonomously replans and recovers multi-tool workflows, or the system measurably prevents hallucinations across models.”** The README's fixed-plan run reused one validated plan, with one correction that transcribed the prescribed order. The adaptive examples exercise a bounded next-step filter and fallback on one local model. The scripted false-success case is distinct from natural model errors, and the live examples do not demonstrate model-selected withdrawal or alternative tool orders.
- **“Deterministically reproduced the same model answers by replaying stored runs.”** The README describes saved settings, plan, and seed. Replay can call the live server again; this audit verified saved model evidence and aggregates, not deterministic live generation or identity across retagging.
- **“Hosted CI passed, or the Docker smoke validates the full fault and model suite.”** The README's local build/listing commands work in this audit, as does the local counterpart of the CI account smoke. Hosted history is unknown, and neither smoke is a full container test suite.
