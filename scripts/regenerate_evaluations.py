"""Regenerate scripted source artifacts and verify their saved evaluation specs."""

import argparse
import asyncio
import json
from pathlib import Path

from txagent.domain import WORKFLOWS
from txagent.experiment import evaluate

FIXTURES = {
    "exhaustive": "order",
    "trip-exhaustive": "trip",
    "account-exhaustive": "account",
    "compound-order": "order",
    "compound-trip": "trip",
    "compound-account": "account",
}


async def regenerate(specs: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=False)

    async def fixture(name: str, workflow_name: str) -> None:
        saved = json.loads((specs / name / "evaluation-spec.json").read_text(encoding="utf-8"))
        workflow = WORKFLOWS[workflow_name]
        if saved.get("model") is not None:
            raise ValueError(f"Unexpected model in scripted fixture: {name}")
        await evaluate(
            out / name,
            saved["configurations"],
            saved["transport"],
            len(saved["scenario_ids"]) if saved["design"] == "seeded" else 0,
            saved["seed"] if saved["seed"] is not None else 0,
            workflow=workflow,
            faults_per_trial=saved.get("faults_per_trial", 1),
        )
        generated = json.loads((out / name / "evaluation-spec.json").read_text(encoding="utf-8"))
        expected = {"workflow": workflow.version, "faults_per_trial": 1, "model": None, **saved}
        if generated != expected:
            keys = sorted(set(generated) | set(expected))
            diff = [key for key in keys if generated.get(key) != expected.get(key)]
            raise ValueError(f"Manifest mismatch in {name}: {diff}")
        print(f"Manifest matched: {name}", flush=True)

    async with asyncio.TaskGroup() as tasks:
        for name, workflow_name in FIXTURES.items():
            tasks.create_task(fixture(name, workflow_name))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--specs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(regenerate(args.specs, args.out))
