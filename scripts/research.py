"""Opt-in per-lead CPU lab. Only operator-pinned, shareable inputs enter the jail."""

import hashlib
import json
import os
import sys
from pathlib import Path
import shutil
import subprocess
import time

import native
import project
import sandbox

BASE = ".research"
RULES = """
你负责研究决策与验收。research 非空时，允许在本团队独立 CPU 沙箱执行自行编写的完整 Python 实验。无需主会话中转，按剩余时间自主取证、修改和复验。
操作时 action=wait、host_job=""，其他派工、消息、controls 和 host_choices 全空，python 填完整 Python 源码。其他动作 python 为空字符串。禁止 shell、网络、访问宿主或提权。research.files 是 /work 下可读取的授权文件，read_text 或 import 即可。可用 numpy、torch（CPU 单线程），仅可写预建的 artifact.bin（至多64MiB）。上轮完整日志 prior.log、上轮源码 previous.py、最近成功保存的权重 previous.bin 可读取。用 print 输出简短指标、诊断和复验结果，末尾 6000 字可见，禁止输出敏感数据。失败看 traceback 改方案，未知回执不要重发。交接时列明实验号、基线、失败反例与边界。有 member_lab 时优先让成员完成实验与交叉复验。
"""


def validate(flow, spec):
    from host_jobs import checked

    if (
        not isinstance(spec, dict)
        or set(spec) != {"seconds", "files"}
        or type(spec["seconds"]) is not int
        or not 1 <= spec["seconds"] <= 600
    ):
        raise ValueError("invalid research budget")
    files = spec["files"]
    if type(files) != dict or len(files) > 100:
        raise ValueError("invalid research inputs")
    total = 0
    matrix_bytes = 0
    for name, entry in files.items():
        matrix = name.endswith(".npy")
        project.safe_name(name[:-4] + ".txt" if matrix else name)
        if matrix and ("/" in name or len(name) <= 4):
            raise ValueError("matrix must have a flat name")
        if name.split("/")[0] in (
            "experiment.py",
            "artifact.bin",
            "previous.py",
            "previous.bin",
            "prior.log",
        ) or set(entry) != {"path", "sha256"}:
            raise ValueError("invalid lab filename")
        p = Path(entry["path"])
        if matrix:
            matrix_bytes += p.stat().st_size
            if (
                not p.is_relative_to(flow.ROOT)
                or p.resolve() != p
                or not p.is_file()
                or matrix_bytes > 4 * 1024**3
                or not isinstance(entry["sha256"], str)
                or len(entry["sha256"]) != 64
            ):
                raise ValueError("invalid matrix scope")
            continue
        if not p.is_relative_to(flow.ROOT) or p.stat().st_size > project.MAX_FILE:
            raise ValueError("invalid research path")
        data = checked(p, entry["sha256"])
        project.safe_text(data.decode())
        total += len(data)
    if total > project.MAX_BYTES:
        raise ValueError("research input too large")


def records(path):
    return sorted((path / BASE).glob("[0-9]*"))


def receipt(folder):
    f = folder / "receipt.json"
    return (
        json.loads(f.read_text())
        if f.is_file()
        else dict(status="unknown", id=folder.name)
    )


def menu(path, spec):
    folders = records(path)
    return dict(
        files=list(spec["files"]),
        seconds=spec["seconds"],
        experiments=len(folders),
        last=receipt(folders[-1]) if folders else None,
    )


def matrices(path, spec):
    """Freeze shareable numeric arrays once. Never link the live source into a jail."""
    out = {}
    for name, e in spec["files"].items():
        if not name.endswith(".npy"):
            continue
        import numpy as np

        vault = path / ".research-inputs"
        vault.mkdir(mode=0o700, exist_ok=True)
        target = vault / name
        if not target.exists():
            shutil.copyfile(e["path"], target)
            target.chmod(0o444)
        with target.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != e["sha256"]:
                raise ValueError("matrix digest mismatch")
        a = np.load(target, mmap_mode="r", allow_pickle=False)
        if (
            not isinstance(a, np.memmap)
            or a.dtype.kind not in "biuf"
            or a.offset + a.nbytes != target.stat().st_size
        ):
            raise ValueError("expected numeric npy only")
        out[name] = target
    return out


