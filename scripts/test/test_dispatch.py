"""Regression tests for critical paths, work conservation and prompt deltas."""

import random
import threading
from unittest import TestCase

import test_flow as fixtures
from test_flow import flow, node, ok
import test_team as team_fixtures
from test_team import finish, wait


class DispatchTests(TestCase):
    setUp = fixtures.FlowTests.setUp
    start = fixtures.FlowTests.start

    def test_weighted_priority_and_stable_ties(self):
        tasks = [
            node("z", work_units=2),
            node("x", work_units=5),
            node("a"),
            node("b", "a", work_units=5),
            node("c", "b", work_units=2),
        ]
        plan = flow.parse(dict(tasks=tasks, parallel=2))
        self.assertEqual(flow.preview(plan)[0], ["a", "x"])
        self.assertEqual(
            flow.preview(flow.parse(dict(tasks=[node("r"), node("s")]))), [["r", "s"]]
        )
        order = []

        def answer(job, *args):
            order.append(job["task"].split("job ")[1][0])
            return ok(job, *args)

        self.execute.side_effect = answer
        self.assertTrue(flow.run(self.start(tasks, parallel=1)))
        self.assertEqual(order, ["a", "b", "x", "z", "c"])
        for bad in (True, 0, -2, 1.5):
            with self.assertRaises(ValueError):
                self.start([node("x", work_units=bad)])

    def test_newly_unblocked_branch_does_not_wait_for_straggler(self):
        slow = threading.Event()
        released = threading.Event()

        def answer(job, *args):
            if "job slow" in job["task"]:
                slow.set()
                self.assertTrue(
                    released.wait(3), "wave barrier held the dependent task"
                )
            if "job start" in job["task"]:
                self.assertTrue(slow.wait(3))
            if "job child" in job["task"]:
                released.set()
            return ok(job, *args)

        self.execute.side_effect = answer
        self.assertTrue(
            flow.run(
                self.start(
                    [node("slow"), node("start"), node("child", "start")], parallel=2
                )
            )
        )

    def test_structural_advice_is_not_model_authorization(self):
        p = flow.parse(
            dict(
                tasks=[
                    node("d", role="derive", difficulty="hard"),
                    node("b", role="diagnose", difficulty="hard"),
                ]
            )
        )
        report = flow.routing.advice(p)
        self.assertEqual(
            [report["tasks"][n]["suggested_model"] for n in ("d", "b")],
            ["terra", "sol"],
        )
        self.assertTrue(all(t["model"] == "flash" for t in p["tasks"]))
        self.assertTrue(
            flow.routing.advice(flow.parse(dict(mode="review", task="对照需求")))[
                "warnings"
            ]
        )
        self.assertFalse(flow.routing.advice(p)["warnings"])
        with self.assertRaises(ValueError):
            self.start([node("x", model="sol", difficulty="deep", hard_reason="many")])

    def test_graph_oracle_and_deep_chain(self):
        from routing import bottom_ranks

        for seed in range(100):
            rng = random.Random(seed)
            graph = {
                str(i): [str(j) for j in range(i) if rng.random() < 0.18]
                for i in range(21)
            }
            weights = {k: rng.randint(1, 12) for k in graph}
            oracle = {}
            for k in reversed(graph):
                oracle[k] = weights[k] + max(
                    (oracle[n] for n in oracle if k in graph[n]), default=0
                )
            self.assertEqual(bottom_ranks(graph, weights), oracle)
        chain = {str(i): [str(i - 1)] if i else [] for i in range(10000)}
        self.assertEqual(bottom_ranks(chain, {})["0"], 10000)


class ContextTests(TestCase):
    setUp = team_fixtures.TeamTests.setUp
    start = team_fixtures.TeamTests.start

    def test_empty_optional_fields_are_not_another_paid_turn(self):
        p = self.start()
        self.turns = dict(review=[finish("已验证", to=None, text="")])
        self.assertTrue(flow.run(p))
        self.assertEqual(len(self.prompts), 1)
        self.assertEqual(flow.team.owner_mail(p), [])
        self.assertEqual(flow.summary(p)["team"]["messages"], 0)

    def test_same_thread_delta_then_full_wakeup(self):
        path = self.start()
        self.turns = dict(
            review=[
                dict(tool="send", to="dev", text="求解", summary="待结果"),
                wait("复核中"),
            ],
            dev=[finish("结果")],
        )
        self.assertTrue(flow.run(path))
        first, delta = [p for p in self.prompts if p["member"] == "review"]
        self.assertIn("goal", first)
        self.assertNotIn("recent", delta)
        self.assertNotIn("responsibility", delta)
        self.assertIn("last_result", delta)
        self.turns["review"] = [finish("已核对")]
        self.assertTrue(
            flow.tell(path, dict(id="verified", to="review", text="新证据"))
        )
        self.assertEqual(self.prompts[-1]["memory"], "复核中")
        self.assertEqual(self.prompts[-1]["goal"], first["goal"])
        self.assertEqual(flow.load(path)[1]["review"]["delta_prompts"], 1)
