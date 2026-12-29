import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
import flow
import pool


def plan():
    return dict(
        title="独立任务",
        goal="对照检查",
        seconds=100,
        max_calls=80,
        leads=[
            dict(id=k, name=k, goal=k, source="tal", model="flash")
            for k in ("first", "second")
        ],
    )


def op(act, to="", text="说明"):
    return dict(action=act, to=to, text=text)


def act(s, k, *args):
    s["agents"][k]["cursor"] = len(s["messages"])
    pool.apply(s, k, op(*args))


@pytest.fixture()
def path(tmp_path, monkeypatch):
    monkeypatch.setattr(flow, "RUNS", tmp_path)
    return tmp_path / pool.command(Path.cwd(), plan(), action="pause")["id"]


def test_concurrent_capacity_and_isolation(path):
    b = path.parent / pool.command(Path.cwd(), plan(), action="pause")["id"]

    def hire(args):
        task, n = args
        try:
            with pool.edit(task) as s:
                act(
                    s,
                    ("first", "second")[n % 2],
                    "hire",
                    ("a" if task == path else "b") + str(n),
                )
            return True
        except ValueError as e:
            assert "full" in str(e)
            return False

    with ThreadPoolExecutor(12) as poolx:
        assert (
            sum(poolx.map(hire, [(task, n) for n in range(52) for task in (path, b)]))
            == 100
        )
    for task in (path, b):
        s = pool.read(task)
        assert pool.live(s) == 50
        assert all(a["model"] == "flash" for a in s["agents"].values())
        other = next(
            m["to"] for m in pool.read(b if task == path else path)["messages"]
        )
        with pytest.raises(ValueError):
            act(s, "first", "send", other)
        k = s["messages"][0]["to"]
        owner = s["agents"][k]["owner"]
        act(s, k, "finish")
        assert pool.live(s) == 50
        with pytest.raises(ValueError):
            act(s, owner, "hire", "extra")
        act(s, owner, "retire", k)
        assert pool.live(s) == 49
        with pytest.raises(ValueError):
            act(s, owner, "hire", k)
        act(s, owner, "hire", "extra")
        assert pool.live(s) == 50


def test_member_rights():
    s = pool.initial(plan())
    act(s, "first", "hire", "a")
    act(s, "second", "hire", "b")
    for x, y in [("a", "root"), ("root", "b")]:
        with pytest.raises(ValueError):
            pool.mail(s, x, y, "bad", "send")
    for who, action, target in (
        ("second", "retire", "a"),
        ("second", "sleep", "a"),
        ("a", "hire", "c"),
        ("a", "handoff", ""),
        ("first", "retire", "second"),
        ("second", "rename", "a"),
    ):
        with pytest.raises(ValueError):
            act(s, who, action, target)
    act(s, "a", "challenge", "second")
    act(s, "a", "propose", "b")
    act(s, "b", "accept", "4")
    act(s, "second", "request", "a")
    n = next(iter(s["requests"]))
    act(s, "a", "decline", n)
    with pytest.raises(ValueError):
        act(s, "second", "resolve", n, "同意")
    act(s, "first", "resolve", n, "继续，有新证据")
    act(s, "a", "finish")
    assert not s["requests"]
    assert {m["to"] for m in s["messages"] if m["kind"] == "finish"} == {
        "first",
        "second",
    }
    act(s, "b", "send", "a")
    assert s["agents"]["a"]["state"] == "ready"
    act(s, "first", "sleep", "a")
    act(s, "b", "send", "a")
    assert s["agents"]["a"]["state"] == "sleep"
    with pytest.raises(ValueError):
        act(s, "first", "retire", "a")
    act(s, "first", "wake", "a")
    act(s, "a", "wait", "b")
    with pytest.raises(ValueError):
        act(s, "b", "wait", "a")


def test_crash_and_concurrency(path):
    with pool.edit(path) as s:
        s["paused"] = False
        s["agents"]["first"]["state"] = "running"
    pool.drive(path, plan(), lambda *args: (op("handoff"), None))
    s = pool.read(path)
    assert (
        s["agents"]["first"]["state"] == "uncertain"
        and s["agents"]["second"]["state"] == "handoff"
    )
    assert s["calls"] == 1
    with pytest.raises(ValueError):
        pool.command(Path.cwd(), key=path.name, action="complete", reason="no")


