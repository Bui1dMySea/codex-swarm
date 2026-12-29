import json
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import typer
from typer.testing import CliRunner

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import flow


def node(name, *needs, **kw):
    return dict(id=name, task=f"job {name}", needs=list(needs), **kw)


def ok(job, cwd, timeout):
    return dict(
        provider="tal",
        model=flow.swarm.MODELS[job["model"]],
        answer="answer:" + job["task"][:50],
        thread=uuid4().hex,
    )


class FlowTests(unittest.TestCase):
    def setUp(self):
        tmp = flow.swarm.STATE / "offline-tests" / uuid4().hex
        for obj, name, value in [
            (flow, "RUNS", tmp / "runs"),
            (flow.swarm, "STATE", tmp / "locks"),
        ]:
            p = patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        mock = patch.object(flow.swarm, "execute", side_effect=ok)
        self.execute = mock.start()
        self.addCleanup(mock.stop)

    def start(self, tasks, **opts):
        return flow.create({"tasks": tasks, **opts}, Path.cwd())

    def test_manual_batch_completion(self):
        p = self.start([node("a"), node("b", "a")])
        self.assertTrue(flow.run(p))
        entry = flow.complete(p, "复核了两份交付")
        self.assertEqual(flow.summary(p)["closure"], entry)
        with self.assertRaisesRegex(ValueError, "completed"):
            flow.terminate(p, "误操作")
        self.assertTrue(flow.run(p, resume=True))
        self.assertEqual(self.execute.call_count, 2)
        with self.assertRaisesRegex(RuntimeError, "completed"):
            flow.set_paused(p, False)

    def test_complete_cli_requires_evidence_and_replies_once(self):
        p = self.start([node("a")])
        self.assertTrue(flow.run(p))
        app = typer.Typer()
        app.command()(flow.main)
        runner = CliRunner()
        args = ["--complete", p.name]
        self.assertNotEqual(runner.invoke(app, args).exit_code, 0)
        self.assertIsNone(flow.summary(p)["closure"])
        result = runner.invoke(app, args + ["--reason", "已核对原始交付"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("已完成", result.stdout)
        entry = json.loads(result.stdout)["closure"]
        self.assertTrue(entry["terminal"])
        status = runner.invoke(app, ["--status", p.name])
        self.assertEqual(json.loads(status.stdout)["closure"], entry)
        self.assertIn("已完成", status.stdout)
        self.assertEqual(self.execute.call_count, 1)

    def test_termination_cli_archives_incomplete_run_once(self):
        p = self.start([node("a"), node("b", "a")])
        app = typer.Typer()
        app.command()(flow.main)
        invoke = CliRunner().invoke
        args = ["--terminate", p.name]
        for extra in ([], ["--reason", " "], ["--complete", p.name, "--reason", "错"]):
            self.assertNotEqual(invoke(app, args + extra).exit_code, 0)
        args += ["--reason", "用户终止本轮"]
        with flow.lock(p):
            self.assertNotEqual(invoke(app, args).exit_code, 0)
        self.assertIsNone(flow.owner.closure(p))
        result = invoke(app, args)
        self.assertEqual(result.exit_code, 0, result.output)
        entry = json.loads(result.stdout)["closure"]
        self.assertEqual(entry["action"], "terminate")
        self.assertTrue(entry["terminal"])
        self.assertEqual(entry["reply"], "已终止")
        self.assertEqual(flow.terminate(p, "新的理由"), entry)
        self.assertEqual(flow.owner.history(p), [entry])
        self.assertEqual(flow.summary(p)["completed"], 0)
        self.assertEqual(flow.summary(p)["closure"], entry)
        with self.assertRaisesRegex(ValueError, "terminated"):
            flow.complete(p, "误操作")
        with self.assertRaisesRegex(RuntimeError, "terminated"):
            flow.integrate(p)
        read = invoke(app, ["--resume", p.name, "--retry-uncertain"])
        self.assertEqual(json.loads(read.stdout)["closure"], entry)
        flow.run(p, resume=True, retry_uncertain=True)
        self.execute.assert_not_called()

    def test_invalid_before_calls(self):
        for tasks in [
            [],
            [node("a", "a")],
            [node("a", "b"), node("b", "a")],
            [node("a", "bad")],
            [node("a"), node("a")],
            [node("../x")],
            [node("a", model="sol")],
            [node("x", model="terra", hard_reason=" ")],
            [node("a", provider="openai")],
            [node("a", role="madeup")],
            [node("a", model="openai")],
            [node("a", "b", "b"), node("b")],
        ]:
            with self.subTest(tasks=tasks), self.assertRaises(ValueError):
                self.start(tasks)
        self.execute.assert_not_called()

    def test_batch_limits(self):
        tasks = [
            node(f"{m}-{i}", model=m, hard_reason="offline check")
            for m, n in [("flash", 21), ("sol", 11), ("terra", 11)]
            for i in range(n)
        ]
        waves = flow.preview(flow.parse({"tasks": tasks}))
        self.assertEqual(list(map(len, waves)), [40, 3])
        self.assertEqual(
            list(map(len, flow.preview(flow.parse({"tasks": tasks, "parallel": 3})))),
            [3] * 14 + [1],
        )
        self.execute.assert_not_called()

    def test_review_is_parallel_and_blind(self):
        plan = flow.parse({"mode": "review", "task": "check original"})
        self.assertEqual(len(plan["tasks"]), 2)
        gate = threading.Barrier(2, timeout=4)

        def both(job, cwd, timeout):
            self.assertIn("check original", job["task"])
            self.assertNotIn("answer:", job["task"])
            gate.wait()
            return ok(job, cwd, timeout)

        self.execute.side_effect = both
        path = flow.create(plan, Path.cwd())
        self.assertTrue(flow.run(path))
        self.assertTrue(flow.run(path))
        self.assertEqual(self.execute.call_count, 2)

    def test_templates_and_dependency_only(self):
        for mode, sizes in [("challenge", [1, 1, 1]), ("development", [1, 2])]:
            self.assertEqual(
                list(map(len, flow.preview(flow.parse(dict(mode=mode, task="x"))))),
                sizes,
            )
        path = self.start(
            [node("end", "mid"), node("mid", "first"), node("first"), node("other")]
        )

        def reply(job, cwd, timeout):
            row = ok(job, cwd, timeout)
            row["answer"] = "RESULT-" + next(
                x for x in ["first", "mid", "end", "other"] if "job " + x in job["task"]
            )
            return row

        self.execute.side_effect = reply
        self.assertTrue(flow.run(path))
        prompts = [c.args[0]["task"] for c in self.execute.call_args_list]
        self.assertIn("RESULT-mid", prompts[-1])
        self.assertNotIn("RESULT-other", prompts[-1])
        self.assertNotIn("RESULT-first", prompts[-1])
        self.assertIn("RESULT-first", prompts[-2])

    def test_retry_and_resume(self):
        path = self.start(
            [node("one"), node("two", "one"), node("three", "two"), node("independent")]
        )

        def fail(job, cwd, timeout):
            if "job two" in job["task"]:
                raise ConnectionRefusedError("unavailable")
            return ok(job, cwd, timeout)

        self.execute.side_effect = fail
        with patch.object(flow.time, "sleep"):
            self.assertFalse(flow.run(path))
        self.assertEqual(self.execute.call_count, 4)
        self.assertEqual(flow.summary(path)["blocked"], ["three"])
        self.execute.side_effect = ok
        self.assertTrue(flow.run(path))
        self.assertEqual(self.execute.call_count, 6)
        self.assertEqual(flow.summary(path)["completed"], 4)

    def test_no_retry_on_route_or_ambiguous(self):
        path = self.start([node("a"), node("b", "a")])
        self.execute.side_effect = RuntimeError("TAL route mismatch")
        self.assertFalse(flow.run(path))
        self.assertEqual(self.execute.call_count, 1)
        self.execute.side_effect = TimeoutError("uncertain")
        self.assertFalse(flow.run(path))
        self.assertFalse(flow.run(path))
        self.assertEqual(self.execute.call_count, 2)
        self.execute.side_effect = ok
        self.assertTrue(flow.run(path, retry_uncertain=True))
        self.assertEqual(self.execute.call_count, 4)

    def test_lost_checkpoint_not_rebilled(self):
        path = self.start([node("x")])
        self.assertTrue(flow.run(path))
        (path / "x.json").rename(path / "x.missing")
        with self.assertRaises(ValueError):
            flow.run(path)
        self.assertEqual(self.execute.call_count, 1)

    def test_interrupted_checkpoint_and_bad_cwd(self):
        path = self.start([node("x"), node("y", "x")])
        flow.save(
            path / "x.json", dict(id="x", run=path.name, status="running", attempts=1)
        )
        self.assertFalse(flow.run(path))
        self.execute.assert_not_called()
        with (
            patch.object(Path, "cwd", return_value=flow.ROOT / "example_project"),
            self.assertRaises(ValueError),
        ):
            flow.run(path, retry_uncertain=True)
        self.assertTrue(flow.run(path, retry_uncertain=True))
        self.assertEqual(json.loads((path / "x.json").read_text())["attempts"], 2)

    def test_reject_wrong_response_and_changed_plan(self):
        path = self.start([node("x"), node("y", "x")])
        self.execute.side_effect = lambda *args: dict(ok(*args), provider="openai")
        self.assertFalse(flow.run(path))
        self.assertEqual(self.execute.call_count, 1)
        meta = json.loads((path / ".plan.json").read_text())
        meta["payload"]["plan"]["tasks"][0]["task"] = "changed"
        flow.save(path / ".plan.json", meta)
        with self.assertRaises(ValueError):
            flow.run(path)
        self.assertEqual(self.execute.call_count, 1)

    def test_reject_corrupt_result_and_lock(self):
        path = self.start([node("x")])
        with flow.lock(path), self.assertRaises(RuntimeError):
            flow.run(path)
        self.assertTrue(flow.run(path))
        (path / "x.json").write_text("{}")
        with self.assertRaises(ValueError):
            flow.run(path)
        self.assertEqual(self.execute.call_count, 1)


if __name__ == "__main__":
    unittest.main()
