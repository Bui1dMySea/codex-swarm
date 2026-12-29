"""Independent observer for desktop pools. No turn/start, steering or resubmission."""
import asyncio
from concurrent.futures import Future, ThreadPoolExecutor
import fcntl
from pathlib import Path
import re
import subprocess
import sys
import time

import astra
import pool_events
import flow
import pool
import swarm
import swarm_sessions


def spawn(path):
    with (path / ".observer.log").open("ab") as log:
        return subprocess.Popen(
            ["nohup", sys.executable, "-B", str(Path(__file__).resolve()), path.name],
            cwd=path, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
        )


async def openai_thread(tid):
    cmd, env = astra.command()
    proc = await asyncio.create_subprocess_exec(
        *cmd, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, limit=8 * 1024 * 1024)
    try:
        async with asyncio.timeout(10):
            client = astra.Session(proc)
            info = await client.call("initialize", clientInfo=dict(name="swarm_owner", version="1"),
                                     capabilities=dict(experimentalApi=True))
            if info["codexHome"] != str(astra.HOME):
                raise ValueError("wrong Codex home")
            await client.send(method="initialized")
            thread = (await client.call("thread/read", threadId=tid, includeTurns=False))["thread"]
            if thread["status"]["type"] in ("idle", "notLoaded"):
                page = await client.call("thread/turns/list", threadId=tid, limit=1,
                                         sortDirection="desc", itemsView="full")
                thread["turns"] = page["data"]
            return thread
    finally:
        proc.stdin.close()
        await asyncio.wait_for(proc.wait(), 5)


def read_thread(provider, tid):
    if provider == "openai":
        return asyncio.run(openai_thread(tid))
    if provider != "tal":
        raise ValueError("not a desktop thread")
    with swarm.Client(10) as c:
        info = c.call("initialize", clientInfo=dict(name="tal_swarm", version="1"),
                      capabilities=dict(experimentalApi=True))
        if info["codexHome"] != str(swarm.HOME):
            raise ValueError("wrong Codex home")
        c.send(method="initialized")
        thread = c.call("thread/read", threadId=tid, includeTurns=False)["thread"]
        if thread["status"]["type"] in ("idle", "notLoaded"):
            page = c.call("thread/turns/list", threadId=tid, limit=1,
                          sortDirection="desc", itemsView="full")
            thread["turns"] = page["data"]
        return thread


def eligible(s, key, fid):
    a = s["agents"].get(key, {})
    f = a.get("flight", {})
    return bool(not s["paused"] and not s["closure"] and not a.get("held") and pool_events.time_left(s) > 0
            and a.get("state") == "uncertain" and f.get("checking") and f.get("id") == fid
            and f.get("number") == a["turns"] and f.get("turn") and f.get("thread"))


def checkpoint(path, key, a):
    f = a["flight"]
    model = swarm.MODELS[a["model"]] if a["source"] == "tal" else a["model"]
    session = swarm_sessions.Thread(pool.folder(path, key), a["source"], model,
                                    f["scope"]["reasoningEffort"])
    if (session.data["scope"] != f["scope"] or session.tid != f["thread"]
            or session.data["turns"] != f["session_turn"]):
        raise ValueError("dispatch checkpoint changed")
    return session


def recover(path, key, reader=read_thread, trace=None):
    s = pool.read(path)
    a = s["agents"][key]
    f = a["flight"]
    if not eligible(s, key, f["id"]) or time.time() - f["checking"] >= pool_events.CHECK_WINDOW:
        return False
    session = checkpoint(path, key, a)
    meta = reader(a["source"], session.tid)
    if meta["status"]["type"] not in ("idle", "notLoaded"):
        return False
    session.verify(meta)
    if not meta.get("turns"):
        return False
    turn = meta["turns"][-1]
    if turn["id"] != f["turn"] or turn["status"] != "completed" or turn.get("error"):
        return False
    if not turn.get("items"):
        return False
    last = turn["items"][-1]
    if (last["type"] != "agentMessage" or last.get("phase") not in (None, "final_answer")
            or not isinstance(last.get("text"), str) or not last["text"].strip()):
        return False
    text = last["text"].strip()
    trace = trace or pool_events.Trace()
    trace.read(dict(f, trace=f.get("trace") or meta.get("path")))
    plan = flow.payload_for(path)["plan"]
    if not plan.get("coordination"):
        return False
    op = pool.decode(text, bool(a["owner"]), shortcuts=bool(plan.get("autonomy")))
    with pool.edit(path) as live:
        if not eligible(live, key, f["id"]) or time.time() - f["checking"] >= pool_events.CHECK_WINDOW:
            return False
        person = live["agents"][key]
        active = person["flight"]
        if active["turn"] != f["turn"] or active["thread"] != session.tid:
            return False
        ck = checkpoint(path, key, person)
        trace.account(live, active)
        if trace.done and trace.total:
            totals = {k: n + trace.total[k] for k, n in active["before"].items()}
            ck.data.update(metered=active["metered"] + 1, usage=totals, last_usage=trace.total)
            if ck.data["turns"] == 1:
                ck.data["first_usage"] = trace.total
            ck.save()
        active.pop("checking")
        live["events"].append(dict(actor=key, at=time.time(), reconciled=f["turn"],
                                   dispatch=f["id"]))
        # Never replay a sandbox, roster or other privileged effect on missing confirmation.
        if not isinstance(op, dict) or op.get("action") not in (
            "handoff", "finish", "quiet", "send", "note", "focus", "challenge", "evidence",
            "request", "propose", "decision", "block", "breakthrough", "wait"
        ):
            active["unapplied"] = text
            person["feedback"] = "迟到的操作需人工核对，未自动执行"
            pool.mail(live, key, person["owner"] or "root", person["feedback"], "block")
            return False
        person.update(state="running", feedback="")
        future = Future()
        future.set_result((op, None))
        pool.commit(live, key, future, path)
        if plan.get("inquiry"):
            pool.yield_for_reply(live, key, time.time())
        return True


