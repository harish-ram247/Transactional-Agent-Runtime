# Next

- Hosted CI remains unconfirmed. This task used the local checkout, which does not establish GitHub Actions run history.
- Live Ollama inference and the Docker build/smoke were not rerun. This task recomputed results from the existing ledger; the configured container smoke is a single account fixture in `.github/workflows/ci.yml`.

## Verification

```powershell
& '.\.venv\Scripts\ruff.exe' check
& '.\.venv\Scripts\python.exe' -m mypy
& '.\.venv\Scripts\python.exe' -m pytest -q
```

Ruff: `All checks passed!` Mypy: `Success: no issues found in 13 source files` (configured source scope). Pytest: `45 passed in 143.87s (0:02:23)`. Both README table blocks were checked against the exact generator stdout. Input ledger: `artifacts/oracle-audit-final/results.jsonl`, SHA-256 `9E548C13406772BD6C48B2C4FF6E5A8C982EFCA76C28EFECD8461E4B9D7F19A5` (from `Get-FileHash -LiteralPath artifacts/oracle-audit-final/results.jsonl`).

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
git diff a15fcda -- src/txagent/claim_checker.py scripts/audit2.py tests/test_oracle_boundary.py
```

Both commands exited successfully. Output for each was empty:

```text
```

The second comparison covers the final-output checker and audit adapter that were added after the tag and already existed when this task began.
