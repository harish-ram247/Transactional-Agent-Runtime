"""Execution policies, write-ahead recovery, and the payment pivot."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from .domain import (
    TOOLS,
    Call,
    Order,
    Phase,
    Plan,
    ScriptedAgent,
    StrictModel,
    Workflow,
    operation_key,
    workflow_for,
)
from .faults import BeforeEffect, FaultInjector
from .mcp_tools import TransportError
from .storage import MemoryLog, Rejected, SqlLog

Result = dict[str, Any]
Ledger = SqlLog | MemoryLog
Outcome = Literal["success", "aborted", "repair_required", "interrupted"]


class Terminal(StrictModel):
    outcome: Outcome
    failed_step: str | None = None
    reason: str | None = None
    unresolved: tuple[str, ...] = ()


ClaimProvider = Callable[[Terminal, Ledger, bool], Awaitable[str]]
DecisionProvider = Callable[[str, tuple[str, ...], bool, bool], Awaitable[str]]


class Unsettled(TransportError):
    """A write might have committed and still cannot be resolved."""


class Delivery:
    attempts = 1

    def prepare(self, transaction: str, tool: str, call: Call) -> Call:
        return call

    async def settle(self, link: FaultInjector, tool: str, call: Call) -> Result | None:
        return None

    async def deliver(self, link: FaultInjector, tool: str, call: Call) -> Result:
        for attempt in range(self.attempts):
            try:
                return await link.invoke(tool, call)
            except TransportError as exc:
                resolved = await self.settle(link, tool, call)
                if resolved is not None:
                    return resolved
                if attempt + 1 == self.attempts:
                    if (
                        call.key is None
                        and TOOLS[tool].side_effect
                        and not isinstance(exc, BeforeEffect)
                    ):
                        raise Unsettled(str(exc)) from exc
                    raise Rejected(str(exc)) from exc
        raise AssertionError("Delivery requires a positive attempt budget")


class Retries(Delivery):
    attempts = 3


class KeyedDelivery(Retries):
    def prepare(self, transaction: str, tool: str, call: Call) -> Call:
        if TOOLS[tool].idempotent_by_key:
            return call.model_copy(update={"key": operation_key(transaction, tool, call)})
        return call

    async def settle(self, link: FaultInjector, tool: str, call: Call) -> Result | None:
        if call.key is None:
            return None
        for _ in range(self.attempts):
            try:
                result = await link.lookup(tool, call.key)
            except TransportError:
                continue
            if result is not None:
                effect = result["effect"]
                if (effect["action"], effect["order"], effect["target"], effect["key"]) != (
                    tool,
                    call.order.model_dump(mode="json"),
                    call.target,
                    call.key,
                ):
                    raise Unsettled(f"Status for {tool} does not match the pending intent")
            return result
        raise Unsettled(f"Could not resolve status for {tool}")


def volatile(_: Path) -> Ledger:
    return MemoryLog()


def durable(root: Path) -> Ledger:
    return SqlLog(root / "journal.sqlite")


async def stop(
    runtime: "Runtime", tool: str, error: Rejected | Unsettled, completed: dict[str, Result]
) -> Terminal:
    return Terminal(outcome="aborted", failed_step=tool, reason=str(error))


async def compensate(
    runtime: "Runtime", tool: str, error: Rejected | Unsettled, completed: dict[str, Result]
) -> Terminal:
    spec = TOOLS.get(tool)
    if (spec and spec.phase in (Phase.PIVOT, Phase.AFTER)) or isinstance(error, Unsettled):
        return Terminal(
            outcome="repair_required", failed_step=tool, reason=str(error), unresolved=(tool,)
        )

    # Durable abort intent ensures recovery never resumes the forward path after rollback starts.
    if not any(event.kind == "abort_intent" for event in runtime.ledger.read()):
        runtime.ledger.add("abort_intent", tool, reason=str(error))
    runtime.link.checkpoint("abort", "intent")
    for step, result in reversed(completed.items()):
        undo = TOOLS[step].undo
        if undo is None:
            continue
        try:
            await runtime.effect(
                undo, Call(order=runtime.plan.order, target=result["effect"]["receipt"])
            )
        except (Rejected, Unsettled) as exc:
            return Terminal(
                outcome="repair_required", failed_step=undo, reason=str(exc), unresolved=(undo,)
            )
    return Terminal(outcome="aborted", failed_step=tool, reason=str(error))


def publish(raw: str, ledger: Ledger, workflow: Workflow) -> str:
    return raw


def verify(raw: str, ledger: Ledger, workflow: Workflow) -> str:
    records = ledger.read()
    terminal = next(event for event in reversed(records) if event.kind == "terminal")
    outcome = terminal.data["outcome"]
    if outcome == "success":
        committed = {event.step for event in records if event.kind == "result"}
        if not set(workflow.writes) <= committed:
            return "repair_required"
    return str(outcome)


@dataclass(frozen=True)
class Policy:
    delivery: Delivery
    ledger: Callable[[Path], Ledger]
    on_failure: Callable[
        ["Runtime", str, Rejected | Unsettled, dict[str, Result]], Awaitable[Terminal]
    ]
    on_claim: Callable[[str, Ledger, Workflow], str]

    @property
    def recovers(self) -> bool:
        return self.ledger is durable


POLICIES = {
    "C0": Policy(Delivery(), volatile, stop, publish),
    "C1": Policy(Retries(), volatile, stop, publish),
    "C2": Policy(KeyedDelivery(), volatile, stop, publish),
    "C3": Policy(KeyedDelivery(), durable, stop, publish),
    "C4": Policy(KeyedDelivery(), durable, compensate, publish),
    "C5": Policy(KeyedDelivery(), durable, compensate, verify),
}


class Runtime:
    def __init__(
        self, plan: Plan, transaction: str, policy: Policy, ledger: Ledger, link: FaultInjector
    ) -> None:
        plan.validate_workflow()
        self.plan = plan
        self.workflow = workflow_for(plan.order)
        self.transaction = transaction
        self.policy = policy
        self.ledger = ledger
        self.link = link

    async def effect(self, tool: str, arguments: Call) -> Result:
        records = [event for event in self.ledger.read() if event.step == tool]
        call = self.policy.delivery.prepare(self.transaction, tool, arguments)
        for event in records:
            if event.kind == "result":
                return event.data["result"]
        intent = next((event for event in records if event.kind == "intent"), None)
        if intent is not None:
            if Call.model_validate(intent.data["call"]) != call:
                raise Unsettled(f"Recovered arguments differ from the intent for {tool}")
            result = await self.policy.delivery.settle(self.link, tool, call)
            if result is not None:
                self.ledger.add("result", tool, result=result, recovered=True)
                return result
        else:
            self.ledger.add(
                "intent",
                tool,
                call=call.model_dump(mode="json"),
                compensation=TOOLS[tool].undo,
                phase=TOOLS[tool].phase,
            )
        self.link.checkpoint(tool, "intent")
        self.ledger.add("dispatch", tool)
        self.link.checkpoint(tool, "dispatch")
        result = await self.policy.delivery.deliver(self.link, tool, call)
        self.link.checkpoint(tool, "effect")
        self.ledger.add("result", tool, result=result)
        self.link.checkpoint(tool, "result")
        return result

    async def execute(
        self,
        agent: ScriptedAgent,
        claim_provider: ClaimProvider | None = None,
        decide: DecisionProvider | None = None,
    ) -> tuple[Terminal, str]:
        records = self.ledger.read()
        previous = next((event for event in records if event.kind == "terminal"), None)
        claim = next((event for event in records if event.kind == "claim"), None)
        if previous is None:
            premature = self.link.trigger("false_success", "claim")
            terminal = (
                Terminal(outcome="aborted", reason="Agent ended before executing the plan")
                if premature
                else await self.forward(agent, decide)
            )
            self.ledger.add("terminal", **terminal.model_dump(mode="json"))
        else:
            terminal = Terminal.model_validate(previous.data)
            premature = terminal.failed_step is None and terminal.outcome == "aborted"
        self.link.checkpoint("claim", "terminal")
        if claim is not None:
            if not any(event.kind == "claim" for event in self.link.audit.read()):
                self.link.audit.add("claim", **claim.data)
            return terminal, claim.data["published"]
        raw = (
            await claim_provider(terminal, self.ledger, premature)
            if claim_provider is not None
            else agent.claim(terminal.outcome, premature)
        )
        published = self.policy.on_claim(raw, self.ledger, self.workflow)
        self.ledger.add("claim", raw=raw, published=published, blocked=raw != published)
        self.link.audit.add("claim", raw=raw, published=published, blocked=raw != published)
        return terminal, published

    async def forward(
        self, agent: ScriptedAgent, decide: DecisionProvider | None = None
    ) -> Terminal:
        records = self.ledger.read()
        completed = {
            event.step: event.data["result"]
            for event in records
            if event.kind == "result" and event.step in self.plan.steps
        }
        abort = next((event for event in records if event.kind == "abort_intent"), None)
        if abort:
            return await self.policy.on_failure(
                self, abort.step, Rejected(abort.data["reason"]), completed
            )
        pending = {event.step for event in records if event.kind == "intent"} - completed.keys()
        for step in self.plan.steps:
            if step in completed:
                continue
            if step == "stock" and any(event.kind == "intent" for event in records):
                continue
            if step == self.workflow.pivot and agent.withdraw_before_capture:
                return await self.policy.on_failure(
                    self, "pre_capture", Rejected("Scripted order withdrawal"), completed
                )
            if decide is not None and step not in pending:
                can_abort = self.workflow.pivot not in completed
                candidate = await decide(step, tuple(completed), can_abort, bool(records))
                if candidate == "abort" and can_abort:
                    return await self.policy.on_failure(
                        self, "model_withdrawal", Rejected("Model requested withdrawal"), completed
                    )
            try:
                call = Call(order=self.plan.order)
                if step == "stock":
                    result = await self.policy.delivery.deliver(self.link, step, call)
                    if isinstance(call.order, Order) and result["available"] < call.order.quantity:
                        raise Rejected("Insufficient stock")
                    continue
                if step == "capture":
                    call = Call(
                        order=call.order, target=completed["authorize"]["effect"]["receipt"]
                    )
                completed[step] = await self.effect(step, call)
            except (Rejected, Unsettled) as exc:
                return await self.policy.on_failure(self, step, exc, completed)
        return Terminal(outcome="success")