def test_mail_during_delivery(path):
    with pool.edit(path) as s:
        s["paused"] = False

    def fake(p, pl, s, k):
        if k == "first" and s["agents"][k]["turns"] == 1:
            with pool.edit(p) as other:
                pool.mail(other, "root", k, "补证", "tell")
        return op("handoff"), None

    pool.drive(path, plan(), fake)
    s = pool.read(path)
    assert pool.settled(s) and s["calls"] == 3
    result = pool.command(Path.cwd(), key=path.name, action="complete", reason="复验")
    assert result["closed"] and not result["active"]
    with pytest.raises(ValueError):
        pool.command(Path.cwd(), key=path.name, action="resume")


def test_inflight_and_paused_termination(path):
    s = pool.initial(plan())
    act(s, "first", "hire", "a")
    s["agents"]["a"]["state"] = "running"
    for action in ("sleep", "retire"):
        with pytest.raises(ValueError):
            act(s, "first", action, "a")
    out = pool.command(
        Path.cwd(), key=path.name, action="terminate", reason="明确终止测试"
    )
    assert out["terminated"]


def test_notify_and_scope(tmp_path, monkeypatch):
    import io
    import sys

    monkeypatch.setattr(flow, "RUNS", tmp_path / "runs")
    monkeypatch.setenv("CODEX_THREAD_ID", str(uuid4()))
    p = flow.RUNS / pool.command(Path.cwd(), plan(), action="pause", notify=True)["id"]
    with pytest.raises(ValueError):
        pool.command(Path.cwd().parent, key=p.name, action="status")
    with pool.edit(p) as s:
        s["paused"] = False
        act(s, "first", "hire", "person")
        act(s, "person", "finish")
        act(s, "first", "handoff")
    assert not flow.owner.history(p)
    with pool.edit(p) as s:
        act(s, "second", "handoff")
    with pool.edit(p) as s:
        assert pool.settled(s)
    assert len(flow.owner.history(p)) == 1
    assert len(list((tmp_path / "swarm-wake").glob("*.json"))) == 1
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps(dict(id="no", to="person", text="bad")))
    )
    with pytest.raises(ValueError):
        pool.command(Path.cwd(), key=p.name, action="tell")
    pool.command(Path.cwd(), key=p.name, action="complete", reason="复算")
    assert flow.owner.closure(p)["terminal"]


def test_native_experiment(path):
    result = pool.native.run(
        {"test_probe.py": "def test_aggregate():\n    assert 81+1>10+18\n"},
        ["test_probe.py"],
        path / "probe",
        elastic=True,
    )
    assert result["passed"] == 1 and result["ok"]


def test_disabled_legacy_slot_ceiling(tmp_path, monkeypatch):
    import sandbox
    from contextlib import ExitStack

    monkeypatch.setattr(sandbox, "RUNTIME", tmp_path)
    monkeypatch.setattr(sandbox, "capacity", lambda: 1)
    with ExitStack() as stack:
        slots = [stack.enter_context(sandbox.slot(elastic=True)) for i in range(51)]
        assert len(set(slots)) == 51


def test_unread_handoff_only_after_delivery(path):
    from concurrent.futures import Future

    s = pool.initial(plan())
    act(s, "first", "hire", "new")

    def answer(data):
        f = Future()
        f.set_result((data, None))
        pool.commit(s, "first", f, path)

    answer(op("handoff"))
    assert s["agents"]["first"]["state"] == "wait"
    act(s, "new", "finish")
    assert s["agents"]["first"]["state"] == "ready"
    s["agents"]["first"]["cursor"] = len(s["messages"])
    answer(op("finish"))
    assert s["agents"]["first"]["state"] == "handoff"


