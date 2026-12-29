"""Isolated pool/host integration. No GPU, network or SDK requests."""

from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import time
from types import SimpleNamespace

import pytest
import flow
import pool
import pool_events
import pool_jobs
import host_jobs

CODE = """import json, os, sys
from pathlib import Path
assert not os.environ['CUDA_VISIBLE_DEVICES']
assert 'OPENAI_API_KEY' not in os.environ
n = json.load(sys.stdin)['value']
if 'SWARM_CHECKPOINT' in os.environ:
    n += int(Path(os.environ['SWARM_CHECKPOINT']).read_text())
Path('artifact').write_text(str(n))
Path('metrics.json').write_text(json.dumps(dict(value=n)))
print("done", n)
"""


def task(root):
    raw = dict(
        title="isolated",
        goal="test",
        seconds=300,
        max_calls=20,
        leads=[
            dict(id=k, name=k, goal="measure", source="tal", model="flash")
            for k in ("a", "b")
        ],
    )
    created = pool.command(Path.cwd(), raw, action="pause")
    return root / created["id"]


def recipe(script, actor, owner, **more):
    return dict(
        script=str(script),
        pins={str(script): hashlib.sha256(script.read_bytes()).hexdigest()},
        actor=actor,
        owner=owner,
        description="fixture",
        metrics=["value"],
        seconds=30,
        memory_mb=256,
        gpu=None,
        artifact=True,
        input={"value": 2},
        **more,
    )


