"""Exercise the real SDK runner and SQLite history without model charges."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sdk_worker as sdk
import swarm


class SDKTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.base = root / "dual-source"
        self.run = self.base / "tal-swarm-runs" / "example"
        self.run.mkdir(parents=True)
        (self.run / ".agents-sdk").touch()
        (root / "config.toml").write_text(
            '[model_providers.tal]\nbase_url="'
            + sdk.URL
            + '"\nauth={command="echo",args=["test"]}\n'
        )
        self.sent = []
        self.model = "gpt-6-2-sol"
        for p in (
            patch.object(sdk, "BASE", self.base),
            patch.object(sdk, "Direct", lambda: sdk.httpx2.MockTransport(self.respond)),
        ):
            p.start()
            self.addCleanup(p.stop)

    def respond(self, req):
        self.sent.append(json.loads(req.content))
        return sdk.httpx2.Response(
            200,
            json=dict(
                id="resp_1",
                object="response",
                status="completed",
                model=self.model,
                created_at=1,
                output=[
                    *getattr(self, "opaque", []),
                    dict(
                        type="message",
                        role="assistant",
                        id="msg_1",
                        status="completed",
                        content=[dict(type="output_text", text="{}", annotations=[])],
                    ),
                ],
                usage=dict(
                    input_tokens=100,
                    input_tokens_details=dict(
                        cached_tokens=80 if len(self.sent) > 1 else 0
                    ),
                    output_tokens=10,
                    output_tokens_details=dict(reasoning_tokens=0),
                    total_tokens=110,
                ),
            ),
        )

    def chat(self, name="a", rules="rules"):
        return swarm.conversation(
            dict(model="sol", _session=self.run / ".team" / name), self.run, 20, rules
        )

    def test_source_binding(self):
        marker = self.run / ".sdk-sources.json"
        self.assertIsNone(swarm.sdk_transport(self.run, "openai", "gpt-6-luna"))
        self.assertEqual(
            swarm.sdk_transport(self.run, "tal", swarm.MODELS["sol"]), "responses"
        )
        binding = dict(
            runtime="sdk",
            openai="gpt-6-luna",
            tal="plan",
            transports={swarm.MODELS["flash"]: "codex"},
        )
        marker.write_text(json.dumps(binding))
        self.assertEqual(swarm.sdk_transport(self.run, "openai", "gpt-6-luna"), "codex")
        self.assertEqual(
            swarm.sdk_transport(self.run, "tal", swarm.MODELS["flash"]), "codex"
        )
        with self.assertRaises(ValueError):
            swarm.sdk_transport(self.run, "openai", swarm.MODELS["flash"])
        with self.assertRaises(ValueError):
            swarm.sdk_transport(self.run, "tal", "gpt-6-luna")
        marker.write_text(json.dumps(dict(binding, runtime="codex")))
        self.assertIsNone(swarm.sdk_transport(self.run, "openai", "gpt-6-luna"))

    def test_measurement(self):
        data = dict(
            turns=2,
            metered=2,
            usage=dict(inputTokens=100000, cachedInputTokens=89999),
            first_usage=dict(inputTokens=300, cachedInputTokens=12),
        )
        audit = sdk.swarm_sessions.cache_audit(data)
        self.assertFalse(audit["target_met"])
        self.assertEqual(audit["warm_cached"], 89987)
        data["usage"]["cachedInputTokens"] += 1
        self.assertTrue(sdk.swarm_sessions.cache_audit(data)["target_met"])
        data["metered"] = 1
        self.assertIsNone(sdk.swarm_sessions.cache_audit(data)["target_met"])

    def test_schema_and_rule_update(self):
        with self.chat() as ask:
            ask(
                "decision",
                output_schema={
                    "type": "object",
                    "properties": {},
                    "additionalProperties": False,
                    "required": [],
                },
            )
        self.assertEqual(self.sent[0]["text"]["format"]["type"], "json_schema")
        with self.chat(rules="changed") as ask:
            ask("second")
        self.assertEqual(
            self.sent[1]["input"][-2], {"role": "developer", "content": "changed"}
        )

    def test_json_actions(self):
        with self.chat(rules="每轮只输出一个 JSON 对象") as ask:
            ask("act")
        self.assertEqual(self.sent[0]["text"]["format"]["type"], "json_object")

    def test_legacy_full_history(self):
        self.opaque = [
            dict(type="reasoning", id="rs_1", summary=[], encrypted_content="opaque")
        ]
        with self.chat() as ask:
            ask("first")
        with self.chat() as ask:
            ask("second")
        self.assertEqual(self.sent[-1]["input"][2]["type"], "reasoning")

    def test_dialogue_resume(self):
        self.opaque = [
            dict(type="reasoning", id="rs_1", summary=[], encrypted_content="opaque")
        ]
        marker = self.run / ".sdk-sources.json"
        marker.write_text(json.dumps({"responses_context": "dialogue"}))
        with self.chat() as ask:
            ask("first")
            self.assertEqual(ask.session.data["history_items"], 4)
        marker.write_text(json.dumps({"responses_context": "full"}))
        with self.chat() as ask:
            ask("second")
            self.assertEqual(ask.session.data["history_items"], 7)
        self.assertEqual(
            [x["role"] for x in self.sent[-1]["input"]],
            ["developer", "user", "assistant", "user"],
        )
        history = self.opaque + [dict(type="function_call"), dict(role="assistant")]
        self.assertEqual(sdk.dialogue_input(history, []), history)
        self.assertEqual(sdk.dialogue_input(self.opaque, []), self.opaque)

    def test_resume(self):
        with self.chat() as ask:
            tid = ask("first")["thread"]
        with self.chat() as ask:
            self.assertEqual(ask("second")["thread"], tid)
            self.assertEqual(ask.session.data["first_usage"]["cachedInputTokens"], 0)
            self.assertEqual(ask.session.data["usage"]["cachedInputTokens"], 80)
        with self.chat("b") as ask:
            ask("other")
        a, b, c = self.sent
        self.assertEqual(a["input"], b["input"][:2])
        self.assertEqual(
            [v["role"] for v in b["input"]], ["developer", "user", "assistant", "user"]
        )
        self.assertEqual(a["prompt_cache_key"], b["prompt_cache_key"])
        self.assertNotEqual(c["prompt_cache_key"], a["prompt_cache_key"])
        self.assertEqual(len(c["input"]), 2)
        self.assertFalse(a["store"])

    def test_uncertain(self):
        self.model = "wrong"
        with self.assertRaises(RuntimeError), self.chat() as ask:
            ask("x")
        with self.assertRaises(RuntimeError), self.chat():
            self.fail()
        self.assertEqual(len(self.sent), 1)

    def test_segment(self):
        with self.chat() as ask:
            tid = ask("x")["thread"]
            ask.session.data["context"] = sdk.WINDOW
            ask.prepare()
            self.assertFalse(ask.session.incremental)
            self.assertEqual(ask("snapshot")["thread"], tid)
            self.assertEqual(len(self.sent[-1]["input"]), 2)
            self.assertEqual(len(list(ask.session.cwd.glob("*.sqlite"))), 2)

    def test_inconsistent_sdk_history_before_request(self):
        with self.chat() as ask:
            ask("first")
            ask.session.data["history_items"] += 1
            ask.session.save()
        with self.assertRaises(RuntimeError), self.chat() as ask:
            ask("never send")
        self.assertEqual(len(self.sent), 1)

    def test_missing_history(self):
        with self.chat() as ask:
            ask("x")
            db = next(ask.session.cwd.glob("*.sqlite"))
            db.rename(db.with_suffix(".offline"))
        with self.assertRaises(RuntimeError), self.chat() as ask:
            ask("x")
        self.assertEqual(len(self.sent), 1)


class SourceTests(unittest.IsolatedAsyncioTestCase):
    async def test_transport_per_source(self):
        from types import SimpleNamespace

        for source in ("tal", "openai"):
            calls = []
            s = SimpleNamespace(
                data=dict(
                    scope=dict(modelProvider=source),
                    turns=1,
                    metered=1,
                    last_usage=dict(
                        inputTokens=110,
                        cachedInputTokens=100,
                        outputTokens=10,
                        totalTokens=120,
                    ),
                )
            )

            async def execute(text):
                calls.append(text)
                return '{"action":"wait"}'

            reply = await sdk.codex_turn(
                s,
                "one delta",
                execute,
                dict(
                    type="object",
                    properties={"action": {"type": "string"}},
                    required=["action"],
                    additionalProperties=False,
                ),
            )
            self.assertEqual(calls, ["one delta"])
            self.assertEqual(json.loads(reply), {"action": "wait"})
            self.assertEqual(s.data["runtime"], "agents-sdk-codex-0.30")

    async def test_no_cross_channel_fallback(self):
        from types import SimpleNamespace

        s = SimpleNamespace(data=dict(scope=dict(modelProvider="openai")))

        async def fail(text):
            raise ConnectionError("lost upstream")

        with self.assertRaises(ConnectionError):
            await sdk.codex_turn(s, "question", fail)
        s.data["scope"]["modelProvider"] = "unsupported"
        with self.assertRaises(ValueError):
            await sdk.codex_turn(s, "question", fail)
