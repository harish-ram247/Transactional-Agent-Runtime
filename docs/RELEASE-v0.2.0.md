# Transactional Agent Runtime v0.2.0

This research follow-up adds generated stateful fault schedules and a matched Ollama study of bounded adaptive execution. The v0.1.0 release and its reported results are unchanged.

## Stateful fault tests

The Hypothesis state machine accumulates a schedule of up to four distinct fault coordinates, executes a C5 transaction, and can reset for another transaction. Its inputs include forward and rollback coordinates for order fulfilment, trip booking, and account changes. Each workflow runs with a deterministic Hypothesis configuration of 12 examples and seven state-machine steps. The tests check service invariants, agreement between the published outcome and service evidence, and that only scheduled faults fired, each at most once per run.

```powershell
uv sync --locked
uv run --locked pytest tests/test_stateful_faults.py -q
```

Local verification passed all three state-machine tests and all 51 pre-existing tests in separate invocations. Ruff and mypy passed, and both v0.1.0 README tables still matched their saved ledger exactly.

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

These are descriptive measurements for one model and two scenarios per workflow. The tests generated combinations from the named fault catalog. The model study used only a no-fault control and one ambiguous timeout location per workflow. It establishes neither a benefit from adaptive withdrawal nor a guarantee for arbitrary failures or different models. Unscheduled transport recovery remains outside this study.
