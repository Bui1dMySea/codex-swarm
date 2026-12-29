"""Behavior shared by the live board, worker lab and the original-session bridge."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import flow
import member_lab
import research
import study
from test_study import decision, plan


class Coordination(TestCase):
    def test_peer_wait_is_not_incident(self):
        cfg = plan()["team"]["study"]
        cfg["goal_mode"] = {"goal": "核对"}
        wait = decision(
            wait_for="@peer",
            goal_review={"goal": dict(state="open", evidence="等对照")},
        )
        with self.assertRaises(ValueError):
            study.extract(wait, cfg, [])
        with self.assertRaises(study.MixedStudyWait):
            study.extract(dict(wait, python="pass"), cfg, [], peer=True)
        for label in ("@peer", ""):
            _, item = study.extract(dict(wait, wait_for=label), cfg, [], peer=True)
            self.assertTrue(item["waiting_peer"])
            self.assertFalse(item["notice"] or item["wait_for"])

    def test_wait_lifecycle(self):
        with TemporaryDirectory() as d:
            p = Path(d)
            flow.save(p / ".study-state.json", dict(number=1, state="blocked"))
            log = [dict(number=1, action="wait")]
            self.assertEqual(study.current_scheduler(p, log)["state"], "blocked")
            log.append(dict(number=2, action="wait", waiting_peer=True))
            self.assertEqual(study.current_scheduler(p, log)["kind"], "peer")
            for action in ("dispatch", "handoff", "terminate", "complete"):
                log.append(dict(action=action, number=len(log) + 1))
                self.assertIsNone(study.current_scheduler(p, log))

    def test_only_delivered_unchanged_results_quiet(self):
        def item(n, score):
            proof = dict(
                kind="measured", metrics=dict(score=score, unrelated=n), version="same"
            )
            checks = dict(goal=dict(state="verified", proofs={str(n): proof}))
            core = study.core_metrics(checks, dict(goal=dict(metrics=["score"])))
            return dict(
                number=n,
                action="handoff",
                goal_review=checks,
                core_metrics=core,
                wake_kind="handoff",
                notice="",
                at=1000 * n,
                report=dict(evidence=str(n)),
            )

        a, b, c = item(1, 4), item(2, 4), item(3, 6)
        with TemporaryDirectory() as d:
            p = Path(d)

            def quiet(x):
                return study.delivered_handoff(flow, p, x, [a, x], "tid")

            receipt = p / (
                ".wake-" + flow.digest([p.name, "tid", 1, "handoff"]) + ".json"
            )
            for state in ("queued", "failed", "cancelled", "started", "completed"):
                flow.save(receipt, dict(state=state))
                self.assertEqual(quiet(b), state in ("started", "completed"))
            self.assertFalse(quiet(c))
            self.assertFalse(quiet(dict(b, owner_request="followup")))
        for event, expected in [
            (b, None),
            (c, "breakthrough"),
            (dict(c, core_metrics={}), None),
        ]:
            new = dict(event, action="dispatch", notice="breakthrough")
            self.assertEqual(study.notification_kind(new, [a, new]), expected)

    def test_member_first_when_available(self):
        row = dict(status="pending")
        self.assertTrue(member_lab.division({"a": row}, [], {})["member_first"])
        self.assertFalse(
            member_lab.division({"a": row}, [], {"a": dict(seconds=0)})["member_first"]
        )
        self.assertFalse(
            member_lab.division({"a": row}, [], {"a": dict(state="end")})[
                "member_first"
            ]
        )

    def test_preload(self):
        for code, expected in [
            ("import json", "stdlib"),
            ("import numpy as np", "numpy"),
            ("from torch import nn", "torch"),
            ("import other", "torch"),
            ("1+" * 3000 + "1", "torch"),
            ("__import__('torch')", "torch"),
        ]:
            self.assertEqual(research.bootstrap_mode({"experiment.py": code}), expected)