@pytest.fixture
def profile(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(flow, "ROOT", tmp_path)
    monkeypatch.setattr(flow, "RUNS", tmp_path)
    monkeypatch.setattr(pool_jobs.sandbox, "RUNTIME", tmp_path / "slots")
    file = tmp_path / "measure.py"
    file.write_text(CODE)
    path = task(tmp_path)
    spec = dict(
        deadline=int(time.time()) + 300,
        jobs=dict(
            fit=recipe(file, "a", None), check=recipe(file, "helper", "a", after="fit")
        ),
    )
    return path, spec


def activate(path, spec, owner="a"):
    pool_jobs.bind(path, spec)
    with pool.edit(path) as s:
        s.update(paused=False, deadline=time.time() + 300)
        pool.apply(s, owner, dict(action="hire", to="helper", text="【test】measure"))
        for a in s["agents"].values():
            a.update(state="running", turns=1)
            pool_events.launch(s, a)
            s["calls"] += 1
    return s


def invoke(path, k, command):
    # Replace only the model endpoint. Use the real reply parser, job and commit.
    class Fake:
        def prepare(self):
            self.session = SimpleNamespace(
                tid="test", evidence=lambda packet: (dict(packet, mode="snapshot"), {})
            )

        def __call__(self, prompt, **kwargs):
            packet = json.loads(prompt)
            assert command.split()[1] in packet["study_state"]["host_jobs"]
            return dict(
                provider="tal",
                model=pool.swarm.MODELS["flash"],
                reasoning_effort="max",
                thread="test",
                answer=command,
            )

    @contextmanager
    def conversation(*args, **kwargs):
        yield Fake()

    from unittest.mock import patch

    with patch.object(pool.swarm, "conversation", conversation):
        op, result = pool.ask(path, flow.payload_for(path)["plan"], pool.read(path), k)
    future = Future()
    future.set_result((op, result))
    with pool.edit(path) as s:
        pool.commit(s, k, future, path)
    return result["receipt"]


def test_lead_member_and_checkpoint(profile):
    path, spec = profile
    s = activate(path, spec)
    assert not pool_jobs.menu(path, s, "b")
    assert not pool_jobs.summary(path, s, owner="b")["jobs"]
    assert pool_jobs.summary(path, s, owner="a")["jobs"]["check"]["actor"] == "helper"
    status = pool.command(Path.cwd(), key=path.name, action="status")
    assert status["host_jobs"]["jobs"]["fit"]["status"] == "unused"
    assert "script" not in status["host_jobs"]["jobs"]["fit"]
    assert set(pool_jobs.menu(path, s, "helper")) == {"check"}
    fid = s["agents"]["helper"]["flight"]["id"]
    assert pool_jobs.run(path, "helper", fid, "check")["status"] == "waiting"
    first = invoke(path, "a", "/job fit")
    assert first["status"] == "ok" and first["metrics"]["value"] == 2
    second = invoke(path, "helper", "/job check")
    assert second["metrics"] == {"value": 4} and second["log"].strip() == "done 4"
    assert pool.read(path)["consumption"]["tools"] == 2
    assert pool_jobs.menu(path, pool.read(path), "helper")["check"]["receipt"] == second
    assert second["owner"] == "a"


def test_stale_expired_unauthorized_and_mutated(profile):
    path, spec = profile
    s = activate(path, spec, owner="b")
    fid = s["agents"]["a"]["flight"]["id"]
    for k, f, name in [
        ("a", "stale", "fit"),
        ("a", fid, "../fit"),
        ("helper", fid, "check"),
        ("b", fid, "fit"),
    ]:
        with pytest.raises(ValueError):
            pool_jobs.run(path, k, f, name)
    with pytest.raises(ValueError):
        pool_jobs.bind(path, spec)
    for change in ("paused", "held", "tools", "expired"):
        with pool.edit(path) as live:
            if change == "paused":
                live["paused"] = True
            if change == "held":
                live["agents"]["a"]["held"] = True
            if change == "tools":
                live["consumption"]["tools"] = 20
            if change == "expired":
                live["deadline"] = time.time() - 1
        with pytest.raises(ValueError):
            pool_jobs.run(path, "a", fid, "fit")
        flow.save(path / pool.STATE, s)
    Path(spec["jobs"]["fit"]["script"]).write_text("changed")
    with pytest.raises(ValueError, match="digest"):
        pool_jobs.run(path, "a", fid, "fit")
    assert not (path / host_jobs.WORK).exists()


def test_job_claim_survives_reconnect_and_corrupt_checkpoint(profile):
    path, spec = profile
    s = activate(path, spec)
    fid = s["agents"]["a"]["flight"]["id"]
    with ThreadPoolExecutor(4) as ex:
        results = list(ex.map(lambda _: pool_jobs.run(path, "a", fid, "fit"), range(4)))
    assert len({r["flight"] for r in results}) == 1
    assert pool.read(path)["consumption"]["tools"] == 1
    root = path / host_jobs.WORK
    (root / "fit" / "artifact").write_text("wrong")
    helper = s["agents"]["helper"]["flight"]["id"]
    with pytest.raises(ValueError, match="checkpoint"):
        pool_jobs.run(path, "helper", helper, "check")
    (root / "check").mkdir()
    assert pool_jobs.run(path, "helper", helper, "check") == dict(status="unknown")


def test_busy_device_never_launches(profile, monkeypatch):
    path, spec = profile
    spec["jobs"]["fit"]["gpu"] = 1
    s = activate(path, spec)
    monkeypatch.setattr(
        pool_jobs.subprocess, "check_output", lambda *a, **kw: "GPU-test, 80, 54000"
    )
    assert pool_jobs.run(path, "a", s["agents"]["a"]["flight"]["id"], "fit") == dict(
        status="busy"
    )
    assert not (path / host_jobs.WORK).exists()


def test_profile_not_portable_and_no_silent_retry(profile):
    path, spec = profile
    file = Path(spec["jobs"]["fit"]["script"])
    file.write_text('raise RuntimeError("fixture")')
    spec["jobs"]["fit"] = recipe(file, "a", None)
    spec["jobs"].pop("check")
    s = activate(path, spec)
    other = task(path.parent)
    (other / host_jobs.PROFILE).write_bytes((path / host_jobs.PROFILE).read_bytes())
    with pytest.raises(ValueError, match="mismatched"):
        pool_jobs.menu(other, s, "a")
    row = invoke(path, "a", "/job fit")
    assert row["status"] == "failed"
    assert pool_jobs.run(path, "a", s["agents"]["a"]["flight"]["id"], "fit") == row


def test_explicit_partial_checkpoint_requires_opt_in(profile):
    path, spec = profile
    file = path.parent / "interrupted.py"
    file.write_text(
        "from pathlib import Path\nPath('artifact').write_text('10')\nraise SystemExit(75)"
    )
    spec["jobs"]["fit"] = recipe(file, "a", None)
    spec["jobs"]["resume"] = dict(spec["jobs"]["check"], resume_partial=True)
    s = activate(path, spec)
    row = invoke(path, "a", "/job fit")
    assert row["status"] == "checkpointed" and row["exit_code"] == 75
    fid = s["agents"]["helper"]["flight"]["id"]
    assert pool_jobs.run(path, "helper", fid, "check") == dict(status="waiting")
    assert invoke(path, "helper", "/job resume")["metrics"] == {"value": 12}
