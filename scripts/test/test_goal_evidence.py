"""Run a real CPU lab with local, deterministic decision fixtures."""

import time
import unittest
from unittest.mock import patch
from test_study import (
    flow,
    test_team,
    plan,
    astra,
    study,
    decision,
    order,
    final,
    finish,
)
import goal_evidence
import host_jobs


def cfg():
    p = plan()
    p["team"]["study"]["goal_mode"] = {
        "score": dict(
            kind="measured",
            description="计算按件合格率",
            snapshot="@base",
            metrics=["rate", "total"],
        )
    }
    return p


def answer(status, *refs):
    return dict(
        score=dict(state=status, evidence="已验证", receipts=list(refs), followup="")
    )


class Evidence(unittest.TestCase):
    setUp = test_team.TeamTests.setUp

    @patch.object(study, "watch")
    def test_bare_assertion_reopens_without_notification(self, watch):
        data = cfg()
        data["team"]["study"]["goal_mode"]["score"] = "实测准确率"
        p = flow.create(data, flow.Path.cwd())
        self.turns = dict(dev=[finish("无数据")], review=[finish("缺少实验结果")])
        with patch.object(
            astra,
            "lead",
            side_effect=[
                decision(order("review", "dev"), goal_review=answer("open")),
                decision(
                    final(), goal_review=answer("verified"), notice="breakthrough"
                ),
            ],
        ):
            flow.run(p)
        last = flow.owner.history(p)[-1]
        self.assertEqual(last["action"], "wait")
        self.assertEqual(last["goal_review"]["score"]["state"], "open")
        self.assertEqual(last["notice"], "blocked")
        self.assertIsNone(study.status(p)["notification"])
        self.assertEqual(watch.call_count, 1)
        with self.assertRaises(ValueError):
            flow.complete(p, "no receipt")

    def test_real_cpu_metric(self):
        p = flow.create(cfg(), flow.Path.cwd(), start_paused=True)
        host_jobs.bind(
            flow,
            p,
            dict(
                effort="medium",
                deadline=int(time.time() + 500),
                jobs={},
                research=dict(seconds=150, files={}),
            ),
        )
        self.turns = dict(dev=[finish("按件合并")], review=[finish("独立复核")])
        lab = """import json
samples=[(9,10),(9,90)]
total=sum(n for good,n in samples)
print("RESULT "+json.dumps({"rate":sum(good for good,n in samples)/total,"total":total}))"""
        steps = [
            decision(order("review", "dev"), goal_review=answer("open")),
            decision(python=lab, goal_review=answer("open")),
            decision(final(), goal_review=answer("verified", "lab:@astra:00000002")),
        ]
        with (
            patch.object(
                astra,
                "lead",
                side_effect=[
                    dict({"python": "", "host_job": ""}, **step) for step in steps
                ],
            ) as ask,
            patch.object(study, "watch"),
        ):
            self.assertTrue(flow.run(p, resume=True))
        proofs = ask.call_args.args[0]["study_state"]["receipts"]
        self.assertEqual(
            proofs["lab:@astra:00000002"]["metrics"], dict(rate=0.18, total=100)
        )
        self.assertEqual(flow.owner.history(p)[-1]["action"], "handoff")
        file = p / ".research/00000002/receipt.json"
        raw = study.read(file)
        for change in [
            dict(status="failed"),
            dict(snapshot="other"),
            dict(run="other"),
            dict(output='RESULT {"rate":0.9,"total":100}'),
        ]:
            flow.save(file, dict(raw, **change))
            with self.assertRaises(ValueError):
                flow.complete(p, "不能验收过期回执")
        flow.save(file, raw)
        self.assertTrue(flow.complete(p, "复算 18/100")["terminal"])
        print("VERIFIED", file, proofs)

    def test_replay_and_scope(self):
        policy = dict(kind="replay", metrics=["rate"], snapshot="wave")
        row = dict(state="verified", receipts=["a", "b"])
        a = dict(
            kind="measured",
            actor="A",
            version="v1",
            snapshot="wave",
            metrics=dict(rate=0.18),
        )
        b = dict(a, actor="B")
        self.assertIsNone(goal_evidence.check(policy, row, dict(a=a, b=b)))
        for change in [
            dict(actor="A"),
            dict(version="v2"),
            dict(snapshot="pilot"),
            dict(metrics={}),
            dict(metrics=dict(rate=0.5)),
        ]:
            self.assertTrue(
                goal_evidence.check(policy, row, dict(a=a, b=dict(b, **change)))
            )
        self.assertTrue(
            goal_evidence.check("实测", row, dict(a=a, b=dict(b, current=False)))
        )
        self.assertTrue(goal_evidence.check(policy, row, dict(a=a)))

    start = test_team.TeamTests.start

    def test_real_pinned_host_receipt(self):
        import test_host_jobs

        path = test_host_jobs.HostTests.setup_run(self)
        flow.set_paused(path, False)
        host_jobs.run(flow, path, *flow.load(path), "fit")
        proof = goal_evidence.catalog(flow, path, flow.load(path)[1], {})["host:fit"]
        self.assertEqual(proof["metrics"], {"accuracy": 1.0})
        self.assertEqual(proof["snapshot"], "host:fit")

    def test_evidence_levels(self):
        row = dict(state="verified", receipts=["x"])
        for actual, acceptable in [
            (dict(kind="implemented", artifact="ok"), {"implemented"}),
            (dict(kind="tested"), {"tested", "implemented"}),
            (dict(kind="measured", metrics={"acc": 0.0}), {"measured"}),
        ]:
            for kind in ("implemented", "tested", "measured", "analysis"):
                self.assertEqual(
                    goal_evidence.check(dict(kind=kind), row, {"x": actual}) is None,
                    kind in acceptable,
                )
        limited = dict(state="limited", evidence="缺输入")
        self.assertTrue(goal_evidence.check("measured", limited, {}))
        self.assertIsNone(
            goal_evidence.check(
                "measured", dict(limited, followup="授权新快照后校验"), {}
            )
        )
