"""SQLite service state and append-only execution records."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from time import monotonic_ns
from typing import Any
from uuid import uuid4

from pydantic import Field

from .domain import SERVICES, Call, Effect, Order, StrictModel


@contextmanager
def database(path: Path, *, readonly: bool = False) -> Iterator[sqlite3.Connection]:
    target = f"{path.resolve().as_uri()}?mode=ro" if readonly else str(path)
    conn = sqlite3.connect(target, uri=readonly)
    conn.row_factory = sqlite3.Row
    try:
        if not readonly:
            conn.execute("PRAGMA synchronous=FULL")
        with conn:
            yield conn
    finally:
        conn.close()


class Rejected(Exception):
    """A service rejected a call without applying the effect."""


class ServiceCommit(StrictModel):
    service: str
    sequence: int
    clock_ns: int
    effect: Effect


class ServiceStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        with database(path) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS effects (
                    sequence INTEGER PRIMARY KEY,
                    action TEXT NOT NULL,
                    order_id TEXT NOT NULL,
                    key TEXT UNIQUE,
                    receipt TEXT NOT NULL UNIQUE,
                    target TEXT,
                    payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS effects_order ON effects(order_id, action);
                CREATE TABLE IF NOT EXISTS service_commits (
                    sequence INTEGER PRIMARY KEY,
                    clock_ns INTEGER NOT NULL,
                    payload TEXT NOT NULL
                );
            """)

    def lookup(self, key: str) -> Effect | None:
        with database(self.path, readonly=True) as conn:
            row = conn.execute("SELECT payload FROM effects WHERE key = ?", (key,)).fetchone()
        return Effect.model_validate_json(row[0]) if row else None

    def stock(self) -> int:
        with database(self.path, readonly=True) as conn:
            return available_stock(conn)

    def apply(self, action: str, call: Call) -> Effect:
        with database(self.path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            if call.key is not None:
                previous = conn.execute(
                    "SELECT payload FROM effects WHERE key = ?", (call.key,)
                ).fetchone()
                if previous:
                    effect = Effect.model_validate_json(previous[0])
                    if (effect.action, effect.order, effect.target) != (
                        action,
                        call.order,
                        call.target,
                    ):
                        raise Rejected("Idempotency key is bound to different call arguments")
                    return effect

            if action == "reserve":
                if not isinstance(call.order, Order) or available_stock(conn) < call.order.quantity:
                    raise Rejected("Insufficient stock")
            if action in ("commit_account", "restore_profile", "restore_contact"):
                check_account(conn, action, call)
            check_target(conn, action, call)
            effect = Effect(
                action=action,
                order=call.order,
                key=call.key,
                receipt=uuid4().hex,
                target=call.target,
            )
            conn.execute(
                "INSERT INTO effects(action, order_id, key, receipt, target, payload)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (
                    action,
                    call.order.order_id,
                    call.key,
                    effect.receipt,
                    call.target,
                    effect.model_dump_json(),
                ),
            )
            conn.execute(
                "INSERT INTO service_commits(clock_ns,payload) VALUES (?,?)",
                (monotonic_ns(), effect.model_dump_json()),
            )
            return effect


def available_stock(conn: sqlite3.Connection) -> int:
    reservations = conn.execute("""
        SELECT payload FROM effects AS reservation
        WHERE action = 'reserve' AND NOT EXISTS (
            SELECT 1 FROM effects WHERE action = 'release' AND target = reservation.receipt
        )
    """)
    orders = (Effect.model_validate_json(row[0]).order for row in reservations)
    return 100 - sum(order.quantity for order in orders if isinstance(order, Order))


TARGETS = {
    "release": "reserve",
    "void": "authorize",
    "cancel": "ship",
    "capture": "authorize",
    "cancel_flight": "flight",
    "cancel_hotel": "hotel",
    "restore_profile": "profile",
    "restore_contact": "contact",
}


