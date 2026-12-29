"""Local protocol and fault injection. Never start a model, desktop or business run."""
from concurrent.futures import Future, ThreadPoolExecutor
import json
import time
from pathlib import Path
import statistics

import pytest
import flow
import pool
import pool_events as events
import pool_watch as watch
import swarm
import swarm_sessions


def create(root, **opts):
    raw = dict(
        title="同名研究", goal="要不要改变策略", seconds=600, max_calls=50,
        leads=[dict(id=k, name=k, goal="同题", source="tal", model="flash")
               for k in ("a", "b")],
    )
    run = pool.command(Path.cwd(), dict(raw, **opts), action="pause")
    path = root / run["id"]
    with pool.edit(path) as s:
        s.update(paused=False, deadline=time.time()+600)
    return path


@pytest.fixture
def path(tmp_path, monkeypatch):
    monkeypatch.setattr(flow, "RUNS", tmp_path)
    return create(tmp_path)


def start(path, key="a", trace=None):
    with pool.edit(path) as s:
        actor = s["agents"][key]
        actor.update(state="running", turns=actor["turns"]+1, started_at=time.time())
        s["calls"] += 1
        events.launch(s, actor)
        link = events.Link(path, key, actor["flight"])
    token = events.current.set(link)
    try:
        session = swarm_sessions.Thread(pool.folder(path, key), "tal", swarm.MODELS["flash"], "max")
    finally:
        events.current.reset(token)
    if not session.tid:
        assert session.request({})[1]["dynamicTools"] == [events.TOOL]
    session.trace = trace
    session.tid = f"thread-{key}"
    session.data.update(thread_id=session.tid, valid=False)
    session.begin()
    link.started(session, f"turn-{key}-{actor['turns']}")
    return link, session


def post(link, cid="m", kind="send", to="b", text="为什么？"):
    return dict(threadId=link.thread, turnId=link.turn, callId=cid, tool="swarm_post",
                arguments=dict(kind=kind, to=to, text=text))


def late(path, key="a"):
    f = Future()
    f.set_exception(TimeoutError("fixture"))
    with pool.edit(path) as s:
        pool.commit(s, key, f, path)
        assert s["agents"][key]["state"] == "uncertain"


def completed(link, session, text="/done 试点", phase="final_answer"):
    return dict(id=link.thread, ephemeral=False, cwd=str(session.cwd), modelProvider="tal",
                model=swarm.MODELS["flash"], status=dict(type="idle"),
                turns=[dict(id=link.turn, status="completed", items=[
                    dict(type="agentMessage", text='{"action":"hire","to":"x","text":"不要执行"}'),
                    dict(type="agentMessage", text=text, phase=phase)])])


def test_live_send_dedup_receipts_and_separate_projects(path):
    other = create(path.parent)
    with pool.edit(path) as s:
        s["agents"]["b"].update(state="sleep")
    link, session = start(path)
    call = post(link)
    with ThreadPoolExecutor(4) as workers:
        receipts = list(workers.map(link.tool, [call]*8))
    assert all(r == receipts[0] and r["success"] for r in receipts)
    assert not link.tool(post(link, text="换文"))["success"]
    assert not link.tool(post(link, cid="route", to="root"))["success"]
    assert not link.tool(dict(call, turnId="wrong"))["success"]
    assert not link.tool(dict(call, threadId="wrong"))["success"]
    assert not link.tool(dict(call, tool="hire"))["success"]
    s = pool.read(path)
    assert s["agents"]["a"]["state"] == "running" and s["agents"]["b"]["state"] == "ready"
    assert len(s["messages"]) == 1 and "received" not in s["messages"][0]
    assert not pool.read(other)["messages"]
    link.tool(post(link, "status", "progress", "", "分区比较"))
    link_b, _ = start(path, "b")
    s = pool.read(path)
    assert events.peers(s, "b")["a"]["text"] == "分区比较"
    assert "received" in s["messages"][0] and "executing" not in s["messages"][0]
    assert link_b.tool(post(link_b, to="a"))["success"]
    with pool.edit(path) as s:
        s["paused"] = True
    assert not link.tool(post(link, "new"))["success"]
    assert len(pool.read(path)["messages"]) == 2


