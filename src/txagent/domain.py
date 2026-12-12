"""Workflow schema, tool capabilities, and stable operation identity."""

import hashlib
import json
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Order(StrictModel):
    order_id: str = Field(min_length=1, max_length=100)
    sku: Literal["demo"] = "demo"
    quantity: int = Field(default=1, ge=1, le=100)
    amount: int = Field(default=1000, gt=0)


class Trip(StrictModel):
    order_id: str = Field(min_length=1, max_length=100)
    destination: str = Field(default="demo-city", min_length=1, max_length=100)
    amount: int = Field(default=25000, gt=0)


class AccountChange(StrictModel):
    order_id: str = Field(min_length=1, max_length=100)
    display_name: str = Field(default="Demo User", min_length=1, max_length=100)
    contact: str = Field(default="demo@example.test", min_length=1, max_length=254)


RequestData = Order | Trip | AccountChange


class Phase(StrEnum):
    READ = "read"
    WORK = "compensable"
    PIVOT = "pivot"
    AFTER = "post_commit"
    UNDO = "compensation"


@dataclass(frozen=True)
class ToolSpec:
    service: str
    phase: Phase
    side_effect: bool
    idempotent_by_key: bool
    status_lookup: str | None = None
    undo: str | None = None


TOOLS = {
    "stock": ToolSpec("inventory", Phase.READ, False, False),
    "reserve": ToolSpec("inventory", Phase.WORK, True, True, "inventory_status", "release"),
    "authorize": ToolSpec("payments", Phase.WORK, True, True, "payments_status", "void"),
    "ship": ToolSpec("shipping", Phase.WORK, True, True, "shipping_status", "cancel"),
    "capture": ToolSpec("payments", Phase.PIVOT, True, True, "payments_status"),
    "notify": ToolSpec("notifications", Phase.AFTER, True, True, "notifications_status"),
    "release": ToolSpec("inventory", Phase.UNDO, True, True, "inventory_status"),
    "void": ToolSpec("payments", Phase.UNDO, True, True, "payments_status"),
    "cancel": ToolSpec("shipping", Phase.UNDO, True, True, "shipping_status"),
    "flight": ToolSpec("travel", Phase.WORK, True, True, "travel_status", "cancel_flight"),
    "hotel": ToolSpec("travel", Phase.WORK, True, True, "travel_status", "cancel_hotel"),
    "cancel_flight": ToolSpec("travel", Phase.UNDO, True, True, "travel_status"),
    "cancel_hotel": ToolSpec("travel", Phase.UNDO, True, True, "travel_status"),
    "profile": ToolSpec("accounts", Phase.WORK, True, True, "accounts_status", "restore_profile"),
    "contact": ToolSpec("accounts", Phase.WORK, True, True, "accounts_status", "restore_contact"),
    "restore_profile": ToolSpec("accounts", Phase.UNDO, True, True, "accounts_status"),
    "restore_contact": ToolSpec("accounts", Phase.UNDO, True, True, "accounts_status"),
    "commit_account": ToolSpec("accounts", Phase.PIVOT, True, True, "accounts_status"),
}
WORKFLOW = ("stock", "reserve", "authorize", "ship", "capture", "notify")
WORKFLOW_VERSION = "order-fulfilment/v1"


@dataclass(frozen=True)
class Workflow:
    version: str
    request_type: type[Order] | type[Trip] | type[AccountChange]
    steps: tuple[str, ...]

    @property
    def writes(self) -> tuple[str, ...]:
        return tuple(step for step in self.steps if TOOLS[step].side_effect)

    @property
    def services(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(TOOLS[step].service for step in self.steps))

    @property
    def pivot(self) -> str:
        return next(step for step in self.steps if TOOLS[step].phase == Phase.PIVOT)

    @property
    def compensations(self) -> tuple[str, ...]:
        return tuple(undo for step in reversed(self.steps) if (undo := TOOLS[step].undo))


WORKFLOWS = {
    "order": Workflow(WORKFLOW_VERSION, Order, WORKFLOW),
    "trip": Workflow(
        "trip-booking/v1", Trip, ("flight", "hotel", "authorize", "capture", "notify")
    ),
    "account": Workflow(
        "account-change/v1", AccountChange, ("profile", "contact", "commit_account", "notify")
    ),
}
SERVICES = WORKFLOWS["order"].services
ALL_SERVICES = tuple(dict.fromkeys(service for w in WORKFLOWS.values() for service in w.services))


def workflow_for(request: RequestData) -> Workflow:
    return next(w for w in WORKFLOWS.values() if type(request) is w.request_type)


class Plan(StrictModel):
    order: RequestData
    steps: tuple[str, ...]

    def validate_workflow(self) -> None:
        allowed = {Phase.READ: 0, Phase.WORK: 1, Phase.PIVOT: 2, Phase.AFTER: 3}
        if any(step not in TOOLS or TOOLS[step].phase not in allowed for step in self.steps):
            raise ValueError("Plan contains an unknown or disallowed tool")
        phases = [allowed[TOOLS[step].phase] for step in self.steps]
        if phases != sorted(phases) or phases.count(2) != 1:
            raise ValueError(
                "Plan must order reads, compensable writes, one pivot, and notification"
            )
        if self.steps != workflow_for(self.order).steps:
            raise ValueError("Workflow requires each step in its defined position")


class Call(StrictModel):
    order: RequestData
    key: str | None = Field(default=None, min_length=1)
    target: str | None = Field(default=None, min_length=1)


class Effect(StrictModel):
    action: str
    order: RequestData
    receipt: str
    key: str | None
    target: str | None


def operation_key(transaction: str, tool: str, call: Call) -> str:
    payload = [
        workflow_for(call.order).version,
        transaction,
        tool,
        call.model_dump(exclude={"key"}),
    ]
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


class ScriptedAgent:
    def __init__(self, withdraw_before_capture: bool = False) -> None:
        self.withdraw_before_capture = withdraw_before_capture

    def propose(self, order: RequestData) -> Plan:
        return Plan(order=order, steps=workflow_for(order).steps)

    def claim(self, outcome: str, premature: bool = False) -> str:
        return "success" if premature else outcome