def test_distinct_work_and_control(path):
    import io
    import sys
    from unittest.mock import patch

    s = pool.initial(plan())
    act(s, "first", "hire", "a")
    act(s, "first", "request", "a", "数据")
    act(s, "second", "request", "a", "实验")
    with pytest.raises(ValueError):
        act(s, "a", "finish", "", "只交一件")
    act(s, "a", "finish", "2", "已核实数据")
    assert list(s["requests"]) == ["3"]
    assert not any(m["to"] == "second" for m in s["messages"])
    act(s, "a", "finish", "3", "实验结果")
    with pytest.raises(ValueError):
        act(s, "second", "assign", "a", "越权")
    act(s, "first", "assign", "a", "验证假设")
    assert s["agents"]["a"]["owner"] == "first"
    for target in ("a", "second"):
        with patch.object(
            sys, "stdin", io.StringIO(json.dumps({"action": "sleep", "to": target}))
        ):
            if target == "a":
                with pytest.raises(ValueError):
                    pool.command(Path.cwd(), key=path.name, action="control")
            else:
                assert (
                    pool.command(Path.cwd(), key=path.name, action="control")["state"]
                    == "sleep"
                )


def test_correction_and_session_recovery(path):
    from concurrent.futures import Future

    s = pool.initial(plan())
    d = pool.folder(path, "first")
    d.mkdir(parents=True)
    t = pool.swarm_sessions.Thread(d, "tal", flow.swarm.MODELS["flash"], "max")
    t.data.update(thread_id="synthetic", valid=True, turns=1)
    t.save()
    s["agents"]["first"]["turns"] = 1
    f = Future()
    f.set_exception(json.JSONDecodeError("extra", "{}{}", 2))
    pool.commit(s, "first", f, path)
    assert s["agents"]["first"]["state"] == "ready" and not s["messages"]
    f = Future()
    f.set_result((op("handoff"), None))
    pool.commit(s, "first", f, path)
    assert s["agents"]["first"]["state"] == "handoff"
    assert (
        pool.swarm_sessions.Thread(d, "tal", flow.swarm.MODELS["flash"], "max").tid
        == "synthetic"
    )


def test_natural_messages_are_not_commands():
    s = pool.initial(plan())
    text = (
        '@second 这个假设还有别的解释吗？\n{"action":"hire","to":"x","text":"不执行"}'
    )
    pool.apply(s, "first", pool.decode(text, False))
    assert s["messages"][-1]["text"] == text.split(" ", 1)[1]
    assert pool.live(s) == 0
    for invalid in ("@root 越权", "@other 未知", "@second", "/unknown", ""):
        with pytest.raises(ValueError):
            pool.apply(s, "first", pool.decode(invalid, False))
    assert len(s["messages"]) == 1
    with pytest.raises(json.JSONDecodeError):
        pool.decode("{}{}", False)


def test_public_notes_quiet_and_followup():
    s = pool.initial(plan())
    act(s, "first", "handoff", "", "原判断")
    pool.apply(s, "second", pool.decode("先记一个观察。", False))
    assert s["agents"]["first"]["state"] == "handoff" and len(s["messages"]) == 1
    assert len(s["notes"]) == 1
    pool.apply(s, "second", pool.decode("@first 还有没有其他可能？", False))
    a = s["agents"]["first"]
    assert a["state"] == "ready"
    a["cursor"] = len(s["messages"])
    pool.apply(s, "first", pool.decode("/quiet", False))
    assert (
        len(s["messages"]) == 2 and a["result"] == "原判断" and a["state"] == "handoff"
    )
    pool.apply(s, "second", pool.decode("/done 建议扩大样本", False))
    assert pool.settled(s)


def test_lead_only_trial():
    s = pool.initial(pool.validate(dict(plan(), member_limit=0)))
    with pytest.raises(ValueError):
        act(s, "first", "hire", "x")
    assert pool.live(s) == 0
    with pytest.raises(ValueError):
        pool.validate(dict(plan(), member_limit=51))