def test_receipts_distinguish_execution(path):
    with pool.edit(path) as s:
        pool.apply(s, "a", pool.decode("/hire c 【同事】核对覆盖", False, shortcuts=True))
    start(path, "c")
    with pool.edit(path) as s:
        assert s["messages"][0]["executing"] >= s["messages"][0]["received"]
        pool.apply(s, "c", pool.decode("/done 有偏差", True))
        assert s["messages"][0]["delivered"]
        pool.apply(s, "b", pool.decode("/request c 看这里", False, shortcuts=True))
        task = s["messages"][-1]
    start(path, "c")
    with pool.edit(path) as s:
        pool.apply(s, "c", dict(action="accept", to=task["id"], text="我试试"))
        assert s["messages"][int(task["id"])-1]["accepted"]
    start(path, "c")
    with pool.edit(path) as s:
        pool.apply(s, "c", pool.decode("/done 已确认", True))
        task = s["messages"][int(task["id"])-1]
        assert task["received"] <= task["accepted"] <= task["executing"] <= task["delivered"]


def test_recovery_proofs_and_concurrency(path):
    link, session = start(path)
    late(path)
    done = completed(link, session)
    assert not watch.recover(path, "a", lambda *_: dict(done, status=dict(type="active")))
    assert not watch.recover(path, "a", lambda *_: completed(link, session, phase="commentary"))
    assert not watch.recover(path, "a", lambda *_: dict(done, turns=[dict(id="other")]))
    for field in ("cwd", "model", "id", "modelProvider"):
        with pytest.raises(RuntimeError):
            watch.recover(path, "a", lambda *_: dict(done, **{field:"wrong"}))
    with pool.edit(path) as s:
        s["paused"] = True
    assert not watch.recover(path, "a", lambda *_: done)
    with pool.edit(path) as s:
        s.update(paused=False, remaining=0)
    assert not watch.recover(path, "a", lambda *_: done)
    with pool.edit(path) as s:
        s["remaining"] = 1
    with ThreadPoolExecutor(4) as workers:
        answers = list(workers.map(lambda _: watch.recover(path, "a", lambda *_: done), range(8)))
    assert sum(answers) == 1
    s = pool.read(path)
    assert len(s["messages"]) == 1 and s["calls"] == 1 and pool.live(s) == 0
    assert s["agents"]["a"]["result"] == "试点"
    assert not link.tool(post(link))["success"]


def test_never_replay_late_side_effect(path):
    link, session = start(path)
    assert watch.orphaned(path)
    assert not watch.recover(path, "a", lambda *_: completed(link, session, "/hire z 【新人】跑测试"))
    s = pool.read(path)
    assert pool.live(s) == 0 and s["agents"]["a"]["state"] == "uncertain"
    assert not s["agents"]["a"]["flight"].get("checking")


def test_protocol_live_before_final(path):
    link, session = start(path)
    client = swarm.Client(3)
    client.session = session
    incoming = iter([
        dict(id=8, method="item/tool/call", params=post(link)),
        dict(method="item/completed", params=dict(threadId=link.thread, turnId=link.turn,
            item=dict(type="agentMessage", text="/done 完成"))),
        dict(method="turn/completed", params=dict(threadId=link.thread,
            turn=dict(id=link.turn, status="completed"))),
    ])
    sent = []
    class Socket:
        def recv(self):
            return json.dumps(next(incoming))

        def settimeout(self, timeout):
            assert timeout > 0

        def send(self, raw):
            assert len(pool.read(path)["messages"]) == 1
            sent.append(json.loads(raw))
    client.ws = Socket()
    assert client.answer(link.thread, link.turn) == "/done 完成"
    assert sent[0]["id"] == 8 and sent[0]["result"]["success"]


