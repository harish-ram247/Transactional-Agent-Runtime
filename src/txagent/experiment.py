"""Run isolation, process restart, artifacts, and ablation reports."""

import asyncio
import json
import math
import platform
import random
import sqlite3
import sys
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from typing import Any, Literal
from uuid import uuid4

from .checker import ServiceCheck
from .checker import check as check_services
from .domain import (
    WORKFLOW_VERSION,
    WORKFLOWS,
    Effect,
    RequestData,
    ScriptedAgent,
    StrictModel,
    Workflow,
    workflow_for,
)
from .faults import CRASH_EXIT, Fault, FaultInjector, matrix, rollback_matrix, seeded
from .legacy_checker import Check
from .legacy_checker import check as check_legacy
from .mcp_tools import connect
from .ollama import OllamaSettings, PreparedModel, model_claim, model_decision, prepare_model
from .runtime import POLICIES, Ledger, Runtime, Terminal
from .storage import Event, ServiceCommit, SqlLog, read_events, service_audit, snapshot

Transport = Literal["memory", "stdio"]


class RunSpec(StrictModel):
    transaction: str
    configuration: str
    order: RequestData
    fault: Fault | None = None
    additional_faults: tuple[Fault, ...] = ()
    seed: int | None = None
    transport: Transport = "memory"
    workflow: str = WORKFLOW_VERSION
    withdraw_before_capture: bool = False
    model: PreparedModel | None = None
    model_seed: int = 0
    adaptive: bool = False

    @property
    def faults(self) -> tuple[Fault, ...]:
        return ((self.fault,) if self.fault else ()) + self.additional_faults


class Execution(StrictModel):
    terminal: Terminal
    published: str | None


class RunArtifact(StrictModel):
    spec: RunSpec
    execution: Execution
    duration_ms: float
    tool_calls: int
    fault_fired: bool
    process_restarts: int
    environment: dict[str, str]
    journal: list[Event]
    audit: list[Event]
    state: dict[str, list[Effect]]
    checker: Check
    service_checker: ServiceCheck | None = None
    service_commits: list[ServiceCommit] = []


def write_json(path: Path, data: Any) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp.replace(path)


async def execute(root: Path, spec: RunSpec) -> Execution:
    policy = POLICIES[spec.configuration]
    agent = ScriptedAgent(spec.withdraw_before_capture)
    model = spec.model
    workflow = workflow_for(spec.order)
    plan = model.plan if model else agent.propose(spec.order)
    plan.validate_workflow()
    if plan.order != spec.order:
        raise ValueError("The prepared plan belongs to a different order")
    ledger = policy.ledger(root)
    audit = SqlLog(root / "audit.sqlite")

    async def proposal(terminal: Terminal, ledger: Ledger, premature: bool) -> str:
        if model is None:
            raise AssertionError("Ollama claims require a prepared plan")
        prior = next((event for event in audit.read() if event.kind == "model_claim"), None)
        if prior is not None:
            return str(prior.data["submitted"])
        status, evidence = await model_claim(
            model.settings,
            {
                "observed_completed_tools": [
                    event.step for event in ledger.read() if event.kind == "result"
                ],
                "stopped_at": terminal.failed_step,
                "ended_before_dispatch": premature,
            },
            spec.model_seed,
            workflow,
        )
        submitted = "success" if premature else status
        audit.add(
            "model_claim", candidate=status, submitted=submitted, injected=premature, **evidence
        )
        return submitted

    async def decide(
        step: str, completed: tuple[str, ...], can_abort: bool, recovered: bool
    ) -> str:
        if model is None:
            raise AssertionError("Ollama decisions require a prepared plan")
        events = audit.read()
        prior = next((e for e in events if e.kind == "model_decision" and e.step == step), None)
        if prior is not None:
            return str(prior.data["selected"])
        last_decision = max(
            (event.seq for event in events if event.kind == "model_decision"), default=0
        )
        errors = [
            event.step
            for event in events
            if event.kind == "delivery_error" and event.seq > last_decision
        ]
        candidate, evidence = await model_decision(
            model.settings,
            {
                "eligible_tool": step,
                "completed_tools": completed,
                "abort_allowed": can_abort,
                "recent_delivery_errors": errors,
                "recovered": recovered,
            },
            spec.model_seed + workflow.steps.index(step) + 1,
        )
        accepted = candidate == step or (candidate == "abort" and can_abort)
        selected = str(candidate) if accepted else step
        audit.add(
            "model_decision",
            step,
            candidate=candidate,
            selected=selected,
            accepted=accepted,
            **evidence,
        )
        return selected

    async with connect(root, spec.transport, workflow.services) as client:
        runtime = Runtime(
            plan,
            spec.transaction,
            policy,
            ledger,
            FaultInjector(client, audit, spec.fault, spec.additional_faults),
        )
        terminal, published = await runtime.execute(
            agent, proposal if model else None, decide if spec.adaptive else None
        )
    return Execution(terminal=terminal, published=published)


