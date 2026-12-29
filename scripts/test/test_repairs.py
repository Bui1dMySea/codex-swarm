"""Single-file repair scheduling. Model replies are local fixtures."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board
import flow
import sandbox
from test_v2 import sample, response


def reply(job, operation, **extra):
    return dict(
        response(job, Path.cwd(), 5),
        answer=json.dumps(
            dict(
                file="score.py",
                content="def score(x):\n    return x" + operation + "\n",
                **extra,
            )
        ),
    )


class Repairs(unittest.TestCase):
    def setUp(self):
        self.root = flow.swarm.STATE / "offline-tests" / uuid4().hex
        for obj, key, val in [
            (flow, "RUNS", self.root),
            (board, "RUNS", self.root),
            (flow.swarm, "STATE", self.root / "slots"),
        ]:
            p = patch.object(obj, key, val)
            p.start()
            self.addCleanup(p.stop)
        self.execute = self.enterContext(patch.object(flow.swarm, "execute"))

    def create(self, **options):
        return flow.create(
            dict(mode="sandbox", task="加一", sandbox=sample(), **options), Path.cwd()
        )

    def test_normalization(self):
        spec = sample()
        self.assertEqual(
            sandbox.candidate(
                spec, json.dumps(dict(file="score.py", function="score", content="abc"))
            ),
            "abc\n",
        )
        for raw in [
            '{"file":"score.py","content":"x","function":"other"}',
            '{"file":"wrong.py","content":"x","function":"score"}',
            '{"file":"score.py","content":"x","function":"score","ignore":true}',
            '{"file":"score.py","file":"score.py","content":"x"}',
        ]:
            with self.assertRaises(ValueError):
                sandbox.candidate(spec, raw)

    def test_failure_feedback_on_flash_then_real_wasi_success(self):
        path = flow.create(
            dict(
                series="DEMO",
                tasks=[
                    dict(
                        id="a",
                        task="修复",
                        sandbox=sample(),
                        model="sol",
                        hard_reason="offline test",
                    ),
                    dict(id="review", task="检查", needs=["a"]),
                ],
            ),
            Path.cwd(),
        )

        def model(job, *args):
            if self.execute.call_count == 1:
                self.assertEqual(job["model"], "sol")
                return reply(job, "*2", function="score")
            if self.execute.call_count == 2:
                self.assertEqual(job["model"], "flash")
                self.assertIn("return x*2", job["task"])
                self.assertIn("errors", job["task"])
                return reply(job, "+1", function="score")
            self.assertIn("2/2", job["task"])
            return response(job, *args)

        self.execute.side_effect = model
        self.assertTrue(flow.run(path))
        self.assertEqual(self.execute.call_count, 3)
        r = board.detail(path.name)
        self.assertEqual(r["series"], "DEMO")
        self.assertEqual(r["tasks"][0]["auto_repairs"], 1)
        self.assertTrue(r["tasks"][0]["validation"]["normalized_function"])
        self.assertEqual(flow.load(path)[1]["a"]["model"], flow.swarm.MODELS["flash"])

    def test_limit_and_pause(self):
        path = self.create()

        def model(job, *_):
            if self.execute.call_count == 1:
                flow.set_paused(path, True)
            return reply(job, "*2")

        self.execute.side_effect = model
        self.assertFalse(flow.run(path))
        self.assertEqual(self.execute.call_count, 1)
        self.assertTrue(flow.load(path)[1]["patch"]["repair_pending"])
        self.assertFalse(flow.run(path, resume=True))
        self.assertEqual(self.execute.call_count, 3)
        row = flow.load(path)[1]["patch"]
        self.assertEqual((row["status"], row["auto_repairs"]), ("failed", 2))
        self.assertTrue((path / ".attempts/patch/2.json").is_file())

    def test_legacy_unknown_and_host_error(self):
        path = self.create()
        payload = flow.payload_for(path)
        payload["plan"].pop("sandbox_repairs")
        flow.save(
            path / ".plan.json", dict(payload=payload, checksum=flow.digest(payload))
        )
        self.execute.side_effect = lambda job, *_: reply(job, "*2")
        self.assertFalse(flow.run(path))
        self.assertEqual(self.execute.call_count, 1)
        with patch.object(
            sandbox,
            "verify",
            return_value=dict(passed=0, total=2, error="沙箱执行失败", tests=[]),
        ):
            self.assertFalse(flow.run(self.create()))
        self.assertEqual(self.execute.call_count, 2)
        self.execute.side_effect = TimeoutError()
        self.assertFalse(flow.run(self.create()))
        self.assertEqual(self.execute.call_count, 3)
        for n in [-1, 3, True, 1.5]:
            with self.assertRaises(ValueError):
                self.create(sandbox_repairs=n)
