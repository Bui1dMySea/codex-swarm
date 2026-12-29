"""Persistent team contracts. No network or paid model calls."""

from contextlib import contextmanager
import json
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board
import flow
import project


def plan(**kw):
    kw.setdefault("auto_decide", False)
    return dict(
        series="长期研发",
        title="长期研发｜研究和反例",
        team=dict(
            goal="修复边界",
            acceptance="复验边界并交还原评审",
            starters=["review"],
            **kw,
        ),
        tasks=[
            dict(id="review", role="critique", task="找反例"),
            dict(id="dev", task="验证反例后反馈"),
        ],
    )


def wait(summary, **kw):
    return dict(tool="wait", summary=summary, **kw)


def finish(summary, **kw):
    return dict(tool="finish", summary=summary, **kw)


class TeamTests(unittest.TestCase):
    def setUp(self):
        tmp = flow.BASE / "tmp" / ("team-" + uuid4().hex)
        self.turns = {}
        self.prompts = []

        @contextmanager
        def session(job, *args):
            def ask(text):
                prompt = json.loads(text)
                member = prompt["member"]
                self.prompts.append(prompt)
                turn = self.turns[member].pop(0)
                if isinstance(turn, Exception):
                    raise turn
                if callable(turn):
                    turn = turn()
                return dict(
                    provider="tal",
                    reasoning_effort="max",
                    thread="session",
                    model=flow.swarm.MODELS[job["model"]],
                    answer=turn if isinstance(turn,str) else json.dumps(turn),
                )

            yield ask

        for p in [
            patch.object(flow, "RUNS", tmp / "runs"),
            patch.object(board, "RUNS", tmp / "runs"),
            patch.object(flow.swarm, "STATE", tmp / "locks"),
            patch.object(flow.swarm, "conversation", session),
            patch.object(
                flow.swarm, "execute", side_effect=AssertionError("unwanted charge")
            ),
        ]:
            p.start()
            self.addCleanup(p.stop)

    def start(self, data=None, **kw):
        return flow.create(data or plan(), Path.cwd(), **kw)

    def test_mail_sleep_reopen_dedup_and_project_scope(self):
        p = self.start()
        self.turns = dict(
            review=[
                wait("反例待核查", to="dev", text="空集合呢？"),
                finish("已复核"),
                finish("新证据已纳入"),
            ],
            dev=[finish("已验算", to="review", text="空集返回 0")],
        )
        self.assertTrue(flow.run(p))
        self.assertEqual(
            [x["member"] for x in self.prompts], ["review", "dev", "review"]
        )
        self.assertIn("反例待核查", str(self.prompts[-1]))
        self.assertIn("空集返回 0", str(self.prompts[-1]))
        self.assertEqual(flow.summary(p)["team"]["state"], "submitted")
        self.assertTrue(flow.run(p, resume=True))
        self.assertEqual(len(self.prompts), 3)
        msg = dict(id="trial_2", to="review", text="复查另一份数据")
        self.assertTrue(flow.tell(p, msg))
        self.assertIn("已复核", str(self.prompts[-1]))
        self.assertTrue(flow.tell(p, msg))
        self.assertEqual(len(self.prompts), 4)
        with self.assertRaises(ValueError):
            flow.tell(p, dict(msg, text="替换同一事件"))
        with (
            patch.object(flow.Path, "cwd", return_value=p),
            self.assertRaises(ValueError),
        ):
            flow.tell(p, dict(msg, id="elsewhere"))
        self.assertEqual(len(self.prompts), 4)
        self.assertEqual(board.detail(p.name)["team"]["messages"], 3)

    def test_wait_pause_event_and_no_idle_poll(self):
        p = self.start()
        self.turns = dict(review=[wait("等待主实验"), finish("复验完成")])
        self.assertTrue(flow.run(p))
        self.assertEqual(flow.summary(p)["team"]["state"], "sleeping")
        self.assertTrue(flow.run(p, resume=True))
        flow.set_paused(p, True)
        self.assertFalse(flow.tell(p, dict(id="new", to="review", text="新数据")))
        self.assertEqual(len(self.prompts), 1)
        self.assertTrue(flow.run(p, resume=True))
        self.assertEqual(len(self.prompts), 2)
        self.assertEqual(self.prompts[-1]["inbox"][0]["text"], "新数据")

    def test_handoff_only_after_all_submit_and_refresh_on_owner_followup(self):
        p = self.start()
        self.turns = dict(
            review=[wait("等实验"), finish("审核完毕", to="dev", text="需要独立验证")],
            dev=[finish("初版通过"), finish("反例已修复" * 150)],
        )
        self.assertTrue(flow.run(p))
        self.assertNotIn("handoff", flow.summary(p)["team"])
        self.assertTrue(flow.tell(p, dict(id="e1", to="review", text="新数据")))
        first = flow.summary(p)["team"]["handoff"]
        self.assertEqual(first["recipient"], "astra")
        self.assertEqual(first["members"]["dev"]["summary"], "初版通过")
        self.assertEqual(len(self.prompts), 3)
        self.assertTrue(flow.tell(p, dict(id="e2", to="dev", text="补测反例")))
        latest = flow.summary(p)["team"]["handoff"]
        self.assertEqual(latest["members"]["review"]["summary"], "审核完毕")
        self.assertTrue(latest["members"]["dev"]["truncated"])
        self.assertLessEqual(len(latest["members"]["dev"]["summary"]), 320)
        self.assertEqual(len(self.prompts), 4)

    def test_no_count_limit_or_idle_poll(self):
        p = self.start()
        self.turns = {
            "review": [wait("追踪边界", to="dev", text=f"样本 {i}") for i in range(32)]
            + [finish("完成")],
            "dev": [finish("验证", to="review", text=f"复核 {i}") for i in range(32)],
        }
        self.assertTrue(flow.run(p))
        info = flow.summary(p)["team"]
        self.assertEqual(
            (info["calls"], info["state"], info["seconds"]), (65, "submitted", 43200)
        )
        self.assertNotIn("limit", info)
        self.assertNotIn("max_calls", info)
        self.assertTrue(flow.run(p, resume=True))
        self.assertEqual(len(self.prompts), 65)

    def test_budget_survives_sleep_resume_and_new_mail(self):
        p = self.start()
        now = [0.0]

        def after(seconds, turn):
            def reply():
                now[0] += seconds
                return turn

            return reply

        self.turns = dict(
            review=[
                after(43190, wait("等待实验")),
                after(10, wait("新反例", to="dev", text="复核")),
            ]
        )
        with patch.object(flow.team, "monotonic", side_effect=lambda: now[0]):
            self.assertTrue(flow.run(p))
            now[0] += 86400
            self.assertTrue(flow.run(p, resume=True))
            self.assertEqual(flow.summary(p)["team"]["remaining_seconds"], 10)
            self.assertFalse(
                flow.tell(p, dict(id="next", to="review", text="补充证据"))
            )
            self.assertFalse(flow.run(p, resume=True))
            self.assertFalse(flow.tell(p, dict(id="next2", to="dev", text="更多证据")))
            self.assertEqual(len(self.prompts), 2)
            summary = flow.summary(p)["team"]
            self.assertEqual(
                (summary["state"], summary["remaining_seconds"]), ("budget", 0)
            )
            self.assertEqual(board.detail(p.name)["team"]["state"], "budget")
            with (
                self.assertRaises(RuntimeError),
                patch.object(
                    board, "launch", side_effect=AssertionError("unexpected dispatch")
                ),
            ):
                board.control(p.name, "resume", {})

    def test_unknown_manual_retry_preserves_inbox(self):
        p = self.start(dict(plan(), retries=0))
        self.turns = dict(
            review=[wait("待讨论", to="dev", text="数据异常")], dev=[TimeoutError()]
        )
        self.assertFalse(flow.run(p))
        self.assertEqual(flow.load(p)[1]["dev"]["status"], "uncertain")
        self.assertFalse(flow.tell(p, dict(id="next", to="dev", text="补充证据")))
        self.assertFalse(flow.run(p, resume=True))
        self.assertEqual(len(self.prompts), 2)
        self.turns["dev"] = [finish("已核查")]
        self.assertTrue(flow.run(p, resume=True, retry_uncertain=True))
        self.assertEqual(len(self.prompts[-1]["inbox"]), 2)

    def test_default_project_time_and_legacy_plan(self):
        cfg = dict(
            include=["a.py", "test/test_a.py"], write=["a.py"], tests=["test/test_a.py"]
        )
        data = plan()
        data["tasks"][1]["project"] = cfg
        self.assertEqual(flow.parse(data)["tasks"][1]["project"]["seconds"], 43200)
        self.assertEqual(
            flow.parse(dict(mode="project", task="单次开发", project=cfg))["tasks"][0][
                "project"
            ]["seconds"],
            1200,
        )
        cfg["seconds"] = 300
        self.assertEqual(flow.parse(data)["tasks"][1]["project"]["seconds"], 300)
        p = self.start()
        payload = flow.payload_for(p)
        c = payload["plan"]["team"]
        c.pop("seconds")
        c["max_calls"] = 1
        flow.save(
            p / ".plan.json", dict(payload=payload, checksum=flow.digest(payload))
        )
        self.turns = dict(
            review=[wait("请复核", to="dev", text="样本")], dev=[finish("已查")]
        )
        self.assertTrue(flow.run(p))
        self.assertEqual(board.detail(p.name)["team"]["calls"], 2)
        self.assertNotIn("max_calls", flow.summary(p)["team"])
        self.assertEqual(flow.payload_for(p), payload)

    def test_parallel_no_lost_late_mail_or_leak(self):
        data = plan()
        data["team"]["starters"] = ["review", "dev"]
        data["tasks"].append(dict(id="extra", task="观察者"))
        p = self.start(data)
        barrier = threading.Barrier(2, timeout=8)

        def sync(out):
            def turn():
                barrier.wait()
                return out

            return turn

        self.turns = dict(
            review=[sync(finish("已交付")), finish("收到补证")],
            dev=[sync(finish("补证", to="review", text="新的反例"))],
            extra=[finish("观察")],
        )
        self.assertTrue(flow.run(p))
        self.assertEqual(len(self.prompts), 3)
        self.assertIn("新的反例", str(self.prompts[-1]))
        self.assertTrue(flow.tell(p, dict(id="ev", to="extra", text="观察")))
        self.assertNotIn("新的反例", str(self.prompts[-1]))

    def test_bad_messages_plans_and_safety(self):
        for key, value in [
            ("starters", ["ghost"]),
            ("max_calls", 60),
            ("seconds", 0),
            ("seconds", True),
            ("seconds", 43201),
            ("goal", ""),
            ("unknown", "bad"),
        ]:
            data = plan()
            data["team"][key] = value
            with self.assertRaises(ValueError):
                self.start(data)
        data = plan()
        data["tasks"][1]["needs"] = ["review"]
        with self.assertRaises(ValueError):
            self.start(data)
        p = self.start()
        for msg in [
            dict(id="bad", to="../outside", text="x"),
            dict(id="x", to="dev", text='password="private_value"'),
            dict(id="x", to="dev", text="x", sender="review"),
        ]:
            with self.assertRaises(ValueError):
                flow.tell(p, msg)
        self.turns = dict(
            review=[
                wait("a", to="ghost", text="x"),
                wait("b", to="dev", text='password="private_value"'),
                finish("保留"),
            ]
        )
        self.assertTrue(flow.run(p))
        self.assertEqual(flow.summary(p)["team"]["messages"], 0)
        self.assertNotIn("private_value", (p / "review.json").read_text())

    def test_flash_recovers_bounded_without_replaying_tools(self):
        p = self.start()
        self.turns = dict(review=[TimeoutError(), finish("已恢复")])
        self.assertTrue(flow.run(p))
        self.assertEqual(len(self.prompts), 2)
        self.assertEqual(flow.load(p)[1]["review"]["events"][0]["tool"], "recover")
        p = self.start()
        self.turns = dict(review=[TimeoutError(), TimeoutError(), finish("不应调用")])
        self.assertFalse(flow.run(p))
        self.assertFalse(flow.run(p, resume=True))
        self.assertEqual(flow.summary(p)["team"]["calls"], 2)
        self.assertEqual(flow.summary(p)["status"]["review"], "uncertain")

    def test_interrupted_status_and_duplicate_wake(self):
        p = self.start(dict(plan(), retries=0))
        self.turns = dict(review=[wait("要看新样本"), finish("已完成")])
        self.assertTrue(flow.run(p))
        event = dict(id="arrived", to="review", text="数据更新")
        self.assertTrue(flow.tell(p, event))
        _, rows = flow.load(p)
        flow.save(
            p / "review.json", dict(rows["review"], status="running", phase="thinking")
        )
        summary = flow.summary(p)
        self.assertEqual(summary["status"]["review"], "uncertain")
        self.assertEqual(summary["team"]["state"], "blocked")
        self.assertFalse(flow.tell(p, event))
        self.assertEqual(len(self.prompts), 2)

    def test_more_than_six_unread(self):
        p = self.start(plan(), start_paused=True)
        for i in range(8):
            self.assertFalse(
                flow.tell(p, dict(id=f"m{i}", to="review", text=f"测量 {i}"))
            )
        self.turns = dict(review=[finish("第一组"), finish("第二组")])
        self.assertTrue(flow.run(p, resume=True))
        self.assertEqual([len(x["inbox"]) for x in self.prompts], [6, 2])
        self.assertEqual(flow.summary(p)["team"]["calls"], 2)

    def test_message_during_active_turn(self):
        p = self.start()
        started = threading.Event()
        done = threading.Event()

        def busy():
            started.set()
            self.assertTrue(done.wait(8))
            return finish("这轮工作已完成")

        self.turns = dict(review=[busy, finish("新证据已核实")])
        from concurrent.futures import ThreadPoolExecutor
        import time

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(flow.run, p)
            self.assertTrue(started.wait(8))
            second = pool.submit(
                flow.tell, p, dict(id="race", to="review", text="新实验")
            )
            for _ in range(80):
                if (p / ".mail.json").exists():
                    break
                time.sleep(0.04)
            self.assertTrue((p / ".mail.json").exists())
            done.set()
            self.assertTrue(first.result(timeout=10))
            self.assertTrue(second.result(timeout=10))
        self.assertEqual(len(self.prompts), 2)
        self.assertEqual(self.prompts[1]["inbox"][0]["text"], "新实验")

    def test_cross_process_restore(self):
        import subprocess

        p = self.start()
        self.turns = dict(review=[wait("首轮发现 7 个反例")])
        self.assertTrue(flow.run(p))
        # A fresh interpreter cannot inherit the member's Python objects or socket.
        script = """
from contextlib import contextmanager
from pathlib import Path
import sys,json
sys.path.insert(0,sys.argv[1])
import flow
p=Path(sys.argv[2])
flow.RUNS=p.parent
flow.swarm.STATE=p.parent.parent/"locks"
@contextmanager
def fake(*args):
    def ask(text):
        x=json.loads(text)
        assert x["memory"]=="首轮发现 7 个反例"
        assert x["inbox"][0]["text"]=="复验 7 个"
        return dict(provider="tal",model=flow.swarm.MODELS["flash"],thread="new",reasoning_effort="max",
                    answer=json.dumps(dict(tool="finish",summary="复验无误")))
    yield ask
flow.swarm.conversation=fake
assert flow.tell(p,dict(id="phase2",to="review",text="复验 7 个"))
"""
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                "-c",
                script,
                str(Path(flow.__file__).parent),
                str(p),
            ],
            check=True,
            timeout=15,
        )
        row = flow.load(p)[1]["review"]
        self.assertEqual((row["calls"], row["answer"]), (2, "复验无误"))

    def test_send_runs_colleague_before_sender_finishes(self):
        p = self.start()
        barrier = threading.Barrier(2, timeout=5)

        def participating():
            barrier.wait()
            return finish("并行完成")

        self.turns = dict(
            review=[
                dict(tool="send", summary="我继续", to="dev", text="一起算"),
                participating,
            ],
            dev=[participating],
        )
        self.assertTrue(flow.run(p))
        self.assertEqual(flow.summary(p)["team"]["calls"], 3)

    def test_parallel_time_counted_once(self):
        data = plan(seconds=30)
        data["team"]["starters"] = ["review", "dev"]
        p = self.start(data)
        now = [0.0]

        def advance():
            now[0] += 20

        barrier = threading.Barrier(2, action=advance, timeout=5)

        def turn():
            barrier.wait()
            return finish("并行完成")

        self.turns = dict(review=[turn], dev=[turn])
        with patch.object(flow.team, "monotonic", side_effect=lambda: now[0]):
            self.assertTrue(flow.run(p))
            self.assertEqual(flow.summary(p)["team"]["remaining_seconds"], 10)
            self.assertEqual(len(self.prompts), 2)

    def test_recover_after_exit_only_for_flash(self):
        data = plan()
        for model in ["flash", "sol"]:
            data["tasks"][0].update(model=model, hard_reason="独立模拟复杂反例")
            p = self.start(data)
            row = flow.load(p)[1]["review"]
            flow.save(
                p / "review.json",
                dict(row, status="running", phase="thinking", calls=1),
            )
            self.turns = dict(review=[finish("再验证")])
            self.assertEqual(flow.run(p, resume=True), model == "flash")
            self.assertEqual(
                flow.summary(p)["team"]["calls"], 2 if model == "flash" else 1
            )
        self.assertEqual(len(self.prompts), 1)

    def test_targeted_pause_and_team_integration_gate(self):
        p = self.start()

        def pause_here():
            flow.set_paused(p, True)
            return wait("已发问题", to="dev", text="请复现")

        self.turns = dict(
            review=[pause_here, finish("验收")],
            dev=[finish("已复现", to="review", text="结果")],
        )
        self.assertFalse(flow.run(p))
        self.assertEqual(len(self.prompts), 1)
        self.assertEqual(flow.summary(p)["team"]["unread"], {"dev": 1})
        self.assertTrue(flow.run(p, resume=True))
        with self.assertRaises(RuntimeError):
            board.control(p.name, "resume", {})
        self.assertEqual(len(self.prompts), 3)

    def test_real_pytest_rework_after_delivery(self):
        data = plan()
        files = {
            "a.py": "a=1\n",
            "test/test_a.py": "from a import a\ndef test_a(): assert a >= 2\n",
        }
        data["tasks"][1]["project"] = dict(
            include=list(files), write=["a.py"], tests=["test/test_a.py"]
        )
        with patch.object(project, "snapshot", return_value=files):
            p = self.start(data)
            self.turns = dict(
                review=[
                    wait("首次", to="dev", text="至少 2"),
                    wait("新反例", to="dev", text="还要大于 2"),
                    finish("复核通过"),
                ],
                dev=[
                    dict(tool="apply_patch", path="a.py", old="=1", new="=2"),
                    dict(tool="run_tests"),
                    finish("第一版", to="review", text="值为 2"),
                    dict(tool="apply_patch", path="a.py", old="=2", new="=3"),
                    dict(tool="run_tests"),
                    finish("第二版", to="review", text="值为 3"),
                ],
            )
            self.assertTrue(flow.run(p))
            self.assertEqual(len(self.prompts), 9)
            self.assertEqual(self.prompts[-1]["inbox"][0]["tests"]["passed"], 1)
            self.assertIn("+a=3", flow.load(p)[1]["dev"]["validation"]["diff"])
            self.assertTrue(flow.integrate(p)["ok"])
            self.assertEqual(files["a.py"], "a=1\n")


if __name__ == "__main__":
    unittest.main()