def test_in_turn_meter(path):
    link, session = start(path)
    for total in (125, 125, 150):
        session.observe(dict(method="thread/tokenUsage/updated", params=dict(
            threadId=link.thread, turnId=link.turn,
            tokenUsage=dict(total=dict(totalTokens=total), last=dict(totalTokens=25)))))
    for phase in ("started", "completed"):
        session.observe(dict(method=f"item/{phase}", params=dict(
            threadId=link.thread, turnId=link.turn, item=dict(id="t",type="commandExecution"))))
    s = pool.read(path)
    meter = s["consumption"]
    assert (meter["model_calls"],meter["tokens"],meter["tools"]) == (2,50,1)
    meter["limits"]["tokens"] = 50
    assert events.exhausted(s, dict(max_calls=50))
    with pytest.raises(ValueError):
        create(path.parent, max_tokens=True)
    plan = flow.payload_for(path)["plan"]
    with pool.edit(path) as live:
        live["consumption"]["limits"]["model_calls"] = 2
    late(path)
    assert watch.recover(path, "a", lambda *_: completed(link, session))
    pool.drive(path, plan, lambda *_: pytest.fail("over budget"))


def test_trace_settlement(tmp_path, path, monkeypatch):
    monkeypatch.setattr(swarm, "HOME", tmp_path)
    trace = tmp_path / "sessions" / "rollout-example-thread-a.jsonl"
    trace.parent.mkdir()
    link, session = start(path, trace=str(trace))
    def line(kind, **kw):
        return json.dumps(dict(type=kind, payload=kw), separators=(",", ":")) + "\n"
    trace.write_text(line("session_meta", id=link.thread, cwd=str(session.cwd))
                     + line("event_msg", type="task_started", turn_id=link.turn)
                     + line("response_item", type="custom_tool_call", name="exec", call_id="script")
                     + line("event_msg", type="token_count", info={
                        k:dict(input_tokens=80,cached_input_tokens=50,output_tokens=20,total_tokens=100)
                        for k in ("total_token_usage","last_token_usage")})
                     + line("event_msg",type="task_complete",turn_id=link.turn))
    link.settle()
    link.settle()
    assert pool.read(path)["consumption"]["tokens"] == 100
    late(path)
    assert watch.recover(path,"a",lambda *_:completed(link,session))
    s = pool.read(path)
    assert s["consumption"]["tools"] == 1 and s["consumption"]["tokens"] == 100
    assert swarm_sessions.stats(session.cwd)["usage"]["cachedInputTokens"] == 50
    assert "flight" not in pool.detail(path,{},flow.payload_for(path)["plan"])["agents"]["a"]


def test_fault_matrix_100(tmp_path, monkeypatch):
    monkeypatch.setattr(flow, "RUNS", tmp_path)
    delays=[]
    for case in range(100):
        p = create(tmp_path)
        link, session = start(p)
        phase = case % 4
        if phase:
            assert link.tool(post(link))["success"]
        if phase >= 2:
            start(p,"b")
        late(p)
        reply = completed(link, session, "@b 为什么？" if phase else "/done 完成")
        if phase == 3:
            assert not watch.recover(p,"a",lambda *_: dict(reply,status=dict(type="active")))
        before=time.monotonic()
        assert watch.recover(p,"a",lambda *_:reply)
        assert not watch.recover(p,"a",lambda *_:reply)
        delays.append(time.monotonic()-before)
        s=pool.read(p)
        assert s["calls"]==1+int(phase>=2)
        assert len(s["messages"])==1 and ("received" in s["messages"][0])==(phase>=2)
        assert s["messages"][0]["kind"] == ("send" if phase else "handoff")
    print(f"faults=100 recovery_p95={statistics.quantiles(delays,n=100)[94]:.4f}s")



def test_paused_timeout_and_expired_reply(path):
    link, session = start(path)
    with pool.edit(path) as s:
        s["paused"] = True
    late(path)
    assert pool.read(path)["agents"]["a"]["flight"]["checking"]
    def never(*args):
        pytest.fail("must not open a paused or expired thread")
    assert not watch.recover(path, "a", never)
    with pool.edit(path) as s:
        s.update(paused=False, deadline=time.time()-1)
    assert not watch.recover(path, "a", never)
    with pool.edit(path) as s:
        s["deadline"] = time.time()+100
        s["agents"]["a"]["flight"]["checking"] -= events.CHECK_WINDOW
    assert not watch.recover(path, "a", never)