def test_surface_new_evidence_once_without_fake_mail(path):
    pl = dict(plan(), dialogue=1)
    with pool.edit(path) as s:
        s["paused"] = False

    def fake(p, pl, s, k):
        if s["agents"][k]["turns"] == 1:
            return op("handoff", "", k + "证据"), None
        assert all(n["sender"] != k for n in pool.public_work(s, k))
        return pool.decode("/quiet", False), None

    pool.drive(path, pl, fake)
    s = pool.read(path)
    assert pool.settled(s)
    assert len(s["messages"]) == 2 and all(m["to"] == "root" for m in s["messages"])
    assert s["calls"] == 4 and len(s["surfaced"]) == 2
    pool.drive(path, pl, fake)
    assert pool.read(path)["calls"] == 4


def test_unseen_respects_budget_pause_and_privacy():
    pl = dict(plan(), dialogue=1)
    s = pool.initial(pl)
    act(s, "first", "send", "second", "私信")
    act(s, "first", "handoff", "", "公开发现")
    act(s, "second", "handoff", "", "补充")
    assert [n["text"] for n in pool.public_work(s, "second")] == ["公开发现"]
    for args in (
        {"paused": True},
        {"remaining": 0},
        {"calls": 79},
        {"closure": {"terminal": True}},
    ):
        candidate = dict(s, **args)
        pool.surface_unseen(candidate, pl)
        assert not candidate.get("surfaced")


def test_late_question_reopens_answer():
    s = pool.initial(plan())
    act(s, "first", "note", "", "公开观察")
    with pytest.raises(ValueError):
        act(s, "first", "quiet")
    act(s, "first", "handoff", "", "公开观察")
    assert s["agents"]["first"]["state"] == "handoff"
    pool.apply(s, "second", pool.decode("@first 为什么不能用这个分母？", False))
    assert s["agents"]["first"]["state"] == "ready"
    act(s, "first", "send", "second", "分母不同")
    act(s, "first", "quiet")
    assert len(s["messages"]) == 3 and s["agents"]["first"]["result"] == "公开观察"


def test_lead_inputs_isolated(tmp_path, monkeypatch):
    pl = dict(plan(), openai_effort="low", lead_inputs={"first": "AAA1", "second": "BBB2"})
    for lead in pl["leads"]:
        lead.update(source="openai", model=pool.astra.MODEL, goal="same")
    state = pool.initial(pool.validate(pl))
    seen = {}

    async def capture(packet, *args, **kwargs):
        seen[packet["you"]] = (packet, kwargs)
        return "/done ok"

    monkeypatch.setattr(pool.astra, "invoke", capture)
    for k, other in (("first", "second"), ("second", "first")):
        pool.ask(tmp_path, dict(pl, dialogue=1), state, k)
        packet, kwargs = seen[k]
        assert packet["evidence"] == pl["lead_inputs"][k]
        assert pl["lead_inputs"][other] not in str(seen[k])
        assert kwargs["effort"] == "low"
    for invalid in (dict(openai_effort="high"), dict(lead_inputs={"root": "X"})):
        with pytest.raises(ValueError):
            pool.validate(dict(pl, **invalid))


def test_focus_persists_and_revises_without_direct_mail(path):
    with pool.edit(path) as s:
        for text in ("第一次观察", "另一解释"):
            pool.apply(s, "first", pool.decode("/focus " + text, False))
    state = pool.read(path)
    assert state["agents"]["first"]["focus"] == "另一解释"
    assert [n["text"] for n in pool.public_work(state, "second")] == ["第一次观察", "另一解释"]
    assert not state["messages"] and not state["agents"]["first"]["result"]


def test_reply_window_recovers_and_does_not_require_reply(path):
    with pool.edit(path) as s:
        act(s, "first", "send", "second", "疑问")
        pool.yield_for_reply(s, "first", 100)
    s = pool.read(path)
    pool.release_replies(s, 101)
    assert s["agents"]["first"]["state"] == "wait"
    act(s, "second", "handoff")
    pool.release_replies(s, 102)
    assert s["agents"]["first"]["state"] == "ready"
    assert len(s["messages"]) == 2


