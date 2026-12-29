"""Native pytest jobs run in a fresh, root-owned, read-only copy with no host tools."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import sandbox

BASE = sandbox.RUNTIME.parent
RUNTIME = sandbox.RUNTIME / "linux"
GUEST = Path(__file__).with_name("linux_guest.py")
from swarm_paths import GUEST_PYTHON as PYTHON


def valid_name(name):
    if (
        not isinstance(name, str)
        or len(name) > 220
        or not re.fullmatch(r"(?:[\w][\w.-]*/)*[\w][\w.-]*", name)
        or Path(name).suffix not in {".py", ".json", ".jsonl", ".txt", ".md", ".csv"}
    ):
        raise ValueError("unsafe or unsupported project path")
    return name


def check_runtime():
    if (
        sys.platform != "linux"
        or os.geteuid() != 0
        or not GUEST.is_file()
        or not PYTHON.is_file()
    ):
        raise RuntimeError("native pytest requires a trusted Linux bootstrap")
    info = json.loads((RUNTIME / "runtime.json").read_text())
    if (
        hashlib.sha256((RUNTIME / "runtime.zip").read_bytes()).hexdigest()
        != info["sha256"]
    ):
        raise RuntimeError("native runtime integrity check failed")
    return info


def write_files(files, dest, readonly=False):
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, text in files.items():
        target = dest / valid_name(name)
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with target.open("x", encoding="utf8", newline="") as f:
            f.write(text)
        if readonly:
            target.chmod(0o444)
            parent = target.parent
            while parent != dest:
                parent.chmod(0o555)
                parent = parent.parent
    if readonly:
        dest.chmod(0o555)


def run(files, tests, folder, timeout=35, *, elastic=False, show_observations=False):
    deadline = time.monotonic() + timeout
    if not tests or any(
        valid_name(t) not in files or not t.endswith(".py") for t in tests
    ):
        raise ValueError("missing test files")
    check_runtime()
    folder.mkdir(parents=True, mode=0o700)
    jail = folder / "root"
    jail.mkdir(mode=0o700)
    write_files(files, jail / "work", True)
    config = jail / "work/pytest.ini"
    config.write_text("[pytest]\n" + ("addopts = -rP\n" if show_observations else ""))
    config.chmod(0o444)
    os.link(RUNTIME / "runtime.zip", jail / "runtime.zip", follow_symlinks=False)
    jail.chmod(0o555)
    log = folder / "pytest.log"
    command = [
        "/usr/bin/unshare",
        "--net",
        "--ipc",
        "--pid",
        "--fork",
        "--kill-child",
        "--",
        str(PYTHON),
        "-I",
        "-B",
        "-S",
        str(GUEST),
        str(jail),
        *tests,
    ]
    with sandbox.slot(deadline, elastic=elastic) as slot_fd, log.open("xb") as f:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("pytest startup deadline")
        p = subprocess.run(
            command,
            env={"LC_ALL": "C.UTF-8"},
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=f,
            stderr=subprocess.STDOUT,
            pass_fds=(slot_fd,),
            timeout=remaining,
        )
    output = log.read_bytes()[:131072].decode("utf8", "replace")
    text, sep, report = output.rpartition("\nTAL_PYTEST_RESULT=")
    counts = {}
    if sep and p.returncode in (0, 1, 2, 5):
        counts = json.loads(report)
        if not isinstance(counts, dict):
            raise RuntimeError("invalid pytest events")
    else:
        text = output
    passed = sum(s == "passed" for s in counts.values())
    complete = bool(counts) and p.returncode in (0, 1)
    result = dict(
        ok=complete and p.returncode == 0 and passed == len(counts),
        code=p.returncode,
        passed=passed,
        total=len(counts),
        cases=counts,
        output=text.strip()[-6000:],
        reported=bool(sep),
    )
    (folder / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2)
    )
    return result
