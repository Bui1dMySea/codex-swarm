import gzip
import http.client
import threading
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board
import flow


class BoardTests(unittest.TestCase):
    def setUp(self):
        self.root = flow.swarm.STATE / "offline-tests" / uuid4().hex
        for obj, name in [(board, "RUNS"), (flow, "RUNS")]:
            p = patch.object(obj, name, self.root)
            p.start()
            self.addCleanup(p.stop)
        self.path = flow.create(
            {
                "title": "独立评审",
                "tasks": [
                    dict(id="a", task="private A"),
                    dict(id="b", needs=["a"], task="private B"),
                ],
            },
            Path.cwd(),
        )

    def test_summary_and_details(self):
        listing = board.listing()
        self.assertNotIn("private", json.dumps(listing))
        self.assertEqual(listing[0]["title"], "独立评审")
        self.assertEqual(board.detail(self.path.name)["tasks"][1]["needs"], ["a"])
        self.assertEqual(board.detail(self.path.name)["tasks"][0]["task"], "private A")
        flow.save(
            self.path / "a.json",
            dict(
                id="a",
                run=self.path.name,
                status="done",
                answer="<html>完整回复</html>",
                attempts=1,
            ),
        )
        self.assertEqual(
            board.detail(self.path.name)["tasks"][0]["answer"], "<html>完整回复</html>"
        )

    def test_outside_path(self):
        for name in ["..", "x" * 32, "../../AGENTS.md"]:
            with self.assertRaises(ValueError):
                board.detail(name)

    def test_collaboration_metadata(self):
        plan = dict(
            title="协作｜负责人",
            series="协作",
            team=dict(lead="astra", goal="实现", acceptance="通过"),
            tasks=[dict(id=name, task="计划") for name in ("a", "b")],
        )
        current = flow.create(dict(plan, collaboration_id="round-1"), Path.cwd())
        historical = flow.create(plan, Path.cwd())
        self.assertNotIn("collaboration_id", board.detail(historical.name))
        flow.save(historical / ".collaboration.json", "round-1")
        flow.save(current / ".collaboration.json", "ignored")
        groups = {item["id"]: item.get("collaboration_id") for item in board.listing()}
        self.assertEqual(groups[current.name], "round-1")
        self.assertEqual(groups[historical.name], "round-1")
        self.assertIsNone(groups[self.path.name])
        for bad in ("", "../round", 12):
            with self.assertRaisesRegex(ValueError, "invalid collaboration_id"):
                flow.parse(dict(plan, collaboration_id=bad))

    def test_reviewed_brief_only_for_the_matching_final_delivery(self):
        path = self.path
        row = dict(id="a", run=path.name, status="done", answer="原版结论", attempts=1)
        entry = dict(
            source=flow.digest(["private A", row["answer"]]),
            work="复核覆盖人数",
            finding="覆盖人数不足，暂不换版",
        )
        with patch.object(board, "STATE", self.root):
            (self.root / "briefs").mkdir()
            flow.save(self.root / "briefs" / (path.name + ".json"), {"a": entry})

            def load():
                flow.save(path / "a.json", row)
                return board.detail(path.name)["tasks"][0]

            self.assertEqual(load()["brief"]["work"], entry["work"])
            self.assertEqual(load()["answer"], "原版结论")
            row.update(status="running")
            self.assertFalse(load().get("brief"))
            row.update(status="done", answer="补测后出现新结果")
            self.assertFalse(load().get("brief"))
            row.update(
                answer="工作：补测覆盖人数\n结论：满足人数要求，增益未达标\n证据：详细记录"
            )
            self.assertEqual(
                load()["brief"],
                {"work": "补测覆盖人数", "finding": "满足人数要求，增益未达标"},
            )
            row.update(answer="工作：仅报告工作，没有结论")
            self.assertFalse(load().get("brief"))

    def test_forwarded_browser(self):
        server = board.ThreadingHTTPServer(("127.0.0.1", 0), board.Handler)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        host = "localhost:63807"
        for route in [
            "/",
            "/classic",
            "/scene.js",
            "/scene.css",
            "/live.js",
            "/api/projects",
            "/api/scene/" + self.path.name,
            "/board.js",
            "/board.css",
            "/api/health",
            "/api/runs",
            "/api/run/" + self.path.name,
        ]:
            with self.subTest(route=route):
                conn = http.client.HTTPConnection(*server.server_address, timeout=3)
                conn.request(
                    "GET",
                    route,
                    headers={
                        "Host": host,
                        "Origin": "http://" + host,
                        "Sec-Fetch-Site": "same-origin",
                    },
                )
                response = conn.getresponse()
                response.read()
                conn.close()
                self.assertEqual(response.status, 200)

        for encoding in ("br, gzip", "gzip;q=0"):
            conn = http.client.HTTPConnection(*server.server_address, timeout=3)
            conn.request(
                "GET", "/scene.js", headers={"Host": host, "Accept-Encoding": encoding}
            )
            response = conn.getresponse()
            wire = response.read()
            conn.close()
            self.assertEqual(int(response.getheader("Content-Length")), len(wire))
            expected = (board.WEB / "scene.js").read_bytes()
            if encoding == "br, gzip":
                self.assertEqual(response.getheader("Content-Encoding"), "gzip")
                self.assertLess(len(wire), len(expected))
                self.assertEqual(gzip.decompress(wire), expected)
            else:
                self.assertIsNone(response.getheader("Content-Encoding"))
                self.assertEqual(wire, expected)

    def test_forwarded_origin(self):
        for host in ["localhost:63807", "127.0.0.1:59823", "[::1]:65535", "localhost"]:
            self.assertTrue(
                board.local_request({"Host": host, "Origin": "http://" + host})
            )
        for host in [
            None,
            "localhost.evil.org:63807",
            "localhost:0",
            "localhost:65536",
            "127.0.0.1:foo",
            "localhost:80@other",
            "192.168.1.1:63807",
            "localhost:",
        ]:
            self.assertFalse(board.local_request({"Host": host}))
        self.assertFalse(
            board.local_request(
                {"Host": "localhost:63807", "Origin": "http://localhost:8642"}
            )
        )
        self.assertFalse(
            board.local_request(
                {"Host": "localhost:63807", "Sec-Fetch-Site": "cross-site"}
            )
        )

    def test_bad_origin(self):
        self.assertTrue(board.local_request({"Host": "127.0.0.1:8642"}))
        for h in [
            {"Host": "evil.org"},
            {"Host": "localhost:8642", "Sec-Fetch-Site": "cross-site"},
            {"Host": "localhost:8642", "Origin": "https://evil.org"},
        ]:
            self.assertFalse(board.local_request(h))

    def test_interrupted(self):
        flow.save(
            self.path / "a.json",
            dict(id="a", run=self.path.name, status="running", attempts=1),
        )
        self.assertEqual(
            board.detail(self.path.name)["tasks"][0]["status"], "uncertain"
        )
        with flow.lock(self.path):
            self.assertEqual(
                board.detail(self.path.name)["tasks"][0]["status"], "running"
            )


if __name__ == "__main__":
    unittest.main()