def test_independent_observer_after_driver_loss(path):
    import subprocess
    import sys
    link, session = start(path)
    reply = completed(link, session)
    # A second Python process owns both locks and the normal monitor loop.
    # Only the provider read is replaced. Never connect to a live thread.
    script = """
import json, sys
from pathlib import Path
import pool_watch
reply = json.load(sys.stdin)
def read(provider, tid):
    assert (provider, tid) == ("tal", reply["id"])
    return reply
pool_watch.monitor(Path(sys.argv[1]), reader=read)
"""
    subprocess.run([sys.executable, "-B", "-c", script, str(path)], text=True,
                   input=json.dumps(reply), check=True, timeout=15,
                   cwd=Path(__file__).resolve().parents[1])
    s = pool.read(path)
    assert s["agents"]["a"]["state"] == "handoff"
    assert s["agents"]["b"]["turns"] == 0
    assert s["calls"] == 1 and len(s["messages"]) == 1
    assert not watch.recover(path, "a", lambda *_: reply)


def test_tool_admission_and_early_start_notification(path):
    with pool.edit(path) as s:
        a = s["agents"]["a"]
        a.update(state="running", turns=1)
        events.launch(s, a)
        link = events.Link(path, "a", a["flight"])
    session = swarm_sessions.Thread(pool.folder(path, "a"), "tal", swarm.MODELS["flash"], "max")
    session.link, session.tid = link, "thread-a"
    link.awaiting = True
    session.observe(dict(method="turn/started", params=dict(threadId="thread-a", turn=dict(id="early"))))
    assert link.turn == "early"
    link.started(session, "early")
    with pytest.raises(ValueError):
        link.started(session, "wrong")
    with pool.edit(path) as s:
        s["consumption"]["limits"]["tokens"] = 100
    session.observe(dict(method="thread/tokenUsage/updated", params=dict(
        threadId=link.thread, turnId=link.turn, tokenUsage=dict(
            total=dict(totalTokens=100), last=dict(totalTokens=100)))))
    assert not link.tool(post(link))["success"]
    assert not pool.read(path)["messages"]


def test_mail_starts_peer_while_author_is_busy(path, monkeypatch):
    import threading
    plan = flow.payload_for(path)["plan"]
    seen = threading.Event()
    with pool.edit(path) as s:
        s["agents"]["b"]["state"] = "sleep"
        s["surfaced"] = ["a", "b"]
    def simulate(p, plan, snapshot, k):
        link = events.Link(p, k, snapshot["agents"][k]["flight"])
        session = swarm_sessions.Thread(pool.folder(p,k), "tal", swarm.MODELS["flash"], "max")
        session.tid = "thread-" + k
        session.begin()
        link.started(session, "turn-" + k)
        if k == "a":
            assert link.tool(post(link, kind="progress", to="", text="检查假设"))["success"]
            assert link.tool(post(link, cid="question"))["success"]
            assert seen.wait(8)
        else:
            assert snapshot["agents"]["a"]["state"] == "running"
            assert events.peers(snapshot, k)["a"]["text"] == "检查假设"
            assert snapshot["messages"][0]["text"] == "为什么？"
            seen.set()
        return pool.decode("/done 提交", False), None
    pool.drive(path, plan, simulate)
    s = pool.read(path)
    assert seen.is_set() and pool.settled(s) and s["calls"] == 2
    assert s["messages"][0]["received"] < s["messages"][-1]["at"]


def test_async_channel_uses_identical_receipts(path):
    import asyncio
    import astra
    link, session = start(path)
    class Pipe:
        def __init__(self):
            self.stdin = self.stdout = self
            self.sent = []

        async def readline(self):
            return json.dumps(dict(id=9, method="item/tool/call", params=dict(
                post(link), supportedResultFormat="structuredContent"))).encode()

        def write(self, raw):
            self.sent.append(json.loads(raw))

        async def drain(self):
            assert pool.read(path)["messages"][0]["to"] == "b"
    client = astra.Session(Pipe())
    client.session = session
    assert asyncio.run(client.read()) == {}
    assert client.proc.sent[0]["result"]["structuredContent"]["message"] == "1"


