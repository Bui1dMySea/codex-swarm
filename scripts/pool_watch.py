"""Observe desktop turns and enforce explicit budgets. Never start or resubmit work."""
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
            "handoff", "finish", "quiet", "submit", "ask", "reply", "send", "note", "focus", "challenge", "evidence",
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


def stop_reason(s):
    """Only new runs with explicit limits opt in. Reserved calls aren't usage yet."""
    if not s.get("guarded_limits") or s["paused"] or s["closure"]:
        return None
    if pool_events.time_left(s) <= 0:
        return "deadline"
    meter = s["consumption"]
    for key in s["guarded_limits"]:
        count = meter[key]
        if key == "model_calls":
            count -= sum(1 for a in s["agents"].values()
                         if a["state"] in ("running", "uncertain") and a.get("flight")
                         and not a["flight"]["calls"])
        if count >= meter["limits"][key]:
            return key
    return None


def guard_turn(path, key, fid):
    """Cancel only the exact metered TAL turn. Never retry an ambiguous interrupt."""
    s = pool.read(path)
    a = s["agents"][key]
    f = a.get("flight", {})
    if (not stop_reason(s) or a["source"] != "tal" or a.get("held")
            or a["state"] not in ("running", "uncertain") or f.get("id") != fid
            or f.get("budget_stop") or not f.get("turn") or f["number"] != a["turns"]):
        return
    session = checkpoint(path, key, a)
    with swarm.Client(5) as c:
        info = c.call("initialize", clientInfo=dict(name="tal_swarm", version="1"),
                      capabilities=dict(experimentalApi=True))
        if info["codexHome"] != str(swarm.HOME):
            raise ValueError("wrong Codex home")
        c.send(method="initialized")
        meta = c.call("thread/read", threadId=session.tid, includeTurns=False)["thread"]
        if meta["status"]["type"] != "active":
            return
        session.verify_identity(meta)
        with pool.edit(path) as live:
            actor = live["agents"][key]
            active = actor.get("flight", {})
            reason = stop_reason(live)
            if (not reason or actor["state"] not in ("running", "uncertain") or actor["held"]
                    or actor["source"] != "tal" or actor["turns"] != f["number"]
                    or active.get("budget_stop") or any(active.get(k) != f[k] for k in
                        ("id", "thread", "turn", "number", "scope", "session_turn"))):
                return
            checkpoint(path, key, actor)
            active["budget_stop"] = dict(reason=reason, at=time.time(), status="requested")
            live["events"].append(dict(actor=key, action="budget_stop", reason=reason,
                                       dispatch=fid, at=time.time()))
        c.call("turn/interrupt", threadId=session.tid, turnId=f["turn"])
        with pool.edit(path) as live:
            active = live["agents"][key].get("flight", {})
            if active.get("id") == fid:
                active["budget_stop"]["status"] = "acknowledged"


def checkpoint_due(s, key, fid):
    """A cooperative yield, never an instruction from another participant."""
    a = s["agents"][key]
    f = a.get("flight", {})
    if (not s.get("short_turns") or a["source"] != "tal" or a["held"]
            or a["state"] != "running" or a.get("testing") or f.get("id") != fid
            or not f.get("turn") or f.get("yield_request") or f["number"] != a["turns"]
            or s["paused"] or s["closure"] or pool_events.time_left(s) < 5 or stop_reason(s)):
        return None
    elapsed = time.time() - f["started"]
    if elapsed >= 15 and pool.unread(s, key):
        return "mail"
    if f["calls"] >= 3 or elapsed >= 90:
        return "slice"
    return None


