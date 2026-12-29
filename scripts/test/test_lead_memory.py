"""Project-scoped, main-approved lessons. Only local model fixtures."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from test_lead import astra, delegated, final, fixtures, flow
import lead_memory


def research(name="quality", mode="research", **kw):
    p = delegated()
    p["team"].update(
        reserve=["review", "dev"],
        lead_identity=dict(id=name, mode=mode, **kw),
        goal="【旧名】核对按件合格率",
    )
    return p


def note(**kw):
    return dict(
        dict(
            topics=["按件合格率"],
            finding="按件合并",
            evidence="18/100",
            counterexample="等权得到50%",
            applies_to="每件等权",
        ),
        **kw,
    )


class MemoryTests(TestCase):
    setUp = fixtures.TeamTests.setUp
    start = fixtures.TeamTests.start

    def deliver(self, path):
        with patch.object(astra, "lead", return_value=final()) as ask:
            self.assertTrue(flow.run(path))
        return ask.call_args.args[0]

    def recall(self, plan=None):
        return lead_memory.recall(flow, Path.cwd(), flow.parse(plan or research()))

    def test_rename_across_series_and_pinned_evidence(self):
        a = self.start(research())
        self.assertEqual(self.deliver(a)["prior_lessons"], [])
        self.assertEqual(self.recall(), [])
        b = self.start(research())
        approved = flow.complete(a, "verified", remember=note())
        self.assertEqual(flow.complete(a, "retry", remember=note()), approved)
        with self.assertRaises(ValueError):
            flow.complete(a, "overwrite", remember=note(finding="new"))
        self.assertEqual(self.deliver(b)["prior_lessons"], [])
        flow.complete(b, "no new evidence")
        with self.assertRaises(ValueError):
            flow.complete(b, "backfill", remember=note())
        p = research()
        p.update(series="另一系列", title="另一系列｜新任务")
        p["team"]["goal"] = "【新名】核对按件合格率"
        c = self.start(p)
        data = self.deliver(c)
        expected = [dict(run=a.name, accepted_at=approved["at"], **note())]
        self.assertEqual(data["prior_lessons"], expected)
        self.assertEqual(flow.summary(c)["prior_lessons"], expected)
        self.assertEqual(data["lead_identity"]["id"], "quality")

    def test_project_identity_topic_blind_and_legacy_isolation(self):
        a = self.start(research())
        self.deliver(a)
        flow.complete(a, "verified", remember=note())
        self.assertEqual(self.recall(research("someone-else")), [])
        self.assertEqual(self.recall(research(topics=["不同主题"])), [])
        self.assertEqual(lead_memory.recall(flow, a, flow.parse(research())), [])
        p = research()
        p["team"]["goal"] = "【按件合格率】新目标"
        self.assertEqual(self.recall(p), [])
        for plan in (research(mode="blind"), research()):
            if plan["team"]["lead_identity"]["mode"] == "research":
                del plan["team"]["lead_identity"]
            b = self.start(plan)
            self.assertNotIn("prior_lessons", self.deliver(b))
            with self.assertRaises(ValueError):
                flow.complete(b, "no access", remember=note())
            self.assertFalse(flow.owner.closure(b))
            flow.complete(b, "ok")

    def test_no_early_write_or_terminated_source(self):
        a = self.start(research(), start_paused=True)
        with self.assertRaises(ValueError):
            flow.complete(a, "early", remember=note())
        flow.terminate(a, "stop")
        with self.assertRaises(ValueError):
            flow.complete(a, "backfill", remember=note())
        self.assertEqual(self.recall(), [])

    def test_invalid_profiles_and_notes(self):
        for spec in (
            research("../x"),
            research("a b"),
            research(mode="auto"),
            research(mode="blind", topics=["边界"]),
            research(topics=["AUC", "auc"]),
            research(extra=1),
        ):
            with self.assertRaises(ValueError):
                flow.parse(spec)
        p = research(mode="blind")
        p.update(collaboration_id="round-one")
        p["team"]["lead_chat"] = True
        with self.assertRaises(ValueError):
            flow.parse(p)
        p = fixtures.plan()
        p["team"]["lead_identity"] = research()["team"]["lead_identity"]
        with self.assertRaises(ValueError):
            flow.parse(p)
        for invalid in (
            None,
            note(topics=[]),
            note(permissions="all"),
            note(evidence=""),
            note(finding="x" * 321),
            note(evidence="Bearer abcdefghijk"),
        ):
            with self.assertRaises(ValueError):
                lead_memory.lesson(invalid)

    def test_concurrent_approval_and_top_three(self):
        paths = [self.start(research()) for _ in range(4)]
        for path in paths:
            self.deliver(path)

        def close(path):
            return flow.complete(
                path,
                "verified",
                remember=note(topics=["AUC", "基线"] if path == paths[0] else ["AUC"]),
            )

        with ThreadPoolExecutor(4) as pool:
            list(pool.map(close, paths))
        self.assertEqual(
            len(
                lead_memory.read_index(
                    lead_memory.catalog(flow, Path.cwd(), {"id": "quality"})
                )
            ),
            4,
        )
        self.assertEqual(
            self.recall(research(topics=["基线"]))[0]["run"], paths[0].name
        )
        hits = self.recall(research(topics=["auc", "基线"]))
        self.assertEqual(len(hits), 3)
        self.assertEqual(hits[0]["run"], paths[0].name)
        self.assertGreaterEqual(hits[1]["accepted_at"], hits[2]["accepted_at"])
        p = research()
        p["team"]["goal"] = "计算GAUC"
        self.assertEqual(self.recall(p), [])
        p["team"]["goal"] = "计算AUC"
        self.assertEqual(len(self.recall(p)), 3)

    def test_wrong_catalog_cannot_cross_profiles_or_projects(self):
        source = self.start(research())
        self.deliver(source)
        flow.complete(source, "verified", remember=note())
        me = {"id": "quality"}
        index = lead_memory.read_index(lead_memory.catalog(flow, Path.cwd(), me))
        flow.save(lead_memory.catalog(flow, Path.cwd(), {"id": "another"}), index)
        flow.save(lead_memory.catalog(flow, source, me), index)
        with self.assertRaisesRegex(ValueError, "mismatched"):
            self.recall(research("another"))
        with self.assertRaisesRegex(ValueError, "mismatched"):
            lead_memory.recall(flow, source, flow.parse(research()))
        flow.save(lead_memory.catalog(flow, Path.cwd(), me), {source.name: None})
        with self.assertRaisesRegex(ValueError, "invalid memory source"):
            self.recall()

    def test_crash_before_commit_and_tamper(self):
        path = self.start(research())
        self.deliver(path)
        save = flow.save

        def crash(file, data):
            if file.name == ".decisions.json":
                raise OSError("crash")
            save(file, data)

        with patch.object(flow, "save", side_effect=crash), self.assertRaises(OSError):
            flow.complete(path, "ok", remember=note())
        self.assertEqual(self.recall(), [])
        flow.complete(path, "retry", remember=note())
        self.assertEqual(len(self.recall()), 1)
        journal = flow.owner.history(path)
        journal[-1]["lesson"]["evidence"] = "changed"
        save(path / ".decisions.json", dict(run=path.name, items=journal))
        with self.assertRaisesRegex(ValueError, "unconfirmed"):
            self.recall()

    def test_revise_withdraw_and_isolate(self):
        source = self.start(research())
        self.deliver(source)
        original = flow.complete(source, "review", remember=note())
        pinned = self.start(research())
        updated = note(topics=["按箱复查"], finding="以实际抽样权重为准")

        def amend():
            return lead_memory.revise(flow, source.name, 1, "新证据", updated)

        with (
            patch.object(Path, "cwd", return_value=source),
            self.assertRaises(ValueError),
        ):
            amend()
        self.assertEqual(amend()["revision"], 2)
        with self.assertRaises(ValueError):
            amend()
        self.assertEqual(self.recall(), [])
        corrected = self.recall(research(topics=["按箱复查"]))
        self.assertEqual(corrected[0]["finding"], updated["finding"])
        self.assertEqual(
            lead_memory.listing(flow, Path.cwd(), "quality")[0]["revision"], 2
        )
        self.assertEqual(lead_memory.listing(flow, Path.cwd(), "other"), [])
        self.assertTrue(
            lead_memory.revise(flow, source.name, 2, "已废弃", forget=True)["withdrawn"]
        )
        self.assertEqual(lead_memory.listing(flow, Path.cwd(), "quality"), [])
        self.assertEqual(self.recall(research(topics=["按箱复查"])), [])
        self.assertEqual(
            self.deliver(pinned)["prior_lessons"][0]["finding"], note()["finding"]
        )
        self.assertEqual(flow.owner.closure(source), original)
        with self.assertRaises(ValueError):
            lead_memory.revise(flow, source.name, 3, "不应复活", updated)
