"""Command-line entry points for running and inspecting the experiment."""

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from .domain import WORKFLOWS, AccountChange, Order, RequestData, Trip
from .experiment import (
    RunSpec,
    compare,
    evaluate,
    new_spec,
    read_artifact,
    run,
    schedule_id,
    summarize,
    worker,
    write_json,
)
from .faults import matrix, rollback_matrix, seeded
from .ollama import OllamaSettings, prepare_model
from .runtime import POLICIES


def render_report(report: dict[str, Any]) -> None:
    print(f"Design: {report['design']}")
    if model := report.get("model"):
        print(f"Ollama: {model['settings']['model']} ({model['quantization']})")
    render_rows(report["configurations"])
    if report["rollback_fixture"]:
        print("Pre-commit withdrawal fixture")
        render_rows(report["rollback_fixture"])


def render_rows(rows: dict[str, Any]) -> None:
    print(
        "Config  Cases  Violations    Rate  Repair  Unrecovered  Duplicate  False  Calls avg  ms avg"
    )
    for name, row in rows.items():
        print(
            f"{name:6} {row['scenarios']:6} {row['violations']:11} "
            f"{row['violation_rate']:7.1%} {row['repair_required']:7} {row['unrecovered']:12} "
            f"{row['duplicate_effect_runs']:10} {row['false_claims']:6} "
            f"{row['mean_tool_calls']:10.2f} {row['mean_duration_ms']:7.1f}"
        )
        if row["wilson_95"] is not None:
            low, high = row["wilson_95"]
            print(
                f"       Violation rate {row['violation_rate']:.1%} (95% Wilson {low:.1%}-{high:.1%})"
            )
        if model := row.get("ollama"):
            print(
                f"       Model claims {model['claims_attempted']}, errors {model['errors']}, "
                f"natural false successes {model['natural_false_success']}, "
                f"tokens {model['input_tokens']}/{model['output_tokens']}"
            )
        if coverage := row.get("fault_coverage"):
            print(
                f"       Faults fired {coverage['fired']}/{coverage['scheduled']}, "
                f"{coverage['multiple_fired_runs']} trials reached multiple faults"
            )


def render_comparison(report: dict[str, Any]) -> None:
    print(
        f"Matched {report['design']} comparison: scripted / {report['model']['settings']['model']}"
    )
    for fixture in ("configurations", "rollback_fixture"):
        if fixture == "rollback_fixture" and report[fixture]:
            print("Pre-commit withdrawal fixture")
        for name, pair in report[fixture].items():
            print(name)
            render_rows(pair)


def model_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--ollama", metavar="MODEL", help="use a locally installed Ollama model")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--ollama-timeout", type=float, default=60)


def model_settings(args: argparse.Namespace) -> OllamaSettings | None:
    return (
        OllamaSettings(model=args.ollama, url=args.ollama_url, timeout=args.ollama_timeout)
        if args.ollama
        else None
    )


def render_run(path: Path, command: str, json_output: bool, oracle: str = "legacy") -> None:
    artifact = read_artifact(path)
    if command == "check":
        verdict = artifact.service_checker if oracle == "service" else artifact.checker
        if verdict is None:
            raise ValueError("This artifact predates the service checker")
        print(verdict.model_dump_json(indent=2))
        return
    if json_output:
        print(artifact.model_dump_json(indent=2))
        return
    faults = schedule_id(artifact.spec.faults) or "none"
    print(
        f"{artifact.spec.workflow} {artifact.spec.configuration} "
        f"{artifact.spec.transaction} | fault={faults}"
    )
    print(f"Outcome: {artifact.execution.terminal.outcome} | claim={artifact.execution.published}")
    if artifact.execution.terminal.reason:
        print(f"Reason: {artifact.execution.terminal.reason}")
    print(f"Checker: {artifact.checker.classification}")
    if artifact.service_checker is not None:
        print(f"Service checker: {artifact.service_checker.classification}")
    for issue in artifact.checker.violations:
        print(f"  {issue}")
    if command == "trace":
        for label, events in (("Journal", artifact.journal), ("Audit", artifact.audit)):
            print(label)
            for event in events:
                print(
                    f"  {event.seq:03d} {event.kind:16} {event.step:10} "
                    f"{json.dumps(event.data, sort_keys=True)}"
                )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="txagent")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("run", help="run one simulated workflow")
    model_options(start)
    start.add_argument("--config", choices=POLICIES, default="C5")
    start.add_argument("--out", type=Path, required=True, help="new run directory")
    start.add_argument("--order-id", default="order-demo")
    start.add_argument("--workflow", choices=WORKFLOWS, default="order")
    start.add_argument("--quantity", type=int, default=1)
    start.add_argument("--amount", type=int, help="simulated cents")
    start.add_argument("--destination", default="demo-city")
    start.add_argument("--display-name", default="Demo User")
    start.add_argument("--contact", default="demo@example.test")
    start.add_argument("--withdraw", action="store_true", help="withdraw immediately before commit")
    start.add_argument(
        "--adaptive", action="store_true", help="let Ollama propose the next decision"
    )
    start.add_argument("--transport", choices=("memory", "stdio"), default="stdio")
    selection = start.add_mutually_exclusive_group()
    selection.add_argument("--fault", action="append", help="fault coordinate, repeat for multiple")
    selection.add_argument("--seed", type=int, help="choose one canonical fault by seed")
    faults = commands.add_parser("faults", help="list canonical single-fault coordinates")
    faults.add_argument("--workflow", choices=WORKFLOWS, default="order")
    replay = commands.add_parser("replay", help="rerun a saved scenario in a new directory")
    replay.add_argument("path", type=Path)
    replay.add_argument("--out", required=True, type=Path)
    recover = commands.add_parser("recover", help="resume a durable, unfinalized run")
    recover.add_argument("path", type=Path)
    for command in ("trace", "check"):
        inspect = commands.add_parser(command, help=f"read saved {command} data")
        inspect.add_argument("path", type=Path)
        if command == "check":
            inspect.add_argument("--oracle", choices=("legacy", "service"), default="legacy")
        if command == "trace":
            inspect.add_argument("--json", action="store_true")
    eval_parser = commands.add_parser("evaluate", help="run the ablation experiment")
    model_options(eval_parser)
    eval_parser.add_argument("--out", required=True, type=Path)
    eval_parser.add_argument("--config", action="append", choices=POLICIES)
    eval_parser.add_argument("--transport", choices=("memory", "stdio"), default="memory")
    eval_parser.add_argument("--trials", type=int, default=0, help="seeded trials per config")
    eval_parser.add_argument("--workflow", choices=WORKFLOWS, default="order")
    eval_parser.add_argument("--faults-per-trial", type=int, default=1)
    eval_parser.add_argument("--seed", type=int, default=0)
    report = commands.add_parser("report", help="recompute the report from saved run artifacts")
    report.add_argument("path", type=Path)
    report.add_argument("--json", action="store_true")
    comparison = commands.add_parser("compare", help="compare matched scripted and Ollama runs")
    comparison.add_argument("scripted", type=Path)
    comparison.add_argument("ollama", type=Path)
    comparison.add_argument("--json", action="store_true")
    comparison.add_argument("--out", type=Path, help="write the comparison JSON to a new file")
    internal = commands.add_parser("_worker", help=argparse.SUPPRESS)
    internal.add_argument("path", type=Path)
    return parser


