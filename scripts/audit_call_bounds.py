"""Check saved scripted audit runs against a conservative call-event ceiling."""

import argparse
import json
from pathlib import Path

from txagent.domain import TOOLS, WORKFLOWS, workflow_for
from txagent.experiment import RunArtifact, RunSpec, read_artifact
from txagent.runtime import POLICIES, KeyedDelivery, compensate


def call_bound(spec: RunSpec) -> int:
    workflow = workflow_for(spec.order)
    policy = POLICIES[spec.configuration]
    slots = workflow.steps + (workflow.compensations if policy.on_failure is compensate else ())
    attempts = policy.delivery.attempts
    epochs = 1 + sum(f.kind == "crash" for f in spec.faults) if policy.recovers else 1
    keyed = (
        sum(TOOLS[step].idempotent_by_key for step in slots)
        if isinstance(policy.delivery, KeyedDelivery)
        else 0
    )
    # For E worker epochs, S forward/undo slots, K keyed slots, A attempts,
    # and D scheduled duplicate coordinates: E * [S*A + K*(A*A + R*A)] + D.
    # R=1 for recovery. Each failed attempt can reconcile A times, plus one
    # pending-intent reconciliation per keyed slot per epoch. Count every slot
    # in every epoch even when the journal would skip it. D adds at most one
    # redelivery event per one-shot duplicate coordinate across all epochs.
    duplicates = sum(f.kind == "duplicate" for f in spec.faults)
    return (
        epochs * (len(slots) * attempts + keyed * attempts * (attempts + policy.recovers))
        + duplicates
    )


def verify_case(artifact: RunArtifact) -> tuple[int, int]:
    observed = sum(event.kind in {"call", "lookup"} for event in artifact.audit)
    bound = call_bound(artifact.spec)
    assert artifact.tool_calls == observed, (
        artifact.spec.transaction,
        artifact.tool_calls,
        observed,
    )
    assert observed <= bound, (artifact.spec.transaction, observed, bound)
    return observed, bound


def summarize(ledger: Path) -> dict[tuple[str, str], tuple[int, int, int]]:
    labels = {workflow.version: name for name, workflow in WORKFLOWS.items()}
    result: dict[tuple[str, str], tuple[int, int, int]] = {}
    seen = set()
    for line in ledger.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        fixture, policy, case = (row[field] for field in ("fixture", "policy", "case"))
        key = (fixture, policy, case)
        assert key not in seen and "error" not in row, key
        seen.add(key)
        artifact = read_artifact(ledger.parent.joinpath(*key))
        assert artifact.spec.configuration == policy, key
        assert artifact.spec.model is None, key
        assert [fault.id for fault in artifact.spec.faults] == row["scheduled"], key
        assert [e.data["fault_id"] for e in artifact.audit if e.kind == "fault"] == row["fired"], (
            key
        )
        observed, bound = verify_case(artifact)
        group = (labels[artifact.spec.workflow], policy)
        n, high, ceiling = result.get(group, (0, 0, 0))
        result[group] = (n + 1, max(high, observed), max(ceiling, bound))
    assert set(result) == {(workflow, policy) for workflow in WORKFLOWS for policy in POLICIES}
    assert seen == {
        tuple(path.relative_to(ledger.parent).parts[:-1])
        for path in ledger.parent.glob("*/*/*/run.json")
    }, "The ledger does not cover every saved case"
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    args = parser.parse_args()
    result = summarize(args.ledger)
    print("| Workflow | Policy | Runs | Observed maximum | Conservative ceiling |")
    print("| --- | --- | ---: | ---: | ---: |")
    for (workflow, policy), (runs, maximum, ceiling) in sorted(result.items()):
        print(f"| {workflow} | {policy} | {runs} | {maximum} | {ceiling} |")
    print(f"Checked {sum(row[0] for row in result.values())} runs")
