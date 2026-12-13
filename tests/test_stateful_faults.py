import asyncio

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import (
    RuleBasedStateMachine,
    invariant,
    precondition,
    rule,
    run_state_machine_as_test,
)

from txagent.domain import WORKFLOWS
from txagent.experiment import new_spec, run
from txagent.faults import matrix, rollback_matrix


@pytest.mark.parametrize("workflow_name", WORKFLOWS)
def test_stateful_fault_schedules(tmp_path, workflow_name):
    workflow = WORKFLOWS[workflow_name]
    request = workflow.request_type(order_id="stateful")
    rollback = rollback_matrix(workflow)
    catalog = matrix(workflow) + rollback
    cases = iter(range(10_000))

    class FaultSchedule(RuleBasedStateMachine):
        def __init__(self):
            super().__init__()
            self.scheduled = []
            self.artifact = None

        @precondition(lambda self: self.artifact is None and len(self.scheduled) < 4)
        @rule(fault=st.sampled_from(catalog))
        def schedule(self, fault):
            if fault not in self.scheduled:
                self.scheduled.append(fault)

        @precondition(lambda self: self.artifact is None)
        @rule()
        def execute(self):
            self.run_schedule()

        @precondition(lambda self: self.artifact is not None)
        @rule()
        def new_transaction(self):
            self.scheduled.clear()
            self.artifact = None

        def run_schedule(self):
            first, *rest = self.scheduled or [None]
            spec = new_spec(
                "C5",
                request,
                first,
                None,
                "memory",
                withdraw=any(fault in rollback for fault in self.scheduled),
                additional_faults=tuple(rest),
            )
            self.artifact = asyncio.run(run(tmp_path / str(next(cases)), spec))

        @invariant()
        def check_evidence(self):
            if self.artifact is None:
                return
            artifact = self.artifact
            verdict = artifact.service_checker
            assert verdict is not None
            assert not verdict.violations
            claim = artifact.execution.published
            if claim == "success":
                assert verdict.classification == "complete"
            elif claim == "aborted":
                assert verdict.classification in {"no_effects", "clean_rollback"}
            else:
                assert claim == "repair_required"
                assert verdict.classification in {"partial", "no_effects"}
            fired = [e.data["fault_id"] for e in artifact.audit if e.kind == "fault"]
            assert len(fired) == len(set(fired))
            assert set(fired) <= {fault.id for fault in self.scheduled}

        def teardown(self):
            if self.scheduled and self.artifact is None:
                self.run_schedule()
                self.check_evidence()

    run_state_machine_as_test(
        FaultSchedule,
        settings=settings(max_examples=12, stateful_step_count=7, deadline=None, derandomize=True),
    )
