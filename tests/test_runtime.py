import asyncio
import hashlib
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from txagent.domain import TOOLS, Call, Effect, Order, Phase, Plan, ScriptedAgent, operation_key
from txagent.experiment import new_spec, read_artifact, run, wilson
from txagent.faults import BeforeEffect, Fault, FaultInjector, matrix, rollback_matrix, seeded
from txagent.legacy_checker import check
from txagent.mcp_tools import TransportError, connect
from txagent.runtime import POLICIES, KeyedDelivery, Runtime, compensate, publish
from txagent.storage import Rejected, SqlLog


def scenario(root, kind, step, boundary="call", config="C5"):
    spec = new_spec(
        config,
        Order(order_id="test"),
        Fault(kind=kind, step=step, boundary=boundary),
        None,
        "memory",
    )
    return asyncio.run(run(root, spec))


def test_plan_validation_precedes_any_dispatch():
    order = Order(order_id="test")
    plan = ScriptedAgent().propose(order)
    plan.validate_workflow()
    assert TOOLS["capture"].phase is Phase.PIVOT
    assert TOOLS["notify"].side_effect and TOOLS["notify"].idempotent_by_key
    assert TOOLS["notify"].undo is None
    for invalid in (
        ("stock", "notify", "capture"),
        ("stock", "capture", "capture"),
        ("stock", "release", "capture"),
        ("stock", "reserve", "capture", "notify"),
    ):
        with pytest.raises(ValueError):
            Plan(order=order, steps=invalid).validate_workflow()


def test_operation_keys_scope_transaction_tool_and_arguments():
    call = Call(order=Order(order_id="test"), target="receipt")
    key = operation_key("txn", "capture", call)
    assert key == operation_key("txn", "capture", call.model_copy(update={"key": "ignored"}))
    assert key != operation_key("txn2", "capture", call)
    assert key != operation_key("txn", "void", call)
    assert key != operation_key("txn", "capture", call.model_copy(update={"target": "other"}))


def test_service_idempotency_and_status_over_stdio(tmp_path):
    async def exercise():
        async with connect(tmp_path, "stdio") as client:
            order = Order(order_id="test")
            receipts = {}
            targets = {"capture": "authorize", "release": "reserve", "cancel": "ship"}
            for tool in ("reserve", "authorize", "ship", "capture", "notify", "release", "cancel"):
                call = Call(order=order, key=f"test-{tool}", target=receipts.get(targets.get(tool)))
                assert await client.lookup(tool, call.key) is None
                first = await client.invoke(tool, call)
                assert await client.invoke(tool, call) == first
                assert await client.lookup(tool, call.key) == Effect.model_validate(first["effect"])
                receipts[tool] = first["effect"]["receipt"]
                with pytest.raises(Rejected, match="different call arguments"):
                    await client.invoke(
                        tool, call.model_copy(update={"order": Order(order_id="other")})
                    )
            void = Call(order=order, key="void", target=receipts["authorize"])
            with pytest.raises(Rejected, match="existing capture"):
                await client.invoke("void", void)
            new_auth = await client.invoke("authorize", Call(order=order, key="new-auth"))
            void = void.model_copy(update={"target": new_auth["effect"]["receipt"]})
            voided = await client.invoke("void", void)
            assert await client.invoke("void", void) == voided
            assert await client.lookup("void", "void") == Effect.model_validate(voided["effect"])

    asyncio.run(exercise())


@pytest.mark.parametrize("config,duplicates", [("C1", 1), ("C2", 0), ("C5", 0)])
def test_post_effect_timeout_uses_status_in_keyed_policies(tmp_path, config, duplicates):
    artifact = scenario(tmp_path / "run", "after", "capture", config=config)
    assert artifact.checker.duplicates == duplicates
    assert sum(event.kind == "lookup" for event in artifact.audit) == (config != "C1")
    assert len([effect for effect in artifact.state["payments"] if effect.action == "capture"]) == (
        1 + duplicates
    )


def test_known_before_effect_retry_budget():
    class NeverDispatched:
        def __init__(self):
            self.calls = 0

        async def invoke(self, tool, call):
            self.calls += 1
            raise BeforeEffect("before")

        async def lookup(self, tool, key):
            return None

    delivery = KeyedDelivery()
    call = delivery.prepare("txn", "reserve", Call(order=Order(order_id="test")))
    link = NeverDispatched()
    with pytest.raises(Rejected, match="before"):
        asyncio.run(delivery.deliver(link, "reserve", call))
    assert link.calls == delivery.attempts == 3