def check_target(conn: sqlite3.Connection, action: str, call: Call) -> None:
    expected = TARGETS.get(action)
    if expected is None:
        if call.target is not None:
            raise Rejected(f"{action} does not accept a target")
        return
    row = conn.execute(
        "SELECT payload FROM effects WHERE receipt = ? AND action = ?", (call.target, expected)
    ).fetchone()
    if row is None or Effect.model_validate_json(row[0]).order != call.order:
        raise Rejected(f"{action} requires a matching {expected} receipt")
    forbidden = {"capture": "void", "void": "capture"}.get(action)
    if (
        forbidden
        and conn.execute(
            "SELECT 1 FROM effects WHERE target = ? AND action = ?", (call.target, forbidden)
        ).fetchone()
    ):
        raise Rejected(f"{action} is incompatible with an existing {forbidden}")


def check_account(conn: sqlite3.Connection, action: str, call: Call) -> None:
    active = {
        row["action"]
        for row in conn.execute(
            """
            SELECT update_effect.action, update_effect.payload
            FROM effects AS update_effect
            WHERE update_effect.order_id = ?
            AND NOT EXISTS (SELECT 1 FROM effects AS undo WHERE undo.target = update_effect.receipt)
            """,
            (call.order.order_id,),
        )
        if Effect.model_validate_json(row["payload"]).order == call.order
    }
    if action == "commit_account" and not {"profile", "contact"} <= active:
        raise Rejected("Account commit requires both active changes")
    if action != "commit_account" and "commit_account" in active:
        raise Rejected("Committed account changes cannot be restored by this workflow")


def snapshot(root: Path, services: tuple[str, ...] = SERVICES) -> dict[str, list[Effect]]:
    result: dict[str, list[Effect]] = {}
    for service in services:
        with database(root / f"{service}.sqlite", readonly=True) as conn:
            result[service] = [
                Effect.model_validate_json(row[0])
                for row in conn.execute("SELECT payload FROM effects ORDER BY sequence")
            ]
    return result


def service_audit(root: Path, services: tuple[str, ...]) -> list[ServiceCommit]:
    commits: list[ServiceCommit] = []
    for service in services:
        with database(root / f"{service}.sqlite", readonly=True) as conn:
            commits.extend(
                ServiceCommit(
                    service=service,
                    sequence=row[0],
                    clock_ns=row[1],
                    effect=Effect.model_validate_json(row[2]),
                )
                for row in conn.execute(
                    "SELECT sequence, clock_ns, payload FROM service_commits ORDER BY sequence"
                )
            )
    return commits


class Event(StrictModel):
    seq: int = Field(ge=1)
    kind: str
    step: str = ""
    data: dict[str, Any] = Field(default_factory=dict)


def read_events(path: Path) -> list[Event]:
    if not path.is_file():
        return []
    with database(path, readonly=True) as conn:
        return [
            Event(seq=row[0], kind=row[1], step=row[2], data=json.loads(row[3]))
            for row in conn.execute("SELECT seq, kind, step, data FROM events ORDER BY seq")
        ]


class SqlLog:
    def __init__(self, path: Path) -> None:
        self.path = path
        with database(path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS events (
                    seq INTEGER PRIMARY KEY,
                    kind TEXT NOT NULL,
                    step TEXT NOT NULL,
                    data TEXT NOT NULL
                )
            """)

    def add(self, kind: str, step: str = "", **data: Any) -> None:
        with database(self.path) as conn:
            conn.execute(
                "INSERT INTO events(kind, step, data) VALUES (?, ?, ?)",
                (kind, step, json.dumps(data, sort_keys=True)),
            )

    def read(self) -> list[Event]:
        return read_events(self.path)


class MemoryLog:
    def __init__(self) -> None:
        self.events: list[Event] = []

    def add(self, kind: str, step: str = "", **data: Any) -> None:
        self.events.append(Event(seq=len(self.events) + 1, kind=kind, step=step, data=data))

    def read(self) -> list[Event]:
        return self.events.copy()
