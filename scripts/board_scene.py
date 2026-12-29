"""Read-only view of an existing run. The dispatcher owns all state transitions."""

import json
import os
import re
import sys
from datetime import datetime
from functools import lru_cache

import flow


@lru_cache(maxsize=32)
def _day_files(directory, stamp):
    with os.scandir(directory) as entries:
        return {entry.name[-42:-6]: directory / entry.name for entry in entries
                if entry.name.startswith("rollout-") and entry.name.endswith(".jsonl")
                and not entry.is_symlink()}


@lru_cache(maxsize=256)
def _last_tool(file, stamp, cwd, thread):
    """Bounded local lookup. Only return the tool state and timestamp."""
    with file.open("rb") as stream:
        header = json.loads(stream.readline(1024 * 1024))
        meta = header["payload"]
        if header["type"] != "session_meta" or meta["id"] != thread or meta["cwd"] != str(cwd):
            return None
        offset = stream.tell()
        start = max(offset, stream.seek(0, os.SEEK_END) - 256 * 1024)
        stream.seek(start)
        lines = stream.read(256 * 1024).split(b"\n")[:-1]
    last = result = None
    for line in lines:
        if not line.startswith(b'{"timestamp":') or b'"type":"response_item"' not in line[:100]:
            continue
        if b'"type":"custom_tool_call"' in line[:145]:
            item = json.loads(line)
            if item["payload"].get("name") == "exec":
                last = item
        elif last and b'"type":"custom_tool_call_output"' in line[:145]:
            item = json.loads(line)
            if item["payload"].get("call_id") == last["payload"].get("call_id"):
                output = item["payload"].get("output")
                text = output[0].get("text", "") if isinstance(output, list) and output else ""
                label = ("脚本运行失败" if text.startswith("Script failed") else
                         "脚本运行完成" if text.startswith("Script completed") else "工具已返回")
                last = None
                result = label, datetime.fromisoformat(item["timestamp"]).timestamp()
    if last:
        return "正在运行脚本", datetime.fromisoformat(last["timestamp"]).timestamp()
    return result


def live_tools(path, view):
    """Augment active desktop sessions only. A missing local trace is normal."""
    if view["closed"]:
        return
    for key, agent in view["agents"].items():
        pending = agent["state"] == "uncertain" and agent.get("feedback") == "WebSocketTimeoutException"
        if ((agent["state"] != "running" and not pending) or agent.get("testing") or not agent.get("started_at")
                or agent["source"] not in ("tal", "openai")):
            continue
        cwd = path / ".actors" / key / ".owner"
        try:
            checkpoint = cwd / ".swarm-session.json"
            if cwd.resolve() != cwd or checkpoint.is_symlink():
                continue
            thread = json.loads(checkpoint.read_text()).get("thread_id", "")
            if not re.fullmatch(r"[a-f0-9-]{36}", thread):
                continue
            day = datetime.fromtimestamp(view["created"]).strftime("%Y/%m/%d")
            directory = flow.ROOT / ".codex" / "sessions" / day
            if directory.resolve() != directory:
                continue
            file = _day_files(directory, directory.stat().st_mtime_ns).get(thread)
            if not file or file.is_symlink():
                continue
            tool = _last_tool(file, file.stat().st_mtime_ns, cwd, thread)
            row = view["activity"][key]
            if tool and tool[1] >= max(agent["started_at"], row["at"] or 0):
                if pending:
                    # A tool event cannot confirm delivery of a late model reply.
                    step = "已启动脚本" if tool[0] == "正在运行脚本" else tool[0]
                    row.update(last=f"后台{step}，最终回复待核对", at=tool[1])
                elif tool[0] == "正在运行脚本":
                    row.update(phase=tool[0], at=tool[1])
                else:
                    row.update(last=tool[0], at=tool[1])
        except FileNotFoundError:
            continue  # The first turn may still be starting.
        except (ValueError, KeyError, OSError, TypeError, AttributeError) as exc:
            print(f"tool status {key}: {type(exc).__name__}", file=sys.stderr)


@lru_cache(maxsize=256)
def catalog_state(path, stamp):
    log = flow.owner.history(path)
    action = (flow.owner.closure(path) or {}).get("action")
    added = sum(len(d.get("hires", ())) for d in log if d["action"]=="dispatch")
    return action, added, len(flow.roster.ended(log))


def card(info, path, is_active):
    journal = path / ".decisions.json"
    try:
        stamp = journal.lstat().st_mtime_ns
    except FileNotFoundError:
        # Most direct runs predate the owner decision journal.
        stamp = None
    action, added, removed = catalog_state(path, stamp) if stamp is not None else (None,0,0)
    if added or removed:
        info = dict(info, total=info["total"] + added - (0 if action else removed))
    return dict(
        info,
        closed=bool(action),
        terminated=action == "terminate",
        active=not action and is_active(path),
    )


def member_mode(run, task):
    team = run.get("team", {})
    name = task["id"]
    life = team.get("member_lifetimes", {}).get(name, {}).get("state")
    if run["closure"] or life == "end":
        return "end"
    if task["status"] in ("failed", "uncertain") or life == "expired":
        return "alert"
    if task["status"] == "running":
        return "active" if run["active"] else "alert"
    if life == "sleep" or name in team.get("sleeping", ()):
        return "sleep"
    return "paused" if run["paused"] else "ready"


