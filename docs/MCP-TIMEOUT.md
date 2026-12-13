# MCP timeout investigation

The original errors occurred in already-running crash workers using the in-process MCP transport. The case schedules were intact. Neither scheduled crash had fired, and the workers exited with code `1` after an MCP request timeout and a subsequent `anyio.ClosedResourceError`. A normally injected crash exits with code `86` and allows the existing harness to restart C5.

| Original audit job count | Case | Last successful response | Timed-out call | Time between the preceding and late service commits | Scheduled faults fired |
| --- | --- | --- | --- | ---: | ---: |
| 10 | `compound-account/C5/case-005` | `contact` | `commit_account` | 14,203 ms | 0 |
| 6 | `exhaustive/C5/case-042` | `ship` | `capture` | 11,484 ms | 0 |

The service-side logs contain both late writes. In the account case `contact` committed 172 ms after `profile`. In the order case `authorize` and `ship` committed 125 ms and 250 ms after `reserve`, respectively. These are differences between commit-log timestamps, not timed measurements of individual RPCs. Both audit logs then record `Timed out while waiting for response to ClientRequest. Waited 10.0 seconds.`, followed by two status lookup attempts for the same write. The runtime journals stop at the pivot's `dispatch` record. The worker tracebacks ended on the closed MCP stream. Both workers had already started and completed tool calls. The Windows power log below shows where those timeout windows fall.