def bootstrap_mode(files, arrays=None):
    """Select trusted preloads only. Never import guest modules on the host."""
    import ast

    mode = "numpy" if arrays else "stdlib"
    for name, code in files.items():
        if not name.endswith(".py"):
            continue
        # Bound host parser depth even for a short but pathological operator chain.
        # The conservative fallback does not execute the script on the host.
        if len(code) > 128_000 or sum(not ch.isalnum() and not ch.isspace() for ch in code) > 1500:
            return "torch"
        try:
            tree = ast.parse(code)
        except (SyntaxError, ValueError, RecursionError) as exc:
            print(f"bootstrap fallback for {name}: {type(exc).__name__}", file=sys.stderr)
            return "torch"
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id in {"eval", "exec", "__import__", "compile", "globals", "getattr", "builtins", "__builtins__"}:
                return "torch"
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            else:
                continue
            for module in names:
                top = module.split(".")[0]
                if top == "numpy":
                    mode = "numpy"
                elif top not in {"math", "statistics", "collections", "random", "fractions", "json", "decimal", "itertools", "functools", "operator", "csv", "re", "typing", "pathlib", "time", "__future__"}:
                    return "torch"
    return mode


def execute(folder, files, previous, seconds, arrays=None, *, on_slot=None, priority=1):
    native.check_runtime()
    jail = folder / "root"
    work = jail / "work"
    native.write_files(files, work, True)
    for name, target in (arrays or {}).items():
        os.link(target, work / name, follow_symlinks=False)
    if previous:
        shutil.copyfile(previous, work / "previous.bin")
        (work / "previous.bin").chmod(0o444)
    if (folder / "prior.log").is_file():
        (folder / "prior.log").rename(work / "prior.log")
        (work / "prior.log").chmod(0o444)
    artifact = work / "artifact.bin"
    artifact.touch()
    artifact.chmod(0o666)
    os.link(native.RUNTIME / "runtime.zip", jail / "runtime.zip", follow_symlinks=False)
    jail.chmod(0o555)
    log = folder / "output.log"
    runtime = bootstrap_mode(files, arrays)
    command = [
        "/usr/bin/unshare",
        "--net",
        "--ipc",
        "--pid",
        "--fork",
        "--kill-child",
        "--",
        str(native.PYTHON),
        "-I",
        "-B",
        "-u",
        str(Path(__file__).with_name("research_guest.py")),
        str(jail),
        runtime,
    ]
    deadline = time.monotonic() + seconds
    with sandbox.slot(deadline, memory_mb=16384,priority=priority) as slot_fd, log.open("xb") as stream:
        if on_slot and not on_slot():
            return dict(status="skipped", output="paused or deadline")
        try:
            proc = subprocess.run(
                command,
                pass_fds=(slot_fd,),
                cwd=folder,
                stdin=subprocess.DEVNULL,
                stdout=stream,
                stderr=subprocess.STDOUT,
                env=dict(
                    LC_ALL="C.UTF-8",
                    OMP_NUM_THREADS="1",
                    OPENBLAS_NUM_THREADS="1",
                    MKL_NUM_THREADS="1",
                    CUDA_VISIBLE_DEVICES="",
                    TMPDIR=str(folder),
                ),
                timeout=max(0, deadline - time.monotonic()),
            )
            status = "ok" if proc.returncode == 0 else "failed"
        except subprocess.TimeoutExpired:
            status = "timeout"
    artifact.chmod(0o400)
    with log.open("rb") as f:
        f.seek(max(0, log.stat().st_size - 24000))
        output = f.read().decode(errors="replace")[-6000:]
    try:
        project.safe_text(output)
    except ValueError:
        output = "[output withheld: invalid or sensitive text]"
    return dict(
        status=status,
        runtime=runtime,
        output=output,
        artifact_bytes=artifact.stat().st_size,
        artifact_sha256=hashlib.sha256(artifact.read_bytes()).hexdigest(),
        source_sha256=hashlib.sha256(files["experiment.py"].encode()).hexdigest(),
    )


