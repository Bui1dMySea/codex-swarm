"""Faults at the journal/desktop seam. No real desktop or model."""

import unittest
from unittest.mock import patch
import test_study
from test_study import astra, decision, final, flow, order, finish, study


class Delivery(unittest.TestCase):
    setUp = test_study.Study.setUp
    start = test_study.Study.start

    def fault(self):
        p = self.start()
        self.turns = dict(review=[finish("核验")], dev=[finish("一致")])
        with (
            patch.object(
                astra,
                "lead",
                side_effect=[decision(order("review", "dev")), decision(final())],
            ),
            patch.object(study, "publish", side_effect=OSError("injected")),
        ):
            self.assertTrue(flow.run(p))
        return p

    def test_repair_and_no_repeat(self):
        p = self.fault()
        event = study.status(p)["notification"]
        self.assertEqual(event["state"], "pending")
        target = p.parent.parent / "swarm-wake" / (event["id"] + ".json")
        self.assertFalse(target.exists())
        with patch.object(astra, "lead", side_effect=AssertionError("duplicate")):
            self.assertTrue(flow.run(p, resume=True))
            self.assertEqual(study.status(p)["notification"]["state"], "queued")
            event_data = study.read(target)
            self.assertEqual(event_data["number"], 2)
            flow.run(p, resume=True)
            self.assertEqual(study.read(target), event_data)
            target.rename(target.with_suffix(".done"))
            flow.run(p, resume=True)
            self.assertFalse(target.exists())

    def test_old_queued_missing_event_and_unknown(self):
        p = self.fault()
        event = study.status(p)["notification"]
        flow.save(p / ".wake-receipt.json", dict(event, state="queued"))
        self.assertEqual(study.status(p)["notification"]["state"], "pending")
        flow.run(p, resume=True)
        event_id = event["id"]
        spool = p.parent.parent / "swarm-wake"
        (spool / (event_id + ".json")).rename(p / "missing")
        flow.save(p / f".wake-{event_id}.json", dict(event, state="unknown"))
        flow.run(p, resume=True)
        self.assertEqual(study.status(p)["notification"]["state"], "unknown")
        self.assertFalse((spool / (event_id + ".json")).exists())

    def test_paused_and_closed(self):
        p = self.fault()
        flow.set_paused(p, True)
        study.reconcile(flow, p)
        self.assertTrue(flow.paused(p))
        flow.terminate(p, "停止")
        study.reconcile(flow, p)
        self.assertFalse(list((p.parent.parent / "swarm-wake").glob("*.json")))
