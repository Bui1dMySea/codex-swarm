"""Integration checks for explicit reuse with isolated runs and no model calls."""

from concurrent.futures import ThreadPoolExecutor
import pytest

import flow
import pool
import workspace as library
import workflow


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(flow, "ROOT", tmp_path)
    monkeypatch.setattr(flow, "RUNS", tmp_path / "private" / "runs")
    cwd = tmp_path / "a"
    cwd.mkdir()
    return cwd


def plan(**kwargs):
    return dict(
        title="study",
        goal="synthetic",
        seconds=120,
        max_calls=5,
        leads=[
            dict(id=x, name=x, goal=x, model="flash", source="tal")
            for x in ("writer", "reader")
        ],
        **kwargs,
    )


def accept(cwd, run):
    with pool.edit(flow.RUNS / run) as state:
        for who in state["agents"]:
            pool.apply(
                state, who, dict(action="handoff", to="", text="result of " + who)
            )
    return pool.command(cwd, key=run, action="complete", reason="verified")


def test_explicit_publication_and_scope(project):
    other = project.parent / "b"
    other.mkdir()
    run = pool.command(project, plan(), action="pause")["id"]
    with pytest.raises(ValueError):
        library.capture(project, run, "writer", "proof")
    accept(project, run)
    with pytest.raises(ValueError):
        library.capture(other, run, "writer", "proof")
    first = library.capture(project, run, "writer", "proof")
    assert first["text"] == "result of writer" and first["run"] == run
    assert not library.snapshot(project, plan())
    with pytest.raises(ValueError):
        library.snapshot(other, plan(use=["proof@1"]))
    with pytest.raises(ValueError):
        library.snapshot(project, plan(teach={"writer": ["proof@1"]}))
    with pytest.raises(ValueError):
        pool.command(project, plan(library={"shared": [first]}), action="dry")
    library.publish(project, "test", "template", "before")
    with pytest.raises(ValueError):
        library.publish(project, "test", "template", "stale")
    library.publish(project, "test", "template", "after", previous=1)
    selected = plan(use=["proof@1"], teach={"reader": ["test@1"]})
    second = pool.command(project, selected, action="pause")
    assert [m["recipient"] for m in second["materials"]] == [None, "reader"]
    library.withdraw(project, "test@1", "outdated")
    with pytest.raises(ValueError):
        pool.command(project, selected, action="dry")
    frozen = flow.payload_for(flow.RUNS / second["id"])["plan"]["library"]
    assert library.for_actor(frozen, "reader")[-1]["text"] == "before"
    assert [v["ref"] for v in library.for_actor(frozen, "writer")] == ["proof@1"]
    assert library.select(library.read(project), ["test@2"])[0]["text"] == "after"


@pytest.mark.parametrize(
    "refs",
    [["a"], ["a@0"], ["a@01"], ["a@1", "a@2"], ["a@-1"], ["a@1", "a@1"], "a@1", [None]],
)
def test_invalid_selection(project, refs):
    library.publish(project, "a", "template", "method")
    library.publish(project, "a", "template", "new", previous=1)
    with pytest.raises(ValueError):
        library.snapshot(project, plan(use=refs))


def test_concurrent_events_and_review_gate(project, monkeypatch):
    spec = dict(trigger={"type": "event", "topic": "ready"}, steps=[plan(), plan()])
    assert not workflow.define(project, "audit", spec)["registered"]
    assert not workflow.workflows(project)
    workflow.define(project, "audit", spec, confirm=True)
    with pytest.raises(ValueError):
        workflow.define(project, "audit", spec, confirm=True)
    event = dict(spec["trigger"], id="abc")
    for bad in (
        dict(event, topic="another"),
        dict(event, id="../"),
        dict(event, authorized=True),
        dict(event, steps=[]),
    ):
        with pytest.raises(ValueError):
            workflow.dispatch(project, "audit", event=bad)
    assert not flow.RUNS.exists()
    with ThreadPoolExecutor(max_workers=6) as workers:
        results = list(
            workers.map(
                lambda _: workflow.dispatch(project, "audit", event=event), range(12)
            )
        )
    run = results[0]["id"]
    assert sum(r["created"] for r in results) == 1 and {r["id"] for r in results} == {
        run
    }
    assert not workflow.dispatch(project, "audit", event=event, execute=True)["created"]
    state = pool.read(flow.RUNS / run)
    assert state["paused"] and not state["calls"]
    with pytest.raises(ValueError):
        workflow.dispatch(project, "audit", previous=run)
    accept(project, run)
    step2 = workflow.dispatch(project, "audit", previous=run)
    assert step2["step"] == 2 and step2["id"] != run
    assert not workflow.dispatch(project, "audit", previous=run)["created"]
    assert (
        flow.payload_for(flow.RUNS / step2["id"])["plan"]["workflow"]["previous"] == run
    )
    pool.command(project, key=step2["id"], action="terminate", reason="test")
    with pytest.raises(ValueError, match="accept"):
        workflow.dispatch(project, "audit", previous=step2["id"])