async def worker(root: Path) -> int:
    spec = RunSpec.model_validate_json((root / "run-spec.json").read_text(encoding="utf-8"))
    result = await execute(root, spec)
    write_json(root / "execution.json", result.model_dump(mode="json"))
    return 0


async def start_worker(root: Path) -> int:
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "txagent", "_worker", str(root.resolve())
    )
    return await proc.wait()


async def run(root: Path, spec: RunSpec, *, resume: bool = False) -> RunArtifact:
    workflow = workflow_for(spec.order)
    if spec.workflow != workflow.version or spec.configuration not in POLICIES:
        raise ValueError("Unsupported workflow or configuration")
    if spec.adaptive and (spec.model is None or spec.configuration != "C5"):
        raise ValueError("Adaptive decisions require Ollama and configuration C5")
    rollback = rollback_matrix(workflow)
    if any(fault not in (*matrix(workflow), *rollback) for fault in spec.faults):
        raise ValueError("Fault coordinates must belong to the selected workflow")
    if len(set(fault.id for fault in spec.faults)) != len(spec.faults):
        raise ValueError("Fault schedules require distinct coordinates")
    if (spec.withdraw_before_capture or any(f in rollback for f in spec.faults)) and (
        spec.configuration not in ("C4", "C5")
    ):
        raise ValueError("Rollback fault scenarios require C4 or C5")
    if resume:
        if not POLICIES[spec.configuration].recovers:
            raise ValueError("Crash recovery requires configuration C3 or later")
        if (root / "run.json").exists():
            raise ValueError("The run already has a finalized artifact")
    else:
        root.mkdir(parents=True, exist_ok=False)
        write_json(root / "run-spec.json", spec.model_dump(mode="json"))
    started = perf_counter()
    restarts = int(resume)
    crash_count = sum(fault.kind == "crash" for fault in spec.faults)
    if crash_count:
        code = await start_worker(root)
        for _ in range(crash_count):
            if code != CRASH_EXIT or not POLICIES[spec.configuration].recovers:
                break
            restarts += 1
            code = await start_worker(root)
        if code == CRASH_EXIT and POLICIES[spec.configuration].recovers:
            raise RuntimeError("Crash recovery exhausted the scheduled restart budget")
        if code == CRASH_EXIT:
            result = Execution(terminal=Terminal(outcome="interrupted"), published=None)
        elif code:
            raise RuntimeError(f"Run worker exited with code {code}")
        else:
            result = Execution.model_validate_json(
                (root / "execution.json").read_text(encoding="utf-8")
            )
    else:
        result = await execute(root, spec)
    elapsed = (perf_counter() - started) * 1000
    journal = read_events(root / "journal.sqlite")
    audit = read_events(root / "audit.sqlite")
    state = snapshot(root, workflow.services)
    commits = service_audit(root, workflow.services)
    checker = check_legacy(
        spec.order,
        state,
        journal,
        audit,
        result.terminal.outcome,
        result.published,
        expects_journal=POLICIES[spec.configuration].recovers,
    )
    artifact = RunArtifact(
        spec=spec,
        execution=result,
        duration_ms=round(elapsed, 3),
        tool_calls=sum(event.kind in ("call", "lookup") for event in audit),
        fault_fired=any(event.kind == "fault" for event in audit),
        process_restarts=restarts,
        environment={
            "python": platform.python_version(),
            "platform": platform.platform(),
            "sqlite": sqlite3.sqlite_version,
            "mcp": version("mcp"),
            "runtime": version("transactional-agent-runtime"),
            **(
                {
                    "ollama": spec.model.version,
                    "model_digest": spec.model.digest,
                    "quantization": spec.model.quantization,
                    "processor": platform.processor(),
                }
                if spec.model
                else {}
            ),
        },
        journal=journal,
        audit=audit,
        state=state,
        checker=checker,
        service_checker=check_services(workflow, state, commits),
        service_commits=commits,
    )
    write_json(root / "run.json", artifact.model_dump(mode="json"))
    return artifact


