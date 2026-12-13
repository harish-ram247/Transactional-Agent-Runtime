# Transactional Agent Runtime v0.1.0

The first research release exercises order fulfilment, trip booking, and account changes against simulated SQLite-backed MCP services. It compares execution policies under injected faults to show how operation keys, durable journals, and compensation affect workflow outcomes. It checks service state and the agent’s published claim separately. [Evaluation design and results](../README.md#experiment-design) · [Oracle audit](AUDIT2.md)

Hosted CI passed on both `ubuntu-latest` and `windows-latest` for `7b5767f`, the revision before these documentation changes. CI runs lint, type checks, tests, and a scripted evaluation on both runners. Ubuntu also runs the Docker smoke fixture. [Verified CI run](https://github.com/harish-ram247/Transactional-Agent-Runtime/actions/runs/49081333117)

## Reproduce the audit

Run these commands from the project root in Windows PowerShell. You’ll need uv and Python 3.11 or newer.

```powershell
uv sync --locked
./scripts/reproduce.ps1 -OutputRoot artifacts/reproduced-v0.1.0
```

Use a fresh output directory for each run. The script regenerates the scripted evaluations from the committed specs, writes `audit/results.jsonl` under the output directory, and compares `headline.md` and `compound.md` with the two README table blocks. The script requests that Windows stay awake and defaults to a 30-second MCP request deadline. All three guarded fresh-clone runs matched the README tables. [Reproduction instructions](../README.md#how-to-reproduce) · [Fresh-clone verification](MCP-TIMEOUT.md#fresh-clone-verification)

## Limits

- The release covers simulated services and named fault checkpoints. When an unscheduled MCP timeout was followed by a closed stream, the worker exited with code `1`, the harness skipped restart, and the run was recorded as an error. Manual `txagent recover` after this failure remains untested. [Timeout investigation](MCP-TIMEOUT.md)
- Compound cases are seeded triples and execution can stop before every scheduled fault fires. A repair-required verdict reports partial effects, and repair itself remains unverified. [Audit details](AUDIT2.md)
- The service-only oracle cannot see missing journal intent. The audit uses a separate final-output check for agent claims and a legacy journal-aware check for journal correctness. [Verdict checks](../README.md#how-verdicts-are-checked)
- The separate Ollama experiment requires a local server and the pinned model. Hosted CI excludes that experiment and the full reproduction script. [Ollama configuration and results](../README.md#matched-ollama-rerun-under-the-combined-verdict)
