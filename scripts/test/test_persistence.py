"""No paid calls. Exercise real controller boundaries and both transport contracts."""

import asyncio
import json
import unittest
from unittest.mock import patch, AsyncMock

import test_team
from test_team import flow, board, finish
from test_lead import delegated, order, final
import astra
import lifetime
import lead
import swarm_sessions as sessions


def change(name, action, seconds=0):
    return dict(to=name, action=action, seconds=seconds)


def sample(input, cached, output):
    return dict(
        last=dict(
            inputTokens=input,
            cachedInputTokens=cached,
            outputTokens=output,
            totalTokens=input + output,
        ),
        modelContextWindow=1000,
    )


def packet(**fields):
    return dict(
        dict(
            goal="实验",
            acceptance="验收",
            members={
                "x": dict(task="复核", result="旧结论", incident={"error": "error"})
            },
            previous=[],
            exchanges=[],
            remaining_seconds=300,
            combined_tests=None,
        ),
        **fields,
    )


class Persistence(unittest.TestCase):
    def test_responses_context_binding(self):
        with patch.dict(flow.os.environ):
            flow.os.environ.pop("TAL_SWARM_CONTEXT", None)
            self.assertEqual(flow.sdk_sources({})["responses_context"], "dialogue")
        for mode in ("full", "dialogue"):
            with patch.dict(flow.os.environ, TAL_SWARM_CONTEXT=mode):
                self.assertEqual(flow.sdk_sources({})["responses_context"], mode)
        with patch.dict(flow.os.environ, TAL_SWARM_CONTEXT="unknown"):
            with self.assertRaises(ValueError):
                flow.sdk_sources({})

    setUp = test_team.TeamTests.setUp
    start = test_team.TeamTests.start

    def test_lead_sleep_and_wake_even_with_unread_mail(self):
        path = self.start(delegated())
        self.turns = dict(
            review=[finish("已核验", to="dev", text="核对")], dev=[finish("一致")]
        )
        first = dict(order("review"), controls=[change("dev", "sleep")])
        second = dict(
            order("dev"), controls=[change("dev", "wake", 200), change("review", "end")]
        )
        with patch.object(astra, "lead", side_effect=[first, second, final()]) as ask:
            self.assertTrue(flow.run(path))
        info = flow.summary(path)["team"]
        self.assertEqual(
            ask.call_args_list[1].args[0]["members"]["dev"]["lifetime"]["state"],
            "sleep",
        )
        self.assertEqual(info["member_lifetimes"]["review"]["state"], "end")
        self.assertEqual(info["member_lifetimes"]["dev"]["seconds"], 200)
        self.assertEqual(len(self.prompts[1]["inbox"]), 2)
        with self.assertRaises(ValueError):
            flow.tell(path, dict(to="review", text="不可继续", id="later"))

    def test_expired_worker_gives_control_back_without_reset(self):
        path = self.start(delegated())
        first = dict(order("review", "dev"), controls=[change("dev", "limit", 1)])
        again = dict(
            order("dev", text="依据新证据延长并核实"),
            controls=[change("dev", "limit", 100)],
        )
        self.turns = dict(review=[finish("复核")], dev=[finish("确认")])
        row = flow.load(path)[1]["dev"]
        row.update(elapsed=0.9)
        flow.save(path / "dev.json", row)

        def simulate(*args):
            row = flow.load(path)[1]["dev"]
            row["elapsed"] = 1.01
            flow.save(path / "dev.json", row)
            return first

        responses = iter([again, final()])
        with patch.object(
            astra,
            "lead",
            side_effect=lambda *args: (
                simulate() if ask.call_count == 1 else next(responses)
            ),
        ) as ask:
            self.assertTrue(flow.run(path))
        self.assertEqual(
            ask.call_args_list[1].args[0]["members"]["dev"]["lifetime"]["state"],
            "expired",
        )
        self.assertGreaterEqual(flow.load(path)[1]["dev"]["elapsed"], 1.01)
        self.assertEqual(len(self.prompts), 2)

    def test_no_self_extension_or_escalation(self):
        data = delegated()
        data["team"].update(seconds=100, lead_seconds=101)
        with self.assertRaises(ValueError):
            flow.parse(data)
        rows = {"dev": dict(status="pending", elapsed=2)}
        for control in (
            change("unknown", "limit", 4),
            change("dev", "limit", 101),
            change("dev", "limit", True),
            change("dev", "sleep"),
            change("dev", "limit", 2),
            change("dev", "end"),
        ):
            with self.assertRaises(ValueError):
                lead.validate(
                    dict(order("dev"), controls=[control]),
                    rows,
                    [],
                    budget={"dev": 100},
                )
        with self.assertRaises(ValueError):
            lead.validate(
                dict(order("dev"), lead_seconds=200), rows, [], budget={"dev": 100}
            )

    def test_main_controls_and_inflight_lead(self):
        cfg = delegated()
        cfg["team"].update(seconds=100, lead_seconds=10)
        p = self.start(cfg)

        def manage(action, **kw):
            return lifetime.manage(flow, p, dict(action=action, reason="验收", **kw))

        def pause(*args):
            manage("sleep")
            return order("dev", "review")

        with patch.object(astra, "lead", side_effect=pause):
            self.assertFalse(flow.run(p))
        self.assertEqual(flow.team.owner_mail(p), [])
        self.assertFalse(flow.run(p, resume=True))
        with self.assertRaises(RuntimeError):
            board.control(p.name, "resume", {})
        with self.assertRaises(ValueError):
            manage("wake", seconds=101)
        flow.save(p / ".team-time.json", dict(run=p.name, elapsed=12))
        with self.assertRaises(ValueError):
            manage("wake")
        self.assertEqual(manage("wake", seconds=30)["remaining"], 18)
        self.turns = dict(dev=[finish("完成")], review=[finish("完成")])
        with patch.object(astra, "lead", return_value=final()) as only:
            self.assertTrue(flow.run(p, resume=True))
            self.assertEqual(only.call_count, 1)
        manage("end")
        with self.assertRaises(ValueError):
            manage("wake")
        self.assertFalse(flow.run(p, resume=True))
        self.assertIsNone(flow.summary(p)["closure"])
        self.assertTrue(flow.complete(p, "核实")["terminal"])

    def test_lead_cap_survives_resume(self):
        data = delegated()
        data["team"].update(seconds=120, lead_seconds=10)
        p = self.start(data)
        clock = [0]

        def expired(*args):
            clock[0] = 11
            return order("dev", "review")

        with (
            patch.object(flow.team, "monotonic", side_effect=lambda: clock[0]),
            patch.object(astra, "lead", side_effect=expired) as ask,
        ):
            self.assertFalse(flow.run(p))
            self.assertFalse(flow.run(p, resume=True))
            self.assertEqual(ask.call_count, 1)
        self.assertEqual(flow.team.owner_mail(p), [])
        self.assertEqual(
            board.detail(p.name)["team"]["lead_lifetime"]["state"], "expired"
        )

    def test_team_resumed_transport_only_sends_delta(self):
        p = self.start()
        self.turns = dict(review=[test_team.wait("已验证"), finish("确认")])
        transport = flow.swarm.conversation
        from contextlib import contextmanager

        @contextmanager
        def connected(*args):
            with transport(*args) as ask:
                ask.session = type(
                    "Recovered", (), dict(incremental=bool(self.prompts))
                )()
                ask.prepare = lambda: None
                yield ask

        with patch.object(flow.swarm, "conversation", side_effect=connected):
            self.assertTrue(flow.run(p))
            self.assertTrue(flow.tell(p, dict(id="later", to="review", text="新资料")))
        self.assertIn("goal", self.prompts[0])
        self.assertNotIn("goal", self.prompts[1])
        self.assertEqual(self.prompts[1]["inbox"][0]["text"], "新资料")

    def test_persistent_driver_identity_and_cache(self):
        path = self.start()
        cwd = path / ".team" / "review"
        t = sessions.Thread(cwd, "tal", "test", "max")
        meta = dict(id="thread", ephemeral=False, modelProvider="tal", cwd=str(cwd))
        route = dict(
            thread=meta,
            modelProvider="tal",
            model="test",
            reasoningEffort="max",
            approvalPolicy="never",
            sandbox={"type": "readOnly"},
            cwd=str(cwd),
        )
        t.bind(route)
        t.begin()
        for tid, cached in (("thread", 20), ("thread", 70), ("other", 99)):
            t.observe(
                dict(
                    method="thread/tokenUsage/updated",
                    params=dict(
                        threadId=tid, turnId="A", tokenUsage=sample(100, cached, 6)
                    ),
                )
            )
        t.finish("A", success=True)
        again = sessions.Thread(cwd, "tal", "test", "max")
        self.assertTrue(again.incremental)
        self.assertEqual(again.request({})[0], "thread/resume")
        for wrong in (
            dict(id="other"),
            dict(ephemeral=True),
            dict(cwd=str(path)),
            dict(modelProvider="openai"),
            dict(status={"type": "active"}),
        ):
            with self.assertRaises(RuntimeError):
                again.verify(dict(meta, **wrong))
        with self.assertRaises(ValueError):
            sessions.Thread(cwd, "tal", "other", "max")
        again.bind(route)
        again.begin()
        again.finish("B", success=False)
        self.assertFalse(again.incremental)
        record = board.detail(path.name)["sessions"]["review"]
        self.assertEqual(
            (record["turns"], record["metered"], record["usage"]["cachedInputTokens"]),
            (2, 1, 70),
        )
        self.assertNotIn("thread_id", record)
        self.assertNotIn("cursor", record)

    def test_sdk_lead_only_sees_delta_on_resume(self):
        t = sessions.Thread(self.start() / ".owner", "openai", astra.MODEL, "medium")
        t.tid = "thread"
        client = astra.Session(None)
        client.session = t
        client.call = AsyncMock(return_value=dict(turn=dict(id="next")))
        _, cursor = t.evidence(packet())
        t.begin()
        t.finish("first", success=True, cursor=cursor)
        client.events = [
            dict(method="item/completed", params=dict(threadId=t.tid, turnId="next",
                item=dict(type="agentMessage", text='{"action":"wait"}'))),
            dict(method="turn/completed", params=dict(threadId=t.tid,
                turn=dict(id="next",status="completed"))),
        ]
        result = asyncio.run(client.ask(t.tid, packet(exchanges=[dict(id="new",text="补证")]), sdk=True))
        self.assertEqual(result, {"action":"wait"})
        body = json.loads(client.call.call_args.kwargs["input"][0]["text"])
        self.assertEqual(body["mode"], "delta")
        self.assertNotIn("goal", body)
        self.assertEqual(body["exchanges"][0]["text"], "补证")
        self.assertEqual(t.data["turns"], 2)

    def test_evidence_delta_and_compaction(self):
        path = self.start()
        t = sessions.Thread(path / ".owner", "openai", astra.MODEL, "high")
        t.tid = "thread"
        msgs = [dict(id=str(i), text="证据") for i in range(18)]
        p = packet(exchanges=msgs)
        snap, cursor = t.evidence(p)
        self.assertEqual(snap["mode"], "snapshot")
        t.begin()
        t.finish("a", success=True, cursor=cursor)
        p.update(
            previous=[dict(action="superseded")],
            exchanges=[dict(id="new", text="新增"), *msgs],
        )
        p["members"]["x"].pop("incident")
        delta, _ = t.evidence(p)
        self.assertEqual(delta["members"], {"x": {"incident": None}})
        self.assertEqual([m["id"] for m in delta["exchanges"]], ["new"])
        self.assertEqual(delta["previous_action"], "superseded")
        self.assertNotIn("goal", delta)
        client = astra.Session(None)
        client.session = t
        t.data.update(context=800, window=1000)
        client.call = AsyncMock(side_effect=[{}, dict(turn=dict(id="decision"))])
        client.events = [
            dict(
                method="turn/completed",
                params=dict(
                    threadId=t.tid, turn=dict(id="compact", status="completed")
                ),
            ),
            dict(
                method="item/completed",
                params=dict(
                    threadId=t.tid,
                    turnId="decision",
                    item=dict(type="agentMessage", text="{}"),
                ),
            ),
            dict(
                method="turn/completed",
                params=dict(
                    threadId=t.tid, turn=dict(id="decision", status="completed")
                ),
            ),
        ]
        asyncio.run(client.ask(t.tid, p))
        self.assertEqual(client.call.call_args_list[0].args[0], "thread/compact/start")
        body = json.loads(client.call.call_args_list[1].kwargs["input"][0]["text"])
        self.assertEqual(body["goal"], p["goal"])
        self.assertEqual(body["members"]["x"]["result"], "旧结论")
        self.assertEqual(t.data["compactions"], 1)

    def test_tal_prepare_compaction_and_fail_closed_resume(self):
        path = self.start()
        cwd = path / ".team" / "review"
        job = dict(model="flash", _session=cwd)
        meta = dict(id="thread", ephemeral=False, modelProvider="tal", cwd=str(cwd))
        route = dict(
            thread=meta,
            modelProvider="tal",
            model=flow.swarm.MODELS["flash"],
            reasoningEffort="max",
            approvalPolicy="never",
            sandbox={"type": "readOnly"},
            cwd=str(cwd),
        )
        t = sessions.Thread(cwd, "tal", route["model"], "max")
        t.bind(route)
        t.data.update(valid=True, context=750, window=1000)
        t.save()
        # Use the unpatched driver for the transport protocol check.
        from importlib.util import spec_from_file_location, module_from_spec

        spec = spec_from_file_location("driver", flow.swarm.__file__)
        driver = module_from_spec(spec)
        spec.loader.exec_module(driver)
        with patch.object(driver, "Client") as cls:
            c = cls.return_value.__enter__.return_value
            c.call.side_effect = [
                dict(codexHome=str(driver.HOME)),
                dict(thread=meta),
                route,
                {},
            ]
            c.events = [
                dict(
                    method="turn/completed",
                    params=dict(
                        threadId="thread", turn=dict(id="c", status="completed")
                    ),
                )
            ]
            with driver.conversation(job, cwd, 30) as ask:
                ask.prepare()
                self.assertFalse(ask.session.incremental)
                self.assertEqual(ask.session.data["compactions"], 1)
            self.assertEqual(
                [a.args[0] for a in c.call.call_args_list],
                ["initialize", "thread/read", "thread/resume", "thread/compact/start"],
            )
        with patch.object(driver, "Client") as cls:
            c = cls.return_value.__enter__.return_value
            c.call.side_effect = [
                dict(codexHome=str(driver.HOME)),
                dict(thread=dict(meta, cwd=str(path))),
            ]
            with self.assertRaises(RuntimeError):
                driver.execute(job, cwd, 30)
            self.assertEqual(c.call.call_count, 2)

def test_multiple_usage_events_in_one_turn(tmp_path):
    worker = sessions.Thread(tmp_path, "tal", "test", "max")
    worker.tid = "test"
    worker.begin()
    # Previous turns used 400 input, 350 cached and 10 output. The last
    # cumulative notification is a duplicate, not a third model call.
    for total, last in (
        ((500, 420, 16), (100, 70, 6)),
        ((630, 530, 20), (130, 110, 4)),
        ((630, 530, 20), (130, 110, 4)),
    ):
        worker.observe(dict(
            method="thread/tokenUsage/updated",
            params=dict(threadId="test", turnId="t",
                        tokenUsage=dict(sample(*last), total=sample(*total)["last"])),
        ))
    assert worker.finish("t", success=True) == sample(230, 180, 10)["last"]
    assert worker.data["context"] == 134
    assert worker.data["metered"] == 1
