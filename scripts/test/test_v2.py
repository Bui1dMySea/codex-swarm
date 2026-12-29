import http.client
import json
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import flow
import board


def sample():
    return dict(
        file="score.py",
        source="def score(x):\n    return x-1\n",
        function="score",
        cases=[
            dict(name="零值", args=[0], expected=1),
            dict(name="负数", args=[-3], expected=-2),
        ],
    )


def response(job, cwd, timeout):
    return dict(
        provider="tal",
        model=flow.swarm.MODELS[job["model"]],
        reasoning_effort="max",
        answer="OK",
    )


class V2(unittest.TestCase):
    def setUp(self):
        self.root = flow.swarm.STATE / "offline-tests" / uuid4().hex
        for obj, key, val in [
            (flow, "RUNS", self.root),
            (board, "RUNS", self.root),
            (flow.swarm, "STATE", self.root / "slots"),
        ]:
            change = patch.object(obj, key, val)
            change.start()
            self.addCleanup(change.stop)
        mock = patch.object(flow.swarm, "execute", side_effect=response)
        self.execute = mock.start()
        self.addCleanup(mock.stop)

    def create(self, *tasks):
        return flow.create(dict(tasks=list(tasks)), Path.cwd())

    def test_real_wasi_red_green_and_history(self):
        path = flow.create(
            dict(mode="development", task="加一", sandbox=sample(), sandbox_repairs=0),
            Path.cwd(),
        )

        def answer(job, *rest):
            result = response(job, *rest)
            if self.execute.call_count <= 2:
                self.assertIn("def score(x)", job["task"])
                op = "*2" if self.execute.call_count == 1 else "+1"
                result["answer"] = json.dumps(
                    dict(
                        file="score.py",
                        content="def score(x):\n    return x" + op + "\n",
                    )
                )
            return result

        self.execute.side_effect = answer
        self.assertFalse(flow.run(path))
        self.assertEqual(self.execute.call_count, 1)
        row = board.detail(path.name)["tasks"][0]
        self.assertEqual(row["error"], "TestsFailed")
        self.assertEqual(row["validation"]["passed"], 0)
        self.assertIn("+    return x*2", row["validation"]["diff"])
        self.assertTrue(flow.run(path, only="patch"))
        self.assertEqual(self.execute.call_count, 4)
        out = board.detail(path.name)["tasks"][0]
        self.assertEqual(out["validation"]["passed"], 2)
        self.assertEqual(out["validation"]["baseline"], 0)
        self.assertEqual(out["attempts"], 2)
        self.assertIn("return x*2", self.execute.call_args_list[1].args[0]["task"])
        self.assertIn("2/2", self.execute.call_args_list[-1].args[0]["task"])
        self.assertEqual(out["sandbox"]["source"], sample()["source"])
        self.assertTrue((path / ".attempts/patch/1.json").is_file())
        row = json.loads((path / "patch.json").read_text())
        row["validation"]["passed"] = 0
        flow.save(path / "patch.json", row)
        with self.assertRaises(ValueError):
            flow.load(path)

    def test_bad_plans_and_no_host_files(self):
        for override in [
            dict(file="../escape.py"),
            dict(file="/tmp/unsafe.py"),
            dict(cases=[]),
            dict(command="echo"),
            dict(source=""),
            dict(function="x()"),
            dict(cases=[dict(args=[], expected=float("nan"))]),
        ]:
            with self.subTest(override=override), self.assertRaises(ValueError):
                flow.parse(
                    dict(mode="sandbox", task="x", sandbox={**sample(), **override})
                )
        with self.assertRaises(ValueError):
            flow.parse(dict(mode="sandbox", task="x"))
        with self.assertRaises(ValueError):
            flow.parse(dict(mode="review", task="x", sandbox=sample()))
        self.execute.assert_not_called()
        path = flow.create(dict(mode="sandbox", task="x", sandbox=sample()), Path.cwd())
        self.execute.side_effect = lambda *a: dict(
            response(*a),
            answer=json.dumps({"file": "../other.py", "content": "print(1)"}),
        )
        self.assertFalse(flow.run(path))
        self.assertEqual(flow.summary(path)["status"]["patch"], "failed")
        self.assertFalse((path / "other.py").exists())

    def test_pause_then_resume_without_replaying(self):
        path = self.create(dict(id="a", task="a"), dict(id="b", task="b", needs=["a"]))

        def pause(*a):
            flow.set_paused(path, True)
            return response(*a)

        self.execute.side_effect = pause
        self.assertFalse(flow.run(path))
        self.assertTrue(board.detail(path.name)["paused"])
        self.assertEqual(flow.summary(path)["status"], {"a": "done", "b": "pending"})
        self.execute.side_effect = response
        flow.set_paused(path, False)
        self.assertTrue(flow.run(path, only=""))
        self.assertEqual(self.execute.call_count, 2)

    def test_selected_retry_only(self):
        path = self.create(
            *[dict(id=x, task=x) for x in "ab"], dict(id="c", task="c", needs=["a"])
        )
        self.execute.side_effect = RuntimeError("upstream")
        self.assertFalse(flow.run(path))
        self.execute.side_effect = response
        self.assertFalse(flow.run(path, only="a"))
        self.assertEqual(self.execute.call_count, 4)
        self.assertEqual(
            flow.summary(path)["status"], dict(a="done", b="failed", c="done")
        )
        with self.assertRaises(ValueError):
            flow.run(path, only="a")

    def test_controls(self):
        path = self.create(dict(id="a", task="x"))
        server = board.ThreadingHTTPServer(("127.0.0.1", 0), board.Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        headers = {
            "Host": "localhost:63807",
            "Origin": "http://localhost:63807",
            "Sec-Fetch-Site": "same-origin",
            "Content-Type": "application/json",
            "X-Tal-Swarm": "2",
        }

        def post(action, body=None, **custom):
            conn = http.client.HTTPConnection(*server.server_address, timeout=3)
            try:
                conn.request(
                    "POST",
                    "/api/run/" + path.name + "/" + action,
                    json.dumps(body or {}),
                    {**headers, **custom},
                )
                res = conn.getresponse()
                res.read()
                return res.status
            finally:
                conn.close()

        for h in [
            {"Origin": "http://elsewhere"},
            {"Origin": ""},
            {"X-Tal-Swarm": ""},
            {"Sec-Fetch-Site": "cross-site"},
            {"Content-Type": "text/plain"},
        ]:
            self.assertEqual(post("pause", **h), 403)
        self.assertEqual(post("pause", dict(cmd="id")), 400)
        self.assertEqual(post("pause"), 200)
        self.assertTrue(board.detail(path.name)["paused"])
        with patch.object(board, "launch", return_value=123) as launch:
            self.assertEqual(post("resume"), 202)
            self.assertEqual(launch.call_count, 1)
            flow.set_paused(path, False)
            self.execute.side_effect = TimeoutError("unknown")
            self.assertFalse(flow.run(path))
            self.assertEqual(post("retry", dict(task="a", attempts=1)), 409)
            self.assertEqual(post("retry", dict(task="a", attempts=1, ack=True)), 202)
            self.assertEqual(post("retry", dict(task="a", attempts=0, ack=True)), 409)
            with flow.lock(path):
                self.assertEqual(
                    post("retry", dict(task="a", attempts=1, ack=True)), 409
                )
            self.assertEqual(launch.call_count, 2)

    def test_create_paused(self):
        path = flow.create(
            dict(mode="sandbox", task="修复", sandbox=sample()),
            Path.cwd(),
            start_paused=True,
        )
        self.assertTrue(flow.summary(path)["paused"])
        self.assertFalse(flow.run(path))
        self.execute.assert_not_called()

    def test_read_only_and_limits(self):
        import sandbox

        contract = sample()
        contract["cases"] = [dict(args=[i], expected=True) for i in range(5)]
        candidate = """def score(x):
    import os
    if x==0:
        return set(os.environ)=={'PYTHONHOME','PYTHONUTF8'}
    try:
        if x==1: open('/work/score.py','w')
        if x==2: open('/work/../control.json')
        if x==3: __import__('socket').socket()
        if x==4: __import__('subprocess').run(['/usr/bin/true'])
    except (OSError,ImportError,NotImplementedError,AttributeError) as e:
        return bool(type(e).__name__)
    return False
"""
        res = sandbox.verify(
            contract,
            json.dumps(dict(file="score.py", content=candidate)),
            self.root / "limits",
        )
        self.assertEqual(res["passed"], 5, res)
        res = sandbox.verify(
            contract,
            json.dumps(
                dict(file="score.py", content="def score(x):\n    while True: pass")
            ),
            self.root / "loop",
        )
        self.assertIn("OUT_OF_FUEL", res["error"])
        self.assertEqual(res["passed"], 0)

    def test_pause_stops_automatic_retry(self):
        path = self.create(dict(id="x", task="x"))

        def busy(*a):
            flow.set_paused(path, True)
            raise ConnectionRefusedError("offline")

        self.execute.side_effect = busy
        with patch.object(flow.time, "sleep"):
            self.assertFalse(flow.run(path))
        self.assertEqual(self.execute.call_count, 1)
        self.assertEqual(flow.summary(path)["status"]["x"], "failed")

    def test_no_charge_when_runtime_missing(self):
        import sandbox

        path = flow.create(
            dict(mode="sandbox", task="检查", sandbox=sample()), Path.cwd()
        )
        with (
            patch.object(sandbox, "RUNTIME", self.root / "missing"),
            self.assertRaises(RuntimeError),
        ):
            flow.run(path)
        self.execute.assert_not_called()
        self.assertEqual(flow.summary(path)["status"]["patch"], "pending")

    def test_disconnect_does_not_break_response(self):
        from unittest.mock import Mock

        handler = object.__new__(board.Handler)
        handler.headers = {}
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        handler.wfile = Mock()
        handler.wfile.write.side_effect = BrokenPipeError()
        handler.reply(200, dict(ok=True))
        self.assertTrue(handler.close_connection)