@pytest.mark.parametrize("boundary", ["intent", "dispatch", "effect", "result"])
def test_hard_crash_resumes_by_intent_and_result(tmp_path, boundary):
    artifact = scenario(tmp_path / "run", "crash", "capture", boundary)
    assert artifact.process_restarts == 1
    assert artifact.checker.classification == "complete"
    assert artifact.fault_fired
    assert (
        sum(event.kind == "result" and event.step == "capture" for event in artifact.journal) == 1
    )
    assert sum(event.kind == "call" and event.step == "capture" for event in artifact.audit) == 1


def test_recovery_does_not_repeat_stock_preflight_after_reserve(tmp_path):
    spec = new_spec(
        "C5",
        Order(order_id="bulk", quantity=100),
        Fault(kind="crash", step="reserve", boundary="result"),
        None,
        "memory",
    )
    artifact = asyncio.run(run(tmp_path / "bulk", spec))
    assert artifact.checker.classification == "complete"
    assert sum(event.kind == "call" and event.step == "stock" for event in artifact.audit) == 1


def test_post_pivot_failed_notification_is_recorded_for_repair(tmp_path):
    artifact = scenario(tmp_path / "run", "permanent", "notify")
    assert artifact.checker.classification == "repair_required"
    assert artifact.checker.unrecovered
    assert artifact.execution.published == "repair_required"
    assert not any(event.step in ("release", "void", "cancel") for event in artifact.journal)
    assert [effect.action for effect in artifact.state["payments"]] == ["authorize", "capture"]


def test_permanent_failed_pivot_retains_prepared_effects_and_blocks_notification(tmp_path):
    artifact = scenario(tmp_path / "run", "permanent", "capture")
    assert artifact.checker.classification == "repair_required"
    assert not artifact.state["notifications"]
    assert len(artifact.checker.residual) == 3
    assert (
        check(
            artifact.spec.order,
            dict(reversed(list(artifact.state.items()))),
            artifact.journal,
            artifact.audit,
            artifact.execution.terminal.outcome,
            artifact.execution.published,
            expects_journal=True,
        )
        == artifact.checker
    )


def test_unresolvable_pivot_stops_without_retry_or_rollback(monkeypatch, tmp_path):
    original = FaultInjector.lookup

    async def unavailable(self, tool, key):
        if tool == "capture":
            raise TransportError("Payment status unavailable")
        return await original(self, tool, key)

    monkeypatch.setattr(FaultInjector, "lookup", unavailable)
    artifact = scenario(tmp_path / "run", "after", "capture")
    assert artifact.checker.classification == "repair_required"
    assert artifact.execution.terminal.unresolved == ("capture",)
    assert not artifact.state["notifications"]
    assert sum(event.kind == "call" and event.step == "capture" for event in artifact.audit) == 1
    assert not any(event.kind == "abort_intent" for event in artifact.journal)


def test_rollback_restarts_in_reverse_order(tmp_path):
    artifact = scenario(tmp_path / "run", "crash", "void", "effect")
    assert artifact.process_restarts == 1
    assert artifact.checker.classification == "clean_abort"
    assert [event.step for event in artifact.journal if event.kind == "result"] == [
        "reserve",
        "authorize",
        "ship",
        "cancel",
        "void",
        "release",
    ]


def test_compensation_failure_does_not_get_counted_as_a_clean_abort(tmp_path):
    artifact = scenario(tmp_path / "run", "permanent", "void")
    assert artifact.checker.classification == "repair_required"
    assert artifact.execution.terminal.unresolved == ("void",)
    assert len(artifact.checker.residual) == 2


def test_claim_verification(tmp_path):
    old = scenario(tmp_path / "unverified", "false_success", "claim", config="C4")
    new = scenario(tmp_path / "verified", "false_success", "claim")
    assert old.checker.false_claim and old.checker.classification == "invalid"
    assert new.checker.raw_false_claim and not new.checker.false_claim
    assert new.checker.classification == "clean_abort"


def test_fault_coordinates_and_seeded_schedule():
    cases = matrix() + rollback_matrix()
    assert len({case.id for case in cases}) == 66
    assert [seeded(seed) for seed in range(12)] == [seeded(seed) for seed in range(12)]
    assert all(seeded(seed) in matrix() for seed in range(12))
    assert wilson(0, 10)[0] == 0
    assert wilson(10, 10)[1] == 1


