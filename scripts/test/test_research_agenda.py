"""Isolated local replies, actual decision journal, fan-out, mail and board projection."""

import unittest
from unittest.mock import patch
import agenda
from test_portfolio import plans, step, lead_chat, test_team
from test_lead import order, finish, flow, astra
import study


def proposal(phase, **kw):
    topic = dict(
        hypothesis="小样本可外推",
        support="已有两组",
        alternative="选择偏差",
        metric_review="无法排除分配差异",
        unknowns="缺配对",
        next_test="先验证覆盖",
        response="",
    )
    return dict(step(phase), topic=topic, discussion="", **kw)


def reply(phase, kind, text):
    x = proposal(phase, action="message")
    x.update(message=text, discussion=kind)
    return x


class Agenda(unittest.TestCase):
    setUp = test_team.TeamTests.setUp
    start = test_team.TeamTests.start

    def test_between_leads_and_member_after_reload(self):
        a, b = [self.start(plans(), start_paused=True) for _ in range(2)]

        def plain(d):
            d.pop("host_job")
            d.pop("python")
            return d

        assign = proposal("explore")
        assign.update(order("dev"))
        self.turns = {
            "dev": [
                dict(tool="discuss", kind="challenge", text="抽样框未覆盖缺失组"),
                finish("仅能诊断"),
            ]
        }
        challenge = reply("verify", "challenge", "固定抽样框后差异还存在吗？")
        wait = proposal("paused", wait_for="@peer")
        with (
            patch.object(lead_chat.Round, "wake"),
            patch.object(
                astra, "lead", side_effect=list(map(plain, [assign, challenge, wait]))
            ) as ask,
        ):
            flow.run(a, resume=True)
        self.assertEqual(
            ask.call_args_list[1].args[0]["study_state"]["agenda"]["discussion"][0][
                "member"
            ],
            "dev",
        )
        self.assertIn("topic", self.prompts[0])
        self.assertEqual(flow.owner.history(a)[-1]["action"], "wait")
        proof = reply("verify", "evidence", "分层后差异消失，建议换对照")
        proof["topic"].update(next_test="构造分层反例", response="采纳固定抽样框")
        with (
            patch.object(lead_chat.Round, "wake"),
            patch.object(
                astra,
                "lead",
                side_effect=[plain(proof), plain(proposal("paused", wait_for="@peer"))],
            ) as ask,
        ):
            flow.run(b, resume=True)
        first = ask.call_args_list[0].args[0]
        self.assertEqual(first["lead_messages"][-1]["discussion"], "challenge")
        self.assertIn(a.name, first["study_state"]["peer_topics"])
        changed = proposal("verify", wait_for="@peer")
        changed["topic"].update(
            next_test="改为验证抽样覆盖", response="接受反例，停止外推"
        )
        with patch.object(astra, "lead", return_value=plain(changed)) as ask:
            flow.run(a, resume=True)
        self.assertEqual(
            ask.call_args.args[0]["lead_messages"][-1]["discussion"], "evidence"
        )
        view = test_team.board.detail(a.name, scene=True)
        public = view["team"]["agenda"]
        self.assertEqual(public["current"]["response"], "接受反例，停止外推")
        self.assertEqual(public["discussion"][0]["kind"], "challenge")
        self.assertEqual(
            public["history"][-1]["changes"]["next_test"], "改为验证抽样覆盖"
        )
        self.assertEqual(view["team"]["research_status"]["scheduler"]["kind"], "peer")
        self.assertFalse(view["team"]["research_status"]["notification"])
        self.assertEqual(agenda.peers(None), {})

    def test_low_counts_are_diagnostics_only(self):
        data = plans()
        spec = data["team"]["study"]
        spec.update(
            goal_mode={
                "quality": {
                    "description": "独立实体",
                    "kind": "measured",
                    "metrics": ["entities", "score"],
                }
            },
            effective_units=dict(
                goal="quality", metric="entities", minimum=10000, unit="独立实体"
            ),
        )
        cfg = flow.parse(data)["team"]["study"]

        def event(count, score):
            raw = proposal("verify", notice="breakthrough")
            raw.update(
                goal_review=dict(
                    quality=dict(state="verified", receipts=["key"], evidence="有回执")
                )
            )
            proof = dict(
                kind="measured",
                metrics=dict(entities=count, score=score),
                version="one",
            )
            _, d = study.extract(raw, cfg, [], {"key": proof})
            return dict(
                d,
                action="handoff",
                core_metrics=study.core_metrics(d["goal_review"], cfg["goal_mode"]),
            )

        a, b = event(2, 0.5), event(4, 0.9)
        self.assertEqual(a["notice"], "")
        self.assertEqual(study.outcome(a), study.outcome(b))
        self.assertNotIn("metrics", agenda.brief({}, [b]))
        self.assertFalse(event(9999, 1)["support"]["sufficient"])
        rule = spec["effective_units"]
        for counts in ([5000, 5000], [10000, 2], [True], [-1], [None], []):
            checks = {
                "quality": dict(
                    state="verified",
                    proofs={
                        i: dict(kind="measured", metrics=dict(entities=n))
                        for i, n in enumerate(counts)
                    },
                )
            }
            self.assertFalse(agenda.support(rule, checks)["sufficient"])
        self.assertTrue(event(10000, 0.1)["support"]["sufficient"])
        self.assertEqual(event(10000, 0.1)["notice"], "breakthrough")
        self.assertFalse(event(10000.1, 0.1)["support"]["sufficient"])
        spec["goal_mode"]["quality"]["kind"] = "replay"
        with self.assertRaises(ValueError):
            flow.parse(data)
        spec["goal_mode"]["quality"]["kind"] = "measured"
        spec["effective_units"]["metric"] = "missing"
        with self.assertRaises(ValueError):
            flow.parse(data)

    def test_insufficient_comparison_redirects_to_investigation(self):
        data = plans()
        data["team"]["study"].update(
            goal_mode={
                "objective": dict(
                    kind="measured", description="独立样本", metrics=["n", "rate"]
                )
            },
            effective_units=dict(
                goal="objective", metric="n", minimum=10000, unit="可比独立样本"
            ),
        )
        a, b = [self.start(data, start_paused=True) for _ in range(2)]
        proof = dict(kind="measured", metrics=dict(n=2, rate=0.99), version="s")

        def proposed(phase, intent):
            d = proposal(
                phase,
                intent=intent,
                goal_review=dict(
                    objective=dict(
                        state="verified", receipts=["lab:dev:1"], evidence="小样本"
                    )
                ),
            )
            d.pop("python")
            d.pop("host_job")
            return d

        compare = proposed("scale", "compare")
        compare.update(order("review"))
        investigate = proposed("verify", "coverage")
        investigate.update(order("dev", text="查明可比样本缺口，核对筛选原因"))
        self.turns = {"dev": [finish("样本不足，缺对照")]}
        done = proposed("done", "review")
        with (
            patch("goal_evidence.catalog", return_value={"lab:dev:1": proof}),
            patch.object(
                astra, "lead", side_effect=[compare, investigate, done]
            ) as ask,
        ):
            flow.run(a, resume=True)
        log = flow.owner.history(a)
        self.assertEqual([d["action"] for d in log], ["wait", "dispatch", "handoff"])
        self.assertTrue(log[0]["replan"])
        self.assertIn(
            "有效单位",
            ask.call_args_list[1].args[0]["study_state"]["validation_feedback"],
        )
        self.assertEqual([x["member"] for x in self.prompts], ["dev"])
        self.assertFalse(log[-1]["support"]["sufficient"])
        self.assertEqual(log[-1]["support"]["count"], 2)
        self.assertNotIn("metrics", agenda.brief(flow.summary(a), log))

    def test_peer_discussion_record(self):
        p = plans()
        p["team"]["study"]["agenda"] = True
        r = dict(events=[], calls=1)
        event = dict(round=1, ended=123)
        action = dict(
            tool="discuss", to="review", kind="challenge", text="请排除分组偏差"
        )
        flow.team.action(p, {"id": "dev"}, r, action, None, event)
        r["events"].append(event)
        inbox = flow.team.inboxes(dict(dev=r, review=dict(events=[])), [])
        self.assertEqual(inbox["review"][0]["text"], action["text"])
        self.assertEqual(agenda.notes({"dev": r})[0]["to"], "review")
        self.assertTrue(
            flow.team.action(p, {"id": "dev"}, r, action, None, {})["duplicate"]
        )
        with self.assertRaises(ValueError):
            flow.team.action(p, {"id": "dev"}, r, dict(action, to="other"), None, {})
