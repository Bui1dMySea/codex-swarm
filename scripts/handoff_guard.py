"""Read-only guard for a staged researcher run. Keep stdout attached to the owner."""
import argparse
import json
import re
import time
from pathlib import Path


def parse_run(text):
    try:
        run = json.loads(text)["run"]
    except json.JSONDecodeError:
        ids = set(re.findall(r"^run=([a-f0-9]{32})(?=\s|$)", text, re.M))
        for line in text.splitlines():
            if line.startswith("{"):
                ids.add(json.loads(line)["run"])
        if len(ids) != 1:
            raise ValueError("missing or conflicting run id")
        run = ids.pop()
    if not isinstance(run, str) or not re.fullmatch("[a-f0-9]{32}", run):
        raise ValueError("invalid run id")
    return run


def identity(pid):
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return None if fields[0] in ("Z", "X") else fields[19]
    except FileNotFoundError:
        return None


def phase(first, final, published, producer, delivery, paused, early_ok, full_ok):
    if full_ok:
        return "verified"
    if paused and (first or final):
        raise RuntimeError("input ready but paused; check intent before resuming")
    if not final and not producer:
        raise RuntimeError("producer exited before publishing final input")
    if not published and not delivery:
        raise RuntimeError("delivery exited before snapshot publication")
    if final:
        return "await_full_receipt" if published else "await_publication"
    if first and not early_ok:
        return "await_first_receipt"
    return "collecting" if early_ok else "await_first_input"


def monitor(a):
    import flow
    run = parse_run(a.start.read_text())
    path = flow.RUNS / run
    flow.load(path)
    producers = {pid: identity(pid) for pid in (a.producer, a.delivery)}
    def alive(pid):
        return producers[pid] is not None and identity(pid) == producers[pid]
    last = None
    while True:
        now = time.time()
        manifest = path / ".snapshots" / a.snapshot / "manifest.json"
        grant = path / ".host-profile.json"
        profile = json.loads(grant.read_text())["profile"] if grant.exists() else {}
        def key(spec):
            return flow.digest(spec["files"]) if spec else None
        first = key(profile.get("research"))
        final = key(json.loads(manifest.read_text())["spec"]) if manifest.exists() else None
        done = set()
        for file in (path / ".research").glob("*/receipt.json"):
            doc = json.loads(file.read_text())
            if doc["status"] == "ok":
                done.add(doc["snapshot"])
        state = phase(a.progress.exists(), a.final.exists(), bool(final),
                      alive(a.producer), alive(a.delivery), flow.paused(path),
                      first in done, final in done)
        if state != last:
            print(time.strftime("%F %T"), run, state, flush=True)
            last, since = state, now
        if state == "verified":
            return
        if profile and now >= profile["deadline"] - 300:
            raise RuntimeError("less than five minutes left on grant")
        if state == "collecting":
            since = a.progress.stat().st_mtime
        if now - since > a.timeout:
            raise RuntimeError(f"no progress in {state}")
        time.sleep(10)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("start", "progress", "final"):
        p.add_argument("--" + name, required=True, type=Path)
    for name in ("producer", "delivery"):
        p.add_argument("--" + name, required=True, type=int)
    p.add_argument("--snapshot", default="full", type=lambda s: s if re.fullmatch(r"[\w-]+", s) else p.error("bad snapshot"))
    p.add_argument("--timeout", type=int, default=600)
    monitor(p.parse_args())