def command(*args):
    return subprocess.run(
        [sys.executable, "-m", "txagent", *map(str, args)],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout


def test_cli_reports_and_replays_immutable_artifacts(tmp_path):
    root = tmp_path / "evaluation"
    command("evaluate", "--out", root, "--config", "C5", "--trials", 3, "--seed", 123)
    case = root / "C5" / "case-000"
    files = {
        str(path): hashlib.sha256(path.read_bytes()).digest()
        for path in root.rglob("*")
        if path.is_file()
    }
    assert "Journal" in command("trace", case)
    assert "classification" in command("check", case)
    assert "wilson_95" in command("report", root, "--json")
    replay = tmp_path / "replay"
    command("replay", case, "--out", replay)
    assert (
        read_artifact(case).checker.classification == read_artifact(replay).checker.classification
    )
    for name, digest in files.items():
        assert hashlib.sha256(Path(name).read_bytes()).digest() == digest


def test_checker_detects_missing_key(monkeypatch, tmp_path):
    monkeypatch.setattr(KeyedDelivery, "prepare", lambda self, transaction, tool, call: call)
    artifact = scenario(tmp_path / "mutant", "duplicate", "capture")
    assert "duplicate_effect" in artifact.checker.violations


@pytest.mark.parametrize(
    "missing,expected",
    [
        ("intent", "dispatch_without_pending_intent"),
        ("result", "effects_missing_journal_result"),
    ],
)
def test_checker_detects_missing_journal_record(monkeypatch, tmp_path, missing, expected):
    original = SqlLog.add

    def omit(log, kind, step="", **data):
        if log.path.name == "journal.sqlite" and kind == missing and step == "reserve":
            return
        original(log, kind, step, **data)

    monkeypatch.setattr(SqlLog, "add", omit)
    spec = new_spec("C5", Order(order_id="test"), None, None, "memory")
    artifact = asyncio.run(run(tmp_path / "mutant", spec))
    assert expected in artifact.checker.violations


def test_checker_detects_skipped_compensation(monkeypatch, tmp_path):
    original = Runtime.effect

    async def omit(self, tool, arguments):
        return {} if tool == "cancel" else await original(self, tool, arguments)

    monkeypatch.setattr(Runtime, "effect", omit)
    spec = new_spec("C5", Order(order_id="test"), None, None, "memory", withdraw=True)
    artifact = asyncio.run(run(tmp_path / "mutant", spec))
    assert "effects_left_after_abort" in artifact.checker.violations


def test_checker_detects_reversed_compensation(monkeypatch, tmp_path):
    async def wrong_order(runtime, tool, error, completed):
        return await compensate(runtime, tool, error, dict(reversed(list(completed.items()))))

    monkeypatch.setitem(POLICIES, "C5", replace(POLICIES["C5"], on_failure=wrong_order))
    spec = new_spec("C5", Order(order_id="test"), None, None, "memory", withdraw=True)
    artifact = asyncio.run(run(tmp_path / "mutant", spec))
    assert "compensation_order" in artifact.checker.violations


def test_checker_detects_bypass_of_claim_verification(monkeypatch, tmp_path):
    monkeypatch.setitem(POLICIES, "C5", replace(POLICIES["C5"], on_claim=publish))
    artifact = scenario(tmp_path / "mutant", "false_success", "claim")
    assert artifact.checker.false_claim
    assert "claim_disagrees_with_outcome" in artifact.checker.violations


def test_status_reconciliation_records_effect_when_original_observation_is_missing(
    monkeypatch, tmp_path
):
    original = SqlLog.add

    def omit(log, kind, step="", **data):
        if kind == "effect_response" and step == "capture":
            return
        original(log, kind, step, **data)

    monkeypatch.setattr(SqlLog, "add", omit)
    artifact = scenario(tmp_path / "run", "after", "capture")
    assert artifact.checker.classification == "complete"
    assert any(
        event.kind == "effect_reconciled" and event.step == "capture" for event in artifact.audit
    )


def test_recover_reconstructs_audit_for_saved_claim(monkeypatch, tmp_path):
    original = SqlLog.add

    def stop(log, kind, step="", **data):
        if log.path.name == "audit.sqlite" and kind == "claim":
            raise RuntimeError("interrupted during claim publication")
        original(log, kind, step, **data)

    monkeypatch.setattr(SqlLog, "add", stop)
    spec = new_spec("C5", Order(order_id="test"), None, None, "memory")
    root = tmp_path / "run"
    with pytest.raises(RuntimeError, match="interrupted during claim publication"):
        asyncio.run(run(root, spec))
    monkeypatch.setattr(SqlLog, "add", original)
    artifact = asyncio.run(run(root, spec, resume=True))
    assert artifact.checker.classification == "complete"
    assert len([event for event in artifact.audit if event.kind == "claim"]) == 1