def lead_mode(run, decisions=()):
    team = run.get("team", {})
    life = team.get("lead_lifetime", {}).get("state")
    action = (team.get("decision") or {}).get("action")
    if run["closure"] or life == "end":
        return "end"
    # Incoming peer mail can invalidate the decision key mid-experiment.
    if not action and run["active"] and decisions:
        action = decisions[-1].get("action")
    if action in ("reviewing", "experiment"):
        return "active" if run["active"] else "alert"
    if life == "expired" or action == "error" or team.get("state") == "budget":
        return "alert"
    if life == "sleep":
        return "sleep"
    return "paused" if run["paused"] else "ready"


def fields(row, keys):
    return {k: row[k] for k in keys.split() if k in row}


def project(run, mail, decisions, dialogue):
    team = run.get("team", {})
    view = fields(run, "id active paused scope collaboration_id title created")
    view.update(
        closed=bool(run["closure"]),
        terminated=(run["closure"] or {}).get("action") == "terminate",
        conclusion=(run["closure"] or {}).get("reason", ""),
        lead_mode=lead_mode(run, decisions),
        team=fields(team, "lead lead_model goal acceptance state slow_replies unread research_status roster"),
        tasks=[],
        decisions=[],
        messages=[],
    )
    membership = {}
    for d in decisions:
        if d["action"] not in ("dispatch", "wait", "handoff"):
            continue
        for h in d.get("hires", []):
            membership[h["id"]] = dict(joined=d["number"], replaces=h["replaces"], template=h["template"])
            if h["replaces"]:
                membership.setdefault(h["replaces"], {})["successor"] = h["id"]
        for n in flow.roster.ended([d]):
            membership.setdefault(n, {}).update(released=d["number"], reason=d.get("reason",""))
    agenda = flow.study.agenda.revisions(decisions)
    if agenda["current"]:
        agenda["discussion"] = flow.study.agenda.notes({t["id"]:t for t in run["tasks"]})
        view["team"]["agenda"] = agenda
    meter_keys = "provider model runtime turns metered usage first_usage last_usage"
    if lead_meter := run.get("sessions", {}).get("@astra"):
        view["team"]["meter"] = fields(lead_meter, meter_keys)
    for task in run["tasks"]:
        item = fields(
            task, "id role status phase brief error task model actual_model effort"
        )
        events = task.get("events") or []
        item["mode"] = member_mode(run, task)
        if meter := run.get("sessions", {}).get(task["id"]):
            item["meter"] = fields(meter, meter_keys)
        if task["id"] in membership:
            item["membership"] = membership[task["id"]]
        item["progress"] = next(
            (e["summary"] for e in reversed(events) if e.get("summary")), ""
        )
        item["tests"] = fields(task.get("validation") or {}, "passed total")
        view["tasks"].append(item)
    for d in decisions:
        if d["action"]=="owner_reply":
            view["messages"].append(dict(id=f"lead:owner:{d['number']}",sender="astra",to="@owner",at=d["ended"],
                                         text=d["reason"],discussion=d["discussion"],reply_to=d["reply_to"]))
        rec = fields(d, "number at action reason source report support notification_suppressed independent discussion risk value rejected")
        if d["action"]=="superseded":
            rec.pop("report",None)
        rec["to"] = [a["to"] for a in d.get("assignments", [])] or (
            [d["to"]] if d.get("to") else []
        )
        view["decisions"].append(rec)
    latest = next((d for d in reversed(view["decisions"]) if d.get("report")),None)
    if latest:
        view["team"]["latest_report"]=fields(latest,"number report support notification_suppressed")
    # Only count sent messages. Receive events are echoes of the same ID.
    for m in mail:
        view["messages"].append(
            fields(m, "id sender to at text agreement_kind agreement_reply proposal discussion")
        )
    view["messages"].sort(key=lambda m:(m["at"],m["id"]))
    view["dialogue"] = dialogue
    return view


def initial(view):
    """Send graph topology and recent exchanges first for large sealed runs."""
    if not view["closed"] or len(view["messages"]) + len(view["decisions"]) <= 60:
        return view
    return dict(
        view,
        preview=True,
        messages=[
            fields(m, "id sender to at agreement_kind agreement_reply")
            for m in view["messages"][:-3]
        ]
        + view["messages"][-3:],
        decisions=[fields(d, "number at action source to") for d in view["decisions"]],
    )


def encode(view, cursor):
    # Resume an immutable prefix. Out-of-order additions or edits trigger a full refresh.
    data = view["messages"]
    count, _, digest = (cursor or "").partition("-")
    offset = int(count) if count.isdecimal() and len(count) <= 9 else 0
    if offset > len(data) or (offset and flow.digest(data[:offset]) != digest):
        offset = 0
    view["cursor"] = f"{len(data)}-{flow.digest(data)}"
    view["offset"] = offset
    view["messages"] = data[offset:]
    return json.dumps(view, ensure_ascii=False, separators=(",", ":")).encode()
