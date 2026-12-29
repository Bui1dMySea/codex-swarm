"""Verify plan quotas and shared scheduler locks without paid requests."""

from contextlib import ExitStack
from unittest import TestCase
from unittest.mock import patch

from test_flow import flow
from test_lead import delegated
import test_team
from test_v2 import sample


def sandbox_plan(count):
    return {
        "tasks": [
            dict(id=f"test_{i}", task="fixture", sandbox=sample()) for i in range(count)
        ]
    }


def lead_plan(count):
    data = delegated()
    data["tasks"] = [
        dict(
            id=f"worker_{i}",
            task="fixture",
            role="patch",
            project=dict(
                include=[f"src_{i}.py"],
                write=[f"src_{i}.py"],
                tests=["test/test_fixture.py"],
            ),
        )
        for i in range(count)
    ]
    return data


class QuotaTests(TestCase):
    setUp = test_team.TeamTests.setUp
    start = test_team.TeamTests.start

    def test_count_sandboxes_at_plan_boundaries(self):
        data = sandbox_plan(10)
        data["tasks"].extend(dict(id=f"review_{i}", task="review") for i in range(12))
        flow.parse(data)
        flow.parse(lead_plan(10))
        flow.parse(lead_plan(20),check_quota=False)
        with self.assertRaisesRegex(ValueError, "11 sandbox tasks exceeds limit 10"):
            flow.parse(sandbox_plan(11))
        with self.assertRaisesRegex(ValueError, "at most 10 members"):
            flow.parse(lead_plan(11))

    def test_old_checkpoint_readable_but_cannot_dispatch_over_quota(self):
        with patch.object(flow.sandbox, "check_plan_quota"):
            path = self.start(sandbox_plan(11))
        self.assertEqual(flow.summary(path)["total"], 11)
        with self.assertRaisesRegex(ValueError, "exceeds limit 10"):
            flow.run(path)
        self.assertEqual(self.prompts, [])

    def test_sixth_lead_is_rejected_before_owner_work(self):
        runs=[self.start(delegated()) for _ in range(6)]
        def run_owner(_flow,path,*args):
            index=runs.index(path)
            if index<4:return flow.run(runs[index+1])
            if index==4:
                with self.assertRaisesRegex(RuntimeError,"all Astra lead slots"):
                    flow.run(runs[5])
            return True
        with patch.object(flow.owner,"run",side_effect=run_owner) as owner:
            self.assertTrue(flow.run(runs[0]))
            self.assertEqual(owner.call_count,5)
            self.assertTrue(flow.run(runs[5],resume=True))

    def test_shared_sandbox_capacity_50(self):
        runtime = flow.swarm.STATE
        runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
        with patch.object(flow.sandbox, "RUNTIME", runtime):
            (runtime / flow.sandbox.SLOT_CONFIG).write_text("50")
            self.assertEqual(flow.sandbox.capacity(), 50)
            with ExitStack() as slots:
                for _ in range(50):
                    slots.enter_context(flow.sandbox.slot())
                with (
                    patch.object(flow.sandbox.time, "monotonic", side_effect=[0, 2]),
                    patch.object(flow.sandbox.time, "sleep", return_value=None),
                    self.assertRaisesRegex(TimeoutError, "sandbox queue deadline"),
                    flow.sandbox.slot(deadline=1),
                ):
                    self.fail("51st sandbox acquired a slot")
            with flow.sandbox.slot():
                pass
            (runtime / flow.sandbox.SLOT_CONFIG).write_text("51")
            with self.assertRaisesRegex(ValueError, "1..50"):
                flow.sandbox.capacity()
