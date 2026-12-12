"""Service-side verdicts. Runtime orchestration and claims are deliberately unobserved."""

from collections import Counter
from typing import Literal

from .domain import TOOLS, Effect, StrictModel, Workflow
from .storage import TARGETS, ServiceCommit


class ServiceCheck(StrictModel):
    classification: Literal["complete", "no_effects", "clean_rollback", "partial", "invalid"]
    violations: tuple[str, ...]
    residual: tuple[str, ...]


def check(
    workflow: Workflow, state: dict[str, list[Effect]], commits: list[ServiceCommit]
) -> ServiceCheck:
    issues: list[str] = []
    effects = [(service, effect) for service, rows in state.items() for effect in rows]
    observed = [(entry.service, entry.effect) for entry in commits]
    if set(state) != set(workflow.services):
        issues.append("service_scope")
    if Counter((s, e.model_dump_json()) for s, e in effects) != Counter(
        (s, e.model_dump_json()) for s, e in observed
    ):
        issues.append("snapshot_commit_mismatch")
    if len({e.receipt for _, e in effects}) != len(effects):
        issues.append("duplicate_receipt")
    if len({e.order for _, e in effects}) > 1 or any(
        type(e.order) is not workflow.request_type for _, e in effects
    ):
        issues.append("request_scope")
    if any(n > 1 for n in Counter(e.action for _, e in effects).values()):
        issues.append("duplicate_effect")
    if len({entry.clock_ns for entry in commits}) != len(commits):
        issues.append("ambiguous_commit_order")

    live: dict[str, Effect] = {}
    positions = workflow.writes
    undo = {TOOLS[step].undo: step for step in positions if TOOLS[step].undo}
    rolling_back = False
    pivot_committed = False
    for entry in sorted(commits, key=lambda item: item.clock_ns):
        effect = entry.effect
        step = effect.action
        if step not in positions and step not in undo:
            issues.append("unexpected_effect")
            continue
        if TOOLS[step].service != entry.service:
            issues.append("effect_scope")
        active = {e.action for e in live.values()}
        target = live.get(effect.target or "")
        expected_target = TARGETS.get(step)
        if expected_target and (target is None or target.action != expected_target):
            issues.append("bad_effect_target")
        elif expected_target is None and effect.target is not None:
            issues.append("unexpected_target")
        if step in undo:
            rolling_back = True
            if pivot_committed:
                issues.append("compensation_after_commit")
            previous = next((e for e in reversed(live.values()) if TOOLS[e.action].undo), None)
            if previous is None or previous.receipt != effect.target:
                issues.append("compensation_order")
            if target is not None and target.action == undo[step]:
                live.pop(target.receipt)
        else:
            if rolling_back or not set(positions[: positions.index(step)]) <= active:
                issues.append("effect_out_of_order")
            live[effect.receipt] = effect
            pivot_committed |= step == workflow.pivot

    classification: Literal["complete", "no_effects", "clean_rollback", "partial", "invalid"]
    if issues:
        classification = "invalid"
    elif not effects:
        classification = "no_effects"
    elif not live:
        classification = "clean_rollback"
    elif {effect.action for effect in live.values()} == set(positions):
        classification = "complete"
    else:
        classification = "partial"
    return ServiceCheck(
        classification=classification,
        violations=tuple(dict.fromkeys(issues)),
        residual=tuple(live) if classification != "complete" else (),
    )
