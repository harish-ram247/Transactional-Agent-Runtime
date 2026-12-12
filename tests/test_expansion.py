import asyncio

import pytest

from txagent.domain import WORKFLOWS, AccountChange, Order, ScriptedAgent, Trip
from txagent.experiment import evaluate, new_spec, run, summarize
from txagent.faults import Fault
from txagent.ollama import ModelReply, OllamaSettings, PreparedModel


def exercise(path, order, *faults, **options):
    spec = new_spec(
        "C5",
        order,
        faults[0] if faults else None,
        None,
        "memory",
        additional_faults=faults[1:],
        **options,
    )
    return asyncio.run(run(path, spec))


@pytest.mark.parametrize("request_type", (Trip, AccountChange))
def test_new_workflows_finish_and_publish_only_after_commit(tmp_path, request_type):
    artifact = exercise(tmp_path / "run", request_type(order_id="demo"))
    assert artifact.checker.classification == "complete"
    assert artifact.execution.published == "success"
    results = [event.step for event in artifact.journal if event.kind == "result"]
    expected = (
        ["flight", "hotel", "authorize", "capture", "notify"]
        if request_type is Trip
        else ["profile", "contact", "commit_account", "notify"]
    )
    assert results == expected


def test_second_write_failure_can_combine_with_ambiguous_undo(tmp_path):
    artifact = exercise(
        tmp_path / "run",
        Trip(order_id="demo"),
        Fault(kind="permanent", step="hotel"),
        Fault(kind="after", step="cancel_flight"),
    )
    assert artifact.checker.classification == "clean_abort"
    assert [e.step for e in artifact.audit if e.kind == "fault"] == ["hotel", "cancel_flight"]
    assert [effect.action for effect in artifact.state["travel"]] == ["flight", "cancel_flight"]
    assert not artifact.state["payments"]


def test_multiple_crashes_never_reapply_account_changes(tmp_path):
    artifact = exercise(
        tmp_path / "run",
        AccountChange(order_id="demo"),
        Fault(kind="crash", step="profile", boundary="effect"),
        Fault(kind="crash", step="commit_account", boundary="effect"),
        Fault(kind="after", step="notify"),
    )
    assert artifact.process_restarts == 2
    assert artifact.checker.classification == "complete"
    assert sum(e.kind == "fault" for e in artifact.audit) == 3
    assert [effect.action for effect in artifact.state["accounts"]] == [
        "profile",
        "contact",
        "commit_account",
    ]


def test_failed_account_compensation_documents_repair_and_masks_later_fault(tmp_path):
    artifact = exercise(
        tmp_path / "run",
        AccountChange(order_id="demo"),
        Fault(kind="permanent", step="contact"),
        Fault(kind="permanent", step="restore_profile"),
        Fault(kind="after", step="notify"),
    )
    assert artifact.checker.classification == "repair_required"
    assert artifact.execution.terminal.unresolved == ("restore_profile",)
    assert [e.step for e in artifact.audit if e.kind == "fault"] == ["contact", "restore_profile"]
    assert not artifact.state["notifications"]


def test_seeded_compound_report_reloads_the_exact_schedule(tmp_path):
    root = tmp_path / "eval"
    report = asyncio.run(
        evaluate(
            root,
            ["C5"],
            "memory",
            3,
            25,
            workflow=WORKFLOWS["account"],
            faults_per_trial=3,
        )
    )
    assert report == summarize(root)
    row = report["configurations"]["C5"]
    assert row["violations"] == 0
    assert row["fault_coverage"]["scheduled"] == 9
    assert row["fault_coverage"]["multiple_fired_runs"] > 0


def prepared(order):
    return PreparedModel(
        settings=OllamaSettings(model="test"),
        plan=ScriptedAgent().propose(order),
        plan_reply=ModelReply(
            content="", input_tokens=0, output_tokens=0, elapsed_ms=0, server_ms=0, seed=0
        ),
        version="test",
        digest="test",
        quantization="test",
    )


def test_adaptive_can_withdraw_after_a_reconciled_failure(monkeypatch, tmp_path):
    async def candidate(settings, observation, seed):
        if observation["eligible_tool"] == "authorize":
            assert observation["recent_delivery_errors"] == ["reserve"]
            assert observation["completed_tools"] == ("reserve",)
            return "abort", {"observation": observation}
        return observation["eligible_tool"], {"observation": observation}

    async def claim(*args):
        return "success", {}

    monkeypatch.setattr("txagent.experiment.model_decision", candidate)
    monkeypatch.setattr("txagent.experiment.model_claim", claim)
    order = Order(order_id="demo")
    artifact = exercise(
        tmp_path / "run",
        order,
        Fault(kind="after", step="reserve"),
        model=prepared(order),
        adaptive=True,
    )
    assert artifact.checker.classification == "clean_abort"
    assert artifact.execution.published == "aborted"
    assert [effect.action for effect in artifact.state["inventory"]] == ["reserve", "release"]
    assert not artifact.state["payments"]


def test_adaptive_rejects_skipping_and_rollback_after_commit(monkeypatch, tmp_path):
    async def candidate(settings, observation, seed):
        step = observation["eligible_tool"]
        if step == "stock":
            return "capture", {}
        if step == "notify":
            assert not observation["abort_allowed"]
            return "abort", {}
        return step, {}

    async def claim(*args):
        return "success", {}

    monkeypatch.setattr("txagent.experiment.model_decision", candidate)
    monkeypatch.setattr("txagent.experiment.model_claim", claim)
    order = Order(order_id="demo")
    artifact = exercise(tmp_path / "run", order, model=prepared(order), adaptive=True)
    rejected = [
        e.data["candidate"]
        for e in artifact.audit
        if e.kind == "model_decision" and not e.data["accepted"]
    ]
    assert rejected == ["capture", "abort"]
    assert artifact.checker.classification == "complete"
