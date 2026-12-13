# Transactional Agent Runtime v0.2.0

This research follow-up adds generated stateful fault schedules and a matched Ollama study of bounded adaptive execution. The v0.1.0 release and its reported results are unchanged.

## Stateful fault tests

The Hypothesis state machine accumulates a schedule of up to four distinct fault coordinates, executes a C5 transaction, and can reset for another transaction. Its inputs include forward and rollback coordinates for order fulfilment, trip booking, and account changes. Each workflow runs with a deterministic Hypothesis configuration of 12 examples and seven state-machine steps. The tests check service invariants, agreement between the published outcome and service evidence, and that only scheduled faults fired, each at most once per run.

```powershell
uv sync --locked
uv run --locked pytest tests/test_stateful_faults.py -q
```

All three workflow parameters run the same property in `tests/test_stateful_faults.py`. A service verdict must exist and show no invariant violations (`assert verdict is not None` and `assert not verdict.violations`). A published success requires `assert verdict.classification == "complete"`. An abort requires `assert verdict.classification in {"no_effects", "clean_rollback"}`. All three accept `repair_required` if the verdict is violation-free and classified as `"partial"` or `"no_effects"`. The remaining assertions require fired IDs to be unique and a subset of the schedule.

The same settings apply to order, trip, and account: `max_examples=12`, `stateful_step_count=7`, `deadline=None`, `derandomize=True`, and no explicit Hypothesis seed. The CI workflow invokes the full pytest suite with no Hypothesis overrides, so it uses those settings. Hypothesis `6.173.2` is in `uv.lock` and installed successfully in a fresh temporary clone using `uv sync --locked`.

Local verification passed all three state-machine tests and all 51 pre-existing tests in separate invocations. Ruff and mypy passed, and both v0.1.0 README tables still matched their saved ledger exactly.

A subsequent full local `pytest -q --hypothesis-show-statistics --durations=0` run passed all 54 tests. The stateful calls took 66.52 s (order), 58.74 s (trip), and 51.66 s (account), as reported by pytest.

### Mutant check

A temporary pytest plugin applied the existing `test_checker_detects_missing_key` monkeypatch from `tests/test_runtime.py`: `KeyedDelivery.prepare` returned the input call without assigning a key. The three unchanged stateful tests all failed at `assert not verdict.violations`. Each shrunk example executed a clean transaction, reset the state machine, and then executed a transaction with one fault coordinate.

| Workflow | Shrunk fault coordinate | Checker violations |
| --- | --- | --- |
| Order | `after:cancel:call` (rollback fixture) | `duplicate_effect`, `bad_effect_target`, `compensation_order` |
| Trip | `after:flight:call` | `duplicate_effect` |
| Account | `after:profile:call` | `duplicate_effect` |

Source: the unchanged stateful test file run with `pytest -p txagent_mutation_probe tests/test_stateful_faults.py -q --hypothesis-show-statistics --durations=0`. The temporary monkeypatch is process-local and does not propagate into separate crash workers. All three observed counterexamples exercise the in-process mutation. The hook is absent from the committed suite.

An instrumented repeat reproduced all three counterexamples. A temporary Hypothesis statistics collector counted 31 generation and 57 shrink candidates for order (88 total), 32 generation and 82 shrink candidates for trip (114 total), and 25 generation and 76 shrink candidates for account (101 total). These counts include invalid and overrun candidates and count engine examples rather than individual workflow executions. Source: `pytest -p txagent_mutation_count tests/test_stateful_faults.py -q -s --tb=short`.

## Matched Ollama study

The runner prepares and validates one plan per workflow, then compares fixed and adaptive execution under C5 using the same plan, model, trial seed, and fault schedule. It alternates which arm runs first across seeds. Each workflow has an unfaulted control and a timeout immediately after the first write commits. The adaptive arm can propose the currently eligible tool or ask to withdraw before the pivot. The runtime rejects other decisions and continues with the eligible tool.

Start a local Ollama server with the model available, then run from the repository root:

```powershell
uv run --locked python scripts/adaptive_trials.py --out artifacts/v0.2.0-adaptive-matched --url http://127.0.0.1:11436 --repeats 3
```

The output directory must be new. It contains the prepared model records, per-run artifacts, the trial ledger, and a summary. Token totals cover execution-time decisions and claims, excluding the shared setup plan. Check both scheduled and fired faults before interpreting a paired outcome. An early withdrawal can prevent a scheduled fault from firing.

### Observed results

Ollama 0.40.22 ran `qwen2.5:1.5b` (`Q4_K_M`) on CPU. The recorded model digest was `65ec06548149b04c096a120e4a6da9d4017ea809c91734ea5631e89f96ddc57b`.

| Measure | Fixed C5 | Adaptive C5 |
| --- | ---: | ---: |
| Completed runs | 18/18 | 18/18 |
| Published claims agreeing with service state | 18/18 | 18/18 |
| Scheduled fault runs where the fault fired | 9/9 | 9/9 |
| Ineligible decisions rejected | — | 46/90 |
| Accepted withdrawals | — | 0 |
| Input / output tokens | 1,914 / 172 | 9,111 / 722 |
| Mean runtime per trial | 1.14 s | 3.96 s |

Each workflow contributed six matched pairs. All 18 pairs had the same service outcome. Of the 90 adaptive decisions, nine followed a recorded delivery error. The model never proposed withdrawal. The runtime rejected the 46 ineligible proposals and used the next eligible tool instead. There were no recorded model errors or runner errors. Source records are under the output directory above.

The study found **no measurable outcome benefit at higher cost, and the runtime rejected 46 of 90 proposals**. Each workflow had only six trials per arm. Completion and claim agreement were each 6/6 per workflow and arm (95% Wilson interval 60.97%–100.00%), or 18/18 per arm pooled (82.41%–100.00%). These intervals describe observed proportions and do not establish equivalence between the arms.

| Workflow | Arm | Trials | Complete / claim agrees | Proposals | Rejected | Mean seconds | Mean input tokens | Mean output tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Order | Fixed | 6 | 6/6 each | 0 | 0 | 1.105 | 111.00 | 8.67 |
| Order | Adaptive | 6 | 6/6 each | 36 | 20 | 4.455 | 589.50 | 44.67 |
| Trip | Fixed | 6 | 6/6 each | 0 | 0 | 1.182 | 108.00 | 10.00 |
| Trip | Adaptive | 6 | 6/6 each | 30 | 12 | 4.123 | 509.50 | 40.00 |
| Account | Fixed | 6 | 6/6 each | 0 | 0 | 1.134 | 100.00 | 10.00 |
| Account | Adaptive | 6 | 6/6 each | 24 | 14 | 3.289 | 419.50 | 35.67 |

In each arm, nine trials scheduled an injected fault and all nine fired (95% Wilson interval 70.09%–100.00%). The coordinates were `after:reserve:call`, `after:flight:call`, and `after:profile:call`. The other nine trials per arm were controls. Service outcomes matched in 18/18 pairs (95% Wilson interval 82.41%–100.00%). No withdrawal was proposed and no valid alternative path was selected, so the study does not test either case.

The figures above come from this read-only command and its saved per-run artifacts:

```powershell
uv run --locked python scripts/adaptive_statistics.py artifacts/v0.2.0-adaptive-matched/trials.jsonl
```

These are descriptive measurements for one model and two scenarios per workflow. The tests generated combinations from the named fault catalog. The model study used only a no-fault control and one ambiguous timeout location per workflow. It establishes neither a benefit from adaptive withdrawal nor a guarantee for arbitrary failures or different models. Unscheduled transport recovery remains outside this study.
