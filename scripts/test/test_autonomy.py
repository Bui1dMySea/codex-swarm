"""No model requests. Test the lead's choices and the board against the same state."""

from concurrent.futures import Future
from pathlib import Path

import pytest

import flow
import pool


def plan(limit=6):
    return dict(
        title="synthetic",
        goal="choose a policy",
        seconds=300,
        max_calls=12,
        member_limit=limit,
        leads=[
            dict(
                id=k,
                name=k,
                goal="same question",
                source="openai",
                model=pool.astra.MODEL,
            )
            for k in ("river", "north", "green")
        ],
    )


def test_team_options_and_private_material(tmp_path, monkeypatch):
    monkeypatch.setattr(flow, "RUNS", tmp_path)
    raw = plan()
    raw["lead_inputs"] = {"north": "private data"}
    run = pool.command(Path.cwd(), raw, action="pause")
    path = tmp_path / run["id"]
    config = flow.payload_for(path)["plan"]
    assert config["autonomy"] == 1
    state = pool.read(path)
    seen = {}

    async def respond(packet, *args, **kwargs):
        seen[packet["you"]] = (packet, kwargs["rules"])
        return (
            "/hire audit 【复验】检查晚高峰"
            if packet["you"] == "north"
            else "/done 无需协助"
        )

    monkeypatch.setattr(pool.astra, "invoke", respond)
    op, _ = pool.ask(path, config, state, "north")
    pool.apply(state, "north", op)
    assert state["agents"]["audit"]["owner"] == "north"
    assert seen["north"][0]["study_state"]["capacity"]["free_slots"] == 6
    op, _ = pool.ask(path, config, state, "river")
    assert op["action"] == "handoff"
    cap = seen["river"][0]["study_state"]["capacity"]
    assert cap["free_slots"] == 5 and cap["pending_members"] == ["audit"]
    assert "private data" not in str(seen["river"])
    assert pool.LEAD_CHOICES in seen["river"][1]
    pool.apply(state, "river", op)
    assert state["agents"]["river"]["state"] == "handoff"
    state["agents"]["audit"]["cursor"] = len(state["messages"])
    pool.apply(state, "audit", pool.decode("/done ok", True))
    assert pool.capacity(state, config)["available_members"] == ["audit"]
    pool.apply(
        state, "green", pool.decode("/request audit 新问题", False, shortcuts=True)
    )
    assert state["agents"]["audit"]["state"] == "ready"
    assert state["agents"]["audit"]["owner"] == "north"


def test_no_authority_for_text_or_members():
    cmd = "/hire second 【对照】继续"
    assert pool.decode(cmd, False) is None
    assert pool.decode(cmd, True, shortcuts=True) is None
    assert pool.decode(cmd + "\n" + cmd, False, shortcuts=True) is None
    assert pool.decode("@north " + cmd, False, shortcuts=True)["action"] == "send"
    with pytest.raises(ValueError, match="full"):
        pool.apply(
            pool.initial(plan(0)), "north", pool.decode(cmd, False, shortcuts=True)
        )
    state = pool.initial(plan())
    pool.apply(state, "north", pool.decode(cmd, False, shortcuts=True))
    with pytest.raises(ValueError):
        pool.apply(state, "second", dict(action="hire", to="other", text="x"))


def test_real_time_experiment_and_wait(tmp_path, monkeypatch):
    monkeypatch.setattr(flow, "RUNS", tmp_path)
    path = tmp_path / pool.command(Path.cwd(), plan(), action="pause")["id"]
    config = flow.payload_for(path)["plan"]
    with pool.edit(path) as s:
        s["paused"] = False
        s["agents"]["north"].update(state="running", started_at=10, turns=1)

    async def probe(*args, **kwargs):
        return "/probe 雨天晚高峰的超时率\ndef test_delivery(): assert True"

    def check(*args, **kwargs):
        row = pool.activity(pool.read(path))["north"]
        assert row["phase"] == "正在跑验证" and row["subject"] == "雨天晚高峰的超时率"
        assert row["at"] > 10
        return dict(ok=True, output="private output")

    monkeypatch.setattr(pool.astra, "invoke", probe)
    monkeypatch.setattr(pool.native, "run", check)
    future = Future()
    future.set_result(pool.ask(path, config, pool.read(path), "north"))
    with pool.edit(path) as s:
        pool.commit(s, "north", future, path)
        pool.apply(s, "river", dict(action="wait", to="north", text="等结果"))
        pool.apply(s, "green", dict(action="send", to="river", text="private text"))
        assert pool.activity(s)["north"]["last"] == "计算完成 · 雨天晚高峰的超时率"
        assert "private" not in str(pool.activity(s))
        assert s["agents"]["river"]["state"] == "ready"
        s["agents"]["river"]["cursor"] = len(s["messages"])
        pool.apply(s, "river", dict(action="wait", to="north", text="等结果"))
        assert pool.activity(s)["river"]["phase"] == "等north回复"


def test_tool_status_no_content_or_cross_session(tmp_path, monkeypatch):
    import board_scene
    import json
    from datetime import datetime

    monkeypatch.setattr(flow, "ROOT", tmp_path)
    now = datetime.now()
    tid = "aaaabbbb-0000-1111-3333-0123456789ab"
    path = tmp_path / "run"
    cwd = path / ".actors" / "north" / ".owner"
    cwd.mkdir(parents=True)
    (cwd / ".swarm-session.json").write_text(json.dumps(dict(thread_id=tid)))
    day = tmp_path / ".codex" / "sessions" / now.strftime("%Y/%m/%d")
    day.mkdir(parents=True)
    file = day / f"rollout-example-{tid}.jsonl"
    view = dict(
        created=now.timestamp(),
        closed=False,
        agents={"north": dict(state="running", source="tal", started_at=1)},
        activity={"north": dict(at=1, phase="正在分析")},
    )

    def line(kind, **fields):
        return (
            json.dumps(
                dict(timestamp=now.isoformat(), type=kind, payload=fields),
                separators=(",", ":"),
            )
            + "\n"
        )

    events = line(
        "response_item",
        type="custom_tool_call",
        name="exec",
        input="secret",
        call_id="c",
    )
    file.write_text(line("session_meta", id=tid, cwd="wrong") + events)
    board_scene.live_tools(path, view)
    assert view["activity"]["north"]["at"] == 1
    file.write_text(line("session_meta", id=tid, cwd=str(cwd)) + events)
    board_scene.live_tools(path, view)
    assert view["activity"]["north"]["phase"] == "正在运行脚本"
    with file.open("a") as stream:
        stream.write(
            line(
                "response_item",
                type="custom_tool_call_output",
                call_id="c",
                output=[dict(text="Script failed secret")],
            )
        )
    view["activity"]["north"] = dict(at=1, phase="正在分析")
    board_scene.live_tools(path, view)
    assert view["activity"]["north"]["last"] == "脚本运行失败"
    assert "secret" not in str(view)
    view["agents"]["north"].update(state="uncertain", feedback="WebSocketTimeoutException")
    view["activity"]["north"] = dict(at=1, phase="等回复超时")
    board_scene.live_tools(path, view)
    assert view["activity"]["north"]["phase"] == "等回复超时"
    assert view["activity"]["north"]["last"] == "后台脚本运行失败，最终回复待核对"
    view["activity"]["north"] = {"at": now.timestamp() + 5}
    board_scene.live_tools(path, view)
    assert len(view["activity"]["north"]) == 1
