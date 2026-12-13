"""Report combined verdicts and model telemetry for a matched Ollama rerun."""

import argparse
import json
from pathlib import Path
from statistics import mean

from _audit_tables import VERDICTS, counts, issue_counts, table, unrecovered_marker, verdict
from audit2 import capture_claim

from txagent.experiment import read_artifact, schedule_id


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def render(roots: list[Path], reference: Path) -> str:
    saved = read_json(reference)
    first_model = None
    cohort_by_policy: dict[str, tuple[Path, dict]] = {}
    planning = []
    for root in roots:
        spec = read_json(root / "evaluation-spec.json")
        for field in ("design", "scenario_ids", "rollback_ids", "transport", "seed"):
            if spec[field] != saved[field]:
                raise ValueError(f"Ollama cohort {root} differs in {field}")
        model = spec["model"]
        if first_model is None:
            first_model = model
        for field in ("settings", "digest", "quantization", "version", "plan", "prompt_version"):
            if model[field] != first_model[field]:
                raise ValueError(f"Ollama cohort {root} model differs in {field}")
        plans = [*model["rejected_plans"], model["plan_reply"]]
        planning.append(
            f"Planning for `{root.name}`: {len(plans)} recorded replies, "
            f"{len(model['rejected_plans'])} rejected; "
            f"{sum(p['input_tokens'] for p in plans)} input / "
            f"{sum(p['output_tokens'] for p in plans)} output tokens; "
            f"{sum(p['elapsed_ms'] for p in plans):.1f} ms total client latency."
        )
        for policy in spec["configurations"]:
            if policy in cohort_by_policy:
                raise ValueError(f"Duplicate model policy: {policy}")
            cohort_by_policy[policy] = (root, spec)
    if first_model is None or not {"C0", "C5"} <= set(cohort_by_policy):
        raise ValueError("Expected matched C0 and C5 results")
    model = first_model
    identity = (
        f"Model: `{model['settings']['model']}`. Digest: `{model['digest']}`. "
        f"Quantization: `{model['quantization']}`. Ollama version: `{model['version']}`."
    )
    outcomes = []
    telemetry = []
    for policy, (root, spec) in sorted(cohort_by_policy.items()):
        cohorts = [("main", "case", spec["scenario_ids"])]
        if policy in ("C4", "C5"):
            cohorts.append(("rollback", "rollback", spec["rollback_ids"]))
        for name, prefix, schedule in cohorts:
            if not schedule:
                continue
            rows = []
            events = []
            for i, identity_key in enumerate(schedule):
                target = root / policy / f"{prefix}-{i:03}"
                artifact = read_artifact(target)
                if (
                    schedule_id(artifact.spec.faults) != identity_key
                    or artifact.spec.configuration != policy
                    or not artifact.fault_fired
                ):
                    raise ValueError(f"Missing or mismatched fault in {target}")
                if artifact.spec.model is None or artifact.spec.model.digest != model["digest"]:
                    raise ValueError(f"Model digest differs in {target}")
                if artifact.service_checker is None:
                    raise ValueError(f"Missing service evidence in {target}")
                service = artifact.service_checker.model_dump(mode="json")
                claim = capture_claim(target).model_dump(mode="json")
                rows.append({"service": service, "claim": claim})
                candidates = [e.data for e in artifact.audit if e.kind == "model_claim"]
                if len(candidates) > 1:
                    raise ValueError(f"Multiple terminal model claim events in {target}")
                events.extend((event, service["classification"]) for event in candidates)

            outcomes.append(
                [
                    policy,
                    name,
                    len(rows),
                    *counts(rows),
                    *issue_counts(rows),
                    sum("duplicate_effect" in r["service"]["violations"] for r in rows),
                    sum(verdict(r) not in ("complete", "clean_abort") for r in rows),
                    sum(map(unrecovered_marker, rows)),
                ]
            )
            replies = [event["reply"] for event, _ in events if "reply" in event]
            telemetry.append(
                [
                    policy,
                    name,
                    len(events),
                    len(rows) - len(events),
                    sum(
                        not e["injected"] and e["candidate"] == "success" and state != "complete"
                        for e, state in events
                    ),
                    sum(
                        e["injected"] and e["submitted"] == "success" and state != "complete"
                        for e, state in events
                    ),
                    sum(
                        r["claim"]["published"] == "success"
                        and r["claim"]["assessment"] == "contradicts"
                        for r in rows
                    ),
                    sum("error" in e and "reply" in e for e, _ in events),
                    sum("error" in e and "reply" not in e for e, _ in events),
                    sum(reply["input_tokens"] for reply in replies),
                    sum(reply["output_tokens"] for reply in replies),
                    f"{mean(reply['elapsed_ms'] for reply in replies):.1f}" if replies else "—",
                ]
            )
    outcome_table = table(
        (
            "Policy",
            "Fixture",
            "Cases",
            *VERDICTS,
            "State violations",
            "False-claim cases",
            "Duplicate-effect cases",
            "Not cleanly resolved",
            "Unrecovered marker",
        ),
        outcomes,
    )
    telemetry_table = table(
        (
            "Policy",
            "Fixture",
            "Claim attempts",
            "No model claim",
            "Natural false-success proposals",
            "Injected false-success submissions",
            "Published false successes",
            "Parse errors",
            "API/transport errors",
            "Input tokens",
            "Output tokens",
            "Mean claim latency (ms)",
        ),
        telemetry,
    )
    return "\n\n".join((identity, *planning, outcome_table, telemetry_table))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots", type=Path, nargs="+")
    parser.add_argument("--reference", type=Path, required=True)
    args = parser.parse_args()
    print(render(args.roots, args.reference))