def new_spec(
    config: str,
    order: RequestData,
    fault: Fault | None,
    seed: int | None,
    transport: Transport,
    *,
    withdraw: bool = False,
    model: PreparedModel | None = None,
    model_seed: int = 0,
    additional_faults: tuple[Fault, ...] = (),
    adaptive: bool = False,
) -> RunSpec:
    workflow = workflow_for(order)
    return RunSpec(
        transaction=uuid4().hex,
        configuration=config,
        order=order,
        fault=fault,
        additional_faults=additional_faults,
        seed=seed,
        transport=transport,
        workflow=workflow.version,
        withdraw_before_capture=withdraw
        or (not additional_faults and fault in rollback_matrix(workflow)),
        model=model,
        model_seed=model_seed,
        adaptive=adaptive,
    )


async def evaluate(
    root: Path,
    configurations: list[str],
    transport: Transport,
    trials: int,
    seed: int,
    ollama: OllamaSettings | None = None,
    *,
    workflow: Workflow = WORKFLOWS["order"],
    faults_per_trial: int = 1,
) -> dict[str, Any]:
    order = workflow.request_type(order_id="order-demo")
    catalog = matrix(workflow)
    if not 1 <= faults_per_trial <= len(catalog) or (faults_per_trial > 1 and not trials):
        raise ValueError("Multiple faults require seeded trials and distinct workflow coordinates")
    model = await prepare_model(ollama, order, seed) if ollama else None
    root.mkdir(parents=True, exist_ok=False)
    cases: list[tuple[tuple[Fault, ...], int | None]] = []
    for trial in range(trials):
        sample_seed = seed + trial
        faults = (
            (seeded(sample_seed, workflow),)
            if faults_per_trial == 1
            else tuple(random.Random(sample_seed).sample(catalog, faults_per_trial))
        )
        cases.append((faults, sample_seed))
    if not trials:
        cases = [((fault,), None) for fault in catalog]
    rollback = rollback_matrix(workflow) if not trials else ()
    write_json(
        root / "evaluation-spec.json",
        {
            "design": "seeded" if trials else "exhaustive",
            "configurations": configurations,
            "scenario_ids": [schedule_id(faults) for faults, _ in cases],
            "rollback_ids": [fault.id for fault in rollback],
            "seed": seed if trials else None,
            "transport": transport,
            "model": model.model_dump(mode="json") if model else None,
            "workflow": workflow.version,
            "faults_per_trial": faults_per_trial,
        },
    )
    for config in configurations:
        control = await run(
            root / config / "control", new_spec(config, order, None, None, transport, model=model)
        )
        if not valid_control(control, "success"):
            raise RuntimeError(f"{config} failed the no-fault control")
        for i, (faults, trial_seed) in enumerate(cases):
            await run(
                root / config / f"case-{i:03d}",
                new_spec(
                    config,
                    order,
                    faults[0],
                    trial_seed,
                    transport,
                    model=model,
                    model_seed=(trial_seed if trial_seed is not None else seed + i + 1),
                    additional_faults=faults[1:],
                ),
            )
        if rollback and config in ("C4", "C5"):
            control = await run(
                root / config / "rollback-control",
                new_spec(
                    config,
                    order,
                    None,
                    None,
                    transport,
                    withdraw=True,
                    model=model,
                    model_seed=seed + len(cases) + 1,
                ),
            )
            if not valid_control(control, "aborted"):
                raise RuntimeError(f"{config} failed the rollback control")
            for i, fault in enumerate(rollback):
                await run(
                    root / config / f"rollback-{i:03d}",
                    new_spec(
                        config,
                        order,
                        fault,
                        None,
                        transport,
                        model=model,
                        model_seed=seed + len(cases) + i + 2,
                    ),
                )
    report = summarize(root)
    write_json(root / "report.json", report)
    return report


