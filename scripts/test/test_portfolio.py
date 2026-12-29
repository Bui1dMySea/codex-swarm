"""End-to-end scheduler paths with scripted lead decisions and isolated CPU runs."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import time
import unittest
from unittest.mock import patch

from test_study import plan, decision, flow, test_team, final, astra, study
from test_lead_memory import note, research as memory_plan
import host_jobs
import lead_memory
import lead_chat
import portfolio
import research
import sandbox


def plans():
    data = plan()
    data["team"].update(reserve=["dev", "review"], lead_chat=True)
    del data["team"]["study"]["planning"]
    data["team"]["study"]["share_results"] = True
    data["team"]["study"]["inquiry"] = False  # Pre-inquiry response fixtures.
    data["collaboration_id"] = "test-study-group"
    return data


def branch(phase="explore", **kw):
    return dict(
        dict(
            id="measure",
            parent="",
            hypothesis="按件计算",
            stop_when="两次未提升",
            phase=phase,
            dependencies=[],
            repeat_reason="",
        ),
        **kw,
    )


def step(phase, source="", deps=(), receipt="", retract="", **kw):
    d = final("handoff") if phase == "done" else final("wait")
    pub = dict(
        summary="复核分母" if receipt or retract else "",
        receipt=receipt,
        retract=retract,
    )
    return decision(
        d,
        branch=branch(phase, dependencies=list(deps), **kw),
        publication=pub,
        host_job="",
        python=source,
        message="",
    )


class Planning(unittest.TestCase):
    setUp = test_team.TeamTests.setUp
    start = test_team.TeamTests.start

    def test_closed_branch_work_is_not_executed(self):
        p, _ = [self.start(plans(), start_paused=True) for _ in range(2)]
        host_jobs.bind(flow, p, dict(effort="medium", deadline=int(time.time()+600),
                                   jobs={}, research=dict(seconds=180, files={})))
        bad = step("done", "raise AssertionError()")
        bad["action"] = "wait"
        with patch.object(astra, "lead", return_value=bad), patch.object(study, "arm"):
            flow.run(p, resume=True)
        last = flow.owner.history(p)[-1]
        self.assertEqual(last["action"], "wait")
        self.assertEqual(last["notice"], "blocked")
        self.assertNotIn("python", last)
        self.assertNotIn("branch", last)
        packet = {}
        study.augment(packet, p, flow.load(p)[0]["team"]["study"], [last])
        self.assertIn("explore", packet["study_state"]["validation_feedback"])

    def test_evidence_with_release_returns_feedback_without_side_effects(self):
        p, _ = [self.start(plans(), start_paused=True) for _ in range(2)]
        bad = step("paused")
        bad.update(read_evidence="prior", controls=[dict(to="dev",action="end")])
        with patch.object(astra,"lead",return_value=bad), patch.object(study,"arm"):
            flow.run(p,resume=True)
        last = flow.owner.history(p)[-1]
        self.assertEqual((last["action"],last["notice"]), ("wait","blocked"))
        self.assertFalse(last.get("controls") or last.get("read_evidence"))
        self.assertIn("controls", last["validation_feedback"])
        clean = dict(bad, controls=[])
        _, data = study.extract(clean, plan()["team"]["study"], [last])
        self.assertEqual(data["read_evidence"], "prior")

    def test_release_then_read_without_repeating_release(self):
        p, _ = [self.start(plans(), start_paused=True) for _ in range(2)]
        host_jobs.bind(flow, p, dict(effort="medium", deadline=int(time.time()+600), jobs={}, research=dict(seconds=180, files={})))
        release = step("paused")
        release["controls"]=[dict(to="dev",action="end",seconds=0)]
        read = dict(step("paused"),read_evidence="prior")
        with patch.object(astra,"lead",side_effect=[release,read]), patch.object(study,"arm"):
            flow.run(p,resume=True)
        log = flow.owner.history(p)
        self.assertEqual(len(log),2)
        self.assertEqual(log[-1].get("read_evidence"),"prior")
        self.assertEqual(sum(bool(x.get("controls")) for x in log),1)

    def test_nonmeasured_publication_rejected_without_releasing_member(self):
        p, _ = [self.start(plans(), start_paused=True) for _ in range(2)]
        bad = dict(step("paused",receipt="lab:dev:00000008"), controls=[dict(to="dev",action="end",seconds=0)])
        with patch.object(astra,"lead",return_value=bad), patch.object(study,"arm"), patch(
            "goal_evidence.catalog",return_value={"lab:dev:00000008":dict(kind="implemented")}
        ):
            flow.run(p,resume=True)
        last = flow.owner.history(p)[-1]
        self.assertEqual(last["notice"], "blocked")
        self.assertIn("measured", last["validation_feedback"])
        self.assertFalse(last.get("publication") or last.get("controls"))

    def test_cpu_and_sharing(self):
        a, b = [self.start(plans(), start_paused=True) for _ in range(2)]
        for p in a, b:
            host_jobs.bind(
                flow,
                p,
                dict(
                    effort="medium",
                    deadline=int(time.time() + 800),
                    jobs={},
                    research=dict(seconds=180, files={}),
                ),
            )
        source = """import json