Original evidence is in `artifacts/reproduced/audit` in each of the two original clones listed in [NEXT.md](NEXT.md#fresh-clone-verification). For each case, inspect the `audit.sqlite` events with `txagent.storage.read_events` and the mock-service commit log with `txagent.storage.service_audit`. The timer comes from `ServiceCommit.clock_ns`, sorted by timestamp across services.

## Repeated cases at the original deadline

Each row runs 20 fresh transactions of each case, excluding all other cases from the job pool. `--jobs 1` gives the isolated single-case baseline. Higher settings allow that many copies of the same case simultaneously. An execution error counts as a failure. An injected crash exit counts as part of the case when recovery completes.

| `--jobs` | Account failures | Account median trial | Account slowest process creation | Order failures | Order median trial | Order slowest process creation |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 0/20 (0%) | 3,297 ms | 21.39 ms | 0/20 (0%) | 2,520 ms | 13.90 ms |
| 2 | 0/20 (0%) | 3,516 ms | 17.92 ms | 0/20 (0%) | 2,604 ms | 35.22 ms |
| 4 | 0/20 (0%) | 4,399 ms | 40.73 ms | 0/20 (0%) | 3,664 ms | 48.68 ms |
| 6 | 0/20 (0%) | 6,411 ms | 82.93 ms | 0/20 (0%) | 5,086 ms | 73.38 ms |

Each account trial returned worker codes `86, 86, 0`. Each order trial returned `86, 0`. Both cases were `complete` in all rows. Process creation measures the call to `asyncio.create_subprocess_exec`; the trial's elapsed time includes worker initialization, execution, and restarts. The largest measured trial time was 6,469.76 ms for the account case and 7,464.10 ms for the exact order case. Higher job counts increased median trial time. The exact cases did not reproduce the original errors without an added delay.

The account fixture's archived run spec exactly matched the failed worker's spec after removing the transaction ID. The preliminary order probe used the archived fixture, which omitted newer default fields and the scripted run's model seed. It also returned `0/20` errors at each setting. The order figures above use the original failed worker's saved spec, replacing only the transaction ID.

```powershell
$fixtures = @('compound-account/C5/case-005', 'exhaustive/C5/case-042')
foreach ($jobs in 1,2,4,6) {
    foreach ($fixture in $fixtures) {
        $label = $fixture.Split('/')[0]
        & '.\.venv\Scripts\python.exe' scripts/probe_mcp_timeout.py --source "artifacts/$fixture" --out "artifacts/mcp-timeout-probe/jobs-$jobs/$label" --repetitions 20 --jobs $jobs
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
}

$env:TXAGENT_MCP_REQUEST_TIMEOUT_SECONDS = '10'
$order = Join-Path ([IO.Path]::GetTempPath()) 'txagent-fresh-repro-retry-20261213\artifacts\reproduced\audit\exhaustive\C5\case-042\run-spec.json'
foreach ($jobs in 1,2,4,6) {
    & '.\.venv\Scripts\python.exe' scripts/probe_mcp_timeout.py --source $order --out "artifacts/mcp-timeout-probe-exact/jobs-$jobs/exhaustive" --repetitions 20 --jobs $jobs
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
```

Each probe output includes `results.jsonl`, the captured worker `stderr`, and the per-run audit and service files. The table uses the `error`, `elapsed_ms`, and `workers` fields from the probe ledgers.
Scanning the archived outputs of all 160 preliminary trials and all 80 exact order trials found no real MCP deadline messages in their `delivery_error` events.

## Controlled slow-write check

In a separate diagnostic process, a wrapper around `ServiceStore.apply` blocked once for 10.5 seconds immediately before applying the affected write. It did not alter the scheduled faults, the database operation, or the checker. With a 10-second deadline, both writes committed, the client timed out, the subsequent lookup reached a closed stream, and the worker exited `1` without firing a scheduled fault. With a 30-second deadline, both cases completed and the scheduled faults fired, returning the normal crash and recovery exit sequences.

| Case | Deadline | Handler entry from tracing start | Commit from tracing start | Worker exit codes | Result |
| --- | ---: | ---: | ---: | --- | --- |
| Account | 10 s | 270.3 ms | 10,777.3 ms | `1` | MCP timeout then closed stream |
| Account | 30 s | 249.2 ms | 10,759.4 ms | `86, 86, 0` | `complete` |
| Order | 10 s | 406.6 ms | 10,919.4 ms | `1` | MCP timeout then closed stream |
| Order | 30 s | 353.7 ms | 10,861.9 ms | `86, 0` | `complete` |

The controlled stall reproduces the sequence after startup and tests the longer deadline. Windows power events provide separate evidence about the original stalls. Full local logs are `artifacts/mcp-timeout-control-account.log` and `artifacts/mcp-timeout-control-order.log`.

## Windows power evidence

Windows Kernel-Power recorded event `506` (entering Modern Standby due to idle timeout) and `507` (exiting standby due to input). All three observed MCP deadline failures ended immediately after a standby exit. Times below are local (`+05:30`) on December 13, 2026. The final audit database write is a file timestamp, not the exact time MCP raised the exception.

| Run | Standby entered | Standby exited | Final audit database write |
| --- | --- | --- | --- |
| Original account, jobs 10 | 07:44:03.805 | 07:44:29.457 | 07:44:29.463 |
| Original order, jobs 6 | 08:01:03.839 | 08:01:28.084 | 08:01:28.100 |
| Timeout-only fresh clone 1, order `case-016` | 08:28:44.451 | 08:29:57.299 | 08:29:57.348 |

The third timeout-only fresh clone also stopped making progress during standby. Windows entered at `08:45:57.839` and exited at `09:12:07.316`, after which the script continued. The timing, successful earlier tool calls, and controlled stall identify idle standby as the common external interruption. The evidence does not attribute the original errors to worker startup or flag a fault schedule as invalid. The closed-stream exception is subsequent to the request deadline.

```powershell
$begin = [DateTimeOffset]::Parse('2026-12-13T07:40:00+05:30').LocalDateTime
Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-Kernel-Power'; ID=506,507; StartTime=$begin} -ErrorAction Stop |
    Sort-Object TimeCreated |
    ForEach-Object { '{0:o} {1} {2}' -f $_.TimeCreated,$_.Id,($_.Message -replace '\s+',' ') }
```

## Change under test

The reproduction script supplies a 30-second MCP deadline through `TXAGENT_MCP_REQUEST_TIMEOUT_SECONDS`, inherited by crash workers and restored in the launching shell when the script finishes. The normal runtime default remains 10 seconds. The longer deadline alone did not handle all the observed standby events.

On Windows, the reproduction script now requests `ES_CONTINUOUS | ES_SYSTEM_REQUIRED` and restores the previous thread execution state in `finally`. The original sleep and display settings are preserved. A forced early exit using an existing output directory restored the previous request timeout of 19 seconds. A separate Windows API check observed state `2147483649` while the request was held and state `2147483648` after release. `powercfg /requests` required administrator privileges on this machine, so this check used the Windows API's return value instead.

The reproduction still defaults to six audit jobs. No new retry logic was added. Worker restarts and delivery attempts already prescribed by the policy still apply.

## Fresh-clone verification

The first fresh clone exposed another failure at the new deadline. Source regeneration stopped at `exhaustive/C5/case-016`, scheduled for `crash:authorize:effect`. The service-side log shows `authorize` committed 63 ms after `reserve`. The worker traceback shows `ClientSession.call_tool` had reached `_validate_tool_result`, which called `list_tools` to fill the tool schema cache. That metadata request hit the 30-second deadline. The subsequent status lookup hit a closed MCP stream and the worker exited `1`. The scheduled crash never fired, and the run did not reach the audit or the table comparison. The observed failure is therefore later than worker startup and, in this instance, later than the write itself. The trace does not explain why the metadata response stalled.

Each attempt cloned `oracle-audit` from the local repo into a new temporary directory with `git clone --no-local --single-branch --branch oracle-audit $project $clone`, verified that there was no `artifacts` directory, and ran these commands in order. Timings begin after dependency sync. The machine used CPython 3.11.18 and the locked MCP SDK 1.30.0. The local `uv` and its cache were configured as in [the earlier fresh-clone verification](NEXT.md#fresh-clone-verification).

```powershell
uv sync --locked
& './scripts/reproduce.ps1'
```

### Timeout only, before the Windows guard

These runs used commit `ac90ddc1f6e3438f6f2f11b9dbbbcf251f89423f`, six audit jobs, and a 30-second request deadline. Raw transcripts are `%TEMP%\txagent-mcp-deadline-20261213-<attempt>\reproduce.transcript.txt`.

| Attempt | Elapsed | Outcome | Headline table | Compound table |
| ---: | ---: | --- | --- | --- |
| 1 | 373.20 s | Failed in source regeneration | Comparison skipped | Comparison skipped |
| 2 | 751.35 s | Passed | Exact | Exact |
| 3 | 2,400.65 s | Passed after standby | Exact | Exact |

Attempts 2 and 3 each produced 883 audit rows with no ledger errors. Attempt 3's wall time includes the standby interval and overlap with the start of the guarded trials after resuming. The time from attempt 2 is the reference for a single fresh clone without overlapping reproduction jobs.

### Scoped Windows guard and configurable timeout

The following three independent fresh clones ran concurrently from commit `1744ef13f2524e165397f0d226c5bb8341f4e0f8`. Each used six audit jobs and a 30-second request deadline. Each transcript confirmed the Windows keep-awake request was active. The elapsed times include competition from the other runs and are unsuitable as standalone estimates. Raw transcripts are `%TEMP%\txagent-awake-repro-20261213-<attempt>\reproduce.transcript.txt`.

| Attempt | Elapsed | Outcome | Headline table | Compound table |
| ---: | ---: | --- | --- | --- |
| 1 | 1,541.97 s | Passed | Exact | Exact |
| 2 | 1,545.12 s | Passed | Exact | Exact |
| 3 | 1,548.89 s | Passed | Exact | Exact |

Each script exited successfully after comparing both table blocks with its README, with line endings normalized. A separate inspection found 508 regenerated source artifacts and 883 audit rows per clone, zero execution errors, and zero real MCP request-deadline messages in either stage's artifacts. Both regenerated blocks in each clone also matched the current README. The run results are recorded in `%TEMP%\txagent-awake-repro-20261213-summary.json`.

Windows still logged one Modern Standby interval during the guarded runs, from `09:24:06.229` to `09:33:44.000`. The artifact timestamps show work continued inside that interval. Clones 1, 2, and 3 wrote 174, 173, and 173 source run artifacts and 63, 62, and 64 audit run artifacts, respectively. The common external interruption in the failing runs was time lost around standby. A standby event by itself does not establish that a worker stopped running. The tested setup kept making progress in this interval, but the results cannot isolate the guard's effect from the overlapping workloads or guarantee a future run will survive standby.

## Local checks

```powershell
& '.\.venv\Scripts\ruff.exe' check
& '.\.venv\Scripts\python.exe' -m mypy
& '.\.venv\Scripts\python.exe' -m pytest -q
```

Ruff printed `All checks passed!`. Mypy printed `Success: no issues found in 13 source files`. Pytest printed `51 passed in 100.44s (0:01:40)`.

## Protected paths

```powershell
git diff pre-oracle-refactor -- src/txagent/faults.py src/txagent/domain.py src/txagent/experiment.py src/txagent/runtime.py src/txagent/checker.py src/txagent/legacy_checker.py src/txagent/storage.py tests/test_runtime.py tests/test_expansion.py tests/test_ollama.py
git diff 44d5a8e -- evaluation-specs src tests scripts/audit2.py ':!src/txagent/mcp_tools.py' ':!tests/test_mcp_timeout.py'
```

Both commands exited `0` with empty output. The second command includes the manifests and final-output checker added before this investigation and after the tag. The scoped request-deadline change is visible in `git diff pre-oracle-refactor -- src/txagent/mcp_tools.py`.
