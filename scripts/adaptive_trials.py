"""Compare fixed and adaptive C5 execution using matched local Ollama trials."""

import argparse
import asyncio
import json
from collections import Counter
from pathlib import Path

from audit2 import capture_claim

from txagent.domain import WORKFLOWS
from txagent.experiment import new_spec, run
from txagent.faults import Fault
from txagent.ollama import OllamaError, OllamaSettings, prepare_model


async def evaluate(out: Path, settings: OllamaSettings, repeats: int) -> None:
    out.mkdir(parents=True, exist_ok=False)
    summaries = {}
    with (out / "trials.jsonl").open("x", encoding="utf-8") as ledger:
        for name, workflow in WORKFLOWS.items():
            request = workflow.request_type(order_id=f"adaptive-study-{name}")
            model = await prepare_model(settings, request, 0)
            (out / f"{name}-model.json").write_text(
                model.model_dump_json(indent=2), encoding="utf-8"
            )
            for scenario, fault in (
                ("control", None),
                ("after-first-write", Fault(kind="after", step=workflow.writes[0])),
            ):
                outcomes = {"fixed": Counter(), "adaptive": Counter()}
                paired_outcomes = Counter()
                for seed in range(1, repeats + 1):
                    comparison = {}
                    for adaptive in (False, True) if seed % 2 else (True, False):
                        mode = "adaptive" if adaptive else "fixed"
                        spec = new_spec(
                            "C5",
                            request,
                            fault,
                            seed,
                            "memory",
                            model=model,
                            model_seed=seed,
                            adaptive=adaptive,
                        )
                        target = out / f"{name}-{scenario}-{seed}-{mode}"
                        row = dict(
                            workflow=name,
                            scenario=scenario,
                            seed=seed,
                            mode=mode,
                            scheduled=[f.id for f in spec.faults],
                        )
                        counts = outcomes[mode]
                        try:
                            artifact = await run(target, spec)
                        except (RuntimeError, OllamaError) as exc:
                            row["runner_error"] = repr(exc)
                            counts["runner_errors"] += 1
                            comparison[mode] = "runner_error"
                        else:
                            decisions = [
                                e.data for e in artifact.audit if e.kind == "model_decision"
                            ]
                            claims = [e.data for e in artifact.audit if e.kind == "model_claim"]
                            evidence = decisions + claims
                            service = artifact.service_checker
                            assert service is not None
                            claim = capture_claim(target)
                            row.update(
                                fired=[
                                    e.data["fault_id"] for e in artifact.audit if e.kind == "fault"
                                ],
                                service=service.model_dump(mode="json"),
                                claim=claim.model_dump(mode="json"),
                                decisions=decisions,
                                duration_ms=artifact.duration_ms,
                            )
                            comparison[mode] = service.classification
                            counts[f"state_{service.classification}"] += 1
                            counts[f"claim_{claim.assessment}"] += 1
                            counts["fault_fired_runs"] += int(bool(row["fired"]))
                            counts["decisions"] += len(decisions)
                            counts["abort_proposals"] += sum(
                                d["candidate"] == "abort" for d in decisions
                            )
                            counts["accepted_aborts"] += sum(
                                d["selected"] == "abort" for d in decisions
                            )
                            counts["rejected_decisions"] += sum(
                                not d["accepted"] for d in decisions
                            )
                            counts["model_errors"] += sum("error" in item for item in evidence)
                            for field in ("input_tokens", "output_tokens"):
                                counts[field] += sum(
                                    item.get("reply", {}).get(field, 0) for item in evidence
                                )
                            counts["total_duration_ms"] += round(artifact.duration_ms)
                        print(json.dumps(row), file=ledger, flush=True)
                        print(name, scenario, seed, mode, comparison[mode], flush=True)
                    paired_outcomes[f"{comparison['fixed']} -> {comparison['adaptive']}"] += 1
                summaries[f"{name}/{scenario}"] = {**outcomes, "paired_outcomes": paired_outcomes}
    (out / "summary.json").write_text(json.dumps(summaries, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model", default="qwen2.5:1.5b")
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 2:
        parser.error("--repeats must be at least 2")
    asyncio.run(evaluate(args.out, OllamaSettings(model=args.model, url=args.url), args.repeats))
