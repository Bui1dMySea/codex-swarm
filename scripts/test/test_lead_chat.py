"""Exercise opted-in Astra communication using local replies and the real wake loop."""

import fcntl
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import test_team as fixtures
from test_lead import delegated, final, order
from test_team import flow, finish
import astra
import lead_chat


def chat_plan(group="evidence-round"):
    plan = delegated()
    plan["collaboration_id"] = group
    plan["team"]["lead_chat"] = True
    return plan


def reply(action="handoff"):
    return dict(final(action), message="")


def send(text):
    return dict(reply("message"), message=text)


class LeadChatTests(TestCase):
    setUp = fixtures.TeamTests.setUp
    start = fixtures.TeamTests.start

    def test_termination_seals_only_named_run_and_keeps_history(self):
        import board

        a = self.start(chat_plan(), start_paused=True)
        b = self.start(chat_plan(), start_paused=True)
        checkpoint = (a / "dev.json").read_bytes()
        old = dict(number=1, action="wait", reason="待补证", key="earlier", at=1)
        flow.save(a / ".decisions.json", dict(run=a.name, items=[old]))
        self.assertFalse(board.detail(a.name, scene=True)["terminated"])
        end = flow.terminate(a, "停止，保留已有验证")
        self.assertEqual(flow.owner.history(a), [old, end])
        self.assertEqual((a / "dev.json").read_bytes(), checkpoint)
        self.assertFalse(flow.summary(a)["paused"])
        self.assertTrue(flow.summary(b)["paused"])
        self.assertIsNone(flow.owner.closure(b))
        self.assertFalse(board.detail(a.name)["controls"])
        view = board.detail(a.name, scene=True)
        self.assertTrue(view["terminated"])
        self.assertEqual(view["team"]["state"], "terminated")
        closed = flow.summary(a)["team"]
        self.assertEqual(closed["sleeping"], [])
        self.assertEqual(closed["roster"]["count"], 0)
        self.assertEqual(closed["lead_lifetime"]["state"], "end")
        self.assertEqual(view["lead_mode"], "end")
        self.assertTrue(all(t["mode"] == "end" for t in view["tasks"]))
        self.assertEqual(view["conclusion"], end["reason"])
        self.assertEqual(view["decisions"][-1]["action"], "terminate")
        for action in ("resume", "retry", "pause"):
            with self.assertRaisesRegex(RuntimeError, "terminated"):
                board.control(a.name, action, {})
        with self.assertRaisesRegex(RuntimeError, "terminated"):
            flow.tell(a, dict(id="late", to="dev", text="继续"))
        with self.assertRaisesRegex(RuntimeError, "terminated"):
            flow.limits.manage(flow, a, dict(action="wake", reason="尝试唤醒"))
        flow.terminate(b, "结束同轮另一组")
        cards = board.listing(cards=True)
        self.assertEqual(len(cards), 2)
        self.assertTrue(all(c["closed"] and c["terminated"] for c in cards))

    def test_requires_two_opted_in_plans_with_matching_scope(self):
        config = chat_plan()
        without_id = dict(config)
        without_id.pop("collaboration_id")
        with self.assertRaisesRegex(ValueError, "lead_chat"):
            flow.parse(without_id)
        a = self.start(config)
        disabled = chat_plan()
        disabled["team"].pop("lead_chat")
        self.start(disabled)
        flow.create(config, Path.cwd().parent)
        self.start(chat_plan("different-round"))
        with patch.object(
            astra, "lead", side_effect=AssertionError("unpaired request")
        ):
            with self.assertRaisesRegex(ValueError, "both opt-in"):
                flow.run(a)
        b = self.start(config)
        chat = lead_chat.for_run(flow, a, flow.load(a)[0])
        self.assertEqual(chat.peer(), b)
        with self.assertRaisesRegex(ValueError, "already has two"):
            self.start(config)

    def test_paused_peer_keeps_evidence_and_main_waits_for_both_handoffs(self):
        a = self.start(chat_plan())
        b = self.start(chat_plan(), start_paused=True)
        self.turns = dict(review=[finish("复核通过")] * 2, dev=[finish("试验通过")] * 2)
        assign = dict(order("dev", "review"), message="")
        with (
            patch.object(
                astra,
                "lead",
                side_effect=[
                    assign,
                    send("复验使用相同的分母。"),
                    reply(),
                    assign,
                    reply(),
                ],
            ),
            patch.object(
                lead_chat.subprocess,
                "Popen",
                side_effect=AssertionError("paused recipient was woken"),
            ),
        ):
            self.assertTrue(flow.run(a))
            self.assertEqual(flow.summary(a)["team"]["decision"]["action"], "handoff")
            self.assertTrue(flow.paused(b))
            self.assertEqual(flow.summary(b)["completed"], 0)
            with self.assertRaisesRegex(ValueError, "both Astra leads"):
                flow.complete(a, "对方尚未验收")
            self.assertTrue(flow.run(b, resume=True))
        self.assertTrue(flow.complete(a, "双方已交付")["terminal"])

    def test_both_leads_exchange_and_wake_without_main_relay(self):
        a, b = [self.start(chat_plan()) for _ in range(2)]
        self.turns = dict(review=[finish("复核通过")] * 2, dev=[finish("试验通过")] * 2)
        question, answer = (
            "请核对分母是否排除了缺失值。",
            "已核对，缺失值已排除，原分母为 17。",
        )
        wake_jobs = []
        confirmed = threading.Event()

        def ask(packet, cwd, timeout):
            name = cwd.parent.name
            self.assertEqual(packet["peer"]["id"], b.name if name == a.name else a.name)
            self.assertTrue(
                all(m["sender"] in (a.name, b.name) for m in packet["lead_messages"])
            )
            mail = [m["text"] for m in packet["lead_messages"]]
            self.assertFalse(
                any(m["text"] in (question, answer) for m in packet["exchanges"])
            )
            if packet["members"]["dev"]["status"] != "done":
                return dict(order("dev", "review"), message="")
            if name == a.name and not mail:
                return send(question)
            if name == b.name and mail == [question]:
                return send(answer)
            if mail == [question, answer]:
                return reply()
            return reply("wait")

        with ThreadPoolExecutor(max_workers=4) as pool:
            real_wake = lead_chat.wake_dispatch

            def wake(chat, peer):
                with (peer / ".lead-wake.lock").open("a") as guard:
                    try:
                        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        return
                    wake_jobs.append(
                        pool.submit(real_wake, flow, peer, os.dup(guard.fileno()))
                    )
                    confirmed.set()

            with (
                patch.object(astra, "lead", side_effect=ask),
                patch.object(lead_chat.Round, "wake", wake),
            ):
                self.assertTrue(flow.run(b))
                self.assertEqual(flow.summary(b)["team"]["decision"]["action"], "wait")
                with self.assertRaisesRegex(ValueError, "handoff"):
                    flow.complete(b, "仍在讨论")
                self.assertTrue(flow.run(a))
                self.assertTrue(confirmed.is_set())
                for job in wake_jobs:
                    job.result(timeout=8)
        chat = lead_chat.for_run(flow, a, flow.load(a)[0])
        mail = chat.messages(b)
        self.assertEqual(
            [(m["sender"], m["to"], m["text"]) for m in mail],
            [
                (a.name, b.name, question),
                (b.name, a.name, answer),
            ],
        )
        for path in (a, b):
            self.assertEqual(
                flow.summary(path)["team"]["decision"]["action"], "handoff"
            )
            self.assertEqual(len(flow.team.owner_mail(path)), 2)
            self.assertTrue(flow.complete(path, "核对双方证据并验收")["terminal"])
        self.assertEqual(chat.messages(b), mail)