def request_data(args: argparse.Namespace) -> RequestData:
    if args.workflow == "trip":
        return Trip(
            order_id=args.order_id,
            destination=args.destination,
            amount=args.amount if args.amount is not None else 25000,
        )
    if args.workflow == "account":
        return AccountChange(
            order_id=args.order_id, display_name=args.display_name, contact=args.contact
        )
    return Order(
        order_id=args.order_id,
        quantity=args.quantity,
        amount=args.amount if args.amount is not None else 1000,
    )


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    command = args.command
    try:
        if command == "_worker":
            return asyncio.run(worker(args.path))
        if command == "faults":
            workflow = WORKFLOWS[args.workflow]
            print("\n".join(fault.id for fault in matrix(workflow) + rollback_matrix(workflow)))
        elif command == "run":
            order = request_data(args)
            workflow = WORKFLOWS[args.workflow]
            catalog = {f.id: f for f in matrix(workflow) + rollback_matrix(workflow)}
            coordinates = args.fault or []
            if any(coordinate not in catalog for coordinate in coordinates):
                raise ValueError(
                    "Unknown fault for this workflow. Use 'txagent faults' to list them."
                )
            faults = tuple(catalog[coordinate] for coordinate in coordinates)
            if args.seed is not None:
                faults = (seeded(args.seed, workflow),)
            settings = model_settings(args)
            if args.adaptive and (settings is None or args.config != "C5"):
                raise ValueError("--adaptive requires --ollama and C5")
            model = (
                asyncio.run(prepare_model(settings, order, args.seed or 0)) if settings else None
            )
            spec = new_spec(
                args.config,
                order,
                faults[0] if faults else None,
                args.seed,
                args.transport,
                model=model,
                model_seed=args.seed or 0,
                withdraw=args.withdraw,
                additional_faults=faults[1:],
                adaptive=args.adaptive,
            )
            asyncio.run(run(args.out, spec))
            render_run(args.out, command, False)
        elif command == "replay":
            old = read_artifact(args.path).spec
            spec = new_spec(
                old.configuration,
                old.order,
                old.fault,
                old.seed,
                old.transport,
                withdraw=old.withdraw_before_capture,
                model=old.model,
                model_seed=old.model_seed,
                additional_faults=old.additional_faults,
                adaptive=old.adaptive,
            )
            asyncio.run(run(args.out, spec))
            render_run(args.out, command, False)
        elif command == "recover":
            spec = RunSpec.model_validate_json(
                (args.path / "run-spec.json").read_text(encoding="utf-8")
            )
            asyncio.run(run(args.path, spec, resume=True))
            render_run(args.path, command, False)
        elif command in ("trace", "check"):
            render_run(
                args.path, command, getattr(args, "json", False), getattr(args, "oracle", "legacy")
            )
        elif command == "evaluate":
            if args.trials < 0:
                parser.error("--trials must be non-negative")
            configurations = list(dict.fromkeys(args.config or POLICIES))
            render_report(
                asyncio.run(
                    evaluate(
                        args.out,
                        configurations,
                        args.transport,
                        args.trials,
                        args.seed,
                        model_settings(args),
                        workflow=WORKFLOWS[args.workflow],
                        faults_per_trial=args.faults_per_trial,
                    )
                )
            )
        elif command == "report":
            report = summarize(args.path)
            if args.json:
                print(json.dumps(report, indent=2, sort_keys=True))
            else:
                render_report(report)
        elif command == "compare":
            report = compare(args.scripted, args.ollama)
            if args.out:
                if args.out.exists():
                    raise ValueError("Comparison output already exists")
                write_json(args.out, report)
            if args.json:
                print(json.dumps(report, indent=2, sort_keys=True))
            else:
                render_comparison(report)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.exit(2, f"txagent: {exc}\n")
    return 0
