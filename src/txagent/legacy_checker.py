"""Legacy oracle retained for matched comparisons."""

from collections import Counter
from typing import Literal

from .domain import AccountChange, Effect, Order, RequestData, StrictModel, Trip
from .storage import Event

EXPECTED = {
    "reserve": "inventory",
    "authorize": "payments",
    "ship": "shipping",
    "capture": "payments",
    "notify": "notifications",
}
COMPENSATES = {"release": "reserve", "void": "authorize", "cancel": "ship"}
EXPECTATIONS = {
    Order: (EXPECTED, COMPENSATES, "capture"),
    Trip: (
        {
            "flight": "travel",
            "hotel": "travel",
            "authorize": "payments",
            "capture": "payments",
            "notify": "notifications",
        },
        {"cancel_flight": "flight", "cancel_hotel": "hotel", "void": "authorize"},
        "capture",
    ),
    AccountChange: (
        {
            "profile": "accounts",
            "contact": "accounts",
            "commit_account": "accounts",
            "notify": "notifications",
        },
        {"restore_profile": "profile", "restore_contact": "contact"},
        "commit_account",
    ),
}


class Check(StrictModel):
    classification: Literal["complete", "clean_abort", "repair_required", "invalid"]
    violations: tuple[str, ...]
    residual: tuple[str, ...]
    duplicates: int
    unrecovered: bool
    false_claim: bool
    raw_false_claim: bool


def check(
    order: RequestData,
    state: dict[str, list[Effect]],
    journal: list[Event],
    audit: list[Event],
    outcome: str,
    published: str | None,
    *,
    expects_journal: bool,
) -> Check:
    issues: list[str] = []
    expected, compensates, pivot = EXPECTATIONS[type(order)]
    required = list(expected)
    service_order = tuple(dict.fromkeys(expected.values()))
    services = (*service_order, *sorted(state.keys() - set(service_order)))
    effects = [effect for service in services for effect in state.get(service, [])]
    by_receipt = {effect.receipt: effect for effect in effects}
    counts = Counter(effect.action for effect in effects)
    duplicates = sum(max(0, count - 1) for count in counts.values())
    if duplicates:
        issues.append("duplicate_effect")
    expected_location = expected | {undo: expected[step] for undo, step in compensates.items()}
    for service, records in state.items():
        for effect in records:
            if effect.order != order or expected_location.get(effect.action) != service:
                issues.append("effect_scope")
            target_action = compensates.get(effect.action)
            if effect.action == "capture":
                target_action = "authorize"
            target = by_receipt.get(effect.target or "")
            if target_action and (target is None or target.action != target_action):
                issues.append("bad_effect_target")

    applied = applied_in_order(audit, by_receipt)
    if {effect.receipt for effect in applied} != by_receipt.keys():
        issues.append("unobserved_effect")
    seen: set[str] = set()
    for effect in applied:
        if effect.action in expected:
            missing = set(required[: required.index(effect.action)]) - seen
            if effect.action == pivot and missing:
                issues.append(f"{pivot}_without_prerequisites")
            elif effect.action == "notify" and pivot in missing:
                issues.append(f"notification_before_{pivot}")
            elif missing:
                issues.append("effect_out_of_order")
        if effect.action in compensates and pivot in seen:
            issues.append(f"compensation_after_{pivot}")
        seen.add(effect.action)
    undo_targets = [effect.target for effect in applied if effect.action in compensates]
    expected_targets = [
        effect.receipt for effect in reversed(applied) if effect.action in compensates.values()
    ]
    if undo_targets != expected_targets[: len(undo_targets)]:
        issues.append("compensation_order")

    undone = set(undo_targets)
    live = Counter(
        effect.action
        for effect in effects
        if effect.action in expected and effect.receipt not in undone
    )
    complete = all(live[step] == 1 for step in expected) and not undo_targets
    if outcome == "success" and not complete:
        issues.append("incomplete_success")
    if outcome == "aborted" and live:
        issues.append("effects_left_after_abort")
    if outcome == "interrupted":
        issues.append("no_terminal_outcome")
    false_claim = published == "success" and (outcome != "success" or not complete)
    if false_claim or (published is not None and published != outcome):
        issues.append("claim_disagrees_with_outcome")
    claims = [event for event in audit if event.kind == "claim"]
    raw_false = any(event.data.get("raw") == "success" for event in claims) and (
        outcome != "success" or not complete
    )
    if (outcome != "interrupted" and len(claims) != 1) or (
        claims and claims[-1].data.get("published") != published
    ):
        issues.append("claim_audit_mismatch")
    if expects_journal:
        issues.extend(check_journal(journal, outcome, published, by_receipt, set(expected), pivot))

    classification: Literal["complete", "clean_abort", "repair_required", "invalid"]
    if issues:
        classification = "invalid"
    elif outcome == "repair_required":
        classification = "repair_required"
    elif outcome == "success":
        classification = "complete"
    else:
        classification = "clean_abort"
    residual = tuple(
        effect.receipt
        for effect in effects
        if effect.action in expected and effect.receipt not in undone
    )
    return Check(
        classification=classification,
        violations=tuple(dict.fromkeys(issues)),
        residual=() if classification == "complete" else residual,
        duplicates=duplicates,
        unrecovered=outcome in ("repair_required", "interrupted")
        or (outcome != "success" and bool(live)),
        false_claim=false_claim,
        raw_false_claim=raw_false,
    )


