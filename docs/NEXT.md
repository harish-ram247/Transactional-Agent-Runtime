# Next

- Hosted CI remains unconfirmed. This task used the local checkout, which does not establish GitHub Actions run history.
- Live Ollama was rerun for C0–C5. The commands, verdicts, and telemetry are in [the README](../README.md#matched-ollama-rerun-under-the-combined-verdict). The Docker build and smoke were outside this rerun. The configured smoke checks one account fixture in the [CI workflow](../.github/workflows/ci.yml).

## Verification

```powershell
& '.\.venv\Scripts\ruff.exe' check
& '.\.venv\Scripts\python.exe' -m mypy
& '.\.venv\Scripts\python.exe' -m pytest -q
```

Ruff printed `All checks passed!`. Mypy printed `Success: no issues found in 13 source files` for its configured source scope. The final pytest run printed `45 passed in 91.25s (0:01:31)`. The scripted table blocks matched generator stdout from the archived `artifacts/oracle-audit-final/results.jsonl` ledger. The live Ollama section's generated data matched `scripts/ollama_table.py` stdout from the new model runs.

## Fresh-clone verification

Both attempts cloned the local branch into a new temporary directory on Windows NT 10.0.26300.0 and checked that it contained no `artifacts` directory before syncing. `uv sync --locked` created each clone's virtual environment with CPython 3.11.18. The environment variables below point `uv` to the existing tool and package cache on this host. Neither clone used pre-existing evaluation data.

Run this setup from the repo root in a separate PowerShell process for each attempt, using the indicated directory name:

```powershell
$project = (Get-Location).Path
$clone = Join-Path ([IO.Path]::GetTempPath()) 'txagent-fresh-repro-20261213'
if (Test-Path -LiteralPath $clone) { throw 'Fresh clone path already exists' }
git clone --no-local --single-branch --branch oracle-audit $project $clone
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
'CLONE=' + $clone
Set-Alias uv (Join-Path $project '.tools\uv-0.13.14.data\scripts\uv.exe')
$env:UV_PYTHON_INSTALL_DIR = Join-Path $project '.tools\python'
$env:UV_CACHE_DIR = Join-Path $project '.tools\cache'
$env:UV_DEFAULT_INDEX = 'https://pypi.org/simple'
$env:UV_LINK_MODE = 'copy'
Set-Location -LiteralPath $clone
git rev-parse HEAD
if (Test-Path -LiteralPath artifacts) { throw 'Fresh clone contains artifacts' }
uv sync --locked
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

The first attempt used the directory above at `1f1976028c72de1e85c2135cceac6f0de94cf8bd` and ran `& './scripts/reproduce.ps1' -Jobs 10`. All six evaluation specs matched. The audit recorded 883 rows, but `compound-account / C5 / case-005` failed with a real 10-second MCP request timeout, followed by `anyio.ClosedResourceError` and `RuntimeError('Run worker exited with code 1')`. Its scheduled faults were `crash:notify:intent`, `duplicate:notify:call`, and `crash:notify:dispatch`, with none recorded as fired. The headline generator rejected the errored ledger and the reproduction exited 1 before comparing tables. Its output is preserved in that clone's `artifacts/reproduced` directory.

The second attempt used `txagent-fresh-repro-retry-20261213` at `1c6f764cf26e302a21530c65dc6b580cd8f9e032` and ran `& './scripts/reproduce.ps1'` with the default audit concurrency of 6. All six manifests matched and the audit recorded 883 rows. This time `exhaustive / C5 / case-042` failed with the same 10-second MCP timeout, closed resource, and worker exit. Its scheduled `crash:claim:terminal` fault had yet to fire. The headline generator rejected this ledger as well, and the script exited 1 before comparing tables.

A separate diagnostic left both original ledgers intact. It keyed both by fixture, policy, and case, then compared the scheduled and fired faults, checker classifications and violation codes, residual counts, and final-output claim assessments. Neither clone's completed rows differed from the archived ledger on those fields. Each failed case had a successful replay in the other clone, so the diagnostic wrote all 883 successful observations to `artifacts/oracle-audit-fresh-comparison.jsonl`. Running both generators against that diagnostic ledger matched both README blocks exactly after line-ending normalization. Neither individual clone passed the end-to-end command.

```powershell
& '.\.venv\Scripts\python.exe' scripts/headline_table.py artifacts/oracle-audit-fresh-comparison.jsonl
& '.\.venv\Scripts\python.exe' scripts/compound_table.py artifacts/oracle-audit-fresh-comparison.jsonl
```

## Exposure and verdict probe

```powershell
$probe = @'
import sys
from collections import defaultdict
from pathlib import Path
sys.path.insert(0, 'scripts')
from _audit_tables import load_rows, verdict
rows=load_rows(Path('artifacts/oracle-audit-final/results.jsonl'))
groups=defaultdict(dict)
for r in rows:
    if not r['case'].endswith('control'):
        groups[r['fixture'],r['case']][r['policy']]=r
for (fixture,case), g in sorted(groups.items()):
    if 'C4' in g and 'C5' in g and verdict(g['C4']) != verdict(g['C5']):
        x,y=g['C4'],g['C5']
        print(fixture,case,x['scheduled'],x['fired'],verdict(x),verdict(y))
compound=[r for r in rows if r['fixture'].startswith('compound-') and r['case'].startswith('case-')]
print('compound executions:',len(compound),'masked:',sum(len(r['fired'])!=len(r['scheduled']) for r in compound))
'@
& '.\.venv\Scripts\python.exe' -c $probe
```

```text
compound-account case-022 ['permanent:notify:call', 'false_success:claim:call', 'after:commit_account:call'] ['false_success:claim:call'] invariant_violation clean_abort
exhaustive case-043 ['false_success:claim:call'] ['false_success:claim:call'] invariant_violation clean_abort
compound executions: 432 masked: 253
```

## Protected paths

```powershell
git diff pre-oracle-refactor -- src/txagent/faults.py src/txagent/domain.py src/txagent/experiment.py src/txagent/runtime.py src/txagent/checker.py src/txagent/legacy_checker.py src/txagent/mcp_tools.py src/txagent/storage.py tests/test_runtime.py tests/test_expansion.py tests/test_ollama.py
git diff 2346e64 -- src tests scripts/audit2.py
```

Both commands exited successfully. Output for each was empty:

```text
```

The second comparison covers all runtime source and tests as they stood when this task began, including the final-output checker and audit adapter previously added after the tag.

The broader tag comparison, `git diff --name-status pre-oracle-refactor -- src tests`, showed these pre-existing additions:

```text
A	src/txagent/claim_checker.py
A	tests/test_oracle_boundary.py
```
