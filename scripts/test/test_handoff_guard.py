import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from handoff_guard import parse_run, phase


class Guard(unittest.TestCase):
    def test_stdout(self):
        run = "c" * 32
        line = '{"run":"' + run + '"}'
        self.assertEqual(parse_run(line), run)
        self.assertEqual(parse_run("run=" + run + " board=localhost\n" + line), run)
        with self.assertRaises(ValueError):
            parse_run("run=" + "a" * 32 + "\n" + line)
        with self.assertRaises(ValueError):
            parse_run('{"run":"../bad"}')

    def test_transitions(self):
        self.assertEqual(phase(False,False,False,True,True,True,False,False), "await_first_input")
        self.assertEqual(phase(True,False,False,True,True,False,False,False), "await_first_receipt")
        self.assertEqual(phase(True,False,False,True,True,False,True,False), "collecting")
        self.assertEqual(phase(True,True,False,False,True,False,True,False), "await_publication")
        self.assertEqual(phase(True,True,True,False,False,False,True,False), "await_full_receipt")
        self.assertEqual(phase(True,True,True,False,False,False,True,True), "verified")

    def test_blocked(self):
        for producer,delivery,paused in [(False,True,False),(True,False,False),(True,True,True)]:
            with self.assertRaises(RuntimeError):
                phase(True,False,False,producer,delivery,paused,False,False)


if __name__ == "__main__":
    unittest.main()