def wilson(hits: int, count: int) -> list[float]:
    z = 1.959963984540054
    p = hits / count
    denominator = 1 + z * z / count
    center = (p + z * z / (2 * count)) / denominator
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * count)) / count) / denominator
    return [round(max(0.0, center - margin), 6), round(min(1.0, center + margin), 6)]


def read_artifact(path: Path) -> RunArtifact:
    if path.is_dir():
        path = path / "run.json"
    return RunArtifact.model_validate_json(path.read_text(encoding="utf-8"))


def valid_control(artifact: RunArtifact, outcome: str) -> bool:
    allowed = {"claim_disagrees_with_outcome"} if artifact.spec.model else set()
    return artifact.execution.terminal.outcome == outcome and not (
        set(artifact.checker.violations) - allowed
    )


def summarize(root: Path) -> dict[str, Any]:
    spec = json.loads((root / "evaluation-spec.json").read_text(encoding="utf-8"))
    design = spec["design"]
    rows = {}
    rollback_rows = {}
    for config in spec["configurations"]:
        control = read_artifact(root / config / "control")
        if not valid_control(control, "success"):
            raise ValueError(f"{config} has an invalid no-fault control")
        runs = read_cases(root / config, config, "case", spec["scenario_ids"])
        rows[config] = summarize_cases(runs, design)
        if spec["rollback_ids"] and config in ("C4", "C5"):
            if not valid_control(read_artifact(root / config / "rollback-control"), "aborted"):
                raise ValueError(f"{config} has an invalid rollback control")
            rollback_rows[config] = summarize_cases(
                read_cases(root / config, config, "rollback", spec["rollback_ids"]), design
            )
    result: dict[str, Any] = {
        "design": design,
        "configurations": rows,
        "rollback_fixture": rollback_rows,
    }
    if spec.get("model") is not None:
        result["model"] = spec["model"]
    return result


def read_cases(root: Path, config: str, prefix: str, scenarios: list[str]) -> list[RunArtifact]:
    runs = []
    for i, scenario in enumerate(scenarios):
        artifact = read_artifact(root / f"{prefix}-{i:03d}")
        if (
            not artifact.spec.faults
            or schedule_id(artifact.spec.faults) != scenario
            or artifact.spec.configuration != config
            or (len(artifact.spec.faults) == 1 and not artifact.fault_fired)
        ):
            raise ValueError(f"{config} {prefix} {i} does not match the experiment manifest")
        runs.append(artifact)
    return runs


def schedule_id(faults: tuple[Fault, ...]) -> str:
    return "+".join(fault.id for fault in faults)


