import sys
from contextlib import nullcontext
import threading
import tempfile
import io
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import swarm


def jobs(ds=0, sol=0, terra=0):
    return [
        dict(model=m, task=f"check {i}")
        for m, n in [("flash", ds), ("sol", sol), ("terra", terra)]
        for i in range(n)
    ]


class Limits(unittest.TestCase):
    def test_default_flash(self):
        self.assertEqual(swarm.validate([{"task": "read"}], "")[0]["model"], "flash")
        self.assertEqual(len(swarm.validate(jobs(20), "")), 20)

    def test_hard_only(self):
        for model in ("sol", "terra"):
            with self.assertRaises(ValueError):
                swarm.validate([dict(model=model, task="read")], "   ")

    def test_both_pools(self):
        self.assertEqual(len(swarm.validate(jobs(20, 10, 10), "hard test")), 40)
        for batch in [
            jobs(21),
            jobs(sol=11),
            jobs(terra=11),
            [],
            [{"model": "openai", "task": "x"}],
            [{"task": " "}],
            [{"task": "x", "provider": "openai"}],
        ]:
            with self.assertRaises(ValueError):
                swarm.validate(batch, "hard test")

    def test_slots(self):
        # Exercise real file locks without reserving any live model slots.
        slots = tempfile.TemporaryDirectory()
        self.addCleanup(slots.cleanup)
        state = patch.object(swarm, "STATE", Path(slots.name))
        state.start()
        self.addCleanup(state.stop)
        with swarm.reserve(jobs(sol=10)):
            with self.assertRaises(RuntimeError):
                with swarm.reserve(jobs(sol=1)):
                    self.fail("overallocated")
            with swarm.reserve(jobs(terra=10, ds=20)):
                with self.assertRaisesRegex(RuntimeError, "terra busy"):
                    with swarm.reserve(jobs(terra=1)):
                        self.fail("overallocated")
        with swarm.reserve(jobs(sol=10, terra=10)):
            pass

    def test_mixed_40_in_flight(self):
        gate = threading.Barrier(40, timeout=8)

        def fake_execute(job, cwd, timeout):
            gate.wait()
            return dict(
                provider="tal", model=swarm.MODELS[job["model"]], answer="offline"
            )

        with (
            patch.object(swarm, "execute", side_effect=fake_execute),
            patch.object(Path, "write_text"),
            patch.object(Path, "mkdir"),
            patch.object(swarm, "reserve", return_value=nullcontext()),
            patch("sys.stdout", new=io.StringIO()),
        ):
            self.assertTrue(
                swarm.run(
                    swarm.validate(jobs(20, 10, 10), "offline test"), swarm.ROOT, 10
                )
            )

    def test_failed_turn_never_accepted(self):
        client = swarm.Client(10)
        client.events = [
            {
                "method": "item/completed",
                "params": {
                    "threadId": "A",
                    "item": {"type": "agentMessage", "text": "partial"},
                },
            },
            {
                "method": "turn/completed",
                "params": {
                    "threadId": "A",
                    "turn": {
                        "id": "one",
                        "status": "failed",
                        "error": {"codexErrorInfo": "serverError"},
                    },
                },
            },
        ]
        with self.assertRaisesRegex(RuntimeError, "failed"):
            client.answer("A", "one")

    def test_no_turn_if_misrouted(self):
        for provider, model in [("openai", "gpt-6.2-sol"), ("tal", "gpt-6.1-terra")]:
            with patch.object(swarm, "Client") as cls:
                client = cls.return_value.__enter__.return_value
                client.call.side_effect = [
                    {"codexHome": str(swarm.HOME)},
                    dict(
                        modelProvider=provider,
                        model=model,
                        thread={"id": "test"},
                        sandbox={"type": "readOnly"},
                        approvalPolicy="never",
                        cwd=str(swarm.ROOT),
                    ),
                ]
                with self.assertRaisesRegex(RuntimeError, "route"):
                    swarm.execute(jobs(sol=1)[0], swarm.ROOT, 60)
                self.assertEqual(
                    [c.args[0] for c in client.call.call_args_list],
                    ["initialize", "thread/start"],
                )
                args = client.call.call_args_list[1].kwargs
                self.assertEqual(
                    (args["modelProvider"], args["model"], args["sandbox"]),
                    ("tal", "gpt-6.2-sol", "read-only"),
                )

    def test_max_for_every_tal_model(self):
        for alias, model in swarm.MODELS.items():
            with self.subTest(alias=alias), patch.object(swarm, "Client") as cls:
                client = cls.return_value.__enter__.return_value
                client.call.side_effect = [
                    {"codexHome": str(swarm.HOME)},
                    dict(
                        modelProvider="tal",
                        model=model,
                        reasoningEffort="max",
                        thread={"id": "t", "ephemeral": True},
                        sandbox={"type": "readOnly"},
                        approvalPolicy="never",
                        cwd=str(swarm.ROOT),
                    ),
                    {"turn": {"id": "a"}},
                ]
                client.answer.return_value = "tested"
                result = swarm.execute(dict(model=alias, task="test"), swarm.ROOT, 60)
                calls = client.call.call_args_list
                self.assertEqual(
                    calls[1].kwargs["config"]["model_reasoning_effort"], "max"
                )
                self.assertEqual(calls[2].kwargs["effort"], "max")
                self.assertEqual(result["reasoning_effort"], "max")

    def test_no_turn_on_effort_downgrade(self):
        with patch.object(swarm, "Client") as cls:
            client = cls.return_value.__enter__.return_value
            client.call.side_effect = [
                {"codexHome": str(swarm.HOME)},
                dict(
                    modelProvider="tal",
                    model=swarm.MODELS["flash"],
                    reasoningEffort="medium",
                    thread={"id": "t", "ephemeral": True},
                    sandbox={"type": "readOnly"},
                    approvalPolicy="never",
                    cwd=str(swarm.ROOT),
                ),
            ]
            with self.assertRaisesRegex(RuntimeError, "effort"):
                swarm.execute(jobs(ds=1)[0], swarm.ROOT, 60)
            self.assertEqual(client.call.call_count, 2)

    def test_wrong_home(self):
        with patch.object(swarm, "Client") as cls:
            client = cls.return_value.__enter__.return_value
            client.call.return_value = {
                "codexHome": str(swarm.HOME / "dual-source/openai")
            }
            with self.assertRaisesRegex(RuntimeError, "home"):
                swarm.execute(jobs(sol=1)[0], swarm.ROOT, 60)
            self.assertEqual(client.call.call_count, 1)


