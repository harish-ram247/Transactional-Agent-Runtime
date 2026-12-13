"""Repeat saved runs while measuring crash-worker launches and retaining stderr."""

import argparse
import asyncio
import json
import sys
from collections import defaultdict
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from txagent import experiment
from txagent.storage import read_events


async def probe(source: Path, out: Path, repetitions: int, jobs: int) -> None:
    spec = (
        experiment.RunSpec.model_validate_json(source.read_text(encoding="utf-8"))
        if source.is_file()
        else experiment.read_artifact(source).spec
    )
    out.mkdir(parents=True, exist_ok=False)
    workers: dict[Path, list[dict]] = defaultdict(list)

    async def measured_worker(root: Path) -> int:
        attempts = workers[root]
        stderr_path = root / f"worker-{len(attempts) + 1}.stderr"
        started = perf_counter()
        with stderr_path.open("wb") as stderr:
            process = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "txagent", "_worker", str(root.resolve()), stderr=stderr
            )
            spawned = perf_counter()
            code = await process.wait()
        attempts.append({
            "code": code,
            "pid": process.pid,
            "spawn_ms": round((spawned - started) * 1000, 2),
            "worker_ms": round((perf_counter() - spawned) * 1000, 2),
            "stderr": stderr_path.name,
        })
        return code

    async def trial(index: int) -> dict:
        async with semaphore:
            target = out / f"trial-{index:03}"
            started = perf_counter()
            error = None
            try:
                artifact = await experiment.run(target, spec.model_copy(update={"transaction": uuid4().hex}))
                verdict = artifact.checker.classification
            except Exception as exc:
                error = repr(exc)
                verdict = None
            events = read_events(target / "audit.sqlite")
            return {
                "trial": index,
                "jobs": jobs,
                "elapsed_ms": round((perf_counter() - started) * 1000, 2),
                "scheduled": [fault.id for fault in spec.faults],
                "fired": [e.data["fault_id"] for e in events if e.kind == "fault"],
                "verdict": verdict,
                "error": error,
                "workers": workers[target],
            }

    semaphore = asyncio.Semaphore(jobs)
    original = experiment.start_worker
    experiment.start_worker = measured_worker
    try:
        with (out / "results.jsonl").open("x", encoding="utf-8") as ledger:
            for completed in asyncio.as_completed([trial(i) for i in range(1, repetitions + 1)]):
                row = await completed
                print(json.dumps(row), file=ledger, flush=True)
                if row["error"]:
                    print(json.dumps(row), flush=True)
    finally:
        experiment.start_worker = original
    print(f"Finished {repetitions} trials at jobs={jobs}: {out}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Run spec JSON or artifact directory")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--repetitions", type=int, default=20)
    parser.add_argument("--jobs", type=int, choices=(1, 2, 4, 6), default=1)
    args = parser.parse_args()
    asyncio.run(probe(args.source, args.out, args.repetitions, args.jobs))
