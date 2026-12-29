import json
import subprocess
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import flow
import project
import board

SPEC = dict(
    include=["lib/", "test/test_pair.py"],
    tests=["test/test_pair.py"],
    write=["lib/a.py", "lib/b.py"],
    create=["lib/c.py"],
)
FILES = {
    "lib/a.py": "a=1\n",
    "lib/b.py": "b=2\n",
    "test/test_pair.py": "from lib.a import a\nfrom lib.b import b\ndef test_a(): assert a==3\ndef test_b(): assert b==4\n",
}


class Project(unittest.TestCase):
    def setUp(self):
        self.temp = flow.BASE / "tmp" / ("project-" + uuid4().hex)
        self.temp.mkdir(mode=0o700)
        self.spec = dict(SPEC)
        self.turns = []
        self.events = []

        @contextmanager
        def session(*args):
            def ask(text):
                self.events.append(text)
                reply = self.turns.pop(0)
                if isinstance(reply, BaseException):
                    raise reply
                if callable(reply):
                    reply = reply()
                return dict(
                    provider="tal",
                    model=flow.swarm.MODELS["flash"],
                    thread="abc",
                    reasoning_effort="max",
                    answer=json.dumps(reply),
                )

            yield ask

        for p in [
            patch.object(flow, "RUNS", self.temp / "runs"),
            patch.object(flow.swarm, "STATE", self.temp),
            patch.object(board, "RUNS", self.temp / "runs"),
            patch.object(flow.swarm, "conversation", session),
            patch.object(
                flow.swarm, "execute", side_effect=AssertionError("unexpected charge")
            ),
        ]:
            p.start()
            self.addCleanup(p.stop)

    def start(self):
        with patch.object(project, "snapshot", return_value=FILES):
            return flow.create(
                dict(mode="project", task="fix", project=self.spec), Path.cwd()
            )

    def test_workspace(self):
        repo = self.temp / "repo"
        flow.native.write_files(FILES, repo)
        for args in [["init", "-q"], ["add", "lib", "test"]]:
            subprocess.run(["git", *args], cwd=repo, check=True)
        (repo / "lib/a.py").write_text("a=9\n")
        (repo / "lib/extra.py").write_text("x=0\n")
        spec = project.validate(SPEC)
        self.assertEqual(project.snapshot(repo, spec), {**FILES, "lib/a.py": "a=9\n"})
        self.assertIn(
            "lib/extra.py", project.snapshot(repo, dict(spec, extra=["lib/extra.py"]))
        )
        (repo / "link.py").symlink_to(repo / "lib/a.py")
        with self.assertRaises(ValueError):
            project.snapshot(repo, dict(spec, extra=["link.py"]))
        (repo / "lib/a.py").write_text("api_key='example-untrusted-value'\n")
        with self.assertRaises(ValueError):
            project.snapshot(repo, spec)

    def test_scope(self):
        for change in [
            dict(include=["../"]),
            dict(write=["test/test_pair.py"]),
            dict(tests=[]),
            dict(extra=[".env"]),
            dict(create=["other.txt"]),
            dict(max_rounds=0),
            dict(max_repairs=True),
            dict(seconds=0),
            dict(seconds=43201),
            dict(seconds=False),
            dict(include=["data/"]),
            dict(shell="x"),
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                project.validate({**SPEC, **change})
        for action in [
            dict(tool="read_file", path="../a"),
            dict(tool="create_file", path="lib/a.py", content="x"),
            dict(
                tool="apply_patch", path="test/test_pair.py", old="assert", new="pass"
            ),
            dict(tool="run_shell", code="ls"),
            dict(tool="run_tests", args="-k xyz"),
        ]:
            with self.subTest(action=action), self.assertRaises(ValueError):
                project.edit(action, FILES.copy(), project.validate(SPEC))

    def test_cycle(self):
        path = self.start()
        self.turns = [
            {"tool": "list_files"},
            {"tool": "search_code", "query": "a=1"},
            {"tool": "read_file", "path": "lib/a.py"},
            {"tool": "apply_patch", "path": "lib/a.py", "old": "a=1", "new": "a=3"},
            {"tool": "run_tests"},
            {"tool": "apply_patch", "path": "lib/b.py", "old": "b=2", "new": "b=4"},
            {"tool": "create_file", "path": "lib/c.py", "content": "c = 5"},
            {"tool": "run_tests"},
            {"tool": "finish", "summary": "修正两个模块"},
        ]
        self.assertTrue(flow.run(path))
        row = flow.load(path)[1]["patch"]
        self.assertIn("test_b", self.events[5])
        self.assertEqual(row["validation"]["passed"], 2)
        self.assertEqual(row["validation"]["baseline"], 0)
        self.assertIn("+++ b/lib/c.py", row["validation"]["diff"])
        self.assertEqual(row["rounds"], 9)
        self.assertTrue(row["validation"]["replayed"])
        self.assertEqual(
            board.detail(path.name)["tasks"][0]["events"][-1]["tool"], "finish"
        )
        row["validation"]["replayed"] = False
        flow.save(path / "patch.json", row)
        with self.assertRaises(ValueError):
            flow.load(path)

    def test_pause_continue(self):
        self.spec["seconds"] = 43200
        path = self.start()

        def pause():
            self.assertEqual(
                board.control(path.name, "pause", {}), (200, {"paused": True})
            )
            return dict(tool="apply_patch", path="lib/a.py", old="a=1", new="a=3")

        self.turns = [pause]
        self.assertFalse(flow.run(path))
        row = flow.load(path)[1]["patch"]
        self.assertEqual((row["status"], row["rounds"]), ("pending", 1))
        self.assertTrue(board.detail(path.name)["paused"])
        with patch.object(board, "launch", return_value=123) as launch:
            self.assertEqual(board.control(path.name, "resume", {})[0], 202)
            launch.assert_called_once()
        self.assertFalse(board.detail(path.name)["paused"])
        self.turns = [
            dict(tool="apply_patch", path="lib/b.py", old="b=2", new="b=4"),
            dict(tool="run_tests"),
            dict(tool="finish", summary="ok"),
        ]
        self.assertTrue(flow.run(path, resume=True))
        r = flow.load(path)[1]["patch"]
        self.assertEqual((r["attempts"], r["rounds"]), (1, 4))
        self.assertGreaterEqual(r["elapsed"], row["elapsed"])
        self.assertTrue(r["validation"]["replayed"])

    def test_timeout_no_rebill(self):
        path = self.start()
        self.turns = [TimeoutError("test")]
        self.assertFalse(flow.run(path))
        self.assertFalse(flow.run(path, resume=True))
        self.assertEqual(flow.load(path)[1]["patch"]["status"], "uncertain")
        self.assertEqual(len(self.events), 1)

    def test_no_fake_success(self):
        path = self.start()

        def pause():
            flow.set_paused(path, True)
            return dict(tool="list_files")

        self.turns = [dict(tool="finish", summary="all passed")] * 3 + [pause]
        self.assertFalse(flow.run(path))
        row = flow.load(path)[1]["patch"]
        self.assertEqual(row["phase"], "paused")
        self.assertNotIn("answer", row)
        self.assertTrue(all(not e["ok"] for e in row["events"][:3]))
        self.assertIn("warning", json.loads(self.events[3]))

    def test_time_only_project(self):
        self.spec["seconds"] = 43200
        path = self.start()
        plan = flow.load(path)[0]["tasks"][0]["project"]
        self.assertEqual(plan["seconds"], 43200)
        self.assertNotIn("max_rounds", plan)
        self.assertNotIn("max_repairs", plan)
        self.turns = [
            dict(tool="apply_patch", path="lib/a.py", old=f"={i}", new=f"={i + 1}")
            for i in range(1, 32)
        ]
        self.turns += [dict(tool="run_tests")] * 6
        self.turns += [
            dict(tool="apply_patch", path="lib/a.py", old="=32", new="=3"),
            dict(tool="apply_patch", path="lib/b.py", old="=2", new="=4"),
            dict(tool="run_tests"),
            dict(tool="finish", summary="fixed"),
        ]
        self.assertTrue(flow.run(path))
        row = flow.load(path)[1]["patch"]
        self.assertEqual((row["rounds"], row["repairs"]), (41, 6))
        self.assertTrue(row["validation"]["replayed"])
        self.assertIn("remaining_seconds", json.loads(self.events[-1]))
        self.assertNotIn("remaining", json.loads(self.events[-1]))

    def test_resume_preserves_active_time(self):
        self.spec["seconds"] = 43200
        path = self.start()

        def pause():
            flow.set_paused(path, True)
            return dict(tool="list_files")

        self.turns = [pause]
        self.assertFalse(flow.run(path))
        row = flow.load(path)[1]["patch"]
        row["elapsed"] = 43200
        flow.save(path / "patch.json", row)
        self.assertFalse(flow.run(path, resume=True))
        self.assertEqual(flow.load(path)[1]["patch"]["error"], "TimeLimit")
        self.assertEqual(len(self.events), 1)

    def test_round_budget_and_stale_tests(self):
        self.spec["max_rounds"] = 2
        path = self.start()
        self.turns = [{"tool": "read_file", "path": "lib/a.py"}, {"tool": "list_files"}]
        self.assertFalse(flow.run(path))
        row = flow.load(path)[1]["patch"]
        self.assertEqual(row["error"], "RoundLimit")
        self.assertEqual(len(self.events), 2)

    def test_snapshot_integrity(self):
        path = self.start()
        flow.save(path / ".project/patch/snapshot.json", {})
        self.assertFalse(flow.run(path))
        self.assertFalse(self.events)
        self.spec["snapshot_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "changed"):
            self.start()

    def test_repair_budget(self):
        self.spec["max_repairs"] = 1
        path = self.start()
        self.turns = [
            dict(tool="apply_patch", path="lib/a.py", old="=1", new="=2"),
            dict(tool="run_tests"),
            dict(tool="apply_patch", path="lib/a.py", old="=2", new="=3"),
            dict(tool="run_tests"),
        ]
        self.assertFalse(flow.run(path))
        self.assertEqual(flow.load(path)[1]["patch"]["error"], "RepairLimit")

    def test_interrupt_rechecks_once_without_finishing(self):
        self.spec["create"] = ["test/test_extra.py"]
        path = self.start()
        self.turns = [
            dict(tool="apply_patch", path="lib/a.py", old="a=1", new="a=3"),
            dict(tool="apply_patch", path="lib/b.py", old="b=2", new="b=4"),
            dict(
                tool="create_file",
                path="test/test_extra.py",
                content="def test_ok(): assert True\ndef test_bad(): assert False\n",
            ),
            RuntimeError("turn completed, error=None, empty=True"),
        ]
        self.assertFalse(flow.run(path))
        self.assertFalse(flow.run(path, resume=True))
        task = board.detail(path.name)["tasks"][0]
        self.assertEqual(
            (task["status"], task["error"]), ("uncertain", "EmptyModelReply")
        )
        self.assertEqual((task["rounds"], len(self.events), task["repairs"]), (4, 4, 0))
        v = task["validation"]
        self.assertFalse(v["stale"])
        self.assertEqual(v["fixed"], dict(passed=2, total=2, missing=0))
        self.assertEqual(v["added"], dict(passed=1, total=2, missing=0))
        self.assertEqual(v["auto"], "interrupt")
        self.assertFalse(v["replayed"])
        self.assertEqual([e["tool"] for e in task["events"]].count("auto_tests"), 1)
        self.assertFalse((path / ".project/patch/1/candidate.diff").exists())

    def test_stable_during_wait_reuses_results_but_replays_finish(self):
        import time

        path = self.start()

        def wait_for_check():
            deadline = time.monotonic() + 18
            while time.monotonic() < deadline:
                row = json.loads((path / "patch.json").read_text())
                if row.get("validation", {}).get("auto") == "stable":
                    return dict(tool="run_tests")
                time.sleep(0.02)
            raise AssertionError("no test result while the model was still busy")

        self.turns = [
            dict(tool="apply_patch", path="lib/a.py", old="a=1", new="a=3"),
            dict(tool="apply_patch", path="lib/b.py", old="b=2", new="b=4"),
            wait_for_check,
            dict(tool="finish", summary="ok"),
        ]
        with (
            patch.object(flow.developer, "STABLE_SECONDS", 0.2),
            patch.object(flow.native, "run", wraps=flow.native.run) as checked,
        ):
            self.assertTrue(flow.run(path))
        self.assertEqual(
            checked.call_count, 3
        )  # baseline, automatic check, clean replay
        row = flow.load(path)[1]["patch"]
        self.assertEqual(len(self.events), 4)
        self.assertTrue(row["validation"]["replayed"])
        self.assertTrue(row["events"][-2]["reused"])

    def test_recheck_failure_preserves_interruption(self):
        path = self.start()
        self.turns = [
            dict(tool="apply_patch", path="lib/a.py", old="a=1", new="a=3"),
            TimeoutError("model"),
        ]
        native_run = flow.native.run

        def unavailable(files, tests, folder, timeout):
            if folder.name != "baseline":
                raise OSError("fixture")
            return native_run(files, tests, folder, timeout)

        with patch.object(flow.native, "run", side_effect=unavailable):
            self.assertFalse(flow.run(path))
        row = flow.load(path)[1]["patch"]
        self.assertEqual((row["status"], row["error"]), ("uncertain", "TimeoutError"))
        self.assertTrue(row["validation"]["stale"])
        self.assertEqual(row["validation"]["check_error"], "OSError")
        self.assertEqual(len(self.events), 2)

    def test_older_plans_no_recheck(self):
        path = self.start()
        payload = flow.payload_for(path)
        payload.pop("project_autocheck", None)
        flow.save(
            path / ".plan.json", dict(payload=payload, checksum=flow.digest(payload))
        )
        self.turns = [
            dict(tool="apply_patch", path="lib/a.py", old="a=1", new="a=3"),
            RuntimeError("empty response"),
        ]
        self.assertFalse(flow.run(path))
        row = flow.load(path)[1]["patch"]
        self.assertTrue(row["validation"]["stale"])
        self.assertEqual(len(row["events"]), 1)

    def test_interrupt_after_run_tests_no_double_test(self):
        path = self.start()
        self.turns = [
            dict(tool="apply_patch", path="lib/a.py", old="a=1", new="a=3"),
            dict(tool="run_tests"),
            RuntimeError("empty response"),
        ]
        with patch.object(flow.native, "run", wraps=flow.native.run) as checked:
            self.assertFalse(flow.run(path))
        self.assertEqual(checked.call_count, 2)
        row = flow.load(path)[1]["patch"]
        self.assertEqual(row["status"], "uncertain")
        self.assertNotIn("auto", row["validation"])
        self.assertEqual(row["validation"]["fixed"]["passed"], 1)

    def test_missing_fixed_cases_stay_in_denominator(self):
        fixed, added = flow.developer.split_counts(
            {"cases": {"test_a.py::a": "failed", "test_a.py::b": "failed"}},
            {"cases": {"test_a.py::a": "passed", "test/test_more.py::a": "passed"}},
            ["test/test_more.py"],
        )
        self.assertEqual(fixed, dict(passed=1, total=2, missing=1))
        self.assertEqual(added, dict(passed=1, total=1, missing=0))

    def test_interruption_during_pause_does_not_start_test(self):
        path = self.start()

        def stop():
            flow.set_paused(path, True)
            raise RuntimeError("empty response")

        self.turns = [
            dict(tool="apply_patch", path="lib/a.py", old="a=1", new="a=3"),
            stop,
        ]
        self.assertFalse(flow.run(path))
        row = flow.load(path)[1]["patch"]
        self.assertEqual(row["status"], "uncertain")
        self.assertTrue(row["validation"]["stale"])
        self.assertNotIn("auto", row["validation"])
