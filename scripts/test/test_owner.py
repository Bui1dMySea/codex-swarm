"""Decisions receive only the current handoff and can only wake registered members."""

import unittest
from unittest.mock import patch

import test_team as fixtures
from test_team import flow, board, plan, finish, wait
import owner
import astra


def more(text="请复核 0 是否成立"):
    return dict(action="continue", to="dev", text=text, reason="还缺零值边界")


def done():
    return dict(action="complete", to="", text="", reason="已用独立例子复验")


class OwnerTests(unittest.TestCase):
    setUp = fixtures.TeamTests.setUp
    start = fixtures.TeamTests.start

    def assert_closed(self, p):
        before = len(self.prompts)
        detail = board.detail(p.name)
        self.assertFalse(detail["controls"])
        self.assertEqual(detail["closure"]["reply"], "已完成")
        self.assertEqual(detail["team"]["state"], "completed")
        self.assertFalse(detail["team"]["can_decide"])
        self.assertEqual(flow.summary(p)["closure"], detail["closure"])
        self.assertTrue(flow.run(p, resume=True))  # idempotent, no dispatch
        old_mail = flow.team.owner_mail(p)
        with self.assertRaisesRegex(RuntimeError, "completed"):
            flow.tell(p, dict(id="after", to="review", text="新证据"))
        for op in ("pause", "resume", "retry"):
            with self.assertRaisesRegex(RuntimeError, "completed"):
                board.control(p.name, op, {})
        self.assertEqual(flow.team.owner_mail(p), old_mail)
        self.assertEqual(len(self.prompts), before)

    def test_manual_owner_completion(self):
        p = self.start()
        with self.assertRaises(ValueError):
            flow.complete(p, "未交付")
        self.turns = dict(
            review=[finish("已完成", to="dev", text="复核")], dev=[finish("已完成")]
        )
        self.assertTrue(flow.run(p))
        self.assertFalse(board.detail(p.name).get("closure"))
        with flow.lock(p), self.assertRaises(RuntimeError):
            flow.complete(p, "执行中")
        first = flow.complete(p, "已独立核对")
        self.assertEqual(first, flow.complete(p, "重复操作"))
        self.assertEqual(len(owner.history(p)), 1)
        self.assertEqual(first["reason"], "已独立核对")
        self.assert_closed(p)

    def test_unread_evidence_blocks_manual_completion(self):
        p = self.start()
        self.turns = dict(
            review=[finish("ok", to="dev", text="检查")], dev=[finish("ok")]
        )
        self.assertTrue(flow.run(p))
        flow.save(
            p / ".mail.json",
            [dict(id="astra:pe", sender="astra", to="dev", at=1, text="新证据")],
        )
        with self.assertRaises(ValueError):
            flow.complete(p, "不能跳过未读证据")
        self.assertFalse(board.detail(p.name).get("closure"))

    def pilot(self, **kw):
        data = plan(**kw)
        data["team"].pop("auto_decide", None)
        p = self.start(data)
        self.turns = dict(
            review=[finish("复核", to="dev", text="自测")],
            dev=[finish("首轮完成"), finish("补测完成")],
        )
        return p

    def test_default_roundtrip_and_no_rebill(self):
        p = self.pilot()
        with patch.object(astra, "decide", side_effect=[more(), done()]) as ask:
            self.assertTrue(flow.run(p))
            self.assertEqual(ask.call_count, 2)
            self.assertEqual(len(self.prompts), 3)
            self.assertEqual(self.prompts[-1]["inbox"][0]["sender"], "astra")
            self.assertEqual(self.prompts[-1]["inbox"][0]["text"], more()["text"])
            again = ask.call_args_list[1].args[0]
            self.assertEqual(again["previous"][-1]["reason"], more()["reason"])
            self.assertIn("补测完成", str(again["members"]))
            self.assertTrue(flow.run(p, resume=True))
            self.assertEqual(ask.call_count, 2)
        info = board.detail(p.name)["team"]
        self.assertEqual(info["decision"]["action"], "complete")
        self.assertEqual(info["decision_count"], 2)
        self.assertEqual(len(flow.team.owner_mail(p)), 1)
        self.assertEqual(flow.summary(p)["team"]["decision"]["model"], "gpt-6.3-astra")
        self.assert_closed(p)

    def test_legacy_not_enrolled_or_modified(self):
        p = self.pilot()
        payload = flow.payload_for(p)
        payload["plan"]["team"].pop("auto_decide")
        flow.save(
            p / ".plan.json", dict(payload=payload, checksum=flow.digest(payload))
        )
        with patch.object(astra, "decide", side_effect=AssertionError("no billing")):
            self.assertTrue(flow.run(p))
        self.assertFalse(board.detail(p.name)["team"]["auto_decide"])
        self.assertEqual(flow.payload_for(p), payload)
        with self.assertRaises(ValueError):
            flow.parse(plan(auto_decide="yes"))

    def test_reject_bad_decisions(self):
        for v in [
            dict(more(), to="external"),
            dict(more(), action="merge"),
            dict(more(), model="sol"),
            dict(done(), text="extra"),
            dict(more(), text=""),
        ]:
            with self.subTest(v=v), self.assertRaises(ValueError):
                owner.validate(v, {"dev": {}}, [])
        with self.assertRaises(ValueError):
            owner.validate(more(), {"dev": {}}, [more()])

    def test_pause_during_review_preserves_one_reply(self):
        p = self.pilot()

        def pause(*args):
            self.assertTrue(board.detail(p.name)["active"])
            self.assertEqual(
                board.detail(p.name)["team"]["decision"]["action"], "reviewing"
            )
            self.assertEqual(board.control(p.name, "pause", {})[0], 200)
            return more()

        with patch.object(astra, "decide", side_effect=pause):
            self.assertFalse(flow.run(p))
        self.assertEqual(flow.team.owner_mail(p), [])
        self.assertTrue(board.detail(p.name)["team"]["can_decide"])
        with patch.object(astra, "decide", return_value=done()) as ask:
            self.assertTrue(flow.run(p, resume=True))
            self.assertEqual(ask.call_count, 1)
        self.assertEqual(len(flow.team.owner_mail(p)), 1)

    def test_external_event_supersedes_review(self):
        p = self.pilot()
        seq = []

        def answer(*args):
            if not seq:
                seq.append(1)
                flow.save(
                    p / ".mail.json",
                    [
                        dict(
                            id="astra:new",
                            to="dev",
                            sender="astra",
                            at=1,
                            text="新证据",
                        )
                    ],
                )
                return more()
            return done()

        with patch.object(astra, "decide", side_effect=answer):
            self.assertTrue(flow.run(p))
        self.assertEqual(len(flow.team.owner_mail(p)), 1)
        self.assertEqual(self.prompts[-1]["inbox"][0]["text"], "新证据")

    def test_unavailable_then_manual_resume(self):
        p = self.pilot()
        with patch.object(astra, "decide", side_effect=RuntimeError("unavailable")):
            self.assertFalse(flow.run(p))
        self.assertEqual(board.detail(p.name)["team"]["decision"]["action"], "error")
        self.assertTrue(board.detail(p.name)["team"]["can_decide"])
        self.assertEqual(flow.team.owner_mail(p), [])
        with patch.object(astra, "decide", return_value=done()):
            self.assertTrue(flow.run(p, resume=True))
        self.assertEqual(len(self.prompts), 2)

    def test_sleep_without_evidence_waits_and_wakes_once(self):
        p = self.pilot()
        self.turns = dict(
            review=[wait("缺实验数据"), finish("收到补充", to="dev", text="请复查")],
            dev=[finish("核对完毕")],
        )
        hold = dict(action="wait", to="", text="", reason="等待一休提供数据")
        with patch.object(astra, "decide", side_effect=[hold, done()]) as ask:
            self.assertTrue(flow.run(p))
            self.assertTrue(flow.run(p, resume=True))
            self.assertEqual(ask.call_count, 1)
            self.assertTrue(
                flow.tell(p, dict(id="new", to="review", text="补充新数据"))
            )
            self.assertEqual(ask.call_count, 2)

    def test_decision_time_is_billed_once_and_expiry_prevents_next_dispatch(self):
        p = self.pilot(seconds=120)
        clock = [0.0]

        def expire(*args):
            clock[0] += 121
            return more()

        with (
            patch.object(flow.team, "monotonic", side_effect=lambda: clock[0]),
            patch.object(astra, "decide", side_effect=expire),
        ):
            self.assertFalse(flow.run(p))
            self.assertEqual(len(self.prompts), 2)
            self.assertEqual(flow.team.owner_mail(p), [])
            self.assertEqual(flow.summary(p)["team"]["remaining_seconds"], 0)

    def test_sleep_cannot_be_declared_complete(self):
        p = self.pilot()
        self.turns = dict(review=[wait("仍缺关键证据")])
        with patch.object(astra, "decide", return_value=done()):
            self.assertFalse(flow.run(p))
        self.assertEqual(flow.summary(p)["team"]["decision"]["action"], "error")

    def test_auto_project_replay_and_second_review(self):
        data = plan(auto_decide=True)
        files = {
            "a.py": "a=1\n",
            "test/test_a.py": "from a import a\ndef test_a(): assert a >= 2\n",
        }
        data["tasks"][1]["project"] = dict(
            include=list(files), write=["a.py"], tests=["test/test_a.py"]
        )
        with (
            patch.object(fixtures.project, "snapshot", return_value=files),
            patch.object(
                astra, "decide", side_effect=[more("将值提升到 3 并复验"), done()]
            ) as ask,
        ):
            p = self.start(data)
            self.turns = dict(
                review=[finish("至少为2", to="dev", text="让测试通过")],
                dev=[
                    dict(tool="apply_patch", path="a.py", old="=1", new="=2"),
                    dict(tool="run_tests"),
                    finish("第一版"),
                    dict(tool="apply_patch", path="a.py", old="=2", new="=3"),
                    dict(tool="run_tests"),
                    finish("第二版"),
                ],
            )
            self.assertTrue(flow.run(p))
            self.assertEqual(ask.call_count, 2)
            for request in ask.call_args_list:
                info = request.args[0]
                self.assertEqual(info["combined_tests"]["passed"], 1)
                self.assertTrue(info["combined_tests"]["ok"])
            self.assertIn(
                "+a=3", ask.call_args_list[1].args[0]["members"]["dev"]["diff"]
            )
            self.assertEqual(files["a.py"], "a=1\n")

    def test_automatic_integration_does_not_accept_failed_check(self):
        p = self.pilot()
        plan_data, rows = flow.load(p)
        plan_data["tasks"][0]["project"] = {"write": ["x.py"]}
        for r in rows.values():
            r["status"] = "done"
        clock = flow.team.ActiveClock(flow, p, plan_data, rows)
        checks = dict(ok=False, passed=1, total=2, files=["x.py"])
        with (
            patch.object(flow, "integrate_locked", return_value=checks),
            patch.object(astra, "decide", return_value=done()),
            self.assertRaises(ValueError),
        ):
            owner.review(flow, p, plan_data, rows, [], [], clock)

    def test_queued_owner_delivery_survives_interruption(self):
        p = self.pilot()
        actual = flow.save

        def write(path, obj):
            if path.name == ".mail.json":
                raise OSError("simulated interrupted append")
            actual(path, obj)

        with (
            patch.object(flow, "save", side_effect=write),
            patch.object(astra, "decide", return_value=more()),
            self.assertRaises(OSError),
        ):
            flow.run(p)
        with patch.object(astra, "decide", return_value=done()) as ask:
            self.assertTrue(flow.run(p, resume=True))
            self.assertEqual(ask.call_count, 1)
        self.assertEqual(len(flow.team.owner_mail(p)), 1)

    def test_owner_session_fails_closed_on_wrong_route_or_permissions(self):
        import asyncio
        from unittest.mock import AsyncMock

        session = astra.Session(None)
        session.send = AsyncMock()
        for field, wrong in (
            ("modelProvider", "tal"),
            ("model", "other"),
            ("approvalPolicy", "on-request"),
            ("sandbox", {"type": "workspaceWrite"}),
        ):
            result = dict(
                modelProvider="openai",
                model=astra.MODEL,
                reasoningEffort=astra.EFFORT,
                sandbox={"type": "readOnly"},
                approvalPolicy="never",
                thread={"ephemeral": True, "id": "test"},
                cwd=str(astra.BASE),
            )
            result[field] = wrong
            session.call = AsyncMock(
                side_effect=[
                    {"codexHome": str(astra.HOME)},
                    {"account": {"type": "chatgpt"}},
                    result,
                ]
            )
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                asyncio.run(session.start(astra.BASE))

    def test_pause_before_model_call_can_resume(self):
        p = self.pilot()

        def pause(*args):
            flow.set_paused(p, True)
            return None

        with patch.object(owner, "review", side_effect=pause):
            self.assertFalse(flow.run(p))
        self.assertTrue(flow.summary(p)["team"]["can_decide"])
        with patch.object(astra, "decide", return_value=done()) as ask:
            self.assertTrue(flow.run(p, resume=True))
            self.assertEqual(ask.call_count, 1)
