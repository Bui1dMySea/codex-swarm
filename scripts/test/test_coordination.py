"""Peer decisions and stalled-member isolation through the scheduler."""

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import test_team as fixtures
from test_team import flow, finish, plan
from test_lead import delegated, final, order
import astra
import coordination
import project


def proposal(text="我列零值，dev 独立复验"):
    return dict(tool="propose", to="dev", kind="review", text=text, summary="核对零值")


def reply(tool, reference="review:1"):
    return dict(tool=tool, to="review", proposal=reference, summary="先用手算核对")


class CoordinationTests(TestCase):
    setUp = fixtures.TeamTests.setUp
    start = fixtures.TeamTests.start

    def test_negotiation_survives_resume_without_escalation(self):
        p = self.start(dict(delegated(), parallel=1))

        def pause_then_propose():
            flow.set_paused(p, True)
            return proposal()

        self.turns = dict(
            review=[
                pause_then_propose,
                fixtures.wait("等待第一份提议的答复"),
                proposal("我列反例，dev 独立穷举"),
                finish("反例已交付"),
            ],
            dev=[
                reply("decline"),
                reply("accept", "review:3"),
                finish("穷举与手算一致"),
            ],
        )
        with patch.object(astra, "lead", side_effect=[order("review"), final()]) as ask:
            self.assertFalse(flow.run(p))
            self.assertEqual(flow.summary(p)["team"]["peer_agreements"]["pending"], 1)
            self.assertTrue(flow.run(p, resume=True))
        self.assertEqual(ask.call_count, 2)
        info = flow.summary(p)["team"]
        self.assertEqual(
            info["peer_agreements"], dict(pending=0, accepted=1, declined=1)
        )
        self.assertEqual(info["state"], "submitted")
        self.assertIn("agreement_reply", str(ask.call_args.args[0]["exchanges"]))

    def test_only_addressed_member_can_accept_once(self):
        message = dict(
            id="review:1",
            sender="review",
            to="dev",
            text="一起复验",
            agreement_kind="review",
            at=1,
        )
        row = dict(events=[], calls=2)

        def clean(value, _):
            return value

        with self.assertRaises(ValueError):
            coordination.message("other", row, reply("accept"), [message], {}, clean)
        with self.assertRaises(ValueError):
            coordination.message("dev", row, reply("accept"), [], {}, clean)

        event = dict(tool="accept")
        recorded = coordination.message(
            "dev", row, reply("accept"), [message], event, clean
        )
        self.assertTrue(recorded["recorded"])
        row["events"].append(event)
        with self.assertRaises(project.ActionFormatError):
            coordination.message("dev", row, reply("decline"), [message], {}, clean)

    def test_stuck_member_pauses_and_peers_continue(self):
        data = delegated()
        data.update(parallel=2)
        data["tasks"].append(dict(id="checker", task="对照手算"))
        files = {
            "a.py": "a=1\n",
            "test/test_a.py": "from a import a\ndef test_a():\n    assert a == 1\n",
        }
        data["tasks"][1]["project"] = dict(
            include=list(files), write=["a.py"], tests=["test/test_a.py"]
        )
        self.enterContext(patch.object(project, "snapshot", return_value=files))
        p = self.start(data)
        read = dict(tool="read_file", path="a.py")

        # Pause mid-run to verify the warning and earlier observations survive.
        def pause_then_read():
            flow.set_paused(p, True)
            return read

        self.turns = dict(
            dev=[
                read,
                dict(read, start=1),
                pause_then_read,
                read,
                read,
                finish("不可执行"),
            ],
            review=[finish("继续推导并交付")],
            checker=[fixtures.wait("等另一份样例"), finish("交叉复验已交付")],
        )
        with patch.object(
            astra,
            "lead",
            side_effect=[order("dev", "review", "checker"), final("wait")],
        ) as ask:
            self.assertFalse(flow.run(p))
            self.assertFalse(flow.run(p, resume=True))
        rows = flow.load(p)[1]
        self.assertEqual(
            (rows["dev"]["status"], rows["dev"]["error"]), ("failed", "NoProgress")
        )
        self.assertEqual(len(self.turns["dev"]), 1)
        self.assertEqual(rows["review"]["answer"], "继续推导并交付")
        self.assertEqual(ask.call_count, 2)
        self.assertEqual(
            set(
                name
                for name, item in ask.call_args.args[0]["members"].items()
                if "incident" in item
            ),
            {"dev"},
        )
        self.assertIn(
            "no_progress",
            [
                prompt["last_result"]
                for prompt in self.prompts
                if prompt["member"] == "dev"
            ][-1],
        )
        # New evidence for a peer remains dispatchable after the stall.
        with patch.object(astra, "lead", return_value=final("wait")):
            flow.tell(p, dict(id="sample-2", to="checker", text="边界值 2"))
        self.assertEqual(flow.load(p)[1]["checker"]["answer"], "交叉复验已交付")
        self.assertEqual(
            flow.summary(p)["team"]["no_progress"], dict(warnings=1, stopped=["dev"])
        )

    def test_new_ranges_revisions_and_test_failures_reset_repetitions(self):
        row = {}
        dev = SimpleNamespace(
            files={"a.py": "a=1"}, last={"code": 1, "cases": {"test": "failed"}}
        )

        def observe(action, result):
            return coordination.observe(row, action, {}, result, dev, flow.digest)

        for start in range(1, 7):
            self.assertIsNone(
                observe(dict(tool="read_file", path="a.py", start=start), {})
            )
        for code in range(6):
            dev.files["a.py"] = f"a={code}"
            self.assertIsNone(
                observe(dict(tool="run_tests"), {"output": "failed in 0.01s"})
            )
        for voltage in range(6):
            self.assertIsNone(
                observe(
                    dict(tool="run_tests"), {"output": f"failed at {voltage} in 0.01s"}
                )
            )
        outcomes = [
            observe(dict(tool="run_tests"), {"output": f"1 failed in 0.0{i}s"})
            for i in range(5)
        ]
        self.assertEqual(outcomes, [None, None, "warned", "warned", "stopped"])

    def test_only_fresh_owner_evidence_recovers_direct_member(self):
        data = plan()
        data["team"]["starters"] = ["review", "observer"]
        data["tasks"].append(dict(id="observer", task="保留本地复核结果"))
        p = self.start(dict(data, parallel=1))
        repeated = dict(tool="send", to="dev", text="请复验零值", summary="等待结果")
        self.turns = dict(
            review=[repeated] * 5 + [finish("改用小样本穷举")],
            dev=[fixtures.wait("等待新证据")] * 6,
            observer=[
                dict(tool="send", to="dev", summary="继续取证", text=f"独立结果 {i}")
                for i in range(5)
            ]
            + [finish("独立结果已提交", to="review", text="新的边界实验已完成")],
        )
        self.assertFalse(flow.run(p))
        rows = flow.load(p)[1]
        self.assertEqual(rows["review"]["error"], "NoProgress")
        self.assertEqual(rows["observer"]["answer"], "独立结果已提交")
        self.assertGreater(rows["observer"]["finished"], rows["review"]["finished"])
        self.assertFalse(flow.run(p, resume=True))
        self.assertEqual(len(self.turns["review"]), 1)
        self.assertTrue(
            flow.tell(p, dict(id="new-method", to="review", text="改用小样本穷举"))
        )
        self.assertEqual(flow.load(p)[1]["review"]["answer"], "改用小样本穷举")

    def test_same_failure_after_distinct_edits_only_stops_editor(self):
        data = plan()
        data["team"]["starters"] = ["dev", "review"]
        files = {"a.py": "a=1\n", "test/test_a.py": "def test_a(): assert False\n"}
        data["tasks"][1]["project"] = dict(
            include=list(files), write=["a.py"], tests=["test/test_a.py"]
        )
        self.enterContext(patch.object(project, "snapshot", return_value=files))
        p = self.start(dict(data, parallel=1))
        edits = []
        for n in range(1, 6):
            edits.extend(
                [
                    dict(tool="apply_patch", path="a.py", old=f"={n}", new=f"={n + 1}"),
                    dict(tool="run_tests"),
                ]
            )
        self.turns = dict(dev=edits + [finish("不执行")], review=[finish("核对完成")])
        failure = dict(
            ok=False,
            reported=True,
            passed=0,
            total=1,
            code=1,
            cases={"test/test_a.py::test_a": "failed"},
            output="assert False",
        )
        with patch.object(flow.team.native, "run", return_value=failure):
            self.assertFalse(flow.run(p))
        rows = flow.load(p)[1]
        self.assertEqual(rows["review"]["answer"], "核对完成")
        self.assertEqual(rows["dev"]["error"], "NoProgress")
        self.assertEqual(
            [
                e["progress"]
                for e in rows["dev"]["events"]
                if e.get("cause") == "same_failure"
            ],
            ["warned", "stopped"],
        )
        self.assertTrue(
            any(coordination.SAME_FAILURE in x["last_result"] for x in self.prompts)
        )
        self.assertEqual(len(self.turns["dev"]), 1)

    def test_changed_evidence_or_success_resets_stall(self):
        row = {}
        dev = SimpleNamespace(
            files={}, last=dict(ok=False, code=1, cases={"x": "failed"})
        )
        for i in range(10):
            dev.files = {"a": str(i)}
            dev.last["output"] = f"assert {i} == 12"
            self.assertIsNone(coordination.check_revision(row, dev, flow.digest))
        dev.last["ok"] = True
        coordination.check_revision(row, dev, flow.digest)
        self.assertNotIn("verification", row)

    def test_slow_request_only_signals_while_thinking(self):
        p = self.start(plan())

        def check():
            with patch.object(coordination, "SLOW_SECONDS", 0):
                self.assertIn("review", flow.summary(p)["team"]["slow_replies"])
            return finish("回复正常")

        self.turns = dict(review=[check])
        flow.run(p)
        self.assertEqual(flow.summary(p)["team"]["slow_replies"], {})
        self.assertEqual(flow.load(p)[1]["review"]["answer"], "回复正常")
