"""Projection and cursor regression cases. No model, project or network access."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board
import board_scene as scene
import flow


class SceneTests(unittest.TestCase):
    def test_initial_view_preserves_topology_without_old_bodies(self):
        messages = [
            dict(
                id=str(i), sender="a", to="b", at=i, text="原文", agreement_kind="test"
            )
            for i in range(70)
        ]
        view = dict(
            closed=False,
            decisions=[dict(number=1, action="wait", reason="依据")],
            messages=messages,
        )
        self.assertIs(scene.initial(view), view)
        view["closed"] = True
        initial = scene.initial(view)
        self.assertTrue(initial["preview"])
        self.assertEqual(
            [m["id"] for m in initial["messages"]], [m["id"] for m in messages]
        )
        self.assertEqual(initial["messages"][-3:], messages[-3:])
        self.assertNotIn("text", initial["messages"][0])
        self.assertNotIn("reason", initial["decisions"][0])
        self.assertEqual(view["messages"][0]["text"], "原文")
        self.assertEqual(view["decisions"][0]["reason"], "依据")

    def test_member_and_lead_activity(self):
        run = dict(active=True, paused=False, closure=None, team={})
        task = dict(id="agent", status="running")
        self.assertEqual(scene.member_mode(run, task), "active")
        self.assertEqual(scene.lead_mode(run), "ready")
        run["team"]["decision"] = {"action": "reviewing"}
        self.assertEqual(scene.lead_mode(run), "active")
        run["active"] = False
        self.assertEqual(scene.lead_mode(run), "alert")
        self.assertEqual(scene.member_mode(run, task), "alert")
        task["status"] = "done"
        self.assertEqual(scene.member_mode(run, task), "ready")
        for life, expected in [
            ("sleep", "sleep"),
            ("expired", "alert"),
            ("end", "end"),
        ]:
            run["team"]["member_lifetimes"] = {"agent": {"state": life}}
            self.assertEqual(scene.member_mode(run, task), expected)
        run["closure"] = {"terminal": True}
        self.assertEqual(scene.lead_mode(run), "end")

    def test_journal_is_not_truncated_or_duplicated(self):
        root = flow.swarm.STATE / "offline-tests" / uuid4().hex
        with patch.object(board, "RUNS", root), patch.object(flow, "RUNS", root):
            path = flow.create(
                dict(
                    series="看板",
                    title="看板｜隔离通信",
                    team=dict(lead="astra", goal="测试", acceptance="通过"),
                    tasks=[dict(id=x, task="验证") for x in ("a", "b")],
                ),
                Path.cwd(),
            )
            mail = [
                dict(id=str(i), sender="a", to="b", text="讨论", at=i)
                for i in range(108)
            ]
            for member in ("a", "b"):
                events = (
                    [dict(tool="send", message=m) for m in mail]
                    if member == "a"
                    else [dict(tool="receive", **m) for m in mail]
                )
                flow.save(
                    path / (member + ".json"),
                    dict(
                        id=member,
                        run=path.name,
                        status="done",
                        answer="code",
                        events=events,
                    ),
                )
            decisions = [
                dict(action="wait", key=str(i), number=i, at=i) for i in range(37)
            ]
            flow.save(path / ".decisions.json", dict(run=path.name, items=decisions))
            view = board.detail(path.name, scene=True)
            self.assertEqual(view["messages"], mail)
            self.assertEqual(len(view["decisions"]), 37)
            self.assertNotIn("events", view["tasks"][0])
            self.assertNotIn("answer", view["tasks"][0])
            self.assertFalse(board.listing(cards=True)[0]["closed"])
            self.assertEqual(len(board.detail(path.name)["team"]["mail"]), 100)

    def test_running_lead_experiment(self):
        for job in ({"host_job": "first"}, {"python": "pass"}):
            decision = dict(action="experiment", **job)
            run = dict(active=True, paused=False, closure=None, team={"decision": decision})
            self.assertEqual(scene.lead_mode(run), "active")
            run["team"]["decision"] = None
            self.assertEqual(scene.lead_mode(run, [decision]), "active")
            run["active"] = False
            self.assertEqual(scene.lead_mode(run, [decision]), "ready")
            run["team"]["decision"] = decision
            self.assertEqual(scene.lead_mode(run), "alert")
            run["closure"] = {"terminal": True}
            self.assertEqual(scene.lead_mode(run), "end")

    def test_cursor_invalidates_on_edit(self):
        initial = [dict(id="A", text="one")]

        def read(items, cursor=None):
            return json.loads(scene.encode(dict(messages=items), cursor))

        cursor = read(initial)["cursor"]
        extra = dict(id="B", text="two")
        self.assertEqual(read(initial + [extra], cursor)["messages"], [extra])
        for changed in ([], [extra], [extra] + initial, [dict(id="A", text="edited")]):
            data = read(changed, cursor)
            self.assertEqual(data["offset"], 0)
            self.assertEqual(data["messages"], changed)
