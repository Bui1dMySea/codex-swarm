import json
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import flow
import project


class Combined(unittest.TestCase):
    def setUp(self):
        self.temp = flow.BASE / "tmp" / ("integration-" + uuid4().hex)
        self.a = {
            "a.py": "a=1\n",
            "test/test_a.py": "from a import a\ndef test_a(): assert a==3\n",
        }
        self.b = {
            "b.py": "b=1\n",
            "test/test_b.py": "from b import b\ndef test_b(): assert b==3\n",
        }
        self.barrier = threading.Barrier(2, timeout=35)

        @contextmanager
        def session(job, *args):
            name = job["task"]
            turns = iter(
                [
                    dict(tool="apply_patch", path=f"{name}.py", old="=1", new="=3"),
                    dict(tool="run_tests"),
                    dict(tool="finish", summary="ok"),
                ]
            )
            self.barrier.wait()

            def ask(text):
                return dict(
                    provider="tal",
                    model=flow.swarm.MODELS["flash"],
                    thread=name,
                    reasoning_effort="max",
                    answer=json.dumps(next(turns)),
                )

            yield ask

        def snapshot(cwd, spec):
            return self.a if "a.py" in spec["write"] else self.b

        for p in [
            patch.object(flow, "RUNS", self.temp / "runs"),
            patch.object(project, "snapshot", side_effect=snapshot),
            patch.object(flow.swarm, "conversation", session),
            patch.object(
                flow.swarm, "execute", side_effect=AssertionError("unwanted charge")
            ),
        ]:
            p.start()
            self.addCleanup(p.stop)

    def start(self, one, two):
        plan = {
            "tasks": [
                dict(
                    id=str(i),
                    task=name,
                    project=dict(
                        include=[name + ".py"],
                        tests=["test/test_" + name + ".py"],
                        write=[name + ".py"],
                    ),
                )
                for i, name in enumerate([one, two])
            ]
        }
        path = flow.create(plan, Path.cwd())
        self.assertTrue(flow.run(path))
        return path

    def test_integration_and_drift(self):
        path = self.start("a", "b")
        res = flow.integrate(path)
        self.assertTrue(res["ok"])
        self.assertEqual(res["total"], 2)
        self.assertEqual(res["files"], ["a.py", "b.py"])
        self.a["a.py"] = "a=99\n"
        with self.assertRaisesRegex(ValueError, "drift"):
            flow.integrate(path)

    def test_collision(self):
        path = self.start("a", "a")
        with self.assertRaisesRegex(ValueError, "conflict"):
            flow.integrate(path)
