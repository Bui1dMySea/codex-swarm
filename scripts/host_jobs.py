"""Opt-in local recipes for Astra. Only the operator can install a run manifest."""

import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import sandbox
import subprocess
import sys
import time

NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
PROFILE = ".host-profile.json"
WORK = ".host-jobs"


def checked(file, expected):
    if not file.is_absolute() or file.resolve() != file or not file.is_file():
        raise ValueError("non-canonical recipe path")
    data = file.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("recipe digest mismatch")
    return data


def bind(flow, path, spec):
    import owner
    import project

    with flow.lock(path), flow.gate(path):
        plan, rows = flow.load(path)
        team = plan.get("team", {})
        if (
            team.get("lead") != "astra"
            or not team["auto_decide"]
            or not flow.paused(path)
            or owner.history(path)
            or owner.closure(path)
            or any(row.get("calls") for row in rows.values())
            or (path / PROFILE).exists()
            or (path / WORK).exists()
        ):
            raise ValueError("only a fresh paused autonomous Astra run can be bound")
        if (
            set(spec) - {"research"} != {"deadline", "effort", "jobs"}
            or spec["effort"] not in ("low","medium","high","max")
            or type(spec["deadline"]) is not int
            or spec["deadline"] <= time.time()
            or type(spec["jobs"]) is not dict
            or len(spec["jobs"]) > 64
        ):
            raise ValueError("invalid host profile")
        if spec["effort"] in ("high","max"):
            spec=dict(spec,effort="medium")
        if "research" in spec:
            import research
            research.validate(flow, spec["research"])
        for key, job in spec["jobs"].items():
            if (
                not NAME.fullmatch(key)
                or set(job) - {"options", "requires"}
                != {
                    "script",
                    "pins",
                    "input",
                    "description",
                    "metrics",
                    "seconds",
                    "memory_mb",
                }
                or type(job["seconds"]) is not int
                or not 1 <= job["seconds"] <= 43200
                or type(job["memory_mb"]) is not int
                or not 64 <= job["memory_mb"] <= 98304
                or type(job["metrics"]) is not list
                or not 1 <= len(job["metrics"]) <= 64
                or not all(NAME.fullmatch(m) for m in job["metrics"])
                or not 1 <= len(job["description"]) <= 240
                or job["script"] not in job["pins"]
            ):
                raise ValueError("invalid recipe")
            for file in job.get("requires", []):
                q = Path(file)
                if (
                    not q.is_absolute()
                    or q.name != "receipt.json"
                    or q.resolve() != q
                    or q.parent.parent.name != WORK
                    or not q.is_relative_to(flow.RUNS)
                ):
                    raise ValueError("invalid host dependency")
            options = job.get("options", {})
            if (
                not isinstance(options, dict)
                or len(options) > 24
                or any(
                    not NAME.fullmatch(k)
                    or not isinstance(v, list)
                    or not 1 <= len(v) <= 64
                    or not all(isinstance(x, str) and NAME.fullmatch(x) for x in v)
                    for k, v in options.items()
                )
            ):
                raise ValueError("invalid host options")
            project.safe_text(job["description"])
            for name, digest in job["pins"].items():
                if not Path(name).is_relative_to(flow.ROOT):
                    raise ValueError("recipe outside workspace")
                checked(Path(name), digest)
        if "research" in spec:
            research.matrices(path,spec["research"])
        profile = dict(spec, run=path.name, plan=flow.digest(flow.payload_for(path)))
        flow.save(path / PROFILE, dict(profile=profile, checksum=flow.digest(profile)))


def profile(flow, path):
    file = path / PROFILE
    if file.is_symlink():
        raise ValueError("invalid host profile")
    if not file.exists():
        return None
    doc = json.loads(file.read_text())
    p = doc["profile"]
    if (
        flow.digest(p) != doc["checksum"]
        or p["run"] != path.name
        or p["plan"] != flow.digest(flow.payload_for(path))
    ):
        raise ValueError("mismatched host profile")
    return dict(p,effort="medium") if p["effort"] in ("high","max") else p


def metrics(job, data):
    if (
        type(data) is not dict
        or not data
        or data.keys() - set(job["metrics"])
        or any(
            type(x) not in (int, float) or abs(x) > 1e16 or not math.isfinite(x)
            for x in data.values()
        )
    ):
        raise ValueError("unexpected host metric")
    return data


def menu(path, p):
    jobs, receipts = {}, {}
    for name, job in p["jobs"].items():
        folder = path / WORK / name
        if folder.exists():
            result = folder / "receipt.json"
            receipt = {"status": "unknown"}
            if result.is_file() and not result.is_symlink():
                raw = json.loads(result.read_text())
                if raw.get("status") in (
                    "ok",
                    "failed",
                    "expired",
                    "timeout",
                    "invalid",
                    "changed",
                ):
                    receipt = dict(status=raw["status"])
                    if raw["status"] == "ok":
                        receipt["metrics"] = metrics(job, raw["metrics"])
            receipts[name] = receipt
        elif time.time() < p["deadline"] and all(
            Path(file).is_file()
            and not Path(file).is_symlink()
            and json.loads(Path(file).read_text()).get("status") == "ok"
            for file in job.get("requires", [])
        ):
            jobs[name] = job["description"]
    result = dict(host_jobs=jobs, host_receipts=receipts)
    if "research" in p:
        import research
        result["research"] = research.menu(path,p["research"])
    options = {n: p["jobs"][n]["options"] for n in jobs if p["jobs"][n].get("options")}
    if options:
        result["host_options"] = options
    return result


