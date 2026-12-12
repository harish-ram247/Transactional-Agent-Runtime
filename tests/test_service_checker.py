import asyncio

from txagent.checker import check
from txagent.domain import WORKFLOWS, Order
from txagent.experiment import new_spec, run
from txagent.faults import Fault


def test_service_checker_checks_commits_and_snapshot_without_runtime_records(tmp_path):
    spec = new_spec("C5", Order(order_id="test"), None, None, "memory")
    result = asyncio.run(run(tmp_path / "run", spec))
    assert check(WORKFLOWS["order"], result.state, result.service_commits) == result.service_checker
    assert result.service_checker.classification == "complete"
    missing = check(WORKFLOWS["order"], result.state, result.service_commits[1:])
    assert "snapshot_commit_mismatch" in missing.violations


def test_service_checker_does_not_infer_repair_from_a_stopped_prefix(tmp_path):
    spec = new_spec(
        "C5", Order(order_id="test"), Fault(kind="permanent", step="capture"), None, "memory"
    )
    result = asyncio.run(run(tmp_path / "run", spec))
    assert result.checker.classification == "repair_required"
    assert result.service_checker.classification == "partial"
    assert not result.service_checker.violations