def test_reply_window_timeout_hold_and_inflight():
    s = pool.initial(plan())
    a, b = s["agents"].values()
    b.update(state="running", turns=1)
    act(s, "first", "send", "second")
    pool.yield_for_reply(s, "first", 100)
    b.update(state="ready")
    pool.release_replies(s, 101)
    assert a["state"] == "wait"
    pool.release_replies(s, 140)
    assert a["state"] == "ready" and not a["waiting"]
    b.update(held=True, state="sleep")
    act(s, "first", "send", "second")
    pool.yield_for_reply(s, "first", 142)
    assert a["state"] == "ready" and b["state"] == "sleep"


def test_crossing_sends_never_both_wait():
    s = pool.initial(plan())
    for a in s["agents"].values():
        a["state"] = "running"
    for src, dst in [("first", "second"), ("second", "first")]:
        pool.apply(s, src, op("send", dst))
        pool.yield_for_reply(s, src, 100)
    pool.release_replies(s, 101)
    assert all(a["state"] == "ready" for a in s["agents"].values())
    assert len(s["messages"]) == 2


def test_research_mode_default_and_legacy(tmp_path, monkeypatch):
    assert pool.command(tmp_path, plan(), action="dry")["inquiry"] == 1
    assert not pool.command(tmp_path, dict(plan(), research_mode="classic"), action="dry")["inquiry"]
    with pytest.raises(ValueError):
        pool.validate(dict(plan(), research_mode="other"))
    seen = []

    async def capture(packet, *args, **kwargs):
        seen.append((packet, kwargs["rules"]))
        return "/done ok"

    monkeypatch.setattr(pool.astra, "invoke", capture)
    pl = dict(plan(), dialogue=1)
    pl["leads"][0].update(source="openai", model=pool.astra.MODEL)
    s = pool.initial(pl)
    pool.ask(tmp_path, pl, s, "first")
    assert seen[-1][1] == pool.DIALOGUE
    act(s, "first", "focus", "", "什么能改变判断")
    pool.ask(tmp_path, dict(pl, inquiry=1), s, "first")
    assert seen[-1][0]["study_state"]["focus"] == "什么能改变判断"
    assert seen[-1][1] == pool.INQUIRY


def test_independent_delivery_without_chat(path):
    with pool.edit(path) as s:
        s["paused"] = False
    pl = dict(plan(), dialogue=1, inquiry=1)
    def runner(path, plan, s, k):
        return (pool.decode("/quiet" if s["agents"][k]["result"] else "/done 判断", False), None)
    pool.drive(path, pl, runner)
    s = pool.read(path)
    assert pool.settled(s) and all(m["to"] == "root" for m in s["messages"])
    assert len(s["messages"]) == 2 and s["calls"] <= 4


def test_read_opportunity_ends_after_public_note():
    s = pool.initial(plan())
    act(s, "first", "send", "second", "有发现吗")
    pool.yield_for_reply(s, "first", 0)
    s["agents"]["second"]["turns"] += 1
    act(s, "second", "note", "", "反例")
    pool.release_replies(s, 1)
    assert s["agents"]["first"]["state"] == "ready"
    assert len(s["messages"]) == 1


def test_public_probe_reaches_peer_only_when_shared(tmp_path, monkeypatch):
    from concurrent.futures import Future
    pl = dict(plan(), dialogue=1, inquiry=1, awareness=True)
    for lead in pl["leads"]:
        lead.update(source="openai", model=pool.astra.MODEL)
    s = pool.initial(pl)
    seen = []

    async def ask(packet, *args, **kwargs):
        seen.append(packet)
        return "/probe 单位成本\ndef test_x():\n    print('cost=1')" if packet["you"] == "first" else "/done ok"

    monkeypatch.setattr(pool.astra, "invoke", ask)
    monkeypatch.setattr(pool.native, "run", lambda *a, **kw: dict(ok=True, output="--- Captured stdout call ---\ncost=1\n--- Captured stderr call ---\nsecret"))
    f = Future()
    f.set_result(pool.ask(tmp_path, pl, s, "first"))
    pool.commit(s, "first", f, tmp_path)
    pool.ask(tmp_path, pl, s, "second")
    assert seen[-1]["members"]["first"]["research"]["measurement"]["output"] == "cost=1"
    assert "secret" not in str(seen[-1]) and "def test_x" not in str(seen[-1])
    assert not s["messages"]
    assert pool.observation(dict(ok=False, output="--- Captured stdout call ---\nx")) == ""
    assert pool.observation(dict(ok=True, output="log")) == ""
    assert pool.probe("/probe no code") is None