def validate_options(options, selections):
    if type(selections) is not list or len(selections) > len(options):
        raise ValueError("invalid option count")
    selected = {}
    for token in selections:
        key, sep, value = token.partition("=")
        if not sep or key in selected or value not in options.get(key, []):
            raise ValueError("unapproved option")
        selected[key] = value
    return selected


def select(raw, packet):
    if "host_jobs" not in packet:
        return raw, "", []
    raw = dict(raw)
    choice = raw.pop("host_job")
    if choice != "" and (
        choice not in packet["host_jobs"]
        or raw.get("action") != "wait"
        or raw.get("controls")
        or raw.get("assignments")
        or raw.get("message")
    ):
        raise ValueError("invalid host job decision")
    selections = raw.pop("host_choices") if packet.get("host_options") else []
    validate_options(packet.get("host_options", {}).get(choice, {}), selections)
    return raw, choice, selections


# The adapter is reviewed local code, not a security sandbox for model output.
BOOT = """
import resource,sys,runpy
n=int(sys.argv[1])*1024**2
resource.setrlimit(resource.RLIMIT_AS,(n,n))
resource.setrlimit(resource.RLIMIT_CORE,(0,0))
runpy.run_path('adapter.py',run_name='__main__')
"""


def run(flow, path, plan, rows, name, selections=None, *, shared_clock=None, member=None):
    import owner

    clock = shared_clock or flow.team.ActiveClock(flow, path, plan, rows)
    with flow.gate(path):
        p = profile(flow, path)
        if (
            not p
            or flow.paused(path)
            or owner.closure(path)
            or clock.remaining() <= 0
            or name not in menu(path, p)["host_jobs"]
        ):
            return
        root = path / WORK
        root.mkdir(mode=0o700, exist_ok=True)
        if root.is_symlink():
            raise ValueError("invalid host job directory")
        folder = root / name
        folder.mkdir(mode=0o700)
        job = p["jobs"][name]
        started = time.time()
        if shared_clock is None:
            clock.start()
    receipt = dict(status="changed", started=started)
    if member:
        receipt["member"] = member
    try:
        for source, digest in job["pins"].items():
            data = checked(Path(source), digest)
            if source == job["script"]:
                (folder / "adapter.py").write_bytes(data)
        payload = job["input"]
        if job.get("options"):
            payload = dict(
                payload, choices=validate_options(job["options"], selections or [])
            )
        flow.save(folder / "input.json", payload)
        env = dict(
            PATH="/usr/bin:/bin",
            HOME=str(folder),
            TMPDIR=str(folder),
            CUDA_VISIBLE_DEVICES="",
            OPENBLAS_NUM_THREADS="1",
            OMP_NUM_THREADS="2",
            MKL_NUM_THREADS="2",
            LANG="C.UTF-8",
        )
        import portfolio
        branch=portfolio.assigned(owner.history(path),member or "@astra")
        receipt.update(status="expired",priority=portfolio.priority(branch))
        if branch:
            receipt["branch"]=branch["id"]
        deadline = time.monotonic() + min(clock.remaining(), p["deadline"] - time.time())
        with (
            sandbox.slot(deadline, memory_mb=job["memory_mb"],priority=receipt["priority"]) as slot_fd,
            (folder / "worker.log").open("xb") as log,
            (folder / "input.json").open("rb") as inp,
        ):
            with flow.gate(path):
                seconds = min(
                    p["deadline"] - time.time(), clock.remaining(), job["seconds"]
                )
                if flow.paused(path) or owner.closure(path) or seconds <= 0:
                    return
                receipt.update(status="failed")
                end = time.monotonic() + seconds
                proc = subprocess.Popen(
                    [sys.executable, "-I", "-B", "-c", BOOT, str(job["memory_mb"])],
                    pass_fds=(slot_fd,),
                    stdin=inp,
                    stdout=log,
                    stderr=log,
                    env=env,
                    cwd=folder,
                    start_new_session=True,
                )
            receipt["pid"] = proc.pid
            if not member and (path/".study-state.json").exists():
                import study
                study.started(flow,path,owner.history(path)[-1])
            try:
                while proc.poll() is None:
                    if time.monotonic() >= end or clock.remaining() <= 0:
                        receipt["status"] = "timeout"
                        break
                    if shared_clock is None:
                        clock.checkpoint()
                    try:
                        proc.wait(timeout=min(1, max(0, end - time.monotonic())))
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
            receipt["exit_code"] = proc.returncode
            if proc.returncode or receipt["status"] == "timeout":
                return
        receipt.update(status="invalid")
        file = folder / "metrics.json"
        if file.is_symlink() or not file.is_file() or file.stat().st_size > 8192:
            raise ValueError("missing or excessive metrics")
        receipt.update(status="ok", metrics=metrics(job, json.loads(file.read_text())),
                       run=path.name, job=name, recipe=flow.digest(job),
                       input_version=flow.digest([job["pins"],payload]))
    except (OSError, ValueError, TypeError, OverflowError) as exc:
        print(f"{path.name} {name} host job: {type(exc).__name__}", file=sys.stderr)
    finally:
        if shared_clock is None:
            clock.stop()
        flow.save(folder / "receipt.json", dict(receipt, ended=time.time()))


def register(run: str, manifest: Path):
    """Bind a local JSON manifest exactly once, before --resume."""
    import flow

    if not re.fullmatch("[0-9a-f]{32}", run):
        raise ValueError("invalid run ID")
    bind(flow, flow.RUNS / run, json.loads(manifest.read_text()))
    print(f"{run} host profile installed")


if __name__ == "__main__":
    import typer

    typer.run(register)