class Conversation(unittest.TestCase):
    def test_same_thread_max_and_no_native_tools(self):
        with patch.object(swarm, "Client") as cls:
            client = cls.return_value.__enter__.return_value
            client.call.side_effect = [
                {"codexHome": str(swarm.HOME)},
                dict(
                    modelProvider="tal",
                    model=swarm.MODELS["flash"],
                    reasoningEffort="max",
                    thread={"id": "t", "ephemeral": True},
                    sandbox={"type": "readOnly"},
                    approvalPolicy="never",
                    cwd=str(swarm.ROOT),
                ),
                {"turn": {"id": "1"}},
                {"turn": {"id": "2"}},
            ]
            client.answer.side_effect = ["first", "second"]
            client.usage = {("t", "1"): 14, ("t", "2"): 18}
            with swarm.conversation(
                jobs(ds=1)[0], swarm.ROOT, 100, "only approved operations", 10
            ) as ask:
                first = ask("list")
                second = ask("follow up")
            self.assertEqual([first["tokens"], second["tokens"]], [14, 18])
            calls = client.call.call_args_list
            self.assertFalse(calls[1].kwargs["config"]["features.shell_tool"])
            self.assertFalse(calls[1].kwargs["config"]["features.code_mode"])
            self.assertFalse(calls[1].kwargs["config"]["features.code_mode_host"])
            self.assertEqual(calls[1].kwargs["config"]["project_doc_max_bytes"], 0)
            for call in calls[2:]:
                self.assertEqual(
                    (call.kwargs["threadId"], call.kwargs["effort"]), ("t", "max")
                )


if __name__ == "__main__":
    unittest.main()
