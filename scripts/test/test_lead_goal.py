import os
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from test_study import (
    plan,
    decision,
    final,
    order,
    finish,
    flow,
    astra,
    study,
    test_team,
)


def review(state):
    return dict(
        metric=dict(state=state, evidence="实验 #1 的验收依据"),
        replay=dict(
            state="limited", evidence="记录 #2 无独立样本", followup="待新增分片"
        ),
    )


class LeadGoal(unittest.TestCase):
    setUp = test_team.TeamTests.setUp

    def start(self):
        cfg = plan()
        cfg["team"]["study"]["goal_mode"] = dict(
            metric=dict(description="核对公式推导", kind="analysis"), replay="独立复验"
        )
        with patch.dict(os.environ, CODEX_THREAD_ID=str(uuid4())):
            return flow.create(cfg, flow.Path.cwd(), notify_owner=True)

    @patch.object(study, "watch")
    def test_recheck_then_deliver(self, watch):
        path = self.start()
        self.turns = dict(review=[finish("验证成功")], dev=[finish("一致")])
        with patch.object(
            astra,
            "lead",
            side_effect=[
                decision(order("review", "dev"), goal_review=review("open")),
                decision(final(), goal_review=review("open")),
                decision(final(), goal_review=review("review")),
            ],
        ) as ask:
            flow.run(path)
            self.assertEqual(
                study.status(path)["goal_review"]["checks"], review("open")
            )
            self.assertIsNone(study.status(path)["notification"])
            self.assertEqual(watch.call_count, 1)
            with flow.lock(path):
                study.advance(flow, path, 2, time.time() + 65)
            self.assertEqual(
                ask.call_args.args[0]["study_state"]["goal_review"], review("open")
            )
            self.assertEqual(study.status(path)["notification"]["kind"], "handoff")
            self.assertEqual(
                study.status(path)["goal_review"]["checks"], review("review")
            )

    def test_contract(self):
        cfg = plan()["team"]["study"]
        cfg["goal_mode"] = dict(
            metric=dict(description="核对公式推导", kind="analysis"), replay="独立复验"
        )
        with self.assertRaises(ValueError):
            study.extract(decision(final(), goal_review={}), cfg, [])
        spec = dict(properties={}, required=[])
        study.schema(spec, {"study": cfg})
        self.assertIn("goal_review", spec["required"])
        for act in (
            dict(python="print(1)"),
            dict(host_job="train"),
            dict(wait_for="gpu"),
            dict(notice="decision"),
        ):
            _, extra = study.extract(
                decision(goal_review=review("open"), **act), cfg, []
            )
            self.assertNotEqual(extra["notice"], "blocked")
        for bad in ({}, True, {"a.b": "bad"}):
            with self.assertRaises(ValueError):
                study.validate(dict(study=dict(cfg, goal_mode=bad), lead="astra"))

    @patch.object(study, "watch")
    def test_blocked_escalation(self, watch):
        path = self.start()
        with patch.object(
            astra,
            "lead",
            side_effect=[
                decision(goal_review=review("open")),
                decision(goal_review=review("open")),
            ],
        ) as ask:
            flow.run(path)
            self.assertIsNone(study.status(path)["notification"])
            with flow.lock(path):
                study.advance(flow, path, 1, time.time() + 65)
            self.assertEqual(ask.call_count, 2)
            self.assertEqual(study.status(path)["notification"]["kind"], "blocked")
            self.assertEqual(watch.call_count, 1)

    def test_prompt_and_schema(self):
        cfg = plan()["team"]["study"]
        cfg["goal_mode"] = {"metric": "同窗复算"}

        async def invoke(packet, cwd, timeout, **opts):
            return opts

        with patch.object(astra, "invoke", side_effect=invoke):
            opts = astra.lead(dict(study=cfg), flow.Path.cwd(), 60, effort="medium")
            self.assertIn("负责人 Goal 模式", opts["rules"])
            self.assertIn("goal_review", opts["schema"]["required"])
            del cfg["goal_mode"]
            old = astra.lead(dict(study=cfg), flow.Path.cwd(), 60, effort="medium")
            self.assertNotIn("goal_review", old["schema"]["required"])

    def test_upgrade_preserves_checkpoint_and_grant(self):
        with patch.dict(os.environ, CODEX_THREAD_ID=str(uuid4())):
            path = flow.create(plan(), flow.Path.cwd(), notify_owner=True)
        before = flow.payload_for(path)
        rows = flow.load(path)[1]
        checks = {"test": "保留原证据"}
        study.lead_goal.attach(flow, path, checks)
        study.lead_goal.attach(flow, path, checks)
        updated, after = flow.load(path)
        self.assertEqual(updated["team"]["study"]["goal_mode"], checks)
        self.assertEqual(before, flow.payload_for(path))
        self.assertEqual(rows, after)
        with self.assertRaises(ValueError):
            study.lead_goal.attach(flow, path, {"other": "覆盖"})
        with flow.gate(path):
            flow.save(
                path / ".lead-goal.json", dict(run=path.name, plan="bad", checks=checks)
            )
        with self.assertRaises(ValueError):
            flow.load(path)