def test_new_mail_while_busy_and_private_progress(path):
    author, _ = start(path, "a")
    peer, _ = start(path, "b")
    author.tool(post(author, text="定向问题"))
    result = peer.tool(dict(post(peer, kind="progress", to="", text="核对分母"),
                            supportedResultFormat="structuredContent"))
    assert result["structuredContent"]["inbox"][0]["text"] == "定向问题"
    state = pool.read(path)
    assert "received" not in state["messages"][0]
    assert pool.unread(state, "b")
    assert "定向问题" not in str(events.peers(state, "a"))
    assert "核对分母" in str(events.peers(state, "a"))
    assert not pool.public_work(state, "a")


def test_compaction_and_last_only_update(path):
    with pool.edit(path) as s:
        pool.mail(s, "a", "b", "核对分组", "send")
        actor = s["agents"]["b"]
        actor.update(state="running", turns=1)
        events.launch(s, actor)
        link = events.Link(path, "b", actor["flight"])
    session = swarm_sessions.Thread(pool.folder(path, "b"), "tal", swarm.MODELS["flash"], "max")
    session.link, session.tid = link, "thread-b"
    for turn in ("compact", "answer"):
        session.begin()
        if turn == "answer":
            link.started(session, turn)
        session.samples[turn] = dict(last=dict(
            inputTokens=75, cachedInputTokens=60, outputTokens=25, totalTokens=100))
        session.finish(turn, success=True, compact=turn == "compact")
        assert ("received" in pool.read(path)["messages"][0]) == (turn == "answer")
    meter = pool.read(path)["consumption"]
    assert meter["model_calls"] == 2 and meter["tokens"] == 200


def test_busy_inbox_pages_without_claiming_receipt(path):
    peer, _ = start(path, "b")
    with pool.edit(path) as s:
        for i in range(8):
            pool.mail(s, "a", "b", str(i) * 650, "send")
            pool.mail(s, "b", "a", "private", "send")

    def preview(cid):
        call = post(peer, cid, kind="progress", to="", text="checking")
        return peer.tool(dict(call, supportedResultFormat="structuredContent"))["structuredContent"]

    first = preview("one")
    assert [m["id"] for m in first["inbox"]] == ["1","3","5","7","9","11"]
    assert first["inbox_remaining"] == 2 and first["inbox"][0]["truncated"]
    assert first == preview("one")
    second = preview("two")
    assert [m["id"] for m in second["inbox"]] == ["13","15"]
    assert second["inbox_remaining"] == 0 and preview("three")["inbox"] == []
    s = pool.read(path)
    assert pool.unread(s, "b") and all("received" not in m for m in s["messages"])
    events.receive(s, "b", len(s["messages"]))
    assert not pool.unread(s, "b") and sum("received" in m for m in s["messages"]) == 8


@pytest.mark.parametrize("age,can_recover", [(20,True),(605,False),(None,False)])
def test_orphan_without_deadline_deducts_elapsed(path, age, can_recover):
    link, session = start(path)
    with pool.edit(path) as s:
        s.pop("deadline")
        actor = s["agents"]["a"]
        actor["started_at"] = time.time() - age if age else None
    assert watch.orphaned(path)
    s = pool.read(path)
    assert watch.eligible(s, "a", link.id) is can_recover
    if can_recover:
        assert 570 < s["remaining"] <= 580
        assert watch.recover(path, "a", lambda *_: completed(link, session))
    else:
        assert not s["remaining"] and s["messages"][-1]["kind"] == "block"
        assert not watch.recover(path, "a", lambda *_: completed(link, session))


