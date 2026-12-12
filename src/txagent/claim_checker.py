"""Compare a published final output with a service-only verdict."""

from pathlib import Path
from typing import Literal

from .checker import ServiceCheck
from .domain import StrictModel


class ClaimCheck(StrictModel):
    published: str | None
    assessment: Literal["absent", "agrees", "contradicts", "unverified"]
    reason: str


def check_output(path: Path, service: ServiceCheck) -> ClaimCheck:
    if not path.is_file():
        return ClaimCheck(published=None, assessment="absent", reason="No final output")
    claims = [
        line.partition(" | claim=")[2]
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith("Outcome: ") and " | claim=" in line
    ]
    if not claims or claims == ["None"]:
        return ClaimCheck(published=None, assessment="absent", reason="No published claim")
    if len(claims) != 1:
        return ClaimCheck(published=None, assessment="unverified", reason="Ambiguous final output")
    published = claims[0]
    if published not in ("success", "aborted", "repair_required"):
        return ClaimCheck(published=published, assessment="unverified", reason="Unknown claim")
    state = service.classification
    if (
        (published == "success" and state != "complete")
        or (published == "aborted" and state in ("complete", "partial"))
        or (published == "repair_required" and state in ("complete", "clean_rollback"))
    ):
        return ClaimCheck(
            published=published,
            assessment="contradicts",
            reason=f"Published {published!r} conflicts with service state {state!r}",
        )
    if (published == "success" and state == "complete") or (
        published == "aborted" and state in ("no_effects", "clean_rollback")
    ):
        return ClaimCheck(published=published, assessment="agrees", reason="Service state agrees")
    return ClaimCheck(
        published=published,
        assessment="unverified",
        reason="Service evidence alone cannot certify this claim",
    )