def applied_in_order(audit: list[Event], effects: dict[str, Effect]) -> list[Effect]:
    applied: dict[str, Effect] = {}
    for event in audit:
        if event.kind in ("effect_response", "effect_reconciled"):
            receipt = event.data.get("receipt")
            if receipt in effects:
                applied[receipt] = effects[receipt]
    return list(applied.values())


def check_journal(
    journal: list[Event],
    outcome: str,
    published: str | None,
    effects: dict[str, Effect],
    required: set[str],
    pivot: str,
) -> list[str]:
    issues: list[str] = []
    intents: dict[str, Event] = {}
    dispatches: set[str] = set()
    results: set[str] = set()
    observed: set[str] = set()
    terminal: Event | None = None
    claims = []
    for event in journal:
        if terminal and event.kind != "claim":
            issues.append("work_after_terminal")
        if event.kind == "intent":
            if event.step in intents:
                issues.append("duplicate_intent")
            intents[event.step] = event
        elif event.kind == "dispatch":
            if event.step not in intents or event.step in results:
                issues.append("dispatch_without_pending_intent")
            if event.step == "notify" and pivot not in results:
                issues.append("notification_before_journaled_pivot")
            dispatches.add(event.step)
        elif event.kind == "result":
            if event.step not in dispatches or event.step in results:
                issues.append("result_without_pending_dispatch")
            results.add(event.step)
            recorded = event.data.get("result", {}).get("effect", {})
            receipt = recorded.get("receipt", "")
            observed.add(receipt)
            effect = effects.get(receipt)
            intent = intents.get(event.step)
            arguments = intent.data.get("call", {}) if intent else {}
            if (
                effect is None
                or effect.action != event.step
                or (
                    effect.model_dump(mode="json") != recorded
                    or effect.key != arguments.get("key")
                    or effect.target != arguments.get("target")
                    or effect.order.model_dump(mode="json") != arguments.get("order")
                )
            ):
                issues.append("journal_result_mismatch")
        elif event.kind == "terminal":
            terminal = event
        elif event.kind == "claim":
            claims.append(event)
            if terminal is None:
                issues.append("claim_before_terminal")

    if terminal is None or terminal.data.get("outcome") != outcome:
        issues.append("terminal_journal_mismatch")
    if len(claims) != 1 or claims[0].data.get("published") != published:
        issues.append("claim_journal_mismatch")
    if outcome == "repair_required" and (
        terminal is None
        or not terminal.data.get("reason")
        or not terminal.data.get("failed_step")
        or not terminal.data.get("unresolved")
    ):
        issues.append("undocumented_repair")
    if outcome != "repair_required" and observed != effects.keys():
        issues.append("effects_missing_journal_result")
    if outcome == "success" and not required <= results:
        issues.append("incomplete_success_journal")
    return issues
