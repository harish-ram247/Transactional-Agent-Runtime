"""One-shot faults addressed by logical step and boundary."""

import os
import random
from typing import Literal

from .domain import TOOLS, WORKFLOWS, Call, StrictModel, Workflow
from .mcp_tools import ToolClient, TransportError
from .storage import Rejected, SqlLog

CRASH_EXIT = 86
FaultKind = Literal["before", "after", "permanent", "duplicate", "crash", "false_success"]


class Fault(StrictModel):
    kind: FaultKind
    step: str
    boundary: str = "call"

    @property
    def id(self) -> str:
        return f"{self.kind}:{self.step}:{self.boundary}"


def matrix(workflow: Workflow = WORKFLOWS["order"]) -> tuple[Fault, ...]:
    result: list[Fault] = []
    for step in workflow.steps:
        if not TOOLS[step].side_effect:
            result.extend(Fault(kind=kind, step=step) for kind in ("before", "permanent"))
            continue
        result.extend(
            Fault(kind=kind, step=step) for kind in ("before", "after", "permanent", "duplicate")
        )
        result.extend(
            Fault(kind="crash", step=step, boundary=point)
            for point in ("intent", "dispatch", "effect", "result")
        )
    result += [
        Fault(kind="crash", step="claim", boundary="terminal"),
        Fault(kind="false_success", step="claim"),
    ]
    return tuple(result)


def seeded(seed: int, workflow: Workflow = WORKFLOWS["order"]) -> Fault:
    return random.Random(seed).choice(matrix(workflow))


def rollback_matrix(workflow: Workflow = WORKFLOWS["order"]) -> tuple[Fault, ...]:
    result = [Fault(kind="crash", step="abort", boundary="intent")]
    for step in workflow.compensations:
        result.extend(Fault(kind=kind, step=step) for kind in ("before", "after", "permanent"))
        result.extend(
            Fault(kind="crash", step=step, boundary=point)
            for point in ("intent", "dispatch", "effect", "result")
        )
    return tuple(result)


class FaultInjector:
    def __init__(
        self,
        client: ToolClient,
        audit: SqlLog,
        fault: Fault | None,
        additional_faults: tuple[Fault, ...] = (),
    ) -> None:
        self.client = client
        self.audit = audit
        self.faults = ((fault,) if fault else ()) + additional_faults
        self.fired = {event.data["fault_id"] for event in audit.read() if event.kind == "fault"}

    def trigger(self, kind: FaultKind, step: str, boundary: str = "call") -> bool:
        fault = Fault(kind=kind, step=step, boundary=boundary)
        if fault.id in self.fired or fault not in self.faults:
            return False
        self.audit.add("fault", step, fault_id=fault.id)
        self.fired.add(fault.id)
        return True

    def checkpoint(self, step: str, boundary: str) -> None:
        if self.trigger("crash", step, boundary):
            os._exit(CRASH_EXIT)

    async def invoke(self, tool: str, call: Call) -> dict:
        self.audit.add("call", tool, key=call.key, target=call.target)
        try:
            return await self.attempt(tool, call)
        except TransportError as exc:
            self.audit.add("delivery_error", tool, reason=str(exc))
            raise

    async def attempt(self, tool: str, call: Call) -> dict:
        if self.trigger("before", tool):
            raise BeforeEffect("Injected failure before dispatch")
        if self.trigger("permanent", tool):
            raise Rejected("Injected permanent failure before effect")
        result = await self.dispatch(tool, call)
        if self.trigger("after", tool):
            raise TransportError("Injected timeout after service commit")
        if self.trigger("duplicate", tool):
            self.audit.add("duplicate", tool)
            self.audit.add("call", tool, key=call.key, target=call.target)
            await self.dispatch(tool, call)
        return result

    async def dispatch(self, tool: str, call: Call) -> dict:
        result = await self.client.invoke(tool, call)
        if "effect" in result:
            self.audit.add("effect_response", tool, receipt=result["effect"]["receipt"])
        return result

    async def lookup(self, tool: str, key: str) -> dict | None:
        self.audit.add("lookup", tool, key=key)
        effect = await self.client.lookup(tool, key)
        if effect is None:
            return None
        self.audit.add("effect_reconciled", tool, receipt=effect.receipt)
        return {"effect": effect.model_dump(mode="json")}


class BeforeEffect(TransportError):
    """The injected fault is known to precede dispatch."""
