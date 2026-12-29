"""Run approved, reusable research plans from trusted local events."""

import json
import os
from pathlib import Path
import re
import sys
import time

import typer

import flow
import pool
import public_api
import workspace

app = typer.Typer(no_args_is_help=True, help=__doc__)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def location(cwd, name):
    require(
        isinstance(name, str) and re.fullmatch(workspace.NAME, name),
        "invalid workflow name",
    )
    return workspace.directory(cwd) / f"flow-{name}.json"


def define(cwd, name, spec, *, confirm=False):
    cwd = workspace.project(cwd)
    file = location(cwd, name)
    require(
        isinstance(spec, dict) and set(spec) == {"trigger", "steps"},
        "expected trigger and steps",
    )
    trigger = spec["trigger"]
    require(isinstance(trigger, dict), "invalid trigger")
    if trigger.get("type") == "schedule":
        require(
            set(trigger) == {"type", "every_minutes"}
            and type(trigger["every_minutes"]) is int
            and trigger["every_minutes"] > 0,
            "invalid interval",
        )
    elif trigger.get("type") == "event":
        require(
            set(trigger) == {"type", "topic"}
            and isinstance(trigger["topic"], str)
            and re.fullmatch(r"[a-z][a-z0-9_.-]{0,79}", trigger["topic"]),
            "invalid topic",
        )
    else:
        require(trigger == {"type": "manual"}, "unknown trigger")
    steps = spec["steps"]
    require(isinstance(steps, list) and steps, "at least one plan required")
    preview = [
        dict(
            pool.command(cwd, plan, action="dry"),
            title=plan["title"],
            seconds=plan["seconds"],
            max_calls=plan["max_calls"],
        )
        for plan in steps
    ]
    if confirm:
        with workspace.locked(file.parent):
            require(
                not file.exists() and not file.is_symlink(),
                "choose a new name for a revision",
            )
            flow.save(
                file,
                dict(
                    project=str(cwd), created=int(time.time()), spec=spec, enabled=True
                ),
            )
    return dict(name=name, trigger=trigger, steps=preview, registered=confirm)


def load(cwd, name):
    file = location(cwd, name)
    require(not file.is_symlink(), "unexpected workflow link")
    data = json.loads(file.read_text())
    require(data["project"] == str(cwd), "unexpected project")
    return data


def event_key(config, event, now):
    trigger = config["spec"]["trigger"]
    if trigger["type"] == "schedule":
        require(event == {"type": "schedule"}, "expected timer tick")
        slot = (now - config["created"]) // (60 * trigger["every_minutes"])
        return str(slot) if slot >= 1 else None
    require(
        isinstance(event, dict)
        and set(event) == set(trigger) | {"id"}
        and all(event[k] == v for k, v in trigger.items()),
        "unexpected event",
    )
    require(
        isinstance(event["id"], str)
        and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", event["id"]),
        "invalid event id",
    )
    return event["id"]


def dispatch(cwd, name, *, event=None, previous="", execute=False):
    """Reserve one paused run atomically. A duplicate never resumes an old run."""
    cwd = workspace.project(cwd)
    with workspace.locked(workspace.directory(cwd)):
        config = load(cwd, name)
        require(config["enabled"], "workflow disabled")
        plans = config["spec"]["steps"]
        if previous:
            require(
                event is None and re.fullmatch("[a-f0-9]{32}", previous),
                "invalid prior step",
            )
            path = flow.RUNS / previous
            payload = flow.payload_for(path)
            parent = payload["plan"].get("workflow", {})
            require(
                payload["cwd"] == str(cwd)
                and parent.get("name") == name
                and parent.get("run") == previous,
                "unrelated previous run",
            )
            require(not (path / pool.STATE).is_symlink(), "unexpected state link")
            closure = pool.read(path)["closure"]
            require(
                closure.get("terminal") is True and closure.get("action") == "complete",
                "accept the previous step first",
            )
            step = parent["step"] + 1
            key = parent["event"]
        else:
            step = 1
            key = event_key(config, event, int(time.time()))
            if key is None:
                return dict(created=False, due=False)
        require(step <= len(plans), "workflow already finished")
        run = flow.digest([str(cwd), name, key, step])[:32]
        trigger = dict(
            name=name,
            event=key,
            step=step,
            steps=len(plans),
            run=run,
            trigger=config["spec"]["trigger"]["type"],
            previous=previous,
        )
        path = flow.RUNS / run
        if path.exists() or path.is_symlink():
            payload = flow.payload_for(path)
            require(
                payload["cwd"] == str(cwd)
                and payload["plan"].get("workflow") == trigger,
                "run identifier conflict",
            )
            return dict(id=run, created=False, step=step)
        plan = plans[step - 1]
        if execute:
            public_api.preflight(plan)
        pool.command(cwd, plan, action="pause", trigger=trigger)
    # A driver can take hours. Never hold the project lock during execution.
    if execute:
        pool.command(cwd, key=run, action="resume")
    return dict(id=run, created=True, step=step)


@app.command()
def register(name: str, confirm: bool = False):
    """Preview stdin JSON, or approve the pinned workflow with --confirm."""
    workspace.output(define(Path.cwd(), name, json.load(sys.stdin), confirm=confirm))


def workflows(cwd):
    directory = workspace.directory(cwd)
    rows = []
    if directory.exists():
        for entry in os.scandir(directory):
            if entry.name.startswith("flow-") and entry.name.endswith(".json"):
                name = entry.name[5:-5]
                data = load(cwd, name)
                rows.append(
                    dict(
                        name=name,
                        enabled=data["enabled"],
                        trigger=data["spec"]["trigger"],
                        steps=[p["title"] for p in data["spec"]["steps"]],
                    )
                )
    return sorted(rows, key=lambda row: row["name"])


@app.command("list")
def inventory():
    workspace.output(workflows(Path.cwd()))


@app.command()
def disable(name: str):
    """Block new admissions without interrupting existing work."""
    cwd = Path.cwd()
    with workspace.locked(workspace.directory(cwd)):
        config = load(cwd, name)
        flow.save(location(cwd, name), dict(config, enabled=False))
    workspace.output(dict(name=name, enabled=False))


@app.command()
def trigger(name: str, execute: bool = False):
    """Take a trusted event from stdin. Use --execute to run newly admitted work."""
    workspace.output(
        dispatch(Path.cwd(), name, event=json.load(sys.stdin), execute=execute)
    )


@app.command()
def tick(name: str, execute: bool = False):
    """Run via a local timer. Repeated ticks in the same slot coalesce."""
    workspace.output(
        dispatch(Path.cwd(), name, event={"type": "schedule"}, execute=execute)
    )


@app.command()
def advance(name: str, previous: str, execute: bool = False):
    """Create the next step after the previous run has been accepted."""
    workspace.output(dispatch(Path.cwd(), name, previous=previous, execute=execute))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        app()
    except (ValueError, OSError, RuntimeError, KeyError) as exc:
        sys.exit(f"{type(exc).__name__}: {exc}")
