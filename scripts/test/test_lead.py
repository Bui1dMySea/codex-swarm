"""Astra plans inside a fixed roster. TAL and OpenAI calls are local fixtures."""

import json
import threading
from unittest import TestCase
from unittest.mock import patch

import test_team as fixtures
from test_team import flow, board, finish, plan, wait
import astra
import owner
import project


def delegated():
    data = plan(auto_decide=True)
    data["team"].pop("starters")
    data["team"]["lead"] = "astra"
    data["tasks"][0].update(role="derive", task="独立推导边界解", difficulty="deep")
    return data


def order(*names, text="推导边界并用穷举核对"):
    return dict(
        action="dispatch",
        reason="缺少边界证据",
        assignments=[
            dict(to=n, text=text, acceptance="给出零值和一个非零样例") for n in names
        ],
    )


def final(action="handoff"):
    return dict(action=action, reason="两份独立计算一致", assignments=[])


class LeadTests(TestCase):
    setUp = fixtures.TeamTests.setUp
    start = fixtures.TeamTests.start

    def test_permission_error_goes_to_lead_before_peer_finishes(self):
        path = self.start(dict(delegated(), parallel=2, retries=2))
        started, recovered = threading.Event(), threading.Event()

        def slow_peer():
            started.set()
            return finish("并行成功" if recovered.wait(8) else "等待超时")

        def recover():
            if started.wait(8):
                recovered.set()
            return finish("已恢复")

        self.turns = dict(review=[dict(tool="run_shell"), recover], dev=[slow_peer])
        with patch.object(
            astra,
            "lead",
            side_effect=[
                order("review", "dev"),
                order("review", text="改用单个 JSON 操作，复核格式"),
                final(),
            ],
        ) as ask:
            self.assertTrue(flow.run(path))
        rows = flow.load(path)[1]
        self.assertEqual(rows["dev"]["answer"], "并行成功")
        packet = ask.call_args_list[1].args[0]["members"]
        self.assertEqual(packet["review"]["incident"]["calls"], 1)
        self.assertEqual(packet["review"]["incident"]["error"], "InvalidTeamAction")
        self.assertEqual(rows["review"]["calls"], 2)
        self.assertEqual(len(rows["review"]["received"]), 2)
        prompt = [p for p in self.prompts if p["member"] == "review"][-1]
        self.assertIn("responsibility", prompt)
        self.assertIn("改用单个", prompt["inbox"][0]["text"])
        self.assertIn("改用单个", rows["review"]["prevention"][0])

    def test_no_unsafe_retry_even_after_restart(self):
        for failure, status in (
            (dict(tool="read_file", path="../x"), "failed"),
            (TimeoutError(), "uncertain"),
        ):
            path = self.start(dict(delegated(), retries=2))
            self.turns = dict(review=[failure, finish("不应调用")])
            with patch.object(
                astra, "lead", side_effect=[order("review"), final("wait")]
            ) as ask:
                self.assertFalse(flow.run(path))
                self.assertFalse(flow.run(path, resume=True))
            row = flow.load(path)[1]["review"]
            self.assertEqual(row["status"], status)
            self.assertEqual(row["calls"], 1)
            self.assertEqual(ask.call_count, 2)

    def test_unknown_ack_requires_lead_order(self):
        path = self.start(delegated())
        self.turns = dict(review=[TimeoutError(), finish("不允许重发")])
        with patch.object(
            astra, "lead", side_effect=[order("review"), final("wait"), final("wait")]
        ) as ask:
            self.assertFalse(flow.run(path))
            self.assertFalse(flow.run(path, retry_uncertain=True, only="review"))
        self.assertEqual(ask.call_count, 3)
        self.assertEqual(flow.load(path)[1]["review"]["calls"], 1)
        with self.assertRaisesRegex(ValueError, "corrective"):
            flow.run(path, only="review")

    def test_repeat_failure_requires_fresh_decision(self):
        path = self.start(delegated())
        self.turns = dict(
            review=[dict(tool="run_shell"), dict(tool="run_shell"), finish("不应调用")]
        )
        with patch.object(
            astra,
            "lead",
            side_effect=[
                order("review"),
                order("review", text="检查字段"),
                final("wait"),
            ],
        ) as ask:
            self.assertFalse(flow.run(path))
        self.assertEqual(ask.call_count, 3)
        self.assertEqual(
            ask.call_args.args[0]["members"]["review"]["incident"]["prior_repairs"], 1
        )
        self.assertEqual(flow.load(path)[1]["review"]["calls"], 2)

    def test_reject_entire_multi_action_then_correct_locally(self):
        path = self.start(delegated())
        raw = json.dumps(finish("不要发送", to="dev", text="不要执行")) + json.dumps(
            finish("不要交付")
        )
        self.turns = dict(review=[raw, finish("独立修正")], dev=[finish("验证通过")])
        with patch.object(
            astra, "lead", side_effect=[order("review", "dev"), final()]
        ) as ask:
            self.assertTrue(flow.run(path))
        self.assertEqual(ask.call_count, 2)
        row = flow.load(path)[1]["review"]
        self.assertEqual(row["answer"], "独立修正")
        self.assertFalse(any(e.get("message") for e in row["events"]))
        prompt = [v for v in self.prompts if v["member"] == "review"][-1]
        self.assertIn("一个 JSON", prompt["last_result"])
        self.assertEqual(len(row["received"]), 1)
        self.assertEqual(flow.summary(path)["team"]["self_corrections"]["accepted"], 1)

    def test_one_correction_survives_pause_and_second_error_escalates(self):
        path = self.start(delegated())

        def pause():
            flow.set_paused(path, True)
            return {}

        self.turns = dict(
            review=[pause, finish("缺收件人", text="x"), finish("不能直接执行")]
        )
        with patch.object(
            astra, "lead", side_effect=[order("review"), final("wait")]
        ) as ask:
            self.assertFalse(flow.run(path))
            self.assertEqual(flow.load(path)[1]["review"]["status"], "pending")
            self.assertFalse(flow.run(path, resume=True))
        self.assertEqual(ask.call_count, 2)
        row = flow.load(path)[1]["review"]
        self.assertEqual((row["status"], row["calls"]), ("failed", 2))
        incident = ask.call_args.args[0]["members"]["review"]["incident"]
        self.assertEqual(incident["calls"], 2)
        self.assertIn("JSON", incident["previous_hint"])
        self.assertIn("finish", incident["reason"])
        self.assertEqual(flow.summary(path)["team"]["self_corrections"]["escalated"], 1)

    def test_project_self_correction_with_real_tests(self):
        data = delegated()
        files = {
            "a.py": "a=1\n",
            "test/test_a.py": "from a import a\ndef test_a(): assert a == 3\n",
        }
        data["tasks"][1]["project"] = dict(
            include=list(files), write=["a.py"], tests=["test/test_a.py"]
        )
        self.enterContext(patch.object(project, "snapshot", return_value=files))
        path = self.start(data)
        self.turns = dict(
            review=[finish("通过")],
            dev=[
                dict(tool="read_file", path="a.py", lines=20),
                dict(tool="read_file", path="a.py"),
                dict(tool="apply_patch", path="a.py", old="=0", new="=3"),
                dict(tool="read_file", path="a.py"),
                dict(tool="apply_patch", path="a.py", old="=1", new="=2"),
                dict(tool="run_tests"),
                dict(tool="apply_patch", path="a.py", old="=2", new="=3"),
                dict(tool="run_tests"),
                finish("通过"),
            ],
        )
        with patch.object(
            astra, "lead", side_effect=[order("review", "dev"), final()]
        ) as ask:
            self.assertTrue(flow.run(path))
        self.assertEqual(ask.call_count, 2)
        prompts = [v for v in self.prompts if v["member"] == "dev"]
        self.assertIn("start", prompts[1]["last_result"])
        self.assertIn("read_file", prompts[3]["last_result"])
        self.assertTrue(flow.load(path)[1]["dev"]["validation"]["replayed"])
        self.assertEqual(files["a.py"], "a=1\n")

    def test_repeated_patch_conflict_after_read_returns_to_lead(self):
        data = delegated()
        files = {
            "a.py": "a=1\n",
            "test/test_a.py": "from a import a\ndef test_a(): assert a == 3\n",
        }
        data["tasks"][1]["project"] = dict(
            include=list(files), write=["a.py"], tests=["test/test_a.py"]
        )
        self.enterContext(patch.object(project, "snapshot", return_value=files))
        path = self.start(data)
        bad = dict(tool="apply_patch", path="a.py", old="=0", new="=2")
        self.turns = dict(
            dev=[bad, dict(tool="read_file", path="a.py"), bad, finish("不应交付")]
        )
        with patch.object(
            astra, "lead", side_effect=[order("dev"), final("wait")]
        ) as ask:
            self.assertFalse(flow.run(path))
        self.assertEqual(ask.call_count, 2)
        row = flow.load(path)[1]["dev"]
        self.assertEqual((row["status"], row["calls"]), ("failed", 3))
        self.assertFalse(any(e.get("delta") for e in row["events"]))

    def test_permission_failures_are_not_format_hints(self):
        files = {"a.py": "a=1", "test_a.py": "assert True"}
        spec = dict(write=["a.py"], create=[])
        for a in [
            dict(tool="apply_patch", path="test_a.py", old="True", new="False"),
            dict(tool="read_file", path="../private.py", lines=1),
            dict(tool="run_tests", args="-k pick"),
            dict(tool="shell", path="a.py"),
        ]:
            with self.subTest(tool=a["tool"]), self.assertRaises(ValueError) as err:
                project.edit(a, files, spec)
            self.assertNotIsInstance(
                err.exception, (project.ActionFormatError, project.PatchConflict)
            )
        self.assertEqual(files, {"a.py": "a=1", "test_a.py": "assert True"})
        with self.assertRaises(project.ActionFormatError):
            project.decode('{"tool":"read_file","tool":"run_tests"}')

    def test_lead_dispatch_rework_handoff_and_main_closure(self):
        path = self.start(delegated())
        self.assertFalse(flow.summary(path)["team"]["ready"])
        self.turns = dict(
            review=[finish("边界值为零")], dev=[finish("初值"), finish("新证据")]
        )
        with patch.object(
            astra,
            "lead",
            side_effect=[
                order("review", "dev"),
                order("dev", text="补验负数"),
                final(),
            ],
        ) as ask:
            self.assertTrue(flow.run(path))
            self.assertTrue(flow.run(path, resume=True))
        self.assertEqual(ask.call_count, 3)
        packets = [c.args[0] for c in ask.call_args_list]
        self.assertEqual(packets[0]["members"]["review"]["difficulty"], "deep")
        self.assertEqual(packets[1]["members"]["dev"]["result"], "初值")
        self.assertEqual(packets[2]["members"]["dev"]["result"], "新证据")
        for prompt in self.prompts:
            self.assertEqual(prompt["inbox"][0]["to"], prompt["member"])
            self.assertIn("零值", prompt["inbox"][0]["text"])
        info = flow.summary(path)
        self.assertIsNone(info["closure"])
        self.assertFalse(info["team"]["can_decide"])
        self.assertEqual(info["team"]["decision"]["action"], "handoff")
        self.assertEqual(info["team"]["decision"]["effort"], "medium")
        self.assertEqual(info["team"]["handoff"]["recipient"], "main")
        self.assertEqual(len(board.detail(path.name)["team"]["mail"]), 3)
        self.assertTrue(flow.complete(path, "独立复验")["terminal"])
        closed = flow.summary(path)["team"]
        self.assertEqual(closed["sleeping"], [])
        self.assertEqual(closed["roster"]["count"], 0)
        self.assertEqual(closed["lead_lifetime"]["state"], "end")
        self.assertTrue(all(m["state"] == "end" and not m["auto_sleep"]
                            for m in closed["member_lifetimes"].values()))

    def test_reject_unauthorized_or_empty_and_early_acceptance(self):
        for bad in (
            order("dev", "absent"),
            order("dev", "dev"),
            order(),
            dict(order("dev"), model="sol"),
            final(),
            final("complete"),
        ):
            with self.subTest(bad=bad):
                p = self.start(delegated())
                with patch.object(astra, "lead", return_value=bad):
                    self.assertFalse(flow.run(p))
                self.assertFalse(flow.team.owner_mail(p))
                self.assertIsNone(owner.closure(p))
        self.assertFalse(self.prompts)

    def test_pause_and_resume_without_replanning(self):
        p = self.start(delegated())
        self.turns = dict(review=[finish("一")], dev=[finish("二")])

        def pause(*args):
            flow.set_paused(p, True)
            return order("review", "dev")

        with patch.object(astra, "lead", side_effect=pause):
            self.assertFalse(flow.run(p))
        self.assertEqual(flow.team.owner_mail(p), [])
        with patch.object(astra, "lead", return_value=final()) as ask:
            self.assertTrue(flow.run(p, resume=True))
            self.assertEqual(ask.call_count, 1)
        self.assertEqual(len(flow.team.owner_mail(p)), 2)

    def test_no_progress_returns_to_main_without_dispatch(self):
        p = self.start(delegated())
        self.turns = dict(review=[finish("一")], dev=[finish("二")])
        with patch.object(
            astra,
            "lead",
            side_effect=[
                order("dev", "review"),
                order("dev", text=" 推导边界并用穷举核对 "),
            ],
        ) as ask:
            self.assertTrue(flow.run(p))
            self.assertTrue(flow.run(p, resume=True))
            self.assertEqual(ask.call_count, 2)
        self.assertEqual(flow.summary(p)["team"]["decision"]["action"], "wait")
        self.assertEqual(len(self.prompts), 2)
        with self.assertRaisesRegex(ValueError, "handoff"):
            flow.complete(p, "不能跳过验收")

    def test_wait_and_outstanding_evidence(self):
        p = self.start(delegated())
        self.turns = dict(dev=[wait("等外部资料")])
        with patch.object(
            astra, "lead", side_effect=[order("dev"), final("wait")]
        ) as ask:
            self.assertTrue(flow.run(p))
            self.assertTrue(flow.run(p, resume=True))
            self.assertEqual(ask.call_count, 2)
        self.assertEqual(len(self.prompts), 1)

    def test_no_lead_fallback_or_unplanned_starters(self):
        for args in (dict(auto_decide=False), dict(lead="tal"), dict(starters=["dev"])):
            d = delegated()
            d["team"].update(args)
            with self.assertRaises(ValueError):
                flow.parse(d)
        p = self.start(delegated())
        with patch.object(astra, "lead", side_effect=RuntimeError("offline")):
            self.assertFalse(flow.run(p))
        self.assertFalse(self.prompts)
        self.assertEqual(flow.summary(p)["team"]["decision"]["action"], "error")

    def test_overlapping_writes_refused_before_snapshot(self):
        d = delegated()
        for t in d["tasks"]:
            t.update(
                role="patch",
                project=dict(
                    include=["m.py"], write=["m.py"], tests=["test/test_m.py"]
                ),
            )
        with self.assertRaisesRegex(ValueError, "disjoint"):
            self.start(d)

    def test_saved_fanout_is_atomic_on_interruption(self):
        p = self.start(delegated())
        original = flow.save

        def interrupted(path, obj):
            if path.name == ".mail.json":
                raise OSError("simulated outage")
            original(path, obj)

        with (
            patch.object(flow, "save", side_effect=interrupted),
            patch.object(astra, "lead", return_value=order("dev", "review")),
            self.assertRaises(OSError),
        ):
            flow.run(p)
        self.assertEqual(flow.team.owner_mail(p), [])
        self.turns = dict(review=[finish("一")], dev=[finish("二")])
        with patch.object(astra, "lead", return_value=final()) as ask:
            self.assertTrue(flow.run(p, resume=True))
        self.assertEqual(ask.call_count, 1)
        packet = ask.call_args.args[0]
        self.assertEqual(packet["exchanges"], [])
        self.assertEqual(len(packet["previous"][0]["assignments"]), 2)
        self.assertEqual(len(flow.team.owner_mail(p)), 2)
