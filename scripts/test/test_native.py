import sys
import unittest
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import native


class Native(unittest.TestCase):
    def run_tests(self, body):
        folder = native.BASE / "tmp" / ("native-test-" + uuid4().hex)
        folder.mkdir(mode=0o700)
        (folder / "outside.txt").write_text("fixture")
        self.result = native.run(
            {"test/test_it.py": body, "mod.py": "value = 42\n"},
            ["test/test_it.py"],
            folder / "run",
        )
        self.assertEqual((folder / "outside.txt").read_text(), "fixture")
        return self.result

    def test_boundary(self):
        result = self.run_tests("""
import os, socket, subprocess, sys, pytest, pathlib, resource, ctypes

def test_boundary():
    import mod
    assert mod.value == 42
    assert os.getpid() == 1 and os.geteuid() == os.getegid() == 65534
    assert not os.getgroups()
    assert list(pathlib.Path('/').iterdir())
    assert not pathlib.Path('/proc').exists()
    assert not pathlib.Path('/mnt').exists()
    assert 'HOME' not in os.environ and not any('TOKEN' in s for s in os.environ)
    assert resource.getrlimit(resource.RLIMIT_AS)[1] <= 1024**3
    for attempt in [lambda: open('../../outside.txt'), lambda: open('mod.py','w'),
                    lambda: open('/work/new','w'), lambda: os.setuid(0),
                    lambda: socket.socket(), lambda: socket.socket(socket.AF_UNIX),
                    lambda: os.symlink('mod.py','x'), lambda: os.link('mod.py','y'),
                    lambda: subprocess.run(['python','-V']), lambda: os.chroot('/')]:
        with pytest.raises(OSError):
            attempt()
    assert not pathlib.Path('x').exists()
""")
        self.assertEqual((result["passed"], result["total"]), (1, 1), result)
        self.assertTrue(result["ok"], result)

    def test_failures(self):
        result = self.run_tests(
            "def test_good(): assert True\ndef test_bad(): assert 11 == 22\n"
        )
        self.assertEqual((result["passed"], result["total"]), (1, 2), result)
        self.assertFalse(result["ok"])
        self.assertIn("11 == 22", result["output"])

    def test_incomplete(self):
        for body in [
            "a = 1\n",
            "import missing_library\n",
            "import os\nos._exit(0)\n",
            "import pytest\n@pytest.mark.skip\ndef test_empty(): pass",
        ]:
            with self.subTest(body=body):
                self.assertFalse(self.run_tests(body)["ok"])

    def test_paths(self):
        for name in [
            "/proc/foo.py",
            "../b.py",
            ".git/config",
            "foo/../other.py",
            "dir/sym/./x.py",
            "--help",
            "a.py::f",
        ]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                native.valid_name(name)


def test_successful_observations_opt_in():
    folder = native.BASE / "tmp" / ("observations-" + uuid4().hex)
    files = {"test_probe.py": "def test_measure():\n    print('sample=184')\n"}
    for enabled in (True, False):
        result = native.run(files, list(files), folder / str(enabled), show_observations=enabled)
        assert result["ok"] and result["passed"] == 1
        assert ("sample=184" in result["output"]) == enabled
