"""Shared, read-only reporting rules from AUDIT2.md."""

import json
from collections import Counter
from pathlib import Path

POLICIES = tuple(f"C{i}" for i in range(6))
VERDICTS = ("complete", "clean_abort", "repair_required", "unrecovered", "invariant_violation")


def load_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream if line.strip()]
    ids = [(r["fixture"], r["policy"], r["case"]) for r in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate fixture/policy/case identifiers")
    errors = [identity for identity, row in zip(ids, rows) if "error" in row]
    if errors:
        raise ValueError(f"Ledger contains execution errors: {errors}")
    return rows


def verdict(row: dict) -> str:
    service = row["service"]["classification"]
    claim = row["claim"]
    if service == "invalid" or claim["assessment"] == "contradicts":
        return "invariant_violation"
    if claim["assessment"] == "agrees":
        return "complete" if service == "complete" else "clean_abort"
    if service == "partial" and claim["published"] == "repair_required":
        return "repair_required"
    return "unrecovered"


def unrecovered_marker(row: dict) -> bool:
    service = row["service"]
    return (
        verdict(row) == "unrecovered"
        or row["claim"]["assessment"] == "absent"
        or service["classification"] == "partial"
        or (service["classification"] == "invalid" and bool(service["residual"]))
    )


def counts(rows: list[dict]) -> list[int]:
    totals = Counter(map(verdict, rows))
    return [totals[name] for name in VERDICTS]


def issue_counts(rows: list[dict]) -> tuple[int, int]:
    return (
        sum(r["service"]["classification"] == "invalid" for r in rows),
        sum(r["claim"]["assessment"] == "contradicts" for r in rows),
    )


def table(headers: tuple[str, ...], rows: list[list]) -> str:
    def line(cells) -> str:
        return "| " + " | ".join(map(str, cells)) + " |"

    return "\n".join([line(headers), line(["---"] * len(headers)), *map(line, rows)])
