"""No network calls. Exercise real journals, scheduler and sharing permissions."""

from unittest import TestCase
from unittest.mock import patch

from test_research_agenda import proposal
from test_portfolio import plans, flow, lead_chat, astra, test_team
import inquiry
import study


def new():
    data = plans()
    del data["team"]["study"]["inquiry"]
    return data


def initial(note):
    return {"topic": dict(proposal("explore")["topic"], hypothesis=note)}


def turn(phase="done", kind="", text="", response="", **opts):
    d = proposal(phase)
    for k in ("host_job", "python"):
        d.pop(k)
    d.update(risk="none", value=dict(scope="other", upper=-1, basis=""))
    d.update(opts)
    d["topic"]["response"] = response
    if kind:
        d.update(action="message", discussion=kind, message=text)
    return d


class Inquiry(TestCase):
    setUp = test_team.TeamTests.setUp
    start = test_team.TeamTests.start

    def test_default_and_legacy(self):
        data = new()
        self.assertTrue(flow.parse(data)["team"]["study"]["inquiry"])
        self.assertNotIn(
            "inquiry", flow.parse(data, check_quota=False)["team"]["study"]
        )
        self.assertFalse(flow.parse(plans())["team"]["study"]["inquiry"])
        data["team"]["study"].update(inquiry=True, agenda=False)
        with self.assertRaises(ValueError):
            flow.parse(data)

    def test_real_journal(self):
        a, b = [self.start(new(), start_paused=True) for _ in range(2)]
        incoming = dict(
            to=a.name,
            kind="challenge",
            say="样本重叠吗？",
        )
        answer = dict(
            to=b.name + ":2",
            kind="response",
            say="复核后重叠",
        )
        with (
            patch.object(lead_chat.Round, "wake") as wake,
            patch.object(
                astra,
                "lead",
                side_effect=[
                    initial("初判甲"),
                    initial("初判乙"),
                    incoming,
                    turn("paused", wait_for="@peer"),
                    answer,
                    turn(response="改向"),
                    turn(response="接受反例"),
                ],
            ) as model,
        ):
            flow.run(a, resume=True)
            self.assertFalse(wake.called)
            self.assertTrue(flow.owner.history(a)[0]["independent"])
            self.assertFalse(flow.team.overview(a, *flow.load(a))["can_decide"])
            flow.run(b, resume=True)
            for p in model.call_args_list[:2]:
                self.assertNotIn("peer", p.args[0])
                self.assertNotIn("lead_messages", p.args[0])
                self.assertNotIn("peer_topics", p.args[0]["study_state"])
            self.assertNotIn("初判甲", str(model.call_args_list[1].args[0]))
            self.assertEqual(
                model.call_args_list[2].args[0]["study_state"]["peer_topics"][a.name][
                    "hypothesis"
                ],
                "初判甲",
            )
            wake.assert_called_with(a)
            flow.run(a, resume=True)
            self.assertEqual(
                model.call_args_list[4].args[0]["study_state"]["inquiry"]["pending"],
                {b.name + ":2": "样本重叠吗？"},
            )
            self.assertFalse(
                model.call_args_list[5].args[0]["study_state"]["inquiry"]["pending"]
            )
            flow.run(b, resume=True)
            for p in (a, b):
                self.assertEqual(flow.owner.history(p)[-1]["action"], "handoff")
                self.assertEqual(
                    sum(bool(i.get("independent")) for i in flow.owner.history(p)), 1
                )
                self.assertTrue(flow.complete(p, "离线验收")["terminal"])

    def test_opening_rejects_work(self):
        with self.assertRaises(ValueError):
            inquiry.initial(dict(initial("未共享"), action="dispatch"), study.text)

    def test_value_before_scale(self):
        raw = turn("scale")
        raw.update(action="wait", python="print('unreachable')")
        state = {"inquiry": {"pending": {}, "member_questions": []}}
        extra = dict(
            support={"minimum": 10000},
            risk="none",
            topic={},
            value=dict(scope="collect", upper=9800, basis="可补齐总数"),
        )
        self.assertIn("停止", inquiry.redirect(raw, extra, state, [], False))
        extra["value"]["upper"] = -1
        self.assertIn("最小探针", inquiry.redirect(raw, extra, state, [], False))
        extra["value"]["upper"] = 10000
        self.assertFalse(inquiry.redirect(raw, extra, state, [], False))
        extra["risk"] = "conflict"
        self.assertIn("质疑", inquiry.redirect(raw, extra, state, [], True))
        raw["branch"]["phase"] = "verify"
        extra["value"]["scope"] = "probe"
        self.assertFalse(inquiry.redirect(raw, extra, state, [], True))

    def test_single_team_stops_impossible_collection_before_dispatch(self):
        from test_lead import order

        data = new()
        conf = data["team"]
        del data["collaboration_id"], conf["lead_chat"], conf["study"]["share_results"]
        conf["study"].update(
            goal_mode={
                "total": dict(kind="measured", description="独立数", metrics=["n"])
            },
            effective_units=dict(goal="total", metric="n", unit="题", minimum=10000),
        )
        path = self.start(data, start_paused=True)
        check = dict(
            total=dict(state="verified", receipts=["lab:dev:1"], evidence="局部")
        )
        proof = {"lab:dev:1": dict(kind="measured", metrics=dict(n=2), version="s")}
        bad = turn(
            "scale",
            intent="coverage",
            goal_review=check,
            value=dict(scope="collect", upper=9900, basis="可比用户限制"),
        )
        bad.update(order("dev"))
        close = turn(
            "done", intent="review", goal_review={"total": dict(check["total"])}
        )
        for d in [bad, close]:
            d.pop("message")
            d.pop("publication")
        with (
            patch("goal_evidence.catalog", return_value=proof),
            patch.object(astra, "lead", side_effect=[bad, close]) as ask,
        ):
            flow.run(path, resume=True)
        log = flow.owner.history(path)
        self.assertEqual([d["action"] for d in log], ["wait", "handoff"])
        self.assertEqual(log[0]["rejected"]["value"]["upper"], 9900)
        self.assertIn(
            "停止", ask.call_args.args[0]["study_state"]["validation_feedback"]
        )
        self.assertFalse(flow.team.owner_mail(path))
        self.assertFalse(self.prompts)

    def test_wait_is_event_driven_and_respects_pause(self):
        a, b = [self.start(new(), start_paused=True) for _ in range(2)]
        with patch.object(
            astra,
            "lead",
            side_effect=[
                initial("甲"),
                initial("乙"),
                turn(),
            ],
        ) as ask:
            flow.run(a, resume=True)
            chat = lead_chat.for_run(flow, a, flow.load(a)[0])
            self.assertFalse(chat.pending_opening(flow.owner.history(a)))
            flow.set_paused(a, True)
            with patch("lead_chat.subprocess.Popen") as launch:
                flow.run(b, resume=True)
                launch.assert_not_called()
            self.assertTrue(flow.paused(a))
            self.assertTrue(chat.pending_opening(flow.owner.history(a)))
            self.assertEqual(len(flow.owner.history(a)), 1)
            self.assertEqual(ask.call_count, 3)

    def test_open_dispute_requires_disposition_and_no_forced_chat(self):
        raw = turn()
        state = {"inquiry": {"pending": {}, "member_questions": []}}
        self.assertFalse(inquiry.redirect(raw, raw, state, [], True))
        self.assertFalse(
            inquiry.redirect(raw, dict(raw, risk="assumption"), state, [], True)
        )
        state["inquiry"]["pending"]["a"] = "分母未去重"
        self.assertTrue(inquiry.redirect(raw, raw, state, [], True))
        raw["topic"]["response"] = "改用独立题数，停止扩量"
        self.assertTrue(inquiry.redirect(raw, raw, state, [], True))
        state["inquiry"]["pending"].clear()
        self.assertFalse(inquiry.redirect(raw, raw, state, [], True))
        self.assertTrue(
            inquiry.context([], [], "a", [dict(kind="challenge", at=1)])[
                "member_questions"
            ]
        )

    def test_shared_judgment_requires_permission(self):
        other = new()
        del other["team"]["study"]["share_results"]
        a, b = [self.start(d, start_paused=True) for d in [new(), other]]
        d = turn()
        del d["publication"]
        with (
            patch.object(lead_chat.Round, "wake"),
            patch.object(
                astra, "lead", side_effect=[initial("甲"), initial("乙"), d, turn()]
            ) as ask,
        ):
            flow.run(a, resume=True)
            flow.run(b, resume=True)
            flow.run(a, resume=True)
        for call in ask.call_args_list[2:]:
            self.assertFalse(call.args[0]["study_state"].get("peer_topics"))

    def test_simultaneous_messages_need_a_real_response(self):
        chat = [
            dict(
                id="b:1", sender="b", to="a", text="独立单位？", discussion="challenge"
            ),
            dict(id="a:1", sender="a", to="b", text="补充", discussion="evidence"),
        ]
        log = [dict(action="message", number=1, lead_seen="")]
        self.assertEqual(
            inquiry.context(log, chat, "a", [])["pending"], {"b:1": "独立单位？"}
        )
        chat.append(
            dict(id="a:2", sender="a", to="b", text="已去重", discussion="response")
        )
        log.append(dict(action="message", number=2, lead_seen="b:1"))
        self.assertFalse(inquiry.context(log, chat, "a", [])["pending"])

    def test_refusal_survives_rewording_even_after_reload(self):
        x = turn("scale", action="dispatch", assignments=[{"to": "dev"}])
        x.update(
            support={"minimum": 10000},
            value=dict(scope="collect", upper=9700, basis="上游容量"),
        )
        state = {"inquiry": {"pending": {}, "member_questions": []}}
        hint = inquiry.redirect(x, x, state, [], False)
        refused = inquiry.reject(hint, [], x, x["branch"])
        x["value"] = dict(x["value"], upper=14000)
        self.assertIn("已有不可达", inquiry.redirect(x, x, state, [refused], False))
        self.assertEqual(
            inquiry.context([refused], [], "a", [])["limits"][0]["upper"], 9700
        )
        self.assertFalse(
            inquiry.redirect(x, x, state, [dict(refused, action="superseded")], False)
        )
        x["branch"]["id"] = "new_scope"
        self.assertFalse(inquiry.redirect(x, x, state, [refused], False))
        self.assertFalse(
            list(
                inquiry.estimates([turn(value=dict(scope="other", upper=0, basis=""))])
            )
        )

    def test_wire_reuses_branch_and_restricts_actions_and_evidence(self):
        from test_portfolio import branch

        plan = flow.parse(new())
        packet = dict(
            peer={"id": "peer"},
            study=plan["team"]["study"],
            study_state=dict(
                addresses={"peer": "peer"},
                inquiry=dict(pending={}),
                branches={"measure": branch()},
            ),
        )
        reply = dict(
            operation=dict(action="handoff"),
            branch=dict(
                existing="measure", phase="done", repeat_reason="", dependencies=[]
            ),
        )
        with patch.object(astra, "invoke", return_value={"choice": reply}) as ask:
            result = astra.lead(packet, None, 1)
        self.assertEqual(result["branch"], branch("done"))
        self.assertEqual(result["message"], "")
        self.assertFalse(result["publication"]["receipt"])
        fields = ask.call_args.kwargs["schema"]["properties"]["choice"]["anyOf"][-1][
            "properties"
        ]
        self.assertNotIn("publication", fields)
        self.assertEqual(
            fields["branch"]["anyOf"][0]["properties"]["dependencies"]["maxItems"], 0
        )
        with patch.object(
            astra,
            "invoke",
            return_value=dict(
                reply, operation=dict(action="handoff", message="夹带收件人")
            ),
        ):
            with self.assertRaises(ValueError):
                astra.lead(packet, None, 1)
        packet["study_state"]["inquiry"]["pending"] = {"peer": "分母定义？"}
        packet["study_state"]["findings"] = {
            "ok": {"withdrawn": False},
            "old": {"withdrawn": True},
        }
        with patch.object(astra, "invoke", return_value={"choice": reply}) as ask:
            with self.assertRaises(ValueError):
                astra.lead(packet, None, 1)
        fields = ask.call_args.kwargs["schema"]["properties"]["choice"]["anyOf"][-1][
            "properties"
        ]
        self.assertEqual(
            fields["branch"]["anyOf"][1]["properties"]["dependencies"]["items"]["enum"],
            ["ok"],
        )
        self.assertFalse(
            any(
                "handoff" in v["properties"]["action"]["enum"]
                for v in fields["operation"]["anyOf"]
            )
        )

    def test_dialogue_routes_to_author_without_reports(self):
        packet = dict(
            peer={"id": "peer"},
            study=flow.parse(new())["team"]["study"],
            study_state=dict(
                addresses={"peer": "peer", "peer:7": "peer"},
                inquiry=dict(pending={}),
                branches={},
            ),
        )
        choice = dict(to="peer:7", kind="challenge", say="为什么重叠？")
        with patch.object(astra, "invoke", return_value={"choice": choice}):
            answer = astra.lead(packet, None, 1)
        result = inquiry.converse(answer, packet["study_state"], [], study.text)
        self.assertEqual(result["recipient"], "peer")
        self.assertEqual(result["reply_to"], "peer:7")
        self.assertNotIn("report", result)
        self.assertFalse(result["assignments"])
        for extra in [
            dict(to="outsider"),
            dict(python="print(1)"),
            dict(operation={"action": "dispatch"}),
        ]:
            with self.assertRaises(ValueError):
                inquiry.converse(
                    dict(answer, **extra), packet["study_state"], [], study.text
                )

    def test_main_to_sol_to_provider_direct_conversation(self):
        from test_lead import order, finish

        d = new()
        del (
            d["collaboration_id"],
            d["team"]["lead_chat"],
            d["team"]["study"]["share_results"],
        )
        d["team"].update(lead_model="sol")
        p = self.start(d, start_paused=True)
        event = dict(id="question", to="@lead", text="为什么同一分组有两个分母？")
        self.assertFalse(flow.tell(p, event))
        self.assertTrue(flow.paused(p))
        self.turns = {
            "dev": [
                finish("已给分母"),
                dict(tool="discuss", kind="response", text="存在重复用户"),
                finish("更正"),
            ]
        }
        assign = turn("explore", **order("dev"))
        close = turn("done", response="更新分母")
        for item in [assign, close]:
            del item["publication"], item["message"]
        with patch.object(
            astra,
            "lead",
            side_effect=[
                assign,
                dict(to="member:dev", kind="challenge", say="采用了哪些去重条件？"),
                dict(to="owner:question", kind="response", say="提供者查明分母重复。"),
                close,
            ],
        ) as model:
            flow.run(p, resume=True)
            self.assertTrue(flow.tell(p, event))
            self.assertEqual(model.call_count, 4)
        log = flow.owner.history(p)
        self.assertEqual(
            [x["action"] for x in log],
            ["dispatch", "continue", "owner_reply", "handoff"],
        )
        self.assertTrue(
            all(
                x["provider"] == "tal"
                and x["model"] == "gpt-6.2-sol"
                and x["effort"] == "max"
                for x in log
            )
        )
        self.assertTrue(
            all(c.kwargs["lead_model"] == "sol" for c in model.call_args_list)
        )
        self.assertEqual(
            model.call_args_list[2].args[0]["study_state"]["agenda"]["discussion"][0][
                "text"
            ],
            "存在重复用户",
        )
        self.assertNotIn(
            "owner:question", model.call_args.args[0]["study_state"]["addresses"]
        )
        self.assertEqual(len(self.prompts), 3)
        view = test_team.board.detail(p.name, scene=True)
        self.assertEqual(sum(m["to"] == "@owner" for m in view["messages"]), 1)
        self.assertEqual(view["team"]["lead_model"], "gpt-6.2-sol")
        self.assertTrue(flow.complete(p, "已验证")["terminal"])
        with self.assertRaises(RuntimeError):
            flow.tell(p, event)

    def test_short_evidence_is_local_only(self):
        from pathlib import Path

        cfg = flow.parse(new())["team"]["study"]
        for enabled, body, expected in [
            (True, "abc", True),
            (True, "界" * 350, False),
            (False, "abc", False),
        ]:
            config = dict(cfg, inquiry=enabled, sources={"note": body})
            packet = {}
            with patch.object(study, "current_scheduler", return_value=None):
                study.augment(packet, Path("."), config, [])
            self.assertEqual(packet["study"]["sources"], ["note"])
            self.assertEqual("local_sources" in packet["study_state"], expected)
            if expected:
                self.assertEqual(packet["study_state"]["local_sources"], {"note": body})

    def test_evidence_without_report_and_no_mixed_actions(self):
        plan = flow.parse(new())
        config = dict(plan["team"]["study"], sources={"ledger": "2 visits"})
        packet = dict(
            study=config,
            study_state=dict(addresses={}, inquiry=dict(pending={}), branches={}),
        )
        query = dict(read_evidence="ledger", reason="哪一步有分流？")
        with patch.object(astra, "invoke", return_value=dict(choice=query)) as ask:
            self.assertEqual(astra.lead(packet, None, 1), query)
        shapes = ask.call_args.kwargs["schema"]["properties"]["choice"]["anyOf"]
        self.assertEqual(set(shapes[0]["required"]), set(query))
        fields = shapes[-1]["properties"]
        self.assertEqual(set(fields["report"]["properties"]), {"finding", "cost"})
        self.assertEqual(fields["branch"]["properties"]["id"]["minLength"], 1)
        self.assertNotIn("选择 action=message", ask.call_args.kwargs["rules"])
        ref = inquiry.read_request(query, config, [], study.text)
        self.assertNotIn("report", ref)
        self.assertEqual(ref["read_evidence"], "ledger")
        self.assertTrue(
            inquiry.read_request(query, config, [ref], study.text)["replan"]
        )
        for bad in (dict(query, read_evidence="secret"), dict(query, python="run()")):
            with self.assertRaises(ValueError):
                inquiry.read_request(bad, config, [], study.text)
        topic = initial("先补齐数据")["topic"]
        payload = dict(
            operation=dict(action="handoff"),
            branch={},
            topic=topic,
            report=dict(finding="不足", cost="纸面"),
        )
        result = inquiry.unpack(payload, {"handoff": {"action"}}, False, {})
        self.assertEqual(result["report"]["evidence"], topic["support"])
        self.assertEqual(result["report"]["next_step"], topic["next_test"])

    def test_member_discussion_stays_with_provider(self):
        members = [dict(id=name) for name in ("left", "right")]
        plan = dict(team=dict(study=dict(agenda=True)), tasks=members)
        rows = {m["id"]: dict(calls=1, events=[]) for m in members}
        for i, kind in enumerate(("challenge", "response")):
            sender, receiver = members[i], members[1 - i]["id"]
            row = rows[sender["id"]]
            event = dict(tool="discuss", round=1, ended=i + 1)
            action = dict(
                tool="discuss",
                kind=kind,
                text=("为何人数比订单还多？", "包含未付费用户。")[i],
                to=receiver,
            )
            flow.team.action(plan, sender, row, action, None, event)
            row["events"].append(event)
            mail = flow.team.inboxes(rows, [])[receiver]
            self.assertEqual([m["discussion"] for m in mail], [kind])
            rows[receiver]["events"].append(dict(tool="receive", discussion=kind))
            self.assertTrue(
                flow.team.action(plan, sender, row, action, None, {})["duplicate"]
            )
        notes = study.agenda.notes(rows)
        self.assertEqual(len(notes), 2)
        self.assertFalse(inquiry.context([], [], "X", notes)["member_questions"])
        self.assertFalse(list(flow.team.public_discussion(rows, [])))
        rows["left"]["events"].append(
            dict(
                tool="discuss",
                round=2,
                ended=4,
                discussion=dict(kind="challenge", text="为何这样分组？"),
            )
        )
        notes = study.agenda.notes(rows)
        self.assertEqual(
            len(inquiry.context([], [], "X", notes)["member_questions"]), 1
        )
        self.assertEqual(list(flow.team.public_discussion(rows, []))[0]["to"], "@lead")

    def test_tal_never_falls_back(self):
        data = new()
        data["team"]["lead_model"] = "sol"
        packet = dict(
            study=flow.parse(data)["team"]["study"], study_state=dict(independent=True)
        )
        with (
            patch.object(astra, "invoke") as personal,
            patch.object(
                astra, "tal_decision", side_effect=RuntimeError("route unavailable")
            ),
        ):
            with self.assertRaises(RuntimeError):
                astra.lead(packet, None, 1, lead_model="sol")
            with self.assertRaises(ValueError):
                astra.lead({}, None, 1, lead_model="sol")
            personal.assert_not_called()
        data["team"]["lead_model"] = "other"
        with self.assertRaises(ValueError):
            flow.parse(data)