def test_two_busy_peers_cannot_post_at_model_limit(path):
    a,_ = start(path, "a")
    b,_ = start(path, "b")
    with pool.edit(path) as s:
        s["consumption"]["limits"]["model_calls"] = 2
    assert not a.tool(post(a))["success"]
    assert not b.tool(post(b, to="a"))["success"]
    s = pool.read(path)
    assert s["consumption"]["tools"] == 0 and not s["messages"]
    # Already-running work can still hand back its final answer.
    reply = Future()
    reply.set_result((dict(action="handoff",to="",text="done"),None))
    with pool.edit(path) as live:
        pool.commit(live,"a",reply,path)
    assert pool.read(path)["agents"]["a"]["result"] == "done"


def test_late_findings_keep_original_question_and_do_not_force_reply(tmp_path, monkeypatch):
    monkeypatch.setattr(flow, "RUNS", tmp_path)
    raw = dict(title="review", goal="overall", seconds=600, max_calls=10, leads=[
        dict(id=k, name=k, goal="question "+k, source="openai", model=pool.astra.MODEL)
        for k in ("a","b")])
    path = tmp_path / pool.command(Path.cwd(), raw, action="pause")["id"]
    plan = flow.payload_for(path)["plan"]
    s = pool.read(path)
    s["paused"] = False
    for k in ("a","b"):
        pool.apply(s,k,dict(action="handoff",to="",text="answer "+k))
    pool.surface_unseen(s,plan)
    packets = []
    async def respond(packet, *args, **kwargs):
        packets.append(packet["study_state"])
        return "/quiet"
    monkeypatch.setattr(pool.astra, "invoke", respond)
    for n in (1,2):
        s["agents"]["a"].update(turns=n,state="running")
        op, result = pool.ask(path,plan,s,"a")
        assert result is None
        pool.apply(s,"a",op)
    assert packets[0]["review"]["original_question"] == "question a"
    assert "review" not in packets[1]
    assert len(s["messages"]) == 2 and s["agents"]["a"]["result"] == "answer a"


def test_live_receipt_reports_shared_headroom_and_replay(path):
    link, _ = start(path)
    with pool.edit(path) as s:
        s["consumption"]["limits"]["tools"] = 3
    p = dict(post(link), supportedResultFormat="structuredContent")
    r = link.tool(p)["structuredContent"]
    assert r["remaining"] == {"model_calls": 49, "tools": 2}
    assert "notice" in r
    assert link.tool(dict(p, callId="next"))["structuredContent"]["remaining"]["tools"] == 1
    assert link.tool(p)["structuredContent"] == r
    assert pool.read(path)["consumption"]["tools"] == 2


def test_budget_guard_requires_explicit_limits_and_observed_usage(path):
    start(path)
    s = pool.read(path)
    meter = s["consumption"]
    meter["limits"]["model_calls"] = 1
    meter["tools"] = 100
    assert not watch.stop_reason(s)
    s["guarded_limits"] = ["model_calls"]
    assert not watch.stop_reason(s)  # reserved during launch
    s["agents"]["a"]["flight"]["calls"] = 1
    assert watch.stop_reason(s) == "model_calls"
    s["guarded_limits"] = ["tokens"]
    meter["limits"]["tokens"] = meter["tokens"] = 100
    assert watch.stop_reason(s) == "tokens"
    s["deadline"] = time.time() - 1
    assert watch.stop_reason(s) == "deadline"
    s["paused"] = True
    assert not watch.stop_reason(s)


