"""Isolated roster, lab, crash and cross-process quota regressions."""

import json
from pathlib import Path
import subprocess
import sys
import time
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch
from test_lead import delegated, order, final, fixtures, flow, finish
import astra
import board
import member_lab
import host_jobs
import roster
import sandbox


def end(name):
    return dict(action="end", to=name, seconds=0)


def hire(name, old="", template="review"):
    return dict(
        order(name, text="【求证】复算边界并核验交接的反例"),
        hires=[dict(id=name, template=template, replaces=old)],
        controls=[end(old)] if old else [],
    )


def team(size=2):
    p = delegated()
    p["tasks"] += [dict(id=f"test{i}", task="独立验证") for i in range(2, size)]
    p["team"]["reserve"] = [t["id"] for t in p["tasks"]]
    return p


class Dynamic(TestCase):
    setUp = fixtures.TeamTests.setUp
    start = fixtures.TeamTests.start

    def test_new_helper_sleeps_and_reuses_identity(self):
        path = self.start(team())
        self.turns = {"probe": [finish("首轮结论"), finish("更新结论")]}
        with patch.object(astra, "lead", side_effect=[hire("probe"), final("wait")]) as lead:
            self.assertTrue(flow.run(path))
        packet = lead.call_args.args[0]
        self.assertTrue(packet["members"]["probe"]["lifetime"]["auto_sleep"])
        self.assertEqual(packet["roster"]["vacancies"], 7)
        info = flow.summary(path)["team"]
        self.assertIn("probe", info["sleeping"])
        self.assertTrue(info["member_lifetimes"]["probe"]["auto_sleep"])
        self.assertNotIn("probe", info["ready"])
        self.assertEqual(info["roster"]["count"], 3)
        view = board.detail(path.name, scene=True)
        self.assertEqual(next(x for x in view["tasks"] if x["id"] == "probe")["mode"], "sleep")
        with patch.object(astra, "lead", return_value=final()):
            self.assertTrue(flow.tell(path, dict(id="recheck", to="probe", text="新增反例")))
        rows = flow.load(path)[1]
        self.assertEqual(rows["probe"]["calls"], 2)
        self.assertEqual(rows["probe"]["answer"], "更新结论")
        self.assertIn("首轮结论", str(rows["probe"]["events"]))
        self.assertEqual(len(self.prompts), 2)
        self.assertEqual(flow.summary(path)["team"]["roster"]["count"], 3)
        self.assertFalse(roster.ended(flow.owner.history(path)))

    def test_replace_at_capacity_and_archive(self):
        path = self.start(team(10))
        saved = (path / ".plan.json").read_bytes()
        self.turns = dict(
            review=[finish("原始证据")], new1=[finish("【核验】复算完成")]
        )
        replies = [
            order("review"),
            hire("new1", "review"),
            dict(final(), controls=[end("new1")]),
        ]
        with patch.object(astra, "lead", side_effect=replies):
            self.assertTrue(flow.run(path))
        self.assertEqual((path / ".plan.json").read_bytes(), saved)
        plan, rows = flow.load(path)
        self.assertEqual(rows["review"]["answer"], "原始证据")
        self.assertEqual(len(rows), 11)
        self.assertEqual(roster.ended(flow.owner.history(path)), {"review", "new1"})
        self.assertNotIn("review", self.prompts[-1]["colleagues"])
        self.assertEqual(plan["tasks"][-1]["model"], plan["tasks"][0]["model"])
        self.assertEqual(flow.summary(path)["team"]["decision"]["action"], "handoff")
        with self.assertRaises(ValueError):
            flow.tell(path, dict(to="review", text="再派工", id="x"))
        view = board.detail(path.name, scene=True)
        self.assertEqual(view["tasks"][-1]["mode"], "end")
        self.assertEqual(view["tasks"][-1]["membership"]["replaces"], "review")
        self.assertEqual(view["tasks"][0]["membership"]["successor"], "new1")
        self.assertEqual(view["team"]["roster"]["count"], 9)

        self.assertEqual(board.listing(cards=True)[0]["total"], 9)

    def test_schema_is_scoped_to_lead_and_grant(self):
        for lab, research in ((True, False), (False, True), (True, True)):
            packet = dict(roster={}, host_jobs={}, member_lab=lab)
            if research:
                packet["research"] = {}
            with patch.object(astra, "invoke") as invoke:
                astra.lead(packet, Path.cwd(), 10)
                schema = invoke.call_args.kwargs["schema"]
                self.assertIn("hires", schema["required"])
                self.assertEqual("python" in schema["required"], research)
                self.assertCountEqual(schema["properties"], schema["required"])
        self.assertNotIn("hires", astra.SCHEMA["properties"])

    def test_fixed_write_scope_cannot_be_cloned(self):
        plan = dict(tasks=[dict(id="fixed", project=dict(write=["code.py"]))])
        with self.assertRaisesRegex(ValueError, "unauthorized template"):
            roster.validate(
                hire("other", template="fixed")["hires"],
                plan,
                {"fixed": {}},
                [],
                "dispatch",
                set(),
            )

    def test_denied(self):
        path = self.start(team(10))
        plan, rows = flow.load(path)
        valid = hire("new1", "review")
        for bad in [
            hire("extra"),
            hire("review", "review"),
            hire("astra", "review"),
            hire("../x", "review"),
            hire("person", "review", "other_team"),
            dict(valid, hires=[dict(valid["hires"][0], model="terra")]),
            dict(valid, controls=[]),
            dict(valid, assignments=order("dev")["assignments"]),
        ]:
            with self.subTest(bad=bad), patch.object(astra, "lead", return_value=bad):
                with flow.lock(path):
                    flow.owner.decide_once(flow, path, plan, rows)
                self.assertEqual(flow.owner.history(path)[-1]["action"], "error")
                self.assertEqual(len(flow.load(path)[1]), 10)
        self.assertFalse(roster.ended(flow.owner.history(path)))

    def test_dispatch_crash(self):
        path = self.start(team())
        save = flow.save

        def interrupted(file, value):
            if file.name == ".mail.json":
                raise OSError("power loss")
            return save(file, value)

        with (
            patch.object(astra, "lead", return_value=hire("new1")),
            patch.object(flow, "save", interrupted),
        ):
            with self.assertRaisesRegex(OSError, "power loss"):
                flow.run(path)
        self.turns = dict(new1=[finish("通过")])
        with patch.object(astra, "lead", return_value=final()) as lead:
            self.assertTrue(flow.run(path, resume=True))
        self.assertEqual(lead.call_count, 1)
        self.assertEqual(len(flow.team.owner_mail(path)), 1)
        self.assertEqual(len(self.prompts), 1)
        self.assertEqual(flow.load(path)[1]["new1"]["calls"], 1)

    def test_pause_and_new_mail_during_review(self):
        for pause in (True, False):
            path = self.start(team())

            def change(*args, **kwargs):
                if pause:
                    flow.set_paused(path, True)
                else:
                    with flow.gate(path):
                        flow.save(
                            path / ".mail.json",
                            [
                                dict(
                                    to="review",
                                    text="新增证据",
                                    id="astra:late",
                                    sender="astra",
                                    at=time.time(),
                                )
                            ],
                        )
                return hire("new1", "review")

            with patch.object(astra, "lead", side_effect=change), flow.lock(path):
                flow.owner.decide_once(flow, path, *flow.load(path))
            self.assertNotIn("new1", flow.load(path)[1])
            self.assertFalse(roster.ended(flow.owner.history(path)))

    def test_concurrent_and_unresolved(self):
        path = self.start(team())
        _, rows = flow.load(path)
        with flow.lock(path), self.assertRaises(RuntimeError), flow.lock(path):
            self.fail("two writers")
        for status in ("running", "uncertain"):
            rows["review"]["status"] = status
            with self.assertRaises(ValueError):
                roster.guard_release(flow, path, rows, [], {"review"})
        rows["review"]["status"] = "done"
        mail = [
            dict(
                id="x",
                sender="dev",
                to="review",
                text="接口",
                at=1,
                agreement_kind="interface",
            )
        ]
        for ids in ([], ["x"]):
            rows["review"]["received"] = ids
            with self.assertRaises(ValueError):
                roster.guard_release(flow, path, rows, mail, {"review"})

    def test_parallel_hires_and_retask(self):
        path = self.start(dict(team(), parallel=2))
        barrier = Barrier(2, timeout=10)

        def parallel():
            barrier.wait()
            return finish("【交叉】独立完成")

        self.turns = dict(
            left1=[parallel, finish("【复验】新任务完成")], right1=[parallel]
        )
        batch = dict(
            order("left1", "right1", text="【交叉】独立复算"),
            hires=[hire(n)["hires"][0] for n in self.turns],
        )
        again = dict(order("left1", text="【复验】补充反例"), controls=[end("right1")])
        with patch.object(astra, "lead", side_effect=[batch, again, final()]):
            self.assertTrue(flow.run(path))
        _, rows = flow.load(path)
        self.assertEqual(rows["left1"]["calls"], 2)
        self.assertIn("复验", rows["left1"]["display_profile"])
        self.assertNotIn("right1", self.prompts[-1]["colleagues"])
        self.assertEqual(flow.summary(path)["team"]["roster"]["count"], 3)

    def test_pending_receipt(self):
        path = self.start(team())
        _, rows = flow.load(path)
        with self.assertRaisesRegex(ValueError, "host work"):
            roster.guard_release(
                flow, path, rows, [], {"review"}, {"job": {"status": "unknown"}}
            )
        (member_lab.workspace(path, "review") / ".research/00000001").mkdir(
            parents=True
        )
        with self.assertRaisesRegex(ValueError, "lab receipt"):
            roster.guard_release(flow, path, rows, [], {"review"})

    def test_inherited_lab(self):
        path = self.start(team(), start_paused=True)
        host_jobs.bind(
            flow,
            path,
            dict(
                deadline=int(time.time() + 240),
                effort="medium",
                jobs={},
                research=dict(seconds=60, files={}),
            ),
        )
        member_lab.grant(flow, path)
        grant = (path / member_lab.GRANT).read_bytes()
        self.turns = dict(
            new1=[
                dict(
                    tool="experiment",
                    summary="合成复算",
                    python="print('RESULT {\\\"total\\\": 6}')",
                ),
                finish("完成"),
            ],
            new2=[
                dict(
                    tool="experiment",
                    summary="独立验证",
                    python="print('RESULT {\\\"sum\\\": 6}')",
                ),
                finish("完成"),
            ],
        )
        with patch.object(
            astra,
            "lead",
            side_effect=[
                dict(d, host_job="", python="")
                for d in (hire("new1"), hire("new2", "new1"), final())
            ],
        ):
            self.assertTrue(flow.run(path, resume=True))
        self.assertEqual(grant, (path / member_lab.GRANT).read_bytes())
        for n in ("new1", "new2"):
            receipt = member_lab.workspace(path, n) / ".research/00000001/receipt.json"
            self.assertEqual(json.loads(receipt.read_text())["status"], "ok")
        self.assertEqual(len(member_lab.shared(path)), 2)
        note = flow.team.owner_mail(path)[-1]["text"]
        self.assertIn('"previous": "new1"', note)
        self.assertIn("00000001", note)
        for n in ("new1", "another"):
            with self.assertRaises(ValueError):
                member_lab.access(flow, path, n)
        self.assertEqual(member_lab.access(flow, path, "new2")["run"], path.name)

    def test_shared_memory(self):
        runtime = flow.swarm.STATE
        runtime.mkdir(parents=True, exist_ok=True)
        (runtime / sandbox.SLOT_CONFIG).write_text("50")
        with patch.object(sandbox, "RUNTIME", runtime):
            with sandbox.slot(memory_mb=98304), sandbox.slot(memory_mb=98304):
                program = """import sys,time
sys.path.insert(0,sys.argv[2])
import sandbox
from pathlib import Path
sandbox.RUNTIME=Path(sys.argv[1])
try:
    with sandbox.slot(time.monotonic()+.3,memory_mb=65536):sys.exit(1)
except TimeoutError:print('capacity blocked')
"""
                out = subprocess.check_output(
                    [
                        sys.executable,
                        "-B",
                        "-c",
                        program,
                        str(runtime),
                        str(Path(sandbox.__file__).resolve().parent),
                    ],
                    text=True,
                )
                self.assertIn("capacity blocked", out)
            with sandbox.slot(memory_mb=65536):
                self.assertTrue(True)