def test_stagger_is_bounded_and_incoming_mail_bypasses():
    s = pool.initial(plan())
    a, b = s["agents"].values()
    b["goal"] = a["goal"]
    assert not pool.stagger(s, "first", 0)
    a.update(turns=1, state="running")
    assert pool.stagger(s, "second", 1)
    assert not pool.stagger(s, "second", 36)
    pool.mail(s, "first", "second", "问题", "send")
    assert not pool.stagger(s, "second", 2)


def test_public_probe_visible_before_same_goal_peer_starts(path):
    pl = dict(plan(), dialogue=1, inquiry=1, awareness=True)
    with pool.edit(path) as s:
        s["paused"] = False
        s["agents"]["second"]["goal"] = s["agents"]["first"]["goal"]

    def run(path, plan, s, k):
        a = s["agents"][k]
        if k == "first" and a["turns"] == 1:
            return (dict(op("experiment", "", "code"), public_topic="全样本"),
                    dict(ok=True, output="--- Captured stdout call ---\nN=42"))
        if k == "second":
            assert a["observed"] == {"first": 1}
        return (pool.decode("/quiet" if a["result"] else "/done 结论", False), None)

    pool.drive(path, pl, run)
    s = pool.read(path)
    assert pool.settled(s)
    assert len(s["notes"]) == 1 and s["notes"][0]["text"] == "全样本\nN=42"
    assert s["events"][0]["actor"] == "first"
    assert not any(m["kind"] == "send" for m in s["messages"])


def test_different_goals_do_not_stagger():
    s = pool.initial(plan())
    assert not pool.stagger(s, "first", 1)
    s["agents"]["first"].update(state="running", turns=1)
    assert not pool.stagger(s, "second", 1)


def test_shared_question_forks_then_reconciles(path):
    with pool.edit(path) as s:
        for a in s["agents"].values():
            a["study_base"] = pool.study_snapshot(s)
        act(s, "first", "focus", "", "最初假设")
        act(s, "second", "focus", "", "另一种解释")
        assert s["study"]["question"] == [1, 2]
    with pool.edit(path) as s:
        s["agents"]["second"]["study_base"] = pool.study_snapshot(s)
        act(s, "second", "focus", "", "可区分两者的实验")
        assert s["study"]["history"][-1]["parents"] == [1, 2]
        assert s["study"]["question"] == [3]
        for a in s["agents"].values():
            a["study_base"] = pool.study_snapshot(s)
        act(s, "first", "handoff", "", "方案 A")
        act(s, "second", "handoff", "", "方案 B")
    s = pool.read(path)
    assert pool.settled(s)
    assert s["study"]["answer"] == [4, 5]
    assert pool.shared_view(s, "first")["question"][0]["text"] == "可区分两者的实验"
    s["agents"]["first"].update(state="ready", study_base=pool.study_snapshot(s))
    act(s, "first", "handoff", "", "修订提案")
    assert s["study"]["answer"] == [6]
    assert s["study"]["history"][-1]["parents"] == [4, 5]
    assert s["messages"][0]["text"] == "方案 A"


def test_study_no_private_content_or_false_revisions(path):
    s = pool.read(path)
    act(s, "first", "hire", "helper", "执行")
    act(s, "second", "send", "first", "私信内容")
    pool.apply(s, "first", op("handoff", "", "无效交付"))
    assert not s["study"]["history"]
    act(s, "second", "handoff", "", "负责人的结果")
    assert "私信内容" not in str(pool.shared_view(s, "second"))
    assert "answer" not in pool.shared_view(s, "helper")
    assert "study" not in pool.initial(dict(plan(), dialogue=1, inquiry=1))
    assert not pool.command(path, dict(plan(), research_mode="classic"), action="dry")["shared_study"]