def request_checkpoint(path, key, fid):
    """Steer once on the original turn. Only a later dispatch confirms inbox delivery."""
    s = pool.read(path)
    if not checkpoint_due(s, key, fid):
        return
    a = s["agents"][key]
    session = checkpoint(path, key, a)
    turn = a["flight"]["turn"]
    with swarm.Client(5) as c:
        info = c.call("initialize", clientInfo=dict(name="tal_swarm", version="1"),
                      capabilities=dict(experimentalApi=True))
        if info["codexHome"] != str(swarm.HOME):
            raise ValueError("wrong Codex home")
        c.send(method="initialized")
        meta = c.call("thread/read", threadId=session.tid, includeTurns=False)["thread"]
        if meta["status"]["type"] != "active":
            return
        session.verify_identity(meta)
        with pool.edit(path) as live:
            reason = checkpoint_due(live, key, fid)
            actor = live["agents"][key]
            if not reason or actor["flight"]["turn"] != turn or checkpoint(path, key, actor).tid != session.tid:
                return
            actor["flight"]["yield_request"] = dict(at=time.time(), reason=reason, status="requested")
            live["events"].append(dict(actor=key, checkpoint="yield_request", reason=reason,
                                       dispatch=fid, at=time.time()))
        text = ("有新的同伴消息，下一轮会提供原文。" if reason == "mail" else "本轮计算已持续一段时间。")
        text += "请现在结束本次回复，别再调用工具。已有结论就 /done 交付；仍需验证可直接返回 /probe 和测试代码，或用一句公开笔记保留阶段发现。后续预算允许时从当前上下文继续。不必回复本提示。"
        reply = c.call("turn/steer", threadId=session.tid, expectedTurnId=turn,
                       input=[dict(type="text", text=text)])
        if reply.get("turnId") != turn:
            raise ValueError("unverified checkpoint acknowledgement")
        with pool.edit(path) as live:
            active = live["agents"][key].get("flight", {})
            if active.get("id") == fid:
                active["yield_request"]["status"] = "acknowledged"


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
        nudges = {}
        while True:
            for fid, job in list(nudges.items()):
                if job.done():
                    del nudges[fid]
                    try:
                        job.result()
                    except Exception as exc:
                        print(fid, "checkpoint unverified", type(exc).__name__, file=sys.stderr, flush=True)
            for fid, (key, job) in list(pending.items()):
                if job.done():
                    del pending[fid]
                    try:
                        if job.result():
                            print(key, "reconciled", flush=True)
                    except Exception as exc:
                        print(key, "cannot verify reply", type(exc).__name__, file=sys.stderr, flush=True)
            s = pool.read(path)
            if s["closure"] or s["paused"]:
                return
            detached = orphaned(path)
            s = pool.read(path)
            # Timed-out turns can outlive both the recovery window and the driver.
            # Continue accounting only. Never reopen the action replay window.
            tails = {k for k, a in s["agents"].items() if s.get("guarded_limits")
                     and a["source"] == "tal" and a["state"] == "uncertain"
                     and a.get("flight", {}).get("turn") and not a["flight"].get("checking")
                     and not a["flight"].get("budget_stop")}
            flights = {k: a["flight"] for k, a in s["agents"].items()
                       if a.get("flight", {}).get("turn")
                       and (a["state"] == "running" or a["flight"].get("checking") or k in tails)}
            checking = [k for k, f in flights.items() if f.get("checking")]
            if stop_reason(s):
                for k, f in flights.items():
                    try:
                        guard_turn(path, k, f["id"])
                    except Exception as exc:
                        print(k, "budget stop unverified", type(exc).__name__, file=sys.stderr, flush=True)
            if pool_events.time_left(s) < 1 or (detached and not checking and not tails):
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
                    if not trace.done and f["id"] not in nudges and checkpoint_due(s, k, f["id"]):
                        nudges[f["id"]] = readers.submit(request_checkpoint, path, k, f["id"])
                    if k in tails and trace.done:
                        tails.discard(k)
                    if k in checking:
                        pending[f["id"]] = (k, readers.submit(recover, path, k, reader, trace))
                except Exception as exc:
                    print(k, "cannot verify turn", type(exc).__name__, file=sys.stderr, flush=True)
            if detached and not checking and not tails:
                return
            time.sleep(1)


if __name__ == "__main__":
    run = sys.argv[1]
    if not re.fullmatch("[0-9a-f]{32}", run):
        raise ValueError("invalid pool ID")
    monitor(flow.RUNS / run)
