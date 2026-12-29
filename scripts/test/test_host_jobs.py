"""Run real local recipes, with no TAL requests, business data or active run."""

import hashlib
import time
import json
from unittest import TestCase
from unittest.mock import patch

from test_lead import delegated, order, final, fixtures, flow, finish
import astra
import host_jobs
import owner

FIT = """
import json,math,sys
lr=json.load(sys.stdin)['rate']
w=0
for _ in range(10):
    w+=lr*(1-1/(1+math.exp(-w)))
with open('metrics.json','x') as f:
    json.dump({'accuracy': float(w>0)},f)
"""


class HostTests(TestCase):
    setUp = fixtures.TeamTests.setUp
    start = fixtures.TeamTests.start

    def setup_run(self, code=FIT, timeout=6):
        path = self.start(delegated(), start_paused=True)
        file = path.parent / "fixture.py"
        file.write_text(code)
        job = dict(
            script=str(file),
            pins={str(file): hashlib.sha256(file.read_bytes()).hexdigest()},
            description="拟合测试",
            metrics=["accuracy"],
            input={"rate": 0.1},
            seconds=timeout,
            memory_mb=256,
        )
        self.spec = dict(
            deadline=int(time.time() + 80), effort="high", jobs={"fit": job}
        )
        host_jobs.bind(flow, path, self.spec)
        return path

    def test_no_main_relay(self):
        path = self.setup_run()
        self.turns = dict(review=[finish("核验通过")], dev=[finish("训练完成")])
        steps = []

        def answer(packet, cwd, timeout, *, effort):
            self.assertEqual(effort, "medium")
            steps.append(packet)
            if len(steps) == 1:
                return dict(order("review", "dev"), host_job="")
            if len(steps) == 2:
                return dict(final("wait"), host_job="fit")
            self.assertEqual(packet["host_jobs"], {})
            self.assertEqual(
                packet["host_receipts"]["fit"],
                {"status": "ok", "metrics": {"accuracy": 1.0}},
            )
            return dict(final(), host_job="")

        with patch.object(astra, "lead", side_effect=answer):
            self.assertTrue(flow.run(path, resume=True))
            self.assertTrue(flow.run(path, resume=True))
        self.assertEqual(len(steps), 3)
        self.assertEqual(
            [i["action"] for i in owner.history(path)],
            ["dispatch", "experiment", "handoff"],
        )
        self.assertEqual({i["effort"] for i in owner.history(path)}, {"medium"})
        self.assertEqual(astra.LEAD_EFFORT, "medium")

    def test_denied(self):
        path = self.setup_run()
        with self.assertRaises(ValueError):
            host_jobs.bind(flow, path, self.spec)
        for raw in [
            dict(final("wait"), host_job="../bad"),
            dict(order("review"), host_job="fit"),
            dict(final("wait"), host_job="fit", controls=[dict(action="end")]),
        ]:
            with self.assertRaises(ValueError):
                host_jobs.select(raw, dict(host_jobs={"fit": "x"}))
        host_jobs.run(flow, path, *flow.load(path), "fit")
        self.assertFalse((path / host_jobs.WORK).exists())
        flow.set_paused(path, False)
        (path.parent / "fixture.py").write_text("raise SystemExit(0)")
        host_jobs.run(flow, path, *flow.load(path), "fit")
        self.assertEqual(
            host_jobs.menu(path, self.spec)["host_receipts"]["fit"]["status"], "changed"
        )
        self.assertFalse((path / host_jobs.WORK / "fit" / "worker.log").exists())

    def test_timeout_not_retried(self):
        path = self.setup_run("import time;time.sleep(10)", 1)
        flow.set_paused(path, False)
        host_jobs.run(flow, path, *flow.load(path), "fit")
        self.assertEqual(
            host_jobs.menu(path, self.spec)["host_receipts"]["fit"]["status"], "timeout"
        )
        receipt = path / host_jobs.WORK / "fit" / "receipt.json"
        before = receipt.read_bytes()
        host_jobs.run(flow, path, *flow.load(path), "fit")
        self.assertEqual(before, receipt.read_bytes())

    def test_unknown_and_malformed(self):
        path = self.setup_run()
        (path / host_jobs.WORK / "fit").mkdir(parents=True)
        self.assertEqual(
            host_jobs.menu(path, self.spec),
            {"host_jobs": {}, "host_receipts": {"fit": {"status": "unknown"}}},
        )
        for value in [{"accuracy": "raw"}, {"uid": 1}, {"accuracy": float("nan")}, {}]:
            with self.assertRaises(ValueError):
                host_jobs.metrics(self.spec["jobs"]["fit"], value)

    def test_options_are_closed(self):
        options = dict(loss=["a", "b"])
        self.assertEqual(host_jobs.validate_options(options, ["loss=b"]), {"loss": "b"})
        for v in [["loss=Z"], ["loss=a", "loss=b"], ["command=abc"], ["loss=../../x"]]:
            with self.assertRaises(ValueError):
                host_jobs.validate_options(options, v)

    def test_expired_does_not_start(self):
        path = self.setup_run()
        with patch.object(time, "time", return_value=self.spec["deadline"] + 1):
            with patch.object(
                astra, "lead", side_effect=AssertionError("asked after deadline")
            ):
                self.assertFalse(flow.run(path, resume=True))
                self.assertFalse(flow.summary(path)["team"]["can_decide"])
                self.assertFalse((path / host_jobs.WORK).exists())

    def test_failure_then_different_recipe(self):
        path = self.start(delegated(), start_paused=True)
        jobs = {}
        for name, code in [
            ("broken", 'raise ValueError("private diagnostic")'),
            ("recover", FIT),
        ]:
            file = path.parent / (name + ".py")
            file.write_text(code)
            jobs[name] = dict(
                script=str(file),
                pins={str(file): hashlib.sha256(file.read_bytes()).hexdigest()},
                description="拟合测试",
                metrics=["accuracy"],
                input={"rate": 0.1},
                seconds=8,
                memory_mb=256,
            )
        host_jobs.bind(
            flow, path, dict(deadline=int(time.time() + 90), effort="high", jobs=jobs)
        )
        self.turns = dict(review=[finish("通过")], dev=[finish("通过")])
        with patch.object(
            astra,
            "lead",
            side_effect=[
                dict(order("review", "dev"), host_job=""),
                dict(final("wait"), host_job="broken"),
                dict(final("wait"), host_job="recover"),
                dict(final(), host_job=""),
            ],
        ) as ask:
            self.assertTrue(flow.run(path, resume=True))
        packet = ask.call_args_list[-1].args[0]
        self.assertNotIn("private diagnostic", json.dumps(packet))
        self.assertEqual(packet["host_receipts"]["broken"], {"status": "failed"})
        self.assertEqual(packet["host_receipts"]["recover"]["status"], "ok")

    def test_unrelated_uncertain_does_not_block_host(self):
        path = self.setup_run()
        self.turns = dict(review=[TimeoutError()], dev=[finish("完成")])
        def answer(packet,cwd,timeout,*,effort):
            if not packet['previous']:
                return dict(order("review","dev"),host_job="")
            if "host_jobs" not in packet:
                return final("wait")
            return dict(final("wait"),host_job="fit" if "fit" in packet["host_jobs"] else "")
        with patch.object(astra,"lead",side_effect=answer):
            flow.run(path,resume=True)
        self.assertEqual(flow.summary(path)["team"]["host_receipts"]["fit"]["status"],"ok")
        self.assertEqual(flow.load(path)[1]["review"]["status"],"uncertain")

    def test_preserve_interrupted_only_after_lead_correction(self):
        path=self.start(delegated(),start_paused=True)
        folder=path/".team"/"review"
        folder.mkdir(parents=True)
        session=folder/".swarm-session.json"
        task=flow.load(path)[0]["tasks"][0]
        row={"checkpoint":"verified"}
        repair=[dict(sender="astra",decision="d",repair_for="16:AcknowledgedUncertain:1")]
        scope=dict(cwd=str(folder),modelProvider="tal",model=flow.swarm.MODELS[task['model']],reasoningEffort=flow.swarm.DEFAULT_EFFORT)
        meta=dict(scope=scope,thread_id="lost",valid=False)
        flow.save(session,meta)
        isolate=flow.team.isolate_interrupted_session
        isolate(flow,folder,task,row,[])
        isolate(flow,folder,task,{},repair)
        self.assertTrue(session.exists())
        flow.save(session,dict(meta,valid=True))
        isolate(flow,folder,task,row,repair)
        self.assertTrue(session.exists())
        flow.save(session,meta)
        isolate(flow,folder,task,row,repair)
        self.assertFalse(session.exists())
        self.assertEqual(json.loads(next(folder.glob(".interrupted-*")).read_text()),meta)