def orphaned(path):
    """Claim only interrupted turns, never resume the scheduler or bypass a pause."""
    with (path / ".driver").open("a") as gate:
        try:
            fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        if not any(a["state"] == "running" for a in pool.read(path)["agents"].values()):
            return True
        with pool.edit(path) as s:
            if s["closure"] or s["paused"]:
                return True
            now = time.time()
            if "deadline" not in s:
                # Older snapshots may only carry the remaining budget. Deduct
                # elapsed time conservatively. Never grant a fresh budget on restart.
                starts = [a.get("started_at") for a in s["agents"].values() if a["state"] == "running"]
                known = starts and all(type(t) in (float, int) and 0 < t <= now for t in starts)
                s["deadline"] = min(starts) + s["remaining"] if known else now
            s["remaining"] = max(0, pool_events.time_left(s))
            for k, a in s["agents"].items():
                if a["state"] == "running":
                    a.update(state="uncertain", feedback="调度中断，先核对原回复")
                    if a.get("flight", {}).get("turn") and s["remaining"] >= 1:
                        a["flight"]["checking"] = now
                    else:
                        pool.mail(s, k, a["owner"] or "root", "无法确认原请求，未自动重试", "block")
        return True


def monitor(path, reader=read_thread):
    if not flow.payload_for(path)["plan"].get("coordination"):
        return
    with (path / ".observer").open("a") as gate, ThreadPoolExecutor(max_workers=6) as readers:
        try:
            fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        print("observer started", path.name, flush=True)
        traces = {}
        pending = {}
        while True:
            for fid, (key, job) in list(pending.items()):
                if job.done():
                    del pending[fid]
                    try:
                        if job.result():
                            print(key, "reconciled", flush=True)
                    except Exception as exc:
                        print(key, "cannot verify reply", type(exc).__name__, file=sys.stderr, flush=True)
            s = pool.read(path)
            if s["closure"] or s["paused"] or pool_events.time_left(s) < 1:
                return
            detached = orphaned(path)
            s = pool.read(path)
            flights = {k: a["flight"] for k, a in s["agents"].items()
                       if a.get("flight", {}).get("turn")
                       and (a["state"] == "running" or a["flight"].get("checking"))}
            checking = [k for k, f in flights.items() if f.get("checking")]
            if detached and not checking:
                return
            traces = {f["id"]: traces.get(f["id"]) or pool_events.Trace() for f in flights.values()}
            for k, f in flights.items():
                try:
                    trace = traces[f["id"]]
                    if k in checking and time.time() - f["checking"] >= pool_events.CHECK_WINDOW:
                        with pool.edit(path) as live:
                            if eligible(live, k, f["id"]):
                                actor = live["agents"][k]
                                actor["flight"].pop("checking")
                                actor["feedback"] = "仍未确认最终回复，未重复派工"
                                pool.mail(live, k, actor["owner"] or "root", actor["feedback"], "block")
                        continue
                    if f["id"] in pending:
                        continue
                    trace.read(f)
                    if trace.scripts.difference(f["tools"]) or trace.calls > f["calls"]:
                        with pool.edit(path) as live:
                            active = live["agents"][k].get("flight", {})
                            if not live["closure"] and not live["paused"] and active.get("id") == f["id"]:
                                trace.account(live, active)
                    if k in checking:
                        pending[f["id"]] = (k, readers.submit(recover, path, k, reader, trace))
                except Exception as exc:
                    print(k, "cannot verify turn", type(exc).__name__, file=sys.stderr, flush=True)
            time.sleep(1)


if __name__ == "__main__":
    run = sys.argv[1]
    if not re.fullmatch("[0-9a-f]{32}", run):
        raise ValueError("invalid pool ID")
    monitor(flow.RUNS / run)