def run(flow, path, decision, timer, *, workspace=None):
    import host_jobs

    with flow.gate(path):
        profile = host_jobs.profile(flow, path)
        import lab_snapshot
        vault,spec = lab_snapshot.select(flow,path,decision["python"],profile["research"])
        seconds = min(
            int(timer.remaining()),
            spec["seconds"],
            int(profile["deadline"] - time.time()),
        )
        if flow.paused(path) or seconds < 1:
            return
        validate(flow, spec)
        lab = workspace or path
        folders = records(lab)
        folder = lab / BASE / f"{decision['number']:08d}"
        folder.mkdir(parents=True, exist_ok=False, mode=0o700)
    files = {
        n: host_jobs.checked(Path(e["path"]), e["sha256"]).decode()
        for n, e in spec["files"].items()
        if not n.endswith(".npy")
    }
    files["experiment.py"] = project.safe_text(decision["python"])
    import member_lab
    if (path/member_lab.GRANT).is_file():
        member_lab.sources(path,files,decision["python"])
    folders=[q for q in folders if receipt(q)["status"]!="duplicate" and receipt(q).get("snapshot", flow.digest(profile["research"]["files"])) == flow.digest(spec["files"])]
    if folders and (folders[-1] / "root/work/experiment.py").is_file():
        files["previous.py"] = (folders[-1] / "root/work/experiment.py").read_text()
    prev = next(
        (
            q / "root/work/artifact.bin"
            for q in reversed(folders)
            if receipt(q)["status"] == "ok" and receipt(q)["artifact_bytes"]
        ),
        None,
    )
    if prev and hashlib.sha256(prev.read_bytes()).hexdigest() != receipt(
        prev.parents[2]
    ).get("artifact_sha256"):
        raise ValueError("previous artifact checksum mismatch")
    if folders and (folders[-1] / "output.log").is_file():
        shutil.copyfile(folders[-1] / "output.log", folder / "prior.log")
    start = time.monotonic()
    import portfolio
    actor=workspace.name if workspace else "@astra"
    branch=portfolio.assigned(flow.owner.history(path),actor) if workspace else decision.get("branch")
    ticket={}
    result=None
    if branch:
        ticket,result=portfolio.reserve(flow,path,branch,actor,folder.name,files,flow.digest(spec["files"]),prev,folder/"prior.log")
    seconds = min(seconds, int(timer.remaining()))
    if result is None and (seconds <= 0 or flow.paused(path)):
        result = dict(status="skipped", output="paused or deadline")
    elif result is None:
        arrays = matrices(vault, spec)
        def acquired():
            if flow.paused(path) or timer.remaining() <= 0 or time.time() >= profile["deadline"]:
                return False
            if (path/".study-state.json").exists():
                import study
                snapshot=flow.digest(spec["files"])
                if workspace:
                    study.member_work(flow,path,folder,snapshot)
                else:
                    study.started(flow,path,decision,snapshot)
            return True
        result = execute(folder, files, prev, seconds, arrays, on_slot=acquired,
                         priority=ticket.get("priority",1))
    if ticket:
        result["trial"]=ticket
    result["snapshot"]=flow.digest(spec["files"])
    record = dict(result, id=folder.name, elapsed=time.monotonic() - start, run=path.name,
                  actor=actor, snapshot_name="@base" if vault == path else vault.name)
    flow.save(folder / "receipt.json", record)
    if ticket and result["status"] != "duplicate":
        portfolio.record_result(flow, path, ticket, record)
    if workspace and result["status"] not in ("skipped","duplicate") and (path/".study-state.json").exists():
        import study
        study.member_work(flow,path,folder,result["snapshot"],finished=True)
    member_lab.share(flow,path,folder,workspace.name if workspace else "lead",result)
