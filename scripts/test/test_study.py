"""No real desktop notifications or paid calls. The live transport has a separate harness."""

import os
import time
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from test_lead import delegated, final, order
from test_team import flow, board, finish
import test_team
import astra
import study


def plan():
    p = delegated()
    p["team"]["study"] = dict(
        planning=False,  # Legacy journal and response fixtures.
        baseline="A=0.4",
        history="B 没提升",
        contradictions="口径待查",
        resources="仅本地",
        blind_boundary="不允许读取测试集",
        sources={"prior": "原始记录 A=0.4"},
        conditions={
            k: dict(kind=k, seconds=60) for k in ("data", "model", "gpu", "sleep")
        },
    )
    return p


def decision(d=None, **kw):
    return dict(
        d or final("wait"),
        report=dict(
            finding="发现偏差",
            evidence="样例1",
            counterexample="B无效",
            next_step="先核验",
            cost="1秒",
        ),
        **dict(dict(wait_for="", read_evidence="", notice=""), **kw),
    )


class Study(TestCase):
    setUp = test_team.TeamTests.setUp

    def start(self):
        with patch.dict(os.environ, CODEX_THREAD_ID=str(uuid4())):
            return flow.create(plan(), flow.Path.cwd(), notify_owner=True)

    def advance(self, p, n, now):
        with flow.lock(p):
            return study.advance(flow, p, n, now)

    def test_superseded_read_does_not_consume_source(self):
        cfg = plan()["team"]["study"]
        ref = dict(read_evidence="prior")
        for action in ("superseded", "error"):
            _, data = study.extract(decision(**ref), cfg, [dict(action=action, **ref)])
            self.assertEqual(data["read_evidence"], "prior")
        with self.assertRaisesRegex(ValueError, "repeated evidence"):
            study.extract(decision(**ref), cfg, [dict(action="wait", **ref)])

    def test_review_after_progress_is_a_new_incident(self):
        with patch.object(flow.owner,"history",return_value=[
            dict(number=1,action="wait",notice="blocked"),
            dict(number=2,action="experiment"),
            dict(number=3,action="superseded"),
            dict(number=4,action="wait",notice="blocked")]):
            self.assertFalse(study.consecutive_block(flow, None, 4))
            self.assertTrue(study.consecutive_block(flow, None, 5))

    def test_binding_and_contract(self):
        p = plan()
        p["team"]["study"]["origin"] = str(uuid4())
        with self.assertRaises(ValueError):
            flow.parse(p)
        with (
            patch.dict(os.environ, CODEX_THREAD_ID="not-an-id"),
            self.assertRaises(ValueError),
        ):
            flow.create(plan(), flow.Path.cwd(), notify_owner=True)
        with self.assertRaises(ValueError):
            study.extract(decision(wait_for="../bad"), plan()["team"]["study"], [])
        with self.assertRaises(ValueError):
            study.extract(
                decision(order("dev"), notice="decision"), plan()["team"]["study"], []
            )
        with self.assertRaises(ValueError):
            study.extract(final(), plan()["team"]["study"], [])
        self.assertNotIn(
            "origin", flow.payload_for(flow.create(plan(), flow.Path.cwd()))
        )

    @patch.object(study, "watch")
    def test_resume_research_and_delivery(self, watch):
        p = self.start()
        self.turns = dict(review=[finish("验证成功")], dev=[finish("一致")])
        with patch.object(
            astra,
            "lead",
            side_effect=[
                decision(read_evidence="prior"),
                decision(wait_for="gpu"),
                decision(order("review", "dev")),
                decision(final()),
            ],
        ) as ask:
            self.assertTrue(flow.run(p))
            first = ask.call_args.args[0]
            self.assertEqual(first["study"]["sources"], ["prior"])
            self.assertNotIn("原始记录", str(first))
            self.assertTrue(self.advance(p, 1, time.time()))
            self.assertEqual(
                ask.call_args.args[0]["study_state"]["source"]["prior"],
                "原始记录 A=0.4",
            )
            self.assertFalse(self.advance(p, 2, time.time()))
            proof = dict(name="gpu", kind="gpu", run="wrong", number=2, ready=True)
            flow.save(p / ".ready-2.json", proof)
            self.assertFalse(self.advance(p, 2, time.time()))
            study.ready(p.name,2,"gpu")
            self.assertTrue(self.advance(p, 2, time.time()))
            self.assertEqual(ask.call_count, 4)
            self.assertTrue(self.advance(p, 2, time.time()))
            self.assertEqual(ask.call_count, 4)
        self.assertEqual(len(self.prompts), 2)
        status = flow.summary(p)["team"]["research_status"]
        self.assertEqual(status["notification"]["state"], "queued")
        self.assertEqual(status["notification"]["kind"], "handoff")
        self.assertEqual(len(list((p.parent.parent / "swarm-wake").glob("*.json"))), 1)
        view = board.detail(p.name, scene=True)
        self.assertEqual(view["team"]["latest_report"]["report"]["finding"], "发现偏差")
        self.assertNotIn("原始记录", str(view))
        self.assertEqual(watch.call_count, 2)

    @patch.object(study, "watch")
    def test_delay_blocker_then_escalate(self, watch):
        p = self.start()
        with patch.object(
            astra, "lead", return_value=decision(notice="blocked")
        ) as ask:
            flow.run(p)
            self.assertFalse(self.advance(p, 1, time.time()))
            self.assertIsNone(study.status(p)["notification"])
            self.assertTrue(self.advance(p, 1, time.time() + 61))
            self.assertEqual(ask.call_count, 2)
            self.assertEqual(study.status(p)["notification"]["kind"], "blocked")
            self.assertEqual(watch.call_count, 1)

    @patch.object(study, "watch")
    def test_pause_timeout_and_no_blind_retry(self, watch):
        p = self.start()
        with patch.object(
            astra,
            "lead",
            side_effect=[decision(wait_for="model"), decision(notice="decision")],
        ) as ask:
            flow.run(p)
            flow.set_paused(p, True)
            self.assertTrue(self.advance(p, 1, time.time() + 90))
            self.assertEqual(ask.call_count, 1)
            flow.set_paused(p, False)
            self.assertTrue(self.advance(p, 1, time.time() + 90))
            self.assertEqual(
                ask.call_args.args[0]["study_state"]["scheduler"]["state"], "timeout"
            )
            self.assertEqual(study.status(p)["notification"]["kind"], "decision")

    @patch.object(study, "watch")
    def test_escalated_data_only_resumes_on_new_snapshot(self, watch):
        p = self.start()
        with patch.object(astra, "lead", side_effect=[decision(wait_for="data"), decision()]) as ask:
            flow.run(p)
            saved = dict(number=1, name="data", kind="data", state="blocked")
            flow.save(p / ".study-state.json", saved)
            self.advance(p, 1, time.time()+90)
            self.assertEqual(ask.call_count, 1)
            files = {"data.npy":"hash"}
            with patch("lab_snapshot.catalog",return_value=dict(data=dict(spec=dict(files=files)))):
                flow.save(p / ".study-state.json", dict(saved, snapshot=flow.digest(files)))
                self.advance(p, 1, time.time()+90)
                self.assertEqual(ask.call_count, 1)
                flow.save(p / ".study-state.json", saved)
                self.advance(p, 1, time.time()+90)
                self.advance(p, 1, time.time()+90)
                self.assertEqual(ask.call_count, 2)

    @patch.object(study, "watch")
    def test_snapshot_receipt(self, watch):
        p = self.start()
        with patch.object(
            astra, "lead", side_effect=[decision(wait_for="data"), decision()]
        ):
            flow.run(p)
            self.assertFalse(self.advance(p, 1, time.time()))
            with patch(
                "lab_snapshot.catalog",
                return_value=dict(data=dict(spec=dict(files={"data.npy": "hash"}))),
            ):
                self.assertTrue(self.advance(p, 1, time.time()))
        d = dict(number=3, action="experiment", python="pass")
        study.started(flow, p, d, "wrong")
        self.assertEqual(study.status(p)["scheduler"]["state"], "available")
        checksum = flow.digest({"data.npy": "hash"})
        study.started(flow, p, d, checksum)
        self.assertEqual(study.status(p)["scheduler"]["state"], "started")
        import research

        root = p / research.BASE / "00000003"
        root.mkdir(parents=True)
        for digest, expected in [("wrong", "started"), (checksum, "verified")]:
            flow.save(root / "receipt.json", dict(status="ok", snapshot=digest))
            study.record_work(flow, p, d)
            self.assertEqual(study.status(p)["scheduler"]["state"], expected)

    @patch.object(study, "watch")
    def test_real_snapshot_execution_after_wait(self, watch):
        import numpy as np
        import hashlib
        import member_lab
        import host_jobs
        import lab_snapshot

        p = flow.create(plan(), flow.Path.cwd(), start_paused=True)
        host_jobs.bind(
            flow,
            p,
            dict(
                effort="medium",
                deadline=int(time.time() + 500),
                jobs={},
                research=dict(seconds=120, files={}),
            ),
        )
        member_lab.grant(flow, p)
        self.turns = dict(review=[finish("核验通过")], dev=[finish("复算一致")])
        lab = "# snapshot: data\nimport numpy as np\nassert np.load('x.npy').sum()==6\nprint('sum=6')"
        answers = [
            decision(wait_for="data"),
            decision(python=lab),
            decision(order("review", "dev")),
            decision(final()),
        ]
        with patch.object(
            astra,
            "lead",
            side_effect=[dict({"host_job": "", "python": ""}, **v) for v in answers],
        ) as ask:
            self.assertTrue(flow.run(p, resume=True))
            self.assertFalse(self.advance(p, 1, time.time()))
            file = p.parent / "x.npy"
            np.save(file, np.array([1, 2, 3]))
            pin = dict(
                path=str(file), sha256=hashlib.sha256(file.read_bytes()).hexdigest()
            )
            lab_snapshot.publish(flow, p, "data", {"x.npy": pin}, "合成")
            self.assertTrue(self.advance(p, 1, time.time()))
            self.assertEqual(ask.call_count, 4)
            self.assertEqual(
                ask.call_args.args[0]["study_state"]["scheduler"]["state"], "verified"
            )
            state = study.status(p)["scheduler"]
            self.assertIn("sum=6", study.read(p / state["receipt"])["output"])

    @patch.object(study, "watch")
    def test_repeated_timeout_notifies_once(self, watch):
        p = self.start()
        with patch.object(
            astra, "lead", return_value=decision(wait_for="model")
        ) as ask:
            flow.run(p)
            self.assertTrue(self.advance(p, 1, time.time() + 62))
            self.assertEqual(study.status(p)["scheduler"]["state"], "blocked")
            self.assertEqual(study.status(p)["notification"]["kind"], "blocked")
            self.assertTrue(self.advance(p, 2, time.time() + 130))
            self.assertEqual(ask.call_count, 2)