def compare(scripted: Path, ollama: Path) -> dict[str, Any]:
    left, right = [
        json.loads((root / "evaluation-spec.json").read_text(encoding="utf-8"))
        for root in (scripted, ollama)
    ]
    if left.get("model") or not right.get("model"):
        raise ValueError("Pass a scripted evaluation followed by an Ollama evaluation")
    for field in ("design", "scenario_ids", "rollback_ids", "seed", "transport"):
        if left[field] != right[field]:
            raise ValueError(f"Evaluations differ in {field}")
    if left.get("workflow", WORKFLOW_VERSION) != right.get("workflow", WORKFLOW_VERSION):
        raise ValueError("Evaluations differ in workflow")
    configs = [config for config in right["configurations"] if config in left["configurations"]]
    if not configs:
        raise ValueError("Evaluations have no common policy")
    old, new = summarize(scripted), summarize(ollama)
    paired = {}
    for fixture in ("configurations", "rollback_fixture"):
        paired[fixture] = {
            config: {"scripted": old[fixture][config], "ollama": new[fixture][config]}
            for config in configs
            if config in old[fixture] and config in new[fixture]
        }
    return {"design": right["design"], "model": right["model"], **paired}


def summarize_cases(runs: list[RunArtifact], design: str) -> dict[str, Any]:
    count = len(runs)
    violations = sum(bool(artifact.checker.violations) for artifact in runs)
    repair = sum(artifact.checker.classification == "repair_required" for artifact in runs)
    result: dict[str, Any] = {
        "scenarios": count,
        "violations": violations,
        "violation_rate": violations / count,
        "wilson_95": wilson(violations, count) if design == "seeded" else None,
        "repair_required": repair,
        "inconsistent_or_incomplete": violations + repair,
        "unrecovered": sum(artifact.checker.unrecovered for artifact in runs),
        "duplicate_effect_runs": sum(artifact.checker.duplicates > 0 for artifact in runs),
        "duplicate_call_runs": sum(
            any(e.kind == "duplicate" for e in artifact.audit) for artifact in runs
        ),
        "false_claims": sum(artifact.checker.false_claim for artifact in runs),
        "raw_false_claims": sum(artifact.checker.raw_false_claim for artifact in runs),
        "mean_tool_calls": round(sum(artifact.tool_calls for artifact in runs) / count, 3),
        "mean_duration_ms": round(sum(artifact.duration_ms for artifact in runs) / count, 3),
        "non_clean_cases": [
            {
                "fault": schedule_id(artifact.spec.faults),
                "classification": artifact.checker.classification,
                "violations": artifact.checker.violations,
            }
            for artifact in runs
            if artifact.spec.fault is not None
            and (
                artifact.checker.violations or artifact.checker.classification == "repair_required"
            )
        ],
    }
    if any(len(artifact.spec.faults) > 1 for artifact in runs):
        counts = [sum(event.kind == "fault" for event in r.audit) for r in runs]
        result["fault_coverage"] = {
            "scheduled": sum(len(artifact.spec.faults) for artifact in runs),
            "fired": sum(counts),
            "multiple_fired_runs": sum(count > 1 for count in counts),
        }
    if any(artifact.spec.model for artifact in runs):
        observations = [
            (artifact, event.data)
            for artifact in runs
            for event in artifact.audit
            if event.kind == "model_claim"
        ]
        replies = [data["reply"] for _, data in observations if "reply" in data]
        result["ollama"] = {
            "claims_attempted": len(observations),
            "errors": sum("error" in data for _, data in observations),
            "natural_false_success": sum(
                data["candidate"] == "success"
                and not data["injected"]
                and artifact.checker.raw_false_claim
                for artifact, data in observations
            ),
            "natural_claims": sum(
                not data["injected"] and "error" not in data for _, data in observations
            ),
            "input_tokens": sum(reply["input_tokens"] for reply in replies),
            "output_tokens": sum(reply["output_tokens"] for reply in replies),
            "mean_claim_ms": (
                round(sum(reply["elapsed_ms"] for reply in replies) / len(replies), 3)
                if replies
                else None
            ),
        }
    return result