samples=[(9,10),(9,90)]
print("RESULT "+json.dumps({"rate":sum(a for a,b in samples)/sum(b for a,b in samples)}))"""
        with (
            patch.object(
                astra,
                "lead",
                side_effect=[
                    step("explore", source),
                    step("explore", source),
                    step("done", receipt="lab:@astra:00000001"),
                ],
            ) as ask,
            patch.object(research, "execute", wraps=research.execute) as real,
        ):
            self.assertTrue(flow.run(a, resume=True))
            self.assertEqual(real.call_count, 1)
            self.assertEqual(
                ask.call_args.args[0]["research"]["last"]["status"], "duplicate"
            )
        shared_id = a.name + ":3"
        self.assertTrue(flow.paused(b))
        flow.set_paused(a, True)
        challenge = dict(
            step("verify", deps=[shared_id]), action="message", message="核查分母"
        )
        with patch.object(
            astra, "lead", side_effect=[challenge, step("done", deps=[shared_id])]
        ) as ask:
            self.assertTrue(flow.run(b, resume=True))
        received = ask.call_args_list[0].args[0]
        self.assertEqual(
            received["study_state"]["findings"][shared_id]["metrics"], dict(rate=0.18)
        )
        self.assertIn("共享成果", received["lead_messages"][0]["text"])
        self.assertEqual(received["study_state"]["receipts"], {})
        self.assertEqual(
            flow.summary(a)["team"]["research_status"]["trial_stats"]["measure"][
                "count"
            ],
            1,
        )
        print("TRIAL", a, b, received["study_state"]["findings"])
        chat = lead_chat.for_run(flow, a, flow.load(a)[0])
        flow.set_paused(b, True)
        # A new counterexample causes the author to retract its earlier measurement.
        with patch.object(astra, "lead", return_value=step("done", retract=shared_id)):
            self.assertTrue(flow.run(a, resume=True))
        self.assertTrue(portfolio.inventory(chat)[shared_id]["withdrawn"])
        scene = test_team.board.detail(b.name, scene=True)["team"]["research_status"]
        self.assertEqual(scene["branches"]["measure"]["needs_review"], [shared_id])
        self.assertTrue(scene["findings"][shared_id]["withdrawn"])
        self.assertEqual(
            flow.summary(b)["team"]["research_status"]["branches"]["measure"][
                "needs_review"
            ],
            [shared_id],
        )
        with self.assertRaises(ValueError):
            flow.complete(b, "依赖已撤回")
        with patch.object(
            astra, "lead", return_value=step("verify", repeat_reason="改用新分母")
        ) as again:
            flow.run(b, resume=True)
        self.assertTrue(
            again.call_args.args[0]["study_state"]["branches"]["measure"][
                "needs_review"
            ]
        )

    def test_sharing_requires_both_and_retracts_dependents(self):
        cfg = plans()
        cfg["team"]["lead_count"] = 3
        a, b = [self.start(cfg, start_paused=True) for _ in range(2)]
        cfg["team"]["study"]["share_results"] = False
        c = self.start(cfg, start_paused=True)

        def chat(p):
            return lead_chat.for_run(flow, p, flow.load(p)[0])

        self.assertTrue(chat(a).can_share(b))
        self.assertFalse(chat(a).can_share(c))
        self.assertFalse(chat(c).can_share(b))

        def event(number, **pub):
            return dict(action="wait", number=number, ended=number, publication=pub)

        key = a.name + ":1"
        logs = {
            a: [event(1, dependencies=[], summary="原发现")],
            b: [event(2, dependencies=[key], summary="引用")],
            c: [],
        }
        with patch.object(flow.owner, "history", side_effect=logs.get):
            self.assertFalse(portfolio.inventory(chat(a))[b.name + ":2"]["withdrawn"])
            logs[a].append(event(3, retract=key, summary="撤回"))
            self.assertTrue(portfolio.inventory(chat(b))[b.name + ":2"]["withdrawn"])
            self.assertEqual(portfolio.inventory(chat(c)), {})
            self.assertEqual(chat(c).dialogue(), [])
            self.assertEqual(len(chat(b).dialogue()), 3)

    def test_branches(self):
        state = dict(branches={}, findings={}, receipts={})
        for i in range(2):
            raw = step(
                "explore", id=["metric", "counter"][i], parent="metric" if i else ""
            )
            data = portfolio.extract(raw, state, "id", True, study.text)
            state["branches"][data["branch"]["id"]] = dict(
                data["branch"], needs_review=[]
            )
        raw = step("done", id="metric")
        self.assertEqual(
            portfolio.extract(raw, state, "id", True, study.text)["notice"], "blocked"
        )
        self.assertEqual(raw["action"], "wait")
        for bad in [
            step("verify", parent="missing"),
            step("scale", deps=["bad"]),
            step("stopped", "x"),
            step("done", receipt="fake"),
            step("done", retract="fake"),
        ]:
            with self.assertRaises(ValueError):
                portfolio.extract(bad, state, "id", True, study.text)
        self.assertEqual(portfolio.priority(branch("verify")), 3)
        self.assertEqual(portfolio.priority(branch("scale")), 2)
        self.assertEqual(portfolio.priority(branch("scale"), 2), 0)

    def test_concurrent_replay(self):
        path = self.start(plans(), start_paused=True)

        def reserve(n, phase="explore", snap="1", actor="alice"):
            return portfolio.reserve(
                flow,
                path,
                branch(phase),
                actor,
                f"{n:08d}",
                {"experiment.py": "print(42)"},
                snap,
                None,
                path / "prior.log",
            )

        with ThreadPoolExecutor(2) as pool:
            pair = list(pool.map(reserve, (1, 2)))
        self.assertEqual(sum(x is None for _, x in pair), 1)
        first = next(t for t, r in pair if r is None)
        self.assertEqual(
            reserve(3, "verify", actor="bob")[1]["original_status"], "unknown"
        )
        folder = path / ".member-labs/alice/.research" / first["number"]
        folder.mkdir(parents=True)
        flow.save(folder / "receipt.json", dict(status="ok"))
        self.assertIsNone(reserve(4, "verify", actor="bob")[1])
        self.assertIsNone(reserve(5, snap="2")[1])

    def test_trial_cache_and_repeat(self):
        path = self.start(plans(), start_paused=True)

        def request(n, reason=""):
            ticket, dup = portfolio.reserve(
                flow,
                path,
                branch("scale", repeat_reason=reason),
                "@astra",
                f"{n:08d}",
                {"experiment.py": "print(42)"},
                "snap",
                None,
                path / "prior.log",
            )
            if not dup:
                folder = path / ".research" / ticket["number"]
                folder.mkdir(parents=True)
                receipt = dict(status="ok", elapsed=0.25, output='RESULT {"score":1}')
                flow.save(folder / "receipt.json", receipt)
                portfolio.record_result(flow, path, ticket, receipt)
            return ticket, dup

        self.assertIsNone(request(1)[1])
        self.assertIsNone(request(2, "更换执行环境")[1])
        self.assertEqual(request(3, "更换执行环境")[1]["status"], "duplicate")
        self.assertEqual(request(4, "核对稳定性")[0]["priority"], 0)
        with patch.object(
            portfolio,
            "previous_result",
            side_effect=AssertionError("read old receipts"),
        ):
            data = portfolio.statistics(path)["measure"]
        self.assertEqual((data["count"], data["elapsed"]), (3, 0.75))

    def test_schema_and_inherited_risk(self):
        config = flow.parse(plans())["team"]["study"]
        with patch.object(astra, "invoke") as invoke:
            astra.lead({"study": config, "peer": "bob"}, Path.cwd(), 60)
        schema = invoke.call_args.kwargs["schema"]
        self.assertTrue({"branch", "publication"} <= set(schema["required"]))
        self.assertIn("stop_when", schema["properties"]["branch"]["required"])
        log = []
        for n in [1, 2]:
            d = step(
                "done",
                id="inner" if n == 2 else "main",
                parent="main" if n == 2 else "",
                deps=[] if n == 2 else ["other:1"],
            )
            log.append(dict(d, number=n))
        tree = portfolio.branches(log, {"other:1": {"withdrawn": True}})
        self.assertEqual(tree["inner"]["needs_review"], ["other:1"])
        premature = step("done", id="main")
        result = portfolio.extract(
            premature, dict(branches=tree, findings={}), "me", True, study.text
        )
        self.assertEqual(premature["action"], "wait")
        self.assertEqual(result["branch"]["dependencies"], ["other:1"])
        with self.assertRaisesRegex(ValueError, "needs review"):
            portfolio.check_acceptance({"research_status": {"branches": tree}})

    def test_auth(self):
        cfg = plans()
        cfg["team"]["lead_identity"] = dict(mode="blind", id="quality")
        with self.assertRaises(ValueError):
            flow.parse(cfg)
        cfg = plans()
        del cfg["team"]["lead_chat"]
        with self.assertRaises(ValueError):
            flow.parse(cfg)
        cfg = plans()
        self.assertTrue(flow.parse(cfg)["team"]["study"]["planning"])
        p = plan()
        del p["team"]["study"]["planning"]
        self.assertNotIn("planning", flow.parse(p, check_quota=False)["team"]["study"])

    def test_memory_scope_conflicts_and_withdrawal(self):
        paths = []
        for i, outcome in enumerate(["supports", "supports", "refutes"]):
            a = self.start(memory_plan("alpha"))
            paths.append(a)
            with patch.object(astra, "lead", return_value=final()):
                self.assertTrue(flow.run(a))
            flow.complete(
                a,
                "验证",
                remember=note(
                    share_with=["beta"],
                    claim="分母",
                    scope="按件",
                    outcome=outcome,
                    confidence="independent" if i == 0 else "initial",
                ),
            )

        def recall(name):
            return lead_memory.recall(
                flow, Path.cwd(), flow.parse(memory_plan(name, read_from=["alpha"]))
            )

        self.assertFalse(recall("gamma"))
        data = recall("beta")
        self.assertEqual(len(data), 2)
        self.assertEqual(data[0]["run"], paths[0].name)
        self.assertEqual(data[0]["corroborating_runs"], [paths[1].name])
        self.assertEqual(data[0]["conflict_with"], paths[2].name)
        pinned = self.start(memory_plan("beta", read_from=["alpha"]), start_paused=True)
        self.assertFalse(lead_memory.alerts(flow, flow.payload_for(pinned)))
        lead_memory.revise(flow, paths[2].name, 1, "撤回", forget=True)
        self.assertEqual(
            lead_memory.alerts(flow, flow.payload_for(pinned)),
            [dict(run=paths[2].name, state="withdrawn")],
        )
        self.assertNotIn("conflict_with", recall("beta")[0])

    def test_fair_queue(self):
        runtime = flow.swarm.STATE
        runtime.mkdir(parents=True, exist_ok=True)
        order = []

        def wait_for(n):
            end = time.monotonic() + 8
            while time.monotonic() < end:
                if len(list((runtime / ".admission-wait").iterdir())) >= n:
                    return
                time.sleep(0.02)
            self.fail("no waiting requests")

        def task(name, priority):
            with sandbox.slot(time.monotonic() + 15, priority=priority):
                order.append(name)

        with patch.object(sandbox, "RUNTIME", runtime), ThreadPoolExecutor(2) as pool:
            (runtime / sandbox.SLOT_CONFIG).write_text("1")
            with sandbox.slot():
                low = pool.submit(task, "explore", 1)
                wait_for(1)
                high = pool.submit(task, "verify", 3)
                wait_for(2)
            low.result()
            high.result()
        self.assertEqual(order, ["verify", "explore"])
        self.assertLess(
            sandbox._rank("0.0.a", 50_000_000_000),
            sandbox._rank("50000000000.3.a", 50_000_000_000),
        )