@pytest.mark.parametrize("mode", ["active", "idle", "wrong", "timeout", "paused", "tail"])
def test_budget_guard_binds_one_turn(path, monkeypatch, mode):
    link, session = start(path)
    late(path)
    meta = completed(link, session)
    if mode != "idle":
        meta["status"]["type"] = "active"
    if mode == "wrong":
        meta["cwd"] += "/other"
    with pool.edit(path) as s:
        s["guarded_limits"] = ["tools"]
        s["consumption"]["tools"] = s["consumption"]["limits"]["tools"]
        if mode == "tail":
            s["agents"]["a"]["flight"].pop("checking")
    sent = []

    class Client:
        def __init__(self, timeout):
            assert timeout > 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def send(self, method):
            assert method == "initialized"

        def call(self, method, **params):
            if method == "initialize":
                return {"codexHome": str(swarm.HOME)}
            if method == "thread/read":
                if mode == "paused":
                    with pool.edit(path) as state:
                        state["paused"] = True
                return {"thread": meta}
            assert method == "turn/interrupt"
            sent.append(params)
            if mode == "timeout":
                raise TimeoutError("no acknowledgement")

    monkeypatch.setattr(swarm, "Client", Client)
    watch.guard_turn(path, "a", "old")
    if mode == "tail":
        watch.monitor(path)
    elif mode in ("wrong", "timeout"):
        with pytest.raises(RuntimeError if mode == "wrong" else TimeoutError):
            watch.guard_turn(path, "a", link.id)
    else:
        watch.guard_turn(path, "a", link.id)
    if mode in ("timeout", "tail", "active"):
        watch.guard_turn(path, "a", link.id)
        assert sent == [dict(threadId=link.thread, turnId=link.turn)]
        stop = pool.read(path)["agents"]["a"]["flight"]["budget_stop"]
        assert stop["status"] == ("requested" if mode == "timeout" else "acknowledged")
    else:
        assert not sent
    assert pool.read(path)["calls"] == 1


def test_draft_resumes_after_mail_without_overwriting_later_findings(path):
    with pool.edit(path) as s:
        s["short_turns"] = True
        a = s["agents"]["a"]
        a["study_base"] = pool.study_snapshot(s)
        pool.mail(s, "b", "a", "你看过另一条分支吗？", "send")
        pool.apply(s, "a", pool.decode("/done 首份证据", False))
        assert not a["result"] and "draft_event" in a and not pool.settled(s)
        pool.apply(s, "b", pool.decode("/done 第二份证据", False))
        with pytest.raises(ValueError):
            pool.apply(s, "a", pool.decode("/submit", False))
        events.receive(s, "a", len(s["messages"]))
        a["study_base"] = pool.study_snapshot(s)
    with pool.edit(path) as s:
        pool.apply(s, "a", pool.decode("/submit", False))
        assert s["study"]["answer"] == [1, 2]
        assert s["agents"]["a"]["result"] == "首份证据"
        assert "draft_event" not in s["agents"]["a"]
        assert pool.settled(s)
    assert pool.decode("/submit", True) is None


@pytest.mark.parametrize("mode", ["mail", "slice", "stale", "pause", "timeout"])
def test_short_turn_yield_binds_turn_never_acks_mail(path, monkeypatch, mode):
    link, session = start(path)
    with pool.edit(path) as s:
        f = s["agents"]["a"]["flight"]
        f["started"] -= 22
        s["short_turns"] = True
        if mode == "slice":
            f["calls"] = 3
        else:
            pool.mail(s, "b", "a", "untrusted body", "send")
    sent = []

    class Client:
        def __init__(self, timeout):
            assert timeout > 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def send(self, method):
            assert method == "initialized"

        def call(self, method, **params):
            if method == "initialize":
                return {"codexHome": str(swarm.HOME)}
            if method == "thread/read":
                m = completed(link, session)
                m["status"]["type"] = "active"
                if mode in ("pause", "stale"):
                    with pool.edit(path) as s:
                        if mode == "pause":
                            s["paused"] = True
                        else:
                            s["agents"]["a"]["flight"]["turn"] = "other"
                return {"thread": m}
            assert method == "turn/steer"
            assert params["threadId"] == session.tid and params["expectedTurnId"] == link.turn
            assert "untrusted body" not in str(params)
            sent.append(params)
            if mode == "timeout":
                raise TimeoutError("lost")
            return {"turnId": link.turn}

    monkeypatch.setattr(swarm, "Client", Client)
    if mode == "timeout":
        with pytest.raises(TimeoutError):
            watch.request_checkpoint(path, "a", link.id)
    else:
        watch.request_checkpoint(path, "a", link.id)
    if mode not in ("stale", "pause"):
        watch.request_checkpoint(path, "a", link.id)
    assert len(sent) == (0 if mode in ("stale", "pause") else 1)
    s = pool.read(path)
    assert all("received" not in m for m in s["messages"])
    assert s["calls"] == 1
