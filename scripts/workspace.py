"""Project-local, versioned, explicitly published research material."""

import copy
import fcntl
import json
import os
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import typer

import flow

NAME = r"[a-z][a-z0-9_-]{0,39}"
app = typer.Typer(no_args_is_help=True, help=__doc__)


def project(cwd):
    cwd = Path(cwd).resolve(strict=True)
    if not cwd.is_dir() or not cwd.is_relative_to(flow.ROOT):
        raise ValueError("outside workspace")
    return cwd


def directory(cwd):
    base = flow.RUNS.parent / "workspaces"
    directory = base / flow.digest(str(project(cwd)))
    if base.is_symlink() or directory.is_symlink():
        raise ValueError("unexpected project link")
    return directory


@contextmanager
def locked(directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(
        os.open(directory / ".lock", os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600),
        "w",
    ) as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def read(cwd):
    file = directory(cwd) / "library.json"
    if file.is_symlink():
        raise ValueError("unexpected catalog link")
    if not file.exists():
        return {}
    data = json.loads(file.read_text())
    if data["project"] != str(project(cwd)):
        raise ValueError("catalog project mismatch")
    return data["items"]


def save(cwd, items):
    flow.save(
        directory(cwd) / "library.json", dict(project=str(project(cwd)), items=items)
    )


def select(items, refs):
    """Resolve pinned versions in order without exposing mutable catalog objects."""
    if not isinstance(items, dict) or not isinstance(refs, list) or len(refs) > 8:
        raise ValueError("expected up to eight explicit references")
    selected = []
    seen = set()
    for ref in refs:
        match = isinstance(ref, str) and re.fullmatch(rf"({NAME})@([1-9][0-9]*)", ref)
        if not match:
            raise ValueError("expected name@positive-version")
        name, number = match.groups()
        if name in seen:
            raise ValueError("duplicate item in selection")
        seen.add(name)
        versions = items.get(name)
        if not isinstance(versions, list) or not versions:
            raise ValueError(f"unknown item {name}")
        found = None
        kind = None
        for version, item in enumerate(versions, start=1):
            if (
                not isinstance(item, dict)
                or item.get("name") != name
                or type(item.get("version")) is not int
                or item["version"] != version
                or item.get("kind") not in ("template", "artifact")
                or (kind and kind != item["kind"])
                or not isinstance(item.get("text"), str)
                or not item["text"].strip()
                or type(item.get("withdrawn", False)) is not bool
            ):
                raise ValueError("invalid catalog entry")
            kind = item["kind"]
            if version == int(number):
                found = item
        if not found or found.get("withdrawn"):
            raise ValueError(f"missing or withdrawn version {ref}")
        selected.append(copy.deepcopy(found))
    return selected


def source_text(state, actor):
    if not isinstance(state, dict):
        raise ValueError("invalid state")
    if not isinstance(actor, str) or not actor or actor != actor.strip():
        raise ValueError("invalid actor")
    closure = state.get("closure")
    if (
        not isinstance(closure, dict)
        or closure.get("terminal") is not True
        or closure.get("action") != "complete"
    ):
        raise ValueError("run not completed")
    agents = state.get("agents")
    if not isinstance(agents, dict):
        raise ValueError("invalid agents")
    lead = agents.get(actor)
    if not isinstance(lead, dict) or lead.get("owner", "missing") is not None:
        raise ValueError("not a lead")
    result = lead.get("result")
    if not isinstance(result, str) or not result.strip():
        raise ValueError("no delivered result")
    return result


def publish(cwd, name, kind, text, *, previous=0, **source):
    if not re.fullmatch(NAME, name) or kind not in ("template", "artifact"):
        raise ValueError("invalid name or kind")
    if not isinstance(text, str) or not text.strip() or len(text) > 16000:
        raise ValueError("expected 1–16000 characters")
    with locked(directory(cwd)):
        items = read(cwd)
        versions = items.setdefault(name, [])
        if len(versions) != previous or (versions and versions[0]["kind"] != kind):
            raise ValueError("check the latest version and kind before publishing")
        entry = dict(
            name=name,
            kind=kind,
            version=previous + 1,
            text=text,
            at=time.time(),
            digest=flow.digest(text),
            **source,
        )
        versions.append(entry)
        save(cwd, items)
    return entry


def reference(entry):
    return f"{entry['name']}@{entry['version']}"


def summary(entry):
    return {k: v for k, v in entry.items() if k != "text"}


def capture(cwd, run, actor, name, previous=0):
    import pool

    if not re.fullmatch("[a-f0-9]{32}", run):
        raise ValueError("invalid run")
    path = flow.RUNS / run
    payload = flow.payload_for(path)
    if (
        payload["cwd"] != str(project(cwd))
        or actor not in {lead["id"] for lead in payload["plan"].get("leads", [])}
        or (path / pool.STATE).is_symlink()
    ):
        raise ValueError("expected a member-pool run in this project")
    state = pool.read(path)
    text = source_text(state, actor)
    return publish(
        cwd,
        name,
        "artifact",
        text,
        previous=previous,
        run=run,
        actor=actor,
        author=state["agents"][actor]["name"],
        title=payload["plan"]["title"],
    )


def withdraw(cwd, ref, reason):
    if not reason.strip():
        raise ValueError("withdrawal reason required")
    with locked(directory(cwd)):
        items = read(cwd)
        entry = select(items, [ref])[0]
        original = items[entry["name"]][entry["version"] - 1]
        original.update(withdrawn=True, withdrawn_at=time.time(), reason=reason.strip())
        save(cwd, items)
    return original


def snapshot(cwd, plan):
    """Freeze explicit references once at admission. No catalog reads on resume."""
    if "use" not in plan and "teach" not in plan:
        return {}
    items = read(cwd)
    common = select(items, plan.get("use", []))
    targets = plan.get("teach", {})
    if not isinstance(targets, dict) or not targets.keys() <= {
        a["id"] for a in plan["leads"]
    }:
        raise ValueError("unknown teaching recipient")
    teaching = {}
    for who, refs in targets.items():
        chosen = select(items, refs)
        if not chosen or any(x["kind"] != "template" for x in chosen):
            raise ValueError("teach expects template references")
        if {item["name"] for item in chosen} & {item["name"] for item in common}:
            raise ValueError("already shared with all")
        teaching[who] = chosen
    if len(common) + sum(map(len, teaching.values())) > 8:
        raise ValueError("at most 8 selections per task")
    return dict(shared=common, teaching=teaching)


def manifest(material):
    return [
        dict(summary(entry), recipient=target, ref=reference(entry))
        for target, entries in [
            (None, material.get("shared", [])),
            *material.get("teaching", {}).items(),
        ]
        for entry in entries
    ]


def for_actor(material, who):
    return [
        dict(ref=reference(x), kind=x["kind"], text=x["text"])
        for x in material.get("shared", []) + material.get("teaching", {}).get(who, [])
    ]


def output(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


@app.command("list")
def inventory():
    """List versions and provenance in the current project."""
    output([summary(x) for versions in read(Path.cwd()).values() for x in versions])


@app.command()
def show(ref: str):
    """Read a pinned version, e.g. audit@1."""
    output(select(read(Path.cwd()), [ref])[0])


@app.command("publish")
def publish_result(
    run: str, actor: str, name: str, confirm: bool = False, previous: int = 0
):
    """Approve the full final answer of one lead in an accepted run."""
    if not confirm:
        raise ValueError("review the lead's answer and pass --confirm to publish")
    output(summary(capture(Path.cwd(), run, actor, name, previous)))


@app.command("teach")
def teach(name: str, confirm: bool = False, previous: int = 0):
    """Approve a template from stdin. Use --previous N to add a revision."""
    if not confirm:
        raise ValueError("review the teaching text and pass --confirm to publish")
    output(
        summary(
            publish(Path.cwd(), name, "template", sys.stdin.read(), previous=previous)
        )
    )


@app.command("withdraw")
def retract(ref: str, reason: str):
    """Stop future use of an exact version."""
    output(summary(withdraw(Path.cwd(), ref, reason)))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        app()
    except (ValueError, OSError, KeyError) as exc:
        sys.exit(f"{type(exc).__name__}: {exc}")
