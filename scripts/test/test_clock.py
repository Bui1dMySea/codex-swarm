import unittest, sys
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board, flow


class ActivityClock(unittest.TestCase):
    def test_checkpoint_clock(self):
        folder = flow.swarm.STATE / "offline-tests" / uuid4().hex
        with patch.object(board, "RUNS", folder), patch.object(flow, "RUNS", folder):
            path = flow.create({"tasks": [dict(id="work", task="fixture")]}, Path.cwd())
            sample = dict(
                id="work",
                run=path.name,
                attempts=1,
                status="running",
                elapsed=105.5,
                phase="testing",
            )
            for phase, status in [
                ("testing", "running"),
                ("paused", "pending"),
                ("resuming", "running"),
                ("verified", "done"),
            ]:
                sample.update(phase=phase, status=status)
                flow.save(path / "work.json", sample)
                with patch.object(board, "is_active", return_value=True):
                    task = board.detail(path.name)["tasks"][0]
                self.assertEqual(task["elapsed"], 105.5)
                self.assertAlmostEqual(
                    task["elapsed_at"], (path / "work.json").stat().st_mtime
                )
                self.assertEqual(task["status"], status)
            flow.save(
                path / "work.json",
                dict(sample, attempts=2, status="running", elapsed=None),
            )
            task = board.detail(path.name)["tasks"][0]
            self.assertIsNone(task["elapsed"])
            self.assertIsNone(task["elapsed_at"])
            self.assertEqual(task["status"], "uncertain")


if __name__ == "__main__":
    unittest.main()
