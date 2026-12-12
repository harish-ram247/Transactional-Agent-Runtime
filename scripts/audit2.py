"""Rerun saved scenarios with fresh isolated state and retain both verdicts."""

import argparse
import asyncio
import json
from pathlib import Path
from uuid import uuid4

from txagent.experiment import read_artifact, run, schedule_id
from txagent.runtime import POLICIES


async def main(source: Path, destination: Path, jobs: int) -> None:
    destination.mkdir(parents=True, exist_ok=False)
    semaphore = asyncio.Semaphore(jobs)
    work = []
    for fixture in (
        "exhaustive",
        "trip-exhaustive",
        "account-exhaustive",
        "compound-order",
        "compound-trip",
        "compound-account",
    ):
        root = source / fixture
        manifest = json.loads((root / "evaluation-spec.json").read_text(encoding="utf-8"))
        configs = list(POLICIES) if fixture.startswith("compound-") else manifest["configurations"]
        for config in configs:
            origin = root / ("C5" if fixture.startswith("compound-") else config)
            cases = [("control", "")]
            cases.extend((f"case-{i:03}", sid) for i, sid in enumerate(manifest["scenario_ids"]))
            if manifest["rollback_ids"] and config in ("C4", "C5"):
                cases.append(("rollback-control", ""))
                cases.extend(
                    (f"rollback-{i:03}", sid) for i, sid in enumerate(manifest["rollback_ids"])
                )
            for name, sid in cases:
                old = read_artifact(origin / name)
                if schedule_id(old.spec.faults) != sid:
                    raise ValueError(f"Archived schedule mismatch: {origin}/{name}")
                work.append((fixture, config, name, old))

    async def execute(fixture, config, name, old):
        async with semaphore:
            target = destination / fixture / config / name
            spec = old.spec.model_copy(update={"transaction": uuid4().hex, "configuration": config})
            try:
                fresh = await run(target, spec)
                fired = [e.data["fault_id"] for e in fresh.audit if e.kind == "fault"]
                return {
                    "fixture": fixture,
                    "policy": config,
                    "case": name,
                    "scheduled": [f.id for f in spec.faults],
                    "fired": fired,
                    "legacy": fresh.checker.model_dump(mode="json"),
                    "service": fresh.service_checker.model_dump(mode="json"),
                    "baseline_matches": (
                        fresh.checker.classification == old.checker.classification
                        and fresh.checker.violations == old.checker.violations
                    )
                    if config == old.spec.configuration
                    else None,
                }
            except Exception as exc:
                return {
                    "fixture": fixture,
                    "policy": config,
                    "case": name,
                    "scheduled": [f.id for f in spec.faults],
                    "error": repr(exc),
                }

    with (destination / "results.jsonl").open("w", encoding="utf-8") as output:
        for i, completed in enumerate(asyncio.as_completed([execute(*item) for item in work]), 1):
            output.write(json.dumps(await completed) + "\n")
            output.flush()
            if i % 40 == 0 or i == len(work):
                print(f"Recorded {i}/{len(work)} runs", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=6, choices=range(1, 13))
    args = parser.parse_args()
    asyncio.run(main(args.source, args.out, args.jobs))
