# Transactional Agent Runtime diagrams

## Project architecture

The agent proposes a workflow. The runtime validates and executes it. Each simulated MCP service stores its own effects in SQLite.

```mermaid
flowchart LR
    CLI["CLI · run, recover, evaluate"] --> H["Run harness · experiment.py"]
    A["Scripted agent or local Ollama"] -->|Plan and outcome proposals| R
    H -->|Starts and restarts the crash-test worker| R["Runtime · plan validation, delivery, recovery, compensation"]
    R <-->|Write intents, results, and outcome| J[("SQLite journal · C3–C5")]
    R -->|Tool calls and status lookups| F["Fault injector · records call and fault events"]
    F --> M["MCP client · stdio or in-memory transport"]
    M <--> S["Simulated MCP services"]
    S <--> D[("One SQLite database per service")]
    R -->|Verified publication in C5| P["Final published claim"]
    D -->|Snapshots and service-side commit records| C["Service checker"]
    C --> E["Combined evaluation"]
    P -->|Separate final-output check| E
```

| Workflow | Simulated services | Commit point |
| --- | --- | --- |
| Order fulfilment | Inventory, payments, shipping, notifications | Capture payment |
| Trip booking | Travel, payments, notifications | Capture payment |
| Account changes | Accounts, notifications | Commit account changes |

The runtime's C5 publication check uses the journal. The evaluation's service checker reads service evidence only. The legacy checker separately uses runtime records to assess journal correctness.

Source files [domain.py](../src/txagent/domain.py) · [experiment.py](../src/txagent/experiment.py) · [runtime.py](../src/txagent/runtime.py) · [mcp_tools.py](../src/txagent/mcp_tools.py) · [checker.py](../src/txagent/checker.py) · [claim_checker.py](../src/txagent/claim_checker.py)

## System design · recovery after payment capture

This is the C5 order demo with an injected `crash:capture:effect` fault. The inventory reservation, payment authorization, and shipment preparation have already completed when the diagram starts.

```mermaid
sequenceDiagram
    participant H as Run harness
    participant W as First worker
    participant J as Durable SQLite journal
    participant P as Payments service
    participant R as Restarted worker
    participant N as Notification service

    H->>W: Start the worker
    W->>J: Save capture intent and dispatch
    W->>P: Capture payment with operation key
    P->>P: Commit the capture in SQLite
    P-->>W: Return the capture receipt
    W--xH: Injected exit before capture result is journaled
    H->>R: Start a fresh worker
    R->>J: Read the pending capture intent
    R->>P: Look up the original operation key
    P-->>R: Return the existing capture
    R->>J: Record the recovered capture result
    R->>N: Send order confirmation
    N-->>R: Return the notification result
    R->>J: Record result and terminal success
    R-->>H: Return the verified success claim
```

The journal identifies the payment to check. The payment service confirms what committed. The recorded demo verifies one capture and one confirmation with read-only SQLite queries. The harness restart applies to the injected crash fixture. [PowerShell demo](../README.md#powershell-demo) · [Testing limits](../README.md#limits)