def test_timer_and_revocation(project, monkeypatch):
    library.publish(project, "method", "template", "do")
    spec = dict(
        trigger=dict(type="schedule", every_minutes=3), steps=[plan(use=["method@1"])]
    )
    workflow.define(project, "clock", spec, confirm=True)

    def tick():
        return workflow.dispatch(project, "clock", event={"type": "schedule"})

    start = workflow.load(project, "clock")["created"]
    assert not tick()["due"]
    monkeypatch.setattr(workflow.time, "time", lambda: start + 180)
    assert tick()["created"]
    library.withdraw(project, "method@1", "out of date")
    assert not tick()["created"]
    monkeypatch.setattr(workflow.time, "time", lambda: start + 360)
    with pytest.raises(ValueError, match="withdrawn"):
        tick()


def test_only_new_events_run(project, monkeypatch):
    spec = dict(trigger=dict(type="manual"), steps=[plan()])
    workflow.define(project, "local", spec, confirm=True)
    monkeypatch.chdir(project)
    started = []
    import board

    monkeypatch.setattr(board, "ensure", lambda: None)
    monkeypatch.setattr(pool, "drive", lambda path, plan: started.append(path.name))
    for _ in range(2):
        entry = workflow.dispatch(
            project, "local", event={"type": "manual", "id": "start"}, execute=True
        )
    assert started == [entry["id"]]
    workflow.disable("local")
    with pytest.raises(ValueError, match="disabled"):
        workflow.dispatch(project, "local", event={"type": "manual", "id": "other"})


def test_workflow_hire_and_targeted_teaching(project):
    library.publish(project, "coach", "template", "private assignment")
    library.publish(project, "shared", "template", "team method")
    step = plan(member_limit=6, use=["shared@1"], teach={"writer": ["coach@1"]})
    workflow.define(
        project, "staff", dict(trigger={"type": "manual"}, steps=[step]), confirm=True
    )
    task = workflow.dispatch(project, "staff", event={"type": "manual", "id": "a"})
    path = flow.RUNS / task["id"]
    material = flow.payload_for(path)["plan"]["library"]
    with pool.edit(path) as state:
        for lead in ("writer", "reader"):
            hire = dict(action="hire", to=f"{lead}1", text="【复验】独立测试")
            pool.apply(state, lead, hire)
            member = state["agents"][hire["to"]]
            assert (
                member["owner"],
                member["source"],
                member["model"],
                member["state"],
            ) == (lead, "tal", "flash", "ready")
            assert [
                item["ref"] for item in library.for_actor(material, hire["to"])
            ] == ["shared@1"]
        assert len(library.for_actor(material, "writer")) == 2
        assert len(library.for_actor(material, "reader")) == 1
    paused = pool.initial(plan(member_limit=0))
    with pytest.raises(ValueError, match="roster full"):
        pool.apply(paused, "writer", hire)


def test_scope_and_forged_trigger(project):
    unrelated = project.parent / "b"
    unrelated.mkdir()
    step = plan()
    for cwd in (project, unrelated):
        workflow.define(
            cwd,
            "scope",
            dict(trigger={"type": "manual"}, steps=[step, step]),
            confirm=True,
        )
    event = dict(type="manual", id="a")
    one, two = (
        workflow.dispatch(cwd, "scope", event=event)["id"]
        for cwd in (project, unrelated)
    )
    assert one != two
    accept(project, one)
    with pytest.raises(ValueError, match="unrelated"):
        workflow.dispatch(unrelated, "scope", previous=one)
    with pytest.raises(ValueError, match="invalid trigger"):
        pool.command(project, step, action="pause", trigger=dict(run="../out"))
